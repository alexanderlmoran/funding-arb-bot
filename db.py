"""SQLite wrapper. Three tables: funding_history (append-only sample log),
positions (open/closed trade book), events (audit log)."""
from __future__ import annotations
import json
import os
import sqlite3
import time
from typing import Iterable


SCHEMA = """
CREATE TABLE IF NOT EXISTS funding_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_ms INTEGER NOT NULL,
    exchange TEXT NOT NULL,
    symbol TEXT NOT NULL,
    funding_rate REAL NOT NULL,
    funding_interval_hours REAL NOT NULL,
    annualized_apr REAL NOT NULL,
    next_funding_time_ms INTEGER,
    mark_price REAL,
    index_price REAL,
    premium REAL
);
CREATE INDEX IF NOT EXISTS idx_funding_lookup ON funding_history(exchange, symbol, ts_ms);
CREATE INDEX IF NOT EXISTS idx_funding_ts ON funding_history(ts_ms);

CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    opened_ts_ms INTEGER NOT NULL,
    closed_ts_ms INTEGER,
    exchange_spot TEXT NOT NULL,
    exchange_perp TEXT NOT NULL,
    symbol TEXT NOT NULL,
    spot_qty REAL NOT NULL,
    perp_qty REAL NOT NULL,
    spot_entry_price REAL NOT NULL,
    perp_entry_price REAL NOT NULL,
    spot_exit_price REAL,
    perp_exit_price REAL,
    perp_leverage REAL NOT NULL DEFAULT 1,
    funding_collected_usd REAL DEFAULT 0,
    fees_paid_usd REAL DEFAULT 0,
    basis_pnl_usd REAL,
    realized_pnl_usd REAL,
    status TEXT NOT NULL DEFAULT 'open',
    notes TEXT
);
CREATE INDEX IF NOT EXISTS idx_positions_status ON positions(status);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts_ms INTEGER NOT NULL,
    kind TEXT NOT NULL,
    severity TEXT NOT NULL,
    payload_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts_ms);
CREATE INDEX IF NOT EXISTS idx_events_kind ON events(kind, ts_ms);
"""


class DB:
    def __init__(self, path: str):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def insert_funding_many(self, snaps: Iterable) -> int:
        ts = int(time.time() * 1000)
        rows = [
            (
                ts,
                s.exchange,
                s.symbol,
                s.funding_rate,
                s.funding_interval_hours,
                s.annualized_apr,
                s.next_funding_time_ms,
                s.mark_price,
                s.index_price,
                s.premium,
            )
            for s in snaps
        ]
        if not rows:
            return 0
        self.conn.executemany(
            "INSERT INTO funding_history("
            "ts_ms,exchange,symbol,funding_rate,funding_interval_hours,"
            "annualized_apr,next_funding_time_ms,mark_price,index_price,premium"
            ") VALUES(?,?,?,?,?,?,?,?,?,?)",
            rows,
        )
        self.conn.commit()
        return len(rows)

    def log_event(self, kind: str, severity: str, payload: dict | None = None) -> None:
        self.conn.execute(
            "INSERT INTO events(ts_ms,kind,severity,payload_json) VALUES(?,?,?,?)",
            (
                int(time.time() * 1000),
                kind,
                severity,
                json.dumps(payload) if payload is not None else None,
            ),
        )
        self.conn.commit()

    def last_funding_ts_ms(self) -> int | None:
        cur = self.conn.execute("SELECT MAX(ts_ms) FROM funding_history")
        row = cur.fetchone()
        return row[0] if row and row[0] is not None else None

    def close(self) -> None:
        self.conn.close()
