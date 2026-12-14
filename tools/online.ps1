# Attendance System - online mode: local server + temporary public HTTPS address (Cloudflare quick tunnel).
# Closing this window stops both the server and the tunnel.
$ErrorActionPreference = 'Stop'
$root    = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root 'backend'
$py      = Join-Path $backend '.venv\Scripts\python.exe'
$cf      = Join-Path $PSScriptRoot 'cloudflared.exe'
$logDir  = Join-Path $env:TEMP 'attendance-online'
New-Item -ItemType Directory -Force $logDir | Out-Null
$tunnelLog = Join-Path $logDir 'tunnel.log'
$serverLog = Join-Path $logDir 'server.log'
Remove-Item $tunnelLog -ErrorAction SilentlyContinue

$Host.UI.RawUI.WindowTitle = 'Attendance System ONLINE - keep this window open'
if (-not (Test-Path $py)) { Write-Host 'Run start.bat once first (it installs Python packages).'; Read-Host 'Press Enter'; exit 1 }

# Stop a local-only server if one is running: online mode restarts it with public registration closed.
Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" | Where-Object { $_.CommandLine -like '*start.bat*' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Start-Sleep 1

Write-Host 'Starting server...'
$env:ALLOW_REGISTRATION = 'false'          # strangers must not create colleges via the public address
$env:STATIC_DIR = Join-Path $root 'frontend\dist'
# uvicorn trusts X-Forwarded-* only from 127.0.0.1 (cloudflared), so students' real IPs and https are seen.
$server = Start-Process -FilePath $py -WorkingDirectory $backend -NoNewWindow -PassThru `
    -ArgumentList '-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8000','--proxy-headers','--forwarded-allow-ips','127.0.0.1' `
    -RedirectStandardOutput $serverLog -RedirectStandardError "$serverLog.err"

for ($i = 0; $i -lt 60; $i++) {
    Start-Sleep 1
    try { if ((Invoke-WebRequest 'http://127.0.0.1:8000/api/health' -UseBasicParsing -TimeoutSec 2).StatusCode -eq 200) { break } } catch {}
}

Write-Host 'Opening public address (Cloudflare)...'
$tunnel = Start-Process -FilePath $cf -NoNewWindow -PassThru `
    -ArgumentList 'tunnel','--no-autoupdate','--url','http://127.0.0.1:8000','--logfile',$tunnelLog `
    -RedirectStandardError "$tunnelLog.err"

$url = $null
for ($i = 0; $i -lt 90 -and -not $url; $i++) {
    Start-Sleep 1
    if (Test-Path $tunnelLog) {
        $m = Select-String -Path $tunnelLog -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' | Select-Object -First 1
        if ($m) { $url = $m.Matches[0].Value }
    }
}
if (-not $url) {
    Write-Host 'Could not get a public address. Check the internet connection and try again.' -ForegroundColor Red
    Stop-Process -Id $tunnel.Id, $server.Id -Force -ErrorAction SilentlyContinue
    Read-Host 'Press Enter'; exit 1
}
# Give Cloudflare a few seconds to publish the new address.
for ($i = 0; $i -lt 30; $i++) {
    try { if ((Invoke-WebRequest "$url/api/health" -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200) { break } } catch {}
    Start-Sleep 2
}

Set-Clipboard $url
Write-Host ''
Write-Host '  Public address (copied to clipboard):' -ForegroundColor Green
Write-Host "  $url" -ForegroundColor Yellow
Write-Host ''
Write-Host '  Open this address, log in, then generate the student links.'
Write-Host '  The address changes every time you start online mode.'
Write-Host '  Close this window to stop everything.'
Start-Process "$url/api/refresh-app"

try { Wait-Process -Id $tunnel.Id } finally {
    Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
}
