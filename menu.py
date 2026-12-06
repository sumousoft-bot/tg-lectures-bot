"""Menu logic for the lectures bot. Pure functions, no telegram imports, so tests
can run without a token or network.

All content is described in catalog.json:
  subjects:  id -> {"name": ...}                  (one entry per subject)
  lectures:  subject id -> [lecture, ...]         (files live once, here)
  colleges:  [{name, years: [{name, specializations: [{name, levels:
             [{name, semesters: [{name, subjects: [ids]}]}]}]}]}]

Branches with no content (no subject with a file below them) are hidden from students, so the
menu only shows what exists. A node marked "soon": true is hidden even if it has content.
A subject id can be listed under many semesters, levels and specializations, and
its lectures are stored once.

Menu path (list of indices): [college, year, specialization, level, semester,
subject, lecture]. Every step is always shown, even with a single option.
"""
import json
import re
from pathlib import Path

KEYS = ["colleges", "years", "specializations", "levels", "semesters"]  # child list per depth 0..4
SUBJECTS_DEPTH = 5   # path length at which a semester is open and its subjects are listed
LECTURES_DEPTH = 6   # path length at which a subject is open and its lectures are listed
SOON = "قريباً"
SOON_DATA = "x"

TYPES = {"online": "أونلاين", "inperson": "حضوري"}
_TYPE_ORDER = {"online": 0, "inperson": 1}
# kind: what the file is. No "kind" field means the prepared full lecture (all older lectures).
KINDS = {"full": "المحاضرة", "summary": "ملخص المحاضرة", "original": "المحاضرة الأصل",
         "exam": "نموذج امتحان", "extra": "مادة مهمة", "exercise": "تمارين", "booklet": "ملزمة",
         "audio": "🎧 تسجيل صوتي"}
# Files of these kinds are not lectures: each has its own section button inside the subject.
SECTIONS = {"exam": "📝 نماذج الامتحانات", "extra": "📎 مواد مهمة أخرى", "exercise": "✏️ تمارين", "booklet": "📖 الملزمة",
            "audio": "🎧 الصوتيات"}
SECTION_INDEX = {-1: "exam", -2: "extra", -3: "exercise", -4: "booklet", -5: "audio"}   # last number of a menu path (callback) that opens a section
SECTION_PATH = {v: k for k, v in SECTION_INDEX.items()}
KIND_ORDER = {"full": 0, "summary": 1, "original": 2}


ENABLE_ORIGINAL = False   # the doctor's original file kind: hidden from upload and menu until switched on


def kind_of(lec):
    k = lec.get("kind")
    return k if k in KINDS else "full"
_BAD_CHARS = re.compile(r'[\\/:*?"<>|\r\n]+')


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


# ---- lecture naming -------------------------------------------------------

def type_ar(lec):
    return TYPES.get(lec.get("type"), TYPES["online"])


def lecture_number_type(lec):
    """"1 (أونلاين)". Files with no type (older years) show only the number."""
    if lec.get("type") not in TYPES:
        return str(lec["no"])
    return f"{lec['no']} ({type_ar(lec)})"


def _doc(lec):
    d = (lec.get("doctor") or "").strip()
    return "" if d in ("-", "—", ".") else d


def kind_name(lec):
    if kind_of(lec) in SECTIONS:
        if lec["no"] >= 90:   # book/booklet sets carry no lecture number
            return KINDS[kind_of(lec)]
        return f"{KINDS[kind_of(lec)]} {lec['no']}"
    return KINDS[kind_of(lec)] + " " + lecture_number_type(lec)


SHORT_KINDS = {"full": "المحاضرة", "summary": "الملخص", "original": "الأصل"}


def button_label(lec):
    """Short button text in lecture menus: 'المحاضرة 2 - الرسالة' — number + title only,
    no type word, no doctor. Section items keep the full lecture_label."""
    if kind_of(lec) in SECTIONS:
        return lecture_label(lec)
    parts = [f"{SHORT_KINDS[kind_of(lec)]} {lec['no']}"]
    if lec.get("title"):
        parts.append(lec["title"])
    return " - ".join(parts)


def lecture_label(lec):
    """Button text: kind name + number, type, title, doctor."""
    parts = [kind_name(lec), lec.get("title", "")]
    if _doc(lec):
        parts.append(_doc(lec))
    return " - ".join(p for p in parts if p)


def subject_file_name(cat, sid):
    """The subject's name as used in delivered file names, e.g. 'اللغة العربية'."""
    return cat["subjects"].get(sid, {}).get("file_name")


