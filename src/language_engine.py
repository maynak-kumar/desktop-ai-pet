"""Real-time Hindi / Hinglish / English language detection, mirroring, and persistent preference tracking."""

from __future__ import annotations

import collections
import re
from typing import Deque, Optional

from src.brain_db import BrainDB
from src.roman_hindi import WORDS as ROMAN_HINDI_WORDS

LANG_HINDI = "hindi"
LANG_HINGLISH = "hinglish"
LANG_ENGLISH = "english"
SUPPORTED_LANGUAGES = (LANG_HINDI, LANG_HINGLISH, LANG_ENGLISH)

# High-signal Roman Hindi / Hinglish words (deliberately excluding ambiguous English words like 'me', 'he', 'do', 'to', 'in', 'no')
_STRONG_HINGLISH_WORDS = {
    "hai", "hain", "nahi", "nhi", "kya", "kaise", "kaisa", "kaisi", "kab", "kahan", "kaha",
    "kyun", "kyu", "kyuki", "kyunki", "mujhe", "mujko", "mujhko", "mera", "meri", "mere",
    "tum", "tumhara", "tumhari", "tumhe", "aap", "aapka", "aapki", "aapko", "hum", "ham",
    "hamko", "humko", "hamara", "humara", "karo", "kro", "karna", "krna", "karke", "krke",
    "krka", "kar", "kiya", "kea", "bolo", "bolna", "bola", "batao", "bata", "batana",
    "samjhao", "samjha", "samajh", "samaj", "samjaya", "yaad", "yad", "dilana", "dila",
    "baje", "bje", "kal", "aaj", "parso", "subah", "shaam", "sham", "raat", "abhi", "baad",
    "pehle", "pahle", "bhai", "yaar", "dost", "theek", "thik", "haan", "achha", "accha",
    "achcha", "matlab", "matla", "hisaab", "hesab", "hamesha", "hamaja", "agar", "lekin",
    "phir", "fir", "bina", "khud", "wala", "wali", "wale", "kitna", "kitne", "chahiye",
    "hoga", "hogi", "honge", "gaya", "gayi", "gaye", "paya", "saka", "sakte", "sakta",
    "sakti", "esme", "isme", "usme", "apna", "apni", "apne", "awaz", "awaaz", "raha",
    "rahi", "rahe", "rha", "rhi", "hoon", "tha", "thi", "mein", "bhi", "kuch", "sab",
    "yeh", "woh", "kaise", "saade", "paune", "sava", "aadha", "dedh", "dhai", "ghanta",
    "ghante", "rakho", "rakhna", "rahaka", "chalu", "band", "kholo", "bhej", "bhejna",
    "namaste", "shukriya", "dhanyawad", "zaroor", "bilkul", "sirf", "bahut", "bohot",
    "thoda", "zyada", "jyada", "waqt", "samay", "kaam", "paisa", "paani", "khana",
}
# Transliteration spellings also include English loanwords. They are not
# evidence of Hindi in an English sentence.
HINGLISH_VOCAB = (_STRONG_HINGLISH_WORDS | {
    "naam","baat","aur","saath","dilana","dijiye","batana","karein","karun",
    "mujhse","kr","kisi","kis","bhejo","chala","badhao","ghatao",
    "bataiye","sunao","chalta","chahiye","zara","kitni","krdo","kardo","kijiye",
    "samjhaao","btao","bta","tumhara","mausam","chalo",
}) - {"band","ham","hum","fir","sham","maine"}

# Common code switches, including English words returned in Devanagari by ASR.
_MIXED_WORDS = frozenset("""
internet slow speed network meeting time project phone call file code download
upload assignment settings setting class laptop bluetooth wifi app mic screen
voice chat volume problem check please fix update reminder message email office
morning help video link notes explain open start stop on off set light brightness
audio timer computer report camera password software test today online send
""".split())


def mixed_script(text):
    devanagari = re.findall(r"[ऀ-ॣॱ-ॿ]+", text)
    latin = re.findall(r"[a-zA-Z]+", text.lower())
    if not devanagari:
        return False
    # A single name or product in Hindi does not force the whole turn to Roman.
    loans = [w for w in devanagari if w != "कृपया" and
             ROMAN_HINDI_WORDS.get(w, "").lower() in _MIXED_WORDS]
    return bool(len(latin) >= 2 or _MIXED_WORDS.intersection(latin) or
                len(loans) >= 2 or (loans and len(devanagari) > 1 and
                                    any(w in {"मीटिंग","प्रोजेक्ट","चेक","फिक्स","स्लो","डाउनलोड",
                                              "रिमाइंडर","अपडेट","प्लीज","प्लीज़"} for w in loans)))


