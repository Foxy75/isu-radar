@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo IsuRadar virtual environment not found.
    echo Developer step: run "uv sync --extra dev" once in this folder.
    pause
    exit /b 1
)

echo Starting IsuRadar Control Room at http://localhost:8501 ...
".venv\Scripts\python.exe" -m streamlit run dashboard\app.py --server.address 127.0.0.1 --server.port 8501 --server.headless false --browser.gatherUsageStats false
if errorlevel 1 (
    echo.
    echo Streamlit stopped with an error. Check the message above.
    pause
)
