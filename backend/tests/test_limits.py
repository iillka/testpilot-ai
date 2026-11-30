import pytest

from app.errors import AppError
from app.services.limits import RequestLimiter
from tests.fakes import run


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


async def use(limiter: RequestLimiter) -> None:
    async with limiter.slot():
        pass


def test_rate_limit_allows_n_per_minute_then_recovers() -> None:
    clock = Clock()
    limiter = RequestLimiter(per_minute=2, max_concurrent=5, clock=clock)
    run(use(limiter))
    run(use(limiter))
    with pytest.raises(AppError) as err:
        run(use(limiter))
    assert err.value.status_code == 429 and err.value.code == "rate_limited"
    assert "60 s" in err.value.message
    clock.now += 60
    run(use(limiter))


def test_concurrency_limit_and_slots_are_released_even_on_errors() -> None:
    limiter = RequestLimiter(per_minute=100, max_concurrent=1)

    async def scenario() -> None:
        async with limiter.slot():
            with pytest.raises(AppError) as err:
                async with limiter.slot():
                    pass
            assert err.value.code == "too_many_concurrent"
        assert limiter.active == 0
        with pytest.raises(RuntimeError):
            async with limiter.slot():
                raise RuntimeError("request failed")
        assert limiter.active == 0

    run(scenario())
