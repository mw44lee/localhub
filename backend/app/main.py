"""FastAPI 앱. API(/api) + 빌드된 화면(frontend/dist) 을 함께 제공한다."""
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .api.routes import router
from .config import REPO_DIR
from .seed import seed_all

app = FastAPI(title="로컬허브 수발주관리")
app.include_router(router)

DIST = REPO_DIR / "frontend" / "dist"


@app.on_event("startup")
def _startup() -> None:
    seed_all(learn=False)


if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
