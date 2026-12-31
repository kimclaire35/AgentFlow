"""Tests for the cache used by V3."""

import asyncio

import pytest

from src.cache import Cache


class Counter:
    """A slow function that counts how often it really runs."""

    def __init__(self):
        self.calls = 0

    async def compute(self):
        self.calls += 1
        await asyncio.sleep(0.01)
        return [{"units": 1}]


def test_repeated_key_is_computed_once():
    async def scenario():
        cache, counter = Cache(), Counter()
        first = await cache.get_or_compute("sql", "A", counter.compute)
        second = await cache.get_or_compute("sql", "A", counter.compute)
        await cache.get_or_compute("sql", "B", counter.compute)
        assert first == second
        assert counter.calls == 2  # once for A, once for B
        assert (cache.hits["sql"], cache.misses["sql"]) == (1, 2)

    asyncio.run(scenario())


def test_simultaneous_requests_share_one_computation():
    async def scenario():
        cache, counter = Cache(), Counter()
        lookups = [cache.get_or_compute("sql", "A", counter.compute) for _ in range(5)]
        await asyncio.gather(*lookups)
        assert counter.calls == 1
        assert (cache.hits["sql"], cache.misses["sql"]) == (4, 1)

    asyncio.run(scenario())


def test_changing_a_result_does_not_change_the_cache():
    async def scenario():
        cache, counter = Cache(), Counter()
        first = await cache.get_or_compute("sql", "A", counter.compute)
        first[0]["units"] = 999
        second = await cache.get_or_compute("sql", "A", counter.compute)
        assert second == [{"units": 1}]

    asyncio.run(scenario())


def test_errors_are_not_cached():
    async def fail():
        raise ValueError("temporary problem")

    async def scenario():
        cache, counter = Cache(), Counter()
        with pytest.raises(ValueError):
            await cache.get_or_compute("sql", "A", fail)
        assert await cache.get_or_compute("sql", "A", counter.compute) == [{"units": 1}]

    asyncio.run(scenario())


def test_disabled_cache_always_computes():
    async def scenario():
        cache, counter = Cache(enabled=False), Counter()
        await cache.get_or_compute("sql", "A", counter.compute)
        await cache.get_or_compute("sql", "A", counter.compute)
        assert counter.calls == 2
        assert not cache.hits and not cache.misses

    asyncio.run(scenario())
