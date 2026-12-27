"""Accurate local clock, timezone awareness, and Hindi/Hinglish/English natural time parser."""

from __future__ import annotations

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from src import hinglish


@dataclass(frozen=True)
class ParsedTime:
    dt_local: datetime
    dt_utc: datetime
    unix_utc: float
    iso_local: str
    iso_utc: str
    timezone_label: str
    source: str


_PERIOD_MORNING = ("subah", "subha", "savere", "morning", "सुबह", "सवेरे")
_PERIOD_AFTERNOON = ("dopahar", "dopehar", "afternoon", "दोपहर")
_PERIOD_EVENING = ("shaam", "sham", "evening", "शाम")
_PERIOD_NIGHT = ("raat", "rat", "night", "रात")


_DAYS = (
    r"monday|mon|som(?:v|w)a+r|सोमवार",
    r"tuesday|tues|tue|mangal(?:(?:v|w)a+r)?|मंगलवार|मंगल",
    r"wednesday|wed|budh(?:(?:v|w)a+r)?|बुधवार|बुध",
    r"thursday|thurs|thur|thu|guru(?:v|w)a+r|brihaspati(?:v|w)a+r|veer(?:v|w)a+r|गुरुवार|गुरूवार|बृहस्पतिवार|वीरवार",
    r"friday|fri|shukra?(?:v|w)a+r|शुक्रवार",
    r"saturday|shani(?:v|w)a+r|शनिवार",
    r"sunday|sun|ravi(?:v|w)a+r|it(?:v|w)a+r|रविवार|इतवार",
)
_MONTHS = (
    r"january|jan|जनवरी", r"february|feb|फरवरी|फ़रवरी", r"march|mar|मार्च", r"april|apr|अप्रैल",
    r"may|मई", r"june|jun|जून", r"july|jul|जुलाई", r"august|aug|अगस्त",
    r"september|sept|sep|सितंबर|सितम्बर", r"october|oct|अक्टूबर|अक्तूबर",
    r"november|nov|नवंबर|नवम्बर", r"december|dec|दिसंबर|दिसम्बर",
)
_MONTH = "|".join(_MONTHS)
_DATE_RE = re.compile(
    # Whole words by whitespace: \b does not work after Hindi vowel signs.
    rf"(?<!\S)(?:(?P<d1>\d{{1,2}})(?:st|nd|rd|th)?(?: of)? (?P<m1>{_MONTH})"
    rf"|(?P<m2>{_MONTH}) (?P<d2>\d{{1,2}})(?:st|nd|rd|th)?(?!:|\S| (?:a\.?m|p\.?m|baje|bje|बजे)))"
    r"(?: (?P<y>20\d\d))?(?!\S)"
)
_DAY_OF_MONTH_RE = re.compile(r"(?<!\S)(\d{1,2}) (?:tarikh|tareekh|तारीख|तारीख़)(?!\S)")
_UNIT_RE = re.compile(
    r"(?<!\S)(\d+(?:\.\d+)?)\s*(?:"
    r"(?P<s>seconds?|secs?|सेकंड)|(?P<m>minutes?|mins?|मिनट)|(?P<h>hours?|hrs?|ghante|ghanta|घंटे|घंटा)|"
    r"(?P<d>days?|din|दिन)|(?P<w>weeks?|hafte|hafta|हफ्ते|हफ़्ते|हफ्ता|हफ़्ता|सप्ताह))(?!\S)"
)
_UNSUPPORTED_RE = re.compile(r"(?<!\S)(?:months?|mahine|mahina|महीने|महीना|years?|saal|साल)(?!\S)|\d[/-]\d")


def _build_parsed(dt_local: datetime, source: str) -> ParsedTime:
    if dt_local.tzinfo is None:
        dt_local = dt_local.replace(tzinfo=ClockService.now_local().tzinfo)
    dt_utc = dt_local.astimezone(timezone.utc)
    return ParsedTime(
        dt_local=dt_local,
        dt_utc=dt_utc,
        unix_utc=dt_utc.timestamp(),
        iso_local=dt_local.isoformat(timespec="seconds"),
        iso_utc=dt_utc.isoformat(timespec="seconds"),
        timezone_label=ClockService.timezone_label(dt_local),
        source=source,
    )


