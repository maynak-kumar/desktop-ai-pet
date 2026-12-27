@echo off
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0" || exit /b 1
if not exist "src\gemini_live.py" goto location
if not exist ".venv\Scripts\python.exe" goto setup
".venv\Scripts\python.exe" -B voice_timing.py
pause
exit /b
:location
echo Copy Check-Voice-Delay.bat and voice_timing.py beside Start-Pet.bat first.
pause
exit /b 1
:setup
echo Run Setup-and-Check.bat first.
pause
exit /b 1
