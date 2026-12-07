@echo off
REM Lance le backend (API + web + traitement Gemma). Ollama doit tourner.
cd /d %~dp0backend
call .venv\Scripts\activate
uvicorn app.main:app --host 0.0.0.0 --port 8000
pause
