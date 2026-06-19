"""Async exchange clients producing a unified FundingSnapshot.

Only public endpoints are used here — the monitor never needs auth.
Executor (Phase 3) will add signed-endpoint wrappers separately.
"""
from __future__ import annotations
import asyncio
import logging
from dataclasses import dataclass
from typing import Optional

import aiohttp


HOURS_PER_YEAR = 365 * 24

log = logging.getLogger(__name__)


@dataclass
class FundingSnapshot:
    exchange: str
    symbol: str
    # Per-cycle funding rate (e.g. 0.0001 = 0.01% per cycle).
    funding_rate: float
    funding_interval_hours: float
    annualized_apr: float  # simple annualization: rate × (hours_per_year / cycle_h)
    next_funding_time_ms: int
    mark_price: float
    index_price: Optional[float]
    # Perp premium expressed as a ratio (mark / index - 1). Normalized across
    # venues so cross-venue divergence queries are apples-to-apples.
    premium: Optional[float] = None


def annualize(rate_per_cycle: float, cycle_hours: float) -> float:
    """Simple (not compounded) APR. strategy_math.md §1 uses this."""
    return rate_per_cycle * (HOURS_PER_YEAR / cycle_hours)


async def _json_with_retry(
    session: aiohttp.ClientSession,
    method: str,
    url: str,
    *,
    retries: int = 3,
    backoff_base: float = 1.0,
    **kwargs,
) -> dict | list:
    """GET/POST and return parsed JSON, retrying on 429/5xx/network errors."""
    last_exc: Exception | None = None
    for attempt in range(retries + 1):
        try:
            async with session.request(method, url, **kwargs) as r:
                if r.status == 429 or 500 <= r.status < 600:
                    body = await r.text()
                    raise aiohttp.ClientResponseError(
                        r.request_info, r.history,
                        status=r.status,
                        message=f"retryable {r.status}: {body[:200]}",
                        headers=r.headers,
                    )
                r.raise_for_status()
                return await r.json()
        except (aiohttp.ClientResponseError, aiohttp.ClientConnectionError,
                asyncio.TimeoutError) as e:
            last_exc = e
            if attempt >= retries:
                break
            delay = backoff_base * (2 ** attempt)
            log.warning("HTTP %s %s attempt %d/%d failed: %s — retrying in %.1fs",
                        method, url, attempt + 1, retries + 1, e, delay)
            await asyncio.sleep(delay)
    assert last_exc is not None
    raise last_exc


class BybitClient:
    """Bybit V5 linear perps. Public endpoints, no auth.

    Docs: https://bybit-exchange.github.io/docs/v5/market/tickers
    The `fundingRate` field is the rate for the NEXT funding payment.
    """

    BASE = "https://api.bybit.com"
    FUNDING_INTERVAL_H = 8.0

    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    async def fetch_all_funding(
        self, symbol_filter: list[str] | None = None
    ) -> list[FundingSnapshot]:
        """One call returns all linear perps. Filter client-side if provided.

        Prefer this over fetch_many — single HTTP request, lower rate-limit load.
        """
        url = f"{self.BASE}/v5/market/tickers"
        data = await _json_with_retry(
            self.session, "GET", url,
            params={"category": "linear"},
        )
        if data.get("retCode") != 0:
            raise RuntimeError(f"bybit err: {data.get('retMsg')}")
        rows = data["result"]["list"]
        wanted = set(symbol_filter) if symbol_filter else None
        out: list[FundingSnapshot] = []
        for t in rows:
            sym = t.get("symbol")
            if not sym:
                continue
            if wanted is not None and sym not in wanted:
                continue
            snap = self._parse_ticker(t)
            if snap is not None:
                out.append(snap)
        return out

    def _parse_ticker(self, t: dict) -> FundingSnapshot | None:
        try:
            rate = float(t["fundingRate"])
            mark = float(t["markPrice"])
            idx_raw = t.get("indexPrice")
            idx = float(idx_raw) if idx_raw not in (None, "", "0") else None
            premium = (mark / idx - 1.0) if idx and idx > 0 else None
            return FundingSnapshot(
                exchange="bybit",
                symbol=t["symbol"],
                funding_rate=rate,
                funding_interval_hours=self.FUNDING_INTERVAL_H,
                annualized_apr=annualize(rate, self.FUNDING_INTERVAL_H),
                next_funding_time_ms=int(t.get("nextFundingTime", 0) or 0),
                mark_price=mark,
                index_price=idx,
                premium=premium,
            )
        except (KeyError, TypeError, ValueError):
            return None


class HyperliquidClient:
    """Hyperliquid public info endpoint. One call returns all assets.

    Docs: https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint/perpetuals
    POST /info with {"type": "metaAndAssetCtxs"} returns [meta, assetCtxs]
    where meta.universe[i].name aligns with assetCtxs[i].
    Funding is per-hour; mark/oracle both published.
    """

    BASE = "https://api.hyperliquid.xyz"
    FUNDING_INTERVAL_H = 1.0

    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    async def fetch_all_funding(self) -> list[FundingSnapshot]:
        url = f"{self.BASE}/info"
        data = await _json_with_retry(
            self.session, "POST", url,
            json={"type": "metaAndAssetCtxs"},
        )
        if not isinstance(data, list) or len(data) < 2:
            raise RuntimeError(f"hyperliquid: unexpected payload shape {type(data)}")
        meta, ctxs = data[0], data[1]
        universe = meta.get("universe", [])
        out: list[FundingSnapshot] = []
        for asset, ctx in zip(universe, ctxs):
            name = asset.get("name")
            if not name:
                continue
            try:
                rate = float(ctx.get("funding", 0.0))
                mark = float(ctx.get("markPx", 0.0))
                oracle_raw = ctx.get("oraclePx")
                oracle = float(oracle_raw) if oracle_raw is not None else None
            except (TypeError, ValueError):
                continue
            # Normalize premium to (mark/oracle - 1) ratio to match Bybit.
            # HL's `premium` field is a different quantity we don't use.
            premium = (mark / oracle - 1.0) if oracle and oracle > 0 else None
            out.append(
                FundingSnapshot(
                    exchange="hyperliquid",
                    symbol=name,
                    funding_rate=rate,
                    funding_interval_hours=self.FUNDING_INTERVAL_H,
                    annualized_apr=annualize(rate, self.FUNDING_INTERVAL_H),
                    # HL funds continuously each hour on the hour; no explicit field.
                    next_funding_time_ms=0,
                    mark_price=mark,
                    index_price=oracle,
                    premium=premium,
                )
            )
        return out
