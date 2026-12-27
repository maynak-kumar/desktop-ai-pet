"""Stateful, local-only voice processing. One instance per capture session."""
from collections import deque
import threading



class SpeechDetector:
    """Streaming Silero with exactly one inference for each new 32 ms of audio."""
    def __init__(self):
        from silero_vad_lite import SileroVAD
        self.model = SileroVAD(16000)
        self.pending = bytearray()
        self.probability = 0.

    def __call__(self, x):
        import numpy as np
        self.pending.extend(np.clip(x / 32768., -1., 1.).astype("<f4").tobytes())
        probs = []
        while len(self.pending) >= 2048:
            self.probability = float(self.model.process(bytes(self.pending[:2048])))
            del self.pending[:2048]
            probs.append(self.probability)
        return max(probs, default=self.probability)


class SoftSpeech:
    """Notice whispering, which has no pitch and can score near zero in Silero.

    Whispers are breath noise shaped by the mouth. The formants leave clear
    peaks above 700 Hz, while hiss and key presses have a flat spectrum and
    thuds or hum stay below it. The floor is a low percentile of recent levels,
    so a steady fan becomes the floor.
    """
    WINDOW = 25    # 500 ms of 20 ms blocks
    NEEDED = 9     # blocks with a whispered spectrum inside the window
    HOLD = 20      # 400 ms. Whispered words fade between syllables
    RUN = 9        # one unbroken 180 ms stretch. Key presses fade sooner

    def __init__(self):
        self.levels = deque(maxlen=100)  # 2 s
        self.hits = deque(maxlen=self.WINDOW)
        self.runs = deque(maxlen=self.WINDOW)
        self.run = 0
        self.peak = 0.
        self.held = 0

    def voiced(self):
        """A clear voice needs no help. Holding on would only delay the reply."""
        self.hits.clear()
        self.run = self.held = 0

    def __call__(self, x, level, sensitivity=1.):
        import numpy as np
        self.levels.append(level)
        shaped = loud = False
        if len(self.levels) >= 15 and len(x) >= 160:
            floor = max(8., float(np.percentile(self.levels, 15)))
            # A decaying strike drops far below its own peak. Syllables hold.
            self.peak = max(level, self.peak * .93)
            loud = level >= max(max(40., floor * 3.5) / sensitivity, self.peak * .12)
            if loud:
                power = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2 + 1e-9
                hz = np.fft.rfftfreq(len(x), 1 / 16000)
                breath = power[(hz >= 700) & (hz < 6000)]
                flat = float(np.exp(np.mean(np.log(breath))) / np.mean(breath))
                shaped = breath.sum() >= .25 * power.sum() and flat <= .22
        self.run = self.run + 1 if loud else 0
        self.hits.append(shaped)
        self.runs.append(self.run)
        if shaped and sum(self.hits) >= self.NEEDED and max(self.runs) >= self.RUN:
            self.held = self.HOLD
        elif self.held:
            # Confirmed already. Soft consonants only need to rise above the room.
            self.held = self.HOLD if shaped and sum(self.hits) >= 6 else self.held - 1
        return self.held > 0


class RenderReference:
    """Pair 24 kHz post-EQ playback with capture without sharing native APM calls."""
    def __init__(self):
        self.frames = deque(maxlen=50)
        self.partial = bytearray()
        self.lock = threading.Lock()
        self.output_ms = 0
        self.input_ms = 0

    def feed(self, data):
        from scipy.signal import resample_poly
        import numpy as np
        # 240 samples per 10 ms @ 24 kHz. Preserve partial packet boundaries.
        with self.lock:
            self.partial.extend(data)
            size = len(self.partial) // 480 * 480
            if size:
                audio = np.frombuffer(bytes(self.partial[:size]), "<i2").astype(np.float32)
                del self.partial[:size]
                mono = resample_poly(audio, 2, 3).round().clip(-32768, 32767).astype("<i2").tobytes()
                self.frames.extend(mono[i:i+320] for i in range(0, len(mono), 320))

    def clear(self):
        with self.lock:
            self.frames.clear()
            self.partial.clear()

    def next_frame(self):
        with self.lock:
            # References waiting here have already spent part of the device latency.
            delay = self.output_ms + self.input_ms - max(0, len(self.frames)-1) * 10
            return (self.frames.popleft() if self.frames else bytes(320)), max(0, min(500, delay))


class WebRtc:
    def __init__(self, reference=None, noise=True):
        from livekit import rtc
        self.frame = rtc.AudioFrame
        self.reference = reference
        self.apm = rtc.AudioProcessingModule(
            echo_cancellation=reference is not None,
            noise_suppression=noise, high_pass_filter=True, auto_gain_control=True,
        )

    def process(self, data):
        if len(data) % 320:
            raise ValueError("WebRTC requires whole 10 ms PCM frames")
        out = bytearray()
        for i in range(0, len(data), 320):
            if self.reference is not None:
                ref, delay = self.reference.next_frame()
                self.apm.process_reverse_stream(self.frame(bytearray(ref), 16000, 1, 160))
                self.apm.set_stream_delay_ms(delay)
            block = self.frame(bytearray(data[i:i+320]), 16000, 1, 160)
            self.apm.process_stream(block)
            out.extend(bytes(block.data))
        return bytes(out)


class Interruption:
    """Retain consonants before confirmed speech. All limits are in samples."""
    def __init__(self, headphones=False):
        self.headphones = headphones
        self.reset()

    def reset(self):
        self.lead = deque()
        self.samples = self.hits = 0

    def push(self, block, cleaner):
        count = len(block) // 2
        self.lead.append(block)
        self.samples += count
        while self.samples - len(self.lead[0]) // 2 >= 4800:
            self.samples -= len(self.lead.popleft()) // 2
        # A click or loud speaker leak alone must not bypass the neural detector.
        threshold = (120 if self.headphones else 260) / cleaner.sensitivity
        voiced = cleaner.active and cleaner.raw_level >= threshold
        if cleaner.detector is not None:
            # Without speaker echo to confuse it, a whisper may interrupt too.
            voiced = voiced and (cleaner.prob >= (.40 if self.headphones else .60)
                                 or self.headphones and getattr(cleaner, "whisper", False))
        elif not self.headphones:
            voiced = voiced and cleaner.raw_level >= max(525, cleaner.noise * 4)
        self.hits = self.hits + count if voiced else 0
        if self.hits < (960 if self.headphones else 1600):
            return None
        result = list(self.lead)
        self.reset()
        return result
