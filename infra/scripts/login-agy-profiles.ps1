# Interactive official Google OAuth helper for registered A.R.I.A. ACP profiles.
param(
    [string]$ApiUrl = "http://127.0.0.1:8765",
    [string]$Token = $env:ARIA_API_TOKEN,
    [string]$ProfileId = "",
    [string[]]$AppDataDirs = @()
)

$agy = (Get-Command "agy" -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source -ErrorAction SilentlyContinue)
if (-not $agy) {
    $candidate = Join-Path $env:LOCALAPPDATA "agy\bin\agy.exe"
    if (Test-Path $candidate) { $agy = $candidate }
}
if (-not $agy) {
    Write-Error "Official `agy` CLI binary not found on PATH or $env:LOCALAPPDATA\agy\bin\agy.exe."
    exit 1
}

$targets = @()
if ($AppDataDirs.Count -gt 0) {
    foreach ($d in $AppDataDirs) {
        $targets += [pscustomobject]@{ label = $d; tier = "custom"; app_data_dir = $d }
    }
} else {
    $headers = @{}
    if ($Token) { $headers["Authorization"] = "Bearer $Token" }
    $profiles = Invoke-RestMethod -Uri "$ApiUrl/api/agents/fleet/acp-profiles" -Headers $headers
    foreach ($p in $profiles) {
        if ($p.app_data_dir -eq "antigravity-cli") { continue }
        if ($ProfileId -and $p.id -ne $ProfileId) { continue }
        $targets += $p
    }
}

if ($targets.Count -eq 0) {
    Write-Output "No custom ACP profiles found to authenticate."
    exit 0
}

foreach ($t in $targets) {
    Write-Host "`n=== Logging in [$($t.tier.ToUpper())] $($t.label) (--app-data-dir=$($t.app_data_dir)) ===" -ForegroundColor Cyan
    & $agy acp "--app-data-dir=$($t.app_data_dir)" --login
}
Write-Host "`nAll selected Antigravity profiles processed. Restarting or hitting Reset in Fleet UI marks them ACTIVE." -ForegroundColor Green
