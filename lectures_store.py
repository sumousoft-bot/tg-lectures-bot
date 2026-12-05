"""Lectures added from Telegram by the owner and supervisors (stored as Telegram file_ids).

File: DATA_DIR/lectures_extra.json  ->  {"items": [..], "history": [..]}
item: {id, sid, no, type, title, doctor, by, tg_file_id, added_by, status: live|paused|pending, t}
Menu order is by lecture number then type (see menu.lectures_of), so "reorder" = change the number.
"""
import copy
import json
import secrets
import time
from pathlib import Path

HISTORY_KEEP = 10
STATUSES = ("live", "paused", "pending")


def empty():
    return {"items": [], "history": []}


def load(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty()
    if not isinstance(data, dict):
        return empty()
    data.setdefault("items", [])
    data.setdefault("history", [])
    return data


def save(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def _snapshot(data):
    data["history"].append(copy.deepcopy(data["items"]))
    del data["history"][:-HISTORY_KEEP]


def find(data, lid):
    return next((x for x in data["items"] if x["id"] == lid), None)


def _kind(x):
    return x.get("kind") or "full"


def duplicate(cat, data, sid, no, typ, skip_id=None, kind="full"):
    """True if that subject already has a visible or pending file with the same number, type and kind."""
    kind = kind or "full"
    for l in cat.get("lectures", {}).get(sid, []):
        if l.get("no") == no and l.get("type") == typ and _kind(l) == kind:
            return True
    return any(x["sid"] == sid and x["no"] == no and x["type"] == typ and _kind(x) == kind and x["id"] != skip_id
               and x["status"] != "removed" for x in data["items"])


def add(data, item, now=None):
    _snapshot(data)
    item = dict(item)
    item["id"] = secrets.token_hex(3)
    item["t"] = int(now or time.time())
    data["items"].append(item)
    return item


def set_status(data, lid, status):
    x = find(data, lid)
    if not x or status not in STATUSES:
        return False
    _snapshot(data)
    x["status"] = status
    return True


def set_number(data, lid, no):
    x = find(data, lid)
    if not x or not isinstance(no, int) or no < 1 or no > 99:
        return False
    _snapshot(data)
    x["no"] = no
    return True


def update(data, lid, **fields):
    """Change title, doctor, type, tg_file_id or status of one item (snapshot first, for undo)."""
    x = find(data, lid)
    allowed = {"title", "doctor", "type", "tg_file_id", "status"}
    if not x or not fields or set(fields) - allowed:
        return False
    _snapshot(data)
    x.update(fields)
    return True


def remove(data, lid):
    x = find(data, lid)
    if not x:
        return False
    _snapshot(data)
    data["items"].remove(x)
    return True


def undo(data):
    if not data["history"]:
        return False
    data["items"] = data["history"].pop()
    return True


def merge(cat, data):
    """Copy of the catalog with live extra lectures added to their subjects."""
    out = dict(cat)
    out["lectures"] = {k: list(v) for k, v in cat.get("lectures", {}).items()}
    for x in data["items"]:
        if x["status"] != "live" or x["sid"] not in cat.get("subjects", {}):
            continue
        out["lectures"].setdefault(x["sid"], []).append(
            {"no": x["no"], "type": x["type"], "title": x["title"], "doctor": x["doctor"],
             "by": x["by"], "tg_file_id": x["tg_file_id"], **({"kind": x["kind"]} if x.get("kind") else {})})
    return out
