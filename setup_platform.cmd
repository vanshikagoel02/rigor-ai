@echo off
setlocal
cd /d "%~dp0"
where npm >nul 2>nul
if errorlevel 1 (
 echo Install Node.js 24 LTS with npm, then reopen PowerShell.
 exit /b 1
)
call setup_windows.cmd
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip install -r requirements-platform.txt
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 exit /b 1
pushd frontend
call npm ci
if errorlevel 1 exit /b 1
call npm run build
if errorlevel 1 exit /b 1
popd
echo Ready. Run .\run_platform.cmd
