# funding-arb-bot

A **delta-neutral funding-rate arbitrage** system for crypto perpetual futures. Holds long spot + short perp at equal notional to stay market-neutral, and collects the funding payment each cycle — then stacks additional edges (cross-venue funding dispersion, short-leg leverage, fee optimization) on top of that floor.

> **Portfolio note:** Shared publicly as a sample of my work in async systems and quantitative trading infrastructure. Not financial advice; trading carries real risk of loss. Runs paper/monitor-first by design.

## How it works

- **Monitor** (`funding_monitor.py`, `exchanges.py`) — async, multi-exchange polling of funding rates and perp/spot prices, normalized into a unified `FundingSnapshot`. Uses only public endpoints; no auth needed to observe.
- **Edge model** (`edges.md`, `strategy_math.md`) — every threshold in the bot traces back to a ranked, $/day-quantified edge with explicit break-even math (fee drag, funding thresholds, liquidation-distance constraints). Anything not justified there isn't built.
- **Storage & queries** (`db.py`, `queries.py`) — SQLite funding history, positions, and trade log; analysis scripts for funding trends.
- **HUD** (`hud_api.py`, `hud.html`) — lightweight aiohttp dashboard for live funding dispersion and position state.
- **Risk controls** — max position size, max concurrent positions, daily-loss cap, minimum liquidation distance — all env-configurable.

## Tech stack

| Area | Tools |
|---|---|
| Language | Python 3.11+ (async) |
| Exchange APIs | `ccxt`, `pybit` (Bybit), `krakenex` (Kraken), Hyperliquid |
| Runtime | `asyncio` + `aiohttp` |
| Storage | SQLite |
| HUD | aiohttp + static HTML |
| Ops | launchd/systemd units, Discord-webhook alerts |

## Layout

```
.
├── funding_monitor.py   # async multi-exchange funding monitor (entry: main.py)
├── exchanges.py         # per-venue clients → unified FundingSnapshot
├── fees.py              # fee/break-even modeling
├── db.py / queries.py   # SQLite storage + analysis queries
├── hud_api.py / hud.html# live dashboard
├── config.py            # env-driven thresholds & risk caps
├── edges.md             # edges ranked by $/day impact (the "why")
├── strategy_math.md     # break-even & sizing math
├── risks.md / plan.md   # risk register + phased roadmap
├── scripts/             # funding analysis & DB backup
└── tests/               # unit tests for the math
```

## Run (monitor mode)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # exchange keys optional for monitor-only
python main.py
```

Exchange API keys are only needed for live execution; the monitor runs on public data alone.

---

*Shared publicly as a portfolio/code sample. Not financial advice. © Alexander Moran — all rights reserved, not licensed for reuse.*
