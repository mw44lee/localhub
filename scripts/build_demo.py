"""브라우저 체험판(GitHub Pages) 빌드.

1) 샘플 발주서(10월·11월)로 학습한 기본 DB를 새로 만든다  → frontend/public-demo/py/seed.db
2) 백엔드 파이썬 코드를 묶는다                              → frontend/public-demo/py/app.zip
3) 화면을 체험판 모드로 빌드한다                            → frontend/dist-demo/

실행:  backend\\.venv\\Scripts\\python scripts\\build_demo.py
"""
from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "frontend" / "public-demo" / "py"


def build_seed_db() -> None:
    tmp = Path(tempfile.mkdtemp(prefix="localhub_demo_"))
    os.environ["DATA_DIR"] = str(tmp)
    for k in ("SMTP_USER", "SMTP_PASSWORD"):
        os.environ[k] = ""
    sys.path.insert(0, str(REPO / "backend"))
    from app.db import engine
    from app.seed import seed_all

    print("학습 중…", seed_all(learn=True))
    engine.dispose()
    src = sqlite3.connect(tmp / "localhub.db")
    dst_path = OUT / "seed.db"
    dst_path.unlink(missing_ok=True)
    dst = sqlite3.connect(dst_path)
    src.backup(dst)
    src.close()
    dst.execute("DELETE FROM audit_log")
    dst.commit()
    dst.execute("PRAGMA journal_mode=DELETE")
    dst.execute("VACUUM")
    dst.close()
    shutil.rmtree(tmp, ignore_errors=True)
    print("seed.db", dst_path.stat().st_size // 1024, "KB")
    write_seed_ver()


def write_seed_ver() -> None:
    """seed.db 내용이 바뀌면 값이 바뀌는 표식. 체험판은 이 값이 달라지면 예전 자료를 새 기본 자료로 바꾼다."""
    import hashlib
    h = hashlib.sha256((OUT / "seed.db").read_bytes()).hexdigest()[:16]
    (OUT / "seed.ver").write_text(h)
    print("seed.ver", h)


def build_app_zip() -> None:
    dst = OUT / "app.zip"
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        for f in (REPO / "backend" / "app").rglob("*.py"):
            z.write(f, f.relative_to(REPO).as_posix())
    print("app.zip", dst.stat().st_size // 1024, "KB")


def build_frontend() -> None:
    npm = "npm.cmd" if os.name == "nt" else "npm"
    subprocess.run([npm, "run", "build:demo"], cwd=REPO / "frontend", check=True)
    (REPO / "frontend" / "dist-demo" / ".nojekyll").write_text("")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    # 사용 안내는 frontend/public/guide.html 하나만 고치고, 체험판에는 빌드 때 복사한다
    import shutil
    shutil.copyfile(REPO / "frontend" / "public" / "guide.html", REPO / "frontend" / "public-demo" / "guide.html")
    shutil.copytree(REPO / "frontend" / "public" / "guide", REPO / "frontend" / "public-demo" / "guide", dirs_exist_ok=True)
    if "--skip-db" not in sys.argv or not (OUT / "seed.db").exists():
        build_seed_db()
    else:
        write_seed_ver()
    build_app_zip()
    build_frontend()
    print("완료:", REPO / "frontend" / "dist-demo")
