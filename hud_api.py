"""HUD — local control surface for the funding monitor. Bind 127.0.0.1 only.

Endpoints
  GET  /                    → hud.html
  GET  /api/status          → monitor state, row counts, top funding, log tail
  POST /api/monitor/start   → launch main.py as subprocess
  POST /api/monitor/stop    → SIGTERM monitor
  POST /api/monitor/restart → SIGTERM → wait → relaunch (SIGKILL after 5s)
  POST /api/monitor/reset?confirm=yes → stop monitor, truncate funding_history + events
  GET  /api/funding?window=1h&limit=30 → top annualized APR over window
  GET  /api/log?tail=N      → last N lines of logs/monitor.log
  GET  /api/trend?mode=last2|slope&window=30m&rising_only=1&min_apr=0.5 → rising leaderboard
"""
from __future__ import annotations
import asyncio
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from aiohttp import web

import config
import queries


ROOT = Path(__file__).resolve().parent
LOGS_DIR = ROOT / "logs"
PID_FILE = LOGS_DIR / "monitor.pid"
# Monitor writes to monitor.log (rotated via RotatingFileHandler). monitor.out
# captures stdout from nohup/launchd and only has bootstrap noise.
LOG_FILE = LOGS_DIR / "monitor.log"

HUD_HOST = "127.0.0.1"
HUD_PORT = config.HUD_PORT

# Launchd label (matches ops/com.funding-arb.monitor.plist). If the agent is
# loaded, the HUD defers start/stop/restart to launchctl so KeepAlive and the
# HUD buttons can't spawn duplicates.
LAUNCHD_LABEL = "com.funding-arb.monitor"
LAUNCHD_PLIST_PATH = Path.home() / "Library" / "LaunchAgents" / f"{LAUNCHD_LABEL}.plist"

WINDOW_SECONDS = {"1h": 3600, "6h": 21600, "24h": 86400, "7d": 604800, "30d": 2592000}

# Minimum sample count required for a symbol to appear on the leaderboard.
# Guards against one-sample spikes dominating the ranking. Scales with window
# so longer windows get more signal (roughly 1 sample per ~min-cycle × 2).
WINDOW_MIN_SAMPLES = {"1h": 3, "6h": 10, "24h": 30, "7d": 100, "30d": 300}


# ==================== process control ====================

def _launchd_domain() -> str:
    return f"gui/{os.getuid()}"


