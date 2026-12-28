"""Gemini 3 needs its own reply back, thought signature included, with each tool result."""
import threading
from types import SimpleNamespace as NS

import pytest

from src import compat
from src.config import AppSettings
from src.gemini_live import GeminiTextClient

types = pytest.importorskip("google.genai").types


def chat(monkeypatch, tools, replies):
    sent, finished, result = [], threading.Event(), []

    class Client:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        @property
        def models(self):
            return self

        def generate_content_stream(self, model, contents, config):
            sent.append(list(contents))
            yield from replies[len(sent) - 1]

    def finish(text):
        result.append(text)
        finished.set()
    monkeypatch.setattr(compat, "client_for", lambda *a, **k: Client())
    monkeypatch.setattr(compat, "candidates", lambda *a: ["gemini-3-flash-preview"])
    GeminiTextClient(AppSettings(api_key="k"), tool_executor=tools).stream_reply(
        "what time is it", None, lambda _chunk: None, finish, finish)
    assert finished.wait(10)
    return result[0], sent


def chunk(*parts):
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=list(parts)))])


@pytest.fixture
def tools():
    return NS(build_flash_tools=lambda: [], execute=lambda name, args: {"ok": True, "time": "5 pm"})


def test_signature_and_call_id_are_returned_with_the_tool_result(monkeypatch, tools):
    call = types.Part(function_call=types.FunctionCall(id="c1", name="get_current_time", args={}),
                      thought_signature=b"signed")
    reply, sent = chat(monkeypatch, tools, [[chunk(call)], [chunk(types.Part(text="5 pm"))]])
    assert reply == "5 pm"
    model_turn, tool_turn = sent[1][-2:]
    assert model_turn.role == "model" and model_turn.parts == [call]
    answer = tool_turn.parts[0].function_response
    assert (answer.id, answer.name, answer.response["time"]) == ("c1", "get_current_time", "5 pm")


def test_parts_from_several_chunks_keep_their_order(monkeypatch, tools):
    parts = [types.Part(text="Checking. "),
             types.Part(function_call=types.FunctionCall(name="get_current_time", args={}), thought_signature=b"s1"),
             types.Part(function_call=types.FunctionCall(name="list_reminders", args={}))]
    _reply, sent = chat(monkeypatch, tools, [[chunk(p) for p in parts], [chunk(types.Part(text="Done"))]])
    assert sent[1][-2].parts == parts
    assert [p.function_response.name for p in sent[1][-1].parts] == ["get_current_time", "list_reminders"]


def test_a_reply_without_raw_parts_still_works(monkeypatch, tools):
    call = NS(text=None, function_calls=[types.FunctionCall(name="get_current_time", args={})])
    reply, sent = chat(monkeypatch, tools, [[call], [NS(text="Done", function_calls=None)]])
    assert reply == "Done" and sent[1][-2].parts[0].function_call.name == "get_current_time"
