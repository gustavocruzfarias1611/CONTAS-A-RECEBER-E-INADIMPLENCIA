$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not (Test-Path ".\.env")) {
    Write-Host "ERRO: arquivo .env nao encontrado nesta pasta." -ForegroundColor Red
    exit 1
}

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Host "ERRO: ambiente .venv nao encontrado. Execute start_windows.bat uma vez." -ForegroundColor Red
    exit 1
}

if (-not (Test-Path ".\scripts\inventory_schema.py")) {
    Write-Host "ERRO: scripts\inventory_schema.py nao encontrado." -ForegroundColor Red
    exit 1
}

Write-Host "Coletando inventario do esquema em modo somente leitura..." -ForegroundColor Cyan
& .\.venv\Scripts\python.exe .\scripts\inventory_schema.py
if ($LASTEXITCODE -ne 0) {
    Write-Host "Falha no inventario. Consulte runtime\inventory_error.txt" -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host "" 
Write-Host "Arquivo criado:" -ForegroundColor Green
Write-Host "$Root\runtime\inventario_esquema_compartilhavel.zip"
