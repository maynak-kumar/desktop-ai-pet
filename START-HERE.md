# Desktop AI Pet v3.5.0 · Windows x64

**Windows Setup** ke liye GitHub Releases se `DesktopPetAI-v3.5.0-Setup-x64.exe` download karein. Purana pet Quit karein, phir Setup chalayein. Python included hai. Apni Gemini API key enter karein. Voice ke liye **Ctrl+Shift+V** aur chat ke liye pet par right-click karein. [Release notes](RELEASE-NOTES-v3.5.0.md) aur [GitHub release guide](RELEASE.md) dekhein.

## Python source ZIP

1. Purana pet tray se Quit karein. ZIP ko **naye folder** mein Extract All karein. Purani .venv copy karne ki zarurat nahi hai.
2. Windows x64 par **Python 3.11 (64-bit)** aur Python Launcher chahiye. Pehli baar internet ke saath **Setup-and-Check.bat** chalayein. Ye local .venv banata hai, libraries install karta hai aur tests chalata hai.
3. **Start-Pet.bat** kholein. Settings mein apni Gemini API key daalein. Key ZIP mein included nahi hai.
4. **Ctrl+Shift+V** ya pet par left-click se voice ON karein. Listening aane par bolein. Dobara wahi shortcut ya click se OFF karein. **Ctrl+Shift+P** privacy lock hai.

## Hindi, English aur Hinglish

- **Settings → General & Voice → Reply Language → Auto** nayi profile ka default hai. Purane profile mein Hindi, English ya Hinglish manually set hai to Auto select karke ek baar Save Changes karein. Auto voice internet ka mode hai, Reply Language alag setting hai.
- Mic ON karne ke baad Listening ka wait karein. Chat dekhne ke liye pet par right-click karein. Ek sawaal ke tukde ek hi You message ko update karte hain. Naya sawaal alag message hai.
- Hindi ka target “आज का मौसम कैसा है?”, English ka “What is the weather like today?” aur Hinglish ka “Mera internet slow hai.” hai. Aap “Reply in English” jaise sawaal se jawab ki language badal sakte hain. AI ko aapke shabdon ka translation chat mein daalne ki zaroorat nahi hai.
- **Live** mein Gemini input transcription aate hi chat update hoti hai. Native audio aur transcription ki exact script Gemini par depend karti hai.
- **Low data** mein recording ke baad Gemini speech-to-text ka text ek hi message mein update hota hai. Phir isi text se jawab banta hai. Ismein aam taur par do Gemini requests hoti hain. Pehli mein audio aur doosri mein text jaata hai. Isse quota aur delay badh sakte hain. Agar aapne screen share ki hai, to approved image jawab wali request ke saath jaati hai.
- Optional local model pehle se ready ho aur upload estimate 300 kbps se kam ho to lambi speech ke beech local preview bhi aa sakta hai. Final transcript usi message ko update karta hai. Clear local result milne par sirf text se jawab ban sakta hai. Bina installer ke bhi cloud transcription kaam kar sakti hai.
- Ye speech recognition hai. Accent, background speech, short phrases, names aur Hindi-English mix mein galti ho sakti hai. Zaroori naam aur numbers check karein. 

## Hybrid full duplex

- Default Auto voice, Full duplex aur Voice interrupt ON rakhein. Test karne ke liye Settings → General & Voice → Low data voice select karein. Save Changes ke baad mic ON karein. Wapas Auto voice select karne se automatic switching shuru hogi.
- Listening ke baad sawaal poochhein. AI soch raha ho ya bol raha ho to naya sawaal bolkar interrupt kar sakte hain. Headphones best hain. Open speakers ke liye WebRTC aur Silero zaroori hain. Background speech bhi interruption kar sakti hai.
- Low data mein local mic chalta rehta hai. Gemini ko pause ke baad sirf selected voice clip ya transcript jaata hai. AI ka pehla sentence milne par speech synthesis shuru ho sakti hai. Edge TTS audio pieces aate hi play hote hain. Windows voice ki quality installed language packs par depend karegi.
- Manual Low data mein 24 kbps target hai. Auto mode estimated upload ke hisaab se 160 kbps tak 16 kbps MP3 aur matching Windows voice pehle try karta hai. Hindi aur Hinglish ke liye Hindi voice, English ke liye English voice select hoti hai. 300 kbps se kam par baaki connections ke liye 24 kbps, usse upar 32 kbps. Internet zaroori hai.
- Optional **Install-Local-Speech.bat** normal setup ke baad aur pet quit karke chalayein. Ye additional Python libraries aur Hugging Face se multilingual Whisper Base (lagbhag 145 MB) ya 12 GiB RAM aur 6 physical cores waale PC par Small (lagbhag 485 MB) weights download karta hai. Restart ke baad 300 kbps se kam estimated upload ya manual Low data par local transcription pehle try hoti hai. Text Gemini ko jaata hai. Agar local model busy ho, result doubtful ho ya final processing 2 seconds mein complete na ho to audio Gemini ko jaata hai. Slow CPU ya Hinglish transcription errors par app band karke local-whisper folder rename karein aur restart karein.
- Interrupt se local playback rukta hai. Server tak pahunch chuka request quota use kar sakta hai aur already executed tool action undo nahi hota. Mic OFF karne ke liye Ctrl+Shift+V dabayein.

