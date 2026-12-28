"""Only a real introduction may change the user's saved name."""
import pytest

from src.memory_engine import extract_deterministic_facts


@pytest.mark.parametrize("text, name", [
    ("call me Aman", "Aman"),
    ("Please call me Aman from now on", "Aman"),
    ("call me Aman later", "Aman"),
    ("mera naam Aman hai", "Aman"),
    ("My name is Priya Sharma.", "Priya Sharma"),
    ("my name is An", "An"),
    ("mera naam अमन hai", "अमन"),
    ("call me later, my name is Aman", "Aman"),
])
def test_introductions_are_saved(text, name):
    assert extract_deterministic_facts(text).get("name") == name


@pytest.mark.parametrize("text", [
    "call me later",
    "please call me back tomorrow",
    "call me when the food is ready",
    "Call me at five",
    "call me a taxi",
    "don't call me Raj",
    "do not call me Raj",
    "my name is not important",
    "mera naam kya hai",
    "mera naam mat lo",
    "mera naam Raj nahi hai",
])
def test_other_sentences_do_not_change_the_name(text):
    assert "name" not in extract_deterministic_facts(text)
