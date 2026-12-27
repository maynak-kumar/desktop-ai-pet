import io
from pathlib import Path
import sys
import subprocess
from unittest.mock import MagicMock
from types import SimpleNamespace

import av
import pytest
pytest.skip("Legacy fallback voice backend removed in v4.0.0", allow_module_level=True)

from src import voice_fallback as voice
from src.config import AppSettings


def test_light_import_from_unrelated_directory(tmp_path):
    launcher = Path(voice.__file__).resolve().parents[1] / "start_pet.py"
    code = """import runpy,sys
sys.path.insert(0,sys.argv[1])
import src.main
assert 'scipy.signal' not in sys.modules
src.main.main=lambda: 0
runpy.run_path(sys.argv[2],run_name='__main__')
"""
    subprocess.run([sys.executable,"-c",code,str(launcher.parent),str(launcher)],
                   cwd=tmp_path,check=True,timeout=45)


@pytest.mark.parametrize("low", [True,False])
def test_low_data_api_payload(monkeypatch,low):
    s=AppSettings(api_key="dummy",prefer_fallback_voice=low)
    client=MagicMock()
    client.__enter__.return_value=client
    asr=client.models.generate_content_stream
    asr.return_value=iter([SimpleNamespace(text="Hello")])
    submit=client.models.generate_content
    submit.return_value.function_calls=[]
    submit.return_value.text="OK"
    monkeypatch.setattr(voice.compat,"client_for",lambda _:client)
    monkeypatch.setattr(voice.compat,"candidates",lambda *_:["mock"])
    raw=b"\x01\x01"*48000
    wav=voice.pcm16_to_wav_bytes(raw)
    assert voice.FallbackVoiceManager(s)._ask_gemini_flash_audio(wav,None,"")=="OK"
    assert submit.call_args.kwargs["contents"][0].parts[0].text=="Hello"
    part=asr.call_args.kwargs["contents"][0].parts[0].inline_data
    if low:
        assert part.mime_type=="audio/mp3" and len(part.data)<len(wav)/5
        with av.open(io.BytesIO(part.data)) as audio:
            assert sum(f.samples for f in audio.decode(audio=0))==48000
    else:
        assert part.mime_type=="audio/wav" and part.data==wav


def test_encoder_failure_retains_audio(monkeypatch):
    def unavailable(*args,**kwargs):
        raise RuntimeError()
    monkeypatch.setattr(av,"open",unavailable)
    wav=voice.pcm16_to_wav_bytes(bytes(32000))
    assert voice.voice_upload(wav)==(wav,"audio/wav")
