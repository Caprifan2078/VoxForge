@echo off
cd /d "%~dp0"
echo This optional test opens the default communications microphone without starting recording.
echo It does not read audio, change device settings or upload anything.
choice /C YN /M "Run communications diagnostic"
if errorlevel 2 goto done
if not errorlevel 1 goto done
vox_capture_probe.exe --communications-probe > communications-report.txt 2>&1
type communications-report.txt
:done
pause
