"""Thin Kalshi market-data client (public read endpoints only).

Confirmed against docs.kalshi.com on 2026-05-24:
  GET /series                                  (list series; filter by category)
  GET /events                                  (list events; filter by series_ticker, status)
  GET /markets                                 (list markets; many filters, cursor paging)
  GET /markets/{ticker}                        (single market)
  GET /historical/markets/{ticker}/candlesticks  (archived/settled markets)
  GET /series/{series}/markets/{ticker}/candlesticks  (live markets)
All return JSON; no auth for reads.
"""
from __future__ import annotations

from typing import Any, Iterator

from .. import config
from .base import CachedClient


class KalshiClient(CachedClient):
    def __init__(self, *, offline: bool = False):
        super().__init__("kalshi", config.KALSHI_BASE, offline=offline)

    def list_series(self, category: str | None = None, **params: Any) -> list[dict]:
        if category:
            params["category"] = category
        return self.get("/series", params).get("series", [])

    def get_series(self, series_ticker: str) -> dict:
        return self.get(f"/series/{series_ticker}").get("series", {})

    def list_events(self, *, series_ticker: str | None = None, status: str | None = None,
                    with_nested_markets: bool = False, **params: Any) -> Iterator[dict]:
        if series_ticker:
            params["series_ticker"] = series_ticker
        if status:
            params["status"] = status
        if with_nested_markets:
            params["with_nested_markets"] = "true"
        yield from self._paginate("/events", "events", params)

    def list_markets(self, **params: Any) -> Iterator[dict]:
        """e.g. series_ticker=, event_ticker=, status='settled', min_close_ts=, max_close_ts=."""
        yield from self._paginate("/markets", "markets", params)

    def get_market(self, ticker: str) -> dict:
        return self.get(f"/markets/{ticker}").get("market", {})

    def historical_candlesticks(self, ticker: str, start_ts: int, end_ts: int,
                                period_interval: int = 60) -> list[dict]:
        """period_interval in minutes: 1, 60, or 1440. For archived/settled markets."""
        body = self.get(
            f"/historical/markets/{ticker}/candlesticks",
            {"start_ts": start_ts, "end_ts": end_ts, "period_interval": period_interval},
        )
        return body.get("candlesticks", [])

    def candlesticks(self, series_ticker: str, ticker: str, start_ts: int, end_ts: int,
                     period_interval: int = 60) -> list[dict]:
        """Live-market candlesticks (not yet archived)."""
        body = self.get(
            f"/series/{series_ticker}/markets/{ticker}/candlesticks",
            {"start_ts": start_ts, "end_ts": end_ts, "period_interval": period_interval},
        )
        return body.get("candlesticks", [])

    def _paginate(self, path: str, key: str, params: dict[str, Any]) -> Iterator[dict]:
        params = dict(params)
        params.setdefault("limit", 200)
        while True:
            body = self.get(path, params)
            items = body.get(key, [])
            yield from items
            cursor = body.get("cursor")
            if not cursor or not items:
                break
            params = {**params, "cursor": cursor}
