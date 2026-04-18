from __future__ import annotations

import aiohttp
import logging

from config import BYBIT_BASE

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=10)


class BybitClient:
    def __init__(self):
        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=REQUEST_TIMEOUT)
        return self._session

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()

    async def get_best_prices(self, symbol: str) -> dict | None:
        """Get best bid/ask from Bybit linear tickers.

        Returns dict with bestBid, bestAsk, midPrice.
        """
        session = await self._get_session()
        url = f"{BYBIT_BASE}/v5/market/tickers"
        try:
            async with session.get(url, params={"category": "linear", "symbol": symbol}) as resp:
                if resp.status != 200:
                    logger.error("Bybit tickers %s: HTTP %s", symbol, resp.status)
                    return None
                data = await resp.json()
                if data.get("retCode") != 0:
                    logger.error("Bybit tickers %s: %s", symbol, data.get("retMsg"))
                    return None
                items = data.get("result", {}).get("list", [])
                if not items:
                    logger.error("Bybit tickers %s: empty list", symbol)
                    return None
                item = items[0]
                bid = float(item["bid1Price"])
                ask = float(item["ask1Price"])
                return {
                    "bestBid": bid,
                    "bestAsk": ask,
                    "midPrice": (bid + ask) / 2,
                }
        except aiohttp.ClientError as e:
            logger.error("Bybit get_best_prices %s error: %s", symbol, e)
            return None
        except Exception as e:
            logger.error("Bybit get_best_prices %s unexpected error: %s", symbol, e)
            return None

    async def get_funding_rate(self, symbol: str) -> dict | None:
        """Get current funding rate info.

        Returns dict with lastFundingRate and markPrice,
        matching BinanceClient's return format.
        """
        session = await self._get_session()
        url = f"{BYBIT_BASE}/v5/market/tickers"
        try:
            async with session.get(url, params={"category": "linear", "symbol": symbol}) as resp:
                if resp.status != 200:
                    logger.error("Bybit funding %s: HTTP %s", symbol, resp.status)
                    return None
                data = await resp.json()
                if data.get("retCode") != 0:
                    logger.error("Bybit funding %s: %s", symbol, data.get("retMsg"))
                    return None
                items = data.get("result", {}).get("list", [])
                if not items:
                    logger.error("Bybit funding %s: empty list", symbol)
                    return None
                item = items[0]
                return {
                    "lastFundingRate": float(item["fundingRate"]),
                    "markPrice": float(item["markPrice"]),
                }
        except aiohttp.ClientError as e:
            logger.error("Bybit get_funding_rate %s error: %s", symbol, e)
            return None
        except Exception as e:
            logger.error("Bybit get_funding_rate %s unexpected error: %s", symbol, e)
            return None

    async def get_funding_interval_hours(self, symbol: str) -> int | None:
        """Fetch funding interval for a Bybit linear symbol.

        /v5/market/instruments-info reports fundingInterval in minutes
        (60/240/480); we divide by 60 to return hours (1/4/8).
        """
        session = await self._get_session()
        url = f"{BYBIT_BASE}/v5/market/instruments-info"
        try:
            async with session.get(url, params={"category": "linear", "symbol": symbol}) as resp:
                if resp.status != 200:
                    logger.error("Bybit instruments-info %s: HTTP %s", symbol, resp.status)
                    return None
                data = await resp.json()
                if data.get("retCode") != 0:
                    logger.error("Bybit instruments-info %s: %s", symbol, data.get("retMsg"))
                    return None
                items = data.get("result", {}).get("list", [])
                if not items:
                    logger.error("Bybit instruments-info %s: empty list", symbol)
                    return None
                minutes = int(items[0]["fundingInterval"])
                return minutes // 60
        except aiohttp.ClientError as e:
            logger.error("Bybit get_funding_interval_hours %s error: %s", symbol, e)
            return None
        except Exception as e:
            logger.error("Bybit get_funding_interval_hours %s unexpected error: %s", symbol, e)
            return None
