@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo The Python virtual environment is missing. Follow the Windows setup in README.md.
    pause
    exit /b 1
)
if not exist "frontend\dist\index.html" (
    echo The dashboard has not been built. Follow the Windows setup in README.md.
    pause
    exit /b 1
)
echo Open http://127.0.0.1:8000 after LedgerLens starts. Press Ctrl+C to stop the server.
".venv\Scripts\python.exe" -m app
if errorlevel 1 pause
