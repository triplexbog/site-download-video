from __future__ import annotations

import threading
import time
from collections import defaultdict, deque


class RateLimitExceeded(RuntimeError):
    def __init__(self, retry_after: int) -> None:
        super().__init__("Слишком много запросов. Попробуйте чуть позже.")
        self.retry_after = retry_after


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            events = self._events[key]
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= limit:
                retry_after = max(1, int(events[0] + window_seconds - now) + 1)
                raise RateLimitExceeded(retry_after)
            events.append(now)
            if len(self._events) > 10000:
                for item_key, values in list(self._events.items())[:2000]:
                    while values and values[0] <= cutoff:
                        values.popleft()
                    if not values:
                        self._events.pop(item_key, None)
