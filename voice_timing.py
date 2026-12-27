"""Optional console timing for Desktop AI Pet Realtime, in this process only."""
import queue
import threading
from statistics import median
from time import perf_counter

from src import audio_quality as aq, gemini_live as live
from src import main as pet


def message(text):
    print("[Timing] " + text, flush=True)


class Meter:
    """Estimate normal Live Q&A latency. No waveform or transcript logging."""
    def __init__(self):
        self.lock = threading.Lock()
        self.values = []
        self.begin()

    def begin(self):
        with self.lock:
            self.start = perf_counter()
            self.last_voice = self.incoming = None
            self.first = True
            self.reported = False
            self.skip = False
            self.speech_hits = 0

    def microphone(self, latency, rate):
        now = perf_counter()
        with self.lock:
            self.last_voice = self.incoming = None
            self.first = True
            self.speech_hits = 0
            self.reported = self.skip = False
            ms = 1000*(now-self.start)
        message(f"Live start to mic ready = {ms:.0f} ms | {rate} Hz | input latency reported by driver = {latency} ms")

    def observe(self, start, voiced, playing):
        with self.lock:
            if self.first:
                self.first = False
                message(f"Live start to first input block = {1000*(start-self.start):.0f} ms")
            if playing:
                return
            if self.reported:
                self.last_voice = self.incoming = None
                self.speech_hits = 0
                self.reported = self.skip = False
            if voiced:
                self.last_voice = start
                self.speech_hits += 1

    def received(self):
        with self.lock:
            if self.incoming is None:
                self.incoming = perf_counter()

    def interrupt(self):
        with self.lock:
            self.skip = True
            self.reported = True

    def output(self, stamp, output_ms):
        with self.lock:
            if self.reported:
                return
            self.reported = True
            if self.skip or self.last_voice is None or self.speech_hits < 3 or self.incoming is None:
                message("No clean speech boundary. Try one short question after Listening.")
                return
            before = (self.incoming-self.last_voice)*1000
            render = (stamp-self.incoming)*1000
            if min(before,render)<0:
                return
            total = before + render
            self.values.append(total)
            n = len(self.values)
            middle = median(self.values)
        message(f"Turn {n} | last detected speech to first Live audio packet = {before:.0f} ms")
        message(f"Packet to first non-quiet speaker write = {render:.0f} ms | reported output buffer = {output_ms} ms")
        message(f"Speech to speaker write = {total:.0f} ms | median this run = {middle:.0f} ms")


meter = Meter()


class TimedQueue(queue.Queue):
    def put_nowait(self, item):
        if item:
            meter.received()
        return super().put_nowait(item)


class Manager(live.GeminiLiveManager):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._playback_queue = TimedQueue(maxsize=self._playback_queue.maxsize)
        self.interrupted.connect(meter.interrupt)

    def start_session(self, *args, **kwargs):
        if not self.is_active():
            meter.begin()
            message(f"Starting Gemini Live | configured pause = {self._settings.voice_pause_ms} ms")
        return super().start_session(*args, **kwargs)


class TimedStream(live.Stream):
    def __enter__(self):
        stream = super().__enter__()
        if not self.playback:
            meter.microphone(self.latency_ms, self.rate)
        return stream

    def write(self, data):
        now = perf_counter()
        result = super().write(data)
        if not meter.reported and len(data) >= 32 and aq.rms(aq.samples(data)) >= 60:
            meter.output(now, self.latency_ms)
        return result


class TimedCleaner(aq.Cleaner):
    def process(self, data):
        now = perf_counter()
        out = super().process(data)
        if threading.current_thread().name == "GeminiLiveThread":
            threshold = (.42 if self.mode=="Noisy Room" else .24)/self.sensitivity
            voiced = self.prob >= threshold if self.detector is not None else self.onset > 0
            meter.observe(now, voiced, manager_ref is not None and manager_ref.is_mic_muted_for_echo())
        return out


manager_ref = None


class TimedPet(pet.DesktopPetApp):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        global manager_ref
        manager_ref = self.live


def install():
    pet.GeminiLiveManager = Manager
    pet.DesktopPetApp = TimedPet
    live.Stream = TimedStream
    aq.Cleaner = TimedCleaner


if __name__ == "__main__":
    message("Gemini Live timings only. Use normal questions, one at a time. Wait for Listening.")
    message("The pet uses your existing Gemini settings and quota. The meter prints timings only.")
    install()
    raise SystemExit(pet.main())
