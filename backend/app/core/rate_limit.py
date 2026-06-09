from __future__ import annotations

from dataclasses import dataclass
from threading import Lock
from time import time


@dataclass
class _Bucket:
    started_at: float
    count: int = 0


class FixedWindowRateLimiter:
    def __init__(self, max_attempts: int, window_seconds: int) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._buckets: dict[str, _Bucket] = {}
        self._lock = Lock()

    def hit(self, key: str, now: float | None = None) -> bool:
        current = time() if now is None else now
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None or current - bucket.started_at >= self.window_seconds:
                self._buckets[key] = _Bucket(started_at=current, count=1)
                return True
            if bucket.count >= self.max_attempts:
                return False
            bucket.count += 1
            return True
