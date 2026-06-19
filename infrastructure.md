# Funding Arb — Infrastructure

## Stack

| Component | Choice | Why |
|---|---|---|
| Language | Python 3.11+ | Reuse from sniper bot |
| Exchange API | `ccxt` (v4+) | Unified interface, handles auth/rate-limit quirks |
| Exchange-specific | `pybit` (Bybit), `krakenex` (Kraken) | Lower-level when ccxt abstraction leaks |
| Async runtime | `asyncio` + `aiohttp` | Multi-exchange concurrent polling |
| Storage | SQLite | Funding history, positions, trade log |
| HUD | aiohttp + static HTML | Ported from `copy-trades-bot/src/hud.py` (smaller/cleaner than sniper's 2544-line version) |
| Process manager | systemd (Linux) or pm2 | Auto-restart on crash |
| Monitoring | Plain logs + Discord webhook | No need for Datadog at this scale |

## Exchanges (US-accessible)

**Starting configuration: Bybit (majors) + Hyperliquid (alts & velocity).** Kraken added in Phase 4 as reg-safe fallback only. See `plan.md` "Exchange choice" and `edges.md` #2 for rationale.

### Bybit (primary for majors — requires non-US VPS)
**⚠ US access note (observed 2026-04-23):** Bybit geo-blocks US residential IPs on all public REST hostnames, including `api-testnet.bybit.com`. You cannot even read market data from a US home connection. To use Bybit you need either:
- A VPS in Singapore, Tokyo, or Dubai (DigitalOcean SGP1, AWS ap-southeast-1, etc.)
- A commercial VPN with a fixed exit IP to whitelist on the API key

DigitalOcean NYC3 (listed below) is therefore **wrong for Bybit** — switch to SGP1 when provisioning.
- **Funding:** every 8h (00:00, 08:00, 16:00 UTC)
- **Perp liquidity:** deep on BTC, ETH, SOL; acceptable on top alts
- **Fees:** maker -0.025% / taker 0.075% (perp); VIP tiers available
- **US access:** KYC required, some state restrictions — verify at time of signup
- **API:** REST + WebSocket, ccxt-supported, rate limit 120 req/min on public
- **Docs:** https://bybit-exchange.github.io/docs/v5/intro

### Hyperliquid (primary for alts + high-cadence)
- **Funding:** every **1h** (8x more data points than Bybit, 8x faster capital velocity)
- **Liquidity:** institutional orderbook on-chain; top alts surprisingly deep
- **Fees:** maker 0.01%, taker 0.035% — cheapest venue for active rotation
- **US access:** no KYC (on-chain); fund via Arbitrum bridge
- **API:** REST + WS, no auth needed for public endpoints (funding rates, mark prices); wallet signing for orders
- **Why day-1:** (a) funding rates on alts commonly 5-20x Bybit; (b) 1h cadence lets us cycle capital faster; (c) no KYC delay blocks Phase 2
- **Risk profile:** smart contract risk replaces exchange counterparty risk — cap allocation at 30% of capital (see `risks.md` §2.2)
- **Docs:** https://hyperliquid.gitbook.io/hyperliquid-docs

### Kraken Pro (Phase 4 fallback)
- **Funding:** every 4h on Futures side (different cadence from Bybit)
- **Perp liquidity:** thinner than Bybit, BTC/ETH only really viable
- **Fees:** maker 0.02% / taker 0.05% on Futures
- **US access:** fully regulated, legal in most US states
- **API:** REST + WS, ccxt-supported
- **Note:** spot and futures are separate products with separate balances

### Why not Binance/OKX
Both are US-restricted. Binance.US doesn't offer perps. Skip unless you have offshore corporate setup.

## Services + monthly cost

| Service | Tier | Monthly cost | Purpose |
|---|---|---|---|
| Bybit account | Retail | $0 | Primary trading venue |
| Kraken Pro | Retail | $0 | Secondary venue |
| VPS (DigitalOcean SGP1) | Basic droplet 2GB | $12 | Host bot 24/7. Must be non-US for Bybit API access. |
| Discord webhook | Free | $0 | Alerts |
| SQLite | Built-in | $0 | Local state |
| Domain (optional) | — | $0-12/yr | Only if exposing HUD externally |
| **Total** | | **~$12/mo** | |

No paid data feeds needed — all funding rates are free from exchange APIs.

## API key security

- **Required permissions:** Read + Trade
- **MUST disable:** Withdrawal permission
- **Separate keys by role:** read-only key used by `funding_monitor.py`; trade-enabled key used only by `executor.py`. Limits blast radius if monitor key leaks from logs.
- **IP whitelist:** restrict trade key to VPS IP only (read-only key can be unrestricted if dev-loop needs it)
- **Storage:** `.env` file, never committed to git; `.env` in `.gitignore`
- **Rotation:** every 90 days, immediately after any suspicious activity or public dependency compromise
- **2FA:** Google Authenticator on exchange accounts (not SMS — SIM-swap risk)
- **Hyperliquid:** use an API-only sub-account wallet (not main wallet); main wallet holds custody, API wallet only gets perp trading permission

## File layout

```
funding-arb-bot/
├── .env                       # secrets (gitignored)
├── .env.example               # template
├── .gitignore
├── plan.md                    # strategy and phase roadmap
├── task.md                    # task list by week
├── edges.md                   # ranked edges, expected $/day
├── strategy_math.md           # break-even, sizing, thresholds
├── risks.md                   # risk inventory + kill switches
├── infrastructure.md          # this file
├── requirements.txt
├── config.py                  # constants, thresholds loaded from .env + strategy_math.md
├── main.py                    # entrypoint for monitor (Phase 2), later orchestrator
├── exchanges.py               # async Bybit + Hyperliquid clients, FundingSnapshot dataclass
├── funding_monitor.py         # async poll loop, writes to db
├── strategy.py                # (Phase 3) pure entry/exit signal functions
├── executor.py                # (Phase 3) maker-first order placement, leverage, partial-fill recovery
├── positions.py               # (Phase 3) position state machine
├── monitors.py                # (Phase 3) delta, liq, basis, funding-flip watchers
├── allocator.py               # (Phase 4) cross-venue capital allocator
├── alt_scanner.py             # (Phase 5) high-funding alt discovery
├── db.py                      # SQLite wrapper
├── hud_api.py                 # FastAPI HUD backend (Day 6-7)
├── alerts.py                  # Discord webhook
├── scorecard.py               # per-position P&L attribution (5 components per strategy_math.md §8)
├── replay.py                  # backtest against funding_history
├── scripts/
│   ├── analyze_funding.py     # top-funding leaderboard from collected data
│   ├── manual_position.py     # helper for manual Week 1 test
│   ├── reconcile.py           # daily reconciliation job
│   └── panic.sh               # hard-close all positions kill switch
├── data/
│   ├── funding.db             # SQLite
│   ├── thresholds.json        # calibrated per-symbol thresholds from collected data
│   └── logs/
└── evidence/                  # screenshots, postmortems, proofs
```

## Observed API rate limits (to be filled during Week 1)

| Exchange | Endpoint | Limit | Notes |
|---|---|---|---|
| Bybit | /v5/market/funding/history | TBD | Fill after Day 2. Documented: 120 req/min public |
| Bybit | /v5/market/tickers | TBD | Fill after Day 2. Used for current funding rate |
| Hyperliquid | POST /info metaAndAssetCtxs | TBD | Documented: 1200 req/min. Returns all assets in one call — prefer this over per-symbol |
| Hyperliquid | POST /info fundingHistory | TBD | Historical funding per asset |
| Kraken | /derivatives/api/v3/tickers | TBD | Phase 4 |

## Failure modes to handle

1. **Exchange WebSocket disconnect** — auto-reconnect with exponential backoff (60s → 5min → 30min)
2. **Funding rate fetch fails** — use last cached value, alert if stale > 15 min
3. **Order fill partial on perp side** — retry up to 3x with adjusted size; if still failing, close spot leg to restore delta-neutral
4. **Spot/perp price divergence (basis drift)** — expected and minor; only intervene if > 0.5% sustained
5. **Exchange goes down** — halt new entries, alert, hold existing positions (can't hedge anyway)
6. **Margin call imminent** — auto-close perp + spot pair when liq distance < 15%
7. **Withdrawal suspended** — alert only, no action needed (we don't withdraw during normal operation)

## Monitoring dashboard (HUD)

Reuse `solana-micro-sniper/sniper_hud_api.py` pattern. Show:
- Current funding rate per symbol per exchange (traffic light colors)
- Open positions: symbol, sizes, delta, unrealized P&L, liq distance
- 24h funding collected (USD)
- 7d funding collected (USD)
- Errors in last hour

## Local ops (macOS launchd)

Until a VPS is provisioned (see `risks.md` §4.1), monitor + HUD + nightly backup
run as user-scoped launchd agents so they survive restarts and auto-restart on
crash.

Plists live in `ops/` and symlink into `~/Library/LaunchAgents/` at install time.

**Install (one-time):**
```sh
ln -sf "$PWD/ops/com.funding-arb.monitor.plist"  ~/Library/LaunchAgents/
ln -sf "$PWD/ops/com.funding-arb.hud.plist"      ~/Library/LaunchAgents/
ln -sf "$PWD/ops/com.funding-arb.backup.plist"   ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.funding-arb.monitor.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.funding-arb.hud.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.funding-arb.backup.plist
```

**macOS TCC gotchas** (recorded here so we don't relearn them):
- The repo lives under `~/Desktop`, which macOS TCC protects. launchd cannot
  `exec` a `.sh` script whose path resolves under Desktop — the kernel returns
  "Operation not permitted" (errno 78 / EFTYPE). Workaround: the plists use
  `/bin/bash -c "exec .venv/bin/python ..."` inline. `/bin/bash` itself is
  under `/bin` (unprotected) and then it reaches the python binary through
  `WorkingDirectory` + relative path, which is allowed.
- Log files created by a previous nohup-spawned process pick up a
  `com.apple.provenance` xattr. launchd's bash cannot write to those files
  — errno 78 again. If you see the monitor exit 78, delete the stale logs
  (`rm logs/monitor.*`) before `launchctl bootstrap`.
- The `shell-init: getcwd: Operation not permitted` lines in `*.err` are
  harmless: bash tries to print its PWD but the child's cwd inheritance is
  restricted. The underlying command still runs.

**Status / logs:**
```sh
launchctl list | grep funding-arb
tail -f logs/monitor.log     # rotating, 10MB × 5
tail -f logs/hud.out
```

**Stop / restart a single service:**
```sh
launchctl kickstart -k gui/$(id -u)/com.funding-arb.monitor     # restart
launchctl bootout gui/$(id -u)/com.funding-arb.monitor          # stop & unload
```

**Kill switch (stop everything):**
```sh
launchctl bootout gui/$(id -u)/com.funding-arb.monitor
launchctl bootout gui/$(id -u)/com.funding-arb.hud
```

Nightly backup writes to `data/backups/funding.db.YYYY-MM-DD`, keeping the last
14 copies. Run manually with `bash scripts/backup_db.sh`.

## Pre-deployment checklist

- [ ] Exchange KYC complete, funds deposited
- [ ] API keys created, read+trade only, IP whitelisted
- [ ] `.env` populated, `.env.example` committed, `.env` gitignored
- [ ] Manual position tested, yield reconciled within ±20% projection
- [ ] Funding monitor ran 72h without silent failures
- [ ] VPS provisioned and script deployed via systemd
- [ ] Discord webhook tested with sample alert
- [ ] Daily loss cap set at $20 (conservative)
- [ ] Max concurrent positions: 3
- [ ] Per-position max size: $100 (Week 2), $500 (Week 4+)
- [ ] Manual kill switch documented (stop systemd service + close all positions script)
