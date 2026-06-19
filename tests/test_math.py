"""Pure-math tests. Formulas here MUST match strategy_math.md exactly.

If a test fails, either (a) the code drifted from the doc and you need to
fix the code, or (b) the doc was updated without syncing — fix whichever
side is out of date, not the test.
"""
from __future__ import annotations
import math

import pytest

import fees
from exchanges import annualize, HOURS_PER_YEAR


# ============================================================================
# annualize() — strategy_math.md §1 implicit, §2 explicit use
# ============================================================================

def test_annualize_1h_cycle_is_8760x():
    # 0.01% per 1h cycle → 87.6% simple APR
    assert annualize(0.0001, 1.0) == pytest.approx(0.876, rel=1e-9)


def test_annualize_8h_cycle_is_1095x():
    # 0.01% per 8h cycle → 10.95% simple APR
    assert annualize(0.0001, 8.0) == pytest.approx(0.1095, rel=1e-9)


def test_annualize_scales_linearly_with_rate():
    base = annualize(0.0001, 1.0)
    assert annualize(0.0002, 1.0) == pytest.approx(2 * base)
    assert annualize(0.0005, 1.0) == pytest.approx(5 * base)


def test_hours_per_year_constant():
    assert HOURS_PER_YEAR == 365 * 24


# ============================================================================
# Leverage yield multiplier — strategy_math.md §2
# ============================================================================

def yield_multiplier(L: float) -> float:
    """2L / (L+1) — the doc's closed form for capital efficiency gain."""
    return (2 * L) / (L + 1)


@pytest.mark.parametrize("L,expected", [
    (1, 1.00),
    (2, 1.333333),
    (3, 1.50),
    (4, 1.60),
    (5, 1.666667),
    (10, 1.818182),
])
def test_leverage_multiplier_matches_doc_table(L, expected):
    assert yield_multiplier(L) == pytest.approx(expected, abs=1e-4)


def test_leverage_multiplier_asymptote():
    # lim L→∞ of 2L/(L+1) = 2
    assert yield_multiplier(1e6) == pytest.approx(2.0, abs=1e-4)


# ============================================================================
# fees.py round-trip costs — strategy_math.md §1
# ============================================================================

def test_bybit_taker_round_trip():
    # 2 × (0.1% + 0.075%) = 0.35%
    rt = fees.round_trip_fee_pct("bybit", "bybit", "taker", "taker")
    assert rt == pytest.approx(0.0035, abs=1e-9)


def test_bybit_maker_round_trip():
    # 2 × (0.1% + -0.025%) = 0.15%
    rt = fees.round_trip_fee_pct("bybit", "bybit", "maker", "maker")
    assert rt == pytest.approx(0.0015, abs=1e-9)


def test_hl_perp_bybit_spot_taker_perp_maker_spot_round_trip():
    # Spot leg maker on Bybit, perp taker on HL = 2 × (0.1% + 0.035%) = 0.27%
    rt = fees.round_trip_fee_pct(
        spot_venue="bybit", perp_venue="hyperliquid",
        spot_mode="maker", perp_mode="taker",
    )
    assert rt == pytest.approx(0.0027, abs=1e-9)


def test_hl_maker_both_round_trip():
    # Spot maker on Bybit, perp maker on HL = 2 × (0.1% + 0.01%) = 0.22%
    rt = fees.round_trip_fee_pct(
        spot_venue="bybit", perp_venue="hyperliquid",
        spot_mode="maker", perp_mode="maker",
    )
    assert rt == pytest.approx(0.0022, abs=1e-9)


def test_unknown_venue_raises():
    with pytest.raises(ValueError):
        fees.round_trip_fee_pct("binance", "bybit")
    with pytest.raises(ValueError):
        fees.round_trip_fee_pct("bybit", "ftx")


# ============================================================================
# Break-even hold time — strategy_math.md §1 worked example
# ============================================================================

def test_break_even_bybit_taker_matches_doc():
    # 0.35% round trip / 0.01% per 8h cycle = 35 cycles = 11.67 days
    rt = fees.round_trip_fee_pct("bybit", "bybit", "taker", "taker")
    cycles = fees.break_even_cycles(rt, 0.0001)
    assert cycles == pytest.approx(35.0, abs=0.5)
    days = cycles * 8 / 24
    assert days == pytest.approx(11.67, abs=0.1)


def test_break_even_zero_funding_is_infinite():
    assert math.isinf(fees.break_even_cycles(0.0035, 0.0))
    assert math.isinf(fees.break_even_cycles(0.0035, -0.0001))


# ============================================================================
# Snipe minimum funding — strategy_math.md §1
# ============================================================================

def test_hl_maker_snipe_threshold():
    # HL maker round-trip 0.22% assumes spot+perp both maker.
    # Perp-only round trip (if spot leg is ignored because of separate rotation)
    # would be 2 × 0.01% = 0.02%. Verify the perp-only calc separately.
    perp_only = 2 * fees.HL_PERP_MAKER
    assert perp_only == pytest.approx(0.0002, abs=1e-9)
