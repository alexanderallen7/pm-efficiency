"""Caching HTTP layer shared by both platform clients.

Reproducibility requirement: every distinct GET (url + params) is cached to disk
on first call. Re-running reads from cache and never hits the network, so a
reviewer can clone, run the pipeline, and reproduce every number offline.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any

import requests

from .. import config


class CachedClient:
    def __init__(self, platform: str, base_url: str, *, offline: bool = False):
        self.platform = platform
        self.base_url = base_url.rstrip("/")
        self.offline = offline
        self.cache_dir = config.CACHE_DIR / platform
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": config.USER_AGENT,
                                      "Accept": "application/json"})
        self._last_call = 0.0

    def _cache_path(self, path: str, params: dict[str, Any] | None) -> Path:
        key = json.dumps({"path": path, "params": params or {}}, sort_keys=True)
        digest = hashlib.sha256(key.encode()).hexdigest()[:24]
        safe = path.strip("/").replace("/", "_") or "root"
        return self.cache_dir / f"{safe}__{digest}.json"

    def get(self, path: str, params: dict[str, Any] | None = None, *,
            force_refresh: bool = False) -> Any:
        cache_path = self._cache_path(path, params)
        if cache_path.exists() and not force_refresh:
            return json.loads(cache_path.read_text(encoding="utf-8"))["body"]

        if self.offline:
            raise RuntimeError(
                f"offline mode: no cached response for {path} {params!r}. "
                "Run the pipeline online once to populate the cache.")

        # Be polite: space out live calls.
        elapsed = time.time() - self._last_call
        if elapsed < config.REQUEST_PAUSE_S:
            time.sleep(config.REQUEST_PAUSE_S - elapsed)

        url = f"{self.base_url}/{path.lstrip('/')}"
        resp = self._session.get(url, params=params, timeout=config.REQUEST_TIMEOUT)
        self._last_call = time.time()
        resp.raise_for_status()
        body = resp.json()

        cache_path.write_text(json.dumps(
            {"url": resp.url, "fetched_at": int(time.time()), "body": body},
            separators=(",", ":")), encoding="utf-8")
        return body
