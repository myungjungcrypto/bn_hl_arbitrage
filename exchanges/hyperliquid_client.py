import aiohttp
import logging

from config import HYPERLIQUID_API_BASE

logger = logging.getLogger(__name__)


class HyperliquidClient:
    def __init__(self):
        self._session: aiohttp.ClientSession | None = None
        self._meta_cache: dict | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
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
                    logger.error("HL info request failed: HTTP %s", resp.status)
                    return None
                return await resp.json()
        except Exception as e:
            logger.error("HL info request error: %s", e)
            return None

    async def get_meta_and_contexts(self) -> tuple[list, list] | None:
        """Fetch metaAndAssetCtxs for builder-deployed perps.

        For HIP-3 builder coins (xyz:CL, xyz:BRENTOIL), we need to use
        the spotMetaAndAssetCtxs or the builder-specific endpoint.
        """
        # First try the standard perps meta
        data = await self._post_info({"type": "metaAndAssetCtxs"})
        if data and isinstance(data, list) and len(data) == 2:
            return data[0]["universe"], data[1]
        return None

    async def get_all_mids(self) -> dict[str, str] | None:
        """Get all mid prices as {coin: mid_price_str}."""
        data = await self._post_info({"type": "allMids"})
        if isinstance(data, dict):
            return data
        return None

    async def get_mark_price(self, coin: str, builder: str = "") -> float | None:
        """Get mark/mid price for a coin.

        For builder-deployed perps (HIP-3), the coin might appear as
        'builder:COIN' in the allMids response, or we may need to query
        the perps meta to find it by index.
        """
        mids = await self.get_all_mids()
        if mids is None:
            return None

        # Try exact match first, then builder-prefixed
        for key in [coin, f"{builder}/{coin}" if builder else None]:
            if key and key in mids:
                return float(mids[key])

        # For builder coins, search with various formats
        if builder:
            for key_format in [f"{builder}:{coin}", f"@{builder}/{coin}", coin.upper(), coin.lower()]:
                if key_format in mids:
                    return float(mids[key_format])

        # Fallback: search case-insensitive
        coin_lower = coin.lower()
        for k, v in mids.items():
            if coin_lower in k.lower():
                logger.info("HL found coin %s as key '%s'", coin, k)
                return float(v)

        logger.warning("HL coin %s (builder=%s) not found in allMids. Available keys sample: %s",
                       coin, builder, list(mids.keys())[:20])
        return None

    async def get_funding_rate(self, coin: str) -> dict | None:
        """Get current funding rate for a perp.

        Uses metaAndAssetCtxs to find the asset context with funding info.
        """
        result = await self.get_meta_and_contexts()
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

        logger.warning("HL funding for %s not found in standard perps", coin)
        return None

    async def get_builder_mark_price(self, coin: str, builder: str) -> float | None:
        """Specifically query builder-deployed perp price.

        Uses the spot/perp clearinghouse info endpoint for builder vaults.
        """
        # Try the spotMetaAndAssetCtxs for builder coins
        data = await self._post_info({"type": "spotMetaAndAssetCtxs"})
        if not data or not isinstance(data, list):
            return None

        if len(data) >= 2:
            tokens = data[0].get("tokens", [])
            for token in tokens:
                if token.get("name", "").upper() == coin.upper():
                    idx = token.get("index")
                    if idx is not None and idx < len(data[1]):
                        mid = data[1][idx].get("midPx")
                        if mid:
                            return float(mid)
        return None
