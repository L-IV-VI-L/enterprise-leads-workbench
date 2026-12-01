@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    uv venv --python 3.14 .venv
    if errorlevel 1 goto failed
)
fc /b requirements.txt .venv\workbench-requirements.txt >nul 2>nul
if errorlevel 1 (
    uv pip install --python ".venv\Scripts\python.exe" -r requirements.txt
    if errorlevel 1 goto failed
    copy /y requirements.txt .venv\workbench-requirements.txt >nul
    if errorlevel 1 goto failed
)

echo Open http://127.0.0.1:8765/login
".venv\Scripts\python.exe" -m uvicorn backend.server:app --host 127.0.0.1 --port 8765
if errorlevel 1 goto failed
exit /b 0

:failed
echo The workbench could not start. Check the error above.
pause
exit /b 1
