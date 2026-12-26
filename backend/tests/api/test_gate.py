"""More requests at once than database connections (app.core.gate)."""

import asyncio
import threading
import time

import httpx
from fastapi import Depends, FastAPI
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import QueuePool

from app.core import gate


def site(limit: int | None, tmp: str) -> FastAPI:
    engine = create_engine(f"sqlite:///{tmp}/g.db", poolclass=QueuePool, pool_size=4, max_overflow=0, pool_timeout=2, connect_args={"check_same_thread": False})  # fmt: skip
    app = FastAPI()

    def db():  # type: ignore[no-untyped-def]
        with Session(engine) as session:
            yield session

    def user(session: Session = Depends(db)) -> Session:
        session.execute(text("select 1"))
        return session

    @app.get("/api/x")
    def x(session: Session = Depends(user)) -> int:
        time.sleep(0.01)
        return session.execute(text("select 1")).scalar_one()

    if limit:
        app.add_middleware(
            gate.DatabaseGate, limit=limit, prefix="/api", skip=("/api/no",)
        )
    return app


def ask(app: FastAPI, n: int) -> list[int]:
    async def go() -> list[int]:
        way = httpx.ASGITransport(app, raise_app_exceptions=False)
        async with httpx.AsyncClient(
            transport=way, base_url="http://t", timeout=30
        ) as c:
            return [
                r.status_code
                for r in await asyncio.gather(*(c.get("/api/x") for _ in range(n)))
            ]

    return asyncio.run(go())


def test_a_crowd_gets_through(tmp_path) -> None:  # type: ignore[no-untyped-def]
    (tmp_path / "a").mkdir()
    assert 500 in ask(site(None, str(tmp_path / "a")), 120)  # what happened without it
    started = time.monotonic()
    assert set(ask(site(3, str(tmp_path)), 120)) == {200}
    assert time.monotonic() - started < 5 and threading.active_count() < 200


def test_too_long_a_wait_says_so(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(gate, "WAIT", 0.05)

    async def slow(_scope, _receive, send) -> None:  # type: ignore[no-untyped-def]
        await asyncio.sleep(0.3)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    app = gate.DatabaseGate(slow, limit=1, prefix="/api", skip=("/api/no",))

    async def go() -> tuple[list[int], int]:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://t"
        ) as c:
            both = [
                r.status_code
                for r in await asyncio.gather(c.get("/api/x"), c.get("/api/x"))
            ]
            streams = await asyncio.gather(
                c.get("/api/x"), c.get("/api/a/events"), c.get("/api/no/1")
            )
            return sorted(both), sum(r.status_code == 200 for r in streams)

    assert asyncio.run(go()) == ([200, 503], 3)
