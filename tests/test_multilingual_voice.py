"""No API keys or mic. Exercise real transcript routing and the Qt chat."""
import asyncio
import threading
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock
import pytest

import pytest
pytest.skip("Legacy fallback/hybrid multilingual voice tests removed in v4.0.0", allow_module_level=True)
from src import main, speech_text as st, voice_fallback as vf
from src import hybrid_voice, audio_quality, gemini_live
from src.chat_popup import _MessageBubble
from src.config import AppSettings
from src.language_engine import detect_language, LanguageTracker


@pytest.fixture
def pet(monkeypatch):
    monkeypatch.setattr(main,"load_settings",lambda: AppSettings(api_key="dummy"))
    monkeypatch.setattr(main,"save_settings",lambda *_: None)
    app=main.QApplication.instance() or main.QApplication([])
    owner=main.DesktopPetApp(app)
    yield owner
    owner.shutdown()
    app.processEvents()


def history(pet):
    layout=pet._chat._msg_layout
    bubbles=[layout.itemAt(i).widget().findChild(_MessageBubble)
             for i in range(1,layout.count()-1)]
    return [(b._role,b._raw_text) for b in bubbles]


@pytest.mark.parametrize("text,lang",[
    ("आज मौसम कैसा है?", "hindi"), ("मेरा नाम Rahul है।","hindi"),
    ("मेरा internet slow है","hinglish"), ("हेलो, meeting कब है?", "hinglish"),
    ("Mujhe email bhej do","hinglish"), ("मुझे कल मीटिंग के लिए याद दिलाना।","hinglish"),
    ("Hello, what time is it?", "english"), ("Show the main menu", "english"),
    ("I like this band","english"), ("Set a timer for 10 minutes","english"),
    ("WiFi band kar do","hinglish"), ("esme check kro kya problem hai","hinglish"),
])
def test_mirror(text,lang):
    assert detect_language(text)==lang


def test_reply_rule_changes_on_each_turn():
    t=LanguageTracker()
    for text,lang in [("अब कितने बजे हैं?","hindi"),("What time is it?","english"),
                      ("Mera mic check karo","hinglish"),("Reply in Hindi","hindi"),
                      ("अंग्रेजी में बोलो","english"), ("मेरा नाम क्या है?","hindi")]:
        assert t.observe(text)==lang
        assert t.effective_language()==lang
    assert st.reply_language("मुझे समझाओ","English")=="english"
    assert st.display("मुझे समझाओ")=="मुझे समझाओ"
    assert st.display("मेरा internet slow है")=="mera internet slow hai"


def test_live_one_message_for_revisions_and_interleaving(pet):
    for text in ["आज ", "आज का ", "मौ", "सम "]:
        pet.live.user_transcript.emit(text)
    assert history(pet)==[("user","आज का मौसम")]
    pet.live.assistant_transcript.emit("धूप ")
    pet.live.user_transcript.emit("कैसा है?")
    pet.live.assistant_transcript.emit("है।")
    pet.live.turn_finished.emit()
    pet.live.assistant_transcript.emit("It is sunny.")
    pet.live.user_transcript.emit("What is the weather?")
    pet.live.turn_finished.emit()
    pet.live.user_transcript.emit("Mera internet ")
    pet.live.user_transcript.emit("slow hai")
    pet.live.assistant_transcript.emit("ठीक है।")
    pet.live.turn_finished.emit()
    assert history(pet)==[("user","आज का मौसम कैसा है?"),("assistant","धूप है।"),
        ("user","What is the weather?"),("assistant","It is sunny."),
        ("user","Mera internet slow hai"),("assistant","theek hai.")]


def test_clear_during_voice(pet):
    pet.live.user_transcript.emit("Old question")
    pet._chat._on_clear_clicked()
    pet.live.user_transcript.emit("Use <tag> and * literally")
    pet.live.turn_finished.emit()
    assert history(pet)==[("user","Use <tag> and * literally")]


def test_actual_live_interrupt_moves_new_question_to_new_bubble(monkeypatch,pet):
    class Stream:
        def __init__(self,*a,**kwargs): pass
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def abort(self): pass
    monkeypatch.setattr(gemini_live,"Stream",Stream)
    monkeypatch.setattr(audio_quality,"Cleaner",lambda *_:NS(apm=True, detector=True,active=False))
    api=MagicMock()
    session=MagicMock()
    api.aio.__aenter__.return_value=api.aio
    api.aio.live.connect.return_value.__aenter__.return_value=session
    monkeypatch.setattr(vf.compat,"client_for",lambda _:api)
    async def receive():
        for item in [NS(input_transcription=NS(text="कितने ")),
                     NS(input_transcription=NS(text="बजे हैं?")),
                     NS(output_transcription=NS(text="अभी")),
                     NS(interrupted=True,input_transcription=NS(text="Stop")),
                     NS(input_transcription=NS(text=" now.")),
                     NS(output_transcription=NS(text="OK."),turn_complete=True)]:
            yield NS(server_content=item)
        pet.live.stop_session()
    session.receive=receive
    async def run():
        await asyncio.wait_for(pet.live._live_session_main("gemini-test"),3)
    asyncio.run(run())
    assert history(pet)==[("user","कितने बजे हैं?"),("assistant","अभी"),
                          ("user","Stop now."),("assistant","OK.")]
    assert not pet.live._live_user_buf


