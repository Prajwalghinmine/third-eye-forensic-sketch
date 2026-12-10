@echo off
REM Start Third Eye locally. First-time setup: see README.md ("Quick start").
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Run:  python -m venv .venv  ^&^&  .venv\Scripts\python -m pip install -r requirements.txt
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -m streamlit run app.py
