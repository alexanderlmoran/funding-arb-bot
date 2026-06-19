# Funding Arb — Risk Inventory

Explicit, ranked, with mitigations. If a risk isn't here, we haven't thought of it yet — add it and PR the mitigation.

## Tier 1: Position-ending
Can wipe one position, not the book.

### 1.1 Liquidation on short perp leg
- **Trigger:** price rips +25% (at 4x) or +33% (at 3x) while we're short.
- **Impact:** perp margin gone; spot leg still held → now fully directional.
- **Mitigation:** liq distance monitor, auto-close at liq_distance < 15%. Isolated margin (not cross) so only one leg's margin is at risk.
- **Residual:** post-close, we're flat on perp and long spot; need to dump spot to flatten. At that point realized loss ≈ margin + exit slippage.

### 1.2 Partial fill leaving delta exposure
- **Trigger:** spot fills but perp doesn't (or vice versa) during entry/exit.
- **Impact:** directional exposure on the unfilled notional until corrected.
- **Mitigation:** executor retries missing leg 3x within 60s; if still missing, close the filled leg to restore flat.
- **Residual:** fill/re-flatten fees (~0.15% on the gap), acceptable.

### 1.3 Basis drift beyond fee coverage
- **Trigger:** spot/perp spread widens (perp premium >> 0) during hold; when we close, perp side costs more than spot earned.
- **Impact:** closing cost exceeds accumulated funding collected.
- **Mitigation:** close when cumulative_funding < estimated_close_cost + 0.1% buffer. Recompute each cycle.
- **Residual:** rare but happens on very volatile alts. Hard-code a +1% basis-drift kill per position.

## Tier 2: Book-ending
Can wipe the whole bot's capital in one event.

### 2.1 Exchange insolvency (FTX-style)
- **Trigger:** exchange halts withdrawals, files bankruptcy, funds frozen.
- **Impact:** total loss of deposited balance at that venue.
- **Mitigation:** (a) never leave >50% of capital at one venue; (b) sweep profits weekly to cold wallet; (c) monitor proof-of-reserves publications on Bybit, HL; (d) halt deposits and start withdrawing on any reg/news red flag.
- **Residual:** can't hedge a venue insolvency with derivatives. Size limits are the only defense.

### 2.2 Smart contract exploit (Hyperliquid)
- **Trigger:** HL bridge or vault contract exploited.
- **Impact:** total loss of HL balance.
- **Mitigation:** cap HL allocation at 30% of total capital. Monitor HL security disclosures. Prefer Bybit for majority of majors; HL for alt rotation only.
- **Residual:** accept as cost of access to HL's funding rates.

