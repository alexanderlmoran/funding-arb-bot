"""Exchange fee constants and derived round-trip cost helpers.

Single source of truth for every threshold that depends on fees. All values
are expressed as fractions (0.001 = 0.1% = 10 bps). Sources are cited next
to each constant; update here first, `strategy_math.md` §1 second.
"""
from __future__ import annotations


# ---- Spot taker/maker fees (one-side, per fill) ----------------------------
# Bybit spot: 0.1% / 0.1% (no maker rebate on spot)
# Source: https://www.bybit.com/en/help-center/article/Trading-Fee-Structure
BYBIT_SPOT_TAKER = 0.0010
BYBIT_SPOT_MAKER = 0.0010

# Kraken Pro spot: tier 0 is 0.26% / 0.16%. Using tier 0 as pessimistic default.
# Source: https://www.kraken.com/features/fee-schedule
KRAKEN_SPOT_TAKER = 0.0026
KRAKEN_SPOT_MAKER = 0.0016

# Hyperliquid has no spot (perp-only). Spot leg must be on Bybit or Kraken.


# ---- Perp taker/maker fees (one-side, per fill) ----------------------------
# Bybit USDT-perp: 0.075% / -0.025% (negative = maker rebate)
# Source: https://www.bybit.com/en/help-center/article/Trading-Fee-Structure
BYBIT_PERP_TAKER = 0.00075
BYBIT_PERP_MAKER = -0.00025

# Hyperliquid perp: 0.035% / 0.01%. No rebate.
# Source: https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees
HL_PERP_TAKER = 0.00035
HL_PERP_MAKER = 0.00010


# ---- Round-trip helpers ----------------------------------------------------
# A delta-neutral cycle = 4 fills (open spot, open perp, close spot, close perp).
# round_trip = 2 * (spot_side_fee + perp_side_fee)
# "mode" selects taker/maker uniformly across both legs; mixed modes are
# composed explicitly where needed (e.g. HL taker-perp + Bybit maker-spot).

def round_trip_fee_pct(
    spot_venue: str,
    perp_venue: str,
    spot_mode: str = "taker",
    perp_mode: str = "taker",
) -> float:
    """Total fee drag for one open+close cycle, as a fraction of notional."""
    spot = _spot_fee(spot_venue, spot_mode)
    perp = _perp_fee(perp_venue, perp_mode)
    return 2.0 * (spot + perp)


def _spot_fee(venue: str, mode: str) -> float:
    key = (venue.lower(), mode.lower())
    table = {
        ("bybit", "taker"): BYBIT_SPOT_TAKER,
        ("bybit", "maker"): BYBIT_SPOT_MAKER,
        ("kraken", "taker"): KRAKEN_SPOT_TAKER,
        ("kraken", "maker"): KRAKEN_SPOT_MAKER,
    }
    if key not in table:
        raise ValueError(f"unknown spot venue/mode: {venue}/{mode}")
    return table[key]


def _perp_fee(venue: str, mode: str) -> float:
    key = (venue.lower(), mode.lower())
    table = {
        ("bybit", "taker"): BYBIT_PERP_TAKER,
        ("bybit", "maker"): BYBIT_PERP_MAKER,
        ("hyperliquid", "taker"): HL_PERP_TAKER,
        ("hyperliquid", "maker"): HL_PERP_MAKER,
    }
    if key not in table:
        raise ValueError(f"unknown perp venue/mode: {venue}/{mode}")
    return table[key]


def break_even_cycles(
    round_trip: float, funding_rate_per_cycle: float
) -> float:
    """How many funding cycles must be collected to offset round-trip fees."""
    if funding_rate_per_cycle <= 0:
        return float("inf")
    return round_trip / funding_rate_per_cycle
