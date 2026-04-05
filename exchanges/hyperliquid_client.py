from __future__ import annotations

import aiohttp
import logging

from config import HYPERLIQUID_API_BASE

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=10)


class HyperliquidClient:
    def __init__(self):
        self._session: aiohttp.ClientSession | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession(timeout=REQUEST_TIMEOUT)
        return self._session

    async def close(self):
        if self._session and not self._session.closed:
            await self._session.close()

    async def _post_info(self, payload: dict) -> dict | list | None:
        session = await self._get_session()
        url = f"{HYPERLIQUID_API_BASE}/info"
        try:
            async with session.post(url, json=payload) as resp:
                if resp.status != 200:
                    logger.error("HL info request failed: HTTP %s, payload=%s", resp.status, payload.get("type"))
                    return None
                return await resp.json()
        except aiohttp.ClientError as e:
            logger.error("HL info request error: %s", e)
            return None
        except Exception as e:
            logger.error("HL info unexpected error: %s", e)
            return None

    async def get_dex_meta_and_contexts(self, dex: str) -> tuple[list, list] | None:
        """Fetch metaAndAssetCtxs for a specific DEX (e.g. trade.xyz)."""
        data = await self._post_info({"type": "metaAndAssetCtxs", "dex": dex})
        if data and isinstance(data, list) and len(data) == 2:
            return data[0]["universe"], data[1]
        return None

    async def get_best_prices(self, coin: str, dex: str = "") -> dict | None:
        """Get best bid/ask from L2 orderbook (actual tradeable prices).

        Returns dict with bestBid, bestAsk, midPrice.
        """
        if not dex:
            return None

        data = await self._post_info({
            "type": "l2Book",
            "coin": coin,
            "nSigFigs": 5,
        })
        if not data or not isinstance(data, dict):
            return None

        levels = data.get("levels")
        if not levels or len(levels) < 2:
            return None

        bids = levels[0]  # [[price, size], ...]
        asks = levels[1]

        if not bids or not asks:
            logger.warning("HL empty orderbook for %s", coin)
            return None

        best_bid = float(bids[0].get("px", 0))
        best_ask = float(asks[0].get("px", 0))

        if best_bid == 0 or best_ask == 0:
            return None

        return {
            "bestBid": best_bid,
            "bestAsk": best_ask,
            "midPrice": (best_bid + best_ask) / 2,
        }

    async def get_funding_rate(self, coin: str, dex: str = "") -> dict | None:
        """Get current funding rate for a HIP-3 perp."""
        if not dex:
            return None

        result = await self.get_dex_meta_and_contexts(dex)
        if result is None:
            return None

        universe, asset_ctxs = result
        for meta, ctx in zip(universe, asset_ctxs):
            if meta.get("name", "").upper() == coin.upper():
                return {
                    "funding": float(ctx.get("funding", 0)),
                    "markPx": float(ctx.get("markPx", 0)),
                    "openInterest": float(ctx.get("openInterest", 0)),
                }

        logger.debug("HL funding for %s (dex=%s) not found", coin, dex)
        return None
