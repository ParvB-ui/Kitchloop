# Runs the finished app on this laptop, for this laptop and any phone on the same Wi-Fi or hotspot.
# Usage: .\start.ps1        Stop it with Ctrl+C.
param([int]$Port = 8080)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
Set-Location -LiteralPath $PSScriptRoot

if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    throw "Port $Port is already in use. Kitchloop may already be running. To use another: .\start.ps1 -Port 8090"
}

# Your data and this laptop's private sign-in key. Git ignores this folder; copy it to back up.
$data = Join-Path $PSScriptRoot '.local'
New-Item -ItemType Directory -Force $data | Out-Null
$keyFile = Join-Path $data 'signing-key'
if (-not (Test-Path -LiteralPath $keyFile)) {
    [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)) | Set-Content -LiteralPath $keyFile -NoNewline
}

$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { python -m venv .venv }
# Quick when everything is already there.
& $python -m pip install --quiet --disable-pip-version-check -r requirements.txt
if (-not (Test-Path node_modules)) { corepack pnpm install --frozen-lockfile }
node node_modules/vite/bin/vite.js build --logLevel warn

$route = Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1
$address = if ($route) { (Get-NetIPAddress -InterfaceIndex $route.InterfaceIndex -AddressFamily IPv4 | Select-Object -First 1).IPAddress }

$env:DATABASE_URL = 'sqlite:///' + (Join-Path $data 'kitchloop.db').Replace('\', '/')
$env:TOKEN_SECRET = Get-Content -Raw -LiteralPath $keyFile
$env:APP_URL = "http://$($address ?? 'localhost'):$Port"
# The sample kitchen's password is public, so it stays off when other devices can connect.
$env:DEMO_MODE = 'false'

Write-Host "`nKitchloop is starting."
Write-Host "  This laptop:  http://localhost:$Port"
if ($address) { Write-Host "  Your phone:   http://${address}:$Port   (same Wi-Fi or hotspot)" }
Write-Host "Keep this window open. Press Ctrl+C to stop.`n"
& $python -m uvicorn index:app --host 0.0.0.0 --port $Port
