@echo off
title A.R.I.A. Zero-Clone Setup (Windows)
powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://aria.dirzaaulia.com/install.ps1 | iex"
if errorlevel 1 (
  echo.
  echo Setup encountered an error. Review the message above.
  pause
)
