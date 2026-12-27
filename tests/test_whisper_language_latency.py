"""Whispered speech, any-language replies and reply latency. No network, mic or API key."""
import asyncio
import threading
import time
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import numpy as np
import pytest
from scipy import signal

from src import compat, hybrid_voice as hv, speech_text as st, voice_fallback as vf
from src.audio_quality import Cleaner, rms
from src.config import AppSettings
from src.gemini_live import GeminiLiveManager
from src.language_engine import LanguageTracker, detect_language, edge_tts_voice, speech_culture
from src.roman_hindi import romanize
from src.voice_dsp import Interruption, SoftSpeech

RATE = 16000


def room(seconds, seed=1):
    return np.random.default_rng(seed).standard_normal(int(seconds * RATE)) * 20


def whispered(seconds=2.0, seed=2, loud=200):
    """Breath noise through moving mouth resonances, in syllables. No pitch."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(int(seconds / .3)):
        n = int(.24 * RATE)
        x = np.zeros(n)
        for f in ((900, 1500, 2600), (700, 1900, 2800), (800, 1200, 2400))[i % 3]:
            b, a = signal.iirpeak(f, 9, fs=RATE)
            x += signal.lfilter(b, a, rng.standard_normal(n))
        out += [x / np.sqrt(np.mean(x * x)) * loud * np.hanning(n) ** .3, np.zeros(int(.06 * RATE))]
    return np.concatenate(out)


def feed(x):
    soft = SoftSpeech()
    return [soft(b, rms(b)) for b in x[:len(x) // 320 * 320].reshape(-1, 320)]


def test_whisper_is_noticed_and_common_noise_is_not():
    speech = whispered()
    x = np.concatenate((room(1), speech + room(len(speech) / RATE, 3)))
    hits = feed(x)
    assert not any(hits[:50])
    assert any(hits[50:85]), "must confirm inside the 700 ms pre-roll"

    rng = np.random.default_rng(4)
    hiss = room(5)
    hiss[2 * RATE:] += rng.standard_normal(3 * RATE) * 300
    assert not any(feed(hiss))
    keys = room(6)
    for start in range(RATE, 5 * RATE, RATE // 6):
        keys[start:start + 640] += rng.standard_normal(640) * 2500 * np.exp(-np.arange(640) / 200)
    assert not any(feed(keys))
    assert not any(feed(room(4) + 400 * np.sin(2 * np.pi * 120 * np.arange(4 * RATE) / RATE)))


def test_cleaner_hears_whisper_when_silero_hears_nothing():
    c = Cleaner(AppSettings())
    c.apm = None
    c.detector = lambda x: 0.
    x = np.concatenate((room(1), whispered()))
    active = [c.process(b.astype("<i2").tobytes()) and c.active for b in x[:len(x)//320*320].reshape(-1, 320)]
    assert not any(active[:50]) and sum(active[50:]) > 60
    assert Cleaner(AppSettings(audio_mode="Noisy Room")).soft is None
    assert Cleaner(AppSettings(audio_mode="Low CPU")).soft is None


@pytest.mark.parametrize("headphones,expected", [(True, True), (False, False)])
def test_whisper_interrupts_only_without_speaker_echo(headphones, expected):
    gate = Interruption(headphones)
    c = NS(sensitivity=1, active=True, raw_level=400, detector=True, prob=0., whisper=True)
    assert any(gate.push(bytes(640), c) for _ in range(20)) is expected


@pytest.mark.parametrize("text,lang,voice,culture", [
    ("আজ আবহাওয়া কেমন?", "other", "bn-IN", "bn"), ("இன்று வானிலை எப்படி?", "other", "ta-IN", "ta"),
    ("آج موسم کیسا ہے", "other", "ur-IN", "ur"), ("ਅੱਜ ਮੌਸਮ ਕਿਵੇਂ ਹੈ", "other", "en-US-AvaMulti", "pa"),
    ("今日の天気は?", "other", "ja-JP", "ja"), ("ไทย", "other", "en-US-AvaMulti", ""),
    ("He is a mere child", "english", "en-IN", "en"), ("Can you call Kal Penn", "english", "en-IN", "en"),
    ("kal meeting", "hinglish", "hi-IN", "hi"), ("मुझे पानी चाहिए", "hindi", "hi-IN", "hi"),
    ("123?", "hinglish", "hi-IN", "hi"),
])
def test_language_and_voice(text, lang, voice, culture):
    assert detect_language(text) == lang
    assert edge_tts_voice(lang, text).startswith(voice)
    assert speech_culture(lang, text) == culture


def test_other_language_follows_the_turn_but_keeps_the_preference():
    t = LanguageTracker()
    t.observe("What time is it?")
    assert t.observe("இன்று வானிலை எப்படி?") == t.effective_language() == "other"
    assert t.preferred_language == "english"
    assert "same language" in st.turn_rule("other")
    assert "language of the latest user message" in st.turn_rule("english", auto=True)
    assert "same language" not in st.turn_rule("english")


def test_roman_spelling_drops_silent_vowels():
    assert romanize("आपका स्वागत है") == "aapka swagat hai"
    assert romanize("बैटरी कम है, संभावना ज़्यादा") == "battery kam hai, sambhavna zyada"
    assert romanize("करना थोड़ा समझना") == "karna thoda samajhna"


def test_flash_thinking_is_off_and_other_models_keep_defaults():
    assert compat.fast_thinking("gemini-2.5-flash") == {"thinking_budget": 0}
    assert compat.fast_thinking("gemini-3-flash-preview") == {"thinking_level": "MINIMAL"}
    for model in ("gemini-2.5-pro", "gemini-2.0-flash", "gemini-3.1-flash-live-preview", ""):
        assert compat.fast_thinking(model) is None
    from google.genai import types
    cfg = types.LiveConnectConfig(**compat.live_config(
        AppSettings(), model="gemini-2.5-flash-native-audio-preview-12-2025"))
    assert cfg.thinking_config.thinking_budget == 0
    assert "thinking_config" not in compat.live_config(AppSettings())


def test_model_that_refuses_the_thinking_switch_is_retried(monkeypatch):
    monkeypatch.setattr(compat, "_no_thinking_control", set())
    monkeypatch.setattr(compat, "candidates", lambda *_: ["gemini-2.5-flash"])
    seen = []
    def request(model):
        seen.append(compat.fast_thinking(model))
        if seen[-1]:
            raise ValueError("400 INVALID_ARGUMENT thinking is not supported")
        return "ok"
    assert compat.run_text(AppSettings(), request) == "ok"
    assert seen == [{"thinking_budget": 0}, None]


def test_slow_tool_does_not_block_the_mic_loop():
    tools = Mock()
    tools.execute.side_effect = lambda *_: time.sleep(.3) or {"ok": True}
    live = GeminiLiveManager(AppSettings(), tool_executor=tools)
    session = MagicMock()
    async def sent(**_): pass
    session.send_tool_response = sent
    async def run():
        ticks = 0
        task = asyncio.create_task(live._handle_tool_call(
            session, NS(function_calls=[NS(name="control_wifi", id="1", args={})])))
        while not task.done():
            await asyncio.sleep(.02)
            ticks += 1
        await task
        return ticks
    assert asyncio.run(run()) >= 5


def test_background_memory_request_is_not_sent_after_every_turn(tmp_path):
    from src.brain_db import BrainDB
    from src.memory_engine import MemoryEngine
    engine = MemoryEngine(BrainDB(tmp_path / "b.db"), AppSettings(api_key="x"), extract_every_n_turns=3)
    engine.schedule_background_extraction = Mock()
    for text in ("What time is it?", "Tell me a joke", "One more please"):
        engine.record_turn("user", text, trigger_extract=False)
        engine.extract_when_due()
    assert engine.schedule_background_extraction.call_count == 1


def test_next_sentence_is_fetched_while_the_first_plays(monkeypatch):
    fetched, order = [], []
    second = threading.Event()
    def synth(text, voice, stopped):
        fetched.append(text)
        if len(fetched) == 2:
            second.set()
        return iter(())
    monkeypatch.setattr(hv, "synthesize", synth)
    r = hv.Reply(vf.FallbackVoiceManager(AppSettings()), hv.RenderReference())
    r.worker.upload_rate = lambda: 500
    def edge(line, audio):
        if not order:
            assert second.wait(2), "second sentence waited for the first to finish"
        order.append(line)
    r.edge = edge
    r.publish("First one. Second one. ")
    r.lines.put(None)
    r.speak()
    assert order == ["First one.", "Second one."] and r.done.is_set()


def test_cancel_ends_speech_threads(monkeypatch):
    monkeypatch.setattr(hv, "synthesize", lambda *_: iter(()))
    r = hv.Reply(vf.FallbackVoiceManager(AppSettings()), hv.RenderReference())
    r.worker.upload_rate = lambda: 500
    speaker = threading.Thread(target=r.speak)
    speaker.start()
    r.cancel()
    speaker.join(2)
    assert not speaker.is_alive() and r.done.is_set()
