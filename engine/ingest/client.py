"""Polite HTTP client for the official FPL API (no key needed)."""
from __future__ import annotations

import time
from typing import Any, Callable

import requests

from engine.config import Config

UPDATING_TEXT = "The game is being updated"
BACKOFF_S = (2, 4, 8, 16, 32)


class FplHttpError(RuntimeError):
    """Non-retryable or exhausted HTTP failure."""


class GameUpdating(FplHttpError):
    """FPL is mid-update (usually around a gameweek rollover). Try again later."""


class FplClient:
    def __init__(
        self,
        config: Config,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.config = config
        self.session = session or requests.Session()
        self.session.headers.update({"User-Agent": config.user_agent})
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None
        self.request_count = 0

    def _throttle(self) -> None:
        if self._last_request is not None:
            wait = self.config.min_interval_s - (self._clock() - self._last_request)
            if wait > 0:
                self._sleep(wait)
        self._last_request = self._clock()

    def get_json(self, path: str) -> Any:
        url = self.config.base_url + path.lstrip("/")
        last_err: str = ""
        updating = False
        for attempt in range(self.config.max_retries + 1):
            if attempt:
                self._sleep(BACKOFF_S[min(attempt - 1, len(BACKOFF_S) - 1)])
            self._throttle()
            self.request_count += 1
            try:
                resp = self.session.get(url, timeout=self.config.timeout_s)
            except (requests.ConnectionError, requests.Timeout) as exc:
                last_err, updating = f"{type(exc).__name__}: {exc}", False
                continue
            body_start = resp.text[:500] if resp.status_code != 200 else ""
            if resp.status_code == 503 or UPDATING_TEXT in body_start:
                last_err, updating = f"{resp.status_code} game updating", True
                continue
            if resp.status_code >= 500:
                last_err, updating = f"HTTP {resp.status_code}", False
                continue
            if resp.status_code != 200:
                raise FplHttpError(f"GET {url} -> HTTP {resp.status_code}")
            try:
                return resp.json()
            except ValueError:
                if UPDATING_TEXT in resp.text[:2000]:
                    last_err, updating = "game updating (HTML page)", True
                    continue
                raise FplHttpError(f"GET {url} returned non-JSON body")
        cls = GameUpdating if updating else FplHttpError
        raise cls(f"GET {url} failed after {self.config.max_retries + 1} attempts: {last_err}")
