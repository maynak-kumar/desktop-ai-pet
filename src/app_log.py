"""Keep recent warnings and crashes in logs/pet.log. The file stays on this PC."""
import logging
import re
import sys
import threading
from logging.handlers import RotatingFileHandler

from src.config import get_settings_path

_KEYS = re.compile(r"AIza[\w-]{10,}|(?<=key=)[^&\s'\"]+|(?<=key': ')[^']+", re.I)


class _Redacted(logging.Formatter):
    """Requests carry the API key, and error messages can repeat it."""

    def format(self, record):
        return _KEYS.sub("[key removed]", super().format(record))


def start(folder=None):
    """Return the log path, or None when the folder cannot be written."""
    path = get_settings_path(folder).parent / "logs" / "pet.log"
    try:
        path.parent.mkdir(exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=512_000, backupCount=1, encoding="utf-8", delay=True)
    except OSError:
        return None
    handler.setLevel(logging.WARNING)
    handler.setFormatter(_Redacted("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.getLogger().addHandler(handler)

    crash = logging.getLogger("crash")
    show, show_thread = sys.excepthook, threading.excepthook

    def on_crash(kind, value, trace):
        if not issubclass(kind, KeyboardInterrupt):
            crash.critical("Unhandled error", exc_info=(kind, value, trace))
        show(kind, value, trace)

    def on_thread_crash(args):
        if args.exc_type is not SystemExit:
            crash.critical("Unhandled error in %s", getattr(args.thread, "name", "a thread"),
                           exc_info=(args.exc_type, args.exc_value, args.exc_traceback))
        show_thread(args)

    sys.excepthook, threading.excepthook = on_crash, on_thread_crash
    return path
