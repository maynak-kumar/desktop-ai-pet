"""Warnings and crashes are kept on disk without the API key."""
import logging
import sys
import threading

import pytest

from src import app_log

KEY = "AIzaSyA1234567890abcdefghijklmnopqrstu"


@pytest.fixture
def log(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "excepthook", lambda *_: None)
    monkeypatch.setattr(threading, "excepthook", lambda *_: None)
    root = logging.getLogger()
    before = list(root.handlers)
    path = app_log.start(tmp_path)
    yield path
    for handler in [h for h in root.handlers if h not in before]:
        root.removeHandler(handler)
        handler.close()


def test_warnings_are_kept_and_ordinary_messages_are_not(log):
    logging.getLogger("src.demo").warning("Mic disconnected")
    logging.getLogger("src.demo").info("Listening")
    text = log.read_text(encoding="utf-8")
    assert "WARNING src.demo: Mic disconnected" in text and "Listening" not in text


def test_api_key_is_removed_from_messages_and_tracebacks(log):
    try:
        raise RuntimeError(f"GET https://example.test/v1?key={KEY}&alt=sse failed")
    except RuntimeError:
        logging.getLogger("src.demo").exception("Request with %s failed", KEY)
    logging.getLogger("src.demo").warning("wss://example.test/live?key=AQ.other-format_1")
    text = log.read_text(encoding="utf-8")
    assert KEY not in text and "AQ.other" not in text
    assert text.count("[key removed]") >= 3 and "RuntimeError" in text


def test_crashes_on_any_thread_are_recorded(log):
    def broken():
        raise ValueError("worker problem")
    thread = threading.Thread(target=broken, name="Worker")
    thread.start()
    thread.join()
    try:
        raise KeyError("main problem")
    except KeyError:
        sys.excepthook(*sys.exc_info())
    text = log.read_text(encoding="utf-8")
    assert "Unhandled error in Worker" in text and "worker problem" in text and "main problem" in text


def test_a_blocked_folder_does_not_stop_the_app(tmp_path):
    (tmp_path / "logs").write_text("a file, not a folder")
    assert app_log.start(tmp_path) is None
