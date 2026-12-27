# Desktop AI Pet v4.0.0

Download **DesktopPetAI-v4.0.0-Setup-x64.exe** for Windows 10 22H2 or Windows 11 x64. Quit any previous pet from the tray, run Setup, and enter your own Gemini API key. Python is included. Toggle voice with **Ctrl+Shift+V** and right-click the pet to open chat.

## What's New in v4.0.0

### 5 Brand-New Animated Chibi Characters
- Rebuilt **Mochi**, **Bruno**, **Panda**, **Ghost**, and **Draco** from scratch with crisp, high-resolution 3D chibi artwork alongside **Robo**.
- Every character includes all 8 smooth, lightweight transparent animated WebP states: `idle`, `listening`, `thinking`, `speaking`, `dragging`, `sleep`, `coding`, and `surprised`.

### Ultra-Fast Voice Response & Soft-Speech Mic Tuning
- Lowered end-of-speech latency with `END_SENSITIVITY_HIGH`, `320 ms` default pause (configurable down to `250 ms`), faster Hybrid VAD hangover (`120 ms`), and cleaner idle room-noise attenuation so Gemini detects turn completion immediately.
- Tuned mic sensitivity and gentle auto-boost so softly spoken words and whispers are picked up reliably.
- Eliminated blocking `models.list()` round-trips before the first reply and overlapped Silero VAD + WebRTC DSP warm-up in parallel with the Gemini Live WebSocket handshake.
- Removed legacy Auto-Voice speed probing and Low-Data / Fallback / Hybrid voice backends and streamlined **Mic & Audio** settings to 4 clean controls.

### Modern Native UI & Performance
- Upgraded the native PySide6 chat popup and settings theme to a clean Obsidian & Indigo design and removed heavy CPU blur shadows for smoother rendering.
- Reduced idle CPU/RAM footprint across pet animation decoding, OCR/process privacy caching, screen vision frame encoding, and background monitors.

## Before Installing

- The installer is unsigned. Compare its SHA-256 with the companion checksum from this release. Windows SmartScreen may show a warning.
- Cloud voice and chat require internet and a Gemini API key.
- Setup installs for the current user. Uninstalling leaves your profile, saved settings, and API key under `%APPDATA%\DesktopPetAI` unless you choose to remove local data.
