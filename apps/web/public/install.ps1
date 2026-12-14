# A.R.I.A. Zero-Clone Installer (Windows)
$ErrorActionPreference = "Stop"

# Refuse `irm ... | iex`: piped code runs before anyone can check it (e.g. an HTML
# sign-in page from Cloudflare Access). Download to a file and run it with -File.
if (-not $PSCommandPath) {
    Write-Host "A.R.I.A.: do not pipe this installer into iex. Download it and run it with powershell -File (see README)." -ForegroundColor Red
    return
}

function Invoke-RemoteScript([string]$Url) {
    $tmp = Join-Path $env:TEMP ("aria-dl-" + [guid]::NewGuid().ToString("N") + ".ps1")
    Invoke-WebRequest -Uri $Url -UseBasicParsing -OutFile $tmp
    try {
        if ((Get-Content $tmp -Raw) -match '(?i)<!doctype html|<html') { throw "A.R.I.A.: $Url returned HTML, not a script; nothing was run." }
        & powershell -NoProfile -ExecutionPolicy Bypass -File $tmp
        if ($LASTEXITCODE) { throw "A.R.I.A.: $Url exited with code $LASTEXITCODE." }
    } finally {
        Remove-Item $tmp -ErrorAction SilentlyContinue
    }
}
$WebUrl = if ($env:ARIA_WEB_URL) { $env:ARIA_WEB_URL } else { "https://aria.dirzaaulia.com" }
$Port = if ($env:ARIA_PORT) { [int]$env:ARIA_PORT } else { 8765 }

Write-Host "=== A.R.I.A. Zero-Clone Installer (--work) ===" -ForegroundColor Cyan

if (-not (Get-Command "uv" -ErrorAction SilentlyContinue)) {
    Write-Host "[*] Installing uv..."
    Invoke-RemoteScript "https://astral.sh/uv/install.ps1"
    $env:PATH = "$HOME\.local\bin;$env:USERPROFILE\.cargo\bin;$env:PATH"
}

Write-Host "[*] Installing / updating standalone A.R.I.A. CLI..."
uv tool install --upgrade "git+https://github.com/dirzaaulia/ARIA.git#subdirectory=apps/api"

Write-Host "[*] Registering Windows startup background runner..."
aria service install --work --port $Port --web-url $WebUrl

$isUp = $false
try {
    $r = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/health" -UseBasicParsing -TimeoutSec 2
    if ($r.StatusCode -eq 200) { $isUp = $true }
} catch {}

if (-not $isUp) {
    Start-Process -FilePath "aria" -ArgumentList @("start", "--work", "--port", "$Port", "--web-url", $WebUrl) -WindowStyle Hidden
    $localEnv = Join-Path $HOME ".aria\local.env"
    $token = ""
    if (Test-Path $localEnv) {
        $line = Get-Content $localEnv | Where-Object { $_ -match '^ARIA_API_TOKEN=' } | Select-Object -First 1
        if ($line) { $token = ($line -split '=', 2)[1].Trim().Trim('"').Trim("'") }
    }
    $pairUrl = "$($WebUrl.TrimEnd('/'))/#local=http://127.0.0.1:$Port"
    if ($token) { $pairUrl = "$pairUrl&token=$token" }
    Write-Host "[OK] Started A.R.I.A. local runner! Opening $($WebUrl.TrimEnd('/'))/#local=http://127.0.0.1:$Port&token=[REDACTED]" -ForegroundColor Green
    Start-Process $pairUrl
} else {
    Write-Host "[OK] A.R.I.A. local runner already active on 127.0.0.1:$Port" -ForegroundColor Green
}
