"""Unlimited Free Voice Fallback: Mic VAD -> Gemini Flash Audio+Vision -> Edge Neural TTS / Windows SAPI5."""

from __future__ import annotations

import asyncio
from contextlib import ExitStack
from collections import deque
import queue
from src.voice_dsp import RenderReference, Interruption
import io
import logging
from src.audio_stream import Stream
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Optional

try:
    from PySide6.QtCore import QObject, Signal
except ImportError:  # Allows running pure-Python tests without Qt installed
    class QObject:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass

    class Signal:  # type: ignore
        def __init__(self, *args, **kwargs):
            pass
        def emit(self, *args, **kwargs):
            pass

from src.config import AppSettings
from src import compat, speech_text
from src.screen_overlay import CaptureBundle, capture_live_frame, _next_capture_id

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16000
BLOCK_FRAMES = 320  # 20 ms
PRE_ROLL_BLOCKS = 35  # 700 ms. A whisper takes longer to confirm than a voice.
MAX_RECORD_SECONDS = 14.0
WAIT_SPEECH_TIMEOUT = 8.0


def compute_pcm16_rms(pcm_bytes: bytes) -> float:
    """Compute RMS amplitude of 16-bit signed little-endian mono PCM."""
    count = len(pcm_bytes) // 2
    if count <= 0:
        return 0.0
    samples = struct.unpack("<" + "h" * count, pcm_bytes[: count * 2])
    mean_sq = sum(s * s for s in samples) / float(count)
    return math.sqrt(mean_sq)


def enhance_pcm16_chunk(
    pcm_bytes: bytes,
    noise_gate_rms: float = 35.0,
    target_rms: float = 3600.0,
    max_gain: float = 8.0,
) -> bytes:
    """Remove DC offset and gently boost quiet speech chunks without clipping."""
    count = len(pcm_bytes) // 2
    if count <= 0:
        return pcm_bytes
    samples = struct.unpack("<" + "h" * count, pcm_bytes[: count * 2])
    mean = sum(samples) / float(count)
    centered = [s - mean for s in samples]
    rms = math.sqrt(sum(s * s for s in centered) / float(count))
    if rms < noise_gate_rms:
        return pcm_bytes
    peak = max(abs(s) for s in centered) or 1.0
    gain = min(max_gain, target_rms / rms, 30000.0 / peak)
    if gain <= 1.05:
        return pcm_bytes
    boosted = [max(-32767, min(32767, int(round(s * gain)))) for s in centered]
    return struct.pack("<" + "h" * count, *boosted)


def normalize_pcm16(pcm_bytes: bytes, target_peak: float = 26000.0, max_gain: float = 12.0) -> bytes:
    """Remove DC offset and normalize quiet recordings so Gemini Flash & Whisper hear soft speech clearly."""
    count = len(pcm_bytes) // 2
    if count <= 0:
        return pcm_bytes
    samples = struct.unpack("<" + "h" * count, pcm_bytes[: count * 2])
    mean = sum(samples) / float(count)
    centered = [s - mean for s in samples]
    peak = max(abs(s) for s in centered)
    if peak < 45.0:
        return pcm_bytes
    gain = min(max_gain, target_peak / peak)
    if gain <= 1.05:
        return pcm_bytes
    scaled = [max(-32767, min(32767, int(round(s * gain)))) for s in centered]
    return struct.pack("<" + "h" * count, *scaled)


