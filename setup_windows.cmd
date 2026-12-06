@echo off
setlocal
cd /d "%~dp0"
if not exist requirements.lock goto wrongfolder
if not exist requirements-parser.txt goto wrongfolder
if exist ".venv\Scripts\python.exe" goto checkpython
where py >nul 2>nul
if errorlevel 1 goto plainpython
py -3.12 -m venv .venv
if not errorlevel 1 goto checkpython
:plainpython
python -c "import sys,struct; sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 goto needpython
python -m venv .venv
if errorlevel 1 exit /b 1
:checkpython
".venv\Scripts\python.exe" -c "import sys,struct; print(sys.executable,sys.version); sys.exit(0 if sys.version_info[:2]==(3,12) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 goto needpython
".venv\Scripts\python.exe" -m pip install -r requirements.lock -r requirements-parser.txt
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip check
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m scripts.setup_models --reranker
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m scripts.verify_phase2
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m scripts.verify_phase3
if errorlevel 1 exit /b 1
echo Ready. Run .\.venv\Scripts\python.exe -m streamlit run app.py
exit /b 0
:needpython
echo Install 64-bit Python 3.12. Use a fresh folder if the existing .venv is incompatible.
exit /b 1
:wrongfolder
echo Missing dependency files. Use the rigor-v2/phase-3-corrective-retrieval branch.
exit /b 1
