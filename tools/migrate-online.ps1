# Copy your college data from this computer to the online database (Neon).
$ErrorActionPreference = 'Stop'
$root    = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$py      = Join-Path $backend '.venv\Scripts\python.exe'
$Host.UI.RawUI.WindowTitle = 'Attendance System - copy data online'
if (-not (Test-Path $py)) { Write-Host 'Run start.bat once first.'; Read-Host 'Press Enter'; exit 1 }

Write-Host 'Paste the Neon connection string (starts with postgresql://) and press Enter:'
$url = Read-Host
if (-not ($url -match '^postgres(ql)?://')) { Write-Host 'That does not look like a Postgres connection string.' -ForegroundColor Red; Read-Host 'Press Enter'; exit 1 }

Push-Location $backend
try {
    & $py -m scripts.migrate_to_postgres --target $url
    if ($LASTEXITCODE -eq 0) { Write-Host 'Done.' -ForegroundColor Green } else { Write-Host 'Nothing was copied (see message above).' -ForegroundColor Yellow }
} finally { Pop-Location }
Read-Host 'Press Enter to close'