def pcm16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    """Wrap raw 16-bit mono PCM bytes into an in-memory WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def voice_upload(wav_bytes, kbps=320):
    """Encode mono speech in RAM. Keep WAV if conversion fails or adds bytes."""
    try:
        import av
        target = io.BytesIO()
        with av.open(io.BytesIO(wav_bytes), format="wav") as source:
            with av.open(target, "w", format="mp3") as output:
                stream = output.add_stream("libmp3lame", rate=16000)
                stream.layout = "mono"
                stream.bit_rate = 16000 if kbps <= 160 else 24000 if kbps < 300 else 32000
                for frame in source.decode(audio=0):
                    for packet in stream.encode(frame):
                        output.mux(packet)
                for packet in stream.encode(None):
                    output.mux(packet)
        compressed = target.getvalue()
        if 0 < len(compressed) < len(wav_bytes):
            return compressed, "audio/mp3"
    except Exception:
        logging.getLogger(__name__).warning("Speech compression unavailable. Using WAV.")
    return wav_bytes, "audio/wav"


def strip_markdown_for_speech(text: str) -> str:
    """Clean Markdown symbols so TTS reads naturally without saying 'asterisk' or 'backtick'."""
    cleaned = re.sub(r"```.*?```", " code snippet ", text, flags=re.DOTALL)
    cleaned = re.sub(r"[*_`#>~]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _pick_edge_voice(language: str, detected_language: Optional[str] = None, text: str = "") -> str:
    from src.language_engine import edge_tts_voice, map_settings_language

    forced = map_settings_language(language)
    active = forced or detected_language or "hinglish"
    return edge_tts_voice(active, text)


class FallbackVoiceManager(QObject):
    """Quota-proof voice pipeline: records user speech, asks Gemini Flash (audio+screen), speaks via Edge-TTS/SAPI5."""

    state_changed = Signal(str)  # "idle" | "listening" | "thinking" | "speaking"
    user_transcript = Signal(str, str)  # stable turn ID, current transcript
    assistant_reply = Signal(str)
    interrupted = Signal()
    status_message = Signal(str)
    error_occurred = Signal(str)

    def __init__(self, settings: AppSettings, parent=None, memory_engine=None, tool_executor=None):
        super().__init__(parent)
        self._settings = settings
        self.transcript_sink = self.user_transcript.emit
        self.reply_lang = None
        self._memory = memory_engine
        self._tools = tool_executor
        self._stop_event = threading.Event()
        self.want_live = lambda: False
        self.upload_rate = lambda: 256
        self._thread: Optional[threading.Thread] = None
        self._active = False
        self._speaking = False
        self._live_screen_enabled = False
        self._interrupted_event = threading.Event()
        self._handover = None
        self.hybrid_reply = None
        self._tts_proc: Optional[subprocess.Popen] = None

    def update_settings(self, settings: AppSettings) -> None:
        self._settings = settings

    def set_live_screen_enabled(self, enabled: bool) -> None:
        self._live_screen_enabled = bool(enabled)

    def is_live_screen_enabled(self) -> bool:
        return self._live_screen_enabled

    def is_active(self) -> bool:
        return self._active or bool(self._thread and self._thread.is_alive())

    def start_turn(
        self,
        bundle: Optional[CaptureBundle] = None,
        prompt_hint: str = "",
        auto_explain: bool = False,
    ) -> None:
        """Start hands-free fallback voice (optionally explaining an underlined screen first, then listening)."""
        if self._thread and self._thread.is_alive():
            self.status_message.emit("Please wait for the current voice turn to finish.")
            return
        self._stop_event.clear()
        self._interrupted_event.clear()
        self.auto_compress = self._settings.auto_voice_data and not self.want_live()
        self._active = True
        self._switch_mode = False
        self._thread = threading.Thread(
            target=(self._run_hybrid if self._settings.full_duplex and self._settings.barge_in_enabled
                    and self._settings.audio_mode != "Low CPU" else self._run_turn),
            args=(bundle, prompt_hint, auto_explain),
            name="FallbackVoiceThread",
            daemon=True,
        )
        self._thread.start()

    def _run_hybrid(self, bundle, hint, explain):
        try:
            from src.hybrid_voice import run
            run(self, bundle, hint, explain)
        except Exception as exc:
            if not self._stop_event.is_set():
                logger.exception("Hybrid voice failed")
                self.error_occurred.emit(compat.explain(exc))
        finally:
            self.hybrid_reply = None
            self._speaking = self._active = False
            self.state_changed.emit("switch" if self._switch_mode and not self._stop_event.is_set() else "idle")

    def is_speaking(self) -> bool:
        return self._active and self._speaking

    def interrupt_speech(self) -> bool:
        """Interrupt current TTS playback immediately so the user can speak a new command."""
        if not self._speaking:
            return False
        self._interrupted_event.set()
        self._stop_tts_playback()
        self.interrupted.emit()
        self.status_message.emit("Interrupted — listening...")
        return True

    def stop(self, wait: bool = False) -> None:
        self._stop_event.set()
        current = self.hybrid_reply
        if current is not None:
            current.cancel()
        self._interrupted_event.clear()
        self._stop_tts_playback()
        self._speaking = False
        self._active = False
        if wait and self._thread is not None and self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.5)

    def _stop_tts_playback(self) -> None:
        proc = self._tts_proc
        self._tts_proc = None
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    @staticmethod
    def preload():
        def prepare():
            try:
                from src.local_speech import local_text
                local_text(None)
                import src.audio_quality
                import av
                from google.genai import types
            except Exception:
                logger.warning("Low data voice will retry loading on demand")
        threading.Thread(target=prepare, name="LowDataWarmup", daemon=False).start()

    def _record_utterance_pcm(self) -> Optional[bytes]:
        import sounddevice as sd

        from src.audio_quality import Cleaner
        from src.local_speech import Preview

        # A barge-in hands over the open device, Silero state and initial syllables.
        # No close/reopen gap between switching off TTS and recording the question.
        pending, self._handover = self._handover, None
        with ExitStack() as stack:
            preview = Preview(self)
            self.transcript_id = preview.turn
            stack.callback(preview.finish)
            if pending:
                owner, stream, captured, cleaner, chunks = pending
                stack.enter_context(owner)
                speech_start = time.monotonic()
            else:
                captured = None
                chunks = []
                speech_start = None
                cleaner = Cleaner(self._settings)
                if self._stop_event.is_set():
                    return None
                stream = stack.enter_context(Stream(
                    sd.RawInputStream, settings=self._settings, samplerate=SAMPLE_RATE,
                    channels=1, dtype="int16", blocksize=BLOCK_FRAMES))
            if self._stop_event.is_set():
                return None
            self.state_changed.emit("listening")
            self.status_message.emit("Listening • " + cleaner.description)
            opened = last_speech = time.monotonic()
            pre = deque(maxlen=PRE_ROLL_BLOCKS)
            pause = max(.4, min(1.5, self._settings.voice_pause_ms / 1000))
            while not self._stop_event.is_set():
                if captured is None:
                    data, _overflow = stream.read(BLOCK_FRAMES)
                else:
                    try:
                        data = captured.get(timeout=.1)
                    except queue.Empty:
                        if time.monotonic() - last_speech > 2.5:
                            raise RuntimeError("Microphone stopped during interruption")
                        continue
                block = cleaner.process(bytes(data))
                now = time.monotonic()
                if cleaner.active:
                    if speech_start is None:
                        speech_start = now
                        chunks.extend(pre)
                    last_speech = now
                if speech_start is None:
                    pre.append(block)
                    if self._settings.voice_one_turn and now - opened >= WAIT_SPEECH_TIMEOUT:
                        return None
                    continue
                chunks.append(block)
                if cleaner.active:
                    preview.sample(chunks)
                if now - last_speech >= pause or now - speech_start >= MAX_RECORD_SECONDS:
                    break
        if not chunks or self._stop_event.is_set():
            return None
        return normalize_pcm16(b"".join(chunks), max_gain=2.)

    def _record_utterance_wav(self) -> Optional[bytes]:
        pcm = self._record_utterance_pcm()
        return pcm16_to_wav_bytes(pcm, SAMPLE_RATE) if pcm else None

    def _ask_gemini_flash_audio(
        self,
        wav_bytes: Optional[bytes],
        bundle: Optional[CaptureBundle],
        prompt_hint: str,
    ) -> str:
        from google.genai import types

        from uuid import uuid4
        settings = self._settings
        turn = getattr(self, "transcript_id", None) or uuid4().hex
        self.transcript_id = None
        self.reply_lang = None
        transcript = getattr(self, "transcript", "")
        self.transcript = ""
        previous = ""
        def update(value):
            nonlocal previous
            if self._stop_event.is_set():
                raise InterruptedError()
            if value and value != previous:
                self.transcript_sink(turn, value)
                previous = value

        published = False
        def publish(delta):
            nonlocal published
            published = True
            self.publish(delta)

        with compat.client_for(settings.effective_api_key()) as client:
            if self._stop_event.is_set():
                raise InterruptedError()
            if wav_bytes and not transcript:
                compressed = settings.prefer_fallback_voice or getattr(self, "auto_compress", False)
                audio, mime = (voice_upload(wav_bytes, self.upload_rate()) if compressed
                               else (wav_bytes, "audio/wav"))
                transcript = speech_text.transcribe(client, settings, audio, mime, update,
                                                    self._stop_event.is_set)
            parts = []
            if transcript:
                transcript = speech_text.display(transcript.strip())
                update(transcript)
                default = self._memory.effective_language() if self._memory is not None else "hinglish"
                self.reply_lang = speech_text.reply_language(transcript, settings.language, default)
                if self._memory is not None:
                    self._memory.record_turn("user", transcript, source="fallback", trigger_extract=False)
                parts.append(types.Part.from_text(text=transcript))
            if bundle is not None:
                parts.append(types.Part.from_bytes(data=bundle.full_jpeg, mime_type="image/jpeg"))
                if bundle.crop_jpeg:
                    parts.append(types.Part.from_bytes(data=bundle.crop_jpeg, mime_type="image/jpeg"))
                note = "Image 2 is a zoomed crop." if bundle.crop_jpeg else ""
                prompt = prompt_hint or ("Answer the question about this image." if transcript else
                                         "Explain what is underlined clearly in 1-3 sentences.")
                parts.append(types.Part.from_text(text=f"[Approved screen #{bundle.capture_id}. {note}] {prompt}"))

            def request(model):
                nonlocal published
                if self._stop_event.is_set():
                    raise RuntimeError("Cancelled")
                extra_ctx = ""
                detected_lang = None
                if self._memory is not None:
                    extra_ctx = self._memory.build_prompt_context(include_recent_history=True)
                    detected_lang = self._memory.effective_language()
                cfg_kwargs = dict(
                    system_instruction=settings.build_system_instruction(
                        extra_context=extra_ctx,
                        detected_language=detected_lang,
                    ) + (speech_text.turn_rule(
                        self.reply_lang, auto=settings.language == "Auto") if self.reply_lang else ""),
                    temperature=0.6,
                    thinking_config=compat.fast_thinking(model),
                )
                if self._tools is not None:
                    cfg_kwargs["tools"] = self._tools.build_flash_tools()
                gen_cfg = types.GenerateContentConfig(**cfg_kwargs)
                turn_contents = [types.Content(role="user", parts=parts)]
                for _round in range(4):
                    if self._stop_event.is_set():
                        raise InterruptedError()
                    kwargs = dict(model=model, contents=turn_contents, config=gen_cfg)
                    if hasattr(self, "publish"):
                        from src.hybrid_voice import streamed_response
                        answer, fcs, content = streamed_response(client, kwargs, publish, self._stop_event.is_set)
                    else:
                        response = client.models.generate_content(**kwargs)
                        fcs = getattr(response, "function_calls", None) or []
                        answer = "" if fcs else (response.text or "").strip()
                        content = types.Content(role="model", parts=[
                            types.Part.from_function_call(name=fc.name, args=dict(fc.args or {}))
                            for fc in fcs])
                    if not fcs or self._tools is None:
                        return answer
                    if self._stop_event.is_set():
                        raise InterruptedError()
                    published = True
                    turn_contents.append(content)
                    resp_parts = [
                        types.Part.from_function_response(
                            name=fc.name,
                            response=self._tools.execute(fc.name, dict(fc.args or {})),
                        )
                        for fc in fcs if not self._stop_event.is_set()
                    ]
                    turn_contents.append(types.Content(role="user", parts=resp_parts))
                return answer
            reply = compat.run_text(settings, request, started=lambda: published, stopped=self._stop_event.is_set)
            return speech_text.display(reply, self.reply_lang)

    def _speak_text(self, text: str) -> None:
        spoken = strip_markdown_for_speech(text)
        if not spoken or self._stop_event.is_set():
            return

        # 1. Try Microsoft Edge Neural TTS (free, unlimited, natural Hindi/Hinglish/English)
        if self._try_edge_tts(spoken):
            return

        # 2. Zero-dependency Windows built-in SAPI5 fallback
        if not self._stop_event.is_set() and not self._try_windows_sapi5(spoken):
            if not self._stop_event.is_set():
                self.error_occurred.emit("Speech playback failed. Your reply is in text chat.")

    def _try_edge_tts(self, text: str) -> bool:
        try:
            import edge_tts
        except ImportError:
            return False

        from src.language_engine import detect_language
        reply_lang = self.reply_lang or detect_language(
            text,
            default=self._memory.effective_language() if self._memory is not None else "hinglish",
        )
        voice = _pick_edge_voice(self._settings.language, detected_language=reply_lang, text=text)
        tmp_mp3: Optional[str] = None
        try:
            from src.config import get_settings_path
            cache = get_settings_path().parent / "voice_temp"
            cache.mkdir(exist_ok=True)
            fd, tmp_mp3 = tempfile.mkstemp(prefix="pet_tts_", suffix=".mp3", dir=cache)
            os.close(fd)

            async def _synth():
                comm = edge_tts.Communicate(text, voice=voice)
                await comm.save(tmp_mp3)

            asyncio.run(asyncio.wait_for(_synth(), timeout=20))
            if self._stop_event.is_set():
                return True

            return self._render_voice(tmp_mp3)
        except Exception as exc:
            logger.warning("Edge-TTS failed, falling back to Windows SAPI5: %s", exc)
            return False
        finally:
            self._tts_proc = None
            if tmp_mp3 and Path(tmp_mp3).exists():
                try:
                    Path(tmp_mp3).unlink()
                except Exception:
                    pass

    def _render_voice(self,source):
        import sounddevice as sd
        from src.audio_quality import Cleaner, Speaker, Tempo, decode
        tempo, renderer = Tempo(self._settings), Speaker(self._settings)
        data = tempo.push(decode(source)) + tempo.push()
        if not data:
            return False
        if self._stop_event.is_set() or self._interrupted_event.is_set():
            return True
        echo = getattr(self, "shared_echo", None) or RenderReference()
        captured = queue.Queue(maxsize=15)
        headphones = self._settings.audio_mode == "Headphones"
        gate = Interruption(headphones)
        cleaner = None

        def listen(raw, *_):
            if captured.full():
                try:
                    captured.get_nowait()
                except queue.Empty:
                    pass
            captured.put_nowait(bytes(raw))

        with ExitStack() as mic_owner, Stream(
                sd.RawOutputStream, playback=True, samplerate=24000, channels=1,
                dtype="int16", blocksize=480) as output:
            echo.output_ms = output.latency_ms
            if not hasattr(self, "shared_echo") and self._settings.barge_in_enabled and not self._stop_event.is_set():
                try:
                    candidate = Cleaner(self._settings, echo)
                    if headphones or (candidate.apm and candidate.detector):
                        stream = mic_owner.enter_context(Stream(
                            sd.RawInputStream, settings=self._settings, samplerate=16000,
                            channels=1, dtype="int16", blocksize=BLOCK_FRAMES, callback=listen))
                        echo.input_ms = stream.latency_ms
                        cleaner = candidate
                    else:
                        self.status_message.emit("Speaker interruption unavailable • check audio setup")
                except Exception as exc:
                    logger.warning("Barge-in unavailable: %s", exc)
            for pos in range(0, len(data), 960):
                if self._stop_event.is_set() or self._interrupted_event.is_set():
                    output.abort()
                    break
                chunk = renderer.process(data[pos:pos+960])
                if hasattr(self, "shared_echo") or (cleaner and cleaner.echo):
                    echo.feed(chunk)
                output.write(chunk)
                while cleaner and not captured.empty():
                    block = cleaner.process(captured.get_nowait())
                    if not headphones and not (cleaner.apm and cleaner.detector):
                        cleaner = None
                        mic_owner.close()
                        break
                    lead = gate.push(block, cleaner)
                    if lead and self.interrupt_speech():
                        echo.clear()
                        output.abort()
                        self._handover = (mic_owner.pop_all(), stream, captured, cleaner, lead)
                        return True
        return True

    def _try_windows_sapi5(self, text: str) -> bool:
        if sys.platform!="win32":
            return False
        # Only a fixed culture code enters the script. Speech stays on stdin.
        from src.language_engine import detect_language, map_settings_language
        chosen = map_settings_language(self._settings.language) or self.reply_lang or detect_language(text)
        from src.language_engine import speech_culture
        culture = speech_culture(chosen, text)
        if not culture:
            return False
        script=(
            "$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Speech; "
            "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$language='{culture}'; "
            "$voice=$s.GetInstalledVoices() | Where-Object { $_.Enabled -and "
            "$_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq $language } | Select-Object -First 1; "
            "if ($voice) { $s.SelectVoice($voice.VoiceInfo.Name) } else { exit 1 }; "
            "$m=New-Object System.IO.MemoryStream; $s.SetOutputToWaveStream($m); "
            "$s.Speak([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd()))) ; "
            "$s.Dispose(); $b=$m.ToArray(); [Console]::OpenStandardOutput().Write($b,0,$b.Length)"
        )
        import base64
        try:
            proc=self._tts_proc=subprocess.Popen(["powershell.exe","-NoProfile","-NonInteractive",
                "-Command",script],creationflags=subprocess.CREATE_NO_WINDOW,
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
            wav,_=proc.communicate(base64.b64encode(text.encode("utf8")),timeout=25)
            if self._interrupted_event.is_set() or self._stop_event.is_set():
                return True
            return proc.returncode==0 and self._render_voice(io.BytesIO(wav))
        except Exception as exc:
            self._stop_tts_playback()
            logger.warning("Windows voice failed: %s",exc)
            return False
        finally:
            self._tts_proc=None


    def _run_turn(self, bundle: Optional[CaptureBundle], prompt_hint: str, auto_explain: bool = False) -> None:
        try:
            cur_bundle = bundle
            cur_hint = prompt_hint
            direct_explain = bool(auto_explain and bundle is not None)
            while not self._stop_event.is_set():
                self._interrupted_event.clear()
                pcm_bytes: Optional[bytes] = None
                wav_bytes: Optional[bytes] = None
                was_direct_explain = False
                if direct_explain:
                    direct_explain = False
                    was_direct_explain = True
                else:
                    if "_record_utterance_wav" in self.__dict__:
                        wav_bytes = self._record_utterance_wav()
                    else:
                        pcm_bytes = self._record_utterance_pcm()
                    if self._stop_event.is_set():
                        return
                    if pcm_bytes is None and not wav_bytes:
                        self.status_message.emit("No speech detected")
                        return
                    if pcm_bytes is not None and not pcm_bytes:
                        self.status_message.emit("No speech detected")
                        return

                self.state_changed.emit("thinking")

                # Send the voice or direct-underline turn to Gemini.
                if not self._settings.effective_api_key():
                    self.status_message.emit("Set a Gemini API key to use voice chat.")
                    return

                if cur_bundle is None and self._live_screen_enabled and not self._settings.privacy_locked:
                    try:
                        live_shot = capture_live_frame(getattr(self._settings, "blocked_apps", ""))
                        if live_shot is not None:
                            jpeg_bytes, _fp = live_shot
                            cur_bundle = CaptureBundle(
                                full_jpeg=jpeg_bytes,
                                crop_jpeg=b"",
                                cursor_pos=(0, 0),
                                mode="screen",
                                capture_id=_next_capture_id(),
                                window_title="",
                                captured_at=time.time(),
                            )
                    except Exception as exc:
                        logger.debug("Fallback live screen capture skipped: %s", exc)
                self.status_message.emit("Explaining underlined area..." if cur_bundle is not None and not wav_bytes and not pcm_bytes else "Thinking (Gemini Flash)...")
                if wav_bytes is None and pcm_bytes is not None:
                    wav_bytes = pcm16_to_wav_bytes(pcm_bytes, SAMPLE_RATE)
                    if self.upload_rate() < 300:
                        from src.local_speech import final_text
                        self.transcript = final_text(pcm_bytes, self._stop_event.is_set)
                if self._stop_event.is_set():
                    return
                reply = self._ask_gemini_flash_audio(wav_bytes, cur_bundle, cur_hint)
                if self._stop_event.is_set():
                    return

                if self._memory is not None and reply:
                    self._memory.record_turn("model", reply, source="fallback", trigger_extract=False)
                self.assistant_reply.emit(reply)
                self._speaking = True
                self.state_changed.emit("speaking")
                self.status_message.emit("Speaking (Free TTS)...")
                self._speak_text(reply)
                self._speaking = False

                if self._interrupted_event.is_set() and not self._stop_event.is_set():
                    cur_bundle = None
                    cur_hint = ""
                    continue
                if (self._settings.voice_one_turn and not was_direct_explain) or self._stop_event.wait(.08 if self._settings.audio_mode == "Headphones" else .25):
                    return
                if getattr(self, "auto_compress", False) and self.want_live() and not self._live_screen_enabled:
                    self._switch_mode = True
                    return
                cur_bundle, cur_hint = None, ""
        except Exception as exc:
            if not self._stop_event.is_set():
                self.error_occurred.emit(compat.explain(exc))
        finally:
            if self._handover is not None:
                self._handover[0].close()
                self._handover = None
            self._speaking = False
            self._active = False
            self.state_changed.emit("switch" if getattr(self, "_switch_mode", False) and not self._stop_event.is_set() else "idle")
