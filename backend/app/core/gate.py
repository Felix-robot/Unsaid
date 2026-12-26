"""No more requests at work than there are database connections for them.

A request keeps its connection from the first query to the end, and passes through the thread pool several times on
the way. With more requests than connections, the ones without fill all the threads waiting for one, and the ones
with a connection wait for a thread to go on and give it back: nothing moves until DB_POOL_TIMEOUT, then many fail
(12-26: 50 people signing up at the same moment, 14 errors, processor idle). Here the rest wait outside, holding
neither."""

import asyncio

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

WAIT = 25  # seconds


class DatabaseGate:
    def __init__(self, app: ASGIApp, *, limit: int, prefix: str, skip: tuple[str, ...]) -> None:  # fmt: skip
        self.app, self.prefix, self.skip = app, prefix, skip
        self.free = asyncio.Semaphore(limit)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if (
            scope["type"] != "http"
            or not path.startswith(self.prefix)
            # streams stay open for minutes, uploads take as long as the phone's line
            or path.endswith(("/events", "/stream"))
            or path.startswith(self.skip)
        ):
            await self.app(scope, receive, send)
            return
        try:
            async with asyncio.timeout(WAIT):
                await self.free.acquire()
        except TimeoutError:
            body = {"title": "人有点多", "status": 503, "detail": "人有点多，过几秒再试", "code": "SERVER_BUSY"}  # fmt: skip
            await JSONResponse(body, 503, {"Retry-After": "3"}, "application/problem+json")(scope, receive, send)  # fmt: skip
            return
        try:
            await self.app(scope, receive, send)
        finally:
            self.free.release()
