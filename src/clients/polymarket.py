"""Thin Polymarket client (public read endpoints only).

Confirmed against docs.polymarket.com on 2026-05-24:
  Gamma  https://gamma-api.polymarket.com
    GET /markets   (list; filter + paginate via limit/offset)
    GET /events    (list; filter + paginate)
    GET /markets/{id}
  CLOB   https://clob.polymarket.com
    GET /prices-history?market={CLOB_TOKEN_ID}&startTs&endTs&fidelity&interval
        -> {"history":[{"t":<unix>,"p":<0-1 price>}]}
Both public, no auth. The `market` param for price history is a CLOB token id
taken from a market's `clobTokenIds` (one token per outcome).
"""
from __future__ import annotations

import json
from typing import Any, Iterator

from .. import config
from .base import CachedClient


class PolymarketClient:
    def __init__(self, *, offline: bool = False):
        self.gamma = CachedClient("polymarket", config.POLY_GAMMA_BASE, offline=offline)
        self.clob = CachedClient("polymarket_clob", config.POLY_CLOB_BASE, offline=offline)
        self.offline = offline

    def list_markets(self, **params: Any) -> Iterator[dict]:
        """e.g. closed=true, active=, tag_id=, related_tags=, slug=, limit=, offset=."""
        yield from self._paginate(self.gamma, "/markets", params)

    def list_events(self, **params: Any) -> Iterator[dict]:
        yield from self._paginate(self.gamma, "/events", params)

    def get_market(self, market_id: str) -> dict:
        return self.gamma.get(f"/markets/{market_id}")

    def prices_history(self, token_id: str, *, start_ts: int | None = None,
                       end_ts: int | None = None, fidelity: int | None = None,
                       interval: str | None = None) -> list[dict]:
        params: dict[str, Any] = {"market": token_id}
        if start_ts is not None:
            params["startTs"] = start_ts
        if end_ts is not None:
            params["endTs"] = end_ts
        if fidelity is not None:
            params["fidelity"] = fidelity
        if interval is not None:
            params["interval"] = interval
        return self.clob.get("/prices-history", params).get("history", [])

    @staticmethod
    def parse_token_ids(market: dict) -> list[str]:
        """`clobTokenIds` comes back as a JSON-encoded string array. Normalize to list."""
        raw = market.get("clobTokenIds")
        if raw is None:
            return []
        if isinstance(raw, list):
            return [str(t) for t in raw]
        try:
            return [str(t) for t in json.loads(raw)]
        except (json.JSONDecodeError, TypeError):
            return []

    @staticmethod
    def parse_outcomes(market: dict) -> list[str]:
        raw = market.get("outcomes")
        if isinstance(raw, list):
            return [str(o) for o in raw]
        try:
            return [str(o) for o in json.loads(raw)] if raw else []
        except (json.JSONDecodeError, TypeError):
            return []

    @staticmethod
    def _paginate(client: CachedClient, path: str, params: dict[str, Any]) -> Iterator[dict]:
        # Gamma caps page size (observed: 100), so advance offset by the actual
        # number returned and stop only on an empty page. Bound calls upstream
        # with itertools.islice to avoid walking the entire history.
        params = dict(params)
        params.setdefault("limit", 100)
        offset = int(params.get("offset", 0))
        while True:
            params["offset"] = offset
            body = client.get(path, params)
            items = body if isinstance(body, list) else body.get("data", [])
            if not items:
                break
            yield from items
            offset += len(items)
