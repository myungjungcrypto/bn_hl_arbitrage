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

    # -- Standard perps endpoints --

    async def get_all_mids(self) -> dict[str, str] | None:
        """Get all mid prices as {coin: mid_price_str}."""
        data = await self._post_info({"type": "allMids"})
        if isinstance(data, dict):
            return data
        return None

    async def get_meta_and_contexts(self) -> tuple[list, list] | None:
        """Fetch standard perps metaAndAssetCtxs."""
        data = await self._post_info({"type": "metaAndAssetCtxs"})
        if data and isinstance(data, list) and len(data) == 2:
            return data[0]["universe"], data[1]
        return None

    # -- Builder (HIP-3) perps endpoints --

    async def get_builder_meta_and_contexts(self, builder: str) -> tuple[list, list] | None:
        """Fetch builder-deployed perps metaAndAssetCtxs.

        HIP-3 builder coins require passing the builder address/name.
        Tries: {"type": "metaAndAssetCtxs", "builder": "xyz"}
        """
        data = await self._post_info({"type": "metaAndAssetCtxs", "builder": builder})
        if data and isinstance(data, list) and len(data) == 2:
            return data[0]["universe"], data[1]
        return None

    # -- Price fetching with builder fallback --

    async def get_mark_price(self, coin: str, builder: str = "") -> float | None:
        """Get mark/mid price for a coin.

        Strategy:
        1. Try allMids with various key formats
        2. If builder specified, try builder metaAndAssetCtxs
        """
        # Step 1: Try allMids (works for standard perps, might work for some builder coins)
        mids = await self.get_all_mids()
        if mids is not None:
            price = self._find_in_mids(mids, coin, builder)
            if price is not None:
                return price

        # Step 2: Try builder-specific meta (for HIP-3 coins)
        if builder:
            price = await self._get_builder_price_from_meta(coin, builder)
            if price is not None:
                return price

        logger.warning("HL: could not fetch price for %s (builder=%s)", coin, builder)
        return None

    def _find_in_mids(self, mids: dict, coin: str, builder: str) -> float | None:
        """Search for a coin in allMids response with various key formats."""
        # Known possible formats for builder coins
        candidates = [coin]
        if builder:
            candidates.extend([
                f"{builder}:{coin}",
                f"{builder}/{coin}",
                f"@{builder}/{coin}",
            ])

        for key in candidates:
            if key in mids:
                logger.debug("HL found %s in allMids as '%s'", coin, key)
                return float(mids[key])

        # Case-insensitive exact match
        coin_upper = coin.upper()
        for k, v in mids.items():
            if k.upper() == coin_upper:
                logger.info("HL found %s in allMids as '%s' (case-insensitive)", coin, k)
                return float(v)

        # Log available keys on first miss (for debugging)
        logger.debug("HL coin %s not in allMids. Sample keys: %s", coin, list(mids.keys())[:30])
        return None

    async def _get_builder_price_from_meta(self, coin: str, builder: str) -> float | None:
        """Get price from builder metaAndAssetCtxs."""
        result = await self.get_builder_meta_and_contexts(builder)
        if result is None:
            return None

        universe, asset_ctxs = result
        for meta, ctx in zip(universe, asset_ctxs):
            if meta.get("name", "").upper() == coin.upper():
                mark_px = ctx.get("markPx")
                if mark_px:
                    logger.info("HL found %s price via builder meta: %s", coin, mark_px)
                    return float(mark_px)

        logger.debug("HL coin %s not found in builder=%s meta", coin, builder)
        return None

    # -- Funding rate fetching with builder fallback --

    async def get_funding_rate(self, coin: str, builder: str = "") -> dict | None:
        """Get current funding rate for a perp.

        Tries standard perps first, then builder-specific.
        """
        # Try standard perps
        result = await self.get_meta_and_contexts()
        if result is not None:
            funding = self._extract_funding(result, coin)
            if funding is not None:
                return funding

        # Try builder perps
        if builder:
            result = await self.get_builder_meta_and_contexts(builder)
            if result is not None:
                funding = self._extract_funding(result, coin)
                if funding is not None:
                    return funding

        logger.debug("HL funding for %s (builder=%s) not found", coin, builder)
        return None

    def _extract_funding(self, meta_result: tuple[list, list], coin: str) -> dict | None:
        """Extract funding info from a metaAndAssetCtxs result."""
        universe, asset_ctxs = meta_result
        for meta, ctx in zip(universe, asset_ctxs):
            if meta.get("name", "").upper() == coin.upper():
                return {
                    "funding": float(ctx.get("funding", 0)),
                    "markPx": float(ctx.get("markPx", 0)),
                    "openInterest": float(ctx.get("openInterest", 0)),
                }
        return None
