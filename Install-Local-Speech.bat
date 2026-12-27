@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" (
  echo Run Setup-and-Check.bat first.
  pause
  exit /b 1
)
echo Downloading optional CPU recognition libraries and multilingual Whisper Base or Small depending on this PC.
"%PY%" -m pip install "faster-whisper==1.2.1" "tokenizers==0.21.4" "huggingface-hub>=0.24,<1" || goto failed
"%PY%" -m pip check || goto failed
"%PY%" -c "from src.local_speech import install; install()" || goto failed
echo Ready. Restart the pet to enable local transcription for slow uploads.
pause
exit /b 0
:failed
echo Local speech setup failed. Low data voice can still use compressed uploads.
pause
exit /b 1
