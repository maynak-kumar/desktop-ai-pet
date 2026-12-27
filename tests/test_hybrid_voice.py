import asyncio
from types import SimpleNamespace as NS
import threading
import time
import io
from unittest.mock import MagicMock
import pytest
pytest.skip("Legacy hybrid/fallback voice backend removed in v4.0.0", allow_module_level=True)
import av
from src import audio_quality as aq, hybrid_voice as hv, voice_fallback as vf
from src.config import AppSettings


def mp3(seconds=2, speed=256):
    return vf.voice_upload(vf.pcm16_to_wav_bytes(b"\x00\x10"*16000*seconds),speed)[0]


@pytest.mark.parametrize("rate,kbps", [(128,16),(256,24),(450,32)])
def test_adaptive_codec(rate,kbps):
    data = mp3(speed=rate)
    with av.open(io.BytesIO(data)) as audio:
        assert audio.streams.audio[0].bit_rate == kbps*1000
        assert sum(f.samples for f in audio.decode(audio=0)) == 32000


def test_incremental_audio_before_final_packet():
    data=mp3()
    data=data[data.index(b"\xff\xf3"):]
    out=[]
    d=hv.decode_mp3(out.append)
    next(d)
    for i in range(0,len(data),187):
        d.send(data[i:i+187])
        if i>=len(data)//2:
            assert out
    with pytest.raises(StopIteration):
        d.send(None)
    assert sum(map(len,out))>=96000


def test_gemini_streams_first_line_and_text_only(monkeypatch):
    from google.genai import types
    m=vf.FallbackVoiceManager(AppSettings(api_key="dummy"))
    r=hv.Reply(m,hv.RenderReference())
    r.worker.transcript="mera sawal"
    api=MagicMock()
    api.__enter__.return_value=api
    monkeypatch.setattr(vf.compat,"client_for",lambda *_:api)
    monkeypatch.setattr(vf.compat,"candidates",lambda *_:["test"])
    def events(**kw):
        parts=kw["contents"][0].parts
        assert "mera sawal" in parts[0].text and all(not p.inline_data for p in parts)
        for text in ["Pehli", " line.", " Next."]:
            yield NS(candidates=[NS(content=types.Content(parts=[types.Part(text=text)]))])
            if text==" line.":
                assert r.lines.get_nowait()=="Pehli line."
    api.models.generate_content_stream.side_effect=events
    assert r.worker._ask_gemini_flash_audio(b"test",None,"")=="Pehli line. Next."


@pytest.mark.parametrize("phase",["thinking","speaking"])
def test_single_input_interrupts_then_reuses_first_word(monkeypatch,phase):
    callback=[]
    closed=[]
    class Mic:
        latency_ms=10
        def __init__(self,*args,**opts):
            callback.append(opts["callback"])
        def __enter__(self): return self
        def __exit__(self,*args): closed.append(True)
    class Detector:
        apm=detector=True
        sensitivity=1
        def __init__(self,*args): pass
        def process(self,b):
            self.active=any(b)
            self.raw_level=1200 if self.active else 0
            self.prob=.98 if self.active else 0.
            return b
    requests=[]
    started=threading.Event()
    cancelled=threading.Event()
    end=threading.Event()
    def generate(self,pcm,*args):
        requests.append(pcm)
        if len(requests)==1:
            self.owner._speaking=phase=="speaking"
            started.set()
            self.worker._stop_event.wait(4)
            if self.stopped():
                cancelled.set()
        else:
            self.answer="new reply"
            self.done.set()
            end.set()
    monkeypatch.setattr(vf,"Stream",Mic)
    monkeypatch.setattr(aq,"Cleaner",Detector)
    monkeypatch.setattr(hv.Reply,"generate",generate)
    monkeypatch.setattr(vf,"normalize_pcm16",lambda data,**kw:data)
    m=vf.FallbackVoiceManager(AppSettings(api_key="dummy",voice_one_turn=True))
    m.start_turn()
    try:
        for _ in range(500):
            if callback: break
            time.sleep(.005)
        for marker,event in [(1,started),(2,end)]:
            for i in range(40):
                callback[0](bytes([marker if i<10 else 0])*640)
                time.sleep(.003)
            assert event.wait(2)
        assert cancelled.wait(1)
        m._thread.join(2)
        assert not m.is_active()
        assert len(callback)==len(closed)==1
        assert requests[1].count(bytes([2])*640)==10
    finally:
        m.stop(wait=True)


def test_cancel_invalidates_queued_audio():
    r=hv.Reply(vf.FallbackVoiceManager(AppSettings()),hv.RenderReference())
    out=r.output=MagicMock()
    r.cancel()
    out.abort.assert_called_once()
    with pytest.raises(InterruptedError):
        r.publish("stale text.")


def test_edge_stream_plays_before_last_chunk(monkeypatch):
    import edge_tts
    data=mp3()
    data=data[data.index(b"\xff\xf3"):]
    writes=[]
    class Output:
        latency_ms=5
        def __init__(self,*a,**kw): pass
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def write(self,data): writes.append(data)
    class Edge:
        def __init__(self,*a,**kw): pass
        async def stream(self):
            yield dict(type="audio",data=data[:len(data)//2])
            for _ in range(200):  # synthesis runs beside playback
                if writes: break
                await asyncio.sleep(.01)
            assert writes
            yield dict(type="audio",data=data[len(data)//2:])
    monkeypatch.setattr(vf,"Stream",Output)
    monkeypatch.setattr(edge_tts,"Communicate",Edge)
    r=hv.Reply(vf.FallbackVoiceManager(AppSettings()),hv.RenderReference())
    r.edge("Hello there.")
    assert r.played and len(writes)>60 and r.echo.frames


def test_no_replay_after_partial_reply(monkeypatch):
    from google.genai import types
    r=hv.Reply(vf.FallbackVoiceManager(AppSettings(api_key="dummy")),hv.RenderReference())
    api=MagicMock()
    api.__enter__.return_value=api
    monkeypatch.setattr(vf.compat,"client_for",lambda *_:api)
    monkeypatch.setattr(vf.compat,"candidates",lambda *_:["a","b"])
    def chunks(**kw):
        yield NS(candidates=[NS(content=types.Content(parts=[types.Part(text="Hello.")]))])
        raise ConnectionError("network")
    api.models.generate_content_stream.side_effect=chunks
    with pytest.raises(ConnectionError):
        r.worker._ask_gemini_flash_audio(vf.pcm16_to_wav_bytes(bytes(32000)),None,"")
    assert api.models.generate_content_stream.call_count==1
