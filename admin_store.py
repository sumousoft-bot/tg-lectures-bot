"""Admin data (supervisors, invites, audit log, settings). Pure logic, no Telegram.

Lives in DATA_DIR/admin.json (Railway volume). Never committed to the public repo.
"""
import json
import secrets
import time
from pathlib import Path

INVITE_TTL = 24 * 3600
AUDIT_KEEP = 500
# Fine permissions per supervisor (v2). Labels in Arabic for the owner panel.
PERMS = {
    "add": "نشر محاضرات جديدة",
    "edit": "تعديل البيانات واستبدال الملف",
    "delete": "حذف المحاضرات",
    "pause": "إيقاف وتفعيل المحاضرات",
    "renumber": "تغيير الترتيب (الرقم)",
    "edit_others": "إدارة محاضرات المشرفين الآخرين",
    "review": "مراجعة المعد قبل النشر",
}
DEFAULT_PERMS = {"add": True, "edit": True, "delete": True, "pause": True, "renumber": True,
                 "edit_others": False, "review": False}


def full_scope(spec):
    """Everything under one specialization (and so under its year). None means all."""
    return {"spec": spec, "levels": None, "sems": None, "subjects": None}


def normalize(sup):
    """Upgrade an old (v1) supervisor record in memory. Old keys are left in place."""
    if "scopes" not in sup:
        sup["scopes"] = [full_scope(k) for k in sup.get("specs", [])]
    old = sup.get("perms", {})
    perms = dict(DEFAULT_PERMS)
    if "remove" in old or "reorder" in old:   # v1 names
        perms["delete"] = perms["pause"] = bool(old.get("remove", True))
        perms["renumber"] = bool(old.get("reorder", True))
    for k in DEFAULT_PERMS:
        if k in old:
            perms[k] = bool(old[k])
    sup["perms"] = perms
    return sup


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
    for sup in base["supervisors"].values():
        normalize(sup)
    return base


def save(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)


LOG_HOOK = None   # set by the bot: called as LOG_HOOK(actor, action) for the stats counters


def log(data, actor, action, detail="", now=None):
    if LOG_HOOK:
        LOG_HOOK(actor, action)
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
        "name": name, "specs": [], "scopes": [], "paused": False, "perms": dict(DEFAULT_PERMS), "since": now})
    sup["name"] = name
    sup["paused"] = False
    for s in inv["specs"]:
        if s not in [sc["spec"] for sc in sup["scopes"]]:
            sup["scopes"].append(full_scope(s))
        if s not in sup["specs"]:
            sup["specs"].append(s)
    log(data, uid, "join", ",".join(inv["specs"]), now)
    return sup


def is_active(data, uid):
    s = data["supervisors"].get(str(uid))
    return bool(s and not s["paused"])


def sup_specs(sup):
    return [sc["spec"] for sc in sup["scopes"]]


def _in(allowed, value):
    return allowed is None or value in allowed


def scope_match(sc, spec, level=None, sem=None, sid=None):
    """None for level/sem/sid means "do not check that part"."""
    return (sc["spec"] == spec
            and (level is None or _in(sc["levels"], level))
            and (sem is None or _in(sc["sems"], sem))
            and (sid is None or _in(sc["subjects"], sid)))


def in_scope(data, uid, spec, level=None, sem=None, sid=None):
    s = data["supervisors"].get(str(uid))
    return bool(s and any(scope_match(sc, spec, level, sem, sid) for sc in s["scopes"]))


def can(data, uid, perm, spec=None, level=None, sem=None, sid=None):
    """Active supervisor, permission switched on, and (if given) inside his scope."""
    s = data["supervisors"].get(str(uid))
    if not s or s["paused"] or not s["perms"].get(perm):
        return False
    if spec is None:
        return True
    return in_scope(data, uid, spec, level, sem, sid)


def subjects_in_scope(cat, sup):
    """Subject ids a supervisor's scopes reach (used for managing other people's lectures)."""
    out = set()
    for sc in sup["scopes"]:
        try:
            i, j, k = (int(x) for x in sc["spec"].split("."))
            levels = cat["colleges"][i]["years"][j]["specializations"][k].get("levels", [])
        except (ValueError, IndexError, KeyError):
            continue
        for lv, level in enumerate(levels):
            if not _in(sc["levels"], lv):
                continue
            for sm, sem in enumerate(level.get("semesters", [])):
                if not _in(sc["sems"], sm):
                    continue
                for sid in sem.get("subjects", []):
                    if _in(sc["subjects"], sid):
                        out.add(sid)
    return out


def can_manage(data, uid, perm, item, cat, owner):
    """May this user change this lecture item? Owner always; supervisor by flag, ownership or edit_others."""
    if uid == owner:
        return True
    s = data["supervisors"].get(str(uid))
    if not s or s["paused"] or not s["perms"].get(perm):
        return False
    if item.get("added_by") == uid:
        return True
    return bool(s["perms"].get("edit_others")) and item["sid"] in subjects_in_scope(cat, s)


def needs_review(data, uid, owner):
    if uid == owner:
        return False
    s = data["supervisors"].get(str(uid))
    return bool(data["settings"]["review"] or (s and s["perms"].get("review")))


def scope_label_universe(cat, spec):
    """(levels, sems, subjects) available under one specialization: lists of (key, name)."""
    i, j, k = (int(x) for x in spec.split("."))
    levels = cat["colleges"][i]["years"][j]["specializations"][k].get("levels", [])
    lv = [(n, l["name"]) for n, l in enumerate(levels)]
    sems, subs = {}, {}
    for l in levels:
        for n, sm in enumerate(l.get("semesters", [])):
            sems.setdefault(n, sm["name"])
            for sid in sm.get("subjects", []):
                subs.setdefault(sid, cat["subjects"].get(sid, {}).get("name", sid))
    return lv, sorted(sems.items()), list(subs.items())


def toggle_scope_item(sc, field, key, universe_keys):
    """Toggle one level/semester/subject inside a scope. None = all. Returns False if it would leave none."""
    cur = sc[field]
    if cur is None:
        new = [k for k in universe_keys if k != key]
    elif key in cur:
        new = [k for k in cur if k != key]
    else:
        new = cur + [key]
    if not new:
        return False
    sc[field] = None if set(new) >= set(universe_keys) else new
    return True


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
