"""Optional, device-only Whisper recognition with bounded, replaceable previews."""
import logging
import re
import threading
from uuid import uuid4

from src import speech_text

log = logging.getLogger(__name__)
_model = None
_lock = threading.Lock()
_jobs = threading.BoundedSemaphore(1)
_REVISIONS = {"base": "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66",
              "small": "536b0662742c02347bc0e980a01041f333bce120"}


def model_directory():
    from src.config import get_base_dir
    root = get_base_dir() / "local-whisper"
    selected = root / "active.txt"
    if selected.is_file():
        size = selected.read_text(encoding="utf-8").strip()
        if size in _REVISIONS:
            root = root / size
    return root if (root / "model.bin").is_file() else None


def install(size="auto"):
    import psutil
    from huggingface_hub import snapshot_download
    from faster_whisper import WhisperModel
    from src.config import get_base_dir
    if size == "auto":
        size = ("small" if psutil.virtual_memory().total >= 12*1024**3
                and (psutil.cpu_count(logical=False) or 0) >= 6 else "base")
    root = get_base_dir() / "local-whisper"
    model = root / size
    print("Installing multilingual Whisper", size)
    snapshot_download("Systran/faster-whisper-" + size, revision=_REVISIONS[size],
                      allow_patterns=["config.json","model.bin","tokenizer.json","vocabulary.txt","README.md"],
                      local_dir=str(model))
    load(WhisperModel, model)
    (root / "active.txt").write_text(size, encoding="utf-8")


def load(factory, directory):
    return factory(str(directory), device="cpu", compute_type="int8",
                   cpu_threads=3, local_files_only=True)


def recognize(model, pcm):
    import numpy as np
    segments, info = model.transcribe(np.frombuffer(pcm, "<i2").astype("float32")/32768,
                                      task="transcribe", beam_size=1, temperature=0.0,
                                      condition_on_previous_text=False)
    # Reject unsupported or uncertain results as a whole. Never silently drop
    # a low-confidence phrase (especially a negation, time or name).
    if info.language not in ("hi","en") or info.language_probability < .90:
        return ""
    words = []
    for segment in segments:
        if segment.avg_logprob < -.75 or segment.no_speech_prob > .55:
            return ""
        words.append(segment.text.strip())
    text = " ".join(words).strip()
    if not text or re.search(r"[^\W\d_a-zA-Zऀ-ॿ]", text):
        return ""
    if info.language == "hi" and not re.search("[ऀ-ॿ]", text):
        return ""
    return speech_text.display(text)


def local_text(pcm):
    """Try the installed model, without blocking the mic on a busy recognizer."""
    global _model
    if not _lock.acquire(False):
        return ""
    try:
        if _model is None:
            directory = model_directory()
            if directory is None:
                return ""
            from faster_whisper import WhisperModel
            _model = load(WhisperModel, directory)
        return recognize(_model, pcm) if pcm else ""
    except Exception:
        log.warning("Local speech recognition unavailable. Using Gemini transcription.")
        return ""
    finally:
        _lock.release()


class Preview:
    """Only a final transcript may enter memory or trigger a model/tool call."""
    def __init__(self, owner):
        self.turn = uuid4().hex
        self.owner = owner
        self.closed = threading.Event()
        self.lock = threading.Lock()

    def sample(self, blocks):
        if (_model is None or len(blocks) % 100 or self.closed.is_set()
                or self.owner.upload_rate() >= 300 or not _jobs.acquire(False)):
            return
        pcm = b"".join(blocks)
        def work():
            try:
                text = local_text(pcm)
                with self.lock:
                    if text and not self.closed.is_set() and not self.owner._stop_event.is_set():
                        self.owner.transcript_sink(self.turn, text)
            finally:
                _jobs.release()
        try:
            threading.Thread(target=work, name="VoicePreview", daemon=True).start()
        except RuntimeError:
            _jobs.release()

    def finish(self):
        with self.lock:
            self.closed.set()
        return self.turn


def final_text(pcm, stopped, budget=2.0):
    """Keep a slow CPU from holding up a complete turn for several seconds."""
    if _model is None:
        try:
            if not model_directory():
                return ""
        except (OSError, UnicodeError):
            return ""
    if stopped() or not _jobs.acquire(False):
        return ""
    completed = threading.Event()
    result = []
    def work():
        try:
            result.append(local_text(pcm))
        finally:
            _jobs.release()
            completed.set()
    try:
        threading.Thread(target=work, name="FinalWhisper", daemon=True).start()
    except RuntimeError:
        _jobs.release()
        return ""
    if not completed.wait(budget) or stopped():
        return ""
    return result[0] if result else ""
