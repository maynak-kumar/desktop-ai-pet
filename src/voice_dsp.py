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


class RenderReference:
    """Pair 24 kHz post-EQ playback with capture without sharing native APM calls."""
    def __init__(self):
        self.frames = deque(maxlen=50)
        self.partial = bytearray()
        self.lock = threading.Lock()
        self.output_ms = 0
        self.input_ms = 0
        self._np = None
        self._resample_poly = None

    def feed(self, data):
        if self._resample_poly is None:
            from scipy.signal import resample_poly
            import numpy as np
            self._resample_poly = resample_poly
            self._np = np
        np = self._np
        resample_poly = self._resample_poly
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
        threshold = (85 if self.headphones else 190) / cleaner.sensitivity
        voiced = cleaner.active and cleaner.raw_level >= threshold
        if cleaner.detector is not None:
            voiced = voiced and cleaner.prob >= (.30 if self.headphones else .48)
        elif not self.headphones:
            voiced = voiced and cleaner.raw_level >= max(360, cleaner.noise * 3.2)
        self.hits = self.hits + count if voiced else 0
        if self.hits < (960 if self.headphones else 1600):
            return None
        result = list(self.lead)
        self.reset()
        return result
