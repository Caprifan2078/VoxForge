@echo off
cd /d "%~dp0"
vox_capture_probe.exe --self-test
if errorlevel 1 goto done
vox_capture_probe.exe --probe > microphone-report.txt 2>&1
type microphone-report.txt
:done
pause
