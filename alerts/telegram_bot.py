from __future__ import annotations

import logging
from telegram import Update, Bot
from telegram.ext import Application, CommandHandler, ContextTypes

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, PAIRS, SPREAD_THRESHOLDS

logger = logging.getLogger(__name__)


class TelegramAlertBot:
    def __init__(self, monitor=None):
        self.bot = Bot(token=TELEGRAM_BOT_TOKEN)
        self.chat_id = TELEGRAM_CHAT_ID
        self.monitor = monitor
        self._app: Application | None = None

    def set_monitor(self, monitor):
        self.monitor = monitor

    async def send_message(self, text: str):
        try:
            await self.bot.send_message(
                chat_id=self.chat_id,
                text=text,
                parse_mode="HTML",
            )
        except Exception as e:
            err_msg = str(e).replace(TELEGRAM_BOT_TOKEN, "***") if TELEGRAM_BOT_TOKEN else str(e)
            logger.error("Telegram send error (%s): %s", type(e).__name__, err_msg)

    def _format_prices(self, snap) -> str:
        """Format bid/ask prices."""
        return (
            f"Binance: bid ${snap.bn_bid:.2f} / ask ${snap.bn_ask:.2f}\n"
            f"Hyperliquid: bid ${snap.hl_bid:.2f} / ask ${snap.hl_ask:.2f}"
        )

    def _format_funding(self, snap) -> str:
        """Format funding rates and breakeven info."""
        cost = snap.funding_cost_per_hour
        be = snap.breakeven_hours

        lines = [
            f"펀딩레이트 (1h 기준):",
            f"  BN: {snap.bn_funding_1h*100:+.4f}%",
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

    async def send_entry_alert(self, alert: dict):
        snap = alert["snapshot"]
        msg = (
            f"🔔 <b>[{snap.pair_name} 진입 기회]</b>\n\n"
            f"{self._format_prices(snap)}\n"
            f"스프레드: <b>${snap.spread:+.2f}</b> ({snap.spread_pct:+.2f}%)\n\n"
            f"방향: <b>{snap.signal_text}</b>\n\n"
            f"{self._format_funding(snap)}\n"
        )
        await self.send_message(msg)

    async def send_exit_alert(self, alert: dict):
        snap = alert["snapshot"]
        prev = alert.get("prev_direction", "")
        prev_text = "HL 롱 + BN 숏" if prev == "HL_CHEAP" else "HL 숏 + BN 롱"
        msg = (
            f"✅ <b>[{snap.pair_name} 청산 기회]</b>\n\n"
            f"{self._format_prices(snap)}\n"
            f"스프레드: <b>${snap.spread:+.2f}</b> ({snap.spread_pct:+.2f}%)\n\n"
            f"기존 포지션 ({prev_text}) 청산 타이밍\n"
            f"스프레드 방향이 반전되었습니다.\n\n"
            f"{self._format_funding(snap)}\n"
        )
        await self.send_message(msg)

    async def send_alert(self, alert: dict):
        if alert["type"] == "entry":
            await self.send_entry_alert(alert)
        elif alert["type"] == "exit":
            await self.send_exit_alert(alert)

    # -- Telegram command handlers --

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/status - 현재 스프레드 확인"""
        if self.monitor is None:
            await update.message.reply_text("Monitor not initialized.")
            return

        lines = ["📊 <b>현재 스프레드 현황</b>\n"]
        for pair_name in PAIRS:
            snap = await self.monitor.get_snapshot(pair_name)
            if snap:
                threshold = SPREAD_THRESHOLDS.get(pair_name, 0.50)
                cooldown = self.monitor.alert_cooldown.get(pair_name, 300)
                muted = self.monitor.alert_muted.get(pair_name, False)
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
                    f"  BN: bid ${snap.bn_bid:.2f} / ask ${snap.bn_ask:.2f}\n"
                    f"  HL: bid ${snap.hl_bid:.2f} / ask ${snap.hl_ask:.2f}\n"
                    f"  스프레드: ${snap.spread:+.2f} ({snap.spread_pct:+.2f}%)\n"
                    f"  펀딩(1h) BN: {snap.bn_funding_1h*100:+.4f}% | HL: {snap.hl_funding_1h*100:+.4f}%\n"
                    f"  손익분기: {be_text} | 임계값: ${threshold:.2f} | 쿨다운: {cooldown}s\n"
                )
            else:
                lines.append(f"<b>{pair_name}</b>: 가격 조회 실패\n")

        await update.message.reply_text("\n".join(lines), parse_mode="HTML")

    async def cmd_set_threshold(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/threshold WTI 0.30 - 임계값 설정 (USD)"""
        if not context.args or len(context.args) < 2:
            await update.message.reply_text(
                "사용법: /threshold <PAIR> <VALUE>\n"
                "예: /threshold WTI 0.30\n"
                "예: /threshold BRENT 0.50"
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

        if self.monitor:
            self.monitor.set_threshold(pair, value)
        SPREAD_THRESHOLDS[pair] = value
        await update.message.reply_text(f"✅ {pair} 임계값: ${value:.2f}로 설정됨")

    async def cmd_set_cooldown(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/cooldown WTI 120 - 알림 간격 설정 (초)"""
        if not context.args or len(context.args) < 2:
            await update.message.reply_text(
                "사용법: /cooldown <PAIR> <SECONDS>\n"
                "예: /cooldown WTI 120\n"
                "예: /cooldown BRENT 600"
            )
            return

        pair = context.args[0].upper()
        try:
            seconds = int(context.args[1])
        except ValueError:
            await update.message.reply_text("잘못된 값입니다. 초 단위 정수를 입력하세요.")
            return

        if pair not in PAIRS:
            await update.message.reply_text(f"지원하지 않는 페어: {pair}\n사용 가능: {', '.join(PAIRS.keys())}")
            return

        if self.monitor:
            self.monitor.set_cooldown(pair, seconds)
        await update.message.reply_text(f"✅ {pair} 알림 간격: {seconds}초로 설정됨")

    async def cmd_mute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/mute WTI - 특정 페어 알림 끄기"""
        if not context.args:
            await update.message.reply_text(
                "사용법: /mute <PAIR>\n"
                "예: /mute WTI\n"
                "예: /mute BRENT"
            )
            return

        pair = context.args[0].upper()
        if pair not in PAIRS:
            await update.message.reply_text(f"지원하지 않는 페어: {pair}\n사용 가능: {', '.join(PAIRS.keys())}")
            return

        if self.monitor:
            self.monitor.set_mute(pair, True)
        await update.message.reply_text(f"🔇 {pair} 알림이 꺼졌습니다. /unmute {pair} 로 다시 켤 수 있습니다.")

    async def cmd_unmute(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/unmute WTI - 특정 페어 알림 켜기"""
        if not context.args:
            await update.message.reply_text(
                "사용법: /unmute <PAIR>\n"
                "예: /unmute WTI"
            )
            return

        pair = context.args[0].upper()
        if pair not in PAIRS:
            await update.message.reply_text(f"지원하지 않는 페어: {pair}\n사용 가능: {', '.join(PAIRS.keys())}")
            return

        if self.monitor:
            self.monitor.set_mute(pair, False)
        await update.message.reply_text(f"🔔 {pair} 알림이 켜졌습니다.")

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """/help - 명령어 목록"""
        msg = (
            "📖 <b>명령어 목록</b>\n\n"
            "/status - 현재 스프레드 확인\n"
            "/threshold PAIR VALUE - 알림 임계값 설정 ($)\n"
            "  예: /threshold WTI 0.30\n"
            "/cooldown PAIR SECONDS - 알림 간격 설정\n"
            "  예: /cooldown WTI 120\n"
            "/mute PAIR - 알림 끄기\n"
            "  예: /mute BRENT\n"
            "/unmute PAIR - 알림 켜기\n"
            "  예: /unmute BRENT\n"
            "/help - 도움말\n"
        )
        await update.message.reply_text(msg, parse_mode="HTML")

    def build_app(self) -> Application:
        """Build telegram Application with command handlers."""
        self._app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
        self._app.add_handler(CommandHandler("status", self.cmd_status))
        self._app.add_handler(CommandHandler("threshold", self.cmd_set_threshold))
        self._app.add_handler(CommandHandler("cooldown", self.cmd_set_cooldown))
        self._app.add_handler(CommandHandler("mute", self.cmd_mute))
        self._app.add_handler(CommandHandler("unmute", self.cmd_unmute))
        self._app.add_handler(CommandHandler("help", self.cmd_help))
        return self._app
