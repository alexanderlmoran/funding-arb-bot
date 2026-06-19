"""Runtime configuration. Values come from .env where applicable; defaults encode
the thresholds derived in strategy_math.md. Change thresholds there first, here second."""
import os
from dotenv import load_dotenv

load_dotenv()


# ---- Symbol universe -------------------------------------------------------
# Bybit majors. NOTE: api.bybit.com returns 403 from US residential IPs on all
# hostnames (including testnet) as of 2026-04. Leave empty until deployed to a
# non-US VPS (SG/Tokyo). See risks.md §4.1 and infrastructure.md.
BYBIT_SYMBOLS: list[str] = []
# When VPS is online, restore:
# BYBIT_SYMBOLS = ["BTCUSDT", "ETHUSDT", "SOLUSDT"]

# ---- Poll cadence ----------------------------------------------------------
# 60s gives us 1440 samples/day per HL symbol on a 1h funding cycle — well
# under rate limits and enough resolution to see rates rise/fall intra-cycle.
POLL_INTERVAL_SEC = 60


# ---- Exchange credentials (optional for monitor; required for executor) ----
BYBIT_API_KEY = os.getenv("BYBIT_API_KEY", "")
BYBIT_API_SECRET = os.getenv("BYBIT_API_SECRET", "")
BYBIT_TESTNET = os.getenv("BYBIT_TESTNET", "false").lower() == "true"

KRAKEN_API_KEY = os.getenv("KRAKEN_API_KEY", "")
KRAKEN_API_SECRET = os.getenv("KRAKEN_API_SECRET", "")

HYPERLIQUID_PRIVATE_KEY = os.getenv("HYPERLIQUID_PRIVATE_KEY", "")
HYPERLIQUID_WALLET_ADDRESS = os.getenv("HYPERLIQUID_WALLET_ADDRESS", "")


# ---- Alerts ----------------------------------------------------------------
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")


# ---- Trading thresholds (see strategy_math.md §4) --------------------------
MAX_POSITION_USD = float(os.getenv("MAX_POSITION_USD", "100"))
MAX_CONCURRENT_POSITIONS = int(os.getenv("MAX_CONCURRENT_POSITIONS", "3"))
DAILY_LOSS_CAP_USD = float(os.getenv("DAILY_LOSS_CAP_USD", "25"))

# Per-cycle funding rate floor for threshold-mode entries (alt rotation).
# 0.00015 = 0.015% per cycle ≈ 55% APY on 8h cadence; the break-even for
# Bybit maker (see strategy_math.md §1).
FUNDING_ENTRY_THRESHOLD = float(os.getenv("FUNDING_ENTRY_THRESHOLD", "0.00015"))

# Required liquidation distance (%) on short perp leg. Below this, auto-close.
MIN_LIQ_DISTANCE_PCT = float(os.getenv("MIN_LIQ_DISTANCE_PCT", "30"))

# Short-leg leverage for Phase 3+. 3x per strategy_math.md §2 sweet spot.
SHORT_LEG_LEVERAGE = float(os.getenv("SHORT_LEG_LEVERAGE", "3"))


# ---- Ops -------------------------------------------------------------------
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
DB_PATH = os.getenv("DB_PATH", "./data/funding.db")
HUD_PORT = int(os.getenv("HUD_PORT", "8080"))
