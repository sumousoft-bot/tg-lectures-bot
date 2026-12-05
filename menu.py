"""Menu logic for the lectures bot. Pure functions, no telegram imports, so tests
can run without a token or network.

Content tree on disk:
    content/<specialization>/<academic year>/<level>/<subject>/<lecture>.pdf

Folder display names may carry a numeric prefix "NN - " that orders them and is
hidden from students. The college (Taiz University, Faculty of Applied Sciences)
is fixed in config.json, so the menu starts at the specialization.
"""
import re
from pathlib import Path

# Directory depths: 0=specialization, 1=academic year, 2=level, 3=subject.
# Files (PDF lectures) live at depth 4, inside a subject folder.
AUTO_SKIP_MAX_DEPTH = 3  # auto-skip spec/year/level listings that have exactly one entry

_PREFIX_RE = re.compile(r"^\d+\s*-\s*")
_DATE_RE = re.compile(r"^\d{2}-\d{2}-\d{4}$")


def natural_key(name):
    """Sort key: digits compare as numbers, so 2 comes before 10. Applied to the
    raw folder name so a numeric prefix ("01 - ", "02 - ") drives the order."""
    return [(0, int(t)) if t.isdigit() else (1, t) for t in re.split(r"(\d+)", name)]


def display_name(dirname):
    """Folder name without its ordering prefix: "01 - الأمن السيبراني" -> "الأمن السيبراني"."""
    return _PREFIX_RE.sub("", dirname).strip()


def clean_filename(name):
    """Drops a leading upload counter ("1-") that web uploads add to file names."""
    return re.sub(r"^\d+-(?=\S)", "", name)


def lecture_label(stem):
    """Button label for a PDF file name (without .pdf).

    "المحاضرة 1 (أونلاين) - النهايات - إعداد عبد الله مبارك - 05-12-2026"
        -> "المحاضرة 1 (أونلاين) - النهايات"
    Segments from "إعداد ..." or "د. ..." or a date onwards are dropped.
    """
    stem = clean_filename(stem)
    parts = [p.strip() for p in stem.split(" - ")]
    keep = []
    for p in parts:
        if keep and (p.startswith("إعداد") or p.startswith("د.") or p.startswith("د ") or _DATE_RE.match(p)):
            break
        keep.append(p)
    return " - ".join(keep)


def _children_dirs(base):
    if base is None or not base.is_dir():
        return []
    dirs = [p for p in base.iterdir() if p.is_dir() and not p.name.startswith(".")]
    dirs.sort(key=lambda p: natural_key(p.name))
    return dirs


def _pdf_files(base):
    if base is None or not base.is_dir():
        return []
    files = [p for p in base.iterdir() if p.is_file() and p.suffix.lower() == ".pdf"]
    files.sort(key=lambda p: natural_key(lecture_label(p.stem)))
    return files


def resolve_dir(root, indices):
    """Walk an index path (each index into the sorted listing at that depth). None if invalid."""
    base = Path(root)
    for i in indices:
        dirs = _children_dirs(base)
        if not isinstance(i, int) or i < 0 or i >= len(dirs):
            return None
        base = dirs[i]
    return base


def resolve_file(root, indices):
    """Index path of length 5: spec/year/level/subject/file. Returns the PDF Path or None."""
    if len(indices) != 5:
        return None
    base = resolve_dir(root, indices[:4])
    files = _pdf_files(base)
    i = indices[4]
    if not isinstance(i, int) or i < 0 or i >= len(files):
        return None
    return files[i]


def auto_skip(root, indices):
    """Descend through single-option spec/year/level listings so students only
    tap where there is a real choice. Subjects and files are always shown."""
    indices = list(indices)
    while len(indices) < AUTO_SKIP_MAX_DEPTH:
        base = resolve_dir(root, indices)
        if base is None:
            break
        dirs = _children_dirs(base)
        if len(dirs) == 1:
            indices.append(0)
        else:
            break
    return indices


def back_path(root, indices):
    """Nearest ancestor listing with at least two entries, else None (no back button)."""
    for k in range(len(indices) - 1, -1, -1):
        prefix = indices[:k]
        if len(_children_dirs(resolve_dir(root, prefix))) >= 2:
            return prefix
    return None


def build_view(root, indices):
    """What to show for an index path.

    Returns {"kind": "menu"|"files"|"empty", "path": resolved indices,
             "entries": [(label, child_path)], "back": path or None}.
    "menu" lists folders (spec/year/level/subject), "files" lists a subject's PDFs.
    """
    indices = auto_skip(root, indices)
    base = resolve_dir(root, indices)
    if base is None:
        return {"kind": "empty", "path": indices, "entries": [], "back": back_path(root, indices)}
    if len(indices) == 4:  # a subject was selected
        files = _pdf_files(base)
        entries = [(lecture_label(f.stem), indices + [i]) for i, f in enumerate(files)]
        kind = "files" if files else "empty"
        return {"kind": kind, "path": indices, "entries": entries, "back": indices[:3]}
    dirs = _children_dirs(base)
    entries = [(display_name(d.name), indices + [i]) for i, d in enumerate(dirs)]
    kind = "menu" if dirs else "empty"
    return {"kind": kind, "path": indices, "entries": entries, "back": back_path(root, indices)}


def encode(path):
    return "m:" + "/".join(str(i) for i in path) if path else "m"


def decode(data):
    """Parse callback data into an index path, or None if malformed."""
    if data == "m":
        return []
    if not data.startswith("m:"):
        return None
    try:
        return [int(x) for x in data[2:].split("/")]
    except ValueError:
        return None


def stats(root):
    """Per-specialization counts, for the admin /stats command."""
    out = []
    for spec in _children_dirs(Path(root)):
        years = _children_dirs(spec)
        levels = [lv for y in years for lv in _children_dirs(y)]
        subjects = [s for lv in levels for s in _children_dirs(lv)]
        files = [f for s in subjects for f in _pdf_files(s)]
        out.append({
            "spec": display_name(spec.name),
            "years": len(years),
            "levels": len(levels),
            "subjects": len(subjects),
            "files": len(files),
        })
    return out
