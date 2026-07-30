@echo off
setlocal
cd /d %~dp0
if not exist .env (
  echo ERRO: copie .env.example para .env e preencha as credenciais.
  pause
  exit /b 1
)
if not exist .venv (
  py -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
pause
