"""Voice carries on when Google closes a long connection."""
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest

from src import audio_quality, compat
from src import gemini_live as live
from src.config import AppSettings


def test_long_sessions_ask_google_to_compress_old_context():
    config = compat.live_config(AppSettings())
    assert config["context_window_compression"] == {"sliding_window": {}}
    genai = pytest.importorskip("google.genai")
    genai.types.LiveConnectConfig(**config)


@pytest.mark.parametrize("value, seconds", [("50s", 50), ("9.5s", 9.5), (None, 0), ("soon", 0), ("-3s", 0)])
def test_time_left_is_read(value, seconds):
    assert live._seconds_left(value) == seconds


class SilentStream:
    def __init__(self, *_args, **_kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def write(self, _data):
        pass


def run_session(monkeypatch, receive, stop_after=None):
    async def send(**_kwargs):
        pass
    session = MagicMock(receive=receive, send_realtime_input=send)
    client = MagicMock()
    client.aio.__aenter__.return_value = client.aio
    client.aio.live.connect.return_value.__aenter__.return_value = session
    client.aio.live.connect.return_value.__aexit__.return_value = False
    client.aio.__aexit__.return_value = False
    monkeypatch.setattr(compat, "client_for", lambda _key: client)
    monkeypatch.setattr(live, "Stream", SilentStream)
    monkeypatch.setattr(audio_quality, "Cleaner", lambda *a: NS(
        echo=None, active=False, apm=True, detector=True, prob=0., raw_level=0., sensitivity=1., process=lambda b: b))
    manager = live.GeminiLiveManager(AppSettings(api_key="test"))
    asyncio.run(asyncio.wait_for(manager._live_session_main("fake-model"), 8))


def test_connection_is_swapped_after_the_reply_is_finished(monkeypatch):
    finished = []

    async def receive():
        yield NS(server_content=NS(input_transcription=NS(text="Tell me a story")))
        yield NS(go_away=NS(time_left="30s"))
        await asyncio.sleep(.4)
        finished.append(True)
        yield NS(server_content=NS(turn_complete=True))
        await asyncio.sleep(20)
    with pytest.raises(live.SessionRenewal):
        run_session(monkeypatch, receive)
    assert finished


def test_connection_is_swapped_in_time_even_during_a_long_reply(monkeypatch):
    async def receive():
        yield NS(server_content=NS(input_transcription=NS(text="Tell me a story")))
        yield NS(go_away=NS(time_left="2.3s"))
        await asyncio.sleep(20)
    with pytest.raises(live.SessionRenewal):
        run_session(monkeypatch, receive)


def reconnecting_manager(monkeypatch, outcomes, minutes_connected):
    """Run the reconnect loop. Each outcome is an error, or None for a normal end."""
    manager = live.GeminiLiveManager(AppSettings(api_key="test"))
    clock, seen, errors = [1000.0], [], []

    async def session(model):
        seen.append(manager._resumption_handle)
        manager._resumption_handle = f"handle-{len(seen)}"
        clock[0] += minutes_connected * 60
        outcome = outcomes[len(seen) - 1]
        if outcome is not None:
            raise outcome
    monkeypatch.setattr(manager, "_live_session_main", session)
    monkeypatch.setattr(manager, "_models_for_session", lambda: ["fake-model"])
    monkeypatch.setattr(manager._stop_event, "wait", lambda _seconds: False)
    monkeypatch.setattr(live, "time", NS(monotonic=lambda: clock[0], time=lambda: clock[0], sleep=lambda _s: None))
    manager.error_occurred.connect(errors.append)
    manager._run_async_thread()
    return seen, errors


def test_many_renewals_keep_the_conversation(monkeypatch):
    seen, errors = reconnecting_manager(monkeypatch, [live.SessionRenewal("limit")] * 5 + [None], 10)
    assert seen == [None] + [f"handle-{n}" for n in range(1, 6)]
    assert not errors


def test_each_separate_network_drop_gets_its_own_retry(monkeypatch):
    seen, errors = reconnecting_manager(monkeypatch, [ConnectionError("network down")] * 3 + [None], 10)
    assert len(seen) == 4 and not errors


def test_a_connection_that_fails_at_once_is_not_retried_forever(monkeypatch):
    for problem in (live.SessionRenewal("unavailable"), ConnectionError("network down")):
        seen, errors = reconnecting_manager(monkeypatch, [problem] * 50, 0)
        assert len(seen) == 2 and errors
