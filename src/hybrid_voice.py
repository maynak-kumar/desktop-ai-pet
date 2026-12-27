"""Local duplex during compressed Gemini turns. One input owner per session."""
import asyncio
from collections import deque
from contextlib import ExitStack
import logging
import queue
import re
import threading
import time

from src import voice_fallback as vf
from src.voice_dsp import RenderReference, Interruption
from src.local_speech import Preview, final_text

log = logging.getLogger(__name__)
_slots = threading.BoundedSemaphore(3)
def streamed_response(client, kwargs, publish, cancelled):
    from google.genai import types
    text, calls, parts = [], [], []
    events = client.models.generate_content_stream(**kwargs)
    try:
        for event in events:
            if cancelled():
                raise InterruptedError()
            for candidate in (event.candidates or [])[:1]:
                for part in getattr(candidate.content, "parts", None) or []:
                    parts.append(part)
                    if part.function_call:
                        calls.append(part.function_call)
                    elif part.text and not part.thought:
                        text.append(part.text)
                        publish(part.text)
    finally:
        if hasattr(events, "close"):
            events.close()
    return "".join(text).strip(), calls, types.Content(role="model", parts=parts)


def decode_mp3(chunks):
    """Incremental decoder. MP3 frames may cross Edge websocket messages."""
    import av
    codec = av.CodecContext.create("mp3", "r")
    convert = av.AudioResampler(format="s16", layout="mono", rate=24000)
    while True:
        data = yield
        packets = codec.parse(data)
        if data is None:
            packets.append(None)
        for packet in packets:
            for frame in codec.decode(packet):
                for mono in convert.resample(frame):
                    chunks(mono.to_ndarray().tobytes())
        if data is None:
            for mono in convert.resample(None):
                chunks(mono.to_ndarray().tobytes())
            return


def synthesize(text, voice, stopped, timeout=25):
    """Fetch speech in the background. Yields MP3 pieces as they arrive."""
    pieces = queue.Queue()

    async def fetch():
        import edge_tts
        async for event in edge_tts.Communicate(text, voice=voice).stream():
            if stopped():
                return
            if event["type"] == "audio":
                pieces.put(event["data"])

    def work():
        try:
            asyncio.run(asyncio.wait_for(fetch(), timeout))
            pieces.put(None)
        except Exception as exc:
            pieces.put(exc)

    threading.Thread(target=work, daemon=True, name="HybridSynth").start()

    def read():
        while not stopped():
            try:
                piece = pieces.get(timeout=.1)
            except queue.Empty:
                continue
            if piece is None:
                return
            if isinstance(piece, Exception):
                raise piece
            yield piece
    return read()


