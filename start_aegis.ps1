# AEGIS One-Click Production Launcher (Windows PowerShell)
param(
    [switch]$Dev
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

# 1. Free port 8000 if stale process is listening
$existing = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    Write-Host "[AEGIS] Stopping existing process on port 8000 (PID $($existing.OwningProcess))..." -ForegroundColor Yellow
    Stop-Process -Id $existing.OwningProcess -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
}

if ($Dev) {
    Write-Host "[AEGIS] Starting Backend (8000) + Vite Dev Server (5173)..." -ForegroundColor Cyan
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root'; .\venv\Scripts\uvicorn.exe api.main:app --host 127.0.0.1 --port 8000 --reload"
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; npm run dev"
    Write-Host "[AEGIS] Dashboard: http://localhost:5173 | API Docs: http://127.0.0.1:8000/docs" -ForegroundColor Green
} else {
    Write-Host "[AEGIS] Building production frontend..." -ForegroundColor Cyan
    Push-Location "$Root\frontend"
    $env:VITE_API_URL = ""
    npm run build
    Pop-Location

    Write-Host "[AEGIS] Starting unified production server at http://127.0.0.1:8000 ..." -ForegroundColor Green
    & "$Root\venv\Scripts\uvicorn.exe" api.main:app --host 0.0.0.0 --port 8000
}
