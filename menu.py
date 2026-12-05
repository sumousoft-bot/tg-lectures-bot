"""Menu logic for the lectures bot. Pure functions, no telegram imports, so tests
can run without a token or network.

All content is described in catalog.json:
  subjects:        id -> {"name": ...}                       (one entry per subject)
  lectures:        subject id -> [lecture, ...]              (files live once, here)
  specializations: [{name, levels: [{name, semesters: [{name, subjects: [ids]}]}]}]

A subject id can be listed under many specializations, levels and semesters, and
its lectures are stored once. The college is fixed in config.json.

Menu path (list of indices): [specialization, level, semester, subject, lecture].
"""
import json
import re
from pathlib import Path

AUTO_SKIP_MAX_DEPTH = 3  # spec/level/semester listings with one entry are skipped

TYPES = {"online": "أونلاين", "inperson": "حضوري"}
_TYPE_ORDER = {"online": 0, "inperson": 1}
_BAD_CHARS = re.compile(r'[\\/:*?"<>|\r\n]+')


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---- lecture naming -------------------------------------------------------

def type_ar(lec):
    return TYPES.get(lec.get("type"), TYPES["online"])


def lecture_number_type(lec):
    """"1 (أونلاين)" """
    return f"{lec['no']} ({type_ar(lec)})"


def lecture_label(lec):
    """Button text: "المحاضرة" + number, type, title, doctor."""
    parts = ["المحاضرة " + lecture_number_type(lec), lec.get("title", "")]
    if lec.get("doctor"):
        parts.append(lec["doctor"])
    return " - ".join(p for p in parts if p)


def lecture_filename(lec):
    """File name the student receives:
    "1 (أونلاين) - النهايات - د. اسكندر أمير - إعداد عبد الله مبارك.pdf" """
    parts = [lecture_number_type(lec), lec.get("title", "")]
    if lec.get("doctor"):
        parts.append(lec["doctor"])
    if lec.get("by"):
        parts.append("إعداد " + lec["by"])
    name = _BAD_CHARS.sub(" ", " - ".join(p for p in parts if p)).strip()
    return name + ".pdf"


def lecture_caption(subject_name, lec):
    lines = [
        f"📚 المادة: {subject_name}",
        f"🔢 المحاضرة: {lecture_number_type(lec)}",
    ]
    if lec.get("title"):
        lines.append(f"📝 العنوان: {lec['title']}")
    if lec.get("doctor"):
        lines.append(f"👨‍🏫 الدكتور: {lec['doctor']}")
    if lec.get("by"):
        lines.append(f"✍️ إعداد {lec['by']}")
    return "\n".join(lines)


# ---- tree access ----------------------------------------------------------

def _specs(cat):
    return cat.get("specializations", [])


def _subject_ids(cat, indices):
    """Subject ids under a [spec, level, semester] path, skipping unknown ids."""
    node = _node(cat, indices[:3])
    if node is None:
        return []
    return [s for s in node.get("subjects", []) if s in cat.get("subjects", {})]


def lectures_of(cat, subject_id):
    lecs = list(cat.get("lectures", {}).get(subject_id, []))
    lecs.sort(key=lambda l: (l.get("no", 0), _TYPE_ORDER.get(l.get("type"), 0)))
    return lecs


def _node(cat, indices):
    """The spec/level/semester dict at an index path of length 0..3 (None if invalid)."""
    node = {"levels": _specs(cat)}
    keys = ["levels", "levels", "semesters"]  # root.levels = specializations
    for depth, i in enumerate(indices):
        items = node.get(keys[depth], [])
        if not isinstance(i, int) or i < 0 or i >= len(items):
            return None
        node = items[i]
    return node


def _entries_at(cat, indices):
    """Folder-like entries (names) for a path of length 0..2."""
    if len(indices) == 0:
        return [s["name"] for s in _specs(cat)]
    node = _node(cat, indices)
    if node is None:
        return None
    key = "levels" if len(indices) == 1 else "semesters"
    return [x["name"] for x in node.get(key, [])]


def resolve_lecture(cat, indices):
    """Index path of length 5 -> (subject_name, lecture dict) or None."""
    if len(indices) != 5:
        return None
    sids = _subject_ids(cat, indices)
    si, li = indices[3], indices[4]
    if not isinstance(si, int) or si < 0 or si >= len(sids):
        return None
    lecs = lectures_of(cat, sids[si])
    if not isinstance(li, int) or li < 0 or li >= len(lecs):
        return None
    return cat["subjects"][sids[si]]["name"], lecs[li]


def auto_skip(cat, indices):
    """Descend through single-option spec/level/semester listings."""
    indices = list(indices)
    while len(indices) < AUTO_SKIP_MAX_DEPTH:
        names = _entries_at(cat, indices)
        if names is not None and len(names) == 1:
            indices.append(0)
        else:
            break
    return indices


def back_path(cat, indices):
    """Nearest ancestor page that is a real choice, or None on the landing page."""
    for k in range(len(indices) - 1, -1, -1):
        q = auto_skip(cat, indices[:k])
        if q != list(indices):
            return q
    return None


def build_view(cat, indices):
    """Returns {"kind": "menu"|"subjects"|"lectures"|"empty", "path", "entries", "back"}.
    entries is a list of (label, child_path)."""
    indices = auto_skip(cat, indices)
    back = back_path(cat, indices)
    n = len(indices)
    if n < 3:
        names = _entries_at(cat, indices)
        if not names:
            return {"kind": "empty", "path": indices, "entries": [], "back": back}
        return {"kind": "menu", "path": indices,
                "entries": [(nm, indices + [i]) for i, nm in enumerate(names)], "back": back}
    if n == 3:
        sids = _subject_ids(cat, indices)
        if not sids:
            return {"kind": "empty", "path": indices, "entries": [], "back": back}
        return {"kind": "subjects", "path": indices,
                "entries": [(cat["subjects"][s]["name"], indices + [i]) for i, s in enumerate(sids)],
                "back": back}
    sids = _subject_ids(cat, indices)
    si = indices[3]
    if n != 4 or si < 0 or si >= len(sids):
        return {"kind": "empty", "path": indices, "entries": [], "back": back}
    lecs = lectures_of(cat, sids[si])
    if not lecs:
        return {"kind": "empty", "path": indices, "entries": [], "back": back}
    return {"kind": "lectures", "path": indices,
            "entries": [(lecture_label(l), indices + [i]) for i, l in enumerate(lecs)], "back": back}


def encode(path):
    return "m:" + "/".join(str(i) for i in path) if path else "m"


def decode(data):
    if data == "m":
        return []
    if not data.startswith("m:"):
        return None
    try:
        return [int(x) for x in data[2:].split("/")]
    except ValueError:
        return None


def stats(cat):
    out = []
    for spec in _specs(cat):
        sids = set()
        levels = spec.get("levels", [])
        for lv in levels:
            for sem in lv.get("semesters", []):
                sids.update(s for s in sem.get("subjects", []) if s in cat.get("subjects", {}))
        files = sum(len(cat.get("lectures", {}).get(s, [])) for s in sids)
        out.append({"spec": spec["name"], "levels": len(levels), "subjects": len(sids), "files": files})
    return out
