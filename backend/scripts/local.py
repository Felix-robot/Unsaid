"""One process for a look on one's own computer: SQLite, the host, a room, and the two timers the worker has on a
server. Started by ../run.sh. For anything real use compose.yml (Postgres, Redis, a worker)."""

import os
import secrets
import socket
import threading
import time
import uuid
from pathlib import Path

LOCAL = Path(__file__).resolve().parents[2] / ".local"
HOST, SAVED = "host@example.com", LOCAL / "room.txt"
SAYS = ("计算机大三，做前端，写过两个小程序", "做嵌入式，会画电路板", "学新闻，会剪视频")
PORT = int(os.environ.get("PORT", "8000"))
if SAVED.exists():
    code, password = SAVED.read_text().split()
    os.environ["STAGE_CODES"] = code

import uvicorn  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlmodel import Session, SQLModel  # noqa: E402

import app.models  # noqa: E402, F401
from app import crud  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.db import engine, init_db  # noqa: E402
from app.main import app as api  # noqa: E402
from app.models import UserCreate  # noqa: E402


def first_time() -> tuple[str, str]:
    password = secrets.token_urlsafe(9)
    SQLModel.metadata.create_all(engine)
    people = ["示例·周然", "示例·陈可", "示例·米娅"] if os.environ.get("PEOPLE") else []
    with Session(engine) as session:
        init_db(session)
        for i, name in enumerate(["主持人", *people]):
            mail = f"demo{i}@example.com" if i else HOST
            crud.create_user(session=session, user_create=UserCreate(email=mail, password=password, full_name=name))  # fmt: skip
    client = TestClient(api)

    def call(token: str, method: str, path: str, body: object = None) -> dict:
        head = {"Authorization": f"Bearer {token}", "Idempotency-Key": uuid.uuid4().hex}
        done = client.request(method, f"/api/v1{path}", headers=head, json=body)
        done.raise_for_status()
        return done.json()

    def login(mail: str) -> str:
        return client.post("/api/v1/login/access-token", data={"username": mail, "password": password}).json()["access_token"]  # fmt: skip

    host = login(HOST)
    room = call(host, "POST", "/communities", {"name": "Tiros"})["id"]
    code = call(host, "GET", f"/communities/{room}/invite-code")["code"]
    settings.STAGE_CODES = code
    for i in range(len(people)):
        one = login(f"demo{i + 1}@example.com")
        call(one, "POST", f"/invite-codes/{code}:join")
        page = {"handle": f"demo{i + 1}{uuid.uuid4().hex[:8]}", "display_name": people[i], "headline": SAYS[i]}
        call(one, "PUT", "/profiles/me/public", {**page, "visibility": "PUBLIC", "search_visible": True, "recommend_visible": True})  # fmt: skip
    SAVED.write_text(f"{code} {password}")
    SAVED.chmod(0o600)
    return code, password


def timers() -> None:
    from app.bump.heart import run_due
    from app.bump.service import ask_again

    while True:
        time.sleep(30)
        try:
            with Session(engine) as session:
                run_due(session)
                ask_again(session)
        except Exception as exc:
            print("timer:", exc)


if __name__ == "__main__":
    if not SAVED.exists():
        code, password = first_time()
    threading.Thread(target=timers, daemon=True).start()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))
            here = probe.getsockname()[0]
        except OSError:
            here = "localhost"
    print(
        f"\n  手机进群   http://{here}:{PORT}/join/{code}（同一个 Wi-Fi）"
        f"\n  大屏       http://localhost:{PORT}/stage/{code}"
        f"\n  主持人     {HOST}  {password}\n",
        flush=True,
    )
    uvicorn.run(api, host="0.0.0.0", port=PORT, log_level="warning")
