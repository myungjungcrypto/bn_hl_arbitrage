import logging
from telegram import Update, Bot
from telegram.ext import Application, CommandHandler, ContextTypes

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, PAIRS, SPREAD_THRESHOLDS

logger = logging.getLogger(__name__)


class TelegramAlertBot:
    def __init__(self, monitor=None):
        self.bot = Bot(token=TELEGRAM_BOT_TOKEN)
        self.chat_id = TELEGRAM_CHAT_ID
        self.monitor = monitor  # set after creation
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

    async def send_entry_alert(self, alert: dict):
        snap = alert["snapshot"]
        msg = (
            f"🔔 <b>[{snap.pair_name} 진입 기회]</b>\n\n"
            f"Binance: <b>${snap.bn_price:.2f}</b>\n"
            f"Hyperliquid: <b>${snap.hl_price:.2f}</b>\n"
            f"스프레드: <b>${snap.spread:+.2f}</b> ({snap.spread_pct:+.2f}%)\n\n"
            f"방향: <b>{snap.signal_text}</b>\n\n"
            f"펀딩레이트:\n"
            f"  BN: {snap.bn_funding*100:+.4f}%\n"
            f"  HL: {snap.hl_funding*100:+.4f}%\n"
        )
        await self.send_message(msg)

    async def send_exit_alert(self, alert: dict):
        snap = alert["snapshot"]
        prev = alert.get("prev_direction", "")
        prev_text = "HL 롱 + BN 숏" if prev == "HL_CHEAP" else "HL 숏 + BN 롱"
        msg = (
            f"✅ <b>[{snap.pair_name} 청산 기회]</b>\n\n"
            f"Binance: <b>${snap.bn_price:.2f}</b>\n"
            f"Hyperliquid: <b>${snap.hl_price:.2f}</b>\n"
            f"스프레드: <b>${snap.spread:+.2f}</b> ({snap.spread_pct:+.2f}%)\n\n"
            f"기존 포지션 ({prev_text}) 청산 타이밍\n"
            f"스프레드 방향이 반전되었습니다.\n\n"
            f"펀딩레이트:\n"
            f"  BN: {snap.bn_funding*100:+.4f}%\n"
            f"  HL: {snap.hl_funding*100:+.4f}%\n"
        )
        await self.send_message(msg)

    async def send_alert(self, alert: dict):
        if alert["type"] == "entry":
            await self.send_entry_alert(alert)
        elif alert["type"] == "exit":
            await self.send_exit_alert(alert)

    # -- Telegram command handlers (for interactive use) --

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /status command - show current spreads."""
        if self.monitor is None:
            await update.message.reply_text("Monitor not initialized.")
            return

        lines = ["📊 <b>현재 스프레드 현황</b>\n"]
        for pair_name in PAIRS:
            snap = await self.monitor.get_snapshot(pair_name)
            if snap:
                threshold = SPREAD_THRESHOLDS.get(pair_name, 0.50)
                lines.append(
                    f"<b>{pair_name}</b>\n"
                    f"  BN: ${snap.bn_price:.2f} | HL: ${snap.hl_price:.2f}\n"
                    f"  스프레드: ${snap.spread:+.2f} ({snap.spread_pct:+.2f}%)\n"
                    f"  펀딩 BN: {snap.bn_funding*100:+.4f}% | HL: {snap.hl_funding*100:+.4f}%\n"
                    f"  임계값: ${threshold:.2f}\n"
                )
            else:
                lines.append(f"<b>{pair_name}</b>: 가격 조회 실패\n")

        await update.message.reply_text("\n".join(lines), parse_mode="HTML")

    async def cmd_set_threshold(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /threshold WTI 0.30 - set alert threshold."""
        if not context.args or len(context.args) < 2:
            await update.message.reply_text(
                "사용법: /threshold <PAIR> <VALUE>\n"
                "예: /threshold WTI 0.30"
            )
            return

        pair = context.args[0].upper()
        try:
            value = float(context.args[1])
        except ValueError:
            await update.message.reply_text("잘못된 값입니다.")
            return

        if pair not in PAIRS:
            await update.message.reply_text(f"지원하지 않는 페어: {pair}")
            return

        if self.monitor:
            self.monitor.set_threshold(pair, value)
        SPREAD_THRESHOLDS[pair] = value
        await update.message.reply_text(f"✅ {pair} 임계값: ${value:.2f}로 설정됨")

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /help command."""
        msg = (
            "📖 <b>명령어 목록</b>\n\n"
            "/status - 현재 스프레드 확인\n"
            "/threshold PAIR VALUE - 알림 임계값 설정\n"
            "  예: /threshold WTI 0.30\n"
            "/help - 도움말\n"
        )
        await update.message.reply_text(msg, parse_mode="HTML")

    def build_app(self) -> Application:
        """Build telegram Application with command handlers."""
        self._app = Application.builder().token(TELEGRAM_BOT_TOKEN).build()
        self._app.add_handler(CommandHandler("status", self.cmd_status))
        self._app.add_handler(CommandHandler("threshold", self.cmd_set_threshold))
        self._app.add_handler(CommandHandler("help", self.cmd_help))
        return self._app
