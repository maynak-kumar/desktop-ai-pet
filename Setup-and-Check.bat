@echo off
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0" || exit /b 1
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto install
echo Creating a local Python 3.11 environment...
py -3.11 -m venv .venv
if errorlevel 1 goto failed
:install
"%PY%" -c "import sys,struct; sys.exit(0 if sys.version_info[:2]==(3,11) and struct.calcsize('P')==8 else 1)"
if errorlevel 1 (
  echo This build needs 64-bit Python 3.11. Install it and extract the ZIP to a new folder.
  goto failed
)
echo Installing the project requirements and pytest in .venv...
"%PY%" -m pip install -r requirements.txt pytest
if errorlevel 1 goto failed
"%PY%" -m pip check
if errorlevel 1 goto failed
"%PY%" -m src.device_check --quick
if errorlevel 1 goto failed
echo Checking WebRTC audio, Silero speech detection, device recovery and app controls...
"%PY%" -m pytest -q -rs --tb=short tests
if errorlevel 1 goto failed
echo Checks passed. Double-click Start-Pet.bat to launch.
pause
exit /b 0
:failed
echo Setup or checks failed. Review the message above and check Python 3.11 and internet access.
pause
exit /b 1
