"""Per-symbol funding-rate trend CLI. Thin wrapper over queries.py.

Implements the "funding rising for 2 reads" rule from edges.md §5 / task.md
Phase 5 alt entry.

Usage:
    python scripts/trend.py                            # last2, last 30m, HL
    python scripts/trend.py --mode slope --window 1h
    python scripts/trend.py --min-apr 0.50 --rising-only
"""
from __future__ import annotations
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402
import queries  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["last2", "slope"], default="last2")
    ap.add_argument("--window", choices=queries.WINDOW_SECONDS.keys(), default="30m")
    ap.add_argument("--exchange", default="hyperliquid")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--min-apr", type=float, default=0.0,
                    help="filter to symbols with current APR above this (e.g. 0.50 = 50%%)")
    ap.add_argument("--rising-only", action="store_true")
    args = ap.parse_args()

    if not os.path.exists(config.DB_PATH):
        print(f"no db at {config.DB_PATH}", file=sys.stderr)
        sys.exit(1)

    if args.mode == "last2":
        rows = queries.last2_delta(
            config.DB_PATH, args.window, args.exchange,
            rising_only=args.rising_only, min_apr=args.min_apr, limit=args.limit,
        )
        print(f"\n{args.exchange} — last2 over last {args.window} "
              f"(rising={args.rising_only} min_apr={args.min_apr:.2f})\n")
        print(f"{'SYMBOL':<14} {'APR_NOW':>9} {'Δ (bp)':>10} {'RISING':>7} {'DT_S':>6}")
        print("-" * 55)
        for r in rows:
            print(f"{r['symbol']:<14} "
                  f"{(r['apr_now'] or 0)*100:>8.1f}% "
                  f"{r['delta']*10000:>9.2f} "
                  f"{'Y' if r['rising'] else 'N':>7} "
                  f"{r['dt_sec']:>6.0f}")
    else:
        rows = queries.slope_regression(
            config.DB_PATH, args.window, args.exchange,
            rising_only=args.rising_only, min_apr=args.min_apr, limit=args.limit,
        )
        print(f"\n{args.exchange} — slope regression over last {args.window} "
              f"(min_apr={args.min_apr:.2f})\n")
        print(f"{'SYMBOL':<14} {'APR_AVG':>9} {'SLOPE/hr (bp)':>15} {'N':>5}")
        print("-" * 50)
        for r in rows:
            print(f"{r['symbol']:<14} "
                  f"{(r['apr_avg'] or 0)*100:>8.1f}% "
                  f"{r['slope_per_hour']*10000:>14.3f} "
                  f"{r['samples']:>5}")


if __name__ == "__main__":
    main()
