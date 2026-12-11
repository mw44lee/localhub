@echo off
chcp 65001 >nul
REM 로컬허브 수발주관리 실행 — 이 파일을 더블클릭하면 브라우저가 열립니다.
cd /d "%~dp0"
if not exist backend\.venv\Scripts\python.exe (
  echo [처음 실행] 파이썬 환경을 만듭니다...
  py -3.14 -m venv backend\.venv || py -m venv backend\.venv
  backend\.venv\Scripts\python -m pip install -r backend\requirements.txt
)
if not exist data\localhub.db (
  echo [처음 실행] DB를 만들고 10월/11월 이력을 학습합니다...
  pushd backend & .venv\Scripts\python -m app.seed --learn & popd
)
start "" http://localhost:8000
cd backend
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