## Default mic settings

- **Full duplex aur voice interrupt ON** hain. Pet bol raha ho to “Ruko, ab Hindi mein batao” bol sakte hain. Live session mein pet ke jawab ke dauran bhi processed mic audio Gemini ko jaata hai. Paas ki baatein bhi ismein aa sakti hain. Startup par mic OFF rehta hai.
- Fresh install mein Windows default mic, Auto profile, 100% sensitivity aur 500 ms end-of-speech pause milta hai. Auto room noise ko listening ke dauran adjust karta hai. Manual calibration optional hai.
- **Hybrid VAD ON** hai. Clear speech ke baad Auto mode mein 400 ms ki khamoshi par app Gemini ko end signal de sakta hai. Gemini automatic detection bhi ON rehti hai. Agar baat beech mein cut ho to Hybrid VAD OFF karein ya pause badhayein.
- App khulte hi local voice libraries load hoti hain. Isse mic ON nahi hota. Auto mode pichhla successful Live model pehle try karta hai. Playback buffer automatically adjust hota hai.
- Update par purana 800 ms default ek baar 500 ms hota hai. Pehle manually 800 ms rakha tha to bhi update use default hi samjhega. Doosre custom pauses aur Full Duplex build mein save kiye manual OFF choices rehte hain. Purane Mic Pro ke 650 ms default aur Low CPU profile ko 500 ms aur Auto par update kiya jaata hai. Mic selection aur calibration rehte hain.
- Apne PC par delay dekhne ke liye pet Quit karke **Check-Voice-Delay.bat** chalayein. Instructions **READ-TIMINGS.txt** mein hain.
- Full duplex band karne ke liye **Settings → Mic & Audio → Full duplex** uncheck karein. Voice interrupt ka switch **General & Voice** mein hai. Low CPU mein full duplex available nahi hai.

## Agar dikkat aaye

- Windows Settings → Privacy & security → Microphone mein desktop apps ki microphone permission check karein.
- **Windows-Diagnostics.bat** se dependency, speech engine aur audio device formats check karein. Windows mein mic disconnect hone par reconnect karein ya doosra input khud choose karein.
- Optional mic test ke liye **Mic & Audio → Record • speak 4s** use karein. Awaaz cut ho to **End-of-Speech Pause** 900 ms try karein. Echo ho to speaker volume kam karein, headphones use karein ya interrupt OFF karein.
- Aur details ke liye README.md aur VALIDATION.txt dekhein. Voice chat Gemini ka internet, project access aur quota use karti hai. Local sample test cloud ko nahi jaata.

## Fast startup aur slow internet

- Naye folder mein Start-Pet.bat se ek baar launch karein. Windows login par isi copy ko chalane ke liye Settings mein Start automatically when Windows starts tick karke Save Changes karein. Isse purani copy ka startup path update hoga. Windows khud login apps ko delay kar sakta hai.
- Setup-and-Check.bat installation aur dependency checks karta hai. Normal launch par pet pehle khulta hai aur voice libraries background mein load hoti hain. Mic ke liye Listening aane ka wait karein.
- Settings → General & Voice mein Auto voice default ON hai. Details neeche hain.
- Is mode mein sawaal khatam hone par 16/24/32 kbps MP3 clip Gemini ko jaati hai. Conversion fail ho to WAV jaati hai. Reply text Edge TTS ko ja sakta hai. Mic aur speaker ek saath locally chalte hain. Gemini ko har sawaal alag bheja jaata hai. Hamesha Live prefer karne ke liye Auto voice aur Low data voice dono OFF rakhein.
- Slow internet par screen sharing band rakhein. Images aur tool calls extra data use karte hain. Bahut kam speed par text chat use karein. Gemini ke liye internet zaroori hai.


## Auto voice

- Auto voice starts enabled on upgrade. The old fallback preference can be set again by selecting Low data voice. Manual choices persist. Live respects your existing interrupt, full duplex and room profile settings.
- Auto uses speed.cloudflare.com for a synthetic speed estimate at startup or settings changes and when voice starts, then roughly once per minute during voice use. Each check transfers about 32 KiB plus overhead. Cloudflare sees your IP. The check sends no voice, images or keys. Turn Auto voice off to disable these checks.
- Below 500 kbps upload or 700 kbps download the app prefers compressed questions. Two consecutive estimates of at least 750 kbps up and 1000 kbps down restore Live. Estimates can vary. Blocked tests retain the current choice. Live is the initial choice before the first result.
- Changes take effect when starting voice or between completed answers during continuous use. Screen sharing, interrupted replies and one-turn mode can postpone changes. Wait for Listening after switching. A new connection may lose conversational context. Low data uses Gemini and may send reply text to Microsoft Edge TTS.
