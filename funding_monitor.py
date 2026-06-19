"""Funding-rate poller. Runs forever, writes snapshots to SQLite each tick."""
from __future__ import annotations
import asyncio
import logging
import logging.handlers
import os
import sys
import time

import aiohttp

import config
from db import DB
from exchanges import BybitClient, HyperliquidClient, FundingSnapshot


log = logging.getLogger("funding_monitor")


def _configure_logging() -> None:
    """Rotating file handler + stdout. 10MB per file × 5 files = 50MB cap."""
    root = logging.getLogger()
    root.setLevel(config.LOG_LEVEL)
    # Clear any default handlers (basicConfig adds one; we replace them all).
    for h in list(root.handlers):
        root.removeHandler(h)

    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    logs_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(logs_dir, exist_ok=True)

    fh = logging.handlers.RotatingFileHandler(
        os.path.join(logs_dir, "monitor.log"),
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
    )
    fh.setFormatter(fmt)
    root.addHandler(fh)

    # Stdout too — nohup redirect and launchd stdout capture both still work.
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    root.addHandler(sh)


async def poll_once(
    db: DB,
    bybit: BybitClient,
    hl: HyperliquidClient,
) -> int:
    """One poll across all venues. Writes a batch, returns row count."""
    snaps: list[FundingSnapshot] = []

    # Bybit: one call returns all linear perps. BYBIT_SYMBOLS filters client-side;
    # empty list means "skip Bybit entirely" (geo-block until VPS — see risks.md).
    if config.BYBIT_SYMBOLS:
        try:
            bybit_snaps = await bybit.fetch_all_funding(symbol_filter=config.BYBIT_SYMBOLS)
            snaps.extend(bybit_snaps)
        except Exception as e:
            log.exception("bybit batch failed")
            db.log_event("fetch_error", "error", {"exchange": "bybit", "err": str(e)})

    # Hyperliquid: one call returns all assets. Keep every symbol so per-symbol
    # p75/p90 calibration in Phase 2 sees uniform sample counts.
    try:
        hl_all = await hl.fetch_all_funding()
        snaps.extend(hl_all)
    except Exception as e:
        log.exception("hyperliquid batch failed")
        db.log_event("fetch_error", "error", {"exchange": "hyperliquid", "err": str(e)})

    if not snaps:
        return 0

    n = db.insert_funding_many(snaps)
    top = sorted(snaps, key=lambda s: s.annualized_apr, reverse=True)[:5]
    log.info(
        "[%d rows] top APR: %s",
        n,
        " | ".join(f"{s.exchange}:{s.symbol} {s.annualized_apr*100:.1f}%" for s in top),
    )
    return n


async def run_monitor() -> None:
    _configure_logging()
    db = DB(config.DB_PATH)
    log.info(
        "funding_monitor starting: db=%s poll=%ds bybit_syms=%s",
        config.DB_PATH, config.POLL_INTERVAL_SEC, config.BYBIT_SYMBOLS,
    )
    db.log_event("monitor_start", "info", {"interval_s": config.POLL_INTERVAL_SEC})

    timeout = aiohttp.ClientTimeout(total=15)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        bybit = BybitClient(session)
        hl = HyperliquidClient(session)
        while True:
            t0 = time.monotonic()
            try:
                await poll_once(db, bybit, hl)
            except Exception as e:
                log.exception("poll_once crashed")
                db.log_event("poll_crash", "error", {"err": str(e)})
            elapsed = time.monotonic() - t0
            await asyncio.sleep(max(0.0, config.POLL_INTERVAL_SEC - elapsed))
