@echo off
powershell.exe -NoProfile -File "%~dp0Mic-Check.ps1" -List
if errorlevel 1 echo Diagnostic failed. Check PowerShell policy or run the HTML setup manually.
pause
