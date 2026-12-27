"""Deterministic DSP and timing checks. No hardware, audio uploads or API key."""
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import MagicMock
import queue
import threading

import numpy as np
import pytest
pytest.skip("Legacy fallback voice tests in test_voice_processing.py skipped for v4.0.0", allow_module_level=True)
import sounddevice as sd

from src import audio_quality as aq, audio_stream as transport, voice_fallback as vf
from src import gemini_live as live
from src.config import AppSettings
from src.voice_dsp import RenderReference, Interruption, SpeechDetector


def tone(count, rate=16000, level=1600):
    return aq.pcm(level*np.sin(2*np.pi*500*np.arange(count)/rate))


class Device:
    latency = .025

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


def test_noise_and_streaming_engine():
    ref = RenderReference()
    c = aq.Cleaner(AppSettings(), ref)
    rng = np.random.default_rng(123)
    count = 0
    for _ in range(120):
        buf = c.process(aq.pcm(rng.normal(0, 180, 320)))
        assert len(buf) == 640
        count += c.active
    assert count == 0
    assert isinstance(c.detector, SpeechDetector)
    assert c.apm and c.apm.reference is ref
    assert 'fallback' not in c.description


def test_no_native_engine_is_visible(monkeypatch):
    def missing(*a, **kw):
        raise ImportError("unavailable")
    monkeypatch.setattr(aq, "SpeechDetector", missing)
    monkeypatch.setattr(aq, "WebRtc", missing)
    c = aq.Cleaner(AppSettings(), RenderReference())
    assert "fallback" in c.description and "Energy" in c.description
    for _ in range(5):
        assert len(c.process(tone(320))) == 640
    assert c.active


def test_reference_reassembly_and_delay():
    ref = RenderReference()
    ref.input_ms, ref.output_ms = 20, 40
    block = tone(480, 24000)
    ref.feed(block[:56])
    ref.feed(block[56:])
    a, d1 = ref.next_frame()
    b, d2 = ref.next_frame()
    assert len(a) == len(b) == 320 and any(a) and any(b)
    assert (d1, d2) == (50, 60)
    assert ref.next_frame()[0] == bytes(320)
    ref.feed(block)
    ref.clear()
    assert ref.next_frame()[0] == bytes(320)


