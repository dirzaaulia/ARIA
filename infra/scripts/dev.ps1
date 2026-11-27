$ErrorActionPreference = "Stop"
Write-Host "Starting A.R.I.A. v2 Local-First Control Plane..." -ForegroundColor Cyan

Push-Location "$PSScriptRoot\..\..\apps\api"
try {
    uv run alembic upgrade head
} catch {
    Write-Warning "Alembic migration skipped or failed (ensure PostgreSQL is running): $_"
}
Pop-Location

$apiProc = Start-Process -FilePath "uv" -ArgumentList "run uvicorn aria.presentation.main:app --host 127.0.0.1 --port 8765" -WorkingDirectory "$PSScriptRoot\..\..\apps\api" -PassThru
$webProc = Start-Process -FilePath "npm" -ArgumentList "run dev" -WorkingDirectory "$PSScriptRoot\..\..\apps\web" -PassThru

Write-Host "API PID: $($apiProc.Id) -> http://127.0.0.1:8765"
Write-Host "WEB PID: $($webProc.Id) -> http://127.0.0.1:3000"
Write-Host "Press Ctrl+C to stop both services."

try {
    Wait-Process -Id $apiProc.Id, $webProc.Id
} finally {
    Stop-Process -Id $apiProc.Id, $webProc.Id -Force -ErrorAction SilentlyContinue
}
