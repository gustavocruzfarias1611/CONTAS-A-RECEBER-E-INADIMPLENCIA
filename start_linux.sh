#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ ! -f .env ]]; then
  echo "ERRO: copie .env.example para .env e preencha as credenciais."
  exit 1
fi
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
exec python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
