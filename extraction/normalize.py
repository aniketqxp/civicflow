"""Light normalization. Each function returns (value, problem) where problem is None if clean.

Rule from the README: keep units as read, only fold case/whitespace and *obvious* synonyms.
The rules engine treats unit mismatch as blocking with no automatic conversion, so we
never merge units that are physically different (ton vs tonne) or merely plausibly equal
(units vs pcs) - that decision belongs to a person.
"""
from __future__ import annotations

import re
from datetime import date, datetime

# canonical -> spellings. Codes match the team standard in Vasudev's engine (UNIT_ALIASES,
# v02/v03): "ea" for countable items, "t" for metric tonne. Deliberately separate:
#   "ton" (US short ton, 907 kg) vs "t" (metric tonne, 1000 kg)
# tests/test_offline.py checks this table never disagrees with the engine's.
UNIT_SYNONYMS = {
    "ea": ["ea", "each", "pc", "pcs", "piece", "pieces", "unit", "units"],
    "t": ["t", "tonne", "tonnes", "metric ton", "metric tons", "metric tonne", "metric tonnes", "mt"],
    "ton": ["ton", "tons", "short ton", "short tons", "tn"],
    "cy": ["cy", "cu yd", "cu yds", "cubic yard", "cubic yards", "yd3"],
    "m3": ["m3", "m³", "cubic metre", "cubic metres", "cubic meter", "cubic meters", "cu m"],
    "kg": ["kg", "kgs", "kilogram", "kilograms"],
    "m": ["m", "metre", "metres", "meter", "meters", "lm"],
    "L": ["l", "litre", "litres", "liter", "liters"],
    "lf": ["lf", "lin ft", "linear ft", "linear foot", "linear feet"],
}
_UNIT_LOOKUP = {s: canon for canon, spellings in UNIT_SYNONYMS.items() for s in spellings}

_QUOTES = str.maketrans({"‘": "'", "’": "'", "′": "'", "“": '"', "”": '"', "″": '"',
                         "–": "-", "—": "-", "−": "-"})


def clean_text(s: str | None) -> str | None:
    if s is None:
        return None
    s = s.translate(_QUOTES)
    s = re.sub(r"\s+", " ", s).strip()
    return s or None


def unit(raw: str | None):
    s = clean_text(raw)
    if not s:
        return None, "empty"
    key = s.lower().rstrip(".").strip()
    key = re.sub(r"\s+", " ", key)
    if key in _UNIT_LOOKUP:
        return _UNIT_LOOKUP[key], None
    return key, "unrecognized unit (kept as read)"


def quantity(raw: str | None):
    s = clean_text(raw)
    if not s:
        return None, "empty"
    # take the first number; tolerate thousands separators and trailing unit text
    m = re.search(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?|-?\d+(?:\.\d+)?", s)
    if not m:
        return None, f"not a number: {s!r}"
    num = float(m.group(0).replace(",", ""))
    problem = None
    leftover = (s[: m.start()] + s[m.end():]).strip()
    if leftover and not re.fullmatch(r"[A-Za-z.\s]+", leftover):
        problem = f"extra text around number: {s!r}"
    if num < 0:
        problem = "negative quantity"
    return (int(num) if num.is_integer() else num), problem


_DATE_FORMATS = [
    "%Y-%m-%d", "%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y", "%d %B %Y", "%d %b %Y",
    "%b. %d, %Y", "%Y/%m/%d", "%d-%b-%Y", "%d-%b-%y",
]


def iso_date(raw: str | None):
    s = clean_text(raw)
    if not s:
        return None, "empty"
    s2 = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", s)  # 4th -> 4
    s2 = re.sub(r"\s*,\s*", ", ", s2)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s2, fmt).date().isoformat(), None
        except ValueError:
            pass
    # numeric with slashes: ambiguous between MM/DD and DD/MM in Canada
    m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})", s2)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y = y + 2000 if y < 100 else y
        if a > 12 and b <= 12:
            return date(y, b, a).isoformat(), None
        if b > 12 and a <= 12:
            return date(y, a, b).isoformat(), None
        try:
            return date(y, a, b).isoformat(), "ambiguous numeric date (assumed MM/DD)"
        except ValueError:
            pass
    return None, f"unparseable date: {s!r}"


def ref_id(raw: str | None):
    """PO numbers and ticket numbers: uppercase, no internal whitespace, keep separators as read."""
    s = clean_text(raw)
    if not s:
        return None, "empty"
    s = s.upper()
    s = re.sub(r"\s*-\s*", "-", s)
    s = re.sub(r"^(PO|DT)\s+(?=\d)", r"\1-", s)  # "PO 561904" -> "PO-561904"
    s = s.rstrip(".:;,")
    return s, None


def item(raw: str | None):
    s = clean_text(raw)
    return (s, None) if s else (None, "empty")


NORMALIZERS = {
    "po_number": ref_id,
    "source_ticket_id": ref_id,
    "date": iso_date,
    "item": item,
    "quantity": quantity,
    "unit": unit,
}
