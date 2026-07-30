Set-Location $PSScriptRoot
if (-not (Test-Path ".env")) {
  Write-Error "Arquivo .env nao encontrado. Execute configure_windows.ps1."
  exit 1
}
$vars = @{}
Get-Content .env | ForEach-Object {
  if ($_ -match '^\s*([^#][^=]*)=(.*)$') {
    $key = $matches[1].Trim(); $value = $matches[2].Trim().Trim('"')
    $vars[$key] = $value
  }
}
Write-Host "Testando TCP $($vars.DB_HOST):$($vars.DB_PORT)..."
Test-NetConnection -ComputerName $vars.DB_HOST -Port ([int]$vars.DB_PORT)
