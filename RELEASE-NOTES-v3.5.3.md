# Desktop AI Pet v3.5.3

Download **DesktopPetAI-v3.5.3-Setup-x64.exe** for Windows 10 22H2 or Windows 11 x64. Quit any previous pet from the tray, run Setup, and enter your own Gemini API key. Python is included. Toggle voice with **Ctrl+Shift+V** and right-click the pet to open chat.

## Voice and mic improvements

- Improved microphone detection for softly spoken words and low-volume speech.
- Increased quiet recording gain while preserving peak protection.
- Preserved stable Hybrid VAD and Gemini Live silence handling while improving input detection.
- Removed the optional local Whisper speech installer and Whisper-specific transcription pipeline.
- Low Data voice now uses the normal cloud transcription request instead of local Whisper previews.

## Privacy and reliability

- Existing Privacy, reminders, saved-data and single-instance protections remain included.
- The app no longer installs or cleans a separate local Whisper model folder.

## Before installing

- The installer is unsigned. Compare its SHA-256 with the companion checksum from this release. Windows SmartScreen may show a warning.
- Cloud voice and chat require internet. Voice audio can go to Gemini. Low Data speech playback may send reply text to Edge TTS. Recognition can make mistakes, particularly with mixed speech and names.
- Setup installs for the current user. Uninstalling this version leaves the user's profile, including saved settings and key, under %APPDATA%\DesktopPetAI. Back up your data before removing an older version.
