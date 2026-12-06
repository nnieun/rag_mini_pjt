"""Overload protection for LLM-backed endpoints.

Two limits, both in memory (one process):
- per-client rate: at most N requests per window for one client (IP or MCP),
- concurrency: at most M LLM requests running at once across all clients.

When either is hit the caller gets 429 with BUSY_MESSAGE and a Retry-After value,
instead of piling requests on the LLM provider. The same message is used when
the provider itself keeps answering 429 after our retries.
"""

import math
import os
import time
from collections import deque
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

BUSY_MESSAGE = "현재 사용량이 많습니다. 잠시 뒤에 다시 시도해 주세요."


class OverloadedError(Exception):
    """Raised when a request is rejected to protect the service."""

    def __init__(self, retry_after: int, reason: str = "rate_limit"):
        super().__init__(BUSY_MESSAGE)
        self.retry_after = max(1, int(retry_after))
        self.reason = reason  # rate_limit | concurrency | upstream


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


@dataclass
class UsageLimiter:
    requests_per_window: int = 10
    window_seconds: float = 60.0
    max_concurrent: int = 4
    busy_retry_after: int = 5
    enabled: bool = True
    clock: Callable[[], float] = time.monotonic
    _hits: dict[str, deque[float]] = field(default_factory=dict, repr=False)
    _running: int = field(default=0, repr=False)

    @classmethod
    def from_env(cls) -> "UsageLimiter":
        return cls(
            requests_per_window=_env_int("RAG_RATE_LIMIT_REQUESTS", 10),
            window_seconds=float(_env_int("RAG_RATE_LIMIT_WINDOW_SECONDS", 60)),
            max_concurrent=_env_int("RAG_MAX_CONCURRENT_LLM", 4),
            busy_retry_after=_env_int("RAG_BUSY_RETRY_AFTER_SECONDS", 5),
            enabled=os.getenv("RAG_RATE_LIMIT_ENABLED", "true").strip().lower()
            not in {"0", "false", "no", "off"},
        )

    @property
    def running(self) -> int:
        return self._running

    def check_rate(self, key: str) -> None:
        """Count one request for `key`; raise OverloadedError when over the limit."""
        if not self.enabled or self.requests_per_window <= 0:
            return
        now = self.clock()
        hits = self._hits.setdefault(key, deque())
        while hits and now - hits[0] >= self.window_seconds:
            hits.popleft()
        if len(hits) >= self.requests_per_window:
            wait = self.window_seconds - (now - hits[0])
            raise OverloadedError(math.ceil(wait), "rate_limit")
        hits.append(now)
        if len(self._hits) > 10_000:  # 오래된 클라이언트 정리
            for stale in [k for k, v in self._hits.items() if not v or now - v[-1] >= self.window_seconds]:
                del self._hits[stale]

    @asynccontextmanager
    async def slot(self, key: str):
        """Rate check + one concurrency slot for the duration of the block."""
        if not self.enabled:
            yield
            return
        self.check_rate(key)
        if self.max_concurrent > 0 and self._running >= self.max_concurrent:
            raise OverloadedError(self.busy_retry_after, "concurrency")
        self._running += 1
        try:
            yield
        finally:
            self._running -= 1
