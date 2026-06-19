# Funding Arb — Strategy Math

The formulas that drive every threshold in the codebase. When you want to change a number in `config.py`, change it here first and derive the new value.

**Yield convention:** every rate quoted in this repo is **simple APR** — `rate_per_cycle × cycles_per_year`. No compounding. When a rate looks absurd (MAVIA at 600% APR), remember this is what the rate *would* be if it held for a year; it almost never does. Compounded APY is not computed because holding periods are hours to days, and the compounding assumption would overstate realizable returns.

## 1. Break-even funding rate

Fee constants live in `fees.py` — change them there first, not here. This section
derives the thresholds that depend on them.

A delta-neutral position costs 4 fills to cycle (open spot, open perp, close spot, close perp).

```
round_trip_fee_pct = 2 * (spot_fee + perp_fee)
```

**Bybit taker (spot+perp)**: 2 × (0.1% + 0.075%) = **0.35%** round trip.
**Bybit maker (spot+perp)**: 2 × (0.1% + -0.025%) = **0.15%** round trip.
**HL perp only (spot leg maker on Bybit)**: 2 × (0.1% + 0.035%) = **0.27%** round trip.
**HL maker perp + Bybit maker spot**: 2 × (0.1% + 0.01%) = **0.22%** round trip.

To break even, cumulative funding collected must exceed round_trip_fee_pct.

**Break-even holding time (Bybit taker, 0.01% / 8h funding):**
```
holds_to_break_even = 0.35% / 0.01% = 35 cycles = 35 * 8h = 11.7 days
```

This is why Edge 6 (maker) and Edge 2 (HL venue) matter so much — they cut hold-time-to-profit by 5–20x.

**Minimum funding rate to make snipe (Edge 5) profitable:**
```
min_snipe_funding = round_trip_fee_pct
```
HL maker snipe: 0.02% per cycle = **0.02%/1h = 175% APR**. Only alt rotations hit this.

## 2. Effective yield with leverage on short leg

Long spot 1x, short perp at `L`x leverage, same $ notional on both legs.

```
capital_deployed     = spot_notional + (perp_notional / L)
funding_earned_per_cycle = perp_notional * funding_rate
effective_apr = (funding_rate * cycles_per_year * perp_notional) / capital_deployed
```

Let `spot_notional = perp_notional = N`. Then:

```
capital = N + N/L = N * (1 + 1/L)
yield_multiplier_vs_unleveraged = (1 + 1) / (1 + 1/L) = 2L / (L + 1)
```

| L | Multiplier | Liq distance (naive, full margin) |
|---|---|---|
| 1x | 1.00x | 100% |
| 2x | 1.33x | 50% |
| 3x | 1.50x | 33% |
| 4x | 1.60x | 25% |
| 5x | 1.67x | 20% |
| 10x | 1.82x | 10% |

Diminishing returns above 3x, liquidation risk non-linear. **Sweet spot: 3x** with margin-health monitor demanding liq distance > 30%.

## 3. Position sizing (Kelly-ish, capped)

Kelly for a positive-expectancy, near-zero-variance strategy says "deploy all capital." Funding arb is *not* zero-variance — basis drift and liq events exist. Use a capped fractional approach:

```
max_position_usd = min(
    0.20 * total_capital,           # 20% max single position
    0.10 * symbol_24h_spot_volume,  # don't move the market
    50_000,                          # absolute ceiling for Phase 2–3
)
```

For alt rotation (Edge 4), further cap:
```
max_alt_position_usd = min(
    0.15 * total_capital,
    0.05 * symbol_24h_spot_volume,  # stricter, alts are thinner
)
```

## 4. Entry threshold math

Entry rule is: open position when current funding rate × expected_cycles_held - round_trip_fee > min_profit_per_position.

```
expected_profit_pct = (funding_rate_per_cycle * expected_cycles) - round_trip_fee_pct
```

Solve for entry threshold given expected hold = 3 cycles (24h on Bybit), min profit = 0.1%:

```
funding_threshold = (round_trip_fee_pct + 0.1%) / expected_cycles
                  = (0.15% + 0.1%) / 3   # maker on Bybit
                  = 0.083% / cycle       # too high, rarely triggers
```

With maker + Edge 2 (pick best venue):
```
funding_threshold = (0.05% + 0.1%) / 3 = 0.05% per 8h ≈ 55% APR
```

This is the alt-rotation regime. For base majors (lower funding), the strategy is *hold long-term*, not threshold-enter. Different code path.

**Decision:** two strategies in `strategy.py`:
- `hold_base(symbol)` — BTC/ETH majors, always-on, re-enter on funding > 0 for 3 consecutive reads.
- `rotate_alts(symbol)` — Edge 4, threshold ≥ 0.03%/cycle (~110% APR on HL hourly).

## 5. Liquidation distance (short perp leg)

Isolated margin, short position:
```
liq_price = entry_price * (1 + (1/L) - maintenance_margin_pct)
```

For 3x leverage, 0.5% MMR:
```
liq_price = entry * (1 + 0.333 - 0.005) = entry * 1.328
```
→ **~33% adverse move to liq.** Our threshold is >30% always, so close position at 2.5x leverage-equivalent distance or rebalance.

## 6. Delta drift math

Delta-neutral requires: `spot_qty * spot_price ≈ perp_contracts * perp_mark`.

As prices move, these diverge. Tolerable range:
```
delta_usd = spot_qty * spot_price - perp_contracts * perp_mark
delta_pct = |delta_usd| / position_notional
```

**Alert if delta_pct > 1%. Rebalance perp side if delta_pct > 1% sustained 10min.**

Expected drift on a 5% price move with perfect initial hedge: ~0% (both sides move together). Real drift comes from:
- Different spot/perp prices at entry (basis)
- Partial fills
- Funding payments (perp notional grows/shrinks in USDT terms)

## 7. Funding prediction (for better entries)

Bybit's `fundingRate` field is the rate for the *next* payment, not the current. Hyperliquid publishes `premium` (perp / oracle - 1) which predicts next funding.

Useful signals:
- Rate rising 3 consecutive reads → likely to stay elevated → enter
- Rate > 0 and mark > index > 0.1% → funding will stay positive
- Approaching funding timestamp + rate > threshold + no open position → snipe candidate

## 8. P&L attribution (per closed position)

```
funding_pnl    = Σ (funding_payment_received) over hold
spot_pnl       = (spot_exit - spot_entry) * spot_qty
perp_pnl       = (perp_entry - perp_exit) * perp_qty        # inverted, short
basis_pnl      = spot_pnl + perp_pnl                         # should be ~0 if hedge held
fees_paid      = open_fees + close_fees + any_rebalance_fees
realized_pnl   = funding_pnl + basis_pnl - fees_paid
```

`scorecard.py` must emit all five components per position, not just realized_pnl. If basis_pnl is consistently non-zero, the hedge is broken.

## 9. Daily loss cap sizing

```
daily_loss_cap = min(
    0.005 * total_capital,   # 0.5% of capital
    50,                       # $ floor in early phases
)
```

At $5K capital: $25 daily cap. When hit, halt new entries, let existing positions breathe.

## 10. Sanity checks (run nightly)

- Every open position: spot_qty × spot_price vs perp_notional → delta < 1%.
- Total funding_pnl in DB == sum of funding payments in exchange ledger.
- No funding_history gap > 5 min.
- Every rebalance event has a reason logged.
- Every manual intervention has a postmortem entry within 24h.
