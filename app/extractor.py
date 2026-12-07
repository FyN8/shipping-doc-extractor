"""Rule-based (regex only) extraction of shipping fields from email text."""

import re
from datetime import date
from typing import Optional

FIELDS = ("vessel_name", "port_of_loading", "port_of_discharge", "eta", "cargo_description")

LABELS = {
    "vessel_name": r"vessel\s*name|vessel|ship\s*name|ship|m\.?/?v\.?",
    "port_of_loading": r"port\s+of\s+loading|loading\s+port|load\s+port|pol",
    "port_of_discharge": r"port\s+of\s+discharge|discharge\s+port|discharging\s+port|destination\s+port|pod",
    "cargo_description": r"cargo\s+description|cargo|commodity|goods",
}
ETA_LABEL = r"\b(?:eta|e\.t\.a\.?|estimated\s+time\s+of\s+arrival|expected\s+arrival)\b"

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}

_ORD = r"(?:st|nd|rd|th)?"
_SEP = r"[\s\-,.]+"
_MON = r"([A-Za-z]{3,9})\.?"
DATE_PATTERNS = [
    # 2026-12-15, 2026/12/15, 2026.12.15
    ("ymd", re.compile(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b")),
    # 15/12/2026, 15.12.26, 12-15-2026
    ("dmy_num", re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2}(?!:))\b")),
    # 15 Dec 2026, 15th December, 2026, 15-Dec-26
    ("dmy_name", re.compile(rf"\b(\d{{1,2}}){_ORD}{_SEP}{_MON}{_SEP}(\d{{4}}|\d{{2}}(?!:))\b")),
    # December 15, 2026, Dec 15th 2026
    ("mdy_name", re.compile(rf"\b{_MON}{_SEP}(\d{{1,2}}){_ORD}{_SEP}(\d{{4}}|\d{{2}}(?!:))\b")),
    # 20261215
    ("compact", re.compile(r"\b(\d{4})(\d{2})(\d{2})\b")),
]


def _build_date(y: str, m: int, d: int) -> Optional[date]:
    year = int(y)
    if year < 100:
        year += 2000
    try:
        return date(year, m, d)
    except ValueError:
        return None


def _month(name: str) -> Optional[int]:
    return MONTHS.get(name[:3].lower())


def parse_date(text: str) -> Optional[str]:
    """Find the earliest recognisable date in `text` and return it as ISO YYYY-MM-DD."""
    candidates = []
    for priority, (kind, pattern) in enumerate(DATE_PATTERNS):
        for m in pattern.finditer(text):
            a, b, c = m.groups()
            if kind in ("ymd", "compact"):
                result = _build_date(a, int(b), int(c))
            elif kind == "dmy_num":
                # Day-first by default; fall back to month-first (e.g. 12/25/2026).
                result = _build_date(c, int(b), int(a)) or _build_date(c, int(a), int(b))
            elif kind == "dmy_name":
                month = _month(b)
                result = _build_date(c, month, int(a)) if month else None
            else:
                month = _month(a)
                result = _build_date(c, month, int(b)) if month else None
            if result:
                candidates.append((m.start(), priority, result))
    return min(candidates)[2].isoformat() if candidates else None


def clean_value(value: str) -> Optional[str]:
    value = re.sub(r"\s+", " ", value).strip(" \t.;,")
    if not value or value.lower() in {"tba", "tbc", "n/a", "na", "-", "unknown"}:
        return None
    return value


def _labelled_value(text: str, labels: str) -> Optional[str]:
    pattern = re.compile(
        rf"^[ \t>*\-\u2022]*(?:{labels})[ \t]*[:=\-\u2013][ \t]*(\S.*)$",
        re.IGNORECASE | re.MULTILINE,
    )
    m = pattern.search(text)
    return clean_value(m.group(1)) if m else None


def _vessel(text: str) -> Optional[str]:
    value = _labelled_value(text, LABELS["vessel_name"])
    if value is None:
        m = re.search(r"\bM\.?/?V\.?[ \t]+([A-Z][A-Za-z0-9\-]*(?:[ \t]+[A-Z0-9][A-Za-z0-9\-]*)*)", text)
        value = clean_value(m.group(1)) if m else None
    if value:
        value = re.sub(r"^(?:M\.?/?V\.?)\s+", "", value, flags=re.IGNORECASE)
        value = re.split(r"\s*(?:/|\(|\bvoy(?:age)?\b)", value, maxsplit=1, flags=re.IGNORECASE)[0]
        value = clean_value(value)
    return value


def _eta(text: str) -> Optional[str]:
    lines = text.splitlines()
    is_subject = [bool(re.match(r"\s*subject\s*:", line, re.IGNORECASE)) for line in lines]
    # Body lines first; the subject line is only a fallback.
    ordered = [l for l, subj in zip(lines, is_subject) if not subj] + [
        l for l, subj in zip(lines, is_subject) if subj
    ]
    for line in ordered:
        m = re.search(ETA_LABEL, line, re.IGNORECASE)
        if m:
            rest = line[m.end():]
            found = parse_date(rest)
            if found:
                return found
            labelled = re.match(r"[ \t]*[:=\-\u2013][ \t]*(\S.*)", rest)
            if labelled and clean_value(labelled.group(1)) is None:
                return None  # explicit placeholder such as "ETA: TBA"
    return None


def extract(text: str) -> dict:
    result = {
        "vessel_name": _vessel(text),
        "port_of_loading": _labelled_value(text, LABELS["port_of_loading"]),
        "port_of_discharge": _labelled_value(text, LABELS["port_of_discharge"]),
        "eta": _eta(text),
        "cargo_description": _labelled_value(text, LABELS["cargo_description"]),
    }
    result["completeness"] = completeness(result)
    return result


def completeness(fields: dict) -> float:
    """Fraction of the extracted fields that have a value."""
    return round(sum(fields.get(f) is not None for f in FIELDS) / len(FIELDS), 2)