@pytest.mark.parametrize("parts,lang,expected,reply",[
    (["आज का ","मौसम?"],"hindi","आज का मौसम?","धूप है।"),
    (["What is ","my name?"],"english","What is my name?","I don't know."),
    (["मेरा ","internet slow है"],"hinglish","mera internet slow hai","WiFi check karo."),
])
def test_low_data_real_stream_route(monkeypatch,pet,parts,lang,expected,reply):
    from google.genai import types
    client=MagicMock()
    client.__enter__.return_value=client
    monkeypatch.setattr(vf.compat,"client_for",lambda *_:client)
    monkeypatch.setattr(vf.compat,"candidates",lambda *_:["mock"])
    r=hybrid_voice.Reply(pet.fallback,hybrid_voice.RenderReference())
    calls=[]
    def stream(**kw):
        calls.append(kw)
        if len(calls)==1:
            assert kw["contents"][0].parts[0].inline_data.mime_type=="audio/mp3"
            assert not kw["config"].tools
            for piece in parts:
                yield NS(text=piece)
                assert len(history(pet))==1
                assert r.lines.empty()
        else:
            assert kw["contents"][0].parts[0].text==expected
            assert all(p.inline_data is None for p in kw["contents"][0].parts)
            assert st.turn_rule(lang, auto=True) in kw["config"].system_instruction
            yield NS(candidates=[NS(content=types.Content(parts=[types.Part(text=reply)]))])
    client.models.generate_content_stream.side_effect=stream
    answer=r.worker._ask_gemini_flash_audio(vf.pcm16_to_wav_bytes(bytes(32000)),None,"")
    pet.fallback.assistant_reply.emit(answer)
    assert r.worker.reply_lang==lang
    assert history(pet)==[("user",expected),("assistant",reply)]
    assert len(calls)==2
    assert r.lines.get_nowait()==reply


def test_local_text_skips_cloud_asr_uses_one_turn_id(monkeypatch,pet):
    client=MagicMock()
    client.__enter__.return_value=client
    monkeypatch.setattr(vf.compat,"client_for",lambda *_:client)
    monkeypatch.setattr(vf.compat,"candidates",lambda *_:["mock"])
    client.models.generate_content.return_value=NS(text="Yes.",function_calls=[])
    for token in ("turn1","turn2"):
        pet.fallback.user_transcript.emit(token,"Please")
        pet.fallback.transcript_id=token
        pet.fallback.transcript="Please repeat."
        pet.fallback._ask_gemini_flash_audio(b"sample",None,"")
        assert pet.fallback.transcript==""
    client.models.generate_content_stream.assert_not_called()
    assert history(pet)==[("user","Please repeat.")]*2


def test_low_data_cancellation_does_not_run_tools_or_speak(monkeypatch):
    m=vf.FallbackVoiceManager(AppSettings(api_key="dummy"))
    client=MagicMock()
    client.__enter__.return_value=client
    monkeypatch.setattr(vf.compat,"client_for",lambda *_:client)
    monkeypatch.setattr(vf.compat,"candidates",lambda *_:["mock"])
    def stream(**kwargs):
        yield NS(text="पहला")
        m.stop()
        yield NS(text=" दूसरा")
    client.models.generate_content_stream.side_effect=stream
    m.transcript_sink=Mock()
    with pytest.raises(InterruptedError):
        m._ask_gemini_flash_audio(vf.pcm16_to_wav_bytes(bytes(32000)),None,"")
    assert m.transcript_sink.call_count==1
    client.models.generate_content.assert_not_called()


def test_truncated_asr_never_routes_a_partial_command(monkeypatch):
    m=vf.FallbackVoiceManager(AppSettings(api_key="dummy"))
    client=MagicMock()
    client.__enter__.return_value=client
    monkeypatch.setattr(vf.compat,"client_for",lambda *_:client)
    monkeypatch.setattr(vf.compat,"candidates",lambda *_:["mock"])
    client.models.generate_content_stream.return_value=[
        NS(text="Turn off",candidates=[NS(finish_reason="MAX_TOKENS")])]
    with pytest.raises(ValueError,match="unclear"):
        m._ask_gemini_flash_audio(vf.pcm16_to_wav_bytes(bytes(32000)),None,"")
    client.models.generate_content.assert_not_called()


def test_low_data_switches_languages_in_one_session(monkeypatch,pet):
    client=MagicMock()
    client.__enter__.return_value=client
    monkeypatch.setattr(vf.compat,"client_for",lambda *_:client)
    monkeypatch.setattr(vf.compat,"candidates",lambda *_:["mock"])
    m=pet.fallback
    for text,expected,voice in [("आज क्या दिन है?","hindi","hi-IN"),
                                ("What day is it?","english","en-IN"),
                                ("Aaj kya day hai?","hinglish","hi-IN")]:
        client.models.generate_content_stream.return_value=[NS(text=text)]
        client.models.generate_content.return_value=NS(text="OK",function_calls=[])
        m._ask_gemini_flash_audio(vf.pcm16_to_wav_bytes(bytes(32000)),None,"")
        assert m.reply_lang==expected
        assert vf._pick_edge_voice("Auto",m.reply_lang).startswith(voice)
    assert len(history(pet))==3




def test_keep_deliberate_repetitions_and_split_words():
    assert st.joined(["no ", "no ", "no!"]) == "no no no!"
    assert st.joined(["inter","net", " is ", "slow"]) == "internet is slow"
    assert st.joined(["आज", "आज का", "आज का मौसम"]) == "आज का मौसम"
    assert st.display("कृपया internet check करो।") == "kripya internet check karo."
