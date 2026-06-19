# Funding-Rate Arbitrage Bot — Plan

Companion docs:
- `edges.md` — ranked edges and expected yield by configuration
- `strategy_math.md` — break-even, sizing, threshold formulas
- `risks.md` — risk inventory and kill-switch hierarchy
- `infrastructure.md` — stack, exchanges, ops
- `task.md` — concrete task list by week

## Strategy (one sentence)
Hold spot long + perp short delta-neutral, always routed to the highest-funding venue per symbol; stack leverage on the short leg and rotate capital to where funding is fattest.

## Why this works
Perpetual futures have no expiry. To keep them pegged to spot, exchanges charge a funding rate (every 8h on Bybit/Kraken, every 1h on Hyperliquid). When perps trade above spot, longs pay shorts. A delta-neutral position has zero directional risk and collects the funding. Real $/day comes from (1) picking the right venue, (2) leveraging the short leg, (3) rotating into high-funding alts. See `edges.md` for the full stack.

## Profit-maximization principles
1. **Hyperliquid from day 1.** 8× more funding decisions per day than Bybit. Alt funding 5–20× higher. No KYC delay. See `edges.md` #2, #4.
2. **Leverage the short leg, not the spot leg.** Spot at 1x, perp at 3x → 1.5× effective yield for the same delta exposure. See `strategy_math.md` §2.
3. **Maker-first execution.** Taker fees make small positions unprofitable. See `strategy_math.md` §1.
4. **Rotate to fund.** Don't sit on 10% APR when 60% is printing elsewhere. See `edges.md` #4.
5. **Data before trades.** Every threshold must come from at least 7d of collected funding history, not gut. See Phase 2.
6. **Venue diversification is risk management, not yield.** Never >50% of capital at one venue. See `risks.md` §2.1.

## Honest income math (see `edges.md` for the stack)

### Realistic trajectory ($5K starting capital)
- **Week 1 (manual validation):** 0 $/day (learning)
- **Week 2 (Bybit majors, unleveraged):** $1.40/day @ 10% APR
- **Week 3 (venue picking + 3× short leverage):** $3.00/day @ 22% APR
- **Week 4 (maker-first + Kraken or HL primary):** $3.60/day @ 26% APR
- **Week 6+ (alt rotation live):** $7–11/day @ 50–80% APR
- **Month 3+ ($10K capital, all edges stacked):** $15–25/day

$100/day is a $50K-capital outcome with all edges live and 2+ months of stable operation. Anyone promising more is either lying or blowing up their book.

## Phase roadmap

### Phase 0 — Scaffold (Day 1, DONE when monitor is running)
- `config.py`, `db.py`, `exchanges.py`, `funding_monitor.py`, `main.py` written
- Bybit + Hyperliquid funding feeds live
- SQLite storing funding_history rows every 60s

### Phase 1 — Manual validation (Week 1)
Goal: prove the mechanics work with real money, one position, observe funding cycles on both venues.
- Bybit account funded, manual delta-neutral position $200-500 on BTC
- Hyperliquid account funded (USDC bridged), manual delta-neutral position $200 on SOL (pick whatever funds best at time)
- Observe ≥3 funding payments on Bybit (24h), ≥8 on HL (8h)
- Reconcile P&L: funding received ± basis drift vs projection
- Document exact order flow in `evidence/day3/`

### Phase 2 — Read-only automation + data (Week 1-2)
Goal: build the watcher before the trader; collect 7-14 days of funding history for threshold calibration.
- Bybit: BTC, ETH, SOL, 5-10 top alts (by funding from initial scan)
- Hyperliquid: top 50 symbols by |funding|, refreshed nightly
- SQLite retention: 90 days
- HUD: current funding per symbol per venue, 1h / 24h / 7d / 30d stats, top-funding leaderboard
- Discord alerts on any venue×symbol funding > 0.05%/8h equivalent

