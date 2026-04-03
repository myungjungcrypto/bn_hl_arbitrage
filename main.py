import asyncio
import logging
import signal

from config import PAIRS, POLL_INTERVAL, TELEGRAM_BOT_TOKEN
from exchanges.binance_client import BinanceClient
from exchanges.hyperliquid_client import HyperliquidClient
from monitor import SpreadMonitor
from alerts.telegram_bot import TelegramAlertBot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def monitoring_loop(monitor: SpreadMonitor, tg_bot: TelegramAlertBot):
    """Main polling loop: fetch prices, check spreads, send alerts."""
    logger.info("Monitoring loop started (interval: %ds)", POLL_INTERVAL)
    await tg_bot.send_message("🚀 Oil Arbitrage Monitor 시작됨")

    while True:
        for pair_name in PAIRS:
            try:
                snapshot = await monitor.get_snapshot(pair_name)
                if snapshot is None:
                    continue

                logger.info(
                    "%s | BN: $%.2f | HL: $%.2f | Spread: $%+.2f (%+.2f%%)",
                    pair_name, snapshot.bn_price, snapshot.hl_price,
                    snapshot.spread, snapshot.spread_pct,
                )

                alert = monitor.check_alert(snapshot)
                if alert:
                    await tg_bot.send_alert(alert)
                    logger.info("Alert sent for %s: %s", pair_name, alert["type"])

            except Exception as e:
                logger.error("Error processing %s: %s", pair_name, e)

        await asyncio.sleep(POLL_INTERVAL)


async def main():
    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN not set. Copy .env.example to .env and fill in values.")
        return

    binance = BinanceClient()
    hyperliquid = HyperliquidClient()
    monitor = SpreadMonitor(binance, hyperliquid)
    tg_bot = TelegramAlertBot(monitor)

    # Build telegram app for command handling
    app = tg_bot.build_app()

    # Run both: the telegram bot (for /status commands) and monitoring loop
    async with app:
        await app.start()
        # Start the updater for incoming commands
        await app.updater.start_polling(drop_pending_updates=True)

        try:
            await monitoring_loop(monitor, tg_bot)
        except asyncio.CancelledError:
            logger.info("Shutting down...")
        finally:
            await app.updater.stop()
            await app.stop()
            await binance.close()
            await hyperliquid.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Stopped by user.")
