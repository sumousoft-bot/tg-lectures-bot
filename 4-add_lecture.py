"""Add a lecture PDF to the content tree.

Usage:
    python add_lecture.py "الأمن السيبراني" "2026-2027" "المستوى الأول" "تفاضل وتكامل - د. اسكندر أمير" "المحاضرة 1 (أونلاين) - النهايات.pdf"

Folders are created when missing, with the next numeric prefix ("03 - ...")
so their order stays fixed. The PDF is copied in with its file name as is:
"المحاضرة N (أونلاين)[ - عنوان قصير].pdf" and anything from " - إعداد" on is
hidden from the button label.
"""
import shutil
import sys
from pathlib import Path

import menu

BASE = Path(__file__).resolve().parent
CONTENT = BASE / "content"


def ensure_dir(parent, display):
    for d in menu._children_dirs(parent):
        if menu.display_name(d.name) == display:
            return d
    n = len(menu._children_dirs(parent)) + 1
    d = parent / f"{n:02d} - {display}"
    d.mkdir(parents=True)
    return d


def main(argv):
    if len(argv) != 6:
        sys.exit(__doc__)
    spec, year, level, subject, pdf_arg = argv[1:6]
    pdf = Path(pdf_arg)
    if not pdf.is_file() or pdf.suffix.lower() != ".pdf":
        sys.exit(f"الملف غير موجود أو ليس PDF: {pdf_arg}")
    base = ensure_dir(CONTENT, spec)
    base = ensure_dir(base, year)
    base = ensure_dir(base, level)
    base = ensure_dir(base, subject)
    dest = base / pdf.name
    if pdf.resolve() != dest.resolve():
        shutil.copyfile(pdf, dest)
    print(f"أضيفت: {dest.relative_to(CONTENT)}")
    print(f"زر الطالب: {menu.lecture_label(dest.stem)}")


if __name__ == "__main__":
    main(sys.argv)
