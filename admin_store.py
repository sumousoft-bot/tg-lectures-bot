"""Admin data (supervisors, invites, audit log, settings). Pure logic, no Telegram.

Lives in DATA_DIR/admin.json (Railway volume). Never committed to the public repo.
"""
import json
import secrets
import time
from pathlib import Path

INVITE_TTL = 24 * 3600
AUDIT_KEEP = 500
PERMS = {"add": "إضافة محاضرة", "edit": "تعديل", "remove": "حذف/إيقاف", "reorder": "ترتيب"}


def empty():
    return {"supervisors": {}, "invites": {}, "audit": [], "settings": {"review": False}}


def load(path):
    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty()
    base = empty()
    base.update(data if isinstance(data, dict) else {})
    base["settings"] = {**empty()["settings"], **base.get("settings", {})}
    return base


def save(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


def log(data, actor, action, detail="", now=None):
    data["audit"].append({"t": int(now or time.time()), "by": actor, "act": action, "d": detail})
    del data["audit"][:-AUDIT_KEEP]


def new_invite(data, specs, actor, now=None):
    now = int(now or time.time())
    purge_invites(data, now)
    code = secrets.token_urlsafe(9)
    data["invites"][code] = {"specs": list(specs), "exp": now + INVITE_TTL, "by": actor}
    log(data, actor, "invite", ",".join(specs), now)
    return code


def purge_invites(data, now=None):
    now = int(now or time.time())
    for c in [c for c, v in data["invites"].items() if v["exp"] < now]:
        del data["invites"][c]


def accept_invite(data, code, uid, name, now=None):
    """Returns the supervisor record, or None if the code is unknown/expired. One use only."""
    now = int(now or time.time())
    inv = data["invites"].get(code)
    if not inv or inv["exp"] < now:
        data["invites"].pop(code, None)
        return None
    del data["invites"][code]
    sup = data["supervisors"].setdefault(str(uid), {
        "name": name, "specs": [], "paused": False,
        "perms": {k: True for k in ("add", "edit", "remove", "reorder")}, "since": now})
    sup["name"] = name
    sup["paused"] = False
    for s in inv["specs"]:
        if s not in sup["specs"]:
            sup["specs"].append(s)
    log(data, uid, "join", ",".join(inv["specs"]), now)
    return sup


def is_active(data, uid):
    s = data["supervisors"].get(str(uid))
    return bool(s and not s["paused"])


def can(data, uid, perm, spec=None):
    s = data["supervisors"].get(str(uid))
    if not s or s["paused"] or not s["perms"].get(perm):
        return False
    return spec is None or spec in s["specs"]


def set_paused(data, uid, paused, actor):
    s = data["supervisors"].get(str(uid))
    if not s:
        return False
    s["paused"] = bool(paused)
    log(data, actor, "pause" if paused else "resume", str(uid))
    return True


def remove(data, uid, actor):
    if str(uid) not in data["supervisors"]:
        return False
    del data["supervisors"][str(uid)]
    log(data, actor, "remove", str(uid))
    return True


def toggle_perm(data, uid, perm, actor):
    s = data["supervisors"].get(str(uid))
    if not s or perm not in PERMS:
        return None
    s["perms"][perm] = not s["perms"].get(perm, False)
    log(data, actor, "perm", f"{uid}:{perm}={s['perms'][perm]}")
    return s["perms"][perm]


def toggle_review(data, actor):
    data["settings"]["review"] = not data["settings"]["review"]
    log(data, actor, "review", str(data["settings"]["review"]))
    return data["settings"]["review"]
