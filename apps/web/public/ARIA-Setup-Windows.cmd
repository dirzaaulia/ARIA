@echo off
title A.R.I.A. Zero-Clone Setup (Windows)
rem Fetched from the public GitHub repo: aria.dirzaaulia.com is behind Cloudflare Access.
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference = 'Stop'; $f = Join-Path $env:TEMP 'aria-install.ps1'; Invoke-WebRequest 'https://raw.githubusercontent.com/dirzaaulia/ARIA/master/apps/web/public/install.ps1' -UseBasicParsing -OutFile $f; if (-not ((Get-Content $f -TotalCount 1) -like '# A.R.I.A.*')) { Remove-Item $f; throw 'A.R.I.A.: the download is not the installer script; nothing was run.' }; try { & powershell -NoProfile -ExecutionPolicy Bypass -File $f; if ($LASTEXITCODE) { exit $LASTEXITCODE } } finally { Remove-Item $f -ErrorAction SilentlyContinue }"
if errorlevel 1 (
  echo.
  echo Setup encountered an error. Review the message above.
  pause
)
