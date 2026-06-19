# Funding Arb — Task List

Status legend: `[ ]` todo · `[~]` in progress · `[x]` done · `[!]` blocked

Reference docs: `plan.md`, `edges.md`, `strategy_math.md`, `risks.md`, `infrastructure.md`.

## Phase 0 — Scaffold (Day 0, today)
- [x] Write `plan.md`, `edges.md`, `strategy_math.md`, `risks.md`
- [x] Write `config.py`, `db.py`, `exchanges.py`, `funding_monitor.py`, `main.py`
- [x] Write `scripts/analyze_funding.py`
- [ ] `python3.11 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`
- [ ] Copy `.env.example` → `.env`, leave Bybit/Kraken keys blank for now (monitor uses public endpoints only)
- [ ] `python main.py` — confirm rows flowing to `data/funding.db`
- [ ] Let it run 2h, verify `python scripts/analyze_funding.py` shows reasonable top-APR list

## Phase 1 — Manual validation (Week 1)

### Day 1 (tomorrow)
- [ ] Create Bybit account (or verify existing KYC status); enable 2FA (authenticator, not SMS)
- [ ] Bridge $200-500 USDC to Hyperliquid (no KYC needed; fund via Arbitrum bridge)
- [ ] Fund $200-500 USDT to Bybit for manual test position
- [ ] Generate Bybit API keys: **read-only key first** for monitor; trade key later with withdrawal disabled + IP whitelist
- [ ] Read Bybit funding docs: https://bybit-exchange.github.io/docs/v5/market/history-fund-rate
- [ ] Read Hyperliquid API docs: https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api
- [ ] Populate `.env` with Bybit read-only key; leave HL empty (monitor uses public endpoints)

### Day 2
- [x] Verify `funding_monitor.py` has collected ≥24h of data across Bybit + HL — 25h of HL data as of 2026-04-24 00:10 UTC; Bybit blocked (see risks.md §4.1)
- [x] Run `scripts/analyze_funding.py --window 24h`; note top-10 funding symbols on each venue — top HL 24h: MAVIA 630%, PURR 242%, ZEREBRO 218%, GRIFFAIN 172%, ZORA 115%, STBL 93%, PROMPT 65%, XMR 65%, VINE 64%, BSV 62%
- [x] Spot-check: do HL alt funding rates look 5-20× Bybit majors? (sanity check on data collection) — alt/major ratio is 6–60× (alts 60-600% APR vs majors 7-11% APR); matches hypothesis
- [ ] Add 5-10 top-funding alts to `config.BYBIT_SYMBOLS` if they exist on Bybit — deferred until Bybit geo unblock (VPS)
- [x] Fix sample uniformity: dropped `HYPERLIQUID_TRACK_TOP_N` truncation; monitor now stores all HL symbols so per-symbol p75/p90 calibration is unbiased (was: tail symbols like HMSTR got 5 samples/24h)

### Day 3 — first live delta-neutral
- [ ] Manual position on Bybit: buy $200 spot BTC + short $200 BTC perp at **1x leverage** (baseline, no leverage yet)
- [ ] Manual position on Hyperliquid: pick symbol with funding > 0.01%/h from collected data; spot leg on Bybit, short perp on HL with same $ notional
- [ ] Screenshot all order confirmations → `evidence/day3/`
- [ ] Log in `positions.jsonl` manually (timestamp, venue, symbol, side, qty, price, fee)
- [ ] Note wall-clock time of next funding on each venue

### Day 4-5
- [ ] Observe ≥3 funding payments on Bybit position (24h) and ≥8 on HL position (8h)
- [ ] Close positions; reconcile per `strategy_math.md` §8 (funding + spot_pnl + perp_pnl - fees)
- [ ] Compare realized vs projected. Within ±20%? Note basis drift magnitude.
- [ ] Write `evidence/manual_test_postmortem.md` — surprises, gotchas, exact fee figures observed
- [ ] **Decision gate:** reconciled yield within ±20% → proceed to Phase 2 automation. Otherwise debug before building more.

### Day 6-7
- [ ] Build `hud_api.py` FastAPI skeleton: `/` shows current funding rates + 1h / 24h / 7d avg across tracked symbols per venue
- [ ] Funding rate sparkline per symbol (24h)
- [ ] Top-funding leaderboard (sort by annualized APR)
- [ ] Update `infrastructure.md` "observed limits" section with actual rate-limit data from Week 1