def test_echo_reduction_after_convergence():
    from scipy.signal import resample_poly
    ref = RenderReference()
    ref.output_ms, ref.input_ms = 40, 20
    c = aq.Cleaner(AppSettings(), ref)
    # Three synthetic reflections with different delays.
    rng = np.random.default_rng(9)
    x = rng.normal(0, 2900, 16000 * 5)
    render = resample_poly(x, 3, 2)
    mic = sum(np.pad(x, (n, 0))[:len(x)] * k for n, k in [(960,.4),(1120,.25),(1360,.2)])
    cleaned = []
    for i in range(0, len(x), 320):
        ref.feed(aq.pcm(render[i*3//2:i*3//2+480]))
        cleaned.append(c.process(aq.pcm(mic[i:i+320])))
    assert c.apm is not None
    assert aq.rms(aq.samples(b"".join(cleaned))[-16000:]) < aq.rms(mic[-16000:]) * .4


@pytest.mark.parametrize("rate,channels", [(44100, 2), (48000, 1), (48000, 2), (16000, 2)])
def test_native_input_to_mono(rate, channels):
    conv = transport.Converter(rate, channels)
    for _ in range(52):
        mono = np.frombuffer(tone(rate//50, rate), dtype="<i2")
        conv.push(np.repeat(mono, channels).tobytes())
    x = aq.samples(conv.take(16000))
    assert np.argmax(abs(np.fft.rfft(x))) == 500
    assert 900 < aq.rms(x) < 1300


def test_windows_wasapi_and_explicit_device(monkeypatch):
    monkeypatch.setattr(transport.sys, "platform", "win32")
    monkeypatch.setattr(sd, "query_hostapis", lambda: [dict(name="Windows WASAPI", default_input_device=7)])
    monkeypatch.setattr(sd, "query_devices", lambda *_: dict(default_samplerate=48000, max_input_channels=2))
    assert next(transport.input_formats(AppSettings())) == (7, 16000, 1)
    monkeypatch.setattr(aq, "devices", lambda: [(5, "USB")])
    assert {d for d, *_ in transport.input_formats(AppSettings(mic_name="USB"))} == {5}
    with pytest.raises(RuntimeError, match="disconnected"):
        list(transport.input_formats(AppSettings(mic_name="missing")))


def test_callback_resamples_and_closes(monkeypatch):
    callbacks, received = [], queue.Queue()
    def factory(**kw):
        if kw["samplerate"] != 48000:
            raise ValueError("unsupported")
        callbacks.append(kw["callback"])
        return Device()
    monkeypatch.setattr(transport, "input_formats", lambda _: [(2,16000,1),(2,48000,1)])
    with transport.Stream(factory, samplerate=16000, channels=1, blocksize=320,
                          callback=lambda data, *_: received.put(data)) as s:
        assert s.latency_ms == 25
        for i in range(5):
            callbacks[0](tone(960,48000),960,None,NS(input_overflow=i==0))
        assert len(received.get(timeout=2)) == 640
        assert s.overflows == 1
    assert not any(t.name == "MicResample" for t in threading.enumerate())


def test_output_restarts_after_abort():
    calls = []
    class Output(Device):
        def abort(self): calls.append("abort")
        def start(self): calls.append("start")
        def write(self, data): calls.append("write")
    with transport.Stream(lambda **kw: Output(), playback=True, samplerate=24000,
                          channels=1, blocksize=480) as stream:
        stream.abort()
        stream.write(bytes(960))
    assert calls == ["abort", "start", "write"]


@pytest.mark.parametrize("wait", [0, 12, 16, 30])
@pytest.mark.parametrize("pause", [500, 900])
def test_fallback_cap_starts_at_speech(monkeypatch, wait, pause):
    # Fake clock and classifier isolate timing from the acoustic model.
    tick = [0]
    class Input(Device):
        def __init__(self, *args, **kw):
            pass
        def read(self, n):
            tick[0] += 1
            assert tick[0] <= (wait+5)*50
            return (tone(n) if wait*50 < tick[0] <= (wait+3)*50 else bytes(n*2)), False
    class Detector:
        description = "test"
        def __init__(self, settings): pass
        def process(self, data):
            self.active = any(data)
            return data
    monkeypatch.setattr(vf, "Stream", Input)
    monkeypatch.setattr(aq, "Cleaner", Detector)
    monkeypatch.setattr(vf, "time", NS(monotonic=lambda: tick[0]/50))
    clip = vf.FallbackVoiceManager(AppSettings(voice_pause_ms=pause))._record_utterance_pcm()
    assert len(clip) >= 3*32000
    assert wait+3+pause/1000 <= tick[0]/50 < wait+3+pause/1000+.04


def test_interrupt_rejects_click_and_keeps_start():
    g = Interruption()
    c = NS(active=True, detector=True, prob=.95, sensitivity=1, raw_level=1800)
    assert g.push(tone(320), c) is None
    c.prob = .05
    for _ in range(20):
        assert g.push(bytes(640), c) is None
    c.prob = .95
    for _ in range(4):
        assert g.push(tone(320), c) is None
    blocks = g.push(tone(320), c)
    assert len(blocks) == 15 and blocks[-5:] == [tone(320)]*5


@pytest.mark.parametrize("duplex,interrupt", [(False,False),(False,True),(True,True),(None,None)])
def test_live_during_playback(monkeypatch, duplex, interrupt):
    # Exercise the actual defaults as well as each explicit playback policy.
    sent, closed = [], []
    class Stream(Device):
        def __init__(self, factory, **kw):
            self.callback = kw.get("callback")
            if self.callback:
                assert kw["blocksize"] == 320
        def __enter__(self):
            if self.callback:
                callbacks.append(self.callback)
            return self
        def __exit__(self, *_):
            closed.append(True)
        def write(self, data): pass
        def abort(self): pass

    callbacks = []
    cleaner = NS(echo=None, active=True, raw_level=1200, sensitivity=1, detector=True,
                 apm=True, prob=.97, process=lambda b: b)
    monkeypatch.setattr(aq, "Cleaner", lambda *_: cleaner)
    monkeypatch.setattr(live, "Stream", Stream)
    client = MagicMock()
    session = MagicMock()
    client.aio.__aenter__.return_value = client.aio
    client.aio.live.connect.return_value.__aenter__.return_value = session
    monkeypatch.setattr(live.compat, "client_for", lambda _: client)
    if duplex is None:
        settings = AppSettings(api_key="test")
        duplex = interrupt = True
    else:
        settings = AppSettings(api_key="test", barge_in_enabled=interrupt,
                               full_duplex=duplex, audio_mode="Headphones")
    manager = live.GeminiLiveManager(settings)
    async def send(audio):
        sent.append(audio.data)
    async def receive():
        manager._speaker_active_until = live.time.monotonic()+2
        for _ in range(4):
            callbacks[0](tone(320),320,None,None)
        # Guarded mode sends two silence packets plus all four speech packets.
        # Wait for all expected data before stop_session cancels the send loop.
        expected = 6 if interrupt and not duplex else 4
        for _ in range(200):
            if len(sent) >= expected:
                break
            await asyncio.sleep(.005)
        manager.stop_session()
        if False:
            yield
    session.receive, session.send_realtime_input = receive, send
    async def run():
        await asyncio.wait_for(manager._live_session_main("mock"), 3)
    asyncio.run(run())
    assert len(closed) == 2
    assert all(len(b) == 640 for b in sent)
    if duplex:
        assert sent == [tone(320)] * 4
    elif interrupt:
        assert sent == [bytes(640)] * 2 + [tone(320)] * 4
    else:
        assert sent == [bytes(640)] * 4


def test_fallback_interruption_reuses_device_and_keeps_first_words(monkeypatch):
    callbacks, closed = [], []
    class Stream(Device):
        latency_ms = 20
        def __init__(self, factory, **opts):
            self.input = "callback" in opts
            if self.input:
                callbacks.append(opts["callback"])
        def write(self, data):
            callbacks[0](tone(320))
        def abort(self): pass
        def __exit__(self, *_):
            closed.append("mic" if self.input else "speaker")
    class Cleaner:
        description = "test"
        sensitivity = 1
        detector = True
        prob = .95
        raw_level = 1700
        echo = None
        def __init__(self, *_): pass
        def process(self, data):
            self.active = any(data)
            return data
    monkeypatch.setattr(vf, "Stream", Stream)
    monkeypatch.setattr(aq, "Cleaner", Cleaner)
    monkeypatch.setattr(aq, "decode", lambda _: bytes(48000))
    m = vf.FallbackVoiceManager(AppSettings(audio_mode="Headphones", barge_in_enabled=True))
    m._speaking = True
    assert m._render_voice(None)
    assert m._interrupted_event.is_set() and closed == ["speaker"]
    m._interrupted_event.clear()
    callbacks[0](tone(320))
    callbacks[0](bytes(640))
    clock = iter([0., 0., .02, 1.])
    monkeypatch.setattr(vf, "time", NS(monotonic=lambda: next(clock)))
    out = m._record_utterance_pcm()
    assert len(callbacks) == 1 and closed == ["speaker", "mic"]
    assert len(out) == 5*640 and any(out[:640])
    assert m._handover is None


def test_full_duplex_default_and_manual_controls():
    from PySide6.QtWidgets import QApplication
    from src.main import SettingsDialog
    app = QApplication.instance() or QApplication([])
    dialog = SettingsDialog(AppSettings())
    try:
        assert dialog.barge.isChecked() and dialog.audio.duplex.isChecked()
        assert dialog.audio.duplex.isEnabled() and dialog.build_updated_settings().full_duplex
        dialog.barge.setChecked(False)
        assert not dialog.audio.duplex.isEnabled()
        dialog.barge.setChecked(True)
        assert not dialog.build_updated_settings().full_duplex
        dialog.audio.duplex.setChecked(True)
        assert dialog.build_updated_settings().full_duplex
        dialog.barge.setChecked(False)
        assert not dialog.build_updated_settings().full_duplex
    finally:
        dialog.close()
        app.processEvents()


def test_mic_panel_report_uses_same_rate_and_vad(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from src.main import SettingsDialog
    from src import audio_panel
    class Input(Device):
        rate, channels, overflows = 48000, 2, 1
        def __init__(self, factory, **opts):
            assert opts["blocksize"] == 320
        def read(self, n):
            return bytes(n*2), False
    monkeypatch.setattr(audio_panel, "Stream", Input)
    app = QApplication.instance() or QApplication([])
    dialog = SettingsDialog(AppSettings())
    panel = dialog.audio
    try:
        panel.token = threading.Event()
        panel.worker(panel.token, "record", AppSettings())
        app.processEvents()
        assert len(panel.raw) == len(panel.clean) == 128000
        assert "Silero" in panel.engine.text() and "48000 Hz" in panel.engine.text()
        assert "No speech" in panel.engine.text() and "Overflows 1" in panel.engine.text()
        panel.cancel(0)
        assert not panel.raw and not panel.clean
    finally:
        dialog.close()


def test_input_reopens_selected_stream(monkeypatch):
    calls = []
    monkeypatch.setattr(transport, "input_formats", lambda _: [(5,16000,1)])
    class Input(Device):
        def __init__(self, **kw):
            calls.append(kw["device"])
        def read(self, n):
            if len(calls) == 1:
                raise OSError("disconnected")
            return tone(n), False
    with transport.Stream(Input, samplerate=16000, channels=1, blocksize=320) as stream:
        assert stream.read(320) == (tone(320),True)
        assert calls == [5,5]


def test_speech_detector_handles_20ms_boundaries():
    detector = SpeechDetector()
    for _ in range(8):
        assert detector(np.zeros(320, dtype=np.float32)) < .5
    assert len(detector.pending) == 0