class Reply:
    def __init__(self, owner, echo):
        self.owner = owner
        self.echo = echo
        self.worker = vf.FallbackVoiceManager(owner._settings, memory_engine=owner._memory,
                                              tool_executor=owner._tools)
        self.worker.auto_compress = True
        self.worker.transcript_sink = owner.user_transcript.emit
        rate = owner.upload_rate()
        self.worker.upload_rate = lambda: rate
        self.worker.publish = self.publish
        self.worker.shared_echo = echo
        self.done = threading.Event()
        self.lines = queue.Queue()
        self.ready = queue.Queue(maxsize=1)
        self.pending = ""
        self.output = None
        self.played = False
        self.answer = ""
        self.error = None

    def stopped(self):
        return self.worker._stop_event.is_set() or self.owner._stop_event.is_set()

    def cancel(self):
        self.worker.stop()
        self.lines.put(None)
        output = self.output
        if output:
            try:
                output.abort()
            except Exception:
                pass

    def publish(self, delta):
        if self.stopped():
            raise InterruptedError()
        self.pending += delta
        while True:
            boundary = re.search(r'[!?।؟۔。！？\n]|\.(?=\s|$)', self.pending)
            pos = boundary.end() if boundary else 0
            if not pos and len(self.pending) >= 110:
                pos = self.pending.rfind(" ", 0, 110)
            if pos <= 0:
                return
            self.lines.put(self.pending[:pos])
            self.pending = self.pending[pos:]

    def voice_for(self, text):
        from src.language_engine import detect_language
        return vf._pick_edge_voice(self.worker._settings.language,
                                   self.worker.reply_lang or detect_language(text, default="hinglish"), text)

    def prepare(self):
        """Start the next sentence's speech while the current one still plays."""
        def hand_over(item):
            while not self.stopped():
                try:
                    return self.ready.put(item, timeout=.1)
                except queue.Full:
                    pass
        while not self.stopped():
            line = self.lines.get()
            if line is None or self.stopped():
                break
            line = vf.strip_markdown_for_speech(line)
            if line:
                # Very slow uploads try the Windows voice first, so fetch nothing yet.
                audio = (None if self.worker.upload_rate() <= 160 else
                         synthesize(line, self.voice_for(line), self.stopped))
                hand_over((line, audio))
        hand_over(None)

    def speak(self):
        threading.Thread(target=self.prepare, daemon=True, name="HybridPrepare").start()
        try:
            while not self.stopped():
                try:
                    item = self.ready.get(timeout=.1)
                except queue.Empty:
                    continue
                if item is None or self.stopped():
                    break
                line, audio = item
                self.owner._speaking = True
                self.owner.state_changed.emit("speaking")
                self.played = False
                if self.worker.upload_rate() <= 160 and self.worker._try_windows_sapi5(line):
                    continue
                try:
                    self.edge(line, audio)
                except Exception:
                    if not self.stopped() and not self.played:
                        if not self.worker._try_windows_sapi5(line):
                            self.owner.status_message.emit("Audio unavailable • see text chat")
                    elif not self.stopped():
                        self.owner.status_message.emit("Partial audio • see text chat")
        finally:
            self.done.set()

    def edge(self, text, audio=None):
        import sounddevice as sd
        from src.audio_quality import Speaker, Tempo
        renderer = Speaker(self.worker._settings)
        tempo = Tempo(self.worker._settings)
        with ExitStack() as stack:
            def write(data):
                rendered = tempo.push(data)
                for i in range(0, len(rendered), 960):
                    if self.stopped():
                        raise InterruptedError()
                    if self.output is None:
                        self.output = stack.enter_context(vf.Stream(sd.RawOutputStream,
                            playback=True, samplerate=24000, channels=1, dtype="int16", blocksize=480))
                        self.echo.output_ms = self.output.latency_ms
                    if self.stopped():
                        raise InterruptedError()
                    chunk = renderer.process(rendered[i:i+960])
                    self.echo.feed(chunk)
                    self.played = True
                    self.output.write(chunk)
            decoder = decode_mp3(write)
            next(decoder)
            try:
                for piece in audio or synthesize(text, self.voice_for(text), self.stopped):
                    decoder.send(piece)
                if self.stopped():
                    return
                try:
                    decoder.send(None)
                except StopIteration:
                    pass
                write(b"")
                if not self.played:
                    raise ValueError("No audio")
            finally:
                self.output = None

    def generate(self, pcm, bundle, hint):
        if not _slots.acquire(False):
            self.error = "Connection busy. Please repeat."
            self.done.set()
            return
        speaker = threading.Thread(target=self.speak, daemon=True, name="HybridSpeaker")
        speaker.start()
        try:
            if self.stopped():
                return
            if pcm and self.worker.upload_rate() < 300:
                self.worker.transcript = final_text(pcm, self.stopped)
            if self.stopped():
                return
            if bundle is None and self.owner._live_screen_enabled and not self.worker._settings.privacy_locked:
                try:
                    shot = vf.capture_live_frame(self.worker._settings.blocked_apps)
                except Exception:
                    shot = None
                if shot and self.owner._live_screen_enabled and not self.stopped():
                    bundle = vf.CaptureBundle(full_jpeg=shot[0], crop_jpeg=b"", cursor_pos=(0,0),
                        mode="screen", capture_id=vf._next_capture_id(), window_title="", captured_at=time.time())
            if self.stopped():
                return
            wav = vf.pcm16_to_wav_bytes(pcm) if pcm else None
            self.answer = self.worker._ask_gemini_flash_audio(wav, bundle, hint)
            if self.pending.strip() and not self.stopped():
                self.lines.put(self.pending)
        except Exception as exc:
            if not self.stopped():
                self.error = vf.compat.explain(exc)
        finally:
            self.lines.put(None)
            _slots.release()


