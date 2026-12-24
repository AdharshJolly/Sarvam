"""Limits on what one caller can send (CL-45): repeated attempts, such as guessing a password, and
the size of a request.

One process serves the whole app, so attempts are counted in memory; a restart forgets them.
"""

from __future__ import annotations

import re
import time
from collections import deque
from collections.abc import Callable

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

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


class BodyLimit:
    """Refuses a request body over `most` bytes. The bytes that arrive are counted: a body sent in
    chunks declares no size. A body within the limit is read first and then handed on."""

    def __init__(self, app: ASGIApp, most: int, except_for: re.Pattern[str]) -> None:
        self.app, self.most, self.except_for = app, most, except_for

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self.except_for.fullmatch(scope["path"]):
            return await self.app(scope, receive, send)
        headers = dict(scope["headers"])
        size = headers.get(b"content-length", b"")
        if size.isdigit():
            if int(size) > self.most:
                return await self._refuse(scope, receive, send)
        elif b"transfer-encoding" not in headers:
            return await self.app(scope, receive, send)  # no body
        read: deque[Message] = deque()
        total, more = 0, True
        while more:
            message = await receive()
            read.append(message)
            total += len(message.get("body", b""))
            if total > self.most:
                return await self._refuse(scope, receive, send)
            more = message["type"] == "http.request" and message.get("more_body", False)

        async def again() -> Message:
            return read.popleft() if read else await receive()

        await self.app(scope, again, send)

    async def _refuse(self, scope: Scope, receive: Receive, send: Send) -> None:
        answer = JSONResponse(
            {"detail": "The request is too large"}, 413, {"Connection": "close"}
        )  # the rest of the body is not read
        await answer(scope, receive, send)
