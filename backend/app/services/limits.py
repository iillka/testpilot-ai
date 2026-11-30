import time
from collections import deque
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from app.errors import AppError

WINDOW_SECONDS = 60.0


class RequestLimiter:
    def __init__(self, per_minute: int, max_concurrent: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.per_minute = per_minute
        self.max_concurrent = max_concurrent
        self._clock = clock
        self._recent: deque[float] = deque()
        self.active = 0

    def _forget_old(self, now: float) -> None:
        while self._recent and now - self._recent[0] >= WINDOW_SECONDS:
            self._recent.popleft()

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        now = self._clock()
        self._forget_old(now)
        if len(self._recent) >= self.per_minute:
            wait = max(1, round(WINDOW_SECONDS - (now - self._recent[0])))
            raise AppError(429, "rate_limited", f"Too many requests: the limit is {self.per_minute} per minute. Try again in {wait} s.")
        if self.active >= self.max_concurrent:
            raise AppError(429, "too_many_concurrent", f"{self.max_concurrent} requests are already running. Wait for one to finish.")
        self._recent.append(now)
        self.active += 1
        try:
            yield
        finally:
            self.active -= 1
