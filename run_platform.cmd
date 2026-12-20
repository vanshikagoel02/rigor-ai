@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\uvicorn.exe" (
 echo Run setup_platform.cmd first.
 exit /b 1
)
start "RIGOR-AI API" .venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
pushd frontend
call npm run dev
exit /b %errorlevel%
