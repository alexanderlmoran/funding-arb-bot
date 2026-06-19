"""Read-only DB query helpers shared across HUD, CLI scripts, and Phase 3+.

Each function opens and closes its own SQLite connection — callers do not need
to manage lifecycle. Signatures are stable; CLI scripts and web handlers both
depend on them.
"""
from __future__ import annotations
import sqlite3
import time
from typing import Any


WINDOW_SECONDS = {
    "10m": 600, "30m": 1800, "1h": 3600, "3h": 10800, "6h": 21600,
    "24h": 86400, "7d": 604800, "30d": 2592000,
}


def _cutoff_ms(window: str) -> int:
    secs = WINDOW_SECONDS.get(window)
    if secs is None:
        raise ValueError(f"unknown window: {window}")
    return (int(time.time()) - secs) * 1000


# ---- Trend queries ---------------------------------------------------------

def last2_delta(
    db_path: str, window: str, exchange: str = "hyperliquid",
    rising_only: bool = False, min_apr: float = 0.0, limit: int | None = None,
) -> list[dict[str, Any]]:
    """Compare the two most recent samples per symbol over the window.

    Implements the edges.md §5 / Phase-5-alt-entry rule: "funding > threshold
    AND rising for 2 reads".
    """
    q = """
    WITH ranked AS (
        SELECT symbol, ts_ms, funding_rate, annualized_apr,
               ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY ts_ms DESC) AS rn
        FROM funding_history
        WHERE exchange = ? AND ts_ms > ?
    ),
    latest AS (SELECT symbol, funding_rate AS r_now, annualized_apr AS apr_now,
                      ts_ms AS t_now FROM ranked WHERE rn = 1),
    prev   AS (SELECT symbol, funding_rate AS r_prev, ts_ms AS t_prev
               FROM ranked WHERE rn = 2)
    SELECT latest.symbol, r_prev, r_now, apr_now, t_prev, t_now
    FROM latest JOIN prev USING (symbol)
    ORDER BY (r_now - r_prev) DESC
    """
    con = sqlite3.connect(db_path)
    try:
        rows = con.execute(q, (exchange, _cutoff_ms(window))).fetchall()
    finally:
        con.close()
    out: list[dict[str, Any]] = []
    for sym, r_prev, r_now, apr_now, t_prev, t_now in rows:
        if rising_only and not (r_now > r_prev):
            continue
        if (apr_now or 0) < min_apr:
            continue
        out.append({
            "symbol": sym,
            "rate_prev": r_prev,
            "rate_now": r_now,
            "delta": r_now - r_prev,
            "apr_now": apr_now,
            "rising": r_now > r_prev,
            "dt_sec": (t_now - t_prev) / 1000.0,
        })
    if limit is not None:
        out = out[:limit]
    return out


def slope_regression(
    db_path: str, window: str, exchange: str = "hyperliquid",
    min_samples: int = 5, rising_only: bool = False, min_apr: float = 0.0,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """OLS slope of funding_rate vs time over the window. Unit: rate per hour.

    More robust to noise than last2; use this to rank *how hard* a symbol is
    trending, not to make the binary rising/falling decision.
    """
    q = """
    WITH s AS (
        SELECT symbol, CAST(ts_ms AS REAL) AS x, funding_rate AS y,
               annualized_apr AS apr
        FROM funding_history
        WHERE exchange = ? AND ts_ms > ?
    ),
    agg AS (
        SELECT symbol, COUNT(*) AS n,
               SUM(x) AS sx, SUM(y) AS sy, SUM(x*x) AS sxx, SUM(x*y) AS sxy,
               AVG(apr) AS apr_avg
        FROM s GROUP BY symbol
    )
    SELECT symbol, n, apr_avg,
           (n*sxy - sx*sy) / NULLIF(n*sxx - sx*sx, 0) AS slope_per_ms
    FROM agg
    WHERE n >= ?
    ORDER BY slope_per_ms DESC
    """
    con = sqlite3.connect(db_path)
    try:
        rows = con.execute(q, (exchange, _cutoff_ms(window), min_samples)).fetchall()
    finally:
        con.close()
    out: list[dict[str, Any]] = []
    for sym, n, apr_avg, slope in rows:
        slope_per_hour = (slope or 0.0) * 3_600_000
        if rising_only and slope_per_hour <= 0:
            continue
        if (apr_avg or 0) < min_apr:
            continue
        out.append({
            "symbol": sym,
            "samples": n,
            "apr_avg": apr_avg,
            "slope_per_hour": slope_per_hour,
        })
    if limit is not None:
        out = out[:limit]
    return out
