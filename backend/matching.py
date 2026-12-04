"""Smart matching engine - implements Section 5.2 of the project report.

M = 30*Sname + 20*Scat + 20*Sloc + 15*Sdate + 15*Sdesc      (Eq. 5.1)
Stext = 2K / (|a| + |b|)  (difflib ratio, lower-cased)       (Eq. 5.2)
Sdate = max(0, 1 - dd / W), W = 7 days, 0 if found < lost    (Eq. 5.3)
A pair is stored only when M >= THRESHOLD (tau = 60).
"""
from datetime import date, datetime
from difflib import SequenceMatcher

WEIGHTS = {"name": 30, "category": 20, "location": 20, "date": 15, "description": 15}
THRESHOLD = 60
DATE_WINDOW = 7


def text_sim(a, b):
    return SequenceMatcher(None, (a or "").lower(), (b or "").lower()).ratio()


def _to_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return datetime.fromisoformat(str(v).replace("Z", "+00:00")).date()


def date_sim(lost_date, found_date, window=DATE_WINDOW):
    gap = (_to_date(found_date) - _to_date(lost_date)).days
    return 0.0 if gap < 0 else max(0.0, 1 - gap / window)


def breakdown(lost, found):
    """Per-criterion similarity (0..1). `lost`/`found` are item dicts."""
    same = lambda a, b: 1.0 if (a or "").lower() == (b or "").lower() else 0.0
    return {
        "name": text_sim(lost["name"], found["name"]),
        "category": same(lost["category"], found["category"]),
        "location": same(lost["location"], found["location"]),
        "date": date_sim(lost["event_date"], found["event_date"]),
        "description": text_sim(lost["description"], found["description"]),
    }


def match_score(lost, found):
    s = breakdown(lost, found)
    return round(sum(WEIGHTS[k] * s[k] for k in WEIGHTS))


def reasons(lost, found):
    """Human-readable reasons, mirroring the ticks on the frontend match card."""
    s = breakdown(lost, found)
    out = []
    if s["location"] == 1.0:
        out.append("Same location")
    if s["date"] >= 0.85:
        out.append("Same date" if s["date"] == 1.0 else "Close dates")
    if s["name"] >= 0.6:
        out.append("Similar item")
    if s["category"] == 1.0:
        out.append("Same category")
    if s["description"] >= 0.5:
        out.append("Similar description")
    return out
