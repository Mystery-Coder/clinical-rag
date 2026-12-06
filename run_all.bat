@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist .venv\Scripts\python.exe (
    echo Python virtual environment is missing. Run start_dev.sh first.
    exit /b 1
)
start "CDSS API" cmd.exe /d /k ".venv\Scripts\python.exe -m uvicorn cdss.api:app --app-dir src --reload --reload-dir src --host 127.0.0.1 --port 8000"
if errorlevel 1 exit /b 1
start "CDSS Web" /d "%~dp0web" cmd.exe /d /k "npm run dev -- --hostname 127.0.0.1 --port 3000"
if errorlevel 1 exit /b 1
