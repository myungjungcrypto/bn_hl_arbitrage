from __future__ import annotations

import asyncio
import csv
import os
import time
import logging
from dataclasses import dataclass, field

from config import PAIRS
from exchanges.hyperliquid_client import HyperliquidClient

logger = logging.getLogger(__name__)

SPREAD_LOG_FILE = "spread_log.csv"


@dataclass
class SpreadSnapshot:
    pair_name: str
    cex_label: str
    cex_bid: float
    cex_ask: float
    hl_bid: float
    hl_ask: float
    spread: float
    spread_pct: float
    cex_funding_1h: float
    hl_funding_1h: float
    direction: str = ""
    timestamp: float = field(default_factory=time.time)

    @property
    def signal_text(self) -> str:
        if self.direction == "HL_EXPENSIVE":
            return f"HL 숏 + {self.cex_label} 롱"
        return f"HL 롱 + {self.cex_label} 숏"

    @property
    def cex_mid(self) -> float:
        return (self.cex_bid + self.cex_ask) / 2

    @property
    def hl_mid(self) -> float:
        return (self.hl_bid + self.hl_ask) / 2

    @property
    def funding_cost_per_hour(self) -> float:
        if self.direction == "HL_CHEAP":
            return self.hl_funding_1h * self.hl_mid - self.cex_funding_1h * self.cex_mid
        else:
            return self.cex_funding_1h * self.cex_mid - self.hl_funding_1h * self.hl_mid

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

    def __init__(self, clients: dict, hyperliquid: HyperliquidClient):
        self.clients = clients  # {"binance": BinanceClient, "bybit": BybitClient}
        self.hyperliquid = hyperliquid
        self.funding_intervals: dict[tuple[str, str], int] = {}
        self._init_csv()

    async def refresh_funding_intervals(self) -> None:
        """Re-query every CEX for funding interval. On per-exchange failure,
        keep the existing cached value for that exchange's symbols; never zero out.
        """
        binance_symbols = {p["cex_symbol"] for p in PAIRS.values() if p["cex"] == "binance"}
        bybit_symbols = [p["cex_symbol"] for p in PAIRS.values() if p["cex"] == "bybit"]

        tasks = []
        binance_client = self.clients.get("binance")
        bybit_client = self.clients.get("bybit")

        if binance_client is not None and binance_symbols:
            tasks.append(("binance_map", binance_client.get_funding_interval_hours_map()))
        for sym in bybit_symbols:
            if bybit_client is not None:
                tasks.append((("bybit", sym), bybit_client.get_funding_interval_hours(sym)))

        results = await asyncio.gather(*(t[1] for t in tasks), return_exceptions=True)

        updates: dict[tuple[str, str], int] = {}
        for (tag, _), res in zip(tasks, results):
            if tag == "binance_map":
                if isinstance(res, Exception) or res is None:
                    logger.warning("Binance fundingInfo fetch failed; keeping cached intervals")
                    continue
                for sym in binance_symbols:
                    updates[("binance", sym)] = res.get(sym, 8)  # 8h default for missing symbols
            else:
                cex_key, sym = tag
                if isinstance(res, Exception) or res is None:
                    logger.warning("Bybit fundingInterval %s fetch failed; keeping cached value", sym)
                    continue
                updates[(cex_key, sym)] = res

        for key, new_hours in updates.items():
            prev = self.funding_intervals.get(key)
            if prev is None:
                logger.info("Funding interval initialized: %s:%s = %dh", key[0], key[1], new_hours)
            elif prev != new_hours:
                logger.warning(
                    "Funding interval CHANGED: %s:%s %dh -> %dh",
                    key[0], key[1], prev, new_hours,
                )
            self.funding_intervals[key] = new_hours

    def _init_csv(self):
        if not os.path.exists(SPREAD_LOG_FILE):
            with open(SPREAD_LOG_FILE, "w", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "timestamp", "pair", "cex_label", "cex_bid", "cex_ask",
                    "hl_bid", "hl_ask", "spread", "spread_pct", "direction",
                    "cex_funding_1h", "hl_funding_1h",
                ])

    def _log_csv(self, snap: SpreadSnapshot):
        try:
            with open(SPREAD_LOG_FILE, "a", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([
                    snap.timestamp, snap.pair_name, snap.cex_label,
                    snap.cex_bid, snap.cex_ask,
                    snap.hl_bid, snap.hl_ask, snap.spread, snap.spread_pct,
                    snap.direction, snap.cex_funding_1h, snap.hl_funding_1h,
                ])
        except Exception as e:
            logger.error("CSV write error: %s", e)

    async def get_snapshot(self, pair_name: str) -> SpreadSnapshot | None:
        pair = PAIRS.get(pair_name)
        if not pair:
            return None

        cex_key = pair["cex"]
        cex_client = self.clients.get(cex_key)
        if cex_client is None:
            logger.error("No client for CEX: %s", cex_key)
            return None

        cex_symbol = pair["cex_symbol"]
        hl_coin = pair["hl_coin"]
        hl_dex = pair["hl_dex"]
        cex_label = pair["cex_label"]

        cex_book, hl_book = await asyncio.gather(
            cex_client.get_best_prices(cex_symbol),
            self.hyperliquid.get_best_prices(hl_coin, hl_dex),
        )

        if cex_book is None or hl_book is None:
            logger.warning("Could not fetch prices for %s: CEX=%s HL=%s",
                           pair_name, cex_book, hl_book)
            return None

        cex_bid, cex_ask = cex_book["bestBid"], cex_book["bestAsk"]
        hl_bid, hl_ask = hl_book["bestBid"], hl_book["bestAsk"]

        hl_cheap_spread = cex_bid - hl_ask
        hl_expensive_spread = hl_bid - cex_ask

        if hl_cheap_spread > hl_expensive_spread:
            direction = "HL_CHEAP"
            spread = hl_cheap_spread
        else:
            direction = "HL_EXPENSIVE"
            spread = hl_expensive_spread

        cex_mid = (cex_bid + cex_ask) / 2
        spread_pct = (spread / cex_mid) * 100 if cex_mid != 0 else 0

        cex_funding_info, hl_funding_info = await asyncio.gather(
            cex_client.get_funding_rate(cex_symbol),
            self.hyperliquid.get_funding_rate(hl_coin, hl_dex),
        )

        funding_interval = self.funding_intervals.get((cex_key, cex_symbol), 8)
        cex_funding_raw = cex_funding_info["lastFundingRate"] if cex_funding_info else 0.0
        cex_funding_1h = cex_funding_raw / funding_interval
        hl_funding_1h = hl_funding_info["funding"] if hl_funding_info else 0.0

        snapshot = SpreadSnapshot(
            pair_name=pair_name,
            cex_label=cex_label,
            cex_bid=cex_bid,
            cex_ask=cex_ask,
            hl_bid=hl_bid,
            hl_ask=hl_ask,
            spread=spread,
            spread_pct=spread_pct,
            cex_funding_1h=cex_funding_1h,
            hl_funding_1h=hl_funding_1h,
            direction=direction,
        )

        self._log_csv(snapshot)
        return snapshot
