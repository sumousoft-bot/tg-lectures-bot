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
        "colleges": [{"name": "كلية", "years": [{"name": "2026-2027", "specializations": [
            {"name": "الأمن السيبراني", "levels": [
                {"name": "المستوى الأول", "semesters": [
                    {"name": "الفصل الأول", "subjects": ["a", "b"]},
                    {"name": "الفصل الثاني", "soon": True}]},
                {"name": "المستوى الثاني", "soon": True}]}]}]}],
    }


def two_specs():
    c = sample()
    c["colleges"][0]["years"][0]["specializations"].append({"name": "علوم الحاسوب", "levels": [
        {"name": "المستوى الأول", "semesters": [{"name": "الفصل الأول", "subjects": ["a"]}]}]})
    return c


FIRST_SEM = [0, 0, 0, 0, 0]


class NamingTests(unittest.TestCase):
    LEC = {"no": 1, "type": "online", "title": "النهايات", "doctor": "د. اسكندر أمير", "by": "الطالب عبدالله مبارك"}

    def test_filename(self):
        self.assertEqual(menu.lecture_filename(self.LEC),
                         "المحاضرة 1 (أونلاين) - النهايات - د. اسكندر أمير - إعداد الطالب عبدالله مبارك.pdf")

    def test_label(self):
        self.assertEqual(menu.lecture_label(self.LEC), "المحاضرة 1 (أونلاين) - النهايات - د. اسكندر أمير")

    def test_inperson(self):
        self.assertIn("(حضوري)", menu.lecture_label({**self.LEC, "type": "inperson"}))

    def test_bad_chars_removed(self):
        self.assertNotIn("/", menu.lecture_filename({**self.LEC, "title": "أ/ب"}))

    def test_new_filename_shape_with_date(self):
        lec = {"no": 2, "type": "online", "title": "الرسالة وأنواعها وشروط الرسالة الإدارية",
               "doctor": "د. ماجد الجعفري", "by": "الطالب عبدالله مبارك", "date": "05-12-2026"}
        self.assertEqual(menu.lecture_filename(lec, "اللغة العربية"),
                         "اللغة العربية - م2 (أونلاين) - الرسالة وأنواعها وشروط الرسالة الإدارية - د. ماجد الجعفري - 05-12-2026 - إعداد الطالب عبدالله مبارك.pdf")

    def test_new_filename_shape_summary(self):
        lec = {"no": 1, "type": "online", "kind": "summary", "title": "تعريف النهاية وإيجادها",
               "doctor": "د. إسكندر", "by": "الطالب عبدالله مبارك", "date": "05-12-2026"}
        self.assertEqual(menu.lecture_filename(lec, "التفاضل والتكامل"),
                         "التفاضل والتكامل - م1 (أونلاين) - ملخص تعريف النهاية وإيجادها - د. إسكندر - 05-12-2026 - إعداد الطالب عبدالله مبارك.pdf")

    def test_no_date_keeps_legacy_shape(self):
        lec = {"no": 2, "type": "online", "title": "الرسالة", "by": "الطالب عبدالله مبارك"}
        self.assertEqual(menu.lecture_filename(lec, "اللغة العربية"),
                         "المحاضرة 2 (أونلاين) - الرسالة - إعداد الطالب عبدالله مبارك.pdf")

    def test_audio_filename_keeps_ogg(self):
        lec = {"no": 1, "kind": "audio", "title": "أنواع الرسائل", "doctor": "د. ماجد الجعفري",
               "by": "الطالب عبدالله مبارك", "file": "arabic26_A01.ogg"}
        self.assertEqual(menu.lecture_filename(lec),
                         "🎧 تسجيل صوتي 1 - أنواع الرسائل - د. ماجد الجعفري - إعداد الطالب عبدالله مبارك.ogg")

    def test_caption_has_details(self):
        cap = menu.lecture_caption("تفاضل وتكامل", self.LEC)
        for part in ("تفاضل وتكامل", "1 (أونلاين)", "النهايات", "د. اسكندر أمير", "الطالب عبدالله مبارك"):
            self.assertIn(part, cap)


class MenuTests(unittest.TestCase):
    def test_nothing_is_skipped(self):
        c = sample()
        v = menu.build_view(c, [])
        self.assertEqual((v["kind"], [l for l, _ in v["entries"]]), ("menu", ["كلية"]))
        self.assertIsNone(v["back"])
        for path, titles in (([0], ["2026-2027"]), ([0, 0], ["الأمن السيبراني"])):
            v = menu.build_view(c, path)
            self.assertEqual([l for l, _ in v["entries"]], titles)
            self.assertEqual(v["back"], path[:-1])

    def test_empty_branches_are_hidden(self):
        v = menu.build_view(sample(), [0, 0, 0])
        self.assertEqual([l for l, _ in v["entries"]], ["المستوى الأول"])
        v = menu.build_view(sample(), [0, 0, 0, 0])
        self.assertEqual([l for l, _ in v["entries"]], ["الفصل الأول"])

    def test_branch_without_files_is_hidden_until_content_arrives(self):
        c = sample()
        c["lectures"] = {}
        self.assertEqual(menu.build_view(c, [])["kind"], "empty")
        c["lectures"] = {"b": [{"no": 1, "title": "t", "by": "ع", "file": "x"}]}
        self.assertEqual([l for l, _ in menu.build_view(c, [0, 0, 0, 0, 0])["entries"]], ["الفيزياء"])

    def test_soon_path_is_empty(self):
        self.assertEqual(menu.build_view(sample(), [0, 0, 0, 1])["kind"], "empty")
        self.assertEqual(menu.build_view(sample(), [0, 0, 0, 0, 1])["kind"], "empty")

    def test_subjects_and_back(self):
        v = menu.build_view(sample(), FIRST_SEM)
        self.assertEqual(v["kind"], "subjects")
        self.assertEqual([l for l, _ in v["entries"]], ["تفاضل وتكامل"])
        self.assertEqual(v["back"], [0, 0, 0, 0])

    def test_lectures_sorted_number_then_type(self):
        v = menu.build_view(sample(), FIRST_SEM + [0])
        self.assertEqual([l for l, _ in v["entries"]],
                         ["المحاضرة 1 - النهايات", "المحاضرة 1 - النهايات", "المحاضرة 10 - التكامل"])
        self.assertEqual(v["back"], FIRST_SEM)

    def test_shared_subject_one_set_of_files(self):
        c = two_specs()
        a = menu.build_view(c, FIRST_SEM + [0])["entries"]
        b = menu.build_view(c, [0, 0, 1, 0, 0, 0])["entries"]
        self.assertEqual([l for l, _ in a], [l for l, _ in b])

    def test_resolve_lecture(self):
        subject, lec = menu.resolve_lecture(sample(), FIRST_SEM + [0, 0])
        self.assertEqual((subject, lec["file"]), ("تفاضل وتكامل", "z"))

    def test_bad_paths(self):
        c = sample()
        for p in ([9], [0, 9], [0, 0, 0, 9], FIRST_SEM + [9], FIRST_SEM + [0, 9], [0] * 9):
            self.assertEqual(menu.build_view(c, p)["kind"], "empty")
        self.assertIsNone(menu.resolve_lecture(c, FIRST_SEM + [5, 0]))

    def test_breadcrumb(self):
        self.assertEqual(menu.breadcrumb(sample(), FIRST_SEM),
                         ["كلية", "2026-2027", "الأمن السيبراني", "المستوى الأول", "الفصل الأول"])

    def test_decode(self):
        self.assertEqual(menu.decode(menu.encode([0, 1, 2])), [0, 1, 2])
        self.assertIsNone(menu.decode("m:x"))

    def test_callback_data_limit(self):
        self.assertLessEqual(len(menu.encode([99] * 7).encode()), 64)


