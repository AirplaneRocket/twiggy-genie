"""Tiny in-memory sliding-window limiter (single Cloud Run instance)."""

import threading
import time
from collections import defaultdict, deque

_ALL: list["RateLimiter"] = []


class RateLimiter:
    def __init__(self, limit: int, window: float = 60.0):
        self.limit, self.window = limit, window
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()
        _ALL.append(self)

    def allow(self, key: str, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] >= self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            if len(self._hits) > 50_000:  # evict empty/old buckets
                for k in [k for k, v in self._hits.items() if not v or now - v[-1] >= self.window]:
                    del self._hits[k]
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def reset_all() -> None:
    for rl in _ALL:
        rl.reset()


eval_token_limiter = RateLimiter(30)
eval_token_global_limiter = RateLimiter(300)
chat_user_limiter = RateLimiter(10)
chat_global_limiter = RateLimiter(60)
