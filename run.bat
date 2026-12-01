@echo off
REM Chay app tren Windows: double-click run.bat -> mo http://localhost:8000
cd /d "%~dp0"
where ffmpeg >nul 2>nul || (echo Can cai ffmpeg truoc: winget install Gyan.FFmpeg & pause & exit /b 1)
if not exist .venv python -m venv .venv
call .venv\Scripts\activate.bat
pip install -q -U -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
