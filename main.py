"""Entrypoint. Phase 2 = monitor only. Later phases will add executor/monitors."""
import asyncio

from funding_monitor import run_monitor


if __name__ == "__main__":
    try:
        asyncio.run(run_monitor())
    except KeyboardInterrupt:
        pass