def run(owner, bundle, hint, explain):
    import sounddevice as sd
    from src.audio_quality import Cleaner
    settings = owner._settings
    echo = RenderReference()
    cleaner = Cleaner(settings, echo)
    headphones = settings.audio_mode == "Headphones"
    gate = Interruption(headphones)
    frames = queue.Queue(15)
    lead = deque(maxlen=vf.PRE_ROLL_BLOCKS)
    recording = []
    preview = Preview(owner)
    quiet = 0
    reply = None
    def capture(data, *_):
        if frames.full():
            try:
                frames.get_nowait()
            except queue.Empty:
                pass
        frames.put_nowait(bytes(data))

    def listen():
        owner.state_changed.emit("listening")
        available = headphones or (cleaner.apm and cleaner.detector)
        owner.status_message.emit("Listening • Low data • local duplex" if available
                                  else "Low data • speaker interrupt unavailable")

    def ask(pcm):
        nonlocal reply, bundle, hint, preview
        gate.reset()
        lead.clear()
        owner.state_changed.emit("thinking")
        reply = owner.hybrid_reply = Reply(owner, echo)
        reply.worker.transcript_id = preview.finish()
        preview = Preview(owner)
        threading.Thread(target=reply.generate, args=(pcm,bundle,hint),
                         name="HybridRequest", daemon=True).start()
        bundle, hint = None, ""

    try:
        if owner._stop_event.is_set():
            return
        with vf.Stream(sd.RawInputStream, settings=settings, samplerate=16000, channels=1,
                       dtype="int16", blocksize=320, callback=capture) as mic:
            echo.input_ms = mic.latency_ms
            if explain and bundle is not None:
                ask(None)
            else:
                listen()
            idle = time.monotonic()
            last = idle
            while not owner._stop_event.is_set():
                try:
                    raw = frames.get(timeout=.1)
                except queue.Empty:
                    if time.monotonic()-last > 2.5:
                        mic.recover()
                        gate.reset()
                        echo.clear()
                        last = time.monotonic()
                    continue
                if owner._stop_event.is_set():
                    return
                last = time.monotonic()
                block = cleaner.process(raw)
                if reply:
                    if owner._interrupted_event.is_set():
                        owner._interrupted_event.clear()
                        reply.cancel()
                        reply = owner.hybrid_reply = None
                        owner._speaking = False
                        listen()
                        idle = last
                        continue
                    safe = headphones or not owner._speaking or (cleaner.apm and cleaner.detector)
                    onset = gate.push(block,cleaner) if safe else None
                    if onset:
                        reply.cancel()
                        explain = False
                        reply = owner.hybrid_reply = None
                        owner._speaking = False
                        owner.interrupted.emit()
                        recording = onset
                        quiet = 0
                        listen()
                    elif reply.done.is_set():
                        owner._speaking = False
                        if reply.error:
                            owner.error_occurred.emit(reply.error)
                        if reply.answer:
                            owner.assistant_reply.emit(reply.answer)
                            if owner._memory:
                                owner._memory.record_turn("model",reply.answer,source="fallback",trigger_extract=False)
                        reply = owner.hybrid_reply = None
                        if settings.voice_one_turn and not explain:
                            return
                        explain = False
                        if getattr(owner, "auto_compress", False) and owner.want_live() and not owner._live_screen_enabled and not cleaner.active:
                            owner._switch_mode = True
                            return
                        if safe and gate.hits:
                            lead.extend(gate.lead)
                        gate.reset()
                        idle = last
                        listen()
                    continue
                if not recording:
                    lead.append(block)
                    if not cleaner.active:
                        if settings.voice_one_turn and last-idle >= vf.WAIT_SPEECH_TIMEOUT:
                            return
                        continue
                    recording = list(lead)
                    lead.clear()
                else:
                    recording.append(block)
                if cleaner.active:
                    preview.sample(recording)
                quiet = 0 if cleaner.active else quiet+20
                if quiet >= max(400,min(1500,settings.voice_pause_ms)) or len(recording)>=700:
                    pcm = vf.normalize_pcm16(b"".join(recording),max_gain=2.)
                    recording = []
                    quiet = 0
                    ask(pcm)
    finally:
        preview.finish()
        if reply:
            reply.cancel()
