import os
from dotenv import load_dotenv

load_dotenv()

# Telegram
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# Ticker mappings: (binance_symbol, hyperliquid_coin)
PAIRS = {
    "WTI": {
        "binance": "CLUSDT",
        "hl_coin": "CL",
        "hl_builder": "xyz",
    },
    "BRENT": {
        "binance": "BZUSDT",
        "hl_coin": "BRENTOIL",
        "hl_builder": "xyz",
    },
}

# Spread thresholds (USD) - alert when |spread| exceeds this
WTI_SPREAD_THRESHOLD = float(os.getenv("WTI_SPREAD_THRESHOLD", "0.50"))
BRENT_SPREAD_THRESHOLD = float(os.getenv("BRENT_SPREAD_THRESHOLD", "0.50"))

SPREAD_THRESHOLDS = {
    "WTI": WTI_SPREAD_THRESHOLD,
    "BRENT": BRENT_SPREAD_THRESHOLD,
}

# Polling
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL", "10"))

# Alert cooldown per pair (seconds)
ALERT_COOLDOWN = int(os.getenv("ALERT_COOLDOWN", "300"))

# API endpoints
BINANCE_FUTURES_BASE = "https://fapi.binance.com"
HYPERLIQUID_API_BASE = "https://api.hyperliquid.xyz"
