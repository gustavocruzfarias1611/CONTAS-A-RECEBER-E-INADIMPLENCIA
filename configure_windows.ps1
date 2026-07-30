$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "Configuracao segura do Dashboard Sienge" -ForegroundColor Cyan
$hostName = Read-Host "Host PostgreSQL"
$port = Read-Host "Porta [5433]"
if ([string]::IsNullOrWhiteSpace($port)) { $port = "5433" }
$database = Read-Host "Banco de dados"
$user = Read-Host "Usuario PostgreSQL (preferencialmente somente leitura)"
$securePassword = Read-Host "Senha PostgreSQL" -AsSecureString
$ptr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
try { $password = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr) }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr) }

$appUser = Read-Host "Usuario para proteger o dashboard [opcional]"
$appPassword = ""
if (-not [string]::IsNullOrWhiteSpace($appUser)) {
  $secureAppPassword = Read-Host "Senha de acesso ao dashboard" -AsSecureString
  $ptr2 = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureAppPassword)
  try { $appPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr2) }
  finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr2) }
}

function Escape-EnvValue([string]$value) {
  if ($null -eq $value) { $value = "" }
  $escaped = $value.Replace("\", "\\").Replace('"', '\"')
  return '"' + $escaped + '"'
}

$content = @(
  "DB_HOST=$(Escape-EnvValue $hostName)",
  "DB_PORT=$port",
  "DB_NAME=$(Escape-EnvValue $database)",
  "DB_USER=$(Escape-EnvValue $user)",
  "DB_PASSWORD=$(Escape-EnvValue $password)",
  "DB_SSLMODE=prefer",
  "DB_CONNECT_TIMEOUT=15",
  "DB_STATEMENT_TIMEOUT_MS=180000",
  "DB_MAX_ROWS=200000",
  "CACHE_TTL_SECONDS=300",
  "DB_SCHEMAS=public",
  "SOURCE_SQL_FILE=config/source.sql",
  "DB_MIN_DISCOVERY_CONFIDENCE=70",
  "APP_USERNAME=$(Escape-EnvValue $appUser)",
  "APP_PASSWORD=$(Escape-EnvValue $appPassword)"
)

$utf8SemBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllLines((Join-Path $PSScriptRoot ".env"), $content, $utf8SemBom)

$password = $null
$appPassword = $null
Write-Host "Arquivo .env criado em UTF-8 sem BOM. Execute testar_consulta_real_windows.ps1." -ForegroundColor Green
