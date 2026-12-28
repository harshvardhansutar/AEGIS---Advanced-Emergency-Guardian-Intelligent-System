# AEGIS Pre-Demo Cleanup Script
# Clears stale test incidents, video upload jobs, and evidence crops while preserving sample videos & models.
param(
    [switch]$Force
)

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

if (-not $Force) {
    $ans = Read-Host "This will clear recorded incidents, video upload history, and evidence files. Continue? (y/N)"
    if ($ans -notin @("y", "Y", "yes", "YES")) {
        Write-Host "Cancelled." -ForegroundColor Yellow
        exit 0
    }
}

"[]" | Set-Content -Path "$Root\data\incidents.json" -Encoding UTF8
'{"jobs": {}, "uploads": {}}' | Set-Content -Path "$Root\data\video_jobs.json" -Encoding UTF8

Get-ChildItem "$Root\evidence" -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
Get-ChildItem "$Root\evidence\clips" -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
Get-ChildItem "$Root\evidence\dossiers" -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
Get-ChildItem "$Root\video_uploads" -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
Get-ChildItem "$Root\video_uploads\annotated" -File -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue

Write-Host "[AEGIS] Workspace cleaned and ready for jury demo!" -ForegroundColor Green