class ClockService:
    """Provides accurate local/UTC time context and natural language time resolution."""

    @staticmethod
    def now_local() -> datetime:
        return datetime.now().astimezone()

    @staticmethod
    def now_utc() -> datetime:
        return datetime.now(timezone.utc)

    @staticmethod
    def from_datetime(dt: datetime, source: str = "clock") -> ParsedTime:
        return _build_parsed(dt, source)

    @staticmethod
    def next_occurrence(dt: datetime, recurrence: str, after: Optional[float] = None) -> Optional[datetime]:
        """Next daily, weekly or weekdays repeat of `dt`, later than the `after` timestamp."""
        rec = (recurrence or "none").lower()
        if rec not in ("daily", "weekly", "weekdays"):
            return None
        step = timedelta(days=7 if rec == "weekly" else 1)
        nxt = dt + step
        while (rec == "weekdays" and nxt.weekday() >= 5) or (after is not None and nxt.timestamp() <= after):
            nxt += step
        return nxt

    @staticmethod
    def timezone_label(dt: Optional[datetime] = None) -> str:
        cur = dt if dt is not None else ClockService.now_local()
        tzname = cur.tzname() or "Local"
        offset = cur.utcoffset()
        if offset is None:
            return tzname
        total_minutes = int(offset.total_seconds() // 60)
        sign = "+" if total_minutes >= 0 else "-"
        total_minutes = abs(total_minutes)
        hours, mins = divmod(total_minutes, 60)
        return f"{tzname} (UTC{sign}{hours:02d}:{mins:02d})"

    @staticmethod
    def format_prompt_context(now: Optional[datetime] = None) -> str:
        cur = now if now is not None else ClockService.now_local()
        time_str = cur.strftime("%I:%M %p").lstrip("0")
        date_str = cur.strftime("%A, %d %B %Y")
        tz_str = ClockService.timezone_label(cur)
        return f"Current local time: {date_str}, {time_str} ({tz_str})."

    @staticmethod
    def format_time_for_speech(dt: datetime, language: str = "hinglish") -> str:
        hour24 = dt.hour
        hour12 = hour24 % 12 or 12
        minute = dt.minute
        time_core = f"{hour12}:{minute:02d}" if minute else f"{hour12}"
        lang = (language or "hinglish").lower()

        if lang == "english":
            ampm = "AM" if hour24 < 12 else "PM"
            return f"{hour12}:{minute:02d} {ampm}"

        if lang == "hindi":
            if 4 <= hour24 < 12:
                period = "सुबह"
            elif 12 <= hour24 < 16:
                period = "दोपहर"
            elif 16 <= hour24 < 20:
                period = "शाम"
            else:
                period = "रात"
            return f"{period} {time_core} बजे"

        # Hinglish
        if 4 <= hour24 < 12:
            period = "subah"
        elif 12 <= hour24 < 16:
            period = "dopahar"
        elif 16 <= hour24 < 20:
            period = "shaam"
        else:
            period = "raat"
        return f"{period} {time_core} baje"

    @staticmethod
    def parse_natural_time(expr: str, now: Optional[datetime] = None) -> Optional[ParsedTime]:
        """Parse ISO-8601, relative duration, or Hindi/Hinglish/English clock time into ParsedTime."""
        if not expr or not expr.strip():
            return None
        base = now if now is not None else ClockService.now_local()
        if base.tzinfo is None:
            base = base.replace(tzinfo=ClockService.now_local().tzinfo)

        raw = expr.strip()

        # 1. Direct ISO-8601 timestamp
        iso_candidate = raw.replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(iso_candidate)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=base.tzinfo)
            else:
                dt = dt.astimezone(base.tzinfo)
            return _build_parsed(dt, "iso")
        except ValueError:
            pass

        lowered = " ".join(raw.lower().split())
        # Normalize Hinglish half/1.5/2.5 hour phrases anywhere in text
        norm = re.sub(
            r"\b(?:adha|aadha|adhe|aadhe|आधा|आधे|half(?: an)?)\s+(?:ghanta|ghante|घंटा|घंटे|hour|hours|hr|hrs)\b",
            "30 minute",
            lowered,
        )
        norm = re.sub(
            r"\b(?:dedh|derh|डेढ़|डेढ|1\.5)\s+(?:ghanta|ghante|घंटा|घंटे|hour|hours|hr|hrs)\b",
            "90 minute",
            norm,
        )
        norm = re.sub(
            r"\b(?:dhai|ढाई|2\.5)\s+(?:ghanta|ghante|घंटा|घंटे|hour|hours|hr|hrs)\b",
            "150 minute",
            norm,
        )
        # Convert word numbers (ek, do, panch, दस, etc.) to digits
        norm = " ".join(hinglish.number(tok) for tok in norm.split())

        norm = " ".join(norm.replace(",", " ").split())

        if _UNSUPPORTED_RE.search(norm):
            return None  # Ask again instead of guessing a wrong day.

        # 2. Relative duration (e.g. "10 minute baad", "in 2 hours 15 mins", "1.5 hours", "2 weeks")
        has_clock = re.search(r"(?<!\S)(?:\d{1,2}(?::\d{2})?\s*)?(?:baje|bje|बजे|[ap]\.?m\.?)(?!\S)|\d:\d\d", norm)
        units = list(_UNIT_RE.finditer(norm))
        delta = timedelta()
        for m in units:
            qty = float(m.group(1))
            delta += timedelta(
                seconds=qty if m["s"] else 0, minutes=qty if m["m"] else 0, hours=qty if m["h"] else 0,
                days=qty if m["d"] else 0, weeks=qty if m["w"] else 0,
            )
        if units and not has_clock and delta.total_seconds() > 0:
            return _build_parsed(base + delta, "relative")

        # 3. Absolute / day-qualified clock time (supports saade/sava/paune via src.hinglish.clock)
        norm = hinglish.clock(norm)
        day_offset: Optional[int] = None
        exact_date = weekday = False
        if units:
            # "2 din baad subah 9 baje" is a day count plus a clock time.
            if any(m["s"] or m["m"] or m["h"] for m in units):
                return None
            day_offset = delta.days
            norm = _UNIT_RE.sub(" ", norm)
        elif found := (_DATE_RE.search(norm) or _DAY_OF_MONTH_RE.search(norm)):
            target = ClockService._calendar_date(found, base)
            if target is None:
                return None
            day_offset, exact_date = (target - base.date()).days, True
            norm = norm[: found.start()] + " " + norm[found.end():]
        elif re.search(rf"(?<!\S)(?:{_MONTH})", norm):
            return None  # A month without a usable day.
        elif re.search(r"(?<!\S)(?:parso|parson|day after tomorrow|परसों)(?!\S)", norm):
            day_offset = 2
        elif re.search(r"(?<!\S)(?:kal|tomorrow|कल)(?!\S)", norm):
            day_offset = 1
        elif re.search(r"(?<!\S)(?:aaj|aj|today|tonight|आज)(?!\S)", norm):
            day_offset = 0
        else:
            for number, names in enumerate(_DAYS):
                if re.search(rf"(?<!\S)(?:{names})(?!\S)", norm):
                    day_offset = (number - base.weekday()) % 7
                    weekday = True
                    break
        period: Optional[str] = None
        if any(p in norm for p in _PERIOD_MORNING):
            period = "morning"
        elif any(p in norm for p in _PERIOD_AFTERNOON):
            period = "afternoon"
        elif any(p in norm for p in _PERIOD_EVENING):
            period = "evening"
        elif any(p in norm for p in _PERIOD_NIGHT):
            period = "night"

        time_match = re.search(
            r"(?<!\d)(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?|baje|bje|बजे)?(?!\d)",
            norm,
        )
        if not time_match:
            return None

        hour = int(time_match.group(1))
        minute = int(time_match.group(2) or 0)
        suffix = (time_match.group(3) or "").replace(".", "")

        if hour > 23 or minute > 59:
            return None

        after_midnight = False
        explicit_ampm = suffix in ("am", "pm")
        if suffix == "pm" and 1 <= hour <= 11:
            hour += 12
        elif suffix == "am" and hour == 12:
            hour = 0
        elif not explicit_ampm and hour <= 12:
            if period == "morning":
                if hour == 12:
                    hour = 0
            elif period == "afternoon":
                if 1 <= hour <= 6:
                    hour += 12
            elif period in ("evening", "night"):
                if period == "night" and (hour == 12 or hour <= 4):
                    # "raat 2 baje" is 2 AM, in the night that starts on the named day.
                    hour %= 12
                    after_midnight = True
                elif 1 <= hour <= 11:
                    hour += 12

        target_date = base.date() + timedelta(days=day_offset if day_offset is not None else 0)
        candidate = datetime(
            target_date.year,
            target_date.month,
            target_date.day,
            hour,
            minute,
            0,
            tzinfo=base.tzinfo,
        )

        if after_midnight and (day_offset or weekday):
            candidate += timedelta(days=1)

        if candidate <= base:
            # "aaj 5 baje" said at 3 PM means 5 PM.
            if (day_offset in (None, 0) and not exact_date and not explicit_ampm and period is None
                    and hour < 12 and candidate + timedelta(hours=12) > base):
                return _build_parsed(candidate + timedelta(hours=12), "clock")
            if weekday:
                candidate += timedelta(days=7)
            elif day_offset is None or (day_offset == 0 and hour <= 4 and (after_midnight or explicit_ampm)):
                candidate += timedelta(days=1)

        return _build_parsed(candidate, "clock")

    @staticmethod
    def _calendar_date(found, base: datetime) -> Optional[date]:
        """Resolve "5 January" or "5 tarikh" to its next date. None if it does not exist."""
        today = base.date()
        try:
            if found.re is _DAY_OF_MONTH_RE:
                day = int(found[1])
                for ahead in range(12):
                    year, month = divmod(today.year * 12 + today.month - 1 + ahead, 12)
                    if day <= monthrange(year, month + 1)[1] and date(year, month + 1, day) >= today:
                        return date(year, month + 1, day)
                return None
            name = found["m1"] or found["m2"]
            month = next(i for i, names in enumerate(_MONTHS, 1) if re.fullmatch(names, name))
            day = int(found["d1"] or found["d2"])
            if found["y"]:
                return date(int(found["y"]), month, day)
            target = date(today.year, month, day)
            return target if target >= today else date(today.year + 1, month, day)
        except ValueError:
            return None
