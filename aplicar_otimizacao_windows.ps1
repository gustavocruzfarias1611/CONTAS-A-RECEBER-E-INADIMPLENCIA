$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".\.env")) {
    throw "Arquivo .env não encontrado nesta pasta."
}
if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    throw "Ambiente Python .venv não encontrado. Execute start_windows.bat uma vez."
}

function Set-EnvValue([string]$Name, [string]$Value) {
    $path = (Resolve-Path ".\.env").Path
    $lines = [System.IO.File]::ReadAllLines($path)
    $found = $false
    for ($i = 0; $i -lt $lines.Length; $i++) {
        if ($lines[$i] -match ("^\s*" + [regex]::Escape($Name) + "=")) {
            $lines[$i] = "$Name=$Value"
            $found = $true
        }
    }
    if (-not $found) { $lines += "$Name=$Value" }
    $utf8SemBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllLines($path, $lines, $utf8SemBom)
}

Write-Host "Aplicando parâmetros para a carga real..." -ForegroundColor Cyan
Set-EnvValue "DB_STATEMENT_TIMEOUT_MS" "600000"
Set-EnvValue "DB_MAX_ROWS" "50000"
Set-EnvValue "SOURCE_SQL_FILE" "config/source.sql"

Remove-Item ".\runtime\consulta_real_erro.txt" -Force -ErrorAction SilentlyContinue
Remove-Item ".\runtime\consulta_real_resumo.json" -Force -ErrorAction SilentlyContinue

Write-Host "Executando consulta otimizada..." -ForegroundColor Cyan
& .\.venv\Scripts\python.exe .\scripts\test_real_query.py
if ($LASTEXITCODE -ne 0) {
    Write-Host "A consulta ainda não foi concluída. Consulte runtime\consulta_real_erro.txt." -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host "Consulta validada. Execute .\start_windows.bat e use Ctrl+F5 no navegador." -ForegroundColor Green
