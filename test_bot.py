"""Offline tests for the lectures bot. No token and no network needed.

Run: python test_bot.py
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import bot  # module import must not need a token
import menu

HERE = Path(__file__).resolve().parent


def sample():
    return {
        "subjects": {"a": {"name": "تفاضل وتكامل"}, "b": {"name": "الفيزياء"}},
        "lectures": {"a": [
            {"no": 10, "type": "online", "title": "التكامل", "doctor": "د. س", "by": "ع", "file": "x"},
            {"no": 1, "type": "inperson", "title": "النهايات", "doctor": "د. س", "by": "ع", "file": "y"},
            {"no": 1, "type": "online", "title": "النهايات", "doctor": "د. س", "by": "ع", "file": "z"},
        ]},
        "specializations": [
            {"name": "الأمن السيبراني", "levels": [
                {"name": "المستوى الأول", "semesters": [{"name": "الفصل الأول", "subjects": ["a", "b"]}]}]},
        ],
    }


def two_specs():
    c = sample()
    c["specializations"].append({"name": "علوم الحاسوب", "levels": [
        {"name": "المستوى الأول", "semesters": [{"name": "الفصل الأول", "subjects": ["a"]}]},
        {"name": "المستوى الثاني", "semesters": [{"name": "الفصل الأول", "subjects": []}]}]})
    return c


class NamingTests(unittest.TestCase):
    LEC = {"no": 1, "type": "online", "title": "النهايات", "doctor": "د. اسكندر أمير", "by": "عبد الله مبارك"}

    def test_filename(self):
        self.assertEqual(menu.lecture_filename(self.LEC),
                         "1 (أونلاين) - النهايات - د. اسكندر أمير - إعداد عبد الله مبارك.pdf")

    def test_label(self):
        self.assertEqual(menu.lecture_label(self.LEC), "المحاضرة 1 (أونلاين) - النهايات - د. اسكندر أمير")

    def test_inperson(self):
        self.assertIn("(حضوري)", menu.lecture_label({**self.LEC, "type": "inperson"}))

    def test_bad_chars_removed(self):
        self.assertNotIn("/", menu.lecture_filename({**self.LEC, "title": "أ/ب"}))

    def test_caption_has_details(self):
        cap = menu.lecture_caption("تفاضل وتكامل", self.LEC)
        for part in ("تفاضل وتكامل", "1 (أونلاين)", "النهايات", "د. اسكندر أمير", "عبد الله مبارك"):
            self.assertIn(part, cap)


class MenuTests(unittest.TestCase):
    def test_single_options_skipped(self):
        v = menu.build_view(sample(), [])
        self.assertEqual(v["kind"], "subjects")
        self.assertEqual(v["path"], [0, 0, 0])
        self.assertIsNone(v["back"])

    def test_lectures_sorted_number_then_type(self):
        v = menu.build_view(sample(), [0, 0, 0, 0])
        self.assertEqual([l for l, _ in v["entries"]],
                         ["المحاضرة 1 (أونلاين) - النهايات - د. س", "المحاضرة 1 (حضوري) - النهايات - د. س", "المحاضرة 10 (أونلاين) - التكامل - د. س"])

    def test_back_from_lectures_is_subject_list(self):
        v = menu.build_view(sample(), [0, 0, 0, 0])
        self.assertEqual(v["back"], [0, 0, 0])

    def test_two_specs_shows_choice_and_back(self):
        c = two_specs()
        self.assertEqual(menu.build_view(c, [])["kind"], "menu")
        v = menu.build_view(c, [1])  # computer science has two levels
        self.assertEqual(v["kind"], "menu")
        self.assertEqual(v["back"], [])
        v = menu.build_view(c, [0])  # cyber: single level and semester skip to subjects
        self.assertEqual(v["path"], [0, 0, 0])
        self.assertEqual(v["back"], [])

    def test_shared_subject_one_set_of_files(self):
        c = two_specs()
        a = menu.build_view(c, [0, 0, 0, 0])["entries"]
        b = menu.build_view(c, [1, 0, 0, 0])["entries"]
        self.assertEqual([l for l, _ in a], [l for l, _ in b])

    def test_resolve_lecture(self):
        subject, lec = menu.resolve_lecture(sample(), [0, 0, 0, 0, 0])
        self.assertEqual((subject, lec["file"]), ("تفاضل وتكامل", "z"))

    def test_bad_paths(self):
        c = sample()
        for p in ([9], [0, 9], [0, 0, 0, 9], [0, 0, 0, 0, 9], [0, 0, 0, 5, 0]):
            v = menu.build_view(c, p)
            self.assertIn(v["kind"], ("empty", "menu", "subjects"))
        self.assertIsNone(menu.resolve_lecture(c, [0, 0, 0, 5, 0]))

    def test_empty_semester(self):
        self.assertEqual(menu.build_view(two_specs(), [1, 1])["kind"], "empty")

    def test_decode(self):
        self.assertEqual(menu.decode(menu.encode([0, 1, 2])), [0, 1, 2])
        self.assertIsNone(menu.decode("m:x"))

    def test_callback_data_limit(self):
        self.assertLessEqual(len(menu.encode([99, 99, 99, 99, 99]).encode()), 64)


class RealCatalogTests(unittest.TestCase):
    def test_shipped_files_exist(self):
        cat = menu.load(HERE / "catalog.json")
        for lecs in cat["lectures"].values():
            for lec in lecs:
                self.assertTrue((HERE / lec["file"]).is_file(), lec["file"])

    def test_welcome_credit(self):
        self.assertIn("إعداد عبد الله مبارك", bot.CONFIG["welcome"])


class OwnerTests(unittest.TestCase):
    class U:
        def __init__(self, uid):
            self.effective_user = type("X", (), {"id": uid})()

    def test_owner_only(self):
        os.environ["ADMIN_ID"] = "42"
        self.assertTrue(bot.is_owner(self.U(42)))
        self.assertFalse(bot.is_owner(self.U(7)))
        os.environ["ADMIN_ID"] = "0"
        self.assertFalse(bot.is_owner(self.U(0)))
        self.assertFalse(bot.is_owner(self.U(7)))

    def test_owner_link_forms(self):
        from profile_setup import owner_url
        for raw, want in (("@abc", "https://t.me/abc"), ("t.me/abc", "https://t.me/abc"),
                          ("https://t.me/abc", "https://t.me/abc"), ("javascript:x", "")):
            os.environ["OWNER_LINK"] = raw
            self.assertEqual(owner_url(), want)
        os.environ.pop("OWNER_LINK")
        self.assertEqual(owner_url(), "https://t.me/a3bm_11")  # default from config.json


class AddLectureTests(unittest.TestCase):
    def test_add_and_share(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for f in ("add_lecture.py", "menu.py"):
                (d / f).write_text((HERE / f).read_text(encoding="utf-8"), encoding="utf-8")
            pdf = d / "in.pdf"
            pdf.write_bytes(b"%PDF-1")
            run = lambda *a: subprocess.run([sys.executable, "add_lecture.py", *a], cwd=d, check=True,
                                            capture_output=True, text=True, encoding="utf-8")
            run("--spec", "س1", "--level", "م1", "--semester", "ف1", "--subject", "مادة",
                "--no", "1", "--type", "inperson", "--title", "ع", "--doctor", "د. ك", "--pdf", str(pdf))
            run("--spec", "س2", "--level", "م1", "--semester", "ف1", "--subject", "مادة")
            cat = json.loads((d / "catalog.json").read_text(encoding="utf-8"))
            self.assertEqual(len(cat["subjects"]), 1)
            self.assertEqual(len(cat["specializations"]), 2)
            lec = cat["lectures"]["subj1"][0]
            self.assertTrue((d / lec["file"]).is_file())
            self.assertIn("حضوري", lec["file"])


if __name__ == "__main__":
    unittest.main()