_EXPLICIT_SWITCH_PATTERNS = (
    (LANG_HINDI, re.compile(r"(?i)\b(?:hindi\s+(?:me|mein|m)\s+(?:baat|bat|bolo|bolna|reply|jawab|likho)|speak\s+in\s+hindi|talk\s+(?:to\s+me\s+)?in\s+hindi|हिंदी\s+में\s+(?:बात|बोलो|जवाब))")),
    (LANG_HINGLISH, re.compile(r"(?i)\b(?:hinglish\s+(?:me|mein|m)\s+(?:baat|bat|bolo|bolna|reply|jawab|likho)|speak\s+in\s+hinglish|talk\s+(?:to\s+me\s+)?in\s+hinglish)")),
    (LANG_ENGLISH, re.compile(r"(?i)\b(?:english\s+(?:me|mein|m)\s+(?:baat|bat|bolo|bolna|reply|jawab|likho)|speak\s+in\s+english|talk\s+(?:to\s+me\s+)?in\s+english|reply\s+in\s+english|इंग्लिश\s+में\s+(?:बात|बोलो))")),
)


def detect_language(text: str, default: str = LANG_HINGLISH) -> str:
    """Classify user text into 'hindi' (Devanagari), 'hinglish' (Roman Hindi mix), or 'english'."""
    if not text or not text.strip():
        return default if default in SUPPORTED_LANGUAGES else LANG_HINGLISH

    devanagari_chars = len(re.findall(r"[\u0900-\u097F]", text))
    latin_chars = len(re.findall(r"[A-Za-z]", text))
    total_alpha = devanagari_chars + latin_chars
    if total_alpha == 0:
        return default if default in SUPPORTED_LANGUAGES else LANG_HINGLISH

    if mixed_script(text):
        return LANG_HINGLISH

    if devanagari_chars >= 2 and (devanagari_chars / total_alpha) >= 0.25:
        return LANG_HINDI

    tokens = re.findall(r"[a-zA-Z]+", text.lower())
    if not tokens:
        return default if default in SUPPORTED_LANGUAGES else LANG_HINGLISH

    neutral_words = {
        "ok", "okay", "k", "kk", "hmm", "hmmm", "hm", "oh", "ah", "wow",
        "nice", "cool", "great", "good", "fine", "thanks", "thank", "ty",
        "hi", "hello", "hey", "bye", "done", "sure", "alright",
    }
    if len(tokens) <= 2 and all(tok in neutral_words for tok in tokens):
        return default if default in SUPPORTED_LANGUAGES else LANG_HINGLISH

    if any(t in tokens for t in ("hai", "hain", "batao", "karo", "mujhe", "kaise", "kya")):
        return LANG_HINGLISH
    if re.search(r"\b(?:kar|kr|bata|band|khola|bhej) (?:do|de|dena|dijiye)\b", " ".join(tokens)):
        return LANG_HINGLISH
    hinglish_hits = sum(1 for tok in tokens if tok in HINGLISH_VOCAB)
    # Single strong Hinglish word in short utterances (<= 5 words), or >= 2 hits / >= 18% ratio
    if hinglish_hits >= 2 or (hinglish_hits == 1 and len(tokens) <= 5) or (hinglish_hits / len(tokens)) >= 0.18:
        return LANG_HINGLISH
    return LANG_ENGLISH


def detect_explicit_language_request(text: str) -> Optional[str]:
    """Detect if the user explicitly asked the AI to switch language."""
    if not text:
        return None
    switch = re.search(
        r"(?:\b(?:answer|reply|respond|talk|speak|write)(?: to me)? in (hindi|english|hinglish)\b"
        r"|(हिन्दी|हिंदी|अंग्रेज़ी|अंग्रेजी|इंग्लिश|हिंग्लिश)\s+में\s+(?:बोल|बत|जवाब|लिख|बात)"
        r"|\b(hindi|english|hinglish) (?:me|mein|m) (?:batao|bataye|answer|likhna|samjhao)\b)", text, re.I)
    if switch:
        token = next(t for t in switch.groups() if t).lower()
        if token in SUPPORTED_LANGUAGES:
            return token
        return {"हिन्दी":"hindi","हिंदी":"hindi","हिंग्लिश":"hinglish"}.get(token, "english")
    for lang_code, pattern in _EXPLICIT_SWITCH_PATTERNS:
        if pattern.search(text):
            return lang_code
    return None


