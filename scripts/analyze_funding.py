"""Top-funding leaderboard across collected data.

Usage:
    python scripts/analyze_funding.py              # last 1h
    python scripts/analyze_funding.py --window 24h # last 24h
    python scripts/analyze_funding.py --window 7d  # last 7d
"""
from __future__ import annotations
import argparse
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402


WINDOW_SECONDS = {"1h": 3600, "6h": 21600, "24h": 86400, "7d": 604800, "30d": 2592000}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", default="1h", choices=WINDOW_SECONDS.keys())
    ap.add_argument("--limit", type=int, default=30)
    ap.add_argument("--min-samples", type=int, default=3)
    args = ap.parse_args()

    if not os.path.exists(config.DB_PATH):
        print(f"no db at {config.DB_PATH} — run `python main.py` first", file=sys.stderr)
        sys.exit(1)

    cutoff_ms = f"(strftime('%s','now') - {WINDOW_SECONDS[args.window]}) * 1000"
    con = sqlite3.connect(config.DB_PATH)
    q = f"""
    SELECT exchange, symbol,
           AVG(annualized_apr) as apr_avg,
           AVG(funding_rate)   as rate_avg,
           funding_interval_hours as cycle_h,
           COUNT(*) as samples,
           MAX(ts_ms) as last_ts
    FROM funding_history
    WHERE ts_ms > {cutoff_ms}
    GROUP BY exchange, symbol
    HAVING samples >= ?
    ORDER BY apr_avg DESC
    LIMIT ?
    """
    rows = con.execute(q, (args.min_samples, args.limit)).fetchall()
    if not rows:
        print(f"no data in last {args.window} (min_samples={args.min_samples})")
        return

    print(f"\nTop {len(rows)} by annualized APR over last {args.window}:\n")
    print(f"{'VENUE':<12} {'SYMBOL':<14} {'CYCLE':>6} {'RATE/CYCLE':>12} {'APR':>8} {'N':>5}")
    print("-" * 70)
    for ex, sym, apr, rate, cycle_h, n, _ts in rows:
        print(
            f"{ex:<12} {sym:<14} {cycle_h:>5.0f}h {rate*100:>11.4f}% {apr*100:>7.1f}% {n:>5}"
        )


if __name__ == "__main__":
    main()
