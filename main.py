import asyncio
import logging

from config import PAIRS, POLL_INTERVAL, TELEGRAM_BOT_TOKEN
from exchanges.binance_client import BinanceClient
from exchanges.bybit_client import BybitClient
from exchanges.hyperliquid_client import HyperliquidClient
from monitor import SpreadMonitor
from alerts.telegram_bot import TelegramAlertBot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# Suppress telegram/httpx loggers to prevent bot token leaking in URLs
logging.getLogger("telegram").setLevel(logging.WARNING)
logging.getLogger("telegram.ext").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


async def monitoring_loop(monitor: SpreadMonitor, tg_bot: TelegramAlertBot):
    """Main polling loop: fetch prices, check spreads, send per-user alerts."""
    logger.info("Monitoring loop started (interval: %ds)", POLL_INTERVAL)
    await tg_bot.send_message("🚀 Oil Arbitrage Monitor 시작됨 (BN+BB vs HL)")

    while True:
        for pair_name in PAIRS:
            try:
                snapshot = await monitor.get_snapshot(pair_name)
                if snapshot is None:
                    continue

                logger.info(
                    "%s | %s: $%.2f/$%.2f | HL: $%.2f/$%.2f | Spread: $%+.2f (%+.2f%%) %s",
                    pair_name, snapshot.cex_label,
                    snapshot.cex_bid, snapshot.cex_ask,
                    snapshot.hl_bid, snapshot.hl_ask,
                    snapshot.spread, snapshot.spread_pct, snapshot.direction,
                )

                # Per-user alert check and send
                await tg_bot.send_alert_to_users(snapshot)

            except Exception as e:
                logger.error("Error processing %s: %s", pair_name, e)

        await asyncio.sleep(POLL_INTERVAL)


async def main():
    if not TELEGRAM_BOT_TOKEN:
        logger.error("TELEGRAM_BOT_TOKEN not set. Copy .env.example to .env and fill in values.")
        return

    binance = BinanceClient()
    bybit = BybitClient()
    hyperliquid = HyperliquidClient()

    clients = {"binance": binance, "bybit": bybit}
    monitor = SpreadMonitor(clients, hyperliquid)
    tg_bot = TelegramAlertBot(monitor)

    app = tg_bot.build_app()

    async with app:
        await app.start()
        await app.updater.start_polling(drop_pending_updates=True)

        try:
            await monitoring_loop(monitor, tg_bot)
        except (asyncio.CancelledError, KeyboardInterrupt):
            logger.info("Shutting down...")
        except Exception as e:
            logger.error("Unexpected error in monitoring loop: %s", e)
        finally:
            logger.info("Cleaning up...")
            await app.updater.stop()
            await app.stop()
            await binance.close()
            await bybit.close()
            await hyperliquid.close()
            logger.info("Cleanup complete.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Stopped.")
