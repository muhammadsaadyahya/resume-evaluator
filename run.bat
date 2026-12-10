@echo off
cd /d "%~dp0"
if not exist .venv ( python -m venv .venv && .venv\Scripts\python -m pip install -r requirements.txt )
if not exist .env ( copy .env.example .env >nul && echo Created .env - add your GROQ_API_KEY to it, then run again. && exit /b 1 )
start "" http://127.0.0.1:8000
.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --reload --port 8000
