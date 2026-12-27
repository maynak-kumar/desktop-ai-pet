# Desktop AI Pet v3.5.0 · Windows x64

**Windows Setup** ke liye GitHub Releases se `DesktopPetAI-v3.5.0-Setup-x64.exe` download karein. Purana pet Quit karein, phir Setup chalayein. Python included hai. Apni Gemini API key enter karein. Voice ke liye **Ctrl+Shift+V** aur chat ke liye pet par right-click karein. [Release notes](RELEASE-NOTES-v3.5.0.md) aur [GitHub release guide](RELEASE.md) dekhein.

## Python source ZIP

[START-HERE.md](START-HERE.md) mein Windows setup aur mic settings ki short guide hai. Ye Python source distribution hai. Python 3.11 x64 ke saath Setup-and-Check.bat chalane ke baad Start-Pet.bat use karein.

**Full duplex aur voice interrupt default ON hain.** Active Gemini Live session mein AI ke bolte waqt bhi processed mic audio cloud ko jaata hai. Naye profile par Windows default microphone, Auto room profile, 100% sensitivity aur 500 ms pause hai. Calibration optional hai. Purani settings ke upgrade ki details START-HERE.md mein hain.

## Automatic reply language

Auto follows each new question, with Hindi in Devanagari and Hinglish in Roman letters. English replies stay in English. Explicit language requests and fixed reply settings are supported. Live transcript fragments merge into a single message, including when the answer starts arriving first. Low data uses streaming transcription after recording and a separate answer request with tools. The transcription request has no tools. Confident local transcripts skip the cloud transcription step. A preview does not trigger a response or a tool call.

The optional speech installer picks multilingual Whisper Base or Small based on the PC. The main ZIP includes neither the weights nor an API key. See START-HERE.md for data handling, latency and cloud fallback.

## Audio system

| Stage | Behaviour |
|---|---|
| Capture | sounddevice / PortAudio, Windows default ke liye shared WASAPI preferred. Explicit selection ko kisi doosre mic se automatically replace nahi kiya jaata. |
| Format | 16 kHz PCM16 mono first. Native device rate, 48 kHz, 44.1 kHz aur stereo fallback. Stereo downmix aur stateful SoXR conversion. |
| Processing | Local LiveKit WebRTC APM, 10 ms frames, high-pass filter, noise suppression aur adaptive digital gain. Speaker barge-in par playback reference aur device latency ke saath acoustic echo cancellation. LiveKit ke liye account ya server ki zarurat nahi hai. |
| Speech | Streaming Silero VAD Lite, 16 kHz par 512-sample windows. Model package ke andar hai. Gemini Live ka server-side voice activity detection bhi active hai. |
| Live | Gemini ko 20 ms packets. Bounded queues purane audio ko drop kar sakti hain, aur counters logs mein jaate hain. Reply playback 24 kHz hai. |
| Fallback | Low data voice mein Gemini ko compressed MP3 clip jaati hai. Hybrid mode mein local mic open rehta hai aur compressed sawaal ya optional Whisper transcript upload hota hai. 500 ms tak pre-roll aur pehli detected speech se 14 second cap. One-turn waiting timeout 8 second hai. Beech mein bolne par TTS se recording ko open input aur speech ka shuruati hissa milta hai. |
| Privacy | Startup par mic OFF. Manual ON ke baad default continuous conversation hai aur silence timeout disabled hai. Local audio sample memory mein rehta hai. Cloud chat mein audio Gemini ko jaata hai. Edge TTS fallback mein reply text Microsoft ko ja sakta hai. |

## Faster Gemini Live sessions

- Background preload local SDK, WebRTC aur Silero ko ready karta hai. Preload mic ya speaker stream nahi kholta aur Gemini se connect nahi karta. Har session ko alag processors milte hain. Agar turant voice ON karein to bachi hui loading ka wait ho sakta hai.
- Auto model selection pehle pichhla audio dene wala Live model try karti hai. Woh unavailable ho to model list dobara check hoti hai. Manual model choice aur existing cooldown apply hote hain.
- Default Gemini silence setting **500 ms** hai. **Hybrid VAD** mein Gemini automatic detection bhi ON rehti hai. Kam se kam 120 ms ki clear speech ke baad Auto, Quiet Room aur Headphones mein 400 ms ki clear silence par Silero ek alag `audio_stream_end` signal bhej sakta hai. Agla mic packet normal streaming resume karta hai. Ye reply milne ki deadline nahi hai.
- 400–500 ms settings mein local signal 100 ms pehle ja sakta hai. Noisy Room ya 500 ms se lambi setting mein local detector poora selected pause leta hai. Low CPU, missing detector, uncertain speech ya unsupported clients mein Gemini ka detector kaam karta hai. Fallback recording ka apna local detector hai.
- Adaptive playback buffer har packet ki length aur arrival time check karta hai. Stable stream mein 20 ms ke audio packet ko turant play kiya ja sakta hai. Chhote packets ya uneven arrivals par agle packet ke liye 40 ms tak ka extra wait ho sakta hai.
- **Check-Voice-Delay.bat** Gemini Live session ka local timing console kholta hai. [READ-TIMINGS.txt](READ-TIMINGS.txt) dekhein.

## Profiles aur controls

- **Auto** general use ke liye hai. **Noisy Room** idle noise ko zyada attenuate karta hai aur speech detection ke liye zyada confidence maangta hai. **Quiet Room** ka idle filter halka hai.
- **Headphones** speaker echo subtraction skip karta hai. Isse open speakers par use na karein.
- **Low CPU** basic local filters aur energy detection use karta hai. Full duplex disabled hai. Speakers ke saath interruption ke liye WebRTC aur Silero dono available hone chahiye.
- Voice interrupt ON aur full duplex OFF mein AI playback ke dauran local speech confirmation ke baad hi mic audio forward hota hai. Live full duplex mein cleaned audio continuously forward hota hai. Low data mein full duplex local hai. Cloud ko sawaal ke end par audio ya transcript milta hai.
- **Settings → Mic & Audio** mein calibration, 4-second local A/B test, speech detection, clipping aur overflow report milti hai. Voice EQ, speed aur pet volume replies ke liye hain. Sensitivity software trim hai. Input clipping ke liye Windows mic level kam karein.
- **Ctrl+Shift+V** voice, **Ctrl+Shift+H** visibility aur **Ctrl+Shift+P** privacy lock toggle karte hain. Right-click se text chat khulti hai. Settings kholne par active voice session band hota hai.
- Agar pet jaldi reply kare to Settings → Mic & Audio mein Hybrid VAD OFF karein ya End-of-Speech Pause 700–900 ms try karein. TV aur kisi doosre insaan ki speech ko VAD bhi speech maan sakta hai.

## Validation

[VALIDATION.txt](VALIDATION.txt) aur [TEST-NOTES.txt](TEST-NOTES.txt) mein automated checks aur hardware checklist hain. Windows par diagnostics script mic se recording nahi karti. Speech aur echo processors ko synthetic data se check karti hai.

Technical references — [WebRTC APM](https://webrtc.googlesource.com/src/+/refs/heads/main/modules/audio_processing/g3doc/audio_processing_module.md), [LiveKit native processing config](https://docs.rs/crate/webrtc-sys/latest/source/include/livekit/apm.h), [Silero VAD Lite](https://pypi.org/project/silero-vad-lite/), [Gemini Live streaming guidance](https://ai.google.dev/gemini-api/docs/live-api/best-practices).
