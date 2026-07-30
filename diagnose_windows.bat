@echo off
setlocal
cd /d %~dp0
if not exist .env (
  echo ERRO: o arquivo .env nao foi encontrado.
  pause
  exit /b 1
)
if not exist .venv (
  py -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python scripts\probe_database.py
echo.
echo Os arquivos de diagnostico foram salvos na pasta runtime.
if exist runtime start "" runtime
pause