### Phase 3 — Automated entry/exit (Week 2-3)
Goal: open and close positions autonomously with safety rails; start leveraged-short on majors.
- Entry rule (base): funding > 0 for 3 consecutive reads, venue picked by max annualized APR across Bybit/HL, notional < 10% of 24h spot volume
- Entry rule (threshold mode, for rotation): funding > 0.03%/cycle for 2 consecutive reads (~0.04%/h on HL ≈ 140% APR)
- Exit rule: funding ≤ 0 for 2 reads, OR cumulative funding collected < projected close cost + 0.1%, OR manual kill
- **Leverage: 3× on short perp from day 1 of Phase 3**, isolated margin, liq distance > 30% always
- Maker-first executor: post-only, 60s timeout, taker fallback
- Delta check: log every 5min, alert > 1%, rebalance if sustained 10min
- Margin health monitor: alert < 30% liq distance, auto-close < 15%
- Kill switches: max daily loss ($25), max position count (3), exchange disconnect > 2min
- Live with **$100 per-position cap** until 50 completed trades with realized ≥ 90% of projected

### Phase 4 — Multi-venue capital allocator (Week 3-4)
Goal: diversify exchange risk, rebalance capital to where funding is best.
- Add Kraken (secondary major venue for reg-safe US fallback)
- Capital allocator: rebalance when venue A's median funding > 2× venue B's over 24h
- Cross-venue delta reconciliation (total long spot across all venues = total short perp)
- Per-venue cap: max 50% of capital
- Scale per-position cap to $500 once Phase 3 clears bar

### Phase 5 — Alt rotation (Week 5+, gated on Phase 3-4 stability)
Goal: chase high-funding windows on alts without blowing up.
- Scanner: top N perps by funding, filtered by min spot 24h volume ($1M floor), filtered by max perp/spot basis (2%)
- Sizing: max 15% of capital on single alt, max 5% of symbol 24h volume
- Entry: funding > 0.03%/cycle AND rising for 2 reads
- Exit: funding < 0.015%/cycle for 2 reads, OR 6h max hold, OR basis drift > 1%
- Paper trade 2 weeks before live
- Per-alt size cap $200 for first month live

### Phase 6 — Overlays (backlog, optional)
- Pre-funding snipe (Edge 5) — only on HL maker-only
- Negative-funding inverse setups (Edge 8) — when majors flip
- Cross-venue basis trades (Edge 7) — episodic

## Kill criteria (see `risks.md` §5 for full hierarchy)
- **Phase 2:** funding data gap > 5 min silent → halt, root-cause before proceeding
- **Phase 3:** realized yield < 50% of projected over 50 trades → stop, don't "tune through it"
- **Phase 4:** any cross-venue delta > 2% → hard close, manual rebalance
- **Phase 5:** any single alt trade loses > 5% of capital → halt rotation, revert to majors only

## Exchange choice (US-accessible)
1. **Bybit** — best perps liquidity, US KYC path; funding every 8h; deepest BTC/ETH/SOL books; strong API. *Primary for majors.*
2. **Hyperliquid** — on-chain, no KYC, US-accessible; funding every **1h**; hundreds of symbols, many at >50% APR; maker 0.01% / taker 0.035%. *Primary for alts + velocity.*
3. **Kraken Pro** — US-regulated; funding every 4h; thinner liquidity. *Regulatory-safe fallback, Phase 4.*
4. **Coinbase International** — newer perps venue; thin. *Skip for now.*
5. **Binance/OKX** — US-restricted. *Skip.*

Starting configuration: **Bybit + Hyperliquid**. Kraken added in Phase 4 only if Bybit shows reg risk.

## What we reuse from solana-micro-sniper
- `replay_v2.py` pattern → `replay.py` (replay funding_history to test thresholds)
- `batch_scorecard.py` pattern → `scorecard.py` (per-trade P&L attribution, 5 components per `strategy_math.md` §8)
- HUD plumbing (`sniper_hud_api.py`) → `hud_api.py`
- Kill-switch discipline and daily loss cap structure

## What's new vs sniper
- CEX + on-chain perp integration (not DEX RPC)
- Funding rate scheduling (8h / 4h / 1h cadences, not per-trade events)
- Margin monitoring (perp liquidation distance)
- Cross-venue position reconciliation
- Leverage math on short leg (sniper was 1x only)

## Success definition
After Phase 4 (week 4): $3–8/day realized on $5K with max drawdown < 3%, zero manual interventions per week. That's the "floor" working. Phase 5 is the yield boost that gets us toward $15–25/day on $10K. Phase 6 is optional optimization.
