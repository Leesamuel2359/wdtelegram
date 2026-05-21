from __future__ import annotations

import asyncio
import random
import time
from collections import defaultdict


class UserRateLimiter:
    def __init__(self, max_requests: int = 5, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[int, list[float]] = defaultdict(list)

    def allow(self, user_id: int) -> bool:
        now = time.monotonic()
        hits = [ts for ts in self._hits[user_id] if now - ts < self.window_seconds]
        self._hits[user_id] = hits
        if len(hits) >= self.max_requests:
            return False
        hits.append(now)
        return True


async def random_delay(min_seconds: float, max_seconds: float) -> None:
    await asyncio.sleep(random.uniform(min_seconds, max_seconds))