class LastChoiceTests(unittest.TestCase):
    def test_save_and_resume(self):
        with tempfile.TemporaryDirectory() as d:
            bot.DATA_DIR = Path(d)
            bot.LAST_FILE = Path(d) / "last_choice.json"
            c = sample()
            self.assertIsNone(bot.last_path(c, 7))
            bot.save_last(7, FIRST_SEM)
            self.assertEqual(bot.last_path(c, 7), FIRST_SEM)
            self.assertIsNone(bot.last_path(c, 8))
            bot.save_last(7, [0, 0, 0, 1])  # a "soon" page is not resumable
            self.assertIsNone(bot.last_path(c, 7))
            self.assertIn("الأمن السيبراني", bot.resume_label(c, FIRST_SEM))


class RealCatalogTests(unittest.TestCase):
    def test_shipped_files_exist(self):
        cat = menu.load(HERE / "catalog.json")
        for lecs in cat["lectures"].values():
            for lec in lecs:
                self.assertTrue((HERE / lec["file"]).is_file(), lec["file"])

    def test_welcome_general_and_linked(self):
        w = bot.welcome_html()
        self.assertIn('<a href="https://t.me/a3bm_11">الطالب عبدالله مبارك</a>', w)
        self.assertIn("إعداد <a", w)
        for bad in ("كلية العلوم التطبيقية", "الأمن السيبراني", "للتواصل", "إعداد:", "إعداد،"):
            self.assertNotIn(bad, w)

    def test_no_link_preview_and_plain_button(self):
        self.assertTrue(bot.NO_PREVIEW.is_disabled)
        kb = bot.keyboard(menu.build_view(menu.load(HERE / "catalog.json"), []))
        owner = kb.inline_keyboard[-1][0]
        self.assertEqual(owner.text, "👤 تواصل مع المعد")
        self.assertEqual(owner.url, "https://t.me/a3bm_11")

    def test_profile_texts_general(self):
        import profile_setup as ps
        for txt in (ps.NAME, ps.SHORT, ps.description()):
            for bad in ("كلية العلوم التطبيقية", "الأمن السيبراني", "للتواصل", "إعداد:", "إعداد،"):
                self.assertNotIn(bad, txt)
        self.assertNotIn("http", ps.description())
        self.assertLessEqual(len(ps.SHORT), 120)
        self.assertLessEqual(len(ps.description()), 512)
        for txt in (ps.SHORT, ps.description(), bot.CONFIG["welcome"]):
            self.assertFalse(any(ch in txt for ch in "\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u2066\u2067\u2069\ufeff\xa0"))
            self.assertNotIn("  ", txt)


class FeedbackTests(unittest.TestCase):
    def test_rate_limit(self):
        import feedback
        h = {}
        self.assertEqual(feedback.wait_seconds(h, 1, now=1000), 0)
        feedback.record(h, 1, now=1000)
        self.assertGreater(feedback.wait_seconds(h, 1, now=1010), 0)
        self.assertEqual(feedback.wait_seconds(h, 1, now=1100), 0)
        for k in range(4):
            feedback.record(h, 1, now=1100 + k * 100)
        self.assertGreater(feedback.wait_seconds(h, 1, now=1800), 0)   # 5 in the hour
        self.assertEqual(feedback.wait_seconds(h, 1, now=1000 + 3700), 0)
        self.assertEqual(feedback.wait_seconds(h, 2, now=1010), 0)     # other users unaffected

    def test_owner_message(self):
        import feedback
        u = type("U", (), {"first_name": "علي", "last_name": None, "username": "ali", "id": 5})()
        m = feedback.owner_message(u, "اقتراح")
        for part in ("علي", "@ali", "5", "اقتراح"):
            self.assertIn(part, m)

    def test_root_has_feedback_button(self):
        kb = bot.keyboard(menu.build_view(menu.load(HERE / "catalog.json"), []))
        self.assertIn("f", [b.callback_data for row in kb.inline_keyboard for b in row])
        kb = bot.keyboard(menu.build_view(menu.load(HERE / "catalog.json"), [0]))
        self.assertNotIn("f", [b.callback_data for row in kb.inline_keyboard for b in row])


