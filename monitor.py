import time
import logging
from dataclasses import dataclass, field

from config import PAIRS, SPREAD_THRESHOLDS, ALERT_COOLDOWN
from exchanges.binance_client import BinanceClient
from exchanges.hyperliquid_client import HyperliquidClient

logger = logging.getLogger(__name__)


@dataclass
class SpreadSnapshot:
    pair_name: str
    bn_price: float
    hl_price: float
    spread: float          # hl_price - bn_price (양수 = HL이 비쌈)
    spread_pct: float
    bn_funding: float      # Binance 펀딩레이트
    hl_funding: float      # Hyperliquid 펀딩레이트
    timestamp: float = field(default_factory=time.time)

    @property
    def direction(self) -> str:
        if self.spread > 0:
            return "HL_EXPENSIVE"  # HL 숏 + BN 롱
        return "HL_CHEAP"          # HL 롱 + BN 숏

    @property
    def signal_text(self) -> str:
        if self.spread > 0:
            return "HL 숏 + BN 롱"
        return "HL 롱 + BN 숏"


class SpreadMonitor:
    def __init__(self, binance: BinanceClient, hyperliquid: HyperliquidClient):
        self.binance = binance
        self.hyperliquid = hyperliquid
        # Track last alert time per pair to prevent spam
        self._last_alert_time: dict[str, float] = {}
        # Track previous spread direction for reversal detection
        self._prev_direction: dict[str, str] = {}
        # Track if we alerted entry for a direction (to detect exit opportunity)
        self._active_entry: dict[str, str] = {}

    async def get_snapshot(self, pair_name: str) -> SpreadSnapshot | None:
        pair = PAIRS.get(pair_name)
        if not pair:
            return None

        bn_symbol = pair["binance"]
        hl_coin = pair["hl_coin"]
        hl_builder = pair["hl_builder"]

        # Fetch prices concurrently would be ideal but keeping simple
        bn_price = await self.binance.get_mark_price(bn_symbol)
        hl_price = await self.hyperliquid.get_mark_price(hl_coin, hl_builder)

        if bn_price is None or hl_price is None:
            logger.warning("Could not fetch prices for %s: BN=%s HL=%s",
                           pair_name, bn_price, hl_price)
            return None

        # Funding rates
        bn_funding_info = await self.binance.get_funding_rate(bn_symbol)
        hl_funding_info = await self.hyperliquid.get_funding_rate(hl_coin)

        bn_funding = bn_funding_info["lastFundingRate"] if bn_funding_info else 0.0
        hl_funding = hl_funding_info["funding"] if hl_funding_info else 0.0

        spread = hl_price - bn_price
        spread_pct = (spread / bn_price) * 100 if bn_price != 0 else 0

        return SpreadSnapshot(
            pair_name=pair_name,
            bn_price=bn_price,
            hl_price=hl_price,
            spread=spread,
            spread_pct=spread_pct,
            bn_funding=bn_funding,
            hl_funding=hl_funding,
        )

    def check_alert(self, snapshot: SpreadSnapshot) -> dict | None:
        """Check if this snapshot warrants an alert.

        Returns alert dict if triggered, None otherwise.
        Alert types:
          - "entry": spread exceeds threshold -> opportunity to enter
          - "exit": spread direction reversed after entry -> opportunity to close
        """
        pair = snapshot.pair_name
        threshold = SPREAD_THRESHOLDS.get(pair, 0.50)
        now = time.time()

        # Cooldown check
        last_alert = self._last_alert_time.get(pair, 0)
        if now - last_alert < ALERT_COOLDOWN:
            return None

        abs_spread = abs(snapshot.spread)

        # Case 1: Spread exceeds threshold -> entry opportunity
        if abs_spread >= threshold:
            self._last_alert_time[pair] = now
            self._active_entry[pair] = snapshot.direction
            self._prev_direction[pair] = snapshot.direction
            return {
                "type": "entry",
                "snapshot": snapshot,
            }

        # Case 2: Previously had a big spread entry, now direction reversed -> exit opportunity
        active = self._active_entry.get(pair)
        if active and active != snapshot.direction:
            self._last_alert_time[pair] = now
            self._active_entry.pop(pair, None)
            return {
                "type": "exit",
                "snapshot": snapshot,
                "prev_direction": active,
            }

        self._prev_direction[pair] = snapshot.direction
        return None

    def set_threshold(self, pair: str, value: float):
        SPREAD_THRESHOLDS[pair] = value
