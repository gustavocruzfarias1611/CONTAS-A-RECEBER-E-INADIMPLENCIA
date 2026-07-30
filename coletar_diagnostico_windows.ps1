$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

# O script deve ser copiado/executado na raiz do projeto.
if (-not (Test-Path (Join-Path $root '.env'))) {
    Write-Host 'ERRO: .env não encontrado na mesma pasta do script.' -ForegroundColor Red
    Write-Host 'Copie este arquivo para a raiz do dashboard, ao lado de start_windows.bat e .env.' -ForegroundColor Yellow
    exit 1
}

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) {
    Write-Host 'Ambiente Python não encontrado. Criando .venv...' -ForegroundColor Yellow
    py -3 -m venv (Join-Path $root '.venv')
    & $python -m pip install -r (Join-Path $root 'requirements.txt')
}

$runtime = Join-Path $root 'runtime'
New-Item -ItemType Directory -Force -Path $runtime | Out-Null

Write-Host 'Executando diagnóstico somente leitura...' -ForegroundColor Cyan
& $python (Join-Path $root 'scripts\probe_database.py')
$exitCode = $LASTEXITCODE

$allowed = @(
    'health.json',
    'schema_report.json',
    'schema_summary.txt',
    'dashboard_error.txt',
    'connection_error.txt'
)

$staging = Join-Path $runtime 'diagnostico_compartilhavel'
if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item -ItemType Directory -Path $staging | Out-Null

foreach ($name in $allowed) {
    $source = Join-Path $runtime $name
    if (Test-Path $source) {
        Copy-Item $source (Join-Path $staging $name) -Force
    }
}

$zip = Join-Path $runtime 'diagnostico_compartilhavel.zip'
if (Test-Path $zip) { Remove-Item $zip -Force }
Compress-Archive -Path (Join-Path $staging '*') -DestinationPath $zip -Force
Remove-Item $staging -Recurse -Force

Write-Host ''
Write-Host 'Diagnóstico criado:' -ForegroundColor Green
Write-Host $zip -ForegroundColor White
Write-Host ''
Write-Host 'O ZIP não inclui .env nem real_data_preview.json.' -ForegroundColor Green
Write-Host 'Ele contém apenas metadados de estrutura, saúde da conexão e mensagem de erro.' -ForegroundColor Green

exit $exitCode