class AdminTests(unittest.TestCase):
    def test_invite_flow(self):
        import admin_store as st
        d = st.empty()
        code = st.new_invite(d, ["0.0.0"], 1, now=1000)
        self.assertIsNone(st.accept_invite(d, "bad", 7, "x", now=1001))
        sup = st.accept_invite(d, code, 7, "Sup", now=1001)
        self.assertEqual(sup["specs"], ["0.0.0"])
        self.assertIsNone(st.accept_invite(d, code, 8, "y", now=1002))   # one use only
        self.assertTrue(st.can(d, 7, "add", "0.0.0"))
        self.assertFalse(st.can(d, 7, "add", "0.0.1"))                    # other specialization
        self.assertFalse(st.can(d, 99, "add"))

    def test_invite_expires_and_second_spec(self):
        import admin_store as st
        d = st.empty()
        c = st.new_invite(d, ["0.0.0"], 1, now=1000)
        self.assertIsNone(st.accept_invite(d, c, 7, "S", now=1000 + st.INVITE_TTL + 1))
        c1 = st.new_invite(d, ["0.0.0"], 1, now=2000)
        c2 = st.new_invite(d, ["0.0.1"], 1, now=2000)
        st.accept_invite(d, c1, 7, "S", now=2001)
        sup = st.accept_invite(d, c2, 7, "S", now=2002)
        self.assertEqual(sup["specs"], ["0.0.0", "0.0.1"])                # several specs, one supervisor

    def test_pause_perm_remove_audit(self):
        import admin_store as st
        d = st.empty()
        st.accept_invite(d, st.new_invite(d, ["0.0.0"], 1), 7, "S")
        st.set_paused(d, 7, True, 1)
        self.assertFalse(st.can(d, 7, "add"))
        st.set_paused(d, 7, False, 1)
        self.assertFalse(st.toggle_perm(d, 7, "add", 1))
        self.assertFalse(st.can(d, 7, "add"))
        self.assertTrue(st.can(d, 7, "edit"))
        self.assertTrue(st.remove(d, 7, 1))
        self.assertFalse(st.is_active(d, 7))
        self.assertGreaterEqual(len(d["audit"]), 5)
        self.assertFalse(st.empty()["settings"]["review"])
        self.assertTrue(st.toggle_review(d, 1))

    def test_save_load_roundtrip(self):
        import admin_store as st, tempfile
        p = Path(tempfile.mkdtemp()) / "sub" / "admin.json"
        d = st.empty(); st.accept_invite(d, st.new_invite(d, ["0.0.0"], 1), 7, "ع")
        st.save(p, d)
        self.assertEqual(st.load(p)["supervisors"]["7"]["name"], "ع")
        self.assertEqual(st.load(p.parent / "none.json")["supervisors"], {})

    def test_spec_list_and_markups(self):
        import admin
        cat = menu.load(HERE / "catalog.json")
        specs = admin.spec_list(cat)
        self.assertEqual(specs[0][0], "0.0.0")
        self.assertTrue(admin.home_markup().inline_keyboard)
        import admin_store as st
        d = st.empty(); st.accept_invite(d, st.new_invite(d, ["0.0.0"], 1), 7, "S")
        self.assertTrue(admin.sup_markup(d, "7").inline_keyboard)
        for row in admin.sup_markup(d, "7").inline_keyboard + admin.home_markup().inline_keyboard:
            for b in row:
                self.assertLessEqual(len(b.callback_data.encode()), 64)

    def test_backup_collect_and_no_token(self):
        import backup, tempfile, os
        d = Path(tempfile.mkdtemp())
        self.assertEqual(backup.collect(d), {})
        (d / "admin.json").write_text("{}")
        self.assertEqual(list(backup.collect(d)), ["admin.json"])
        os.environ.pop("BACKUP_TOKEN", None)
        self.assertFalse(backup.run(d)[0])


