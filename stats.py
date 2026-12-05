"""Usage statistics, kept small. Counters live in memory and are written to DATA_DIR/stats.json
every minute (and at shutdown), never per tap.

Per day: unique users, taps, starts, downloads per lecture, opens per specialization and per
subject, supervisor actions. Days older than KEEP_DAYS are dropped.
"""
import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

KEEP_DAYS = 400
TZ = timezone(timedelta(hours=3))   # Arabia time

_path = None
_days = {}      # "YYYY-MM-DD" -> record (u is a set in memory)
_first = {}     # user id (str) -> first day seen
_dirty = False


def today(now=None):
    return datetime.fromtimestamp(now if now is not None else time.time(), TZ).strftime("%Y-%m-%d")


def init(path):
    """Load from disk once. Safe to call again with a new path (tests)."""
    global _path, _days, _first, _dirty
    _path, _days, _first, _dirty = Path(path), {}, {}, False
    try:
        raw = json.loads(_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    for day, rec in raw.get("days", {}).items():
        rec["u"] = set(rec.get("u", []))
        _days[day] = rec
    _first.update(raw.get("first", {}))


def _rec(now=None):
    global _dirty
    day = today(now)
    rec = _days.get(day)
    if rec is None:
        rec = _days[day] = {"u": set(), "t": 0, "s": 0, "dl": {}, "sp": {}, "sb": {}, "ac": {}}
    _dirty = True
    return rec


def _bump(d, key, n=1):
    d[key] = d.get(key, 0) + n


def touch(uid, now=None):
    rec = _rec(now)
    rec["t"] += 1
    rec["u"].add(uid)
    _first.setdefault(str(uid), today(now))


def start(uid, now=None):
    touch(uid, now)
    _rec(now)["s"] += 1


def download(lec_key, now=None):
    _bump(_rec(now)["dl"], lec_key)


def spec_open(spec, now=None):
    _bump(_rec(now)["sp"], spec)


def subject_open(sid, now=None):
    _bump(_rec(now)["sb"], sid)


def act(actor, action, now=None):
    _bump(_rec(now)["ac"].setdefault(str(actor), {}), action)


def flush(now=None):
    """Write if changed. Prunes old days. Returns True if a write happened."""
    global _dirty
    if not _dirty or _path is None:
        return False
    cutoff = today((now if now is not None else time.time()) - KEEP_DAYS * 86400)
    for day in [d for d in _days if d < cutoff]:
        del _days[day]
    out = {"days": {d: {**r, "u": sorted(r["u"])} for d, r in _days.items()}, "first": _first}
    try:
        _path.parent.mkdir(parents=True, exist_ok=True)
        tmp = _path.with_suffix(".tmp")
        tmp.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        tmp.replace(_path)
    except OSError:
        return False
    _dirty = False
    return True


def days_for(period, now=None, custom=None):
    """Day keys for 't' today, 'w' last 7 days, 'm' last 30, 'a' all, 'c' custom=(d1, d2)."""
    end = today(now)
    if period == "a":
        return sorted(_days)
    if period == "c" and custom:
        lo, hi = sorted(custom)
        return [d for d in sorted(_days) if lo <= d <= hi]
    n = {"t": 1, "w": 7, "m": 30}.get(period, 1)
    start_d = (datetime.strptime(end, "%Y-%m-%d").date() - timedelta(days=n - 1)).strftime("%Y-%m-%d")
    return [d for d in sorted(_days) if start_d <= d <= end]


def summary(period, now=None, custom=None):
    days = days_for(period, now, custom)
    users, taps, starts = set(), 0, 0
    dl, sp, sb, ac = {}, {}, {}, {}
    for d in days:
        r = _days[d]
        users |= r["u"]
        taps += r["t"]
        starts += r["s"]
        for src, dst in ((r["dl"], dl), (r["sp"], sp), (r["sb"], sb)):
            for k, v in src.items():
                _bump(dst, k, v)
        for actor, acts in r["ac"].items():
            for a, n in acts.items():
                _bump(ac.setdefault(actor, {}), a, n)
    new = sum(1 for u in users if _first.get(str(u)) in set(days))
    return {"days": len(days), "users": len(users), "new": new, "taps": taps, "starts": starts,
            "downloads": sum(dl.values()), "dl": dl, "sp": sp, "sb": sb, "ac": ac,
            "all_users": len(_first)}


def top(d, n=5):
    return sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def parse_range(text):
    """'2026-12-01 2026-12-05' (or with a dash/slash between) -> (d1, d2) or None."""
    parts = text.replace("/", "-").replace("،", " ").split()
    if len(parts) != 2:
        return None
    try:
        a, b = (date.fromisoformat(p).isoformat() for p in parts)
    except ValueError:
        return None
    return (a, b) if a <= b else (b, a)
