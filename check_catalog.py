"""Checks catalog.json is tidy. Run: python check_catalog.py   (exit 1 on any problem)

- every subject id used in a semester exists, and every lecture file exists
- no duplicate names at the same level, no empty names, no stray spaces
- no subject listed twice in one semester
- warns about branches with no content (they are hidden from students)
"""
import json
import sys
from pathlib import Path

import menu

BASE = Path(__file__).resolve().parent


def check(cat, base=BASE):
    errors, warnings = [], []

    def walk(nodes, depth, trail):
        seen = set()
        for n in nodes:
            name = n.get("name", "")
            here = trail + [name]
            if not name or name != name.strip() or "  " in name:
                errors.append(f"bad name at {' > '.join(here)!r}")
            if name in seen:
                errors.append(f"duplicate name {' > '.join(here)!r}")
            seen.add(name)
            if not menu.has_content(cat, n, depth):
                warnings.append(f"hidden (no content): {' > '.join(here)}")
            if depth == menu.SUBJECTS_DEPTH - 1:
                sids = n.get("subjects", [])
                if len(sids) != len(set(sids)):
                    errors.append(f"subject listed twice in {' > '.join(here)}")
                for s in sids:
                    if s not in cat.get("subjects", {}):
                        errors.append(f"unknown subject id {s} in {' > '.join(here)}")
            else:
                walk(n.get(menu.CHILD[depth], []), depth + 1, here)

    walk(cat.get("colleges", []), 0, [])
    for sid, lecs in cat.get("lectures", {}).items():
        if sid not in cat.get("subjects", {}):
            errors.append(f"lectures for unknown subject {sid}")
        for l in lecs:
            if not (Path(base) / l.get("file", "")).is_file():
                errors.append(f"missing file {l.get('file')} ({sid})")
    return errors, warnings


if __name__ == "__main__":
    cat = json.loads((BASE / "catalog.json").read_text(encoding="utf-8"))
    errs, warns = check(cat)
    for w in warns:
        print("note:", w)
    for e in errs:
        print("ERROR:", e)
    print("OK" if not errs else f"{len(errs)} problem(s)")
    sys.exit(1 if errs else 0)
