import asyncio
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.ai import prompts
from app.ai.base import AIProvider, AIUnavailableError, FailureAnalysisResult, SanitisedExchange, SanitisedFailure, TestGenerationResult
from app.ai.sanitizer import input_hash, sanitize_text


class AICache:
    def __init__(self, max_entries: int = 200, ttl_seconds: float = 3600, clock: Callable[[], float] = time.monotonic) -> None:
        self.max_entries = max_entries
        self.ttl_seconds = ttl_seconds
        self._clock = clock
        self._entries: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._pending: dict[str, asyncio.Future[Any]] = {}
        self.hits = 0
        self.misses = 0

    def _get(self, key: str) -> tuple[bool, Any]:
        entry = self._entries.get(key)
        if entry is None:
            return False, None
        stored_at, value = entry
        if self._clock() - stored_at > self.ttl_seconds:
            del self._entries[key]
            return False, None
        self._entries.move_to_end(key)
        return True, value

    async def get_or_compute(self, key: str, compute: Callable[[], Awaitable[Any]]) -> Any:
        found, value = self._get(key)
        if found:
            self.hits += 1
            return value
        if key in self._pending:
            self.hits += 1
            return await asyncio.shield(self._pending[key])
        self.misses += 1
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        self._pending[key] = future
        try:
            value = await compute()
        except BaseException as exc:
            future.set_exception(exc)
            future.exception()
            raise
        finally:
            del self._pending[key]
        future.set_result(value)
        self._entries[key] = (self._clock(), value)
        while len(self._entries) > self.max_entries:
            self._entries.popitem(last=False)
        return value


@dataclass
class AIStatus:
    last_error_code: str | None = None
    last_error_message: str | None = None
    last_success_at: datetime | None = None
    last_checked_at: datetime | None = None

    def success(self) -> None:
        self.last_error_code, self.last_error_message = None, None
        self.last_success_at = self.last_checked_at = datetime.now(UTC)

    def failure(self, error: AIUnavailableError) -> None:
        self.last_error_code, self.last_error_message = error.code, error.message
        self.last_checked_at = datetime.now(UTC)


class CachedProvider:
    def __init__(self, inner: AIProvider, cache: AICache, status: AIStatus) -> None:
        self.inner = inner
        self.cache = cache
        self.status = status
        self.name, self.model, self.is_mock = inner.name, inner.model, inner.is_mock

    def _key(self, purpose: str, version: str, payload: SanitisedExchange | SanitisedFailure, extra: str = "") -> str:
        return f"{self.name}|{self.model}|{version}|{input_hash(payload, purpose)}|{extra}"

    async def _tracked(self, call: Callable[[], Awaitable[Any]]) -> Any:
        try:
            result = await call()
        except AIUnavailableError as exc:
            self.status.failure(exc)
            raise
        self.status.success()
        return result

    async def generate_tests(self, exchange: SanitisedExchange, documentation: str | None = None) -> TestGenerationResult:
        doc = sanitize_text(documentation, prompts.MAX_DOCUMENTATION_CHARS) if documentation else ""
        key = self._key("test_generation", prompts.TESTS_PROMPT_VERSION, exchange, doc)
        return await self.cache.get_or_compute(key, lambda: self._tracked(lambda: self.inner.generate_tests(exchange, documentation)))

    async def analyse_failure(self, failure: SanitisedFailure) -> FailureAnalysisResult:
        key = self._key("failure_analysis", prompts.ANALYSIS_PROMPT_VERSION, failure)
        return await self.cache.get_or_compute(key, lambda: self._tracked(lambda: self.inner.analyse_failure(failure)))

    async def check(self) -> None:
        check = getattr(self.inner, "check", None)
        if check is None:
            self.status.success()
            return
        await self._tracked(check)