class LectureFlowTests(unittest.TestCase):
    def setUp(self):
        import admin_store as st
        self.d = Path(tempfile.mkdtemp())
        self.cat = menu.load(HERE / "catalog.json")
        self.st = st
        a = st.empty()
        st.accept_invite(a, st.new_invite(a, ["0.0.0"], 1), 7, "المشرف")
        st.save(self.d / "admin.json", a)
        self.sent = []
        self.ctx = {"owner": 1, "cat": self.cat, "admin_path": self.d / "admin.json", "data_path": self.d / "admin.json",
                    "lectures_path": self.d / "lectures_extra.json", "owner_name": "المعد", "data_dir": self.d,
                    "bot_username": "b"}
        self.ctx["full_cat"] = self.cat

    def run_flow(self, uid, steps):
        import asyncio, sup
        sent = self.sent
        ud = {}
        ctxo = type("C", (), {"user_data": ud, "bot": type("B", (), {"send_message": staticmethod(self._send)})()})()

        class Q:
            def __init__(s, data): s.data = data; s.from_user = type("U", (), {"id": uid})()
            async def edit_message_text(s, text, reply_markup=None): sent.append(text)
            async def answer(s, *a, **k): sent.append("ANS " + str(a))

        class M:
            def __init__(s, text=None, doc=None): s.text = text; s.document = doc
            async def reply_text(s, text, reply_markup=None): sent.append(text)

        async def go():
            for kind, val in steps:
                if kind == "cb":
                    up = type("U", (), {"callback_query": Q(val)})()
                    await sup.handle(up, ctxo, self.ctx)
                elif kind == "doc":
                    up = type("U", (), {"message": M(doc=val), "effective_user": type("E", (), {"id": uid})()})()
                    await sup.on_message(up, ctxo, self.ctx)
                else:
                    up = type("U", (), {"message": M(text=val), "effective_user": type("E", (), {"id": uid})()})()
                    await sup.on_message(up, ctxo, self.ctx)
        asyncio.run(go())
        return ud

    async def _send(self, chat, text, reply_markup=None):
        self.sent.append(("OWNER", text))

    def steps_add(self, no="2"):
        pdf = type("D", (), {"mime_type": "application/pdf", "file_size": 1000, "file_id": "FID"})()
        return [("cb", "s:a"), ("cb", "s:y:0.0.0"), ("cb", "s:e:0.0.0:0"), ("cb", "s:q:0.0.0:0:0"), ("cb", "s:z:0.0.0:0:0:0"),
                ("doc", pdf), ("text", no), ("text", "عنوان"), ("text", "د. فلان"), ("cb", "s:t:online"), ("cb", "s:p")]

    def test_supervisor_publish_live(self):
        import lectures_store as ls
        self.run_flow(7, self.steps_add())
        items = ls.load(self.d / "lectures_extra.json")["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual((items[0]["status"], items[0]["by"], items[0]["tg_file_id"]), ("live", "المشرف", "FID"))
        merged = ls.merge(self.cat, ls.load(self.d / "lectures_extra.json"))
        self.assertEqual(len(merged["lectures"]["calc1"]), 3)
        self.assertEqual(len(self.cat["lectures"]["calc1"]), 2)   # base untouched
        view = menu.build_view(merged, [0, 0, 0, 0, 0, 0])
        self.assertEqual(len(view["entries"]), 2)

    def test_review_mode_pending_then_approve_undo(self):
        import lectures_store as ls
        a = self.st.load(self.d / "admin.json"); self.st.toggle_review(a, 1); self.st.save(self.d / "admin.json", a)
        self.run_flow(7, self.steps_add())
        d = ls.load(self.d / "lectures_extra.json")
        self.assertEqual(d["items"][0]["status"], "pending")
        self.assertEqual(len(ls.merge(self.cat, d)["lectures"]["calc1"]), 2)   # not visible yet
        self.assertTrue(any(isinstance(s, tuple) for s in self.sent))          # owner notified
        lid = d["items"][0]["id"]
        self.run_flow(1, [("cb", f"s:k:{lid}")])
        d = ls.load(self.d / "lectures_extra.json")
        self.assertEqual(d["items"][0]["status"], "live")
        self.run_flow(1, [("cb", "s:U")])
        self.assertEqual(ls.load(self.d / "lectures_extra.json")["items"][0]["status"], "pending")

    def test_rules(self):
        import lectures_store as ls
        self.run_flow(99, [("cb", "s:a")])                       # stranger
        self.assertTrue(any("غير مسموح" in str(s) for s in self.sent))
        self.run_flow(7, self.steps_add("1"))                    # duplicates base lecture 1 online
        self.assertEqual(ls.load(self.d / "lectures_extra.json")["items"], [])
        self.run_flow(7, self.steps_add("3"))
        lid = ls.load(self.d / "lectures_extra.json")["items"][0]["id"]
        self.run_flow(7, [("cb", f"s:u:{lid}")])                 # pause
        d = ls.load(self.d / "lectures_extra.json")
        self.assertEqual(d["items"][0]["status"], "paused")
        self.assertEqual(len(ls.merge(self.cat, d)["lectures"]["calc1"]), 2)
        self.run_flow(7, [("cb", f"s:n:{lid}"), ("text", "5")])
        self.run_flow(7, [("cb", f"s:R:{lid}")])
        self.assertEqual(ls.load(self.d / "lectures_extra.json")["items"], [])
        self.run_flow(7, [("cb", "s:a")])
        b = self.st.load(self.d / "admin.json"); self.st.toggle_perm(b, 7, "add", 1); self.st.save(self.d / "admin.json", b)
        self.sent.clear(); self.run_flow(7, [("cb", "s:a")])
        self.assertTrue(any("صلاحية" in str(s) for s in self.sent))

    def test_non_pdf_and_bad_number(self):
        doc = type("D", (), {"mime_type": "image/png", "file_size": 1, "file_id": "x"})()
        ud = self.run_flow(7, self.steps_add()[:5] + [("doc", doc)])
        self.assertEqual(ud["add"]["step"], "file")
        pdf = type("D", (), {"mime_type": "application/pdf", "file_size": 1, "file_id": "x"})()
        ud = self.run_flow(7, self.steps_add()[:5] + [("doc", pdf), ("text", "abc")])
        self.assertEqual(ud["add"]["step"], "no")


class SpeedTests(unittest.TestCase):
    def test_last_choice_deferred_write_and_flush(self):
        d = Path(tempfile.mkdtemp())
        old = (bot.DATA_DIR, bot.LAST_FILE, bot._LAST, bot._LAST_DIRTY)
        try:
            bot.DATA_DIR, bot.LAST_FILE, bot._LAST, bot._LAST_DIRTY = d, d / "last_choice.json", None, False
            bot.save_last(5, [0, 0])
            self.assertFalse(bot.LAST_FILE.exists())          # no disk write per tap
            self.assertEqual(bot.load_last()["5"], [0, 0])    # but served from memory
            bot.flush_last()
            self.assertEqual(json.loads(bot.LAST_FILE.read_text())["5"], [0, 0])
            bot.flush_last()                                   # nothing dirty: no-op
        finally:
            bot.DATA_DIR, bot.LAST_FILE, bot._LAST, bot._LAST_DIRTY = old

    def test_catalog_cache_reloads_on_change(self):
        import lectures_store as ls
        d = Path(tempfile.mkdtemp())
        old = bot.DATA_DIR
        try:
            bot.DATA_DIR = d
            bot._CAT.clear()
            c1 = bot.catalog()
            self.assertIs(bot.catalog(), c1)                   # same object: no re-read
            data = ls.empty()
            ls.add(data, {"sid": "calc1", "no": 9, "type": "online", "title": "t", "doctor": "d", "by": "b",
                          "tg_file_id": "F", "added_by": 1, "status": "live"})
            ls.save(d / "lectures_extra.json", data)
            c2 = bot.catalog()
            self.assertIsNot(c2, c1)
            self.assertEqual(len(c2["lectures"]["calc1"]), len(c1["lectures"]["calc1"]) + 1)
        finally:
            bot.DATA_DIR = old
            bot._CAT.clear()


class PermissionV2Tests(LectureFlowTests):
    def test_v1_migration(self):
        import admin_store as st
        old = {"name": "S", "specs": ["0.0.0"], "paused": False, "since": 1,
               "perms": {"add": True, "edit": True, "remove": False, "reorder": True}}
        s = st.normalize(old)
        self.assertEqual(s["scopes"], [st.full_scope("0.0.0")])
        self.assertFalse(s["perms"]["delete"] or s["perms"]["pause"])
        self.assertTrue(s["perms"]["renumber"])
        self.assertFalse(s["perms"]["edit_others"])
        self.assertIn("specs", s)                       # old keys kept (rollback safe)

    def test_scope_limits_levels_and_subjects(self):
        import admin_store as st
        a = st.load(self.d / "admin.json")
        a["supervisors"]["7"]["scopes"] = [{"spec": "0.0.0", "levels": [0], "sems": [0], "subjects": ["calc1"]}]
        st.save(self.d / "admin.json", a)
        self.assertTrue(st.can(a, 7, "add", "0.0.0", 0, 0, "calc1"))
        self.assertFalse(st.can(a, 7, "add", "0.0.0", 0, 0, "arabic"))
        self.assertFalse(st.can(a, 7, "add", "0.0.0", 1, 0, "calc1"))
        self.assertFalse(st.can(a, 7, "add", "0.0.1", 0, 0, "calc1"))
        # flow: choosing a forbidden subject is refused
        ud = self.run_flow(7, [("cb", "s:a"), ("cb", "s:y:0.0.0"), ("cb", "s:e:0.0.0:0"), ("cb", "s:q:0.0.0:0:0"),
                               ("cb", "s:z:0.0.0:0:0:6")])
        self.assertNotIn("add", ud)
        ud = self.run_flow(7, [("cb", "s:z:0.0.0:0:0:0")])
        self.assertEqual(ud["add"]["sid"], "calc1")

    def test_toggle_scope_item(self):
        import admin_store as st
        sc = st.full_scope("0.0.0")
        keys = ["a", "b", "c"]
        self.assertTrue(st.toggle_scope_item(sc, "subjects", "b", keys))
        self.assertEqual(sc["subjects"], ["a", "c"])
        self.assertTrue(st.toggle_scope_item(sc, "subjects", "b", keys))
        self.assertIsNone(sc["subjects"])                    # all again
        st.toggle_scope_item(sc, "subjects", "a", keys); st.toggle_scope_item(sc, "subjects", "b", keys)
        self.assertFalse(st.toggle_scope_item(sc, "subjects", "c", keys))   # never empty

    def test_per_supervisor_review_and_edit_others(self):
        import lectures_store as ls, admin_store as st
        a = st.load(self.d / "admin.json")
        a["supervisors"]["7"]["perms"]["review"] = True
        st.save(self.d / "admin.json", a)
        self.run_flow(7, self.steps_add("4"))
        it = ls.load(self.d / "lectures_extra.json")["items"][0]
        self.assertEqual(it["status"], "pending")            # review flag on this supervisor only
        a = st.load(self.d / "admin.json")
        st.accept_invite(a, st.new_invite(a, ["0.0.0"], 1), 8, "ثاني")
        st.save(self.d / "admin.json", a)
        self.assertFalse(st.can_manage(a, 8, "edit", it, self.cat, 1))          # not his, no edit_others
        a["supervisors"]["8"]["perms"]["edit_others"] = True
        self.assertTrue(st.can_manage(a, 8, "edit", it, self.cat, 1))
        a["supervisors"]["8"]["scopes"] = [{"spec": "0.0.0", "levels": None, "sems": None, "subjects": ["arabic"]}]
        self.assertFalse(st.can_manage(a, 8, "edit", it, self.cat, 1))          # subject outside his scope

    def test_edit_flow_and_pending_on_review(self):
        import lectures_store as ls, admin_store as st
        self.run_flow(7, self.steps_add("5"))
        lid = ls.load(self.d / "lectures_extra.json")["items"][0]["id"]
        pdf = type("D", (), {"mime_type": "application/pdf", "file_size": 5, "file_id": "NEWFID"})()
        self.run_flow(7, [("cb", f"s:F:{lid}:title"), ("text", "عنوان جديد")])
        self.run_flow(7, [("cb", f"s:F:{lid}:file"), ("doc", pdf)])
        self.run_flow(7, [("cb", f"s:F:{lid}:type")])
        it = ls.load(self.d / "lectures_extra.json")["items"][0]
        self.assertEqual((it["title"], it["tg_file_id"], it["type"], it["status"]), ("عنوان جديد", "NEWFID", "inperson", "live"))
        a = st.load(self.d / "admin.json"); a["supervisors"]["7"]["perms"]["edit"] = False; st.save(self.d / "admin.json", a)
        self.sent.clear(); self.run_flow(7, [("cb", f"s:E:{lid}")])
        self.assertTrue(any("لا تملك" in str(x) for x in self.sent))

    def test_suspended_supervisor_is_refused(self):
        import admin_store as st
        a = st.load(self.d / "admin.json"); st.set_paused(a, 7, True, 1); st.save(self.d / "admin.json", a)
        self.run_flow(7, [("cb", "s:a")])
        self.assertTrue(any("معلّق" in str(x) for x in self.sent))


class KindTests(LectureFlowTests):
    def setUp(self):
        import menu
        super().setUp()
        menu.ENABLE_ORIGINAL = True
        self.addCleanup(setattr, menu, "ENABLE_ORIGINAL", False)

    def test_original_hidden_by_default(self):
        import menu
        menu.ENABLE_ORIGINAL = False
        cat = {"lectures": {"s": [{"no": 1, "type": "online", "title": "a"},
                                  {"no": 1, "type": "online", "kind": "original", "title": "a"}]}}
        self.assertEqual(len(menu.groups_of(cat, "s")[0]), 1)
        menu.ENABLE_ORIGINAL = True
        self.assertEqual(len(menu.groups_of(cat, "s")[0]), 2)

    def test_three_kinds_coexist_and_sort(self):
        import lectures_store as ls, menu
        for suffix in ("", ":summary", ":original"):
            steps = self.steps_add("6")
            steps = [(k, v.replace("s:t:online", "s:t:online" + suffix) if k == "cb" else v) for k, v in steps]
            self.run_flow(7, steps)
        items = ls.load(self.d / "lectures_extra.json")["items"]
        self.assertEqual(sorted(x.get("kind", "full") for x in items), ["full", "original", "summary"])
        cat = ls.merge(self.cat, ls.load(self.d / "lectures_extra.json"))
        labs = [menu.lecture_label(l) for l in menu.lectures_of(cat, items[0]["sid"]) if l["no"] == 6]
        self.assertTrue(labs[0].startswith("المحاضرة 6"))
        self.assertTrue(labs[1].startswith("ملخص المحاضرة 6"))
        self.assertTrue(labs[2].startswith("المحاضرة الأصل 6"))
        # same number+type+kind is a duplicate, a different kind is not
        d = ls.load(self.d / "lectures_extra.json")
        self.assertTrue(ls.duplicate(self.cat, d, items[0]["sid"], 6, "online", kind="summary"))
        self.assertFalse(ls.duplicate(self.cat, d, items[0]["sid"], 7, "online", kind="summary"))

    def test_one_button_per_number_and_choice(self):
        import lectures_store as ls, menu
        for suffix in ("", ":summary", ":original"):
            steps = self.steps_add("6")
            steps = [(k, v.replace("s:t:online", "s:t:online" + suffix) if k == "cb" else v) for k, v in steps]
            self.run_flow(7, steps)
        cat = ls.merge(self.cat, ls.load(self.d / "lectures_extra.json"))
        path = [0, 0, 0, 0, 0, 0]
        view = menu.build_view(cat, path)
        self.assertEqual(len(view["entries"]), 2)                # lecture 1 (old) and lecture 6 (3 kinds), one button each
        g = menu.resolve_group(cat, view["entries"][1][1])[1]
        self.assertEqual([menu.kind_of(l) for l in g], ["full", "summary", "original"])
        ch = menu.choice_entries(g, view["entries"][1][1])
        self.assertEqual([l for l, _ in ch], ["المحاضرة", "الملخص", "الأصل", "📦 الكل"])
        for _, p in ch:
            self.assertLessEqual(len(menu.encode(p).encode()), 64)
        self.assertEqual(len(menu.resolve_group(cat, view["entries"][0][1])[1]), 2)   # lecture 1: full + summary

    def test_old_lectures_unchanged(self):
        import menu
        lec = {"no": 1, "type": "online", "title": "النهايات", "doctor": "د. اسكندر أمير", "by": "الطالب عبدالله مبارك"}
        self.assertEqual(menu.lecture_label(lec), "المحاضرة 1 (أونلاين) - النهايات - د. اسكندر أمير")
        self.assertIn("🔢 المحاضرة: 1 (أونلاين)", menu.lecture_caption("م", lec))
        self.assertIn("🔢 ملخص المحاضرة", menu.lecture_caption("م", {**lec, "kind": "summary"}))


class SectionTests(unittest.TestCase):
    def cat(self):
        c = menu.load("catalog.json")
        c["lectures"]["calc1"] = list(c["lectures"]["calc1"]) + [
            {"no": 1, "type": "online", "kind": "exam", "title": "نموذج 2025", "doctor": "-", "by": "ب", "tg_file_id": "E1"},
            {"no": 2, "type": "online", "kind": "exam", "title": "نموذج 2026", "doctor": "-", "by": "ب", "tg_file_id": "E2"},
            {"no": 1, "type": "online", "kind": "extra", "title": "ملاحظات", "doctor": "-", "by": "ب", "tg_file_id": "X1"}]
        return c

    def test_sections_are_separate_buttons_and_lectures_unchanged(self):
        c = self.cat()
        sub = [0, 0, 0, 0, 0, 0]
        v = menu.build_view(c, sub)
        labels = [l for l, _ in v["entries"]]
        self.assertTrue(labels[0].startswith("المحاضرة 1"))             # the lecture button is still first, unchanged
        self.assertEqual(labels[1:], ["📝 نماذج الامتحانات", "📎 مواد مهمة أخرى"])
        self.assertEqual(len(menu.groups_of(c, "calc1")), 1)             # sections never mix into the lecture list
        sv = menu.section_view(c, v["entries"][1][1])
        self.assertEqual(len(sv["entries"]), 2)
        self.assertEqual(sv["back"], sub)
        for _, p in sv["entries"]:
            self.assertLessEqual(len(menu.encode(p).encode()), 64)

    def test_subject_with_only_sections_is_clickable_and_empty_ones_stay_soon(self):
        c = self.cat()
        c["lectures"]["calc1"] = [l for l in c["lectures"]["calc1"] if l.get("kind") in menu.SECTIONS]
        v = menu.build_view(c, [0, 0, 0, 0, 0])
        self.assertIsNotNone(v["entries"][0][1])
        v2 = menu.build_view(c, [0, 0, 0, 0, 0, 0])
        self.assertEqual(len(v2["entries"]), 2)

    def test_no_sections_means_no_extra_buttons(self):
        c = menu.load("catalog.json")
        v = menu.build_view(c, [0, 0, 0, 0, 0, 0])
        self.assertEqual(len(v["entries"]), len(menu.groups_of(c, "calc1")))


class StatsTests(unittest.TestCase):
    def setUp(self):
        import stats, tempfile, pathlib
        self.stats = stats
        self.d = pathlib.Path(tempfile.mkdtemp())
        stats.init(self.d / "stats.json")

    def test_counts_and_unique(self):
        s = self.stats
        now = 1_800_000_000
        for u in (1, 2, 1):
            s.touch(u, now)
        s.start(3, now)
        s.download("calc1:1:online", now); s.download("calc1:1:online", now); s.download("arabic:1:online", now)
        s.spec_open("0.0.0", now); s.subject_open("calc1", now); s.act(7, "add", now)
        r = s.summary("t", now)
        self.assertEqual((r["users"], r["taps"], r["starts"], r["downloads"]), (3, 4, 1, 3))
        self.assertEqual(s.top(r["dl"])[0], ("calc1:1:online", 2))
        self.assertEqual(r["ac"]["7"]["add"], 1)

    def test_periods_and_range(self):
        s = self.stats
        day = 86400
        now = 1_800_000_000
        s.touch(1, now - 40 * day); s.touch(2, now - 3 * day); s.touch(3, now)
        self.assertEqual(s.summary("t", now)["users"], 1)
        self.assertEqual(s.summary("w", now)["users"], 2)
        self.assertEqual(s.summary("m", now)["users"], 2)
        self.assertEqual(s.summary("a", now)["users"], 3)
        d1 = s.today(now - 41 * day); d2 = s.today(now - 39 * day)
        self.assertEqual(s.summary("c", now, (d1, d2))["users"], 1)
        self.assertEqual(s.parse_range("2026-12-05 2026-12-01"), ("2026-12-01", "2026-12-05"))
        self.assertIsNone(s.parse_range("abc"))
        self.assertIsNone(s.parse_range("2026-13-01 2026-12-01"))

    def test_flush_roundtrip_and_prune(self):
        import time
        s = self.stats
        s.touch(1, time.time() - 500 * 86400); s.touch(2); s.download("a:1:online")
        self.assertTrue(s.flush())
        self.assertFalse(s.flush())                       # nothing changed, no write
        s.init(self.d / "stats.json")
        r = s.summary("a")
        self.assertEqual((r["users"], r["downloads"]), (1, 1))   # 500-day-old day pruned

    def test_page_renders(self):
        import admin, admin_store as st, menu
        cat = menu.load("catalog.json")
        self.stats.touch(1); self.stats.download("calc1:1:online"); self.stats.act("7", "add")
        a = st.empty(); a["supervisors"]["7"] = {"name": "سامي"}
        txt = admin.stats_text(cat, a, "t")
        self.assertIn("سامي", txt)
        self.assertIn("محاضرة 1", txt)
        for row in admin.stats_markup("w").inline_keyboard:
            for b in row:
                self.assertLessEqual(len(b.callback_data.encode()), 64)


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
            self.assertEqual(len(cat["colleges"][0]["years"][0]["specializations"]), 2)
            lec = cat["lectures"]["subj1"][0]
            self.assertTrue((d / lec["file"]).is_file())
            self.assertIn("حضوري", lec["file"])



class AddSetTests(unittest.TestCase):
    def test_parse_and_check(self):
        import tempfile, shutil, add_set, check_catalog
        d = Path(tempfile.mkdtemp())
        names = ["محاضرة 1 - أ - أمن سيبراني - 05-12-2026-ab12cd34.pdf", "ملخص محاضرة 1 - أ - أمن سيبراني.pdf",
                 "مراجعة عامة - ب.pdf", "نموذج امتحان - ج.pdf"]
        for n in names:
            (d / n).write_bytes(b"%PDF-1.4")
        lec, summ, extras = add_set.parse(d)
        self.assertEqual((lec[1][0], summ[1][0]), ("أ", "أ"))
        self.assertEqual([(k, t) for k, t, _ in extras], [("extra", "مراجعة عامة - ب"), ("exam", "نموذج امتحان - ج")])
        shutil.rmtree(d)
        errs, _ = check_catalog.check(sample(), d)
        self.assertTrue(any("missing file" in e for e in errs))




class ExerciseSectionTests(unittest.TestCase):
    """The تمارين section: exercise-kind files get their own button inside a subject."""

    def setUp(self):
        self.cat = menu.load(HERE / "catalog.json")

    def test_exercise_section_listed(self):
        import json
        cat = self.cat
        # find linalg_2025 path under 2026/2025
        col = cat["colleges"][0]
        path = None
        for ci, c in enumerate(cat["colleges"]):
            for yi, y in enumerate(c["years"]):
                for si, s in enumerate(y["specializations"]):
                    for li, l in enumerate(s["levels"]):
                        for mi, sem in enumerate(l.get("semesters", [])):
                            if "linalg_2025" in sem.get("subjects", []):
                                path = [ci, yi, si, li, mi, sem["subjects"].index("linalg_2025")]
        self.assertIsNotNone(path)
        sections = menu.section_entries(cat, "linalg_2025", path)
        names = [n for n, _ in sections]
        self.assertIn(menu.SECTIONS["exercise"], names)
        ex_path = [p for n, p in sections if n == menu.SECTIONS["exercise"]][0]
        view = menu.section_view(cat, ex_path)
        self.assertEqual(view["kind"], "section")
        self.assertEqual(len(view["entries"]), 30)


    def test_calc_exercise_section(self):
        secs = dict((n, p) for n, p in menu.section_entries(self.cat, "calc_2025", [0, 1, 0, 0, 0, 5]))
        self.assertIn(menu.SECTIONS["exercise"], secs)
        view = menu.section_view(self.cat, secs[menu.SECTIONS["exercise"]])
        self.assertEqual(len(view["entries"]), 64)
    def test_exercises_not_in_lectures(self):
        lecs = menu.lectures_of(self.cat, "linalg_2025")
        self.assertTrue(all(l.get("kind") != "exercise" for l in lecs))
        self.assertEqual(len(lecs), 20)

    def test_calc1_limits_lecture(self):
        import menu
        cat = menu.load("catalog.json")
        lec = [l for l in cat["lectures"]["calc1"] if l.get("file") == "calc26_L01.pdf"][0]
        summ = [l for l in cat["lectures"]["calc1"] if l.get("file") == "calc26_S01.pdf"][0]
        self.assertEqual(lec["by"], "الطالب عبدالله مبارك")
        self.assertEqual(menu.lecture_label(lec), "المحاضرة 1 (أونلاين) - تعريف النهاية وإيجادها - د. إسكندر")
        self.assertEqual(menu.lecture_label(summ), "ملخص المحاضرة 1 (أونلاين) - تعريف النهاية وإيجادها - د. اسكندر أمير")
        self.assertEqual(len(menu.groups_of(cat, "calc1")), 1)

    def test_exercise_label(self):
        lec = {"no": 2, "kind": "exercise", "title": "مجموعة 1 - أنواع المصفوفات", "file": "la25_E2g1.pdf", "by": "الطالب عبدالله مبارك"}
        self.assertEqual(menu.kind_name(lec), "تمارين 2")

    def test_exercise_book_set_label(self):
        lec = {"no": 97, "kind": "exercise", "title": "ملزمة أ.منار (١)", "file": "x.pdf", "by": "الطالب عبدالله مبارك"}
        self.assertEqual(menu.kind_name(lec), "تمارين")


class ShortButtonTests(unittest.TestCase):
    def setUp(self):
        import menu
        self.menu = menu
        self.cat = menu.load(HERE / "catalog.json")

    def test_lecture_buttons_short_no_type_no_doctor(self):
        import bot
        view = self.menu.build_view(self.cat, [0, 0, 0, 0, 0, 0])   # calc1
        kb = bot.keyboard(view)
        texts = [b.text for r in kb.inline_keyboard for b in r]
        self.assertIn("المحاضرة 1 - تعريف النهاية وإيجادها", texts)
        self.assertNotIn("المحاضرة 1 (أونلاين) - تعريف النهاية وإيجادها - د. إسكندر", texts)
        self.assertFalse(any("(أونلاين)" in t for t in texts))
        self.assertFalse(any("د. اسكندر أمير" in t for t in texts if "المحاضرة" in t))

    def test_lectures_text_has_no_numbered_list(self):
        import bot
        view = self.menu.build_view(self.cat, [0, 0, 0, 0, 0, 0])
        text = bot.view_text(self.cat, view)
        self.assertNotIn("1. المحاضرة", text)

    def test_section_view_plain_buttons_full_label(self):
        import bot
        secs = dict((n, p) for n, p in self.menu.section_entries(self.cat, "calc_2025", [0, 1, 0, 0, 0, 5]))
        view = self.menu.section_view(self.cat, secs[self.menu.SECTIONS["exercise"]])
        text = bot.view_text(self.cat, view)
        self.assertNotIn("64. ", text)
        kb = bot.keyboard(view)
        nums = [b.text for r in kb.inline_keyboard for b in r if b.text.isdigit()]
        self.assertEqual(nums, [])
        labels = [b.text for r in kb.inline_keyboard for b in r]
        self.assertTrue(any(l.startswith("تمارين 2 - دفعة 2 أمنار 1") for l in labels))

    def test_plain_menus_unchanged(self):
        import bot
        view = self.menu.build_view(self.cat, [])
        kb = bot.keyboard(view)
        self.assertEqual(kb.inline_keyboard[0][0].text, "كلية العلوم التطبيقية")

    def test_button_callbacks_match_entries(self):
        import bot
        view = self.menu.build_view(self.cat, [0, 0, 0, 0, 0, 0])
        kb = bot.keyboard(view)
        first = kb.inline_keyboard[0][0]
        self.assertEqual(first.callback_data, self.menu.encode(view["entries"][0][1]))


class AudioSectionTests(unittest.TestCase):
    def setUp(self):
        import menu
        self.menu = menu
        c = menu.load(HERE / "catalog.json")
        c["lectures"]["calc1"] = list(c["lectures"]["calc1"]) + [
            {"no": 1, "kind": "audio", "title": "الرسالة، أنواعها وشروط الرسالة الإدارية", "by": "الطالب عبدالله مبارك", "file": "a1.ogg"},
            {"no": 2, "kind": "audio", "title": "نموذج رسالة تأجيل الاختبارات", "by": "الطالب عبدالله مبارك", "file": "a2.ogg"}]
        self.cat = c

    def test_audio_section_listed_and_hidden_without_audio(self):
        import menu
        secs = dict((n, p) for n, p in menu.section_entries(self.cat, "calc1", [0, 0, 0, 0, 0, 0]))
        self.assertIn("🎧 الصوتيات", secs)
        plain = menu.load(HERE / "catalog.json")
        secs2 = dict((n, p) for n, p in menu.section_entries(plain, "calc1", [0, 0, 0, 0, 0, 0]))
        self.assertNotIn("🎧 الصوتيات", secs2)

    def test_audio_view_and_label(self):
        secs = dict((n, p) for n, p in self.menu.section_entries(self.cat, "calc1", [0, 0, 0, 0, 0, 0]))
        view = self.menu.section_view(self.cat, secs["🎧 الصوتيات"])
        self.assertEqual(view["kind"], "section")
        self.assertEqual(len(view["entries"]), 2)
        self.assertEqual(view["entries"][0][0], "🎧 تسجيل صوتي 1 - الرسالة، أنواعها وشروط الرسالة الإدارية")

    def test_audio_not_in_lecture_groups(self):
        self.assertTrue(all(l.get("kind") != "audio"
                            for g in self.menu.groups_of(self.cat, "calc1") for l in g))

    def test_send_audio_uses_reply_audio(self):
        import asyncio, bot
        sent = {}

        class Msg:
            async def reply_audio(self, audio=None, filename=None, caption=None, title=None):
                sent.update(audio=True, filename=filename, caption=caption, title=title)
            async def reply_document(self, document=None, filename=None, caption=None):
                sent.update(document=True)

        lec = {"no": 1, "kind": "audio", "title": "تجربة", "by": "الطالب عبدالله مبارك", "tg_file_id": "AID"}
        ok = asyncio.run(bot.send_lecture(Msg(), "لغة عربية", lec, "arabic"))
        self.assertTrue(ok)
        self.assertTrue(sent.get("audio"))
        self.assertNotIn("document", sent)


class BookletSectionTests(unittest.TestCase):
    def setUp(self):
        self.cat = menu.load(HERE / "catalog.json")

    def test_booklet_section_listed(self):
        secs = dict((n, p) for n, p in menu.section_entries(self.cat, "english101_2025", [0, 1, 0, 0, 0, 3]))
        self.assertIn(menu.SECTIONS["booklet"], secs)
        view = menu.section_view(self.cat, secs[menu.SECTIONS["booklet"]])
        self.assertEqual(len(view["entries"]), 32)

    def test_booklets_not_in_lectures(self):
        lecs = menu.lectures_of(self.cat, "english101_2025")
        self.assertTrue(all(l.get("kind") != "booklet" for l in lecs))
