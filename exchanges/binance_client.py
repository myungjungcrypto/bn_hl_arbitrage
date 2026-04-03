import aiohttp
import logging

from config import BINANCE_FUTURES_BASE

logger = logging.getLogger(__name__)


class BinanceClient:
    def __init__(self):
        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        return self._session

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()

    async def get_mark_price(self, symbol: str) -> float | None:
        """Get mark price for a Binance futures symbol (e.g. CLUSDT)."""
        session = await self._get_session()
        url = f"{BINANCE_FUTURES_BASE}/fapi/v1/premiumIndex"
        try:
            async with session.get(url, params={"symbol": symbol}) as resp:
                if resp.status != 200:
                    logger.error("Binance premiumIndex %s: HTTP %s", symbol, resp.status)
                    return None
                data = await resp.json()
                return float(data["markPrice"])
        except Exception as e:
            logger.error("Binance get_mark_price %s error: %s", symbol, e)
            return None

    async def get_funding_rate(self, symbol: str) -> dict | None:
        """Get current funding rate info.

        Returns dict with:
          - lastFundingRate: latest settled funding rate
          - markPrice: current mark price
          - nextFundingTime: next funding timestamp (ms)
        """
        session = await self._get_session()
        url = f"{BINANCE_FUTURES_BASE}/fapi/v1/premiumIndex"
        try:
            async with session.get(url, params={"symbol": symbol}) as resp:
                if resp.status != 200:
                    logger.error("Binance funding %s: HTTP %s", symbol, resp.status)
                    return None
                data = await resp.json()
                return {
                    "lastFundingRate": float(data["lastFundingRate"]),
                    "markPrice": float(data["markPrice"]),
                    "nextFundingTime": int(data["nextFundingTime"]),
                }
        except Exception as e:
            logger.error("Binance get_funding_rate %s error: %s", symbol, e)
            return None
