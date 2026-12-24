"""A small in-memory limit on repeated attempts, such as guessing a password (CL-45).

One process serves the whole app, so memory is enough; a restart forgets the counts.
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable

MAX_KEYS = 10_000


class Attempts:
    def __init__(
        self, allowed: int, seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self.allowed, self.seconds, self.clock = allowed, seconds, clock
        self._seen: dict[str, deque[float]] = {}

    def _recent(self, key: str) -> deque[float]:
        seen = self._seen.get(key) or deque()
        while seen and seen[0] <= self.clock() - self.seconds:
            seen.popleft()
        return seen

    def blocked(self, key: str) -> bool:
        return len(self._recent(key)) >= self.allowed

    def add(self, key: str) -> None:
        if len(self._seen) >= MAX_KEYS:
            self._seen = {k: v for k in list(self._seen) if (v := self._recent(k))}
            while len(self._seen) >= MAX_KEYS:
                self._seen.pop(next(iter(self._seen)))
        seen = self._recent(key)
        seen.append(self.clock())
        self._seen[key] = seen

    def clear(self, key: str) -> None:
        self._seen.pop(key, None)
