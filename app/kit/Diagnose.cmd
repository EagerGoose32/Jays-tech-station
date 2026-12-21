@echo off
rem Repair kit diagnostics for Windows. Double-click it. Read-only: it only looks.
net session >nul 2>&1 || (powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath \"%~f0\"" & exit /b)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0station-diag.ps1"
pause
