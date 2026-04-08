from __future__ import annotations

import asyncio
import csv
import os
import time
import logging
from dataclasses import dataclass, field

from config import PAIRS
from exchanges.binance_client import BinanceClient
from exchanges.hyperliquid_client import HyperliquidClient

logger = logging.getLogger(__name__)

SPREAD_LOG_FILE = "spread_log.csv"


@dataclass
class SpreadSnapshot:
    pair_name: str
    bn_bid: float
    bn_ask: float
    hl_bid: float
    hl_ask: float
    spread: float
    spread_pct: float
    bn_funding_1h: float
    hl_funding_1h: float
    direction: str = ""
    timestamp: float = field(default_factory=time.time)

    @property
    def signal_text(self) -> str:
        if self.direction == "HL_EXPENSIVE":
            return "HL 숏 + BN 롱"
        return "HL 롱 + BN 숏"

    @property
    def bn_mid(self) -> float:
        return (self.bn_bid + self.bn_ask) / 2

    @property
    def hl_mid(self) -> float:
        return (self.hl_bid + self.hl_ask) / 2

    @property
    def funding_cost_per_hour(self) -> float:
        if self.direction == "HL_CHEAP":
            return self.hl_funding_1h * self.hl_mid - self.bn_funding_1h * self.bn_mid
        else:
            return self.bn_funding_1h * self.bn_mid - self.hl_funding_1h * self.hl_mid

    @property
    def breakeven_hours(self) -> float | None:
        cost = self.funding_cost_per_hour
        if cost <= 0:
            return None
        spread_profit = abs(self.spread)
        if spread_profit == 0:
            return 0.0
        return spread_profit / cost


class SpreadMonitor:
    """Fetches price snapshots. Alert logic is now in TelegramAlertBot (per-user)."""

    def __init__(self, binance: BinanceClient, hyperliquid: HyperliquidClient):
        self.binance = binance
        self.hyperliquid = hyperliquid
        self._init_csv()

    def _init_csv(self):
        if not os.path.exists(SPREAD_LOG_FILE):
            with open(SPREAD_LOG_FILE, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "timestamp", "pair", "bn_bid", "bn_ask", "hl_bid", "hl_ask",
                    "spread", "spread_pct", "direction", "bn_funding_1h", "hl_funding_1h",
                ])

    def _log_csv(self, snap: SpreadSnapshot):
        try:
            with open(SPREAD_LOG_FILE, "a", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([
                    snap.timestamp, snap.pair_name, snap.bn_bid, snap.bn_ask,
                    snap.hl_bid, snap.hl_ask, snap.spread, snap.spread_pct,
                    snap.direction, snap.bn_funding_1h, snap.hl_funding_1h,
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

        bn_book, hl_book = await asyncio.gather(
            self.binance.get_best_prices(bn_symbol),
            self.hyperliquid.get_best_prices(hl_coin, hl_dex),
        )

        if bn_book is None or hl_book is None:
            logger.warning("Could not fetch prices for %s: BN=%s HL=%s",
                           pair_name, bn_book, hl_book)
            return None

        bn_bid, bn_ask = bn_book["bestBid"], bn_book["bestAsk"]
        hl_bid, hl_ask = hl_book["bestBid"], hl_book["bestAsk"]

        hl_cheap_spread = bn_bid - hl_ask
        hl_expensive_spread = hl_bid - bn_ask

        if hl_cheap_spread > hl_expensive_spread:
            direction = "HL_CHEAP"
            spread = hl_cheap_spread
        else:
            direction = "HL_EXPENSIVE"
            spread = hl_expensive_spread

        bn_mid = (bn_bid + bn_ask) / 2
        spread_pct = (spread / bn_mid) * 100 if bn_mid != 0 else 0

        bn_funding_info, hl_funding_info = await asyncio.gather(
            self.binance.get_funding_rate(bn_symbol),
            self.hyperliquid.get_funding_rate(hl_coin, hl_dex),
        )

        bn_funding_4h = bn_funding_info["lastFundingRate"] if bn_funding_info else 0.0
        bn_funding_1h = bn_funding_4h / 4.0
        hl_funding_1h = hl_funding_info["funding"] if hl_funding_info else 0.0

        snapshot = SpreadSnapshot(
            pair_name=pair_name,
            bn_bid=bn_bid,
            bn_ask=bn_ask,
            hl_bid=hl_bid,
            hl_ask=hl_ask,
            spread=spread,
            spread_pct=spread_pct,
            bn_funding_1h=bn_funding_1h,
            hl_funding_1h=hl_funding_1h,
            direction=direction,
        )

        self._log_csv(snapshot)
        return snapshot