def lecture_filename(lec, subj_file=None):
    """File name the student receives.
    New shape (entries with a date and a subject file_name):
    "اللغة العربية - م2 (أونلاين) - ملخص الرسالة وأنواعها وشروط الرسالة الإدارية - د. ماجد الجعفري - 05-12-2026 - إعداد الطالب عبدالله مبارك.pdf"
    Legacy shape otherwise:
    "المحاضرة 1 (أونلاين) - النهايات - د. اسكندر أمير - إعداد الطالب عبدالله مبارك.pdf" """
    ext = "pdf"
    f = lec.get("file", "")
    if "." in f:
        ext = f.rsplit(".", 1)[-1]
    k = kind_of(lec)
    if lec.get("date") and subj_file:
        parts = [subj_file, f"م{lec['no']}" + ("" if k in SECTIONS else f" ({type_ar(lec)})")]
        title = lec.get("title", "")
        if k == "summary":
            title = "ملخص " + title
        parts.append(title)
        if _doc(lec):
            parts.append(_doc(lec))
        parts.append(lec["date"])
        if lec.get("by"):
            parts.append("إعداد " + lec["by"])
        name = _BAD_CHARS.sub(" ", " - ".join(p for p in parts if p)).strip()
        return name + "." + ext
    parts = [kind_name(lec), lec.get("title", "")]
    if _doc(lec):
        parts.append(_doc(lec))
    if lec.get("by") and k != "original":
        parts.append("إعداد " + lec["by"])
    name = _BAD_CHARS.sub(" ", " - ".join(p for p in parts if p)).strip()
    return name + "." + ext


def lecture_caption(subject_name, lec):
    lines = [
        f"📚 المادة: {subject_name}",
        f"🔢 {KINDS[kind_of(lec)]}" + (f": {lec['no'] if kind_of(lec) in SECTIONS else lecture_number_type(lec)}"
                                       if not (kind_of(lec) in SECTIONS and lec['no'] >= 90) else ""),
    ]
    if lec.get("title"):
        lines.append(f"📝 العنوان: {lec['title']}")
    if _doc(lec):
        lines.append(f"👨‍🏫 الدكتور: {lec['doctor']}")
    if lec.get("by") and kind_of(lec) != "original":
        lines.append(f"✍️ إعداد {lec['by']}")
    return "\n".join(lines)


# ---- tree access ----------------------------------------------------------

def _node(cat, indices):
    """The dict at an index path of length 0..5 (root for []), or None if invalid."""
    node = cat
    for depth, i in enumerate(indices):
        if depth >= len(KEYS):
            return None
        items = node.get(KEYS[depth], [])
        if not isinstance(i, int) or i < 0 or i >= len(items):
            return None
        node = items[i]
    return node


def _subject_ids(cat, indices):
    node = _node(cat, indices[:SUBJECTS_DEPTH])
    if node is None:
        return []
    return [s for s in node.get("subjects", []) if s in cat.get("subjects", {})]


def lectures_of(cat, subject_id):
    lecs = [l for l in cat.get("lectures", {}).get(subject_id, [])
            if l.get("kind") not in SECTIONS and (ENABLE_ORIGINAL or l.get("kind") != "original")]
    lecs.sort(key=lambda l: (l.get("no", 0), _TYPE_ORDER.get(l.get("type"), 0), KIND_ORDER[kind_of(l)]))
    return lecs


def section_items(cat, subject_id, key):
    """Files of one section (exam / extra) of a subject, by number."""
    items = [l for l in cat.get("lectures", {}).get(subject_id, []) if l.get("kind") == key]
    return sorted(items, key=lambda l: (l.get("no", 0), l.get("title", "")))


def section_entries(cat, subject_id, path):
    """One button per section that has files."""
    return [(SECTIONS[k], path + [SECTION_PATH[k]]) for k in SECTIONS if section_items(cat, subject_id, k)]


def resolve_section(cat, indices):
    """Path [.. subject, -1|-2] -> (subject_name, section_name, items) or None."""
    if len(indices) != LECTURES_DEPTH + 1 or indices[LECTURES_DEPTH] not in SECTION_INDEX:
        return None
    sids = _subject_ids(cat, indices)
    si = indices[SUBJECTS_DEPTH]
    if not isinstance(si, int) or not 0 <= si < len(sids):
        return None
    key = SECTION_INDEX[indices[LECTURES_DEPTH]]
    items = section_items(cat, sids[si], key)
    return (cat["subjects"][sids[si]]["name"], SECTIONS[key], items) if items else None


def groups_of(cat, subject_id):
    """Lectures of a subject, one group per (number, type): [full, summary, original] as available."""
    out, index = [], {}
    for l in lectures_of(cat, subject_id):
        key = (l.get("no"), l.get("type"))
        if key not in index:
            index[key] = len(out)
            out.append([])
        out[index[key]].append(l)
    return out


def resolve_group(cat, indices):
    """Index path of length 7 -> (subject_name, [lectures of that number]) or None."""
    if len(indices) != LECTURES_DEPTH + 1:
        return None
    sids = _subject_ids(cat, indices)
    si, gi = indices[SUBJECTS_DEPTH], indices[LECTURES_DEPTH]
    if not isinstance(si, int) or si < 0 or si >= len(sids):
        return None
    groups = groups_of(cat, sids[si])
    if not isinstance(gi, int) or gi < 0 or gi >= len(groups):
        return None
    return cat["subjects"][sids[si]]["name"], groups[gi]


