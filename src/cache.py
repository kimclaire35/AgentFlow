"""A small in-memory cache that remembers results by key.

It never needs to expire anything: the database is read-only, and every
benchmark run starts with a new cache.
"""

import asyncio
import copy
from collections import Counter, defaultdict


class Cache:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.values = {}
        self.locks = defaultdict(asyncio.Lock)  # one lock per key
        # Counted per kind ("schema" or "sql"), because they behave differently.
        self.hits = Counter()
        self.misses = Counter()

    async def get_or_compute(self, kind, key, compute):
        """Return the saved value, or call compute() and save what it returns."""
        if not self.enabled:
            return await compute()

        # If two requests want the same missing key at once, the lock makes the
        # second wait for the first result instead of doing the work again.
        async with self.locks[kind, key]:
            if (kind, key) in self.values:
                self.hits[kind] += 1
            else:
                self.misses[kind] += 1
                # If compute() raises an error, nothing is saved.
                self.values[kind, key] = await compute()
            # Return a copy, so one request cannot change another's data.
            return copy.deepcopy(self.values[kind, key])
