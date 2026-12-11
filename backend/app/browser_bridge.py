"""브라우저 체험판(Pyodide) 전용 연결부.

사무실 PC에서는 uvicorn 서버가 API 요청을 받지만, 체험판에서는 브라우저의 워커가
이 모듈의 handle() 을 직접 불러 같은 FastAPI 앱에 요청을 넘긴다. (서버 없이 동작)
"""
from __future__ import annotations

import json
from urllib.parse import unquote

import anyio.to_thread


# 브라우저에는 스레드가 없으므로, '다른 스레드에서 실행' 요청을 그 자리에서 바로 실행한다.
async def _run_sync_inline(func, *args, abandon_on_cancel=False, cancellable=None, limiter=None):
    return func(*args)


anyio.to_thread.run_sync = _run_sync_inline

from .main import app  # noqa: E402  (위 패치 뒤에 불러와야 한다)
from .seed import init_db, seed_rules, seed_workflow  # noqa: E402
from .masters.schools import seed_schools  # noqa: E402
from .db import SessionLocal  # noqa: E402


def startup() -> None:
    """체험판 DB는 학습 기록이 들어 있는 상태로 배포된다. 빠진 표·기본값만 채운다."""
    init_db()
    db = SessionLocal()
    try:
        seed_schools(db)
        seed_rules(db)
        seed_workflow(db)
    finally:
        db.close()


async def handle(method: str, path: str, query: str, headers_json: str, body) -> tuple:
    headers = json.loads(headers_json)
    body_bytes = bytes(body.to_py()) if hasattr(body, "to_py") else b""
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": unquote(path),
        "raw_path": path.encode("latin-1"),
        "root_path": "",
        "query_string": query.encode("latin-1"),
        "headers": [(k.lower().encode("latin-1"), str(v).encode("latin-1")) for k, v in headers],
        "client": ("127.0.0.1", 0),
        "server": ("localhost", 80),
    }
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body_bytes, "more_body": False}
        return {"type": "http.disconnect"}

    status = 500
    out_headers: list[tuple[str, str]] = []
    chunks: list[bytes] = []

    async def send(msg):
        nonlocal status
        if msg["type"] == "http.response.start":
            status = msg["status"]
            out_headers.extend((k.decode("latin-1"), v.decode("latin-1")) for k, v in msg.get("headers", []))
        elif msg["type"] == "http.response.body":
            chunks.append(msg.get("body", b""))

    await app(scope, receive, send)
    return status, json.dumps(out_headers), b"".join(chunks)
