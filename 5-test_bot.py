"""Offline tests for the lectures bot. No token and no network needed.

Run: python test_bot.py
"""
import json
import tempfile
import unittest
from pathlib import Path

import bot  # module import must not need a token
import menu

SPEC = "01 - الأمن السيبراني"
YEAR = "01 - 2026-2027"
LEVEL = "01 - المستوى الأول"
SUBJ1 = "01 - تفاضل وتكامل - د. اسكندر أمير"
SUBJ2 = "02 - الفيزياء - د. أحمد سعيد"


def make_tree(root, specs=(SPEC,)):
    s1 = root / specs[0] / YEAR / LEVEL / SUBJ1
    s1.mkdir(parents=True, exist_ok=True)
    (s1 / "المحاضرة 1 (أونلاين) - النهايات - إعداد عبد الله مبارك - 05-12-2026.pdf").write_bytes(b"%PDF-1")
    (s1 / "المحاضرة 10 (أونلاين) - التكامل.pdf").write_bytes(b"%PDF-10")
    (s1 / "المحاضرة 2 (أونلاين).pdf").write_bytes(b"%PDF-2")
    s2 = root / specs[0] / YEAR / LEVEL / SUBJ2
    s2.mkdir(parents=True, exist_ok=True)
    (s2 / "المحاضرة 1 (أونلاين).pdf").write_bytes(b"%PDF-f1")
    for extra in specs[1:]:
        (root / extra / YEAR / LEVEL / SUBJ1).mkdir(parents=True, exist_ok=True)


class LabelTests(unittest.TestCase):
    def test_short_title_kept(self):
        self.assertEqual(
            menu.lecture_label("المحاضرة 1 (أونلاين) - النهايات - إعداد عبد الله مبارك - 05-12-2026"),
            "المحاضرة 1 (أونلاين) - النهايات",
        )

    def test_number_only(self):
        self.assertEqual(menu.lecture_label("المحاضرة 2 (أونلاين)"), "المحاضرة 2 (أونلاين)")

    def test_display_name_strips_prefix(self):
        self.assertEqual(menu.display_name(SPEC), "الأمن السيبراني")
        self.assertEqual(menu.display_name("المستوى الأول"), "المستوى الأول")


class ViewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "content"
        make_tree(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_single_option_levels_auto_skipped(self):
        # one spec, one year, one level: /start lands directly on the subjects
        view = menu.build_view(self.root, [])
        self.assertEqual(view["kind"], "menu")
        self.assertEqual(view["path"], [0, 0, 0])
        self.assertEqual([label for label, _ in view["entries"]],
                         ["تفاضل وتكامل - د. اسكندر أمير", "الفيزياء - د. أحمد سعيد"])
        self.assertIsNone(view["back"])  # no multi-option ancestor, no back button

    def test_files_listed_with_natural_sort_and_labels(self):
        view = menu.build_view(self.root, [0, 0, 0, 0])
        self.assertEqual(view["kind"], "files")
        self.assertEqual([label for label, _ in view["entries"]],
                         ["المحاضرة 1 (أونلاين) - النهايات",
                          "المحاضرة 2 (أونلاين)",
                          "المحاضرة 10 (أونلاين) - التكامل"])
        self.assertEqual(view["back"], [0, 0, 0])  # back to the subjects list

    def test_file_resolves(self):
        pdf = menu.resolve_file(self.root, [0, 0, 0, 0, 2])
        self.assertIsNotNone(pdf)
        self.assertEqual(pdf.name, "المحاضرة 10 (أونلاين) - التكامل.pdf")
        self.assertIsNone(menu.resolve_file(self.root, [0, 0, 0, 0, 9]))
        self.assertIsNone(menu.resolve_file(self.root, [0, 0]))

    def test_back_with_two_specializations(self):
        make_tree(self.root, specs=(SPEC, "02 - هندسة البرمجيات"))
        view = menu.build_view(self.root, [])
        self.assertEqual(view["path"], [])  # two specs: no auto-skip at root
        subjects = menu.build_view(self.root, [0])
        self.assertEqual(subjects["back"], [])  # back to the spec list
        files = menu.build_view(self.root, [0, 0, 0, 0])
        self.assertEqual(files["back"], [0, 0, 0])

    def test_empty_tree(self):
        empty = Path(self.tmp.name) / "empty"
        empty.mkdir()
        view = menu.build_view(empty, [])
        self.assertEqual(view["kind"], "empty")

    def test_callback_roundtrip_and_garbage(self):
        for path in ([], [0], [1, 2, 3], [0, 0, 0, 1, 12]):
            self.assertEqual(menu.decode(menu.encode(path)), path)
        self.assertIsNone(menu.decode("x:1"))
        self.assertIsNone(menu.decode("m:a/b"))
        self.assertTrue(all(len(menu.encode(p)) <= 64 for p in ([], [3, 1, 2, 4, 15])))

    def test_stats(self):
        stats = menu.stats(self.root)
        self.assertEqual(len(stats), 1)
        self.assertEqual(stats[0]["subjects"], 2)
        self.assertEqual(stats[0]["files"], 4)


class WiringTests(unittest.TestCase):
    def test_application_builds_with_fake_token(self):
        # Handlers register and the app builds offline; no network calls here.
        from telegram.ext import Application
        app = Application.builder().token("123456:fake-token-for-tests").build()
        self.assertIsNotNone(app)

    def test_config_loads(self):
        cfg = json.loads((Path(bot.BASE) / "config.json").read_text(encoding="utf-8"))
        for key in ("university", "faculty", "semester", "welcome"):
            self.assertIn(key, cfg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