## Phase 2 — Extended data collection + threshold calibration (Week 2)
- [ ] Discord webhook wired up (`alerts.py`); send alert on any symbol × venue funding > 0.05%/8h equivalent
- [ ] After 7 days of data: compute per-symbol median / p75 / p90 funding; write to `data/thresholds.json`
- [ ] Use `replay.py` to walk funding history, simulate threshold-based entry signals, tune
- [ ] Docs: update `strategy_math.md` §4 with observed thresholds (replace estimates with measurements)

## Phase 3 — Automated entry/exit (Week 2-3)
Goal: first live automated trading with **3× leverage on short perp from day 1**.
- [ ] `strategy.py` — pure functions: `base_hold(history)` and `rotate_threshold(history)` → signal | None
- [ ] `positions.py` — state machine: pending_open → open → pending_close → closed
- [ ] `executor.py`:
  - [ ] Paper mode first (logs "would open $X spot + $X perp at Yx leverage on venue Z")
  - [ ] Maker-first: post-only limit at mid ± 0.02%, 60s timeout, taker fallback if not filled
  - [ ] Leverage: 3× isolated margin on perp short, 1x spot
  - [ ] Partial-fill recovery: retry missing leg 3x, close filled leg if still failing
- [ ] Paper trade 48h; verify signal frequency and quality match expectations from replay
- [ ] Switch to live with **$100 per-position cap**
- [ ] `monitors.py`:
  - [ ] Delta drift monitor (alert > 1%, rebalance > 1% sustained 10min)
  - [ ] Liq distance monitor (alert < 30%, auto-close < 15%)
  - [ ] Funding-flip watcher (exit when funding ≤ 0 for 2 reads)
  - [ ] Basis-drift watcher (exit when cumulative basis_pnl < -1%)
- [ ] Kill switches wired to both alerts and actions:
  - [ ] Daily loss cap hit → halt new entries
  - [ ] Exchange disconnect > 2min → halt
  - [ ] Data gap > 5min → halt
  - [ ] Manual kill switch: `./scripts/panic.sh` closes all positions

## Phase 4 — Multi-venue + scaling (Week 3-4)
- [ ] Add Kraken Pro as tertiary venue (reg-safe fallback)
- [ ] `allocator.py` — move capital to highest-median-funding venue when ratio > 2× sustained 24h
- [ ] Cross-venue delta reconciliation (total long spot == total short perp globally)
- [ ] Scorecard: attribution per position (funding, fees, basis_pnl, slippage)
- [ ] Scale per-position cap to $500 after 50 Phase-3 trades clear >90% realized yield

## Phase 5 — Alt rotation (Week 5+, gated)
- [ ] `alt_scanner.py` — top N perps by funding, filtered by min spot 24h volume ($1M) and max basis (2%)
- [ ] Alt entry: funding > 0.03%/cycle AND rising for 2 reads
- [ ] Alt exit: funding < 0.015%/cycle for 2 reads, OR 6h max hold, OR basis drift > 1%
- [ ] Paper-trade alt rotation for 2 weeks before live
- [ ] Go live with $200 per-alt cap, max 3 concurrent alt positions

## Phase 6 — Overlays (backlog)
- [ ] Pre-funding snipe on HL (maker-only, Edge 5)
- [ ] Negative-funding inverse setups (Edge 8) — when majors flip
- [ ] Cross-venue basis trades (Edge 7) — episodic
- [ ] Auto-compound: reinvest collected funding
- [ ] Tax-lot export (Koinly / CoinTracker format)
- [ ] Cold-wallet sweep automation when exchange balance > $10K threshold

## Infrastructure tasks (reference `infrastructure.md`)
- [ ] `.env` created from `.env.example`, populated as keys come online
- [ ] API keys restricted: read + trade, NO withdrawal permissions
- [ ] Separate read-only vs trade keys (monitor vs executor use different creds)
- [ ] Withdrawal address whitelist enabled on Bybit + Kraken
- [ ] 2FA (authenticator, not SMS) on all exchange accounts
- [ ] VPS provisioned (DigitalOcean NYC3, 2GB droplet, $12/mo) — needed from Week 2 onward
- [ ] systemd service with auto-restart
- [ ] Daily log rotation
- [ ] IP whitelist API keys to VPS IP
- [ ] Weekly backup of `data/funding.db` to secondary location
