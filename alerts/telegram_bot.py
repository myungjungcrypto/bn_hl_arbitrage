from __future__ import annotations

import logging
from telegram import Update, Bot
from telegram.ext import Application, CommandHandler, ContextTypes

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, PAIRS, SPREAD_THRESHOLDS
from user_settings import UserManager

logger = logging.getLogger(__name__)


class TelegramAlertBot:
    def __init__(self, monitor=None):
        self.bot = Bot(token=TELEGRAM_BOT_TOKEN)
        self.monitor = monitor
        self.user_mgr = UserManager()
        self._app: Application | None = None

        # Auto-register the admin chat_id from .env
        if TELEGRAM_CHAT_ID:
            self.user_mgr.register(TELEGRAM_CHAT_ID)

    def set_monitor(self, monitor):
        self.monitor = monitor

    async def send_to_user(self, chat_id: str, text: str):
        try:
            await self.bot.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode="HTML",
            )
        except Exception as e:
            err_msg = str(e).replace(TELEGRAM_BOT_TOKEN, "***") if TELEGRAM_BOT_TOKEN else str(e)
            logger.error("Telegram send error to %s (%s): %s", chat_id, type(e).__name__, err_msg)

    async def send_message(self, text: str):
        """Send to all registered users."""
        for user in self.user_mgr.get_all():
            await self.send_to_user(user.chat_id, text)

    def _format_prices(self, snap) -> str:
        return (
            f"{snap.cex_label}: bid ${snap.cex_bid:.2f} / ask ${snap.cex_ask:.2f}\n"
            f"Hyperliquid: bid ${snap.hl_bid:.2f} / ask ${snap.hl_ask:.2f}"
        )

    def _format_funding(self, snap) -> str:
        cost = snap.funding_cost_per_hour
        be = snap.breakeven_hours

        lines = [
            f"펀딩레이트 (1h 기준):",
            f"  {snap.cex_label}: {snap.cex_funding_1h*100:+.4f}%",
            f"  HL: {snap.hl_funding_1h*100:+.4f}%",
            f"  시간당 펀딩비용: ${cost:+.4f}/unit",
        ]

        if be is None:
            lines.append(f"  💰 펀딩이 유리한 방향 (비용 없음)")
        else:
            hours = int(be)
            mins = int((be - hours) * 60)
            lines.append(f"  ⏰ 손익분기: <b>{hours}시간 {mins}분</b> 후 손실 전환")

        return "\n".join(lines)

    def _build_entry_msg(self, snap) -> str:
        return (
            f"🔔 <b>[{snap.pair_name} 진입 기회]</b>\n\n"
            f"{self._format_prices(snap)}\n"
            f"스프레드: <b>${snap.spread:+.2f}</b> ({snap.spread_pct:+.2f}%)\n\n"
            f"방향: <b>{snap.signal_text}</b>\n\n"
            f"{self._format_funding(snap)}\n"
        )

    def _build_exit_msg(self, snap, prev_direction: str) -> str:
        if prev_direction == "HL_CHEAP":
            prev_text = f"HL 롱 + {snap.cex_label} 숏"
        else:
            prev_text = f"HL 숏 + {snap.cex_label} 롱"
        return (
            f"✅ <b>[{snap.pair_name} 청산 기회]</b>\n\n"
            f"{self._format_prices(snap)}\n"
            f"스프레드: <b>${snap.spread:+.2f}</b> ({snap.spread_pct:+.2f}%)\n\n"
            f"기존 포지션 ({prev_text}) 청산 타이밍\n"
            f"스프레드 방향이 반전되었습니다.\n\n"
            f"{self._format_funding(snap)}\n"
        )

    async def send_alert_to_users(self, snapshot):
        """Check each user's settings and send alerts individually."""
        import time
        now = time.time()

        for user in self.user_mgr.get_all():
            pair = snapshot.pair_name

            # Mute check
            if user.muted.get(pair, False):
                continue

            threshold = user.thresholds.get(pair, 0.50)
            cooldown = user.cooldowns.get(pair, 300)

            # Exit alert: direction reversed (쿨다운 무시)
            active = user.active_entry.get(pair)
            if active and active != snapshot.direction:
                user.last_alert_time[pair] = now
                user.active_entry.pop(pair, None)
                msg = self._build_exit_msg(snapshot, active)
                await self.send_to_user(user.chat_id, msg)
                continue

            # Cooldown check (entry만)
            last = user.last_alert_time.get(pair, 0)
            if now - last < cooldown:
                continue

            # Entry alert: spread exceeds user's threshold
            if snapshot.spread >= threshold:
                user.last_alert_time[pair] = now
                user.active_entry[pair] = snapshot.direction
                msg = self._build_entry_msg(snapshot)
                await self.send_to_user(user.chat_id, msg)

    # -- Telegram command handlers --

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/start - 유저 등록"""
        chat_id = str(update.effective_chat.id)
        is_new = self.user_mgr.register(chat_id)
        if is_new:
            await update.message.reply_text(
                "✅ 등록 완료! Oil Arbitrage 알림을 받습니다.\n"
                "/help 로 명령어를 확인하세요."
            )
        else:
            await update.message.reply_text("이미 등록되어 있습니다. /help 로 명령어를 확인하세요.")

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/status - 현재 스프레드 확인"""
        chat_id = str(update.effective_chat.id)
        user = self.user_mgr.get(chat_id)
        if not user:
            await update.message.reply_text("먼저 /start 로 등록해주세요.")
            return
        if self.monitor is None:
            await update.message.reply_text("Monitor not initialized.")
            return

        lines = ["📊 <b>현재 스프레드 현황</b>\n"]
        for pair_name in PAIRS:
            snap = await self.monitor.get_snapshot(pair_name)
            if snap:
                threshold = user.thresholds.get(pair_name, 0.50)
                cooldown = user.cooldowns.get(pair_name, 300)
                muted = user.muted.get(pair_name, False)
                mute_icon = "🔇" if muted else "🔔"
                be = snap.breakeven_hours
                if be is None:
                    be_text = "💰 펀딩 유리"
                else:
                    be_h = int(be)
                    be_m = int((be - be_h) * 60)
                    be_text = f"⏰ {be_h}h{be_m}m"

                lines.append(
                    f"<b>{pair_name}</b> {mute_icon} ({snap.signal_text})\n"
                    f"  {snap.cex_label}: bid ${snap.cex_bid:.2f} / ask ${snap.cex_ask:.2f}\n"
                    f"  HL: bid ${snap.hl_bid:.2f} / ask ${snap.hl_ask:.2f}\n"
                    f"  스프레드: ${snap.spread:+.2f} ({snap.spread_pct:+.2f}%)\n"
                    f"  펀딩(1h) {snap.cex_label}: {snap.cex_funding_1h*100:+.4f}% | HL: {snap.hl_funding_1h*100:+.4f}%\n"
                    f"  손익분기: {be_text} | 임계값: ${threshold:.2f} | 쿨다운: {cooldown}s\n"
                )
            else:
                lines.append(f"<b>{pair_name}</b>: 가격 조회 실패\n")

        await update.message.reply_text("\n".join(lines), parse_mode="HTML")

    async def cmd_set_threshold(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/threshold BN:WTI 0.30"""
        chat_id = str(update.effective_chat.id)
        user = self.user_mgr.get(chat_id)
        if not user:
            await update.message.reply_text("먼저 /start 로 등록해주세요.")
            return

        if not context.args or len(context.args) < 2:
            await update.message.reply_text(
                "사용법: /threshold <PAIR> <VALUE>\n"
                "예: /threshold BN:WTI 0.30\n"
                "예: /threshold BB:WTI 0.30"
            )
            return

        pair = context.args[0].upper()
        try:
            value = float(context.args[1])
        except ValueError:
            await update.message.reply_text("잘못된 값입니다.")
            return

        if pair not in PAIRS:
            await update.message.reply_text(f"지원하지 않는 페어: {pair}\n사용 가능: {', '.join(PAIRS.keys())}")
            return

        self.user_mgr.set_threshold(chat_id, pair, value)
        await update.message.reply_text(f"✅ {pair} 임계값: ${value:.2f}로 설정됨")

    async def cmd_set_cooldown(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/cooldown BN:WTI 120"""
        chat_id = str(update.effective_chat.id)
        user = self.user_mgr.get(chat_id)
        if not user:
            await update.message.reply_text("먼저 /start 로 등록해주세요.")
            return

        if not context.args or len(context.args) < 2:
            await update.message.reply_text(
                "사용법: /cooldown <PAIR> <SECONDS>\n"
                "예: /cooldown BN:WTI 120\n"
                "예: /cooldown BB:WTI 120"
            )
            return

        pair = context.args[0].upper()
        try:
            seconds = int(context.args[1])
        except ValueError:
            await update.message.reply_text("잘못된 값입니다.")
            return

        if pair not in PAIRS:
            await update.message.reply_text(f"지원하지 않는 페어: {pair}\n사용 가능: {', '.join(PAIRS.keys())}")
            return

        self.user_mgr.set_cooldown(chat_id, pair, seconds)
        await update.message.reply_text(f"✅ {pair} 알림 간격: {seconds}초로 설정됨")

    async def cmd_mute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/mute BN:WTI"""
        chat_id = str(update.effective_chat.id)
        user = self.user_mgr.get(chat_id)
        if not user:
            await update.message.reply_text("먼저 /start 로 등록해주세요.")
            return

        if not context.args:
            await update.message.reply_text(
                "사용법: /mute <PAIR>\n"
                "예: /mute BN:WTI\n"
                "예: /mute BB:BRENT"
            )
            return

        pair = context.args[0].upper()
        if pair not in PAIRS:
            await update.message.reply_text(f"지원하지 않는 페어: {pair}\n사용 가능: {', '.join(PAIRS.keys())}")
            return

        self.user_mgr.set_mute(chat_id, pair, True)
        await update.message.reply_text(f"🔇 {pair} 알림이 꺼졌습니다. /unmute {pair} 로 다시 켤 수 있습니다.")

    async def cmd_unmute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/unmute BN:WTI"""
        chat_id = str(update.effective_chat.id)
        user = self.user_mgr.get(chat_id)
        if not user:
            await update.message.reply_text("먼저 /start 로 등록해주세요.")
            return

        if not context.args:
            await update.message.reply_text(
                "사용법: /unmute <PAIR>\n"
                "예: /unmute BN:WTI\n"
                "예: /unmute BB:BRENT"
            )
            return

        pair = context.args[0].upper()
        if pair not in PAIRS:
            await update.message.reply_text(f"지원하지 않는 페어: {pair}\n사용 가능: {', '.join(PAIRS.keys())}")
            return

        self.user_mgr.set_mute(chat_id, pair, False)
        await update.message.reply_text(f"🔔 {pair} 알림이 켜졌습니다.")

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/help"""
        pairs_list = ", ".join(PAIRS.keys())
        msg = (
            "📖 <b>명령어 목록</b>\n\n"
            "/start - 알림 등록\n"
            "/status - 현재 스프레드 확인\n"
            "/threshold PAIR VALUE - 알림 임계값 설정 ($)\n"
            "  예: /threshold BN:WTI 0.30\n"
            "  예: /threshold BB:WTI 0.30\n"
            "/cooldown PAIR SECONDS - 알림 간격 설정\n"
            "  예: /cooldown BN:WTI 120\n"
            "/mute PAIR - 알림 끄기\n"
            "  예: /mute BB:BRENT\n"
            "/unmute PAIR - 알림 켜기\n"
            "  예: /unmute BB:BRENT\n"
            "/help - 도움말\n\n"
            f"지원 페어: {pairs_list}\n"
        )
        await update.message.reply_text(msg, parse_mode="HTML")

    def build_app(self) -> Application:
        self._app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
        self._app.add_handler(CommandHandler("start", self.cmd_start))
        self._app.add_handler(CommandHandler("status", self.cmd_status))
        self._app.add_handler(CommandHandler("threshold", self.cmd_set_threshold))
        self._app.add_handler(CommandHandler("cooldown", self.cmd_set_cooldown))
        self._app.add_handler(CommandHandler("mute", self.cmd_mute))
        self._app.add_handler(CommandHandler("unmute", self.cmd_unmute))
        self._app.add_handler(CommandHandler("help", self.cmd_help))
        return self._app