def _launchd_status() -> Optional[Dict[str, Any]]:
    """Parse `launchctl list <label>`. Returns None if agent isn't loaded."""
    try:
        res = subprocess.run(
            ["launchctl", "list", LAUNCHD_LABEL],
            capture_output=True, text=True, timeout=3,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if res.returncode != 0:
        return None
    pid: Optional[int] = None
    last_exit: Optional[int] = None
    for line in res.stdout.splitlines():
        line = line.strip().rstrip(";")
        if line.startswith('"PID"'):
            try:
                pid = int(line.split("=")[1].strip())
            except ValueError:
                pass
        elif line.startswith('"LastExitStatus"'):
            try:
                last_exit = int(line.split("=")[1].strip())
            except ValueError:
                pass
    return {
        "managed_by": "launchd",
        "running": pid is not None,
        "pid": pid,
        "last_exit_status": last_exit,
    }


def _launchctl(*args: str) -> Dict[str, Any]:
    try:
        res = subprocess.run(
            ["launchctl", *args], capture_output=True, text=True, timeout=10,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "reason": str(e)}
    return {
        "ok": res.returncode == 0,
        "rc": res.returncode,
        "stdout": res.stdout.strip(),
        "stderr": res.stderr.strip(),
    }


def _read_pid() -> Optional[int]:
    if not PID_FILE.exists():
        return None
    try:
        return int(PID_FILE.read_text().strip())
    except Exception:
        return None


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def monitor_status() -> Dict[str, Any]:
    # Prefer launchd when the agent is loaded. Avoids confusion from a stale
    # pidfile written by a prior HUD-spawned subprocess.
    ld = _launchd_status()
    if ld is not None:
        return ld
    pid = _read_pid()
    if pid is None:
        return {"managed_by": "none", "running": False, "pid": None}
    if not _pid_alive(pid):
        try:
            PID_FILE.unlink()
        except Exception:
            pass
        return {"managed_by": "pidfile", "running": False, "pid": None, "last_pid": pid}
    return {"managed_by": "pidfile", "running": True, "pid": pid}


def _is_launchd_managed() -> bool:
    """Agent is currently loaded."""
    return _launchd_status() is not None


def _is_launchd_installed() -> bool:
    """Plist exists in LaunchAgents (may or may not be currently loaded)."""
    return LAUNCHD_PLIST_PATH.exists()


def start_monitor() -> Dict[str, Any]:
    if _is_launchd_managed():
        # Already loaded. kickstart is a no-op if running, launches if dormant.
        return {"managed_by": "launchd", **_launchctl("kickstart",
                f"{_launchd_domain()}/{LAUNCHD_LABEL}")}
    if _is_launchd_installed():
        # Plist installed but not loaded — bootstrap (happens after a stop/reset).
        return {"managed_by": "launchd", **_launchctl("bootstrap",
                _launchd_domain(), str(LAUNCHD_PLIST_PATH))}
    existing = monitor_status()
    if existing["running"]:
        return {"ok": False, "reason": "already_running", **existing}
    LOGS_DIR.mkdir(exist_ok=True)
    logf = open(LOG_FILE, "ab")
    proc = subprocess.Popen(
        [sys.executable, "main.py"],
        stdout=logf, stderr=subprocess.STDOUT,
        cwd=str(ROOT),
        start_new_session=True,
    )
    PID_FILE.write_text(str(proc.pid))
    return {"ok": True, "managed_by": "pidfile", "pid": proc.pid}


def stop_monitor() -> Dict[str, Any]:
    if _is_launchd_managed():
        # bootout unloads the agent entirely — KeepAlive won't respawn it.
        # To restart later, hit /api/monitor/start (bootstraps + launches).
        res = _launchctl("bootout", f"{_launchd_domain()}/{LAUNCHD_LABEL}")
        return {"managed_by": "launchd", **res}
    pid = _read_pid()
    if pid is None:
        return {"ok": False, "reason": "no_pid_file"}
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    except Exception as e:
        return {"ok": False, "reason": str(e)}
    try:
        PID_FILE.unlink()
    except Exception:
        pass
    return {"ok": True, "managed_by": "pidfile", "pid_killed": pid}


async def restart_monitor() -> Dict[str, Any]:
    if _is_launchd_managed():
        # kickstart -k kills the running process and relaunches it within the
        # same loaded agent. Doesn't unload/bootout — KeepAlive semantics intact.
        res = _launchctl("kickstart", "-k", f"{_launchd_domain()}/{LAUNCHD_LABEL}")
        return {"managed_by": "launchd", **res}
    stopped = None
    pid = _read_pid()
    if pid is not None and _pid_alive(pid):
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except Exception as e:
            return {"ok": False, "reason": f"sigterm_failed: {e}"}
        for _ in range(25):
            if not _pid_alive(pid):
                break
            await asyncio.sleep(0.2)
        else:
            try:
                os.kill(pid, signal.SIGKILL)
            except Exception:
                pass
        stopped = pid
        try:
            PID_FILE.unlink()
        except Exception:
            pass
    started = start_monitor()
    return {"ok": started.get("ok", False), "managed_by": "pidfile",
            "stopped_pid": stopped, "started": started}


async def reset_monitor() -> Dict[str, Any]:
    """Stop monitor, wipe funding_history + events. Positions table is preserved.

    Under launchd, unloads the agent (user must re-hit /api/monitor/start to
    resume). Under pidfile-mode, SIGTERMs and waits.
    """
    stopped = None
    if _is_launchd_managed():
        _launchctl("bootout", f"{_launchd_domain()}/{LAUNCHD_LABEL}")
        stopped = "launchd:bootout"
    else:
        pid = _read_pid()
        if pid is not None and _pid_alive(pid):
            try:
                os.kill(pid, signal.SIGTERM)
            except Exception:
                pass
            for _ in range(25):
                if not _pid_alive(pid):
                    break
                await asyncio.sleep(0.2)
            stopped = pid
            try:
                PID_FILE.unlink()
            except Exception:
                pass

    deleted_funding = 0
    deleted_events = 0
    if os.path.exists(config.DB_PATH):
        con = sqlite3.connect(config.DB_PATH)
        try:
            deleted_funding = con.execute("DELETE FROM funding_history").rowcount or 0
            deleted_events = con.execute("DELETE FROM events").rowcount or 0
            con.execute(
                "INSERT INTO events(ts_ms,kind,severity,payload_json) VALUES(?,?,?,?)",
                (int(time.time() * 1000), "reset", "info",
                 json.dumps({"deleted_funding": deleted_funding,
                             "deleted_events_before_reset": deleted_events})),
            )
            con.commit()
        finally:
            con.close()
    # Truncate log file too
    try:
        if LOG_FILE.exists():
            LOG_FILE.write_text("")
    except Exception:
        pass
    return {
        "ok": True,
        "stopped_pid": stopped,
        "deleted_funding_rows": deleted_funding,
        "deleted_event_rows": deleted_events,
    }


# ==================== data accessors ====================

def db_stats() -> Dict[str, Any]:
    if not os.path.exists(config.DB_PATH):
        return {"exists": False}
    con = sqlite3.connect(config.DB_PATH)
    try:
        total = con.execute("SELECT COUNT(*) FROM funding_history").fetchone()[0]
        last = con.execute("SELECT MAX(ts_ms) FROM funding_history").fetchone()[0]
        by_venue = dict(con.execute(
            "SELECT exchange, COUNT(*) FROM funding_history GROUP BY exchange"
        ).fetchall())
        positions_open = con.execute(
            "SELECT COUNT(*) FROM positions WHERE status='open'"
        ).fetchone()[0]
        return {
            "exists": True,
            "total_funding_rows": total,
            "last_funding_ts_ms": last,
            "seconds_since_last": (int(time.time() * 1000) - last) // 1000 if last else None,
            "rows_by_venue": by_venue,
            "open_positions": positions_open,
        }
    finally:
        con.close()


def top_funding(window: str = "1h", limit: int = 30) -> List[Dict[str, Any]]:
    if not os.path.exists(config.DB_PATH):
        return []
    secs = WINDOW_SECONDS.get(window, 3600)
    min_samples = WINDOW_MIN_SAMPLES.get(window, 3)
    cutoff_ms = (int(time.time()) - secs) * 1000
    con = sqlite3.connect(config.DB_PATH)
    try:
        q = """
        SELECT exchange, symbol,
               AVG(annualized_apr) as apr_avg,
               AVG(funding_rate) as rate_avg,
               funding_interval_hours as cycle_h,
               COUNT(*) as samples
        FROM funding_history
        WHERE ts_ms > ?
        GROUP BY exchange, symbol
        HAVING samples >= ?
        ORDER BY apr_avg DESC
        LIMIT ?
        """
        rows = con.execute(q, (cutoff_ms, min_samples, limit)).fetchall()
    finally:
        con.close()
    return [
        {
            "exchange": r[0], "symbol": r[1],
            "apr_avg": r[2], "rate_avg": r[3],
            "cycle_h": r[4], "samples": r[5],
        }
        for r in rows
    ]


def tail_log(n: int = 40) -> List[str]:
    if not LOG_FILE.exists():
        return []
    try:
        with open(LOG_FILE, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            block = min(size, 32 * 1024)
            f.seek(size - block, 0)
            raw = f.read().decode("utf-8", errors="replace")
        return raw.splitlines()[-n:]
    except Exception:
        return []


# ==================== handlers ====================

async def handle_index(_req: web.Request) -> web.FileResponse:
    return web.FileResponse(ROOT / "hud.html")


async def handle_status(_req: web.Request) -> web.Response:
    payload = {
        "ts": int(time.time()),
        "monitor": monitor_status(),
        "db": db_stats(),
        "top_funding_1h": top_funding("1h", 15),
        "log_tail": tail_log(30),
        "config": {
            "poll_interval_sec": config.POLL_INTERVAL_SEC,
            "bybit_symbols": config.BYBIT_SYMBOLS,
            "db_path": config.DB_PATH,
        },
    }
    return web.json_response(payload)


async def handle_start(_req: web.Request) -> web.Response:
    return web.json_response(start_monitor())


async def handle_stop(_req: web.Request) -> web.Response:
    return web.json_response(stop_monitor())


async def handle_restart(_req: web.Request) -> web.Response:
    return web.json_response(await restart_monitor())


async def handle_reset(req: web.Request) -> web.Response:
    # Destructive. Require explicit ?confirm=yes so a stray click/curl can't nuke
    # days of collected data.
    if req.query.get("confirm") != "yes":
        return web.json_response(
            {"ok": False, "reason": "missing_confirm",
             "hint": "POST /api/monitor/reset?confirm=yes to proceed"},
            status=400,
        )
    return web.json_response(await reset_monitor())


async def handle_funding(req: web.Request) -> web.Response:
    window = req.query.get("window", "1h")
    if window not in WINDOW_SECONDS:
        return web.json_response({"ok": False, "reason": "bad window"}, status=400)
    limit = int(req.query.get("limit", "30"))
    return web.json_response({"window": window, "rows": top_funding(window, limit)})


async def handle_log(req: web.Request) -> web.Response:
    n = int(req.query.get("tail", "40"))
    return web.json_response({"lines": tail_log(n)})


async def handle_trend(req: web.Request) -> web.Response:
    """GET /api/trend?mode=last2|slope&window=30m&rising_only=1&min_apr=0.5&limit=20"""
    mode = req.query.get("mode", "last2")
    window = req.query.get("window", "30m")
    exchange = req.query.get("exchange", "hyperliquid")
    if window not in queries.WINDOW_SECONDS:
        return web.json_response({"ok": False, "reason": "bad window"}, status=400)
    if mode not in ("last2", "slope"):
        return web.json_response({"ok": False, "reason": "bad mode"}, status=400)
    rising_only = req.query.get("rising_only", "0") in ("1", "true", "yes")
    try:
        min_apr = float(req.query.get("min_apr", "0"))
        limit = int(req.query.get("limit", "20"))
    except ValueError:
        return web.json_response({"ok": False, "reason": "bad numeric arg"}, status=400)
    if mode == "last2":
        rows = queries.last2_delta(
            config.DB_PATH, window, exchange,
            rising_only=rising_only, min_apr=min_apr, limit=limit,
        )
    else:
        rows = queries.slope_regression(
            config.DB_PATH, window, exchange,
            rising_only=rising_only, min_apr=min_apr, limit=limit,
        )
    return web.json_response({
        "mode": mode, "window": window, "exchange": exchange,
        "rising_only": rising_only, "min_apr": min_apr,
        "rows": rows,
    })


def build_app() -> web.Application:
    app = web.Application()
    app.add_routes([
        web.get("/", handle_index),
        web.get("/api/status", handle_status),
        web.post("/api/monitor/start", handle_start),
        web.post("/api/monitor/stop", handle_stop),
        web.post("/api/monitor/restart", handle_restart),
        web.post("/api/monitor/reset", handle_reset),
        web.get("/api/funding", handle_funding),
        web.get("/api/log", handle_log),
        web.get("/api/trend", handle_trend),
    ])
    return app


def main() -> None:
    print(f"HUD → http://{HUD_HOST}:{HUD_PORT}/")
    web.run_app(build_app(), host=HUD_HOST, port=HUD_PORT, print=None)


if __name__ == "__main__":
    main()