### 2.3 API key compromise
- **Trigger:** leaked key, compromised VPS, leaked .env in git.
- **Impact:** attacker places trades that drain balance (can't withdraw if withdrawal disabled, but can lose via bad fills).
- **Mitigation:** (a) withdrawal permission DISABLED; (b) IP whitelist to VPS only; (c) .env gitignored, no secret in logs; (d) rotate keys every 90d; (e) separate read-only key for monitor, trade key only on executor.
- **Residual:** attacker can still churn fees via bad trades. Rate-limit is the last line of defense.

### 2.4 Stablecoin de-peg
- **Trigger:** USDT or USDC breaks peg (USDC briefly did in March 2023 SVB).
- **Impact:** collateral value drops below perp position needs → cascading liquidations.
- **Mitigation:** (a) hold collateral in the native stable of each venue (Bybit USDT, HL USDC); (b) alert on peg deviation >0.3%; (c) auto-reduce positions when any held stable drops >0.5%.
- **Residual:** 24–48h of stable-pair risk during a de-peg event. Can't fully hedge.

### 2.5 Correlated liq cascade across symbols
- **Trigger:** sharp market move liqs multiple short perps simultaneously; portfolio becomes long-only spot in a falling market.
- **Impact:** compounding loss across positions.
- **Mitigation:** max 3 concurrent positions Phase 2–3, max 5 Phase 4+. All with same liq-distance rules.
- **Residual:** accept concentration limit as the cap.

## Tier 3: Operational / degrading
Won't blow up immediately but can silently hurt.

### 3.1 Silent data gap
- **Trigger:** funding_monitor crashes or API returns stale; we trade on old rates.
- **Impact:** entries at wrong threshold, bad decisions.
- **Mitigation:** (a) every poll writes even on error (with error flag); (b) watcher process alerts if no new rows in funding_history for >5min; (c) executor refuses to trade if last funding read >2min old.

### 3.2 Funding flip during hold
- **Trigger:** rate goes positive → negative mid-hold; now we pay instead of receive.
- **Impact:** per-cycle leak until exit.
- **Mitigation:** exit rule "funding ≤ 0 for 2 consecutive reads" fires close. For alt rotation, stricter: exit at funding < threshold/2.

### 3.3 Exchange rate-limit / API ban
- **Trigger:** polling too aggressively, banned 24h.
- **Impact:** can't read or trade.
- **Mitigation:** (a) respect documented limits (Bybit 120/min public, HL 1200/min); (b) exponential backoff on 429; (c) circuit breaker: 3x 429 in 60s → back off 5min.

### 3.4 Spot/perp aren't actually 1:1
- **Trigger:** some perps reference an index that doesn't match the spot we're buying (e.g., perp references basket of 5 exchanges, our spot is on 1).
- **Impact:** hedge isn't really delta-neutral; basis risk larger than assumed.
- **Mitigation:** verify index composition for each new symbol before trading. Prefer perps whose index includes our spot venue.

### 3.5 Withdrawal suspended
- **Trigger:** exchange pauses withdrawals (maintenance, incident).
- **Impact:** can't sweep profits; capital stuck.
- **Mitigation:** alert only; don't change positions. Halt new entries at that venue until withdrawals resume.

### 3.6 Exchange delists a symbol we hold
- **Trigger:** sudden delist notice, often mid-week.
- **Impact:** forced close, sometimes at wide spread.
- **Mitigation:** alert on any held symbol entering "delist scheduled" status. Auto-close within 24h of delist announcement.

## Tier 4: Regulatory / structural
Slow-moving but real.

### 4.1 US regulatory action on perps
- **Trigger:** SEC/CFTC enforcement vs Bybit or HL US access.
- **Impact:** forced withdrawal, may need to liquidate on short notice.
- **Mitigation:** maintain withdrawal readiness (low balances, whitelists active). Diversify venues — Kraken Pro is the most regulated fallback.
- **Observed 2026-04-23:** Bybit already geo-blocks US residential IPs on all public REST hostnames (`api.bybit.com`, `api.bytick.com`, `api-testnet.bybit.com` all return 403). Trading from US requires either (a) a VPS in a Bybit-legal region (Singapore, Tokyo, Dubai), (b) a commercial VPN with a stable exit IP to whitelist on the API key, or (c) drop Bybit and run HL-primary. Dev loop during soak can proceed HL-only — HL is our higher-yield venue anyway (see `edges.md` #2, #4).

### 4.2 Tax lot complexity
- **Trigger:** spot side opens/closes create taxable events every rotation. US short-term cap gains at ordinary rates.
- **Impact:** 30–40% of P&L owed in taxes.
- **Mitigation:** log every spot fill with cost basis; use FIFO or HIFO consistently; export to Koinly or similar quarterly.
- **Residual:** this is not a mitigation, it's an accounting burden. Budget the tax hit into expected yield.

### 4.3 Wash sale rule (potential future)
- **Trigger:** if IRS extends wash-sale to crypto, rotation losses could be disallowed.
- **Impact:** can't claim rotation losses against gains.
- **Mitigation:** track realized losses separately; monitor IRS guidance. Current law (2026) does NOT apply wash-sale to crypto.

## Tier 5: Strategy drift
The strategy stops working, not because of a failure, but because the market changed.

### 5.1 Funding rates compress to zero
- **Trigger:** bear market or capital-efficient market-makers arbitrage the edge away.
- **Impact:** yields drop to fee-break-even.
- **Mitigation:** (a) monitor 30d trailing median funding per symbol; (b) if median < entry_threshold for 14d, halt that symbol and log; (c) reassess quarterly — this is a honest strategy death signal.

### 5.2 New entrants (smart MMs) outcompete our entry latency
- **Trigger:** we stop getting maker fills because better bots are in front.
- **Impact:** taker-only fills eat the edge.
- **Mitigation:** measure maker fill rate monthly; if <50%, upgrade colocation or accept taker regime.

## Kill-switch hierarchy

1. **Soft pause**: stop new entries, hold existing. Triggers: daily loss cap, data gap, funding flip on majority of positions.
2. **Hard close**: close all positions. Triggers: venue insolvency signal, stablecoin de-peg >1%, API key suspected compromise.
3. **Full halt**: kill bot process, revoke keys. Triggers: manual `./scripts/panic.sh`, regulatory action.

Every trigger must be wired to both an alert AND an automated action. Alert-only is not enough — we sleep.
