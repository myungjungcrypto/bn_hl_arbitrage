import os
from dotenv import load_dotenv

load_dotenv()

# Telegram
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# Ticker mappings: composite key "CEX:COMMODITY" -> config
PAIRS = {
    "BN:WTI": {
        "cex": "binance",
        "cex_symbol": "CLUSDT",
        "hl_coin": "xyz:CL",
        "hl_dex": "xyz",
        "cex_label": "Binance",
        "funding_interval": 4,
    },
    "BN:BRENT": {
        "cex": "binance",
        "cex_symbol": "BZUSDT",
        "hl_coin": "xyz:BRENTOIL",
        "hl_dex": "xyz",
        "cex_label": "Binance",
        "funding_interval": 4,
    },
    "BB:WTI": {
        "cex": "bybit",
        "cex_symbol": "CLUSDT",
        "hl_coin": "xyz:CL",
        "hl_dex": "xyz",
        "cex_label": "Bybit",
        "funding_interval": 8,
    },
    "BB:BRENT": {
        "cex": "bybit",
        "cex_symbol": "BZUSDT",
        "hl_coin": "xyz:BRENTOIL",
        "hl_dex": "xyz",
        "cex_label": "Bybit",
        "funding_interval": 8,
    },
}

# Spread thresholds (USD) - alert when |spread| exceeds this
WTI_SPREAD_THRESHOLD = float(os.getenv("WTI_SPREAD_THRESHOLD", "0.50"))
BRENT_SPREAD_THRESHOLD = float(os.getenv("BRENT_SPREAD_THRESHOLD", "0.50"))

SPREAD_THRESHOLDS = {
    "BN:WTI": WTI_SPREAD_THRESHOLD,
    "BN:BRENT": BRENT_SPREAD_THRESHOLD,
    "BB:WTI": float(os.getenv("BB_WTI_SPREAD_THRESHOLD", str(WTI_SPREAD_THRESHOLD))),
    "BB:BRENT": float(os.getenv("BB_BRENT_SPREAD_THRESHOLD", str(BRENT_SPREAD_THRESHOLD))),
}

# Polling
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "10"))

# Alert cooldown per pair (seconds)
ALERT_COOLDOWN = int(os.getenv("ALERT_COOLDOWN", "300"))

# API endpoints
BINANCE_FUTURES_BASE = "https://fapi.binance.com"
HYPERLIQUID_API_BASE = "https://api.hyperliquid.xyz"
BYBIT_BASE = "https://api.bybit.com"
