$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".env")) {
  Write-Host "ERRO: o arquivo .env nao foi encontrado." -ForegroundColor Red
  exit 1
}
if (-not (Test-Path ".venv\Scripts\python.exe")) {
  Write-Host "Criando ambiente Python..." -ForegroundColor Cyan
  py -m venv .venv
}

& .\.venv\Scripts\python.exe -m pip install -r requirements.txt | Out-Host
& .\.venv\Scripts\python.exe .\scripts\test_real_query.py

if ($LASTEXITCODE -ne 0) {
  Write-Host "A consulta nao foi validada. Consulte runtime\consulta_real_erro.txt." -ForegroundColor Red
  exit $LASTEXITCODE
}

Write-Host "Consulta real validada com sucesso." -ForegroundColor Green
