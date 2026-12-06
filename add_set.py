"""Add a whole subject (lectures, summaries, extras) from a folder of PDFs.

    python add_set.py --folder ./pdfs --subject "لغة عربية 101" --sid arabic101_2025 \\
        --year "2026/2025 · سنوات سابقة" --spec "الأمن السيبراني" \\
        --level "المستوى الأول" --semester "الفصل الأول"

Add --college "..." for another college (default كلية العلوم التطبيقية). Missing
year/specialization/level/semester are created, so a new branch appears in the
bot as soon as it has files. Nothing is shown empty.

File names are read like this (anything after the title, such as " - أمن سيبراني -
إعداد ... - 05-12-2026" or a hash suffix, is ignored):
    محاضرة 4 - العنوان            lecture 4
    ملخص محاضرة 4 - العنوان       summary of lecture 4
    مراجعة عامة - العنوان         extra (section "مواد مهمة أخرى")
    ملخص مراجعة عامة - العنوان    extra
    تمارين ... / نشاط ... / نموذج امتحان ...   extra (exam models go to the exam section)
Extras are numbered in file order. Files are copied to content/sets/<sid>/ with plain
ASCII names (L01, S01, X1). Re-running replaces the subject's files. Run check_catalog.py
and test_bot.py afterwards, then push.
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

import add_lecture as al

BASE = Path(__file__).resolve().parent
CATALOG = BASE / "catalog.json"
STOP = re.compile(r"\s+-\s+(أمن سيبراني|إعداد|د\.|\d{2}-\d{2}-\d{4})")
LEC = re.compile(r"^(ملخص\s+)?(?:المحاضرة|محاضرة)\s+(\d+)\s*-\s*(.+)$")
EXAM = re.compile(r"(نموذج|امتحان|اختبار)")


def clean(stem):
    stem = re.sub(r"-[0-9a-f]{8}$", "", stem)
    return STOP.split(stem)[0].strip()


def parse(folder):
    lec, summ, extras = {}, {}, []
    for f in sorted(Path(folder).glob("*.pdf")):
        core = clean(f.stem)
        m = LEC.match(core)
        if m:
            (summ if m.group(1) else lec)[int(m.group(2))] = (m.group(3).strip(), f)
        else:
            kind = "exam" if EXAM.search(core) else "extra"
            extras.append((kind, core, f))
    return lec, summ, extras


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--folder", required=True)
    ap.add_argument("--subject", required=True)
    ap.add_argument("--sid", required=True)
    ap.add_argument("--college", default="كلية العلوم التطبيقية")
    ap.add_argument("--year", required=True)
    ap.add_argument("--spec", required=True)
    ap.add_argument("--level", required=True)
    ap.add_argument("--semester", required=True)
    ap.add_argument("--by", default="الطالب عبدالله مبارك")
    a = ap.parse_args(argv)

    lec, summ, extras = parse(a.folder)
    if not lec and not extras:
        sys.exit("no PDFs found")
    for n in summ:
        if n not in lec:
            print(f"note: summary {n} has no lecture file")
    cat = json.loads(CATALOG.read_text(encoding="utf-8"))
    cat["subjects"][a.sid] = {"name": a.subject}
    college = al.find_or_add(cat["colleges"], a.college, {"years": []})
    year = al.find_or_add(college["years"], a.year, {"specializations": []})
    spec = al.find_or_add(year["specializations"], a.spec, {"levels": []})
    level = al.find_or_add(spec["levels"], a.level, {"semesters": []})
    sem = al.find_or_add(level["semesters"], a.semester, {"subjects": []})
    for node in (college, year, spec, level, sem):
        node.pop("soon", None)
    if a.sid not in sem["subjects"]:
        sem["subjects"].append(a.sid)

    dest = BASE / "content" / "sets" / a.sid
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    out = []

    def put(src, name, rec):
        shutil.copyfile(src, dest / name)
        rec["file"] = str((dest / name).relative_to(BASE))
        rec["by"] = a.by
        out.append(rec)

    for n in sorted(lec):
        title, f = lec[n]
        put(f, f"L{n:02d}.pdf", {"no": n, "title": title})
        if n in summ:
            put(summ[n][1], f"S{n:02d}.pdf", {"no": n, "kind": "summary", "title": title})
    counters = {"exam": 0, "extra": 0}
    for kind, title, f in extras:
        counters[kind] += 1
        put(f, f"{'E' if kind == 'exam' else 'X'}{counters[kind]}.pdf", {"no": counters[kind], "kind": kind, "title": title})
    cat["lectures"][a.sid] = out
    CATALOG.write_text(json.dumps(cat, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{a.subject}: {len(lec)} lectures, {len(summ)} summaries, {len(extras)} extras")


if __name__ == "__main__":
    main()