def resolve_lecture(cat, indices):
    """Path of length 7 -> (subject_name, first lecture of the group) or None."""
    g = resolve_group(cat, indices)
    return (g[0], g[1][0]) if g else None




def choice_entries(group, path):
    """Buttons for a lecture number that has several kinds: each kind, then "all"."""
    entries = [(SHORT_KINDS[kind_of(l)], path + [i]) for i, l in enumerate(group)]
    entries.append(("📦 الكل", path + [len(group)]))
    return entries


def has_content(cat, node, depth):
    """True if the node (at menu depth 0..4, 5 = semester) has at least one subject with files below it."""
    if node.get("soon"):
        return False
    if depth == SUBJECTS_DEPTH - 1:  # semester
        return any(lectures_of(cat, s) or section_entries(cat, s, [])
                   for s in node.get("subjects", []) if s in cat.get("subjects", {}))
    return any(has_content(cat, ch, depth + 1) for ch in node.get(CHILD[depth], []))


CHILD = ["years", "specializations", "levels", "semesters"]


def is_open(cat, indices):
    """True if every step on the path exists and none of them is marked soon."""
    node = cat
    for depth, i in enumerate(indices[:SUBJECTS_DEPTH]):
        items = node.get(KEYS[depth], [])
        if not isinstance(i, int) or i < 0 or i >= len(items):
            return False
        node = items[i]
        if node.get("soon"):
            return False
    return True


def breadcrumb(cat, indices):
    """Names along the path (college .. semester)."""
    names, node = [], cat
    for depth, i in enumerate(indices[:SUBJECTS_DEPTH]):
        items = node.get(KEYS[depth], [])
        if not isinstance(i, int) or i < 0 or i >= len(items):
            break
        node = items[i]
        names.append(node["name"])
    return names


def back_path(indices):
    return list(indices[:-1]) if indices else None


def build_view(cat, indices):
    """Returns {"kind": "menu"|"subjects"|"lectures"|"empty", "path", "entries", "back"}.
    entries is a list of (label, callback_path); callback_path None means "soon"."""
    indices = list(indices)
    n = len(indices)
    back = back_path(indices)
    empty = {"kind": "empty", "path": indices, "entries": [], "back": back}
    if n > LECTURES_DEPTH or not is_open(cat, indices):
        return empty
    if n < SUBJECTS_DEPTH:
        node = _node(cat, indices)
        items = node.get(KEYS[n], []) if node else []
        if not items:
            return empty
        entries = [(it["name"], indices + [i]) for i, it in enumerate(items) if has_content(cat, it, n)]
        if not entries:
            return empty
        return {"kind": "menu", "path": indices, "entries": entries, "back": back}
    sids = _subject_ids(cat, indices)
    if n == SUBJECTS_DEPTH:
        if not sids:
            return empty
        entries = []
        for i, s in enumerate(sids):
            name = cat["subjects"][s]["name"]
            if lectures_of(cat, s) or section_entries(cat, s, []):
                entries.append((name, indices + [i]))
        if not entries:
            return empty
        return {"kind": "subjects", "path": indices, "entries": entries, "back": back}
    si = indices[SUBJECTS_DEPTH]
    if si < 0 or si >= len(sids):
        return empty
    groups = groups_of(cat, sids[si])
    entries = [(button_label(g[0]), indices + [i]) for i, g in enumerate(groups)]
    entries += section_entries(cat, sids[si], indices)
    if not entries:
        return empty
    return {"kind": "lectures", "path": indices, "entries": entries, "back": back}


def section_view(cat, indices):
    """View of one section: one button per file. None if the path is not a valid section."""
    found = resolve_section(cat, indices[:LECTURES_DEPTH + 1])
    if not found:
        return None
    return {"kind": "section", "path": list(indices), "title": found[1], "back": list(indices[:LECTURES_DEPTH]),
            "entries": [(lecture_label(l), list(indices) + [i]) for i, l in enumerate(found[2])]}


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
    """Per specialization name: levels listed, distinct subjects and lectures reachable."""
    acc = {}
    for col in cat.get("colleges", []):
        for yr in col.get("years", []):
            for sp in yr.get("specializations", []):
                a = acc.setdefault(sp["name"], {"levels": 0, "sids": set()})
                for lv in sp.get("levels", []):
                    if lv.get("soon"):
                        continue
                    a["levels"] += 1
                    for sem in lv.get("semesters", []):
                        if sem.get("soon"):
                            continue
                        a["sids"].update(s for s in sem.get("subjects", []) if s in cat.get("subjects", {}))
    return [{"spec": name, "levels": a["levels"], "subjects": len(a["sids"]),
             "files": sum(len(cat.get("lectures", {}).get(s, [])) for s in a["sids"])}
            for name, a in acc.items()]
