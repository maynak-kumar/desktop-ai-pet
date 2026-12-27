# Desktop AI Pet v3.5.1

Download **DesktopPetAI-v3.5.1-Setup-x64.exe** for Windows 10 22H2 or Windows 11 x64. Quit any previous pet from the tray, run Setup, and enter your own Gemini API key. Python is included. Toggle voice with **Ctrl+Shift+V** and right-click the pet to open chat.

## Voice and chat

- Auto reply language follows Hindi, English and Roman Hinglish on each question. Live transcript fragments update one message. If you have a saved language preference, choose **Settings → General & Voice → Reply Language → Auto** to switch automatically.
- Full duplex and voice interruption are enabled by default. In Low Data mode the microphone listens locally while the pet speaks. It sends a compressed question after you pause. Cloud transcription and the answer can take two requests.
- Automatic network selection, background preloading, hybrid speech detection, a 500 ms default pause and adaptive playback buffering are included.
- Screen Vision, privacy controls, reminders and the setup wizard remain available.

## Before installing

- The installer is unsigned. Compare its SHA-256 with the companion checksum from a trusted release. Windows SmartScreen may show a warning.
- Cloud voice and chat require internet. Voice audio can go to Gemini. Low Data speech playback may send reply text to Edge TTS. Local Whisper weights and the optional Whisper installer are available separately through the source workflow. Recognition can make mistakes, particularly with mixed speech and names.
- Setup installs for the current user. Uninstalling this version leaves the user's profile, including saved settings and key, under %APPDATA%\DesktopPetAI. Older installers may erase shared profile data when uninstalled. Back up your data before removing an older version.