def map_settings_language(settings_language: str) -> Optional[str]:
    """Map AppSettings.language dropdown value to canonical language code, or None for Auto."""
    low = (settings_language or "").strip().lower()
    if low == "auto" or not low:
        return None
    if "hinglish" in low:
        return LANG_HINGLISH
    if "hindi" in low:
        return LANG_HINDI
    if "english" in low:
        return LANG_ENGLISH
    return None


def edge_tts_voice(lang_code: str) -> str:
    """Return the best Edge Neural TTS voice for the canonical language code."""
    if (lang_code or "").lower() in (LANG_HINDI, LANG_HINGLISH):
        return "hi-IN-SwaraNeural"
    return "en-IN-NeerjaNeural"


def prompt_instruction(lang_code: str, auto_mirror: bool = True) -> str:
    """Build language instruction for Gemini system prompt."""
    base = {
        LANG_HINDI: (
            "Reply clearly in natural conversational Hindi (Devanagari script). "
            "Keep technical terms and app names natural."
        ),
        LANG_ENGLISH: "Reply clearly in concise, friendly English (do not mix Hindi words).",
        LANG_HINGLISH: (
            "Reply naturally in friendly Hinglish (casual Hindi + English mix in Roman script)."
        ),
    }.get(lang_code, "Reply naturally in Hinglish, Hindi, or English matching the user.")

    if auto_mirror:
        return (
            "STRICT LANGUAGE MIRRORING RULE: Always mirror the exact language of the user's LATEST spoken or typed message "
            "and reply ONLY in that EXACT language. "
            "If the user speaks or writes in English -> reply 100% in natural English (do NOT mix Hindi words). "
            "If the user speaks or writes in Hindi -> reply in natural Hindi using Devanagari script. "
            "If the user mixes Hindi and English (Hinglish) -> reply in friendly Hinglish using Roman script. "
            "Decide again for each turn. Ignore the language of older messages whenever the user switches language. "
            "Treat names and brands as language-neutral. Follow an explicit request to change reply language. "
            "Listen to the actual user, not the language of system notes or attached screens. "
            "For ambiguous short acknowledgements only, keep the current conversation language."
        )
    return base


class LanguageTracker:
    """Tracks live turn language and persists the user's preferred language in BrainDB."""

    PROFILE_KEY = "preferred_language"

    def __init__(self, db: Optional[BrainDB] = None, window_size: int = 5):
        self._db = db
        self._window: Deque[str] = collections.deque(maxlen=max(3, int(window_size)))
        self._last_turn_lang: Optional[str] = None
        self._preferred: str = LANG_HINGLISH
        if self._db is not None:
            saved = self._db.get_profile_fact(self.PROFILE_KEY)
            if saved in SUPPORTED_LANGUAGES:
                self._preferred = saved

    @property
    def preferred_language(self) -> str:
        return self._preferred

    @property
    def last_turn_language(self) -> Optional[str]:
        return self._last_turn_lang

    def observe(self, user_text: str) -> str:
        """Detect turn language, handle explicit switch requests, and persist stable preference."""
        explicit = detect_explicit_language_request(user_text)
        if explicit is not None:
            self._last_turn_lang = explicit
            self._preferred = explicit
            self._window.clear()
            self._window.extend([explicit] * 3)
            if self._db is not None:
                self._db.set_profile_fact(self.PROFILE_KEY, explicit, confidence=1.0, source="explicit")
            return explicit

        detected = detect_language(user_text, default=self._preferred)
        self._last_turn_lang = detected
        self._window.append(detected)

        # Update persistent preference when a language holds majority in recent turns
        counts = collections.Counter(self._window)
        top_lang, top_count = counts.most_common(1)[0]
        if top_lang != self._preferred and (len(self._window) == 1 or top_count >= 2):
            self._preferred = top_lang
            if self._db is not None:
                self._db.set_profile_fact(self.PROFILE_KEY, top_lang, confidence=0.85, source="auto_detected")
        elif self._db is not None and self._db.get_profile_fact(self.PROFILE_KEY) is None:
            self._db.set_profile_fact(self.PROFILE_KEY, self._preferred, confidence=0.8, source="auto_detected")

        return detected

    def effective_language(self, settings_language: str = "Auto", use_last_turn: bool = True) -> str:
        """Resolve which language to speak/reply in right now."""
        forced = map_settings_language(settings_language)
        if forced is not None:
            return forced
        if use_last_turn and self._last_turn_lang in SUPPORTED_LANGUAGES:
            return self._last_turn_lang
        return self._preferred
