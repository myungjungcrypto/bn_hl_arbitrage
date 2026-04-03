import asyncio
import csv
import os
import time
import logging
from dataclasses import dataclass, field

from config import PAIRS, SPREAD_THRESHOLDS, ALERT_COOLDOWN
from exchanges.binance_client import BinanceClient
from exchanges.hyperliquid_client import HyperliquidClient

logger = logging.getLogger(__name__)

SPREAD_LOG_FILE = "spread_log.csv"


@dataclass
class SpreadSnapshot:
    pair_name: str
    bn_price: float
    hl_price: float
    spread: float          # hl_price - bn_price (양수 = HL이 비쌈)
    spread_pct: float
    bn_funding_1h: float   # Binance 펀딩레이트 (1시간 환산)
    hl_funding_1h: float   # Hyperliquid 펀딩레이트 (1시간 기준)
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

    @property
    def funding_cost_per_hour(self) -> float:
        """Net funding cost per hour per 1 unit position (USD).

        Positive = we pay, Negative = we receive.

        HL_CHEAP (HL롱+BN숏): HL롱은 펀딩 지불(+), BN숏은 펀딩 수취(+)
        HL_EXPENSIVE (HL숏+BN롱): HL숏은 펀딩 수취(+), BN롱은 펀딩 지불(+)
        """
        if self.direction == "HL_CHEAP":
            # HL long: pay hl_funding, BN short: receive bn_funding
            return self.hl_funding_1h * self.hl_price - self.bn_funding_1h * self.bn_price
        else:
            # HL short: receive hl_funding, BN long: pay bn_funding
            return self.bn_funding_1h * self.bn_price - self.hl_funding_1h * self.hl_price

    @property
    def breakeven_hours(self) -> float | None:
        """Hours until funding cost eats up the spread profit.

        Returns None if funding is in our favor (no breakeven concern).
        """
        cost = self.funding_cost_per_hour
        if cost <= 0:
            return None  # funding earns us money
        spread_profit = abs(self.spread)
        if spread_profit == 0:
            return 0.0
        return spread_profit / cost


class SpreadMonitor:
    def __init__(self, binance: BinanceClient, hyperliquid: HyperliquidClient):
        self.binance = binance
        self.hyperliquid = hyperliquid
        self._last_alert_time: dict[str, float] = {}
        self._prev_direction: dict[str, str] = {}
        self._active_entry: dict[str, str] = {}
        # Per-pair settings
        self.alert_cooldown: dict[str, int] = {p: ALERT_COOLDOWN for p in PAIRS}
        self.alert_muted: dict[str, bool] = {p: False for p in PAIRS}
        self._init_csv()

    def _init_csv(self):
        if not os.path.exists(SPREAD_LOG_FILE):
            with open(SPREAD_LOG_FILE, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "timestamp", "pair", "bn_price", "hl_price",
                    "spread", "spread_pct", "bn_funding_1h", "hl_funding_1h",
                ])

    def _log_csv(self, snap: SpreadSnapshot):
        try:
            with open(SPREAD_LOG_FILE, "a", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([
                    snap.timestamp, snap.pair_name, snap.bn_price, snap.hl_price,
                    snap.spread, snap.spread_pct, snap.bn_funding_1h, snap.hl_funding_1h,
                ])
        except Exception as e:
            logger.error("CSV write error: %s", e)

    async def get_snapshot(self, pair_name: str) -> SpreadSnapshot | None:
        pair = PAIRS.get(pair_name)
        if not pair:
            return None

        bn_symbol = pair["binance"]
        hl_coin = pair["hl_coin"]
        hl_dex = pair["hl_dex"]

        # Fetch prices concurrently
        bn_price, hl_price = await asyncio.gather(
            self.binance.get_mark_price(bn_symbol),
            self.hyperliquid.get_mark_price(hl_coin, hl_dex),
        )

        if bn_price is None or hl_price is None:
            logger.warning("Could not fetch prices for %s: BN=%s HL=%s",
                           pair_name, bn_price, hl_price)
            return None

        # Funding rates concurrently
        bn_funding_info, hl_funding_info = await asyncio.gather(
            self.binance.get_funding_rate(bn_symbol),
            self.hyperliquid.get_funding_rate(hl_coin, hl_dex),
        )

        # Binance: 4시간 펀딩 → 1시간으로 환산 (/4)
        # Hyperliquid: 이미 1시간 기준
        bn_funding_4h = bn_funding_info["lastFundingRate"] if bn_funding_info else 0.0
        bn_funding_1h = bn_funding_4h / 4.0
        hl_funding_1h = hl_funding_info["funding"] if hl_funding_info else 0.0

        spread = hl_price - bn_price
        spread_pct = (spread / bn_price) * 100 if bn_price != 0 else 0

        snapshot = SpreadSnapshot(
            pair_name=pair_name,
            bn_price=bn_price,
            hl_price=hl_price,
            spread=spread,
            spread_pct=spread_pct,
            bn_funding_1h=bn_funding_1h,
            hl_funding_1h=hl_funding_1h,
        )

        self._log_csv(snapshot)
        return snapshot

    def check_alert(self, snapshot: SpreadSnapshot) -> dict | None:
        """Check if this snapshot warrants an alert."""
        pair = snapshot.pair_name

        # Mute check
        if self.alert_muted.get(pair, False):
            return None

        threshold = SPREAD_THRESHOLDS.get(pair, 0.50)
        now = time.time()

        # Case 1: Direction reversed after entry -> exit alert (쿨다운 무시)
        active = self._active_entry.get(pair)
        if active and active != snapshot.direction:
            self._last_alert_time[pair] = now
            self._active_entry.pop(pair, None)
            return {
                "type": "exit",
                "snapshot": snapshot,
                "prev_direction": active,
            }

        # Cooldown check (entry 알림에만 적용)
        last_alert = self._last_alert_time.get(pair, 0)
        cooldown = self.alert_cooldown.get(pair, ALERT_COOLDOWN)
        if now - last_alert < cooldown:
            self._prev_direction[pair] = snapshot.direction
            return None

        abs_spread = abs(snapshot.spread)

        # Case 2: Spread exceeds threshold -> entry opportunity
        if abs_spread >= threshold:
            self._last_alert_time[pair] = now
            self._active_entry[pair] = snapshot.direction
            self._prev_direction[pair] = snapshot.direction
            return {
                "type": "entry",
                "snapshot": snapshot,
            }

        self._prev_direction[pair] = snapshot.direction
        return None

    def set_threshold(self, pair: str, value: float):
        SPREAD_THRESHOLDS[pair] = value

    def set_cooldown(self, pair: str, seconds: int):
        self.alert_cooldown[pair] = seconds

    def set_mute(self, pair: str, muted: bool):
        self.alert_muted[pair] = muted
