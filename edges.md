# Funding Arb — Edges Ranked by $/Day Impact

Every strategy tweak here stacks multiplicatively on the base delta-neutral position. This file is the "why" behind every phase in `plan.md` and every threshold in `config.py`. Anything not on this list is not a real edge — do not build for it.

## Edge 1 — Base funding collection (the floor)
**Mechanism:** long spot + short perp, same notional, collect funding each cycle.
**Yield range:** 8–15% APR on BTC/ETH in normal markets; 0–5% in bear/choppy.
**Scales with:** capital, linearly.
**Bottleneck:** fee drag. A $100 position round-trip on Bybit (0.075% taker × 4 fills × 2 legs) costs ~$0.60. Break-even = funding must exceed ~0.015% per cycle. See `strategy_math.md`.
**Status:** Phase 2–3. Mandatory foundation.

## Edge 2 — Venue selection / funding dispersion
**Mechanism:** the same coin can fund at wildly different rates across Bybit / Hyperliquid / Kraken. Always short on the highest-funding venue, long spot on the cheapest.
**Yield lift:** +5–15% APR on majors, +30–100% on alts where HL often prints 0.05–0.15% per hour vs Bybit's 0.01% per 8h.
**Scales with:** number of venues wired up, breadth of symbol coverage.
**Bottleneck:** capital split across venues (can't short on HL with Bybit collateral). Need ≥2 exchange balances maintained.
**Status:** Phase 2 (monitor dispersion from day 1), trade in Phase 3.

## Edge 3 — Leverage on the short (perp) leg
**Mechanism:** spot leg is 1x (can't leverage without borrow). Short perp leg at 3–5x means only ~$1 of margin backs $4 of short — same delta-neutral exposure, but now 80% of capital earns funding through the spot leg *and* the remaining 20% is deployed as perp collateral.
**Yield lift:** 1.3–1.8x at 3x leverage on majors. Non-linear above 4x because liq distance shrinks.
**Scales with:** exchange max leverage; liquidation buffer you're willing to run.
**Bottleneck:** liquidation on a 25%+ adverse move (at 4x). Manageable on majors, deadly on alts.
**Status:** Phase 3. Never without margin-health monitor live.

## Edge 4 — Alt rotation (the real $/day driver above $10K capital)
**Mechanism:** scan all perps with funding > 0.05% / 8h (or HL > 0.01%/hr ≈ 87% APR). Open delta-neutral, hold until funding falls below threshold or 6h max, rotate.
**Yield range:** 50–200% APR windows, often on new listings or memecoin hype cycles.
**Scales with:** how many symbols you can monitor, how fast you can enter, spot liquidity depth.
**Bottleneck:** (a) spot liquidity for the alt — can be thin or nonexistent; (b) funding flips within one cycle; (c) exchange delist risk; (d) spot/perp basis divergence on illiquid pairs.
**Status:** Phase 5. Paper-trade for 2 weeks first. Cap any single alt at 15% of capital.

## Edge 5 — Pre-funding entry / post-funding exit ("funding snipe")
**Mechanism:** enter delta-neutral ~15–30 min before funding timestamp, exit ~15–30 min after. Capture one funding payment without the full hold cost. On Hyperliquid's 1h cadence this cycles 24x/day.
**Yield lift:** depends on fee structure. Only profitable if maker rebates or tier discounts push round-trip cost below the single-cycle funding payment. On HL (maker 0.01% × 4 fills = 0.04% round trip) you need funding ≥ 0.04%/cycle. On Bybit with taker fees, not worth it.
**Scales with:** automation latency, maker fill reliability.
**Bottleneck:** maker orders don't always fill. Taker fallback usually kills the edge.
**Status:** Phase 4+. Requires maker-first executor. Do not attempt manually.

## Edge 6 — Maker-only execution
**Mechanism:** post-only limit orders on both legs. Bybit pays maker rebate (-0.025%); HL maker fee is 0.01% (~3x cheaper than taker). Round-trip cost drops 60–80%.
**Yield lift:** +2–5% APR on the base position; enables Edge 5.
**Scales with:** everything (multiplicative with every other edge).
**Bottleneck:** adverse selection. If the maker order fills, price is moving against you. Partial fills leave you delta-exposed.
**Status:** Phase 3 executor should be maker-first with a 60s timeout → taker fallback.

## Edge 7 — Cross-venue basis overlay
**Mechanism:** when perp A trades >0.2% premium to perp B on the same underlying, short A / long B on top of the base position. Rare but printing when it happens.
**Yield range:** episodic; a few bp per event, 10–30 events/month on volatile weeks.
**Scales with:** symbol breadth, capital at each venue.
**Bottleneck:** requires capital idle at both venues waiting for the trigger.
**Status:** Phase 6 / backlog. Not the main show.

## Edge 8 — Negative funding (short spot, long perp)
**Mechanism:** when funding flips negative (perps below spot, bearish), shorts pay longs. Inverse setup: borrow spot to short, long perp.
**Yield range:** episodic bear-market edge, 10–30% APR windows.
**Scales with:** availability of spot borrow. Bybit spot margin and Kraken margin both support this.
**Bottleneck:** spot borrow costs eat the edge on majors. Only works when |negative funding| > borrow rate.
**Status:** Phase 6 / backlog. Nice optionality but adds complexity.

## What we are NOT doing (and why)
- **Unhedged directional trades** — not arb, not the mandate.
- **Triangular / DEX arb** — different latency regime, different stack.
- **MEV / sandwich** — illegal-adjacent, wrong infra.
- **Liquidation hunting** — high variance, needs its own book.
- **Options-based funding substitutes** — higher complexity, lower edge density at this size.

## Stacked expected yield (realistic, $5K deployed)

| Config | Est APR | $/day | Notes |
|---|---|---|---|
| Edge 1 only, majors | 10% | $1.40 | Week 1–2 floor |
| 1 + 2 (venue picking) | 14% | $1.90 | Week 2 target |
| 1 + 2 + 3 (3x lev) | 22% | $3.00 | Week 3 target |
| 1 + 2 + 3 + 6 (maker) | 26% | $3.60 | Week 3–4 |
| + Edge 4 (alt rotation) | 50–80% | $7–11 | Week 5+ |
| + Edge 5 (snipe on HL) | 60–100% | $8–14 | Week 6+ |
| All stacked, $50K cap | 60–100% | $80–140 | Only after 2mo stable |

$100/day is a $50K-capital outcome with all edges live. Don't lie to yourself about smaller numbers.
