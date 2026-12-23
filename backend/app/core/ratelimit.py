"""In-memory sliding-window rate limiter.

Prototype-grade limiter that guards login/register/event/verification endpoints.
This is intentionally single-process; a deployment behind multiple workers
should move this to Redis, but for the demo scope it is correct and lightweight.
"""
from __future__ import annotations

import time
from collections import OrderedDict, deque

from fastapi import HTTPException

from backend.app.core.config import settings


class SlidingWindowLimiter:
    def __init__(
        self,
        max_requests: int,
        window_seconds: int = 60,
        max_keys: int = 10_000,
    ) -> None:
        self._max = max_requests
        self._window = window_seconds
        self._max_keys = max(100, max_keys)
        self._hits: OrderedDict[str, deque] = OrderedDict()

    def _evict_if_needed(self, now: float) -> None:
        if len(self._hits) < self._max_keys:
            return
        stale = [k for k, dq in list(self._hits.items()) if not dq or (now - dq[-1] > self._window)]
        for k in stale:
            self._hits.pop(k, None)
        while len(self._hits) >= self._max_keys:
            self._hits.popitem(last=False)

    def check(self, key: str) -> None:
        now = time.time()
        q = self._hits.get(key)
        if q is None:
            self._evict_if_needed(now)
            q = deque()
            self._hits[key] = q
        else:
            self._hits.move_to_end(key)
        while q and now - q[0] > self._window:
            q.popleft()
        if len(q) >= self._max:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded. Try again in {int(self._window - (now - q[0]))}s.",
            )
        q.append(now)

    def reset(self, key: str) -> None:
        self._hits.pop(key, None)


# Shared instances (one per concern so a flood of logins can't starve events).
login_limiter = SlidingWindowLimiter(settings.login_rate_limit_per_minute)
register_limiter = SlidingWindowLimiter(settings.login_rate_limit_per_minute)
event_limiter = SlidingWindowLimiter(settings.event_rate_limit_per_minute)
verification_limiter = SlidingWindowLimiter(settings.event_rate_limit_per_minute)
