"""Add a specialization, a subject or a lecture to catalog.json.

Add a lecture (creates the specialization/level/semester/subject if missing):
    python add_lecture.py --college "كلية العلوم التطبيقية" --year "2026-2027" \\
        --spec "الأمن السيبراني" --level "المستوى الأول" \\
        --semester "الفصل الأول" --subject "تفاضل وتكامل" \\
        --no 2 --type online --title "الاشتقاق" --doctor "د. اسكندر أمير" \\
        --pdf "/path/lecture2.pdf"

--type is online (أونلاين) or inperson (حضوري). --by defaults to "الطالب عبدالله مبارك".

Add a specialization or share a subject with another one (no files copied twice):
    python add_lecture.py --college "كلية العلوم التطبيقية" --year "2026-2027" \\
        --spec "علوم الحاسوب" --level "المستوى الأول" \\
        --semester "الفصل الأول" --subject "تفاضل وتكامل"

Anything that was marked "soon" (قريباً) opens as soon as you add content to it.
A subject is found by its name, so the same subject under two specializations
is one entry with one set of files. Lecture PDFs are stored once under
content/lectures/<subject id>/ and named from their details.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import menu

BASE = Path(__file__).resolve().parent
CATALOG = BASE / "catalog.json"


def find_or_add(items, name, extra=None):
    for it in items:
        if it["name"] == name:
            return it
    it = {"name": name}
    it.update(extra or {})
    items.append(it)
    return it


def subject_id(cat, name):
    for sid, s in cat["subjects"].items():
        if s["name"] == name:
            return sid
    n = len(cat["subjects"]) + 1
    while f"subj{n}" in cat["subjects"]:
        n += 1
    sid = f"subj{n}"
    cat["subjects"][sid] = {"name": name}
    return sid


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--college", default="كلية العلوم التطبيقية")
    ap.add_argument("--year", default="2026-2027")
    ap.add_argument("--spec", required=True)
    ap.add_argument("--level", required=True)
    ap.add_argument("--semester", required=True)
    ap.add_argument("--subject", required=True)
    ap.add_argument("--no", type=int)
    ap.add_argument("--type", choices=sorted(menu.TYPES), default="online")
    ap.add_argument("--title", default="")
    ap.add_argument("--doctor", default="")
    ap.add_argument("--by", default="الطالب عبدالله مبارك")
    ap.add_argument("--pdf")
    a = ap.parse_args(argv)

    cat = json.loads(CATALOG.read_text(encoding="utf-8")) if CATALOG.exists() else {}
    cat.setdefault("subjects", {})
    cat.setdefault("lectures", {})
    cat.setdefault("colleges", [])

    sid = subject_id(cat, a.subject)
    college = find_or_add(cat["colleges"], a.college, {"years": []})
    year = find_or_add(college["years"], a.year, {"specializations": []})
    spec = find_or_add(year["specializations"], a.spec, {"levels": []})
    level = find_or_add(spec["levels"], a.level, {"semesters": []})
    sem = find_or_add(level["semesters"], a.semester, {"subjects": []})
    for node in (college, year, spec, level, sem):
        node.pop("soon", None)
    if sid not in sem["subjects"]:
        sem["subjects"].append(sid)

    if a.pdf:
        if a.no is None:
            sys.exit("--no (رقم المحاضرة) مطلوب مع --pdf")
        pdf = Path(a.pdf)
        if not pdf.is_file() or pdf.suffix.lower() != ".pdf":
            sys.exit(f"الملف غير موجود أو ليس PDF: {a.pdf}")
        from datetime import datetime
        from zoneinfo import ZoneInfo
        lec = {"no": a.no, "type": a.type, "title": a.title, "doctor": a.doctor, "by": a.by,
               "date": datetime.now(ZoneInfo("Asia/Aden")).strftime("%d-%m-%Y")}
        dest_dir = BASE / "content" / "lectures" / sid
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / menu.lecture_filename(lec, menu.subject_file_name(cat, sid))
        shutil.copyfile(pdf, dest)
        lec["file"] = str(dest.relative_to(BASE))
        existing = cat["lectures"].setdefault(sid, [])
        existing[:] = [l for l in existing if not (l["no"] == lec["no"] and l.get("type") == lec["type"])]
        existing.append(lec)
        print("زر الطالب:", menu.lecture_label(lec))
        print("اسم الملف:", dest.name)

    CATALOG.write_text(json.dumps(cat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("تم تحديث catalog.json")


if __name__ == "__main__":
    main()
