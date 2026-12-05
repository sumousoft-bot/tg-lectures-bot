"""Lecture upload and management for the owner and supervisors. Callback data starts with "s:".

Flow: choose specialization > level > semester > subject, send the PDF, number, title, doctor,
type, preview, publish. With review mode on, a supervisor's lecture waits for the owner.
"""
import menu
import admin_store as astore
import lectures_store as lstore
from admin import spec_label, spec_list
from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

STEP_PROMPTS = {
    "file": "أرسل ملف المحاضرة بصيغة PDF.",
    "no": "اكتب رقم المحاضرة (أرقام فقط، مثل 2).",
    "title": "اكتب عنوان المحاضرة.",
    "doctor": "اكتب اسم الدكتور.",
}
MAX_PDF = 45 * 1024 * 1024


def cancel_row():
    return [Btn("❌ إلغاء", callback_data="s:x")]


def allowed_specs(adata, uid, owner, cat):
    allspecs = spec_list(cat)
    if uid == owner:
        return allspecs
    if not astore.can(adata, uid, "add"):
        return []
    mine = set(astore.sup_specs(adata["supervisors"][str(uid)]))
    return [(k, l) for k, l in allspecs if k in mine]


def ok_level(adata, uid, owner, spec, lv=None, sem=None, sid=None):
    return uid == owner or astore.in_scope(adata, uid, spec, lv, sem, sid)


def home_rows(owner, uid, pending_count=0):
    rows = [[Btn("➕ إضافة محاضرة", callback_data="s:a"), Btn("📚 محاضراتي", callback_data="s:m")]]
    if uid == owner:
        rows.append([Btn(f"✅ بانتظار المراجعة ({pending_count})", callback_data="s:w")])
    return rows


def lec_title(x):
    st = {"live": "", "paused": " ⏸", "pending": " 🕓"}.get(x["status"], "")
    k = "" if menu.kind_of(x) == "full" else {"summary": "ملخص ", "original": "الأصل ", "exam": "نموذج ", "extra": "مادة "}[menu.kind_of(x)]
    return f"{k}{x['no']} ({menu.TYPES.get(x['type'], '')}) {x['title']}{st}"


def preview_text(cat, a):
    sname = cat["subjects"][a["sid"]]["name"]
    return ("معاينة المحاضرة:\n\n"
            f"المادة: {sname}\nالرقم: {a['no']}\nالعنوان: {a['title']}\nالدكتور: {a['doctor']}\n"
            f"النوع: {menu.TYPES[a['type']]}\nالملف: {menu.KINDS[a.get('kind', 'full')]}\nإعداد: {a['by']}\n\nهل تنشرها؟")


def lectures_for(uid, owner, ldata, adata, cat):
    if uid == owner:
        return list(ldata["items"])
    sup = adata["supervisors"].get(str(uid))
    extra = astore.subjects_in_scope(cat, sup) if sup and sup["perms"].get("edit_others") else set()
    return [x for x in ldata["items"] if x.get("added_by") == uid or x["sid"] in extra]


async def handle(update, context, ctx):
    q = update.callback_query
    uid = q.from_user.id
    owner = ctx["owner"]
    adata = astore.load(ctx["admin_path"])
    if uid != owner and not astore.is_active(adata, uid):
        suspended = str(uid) in adata["supervisors"]
        await q.answer("حسابك معلّق من المعد مؤقتا" if suspended else "غير مسموح", show_alert=True)
        return
    cat = ctx["cat"]  # base catalog
    lpath = ctx["lectures_path"]
    ldata = lstore.load(lpath)
    p = q.data.split(":")
    act = p[1] if len(p) > 1 else ""
    ud = context.user_data

    async def show(text, rows):
        await q.edit_message_text(text, reply_markup=Markup(rows))

    home = [Btn("🔙 القائمة", callback_data="s:h")]
    if act == "h":
        ud.pop("add", None)
        ud.pop("renum", None)
        ud.pop("edit", None)
        pend = sum(1 for x in ldata["items"] if x["status"] == "pending")
        await show("لوحة المشرف", home_rows(owner, uid, pend))
    elif act == "x":
        ud.pop("add", None)
        ud.pop("renum", None)
        ud.pop("edit", None)
        await show("تم الإلغاء.", [home])
    elif act == "a":
        specs = allowed_specs(adata, uid, owner, cat)
        if not specs:
            await show("ليس لديك صلاحية إضافة.", [home])
            return
        await show("اختر التخصص:", [[Btn(l, callback_data=f"s:y:{k}")] for k, l in specs] + [home])
    elif act == "y" and len(p) > 2:
        if p[2] not in [k for k, _ in allowed_specs(adata, uid, owner, cat)]:
            return
        i, j, k = (int(x) for x in p[2].split("."))
        levels = cat["colleges"][i]["years"][j]["specializations"][k].get("levels", [])
        rows = [[Btn(lv["name"], callback_data=f"s:e:{p[2]}:{n}")] for n, lv in enumerate(levels)
                if not lv.get("soon") and ok_level(adata, uid, owner, p[2], n)]
        await show("اختر المستوى:", rows + [home])
    elif act == "e" and len(p) > 3:
        if p[2] not in [k for k, _ in allowed_specs(adata, uid, owner, cat)]:
            return
        i, j, k = (int(x) for x in p[2].split("."))
        lv = int(p[3])
        sems = cat["colleges"][i]["years"][j]["specializations"][k]["levels"][lv].get("semesters", [])
        rows = [[Btn(s["name"], callback_data=f"s:q:{p[2]}:{lv}:{n}")] for n, s in enumerate(sems)
                if not s.get("soon") and ok_level(adata, uid, owner, p[2], lv, n)]
        await show("اختر الفصل:", rows + [home])
    elif act == "q" and len(p) > 4:
        if p[2] not in [k for k, _ in allowed_specs(adata, uid, owner, cat)]:
            return
        i, j, k = (int(x) for x in p[2].split("."))
        path = [i, j, k, int(p[3]), int(p[4])]
        sids = menu._subject_ids(cat, path)
        rows = [[Btn(cat["subjects"][s]["name"], callback_data=f"s:z:{p[2]}:{p[3]}:{p[4]}:{n}")] for n, s in enumerate(sids)
                if ok_level(adata, uid, owner, p[2], int(p[3]), int(p[4]), s)]
        await show("اختر المادة:", rows + [home])
    elif act == "z" and len(p) > 5:
        if p[2] not in [k for k, _ in allowed_specs(adata, uid, owner, cat)]:
            return
        i, j, k = (int(x) for x in p[2].split("."))
        sids = menu._subject_ids(cat, [i, j, k, int(p[3]), int(p[4])])
        n = int(p[5])
        if n >= len(sids) or not ok_level(adata, uid, owner, p[2], int(p[3]), int(p[4]), sids[n]):
            return
        ud["add"] = {"sid": sids[n], "step": "file", "spec": p[2], "lv": int(p[3]), "sem": int(p[4])}
        await show(f"المادة: {cat['subjects'][sids[n]]['name']}\n\n{STEP_PROMPTS['file']}", [cancel_row()])
    elif act == "t" and len(p) > 2 and ud.get("add", {}).get("step") == "type" and p[2] in menu.TYPES \
            and (len(p) < 4 or p[3] == "summary" or p[3] in ("exam", "extra") or (p[3] == "original" and menu.ENABLE_ORIGINAL)):
        ud["add"]["type"] = p[2]
        ud["add"]["kind"] = p[3] if len(p) > 3 else "full"
        ud["add"]["step"] = "preview"
        await show(preview_text(ctx["full_cat"], ud["add"]),
                   [[Btn("✅ نشر", callback_data="s:p"), Btn("❌ إلغاء", callback_data="s:x")]])
    elif act == "p" and ud.get("add", {}).get("step") == "preview":
        a = ud["add"]
        if not (uid == owner or astore.can(adata, uid, "add", a["spec"], a.get("lv"), a.get("sem"), a["sid"])):
            await show("ليس لديك صلاحية.", [home])
            return
        if lstore.duplicate(ctx["full_cat"], ldata, a["sid"], a["no"], a["type"], kind=a.get("kind")):
            await show("توجد محاضرة بنفس الرقم والنوع في هذه المادة. غيّر الرقم وابدأ من جديد.", [home])
            ud.pop("add", None)
            return
        review = astore.needs_review(adata, uid, owner)
        item = lstore.add(ldata, {"sid": a["sid"], "no": a["no"], "type": a["type"], "title": a["title"],
                                  "doctor": a["doctor"], "by": a["by"], "tg_file_id": a["file_id"],
                                  **({"kind": a["kind"]} if a.get("kind", "full") != "full" else {}), "added_by": uid, "status": "pending" if review else "live"})
        lstore.save(lpath, ldata)
        astore.log(adata, uid, "pending" if review else "publish", f"{item['id']} {a['sid']} {a['no']}")
        astore.save(ctx["admin_path"], adata)
        ud.pop("add", None)
        if review:
            await show("أُرسلت للمراجعة وستُنشر بعد موافقة المعد 🕓", [home])
            try:
                await context.bot.send_message(owner, f"محاضرة بانتظار المراجعة من {a['by']}:\n{lec_title(item)}",
                                               reply_markup=Markup([[Btn("فتح المراجعة", callback_data="s:w")]]))
            except Exception:
                pass
        else:
            await show("تم النشر ✅", [home])
    elif act == "m":
        mine = lectures_for(uid, owner, ldata, adata, cat)
        rows = [[Btn(lec_title(x), callback_data=f"s:v:{x['id']}")] for x in mine[-30:]]
        rows.append([Btn("↩️ تراجع عن آخر تغيير", callback_data="s:U")] if uid == owner else [])
        await show("المحاضرات" + ("" if mine else ": لا يوجد شيء بعد"), [r for r in rows if r] + [home])
    elif act == "v" and len(p) > 2:
        x = lstore.find(ldata, p[2])
        if not x or not (uid == owner or x.get("added_by") == uid
                         or astore.can_manage(adata, uid, "edit", x, cat, owner)
                         or astore.can_manage(adata, uid, "pause", x, cat, owner)):
            return
        sname = ctx["full_cat"]["subjects"].get(x["sid"], {}).get("name", "")
        state = {"live": "منشورة", "paused": "موقوفة", "pending": "بانتظار المراجعة"}[x["status"]]

        def may(perm):
            return astore.can_manage(adata, uid, perm, x, cat, owner)
        first = []
        if may("pause"):
            first.append(Btn("▶️ نشر" if x["status"] != "live" else "⏸ إيقاف", callback_data=f"s:u:{x['id']}"))
        if may("renumber"):
            first.append(Btn("🔢 تغيير الرقم", callback_data=f"s:n:{x['id']}"))
        rows = [first] if first else []
        if may("edit"):
            rows.append([Btn("✏️ تعديل (عنوان، دكتور، نوع، ملف)", callback_data=f"s:E:{x['id']}")])
        if may("delete"):
            rows.append([Btn("🗑 حذف", callback_data=f"s:r:{x['id']}")])
        rows.append([Btn("🔙 المحاضرات", callback_data="s:m")])
        who = "" if x.get("added_by") == uid else f"\nأضافها: {x['by']}"
        await show(f"{sname}\n{lec_title(x)}\nالدكتور: {x['doctor']}\nالحالة: {state}{who}", rows)
    elif act == "E" and len(p) > 2:
        x = lstore.find(ldata, p[2])
        if not x or not astore.can_manage(adata, uid, "edit", x, cat, owner):
            await q.answer("لا تملك الصلاحية", show_alert=True)
            return
        await show("ماذا تريد أن تعدل؟", [
            [Btn("العنوان", callback_data=f"s:F:{x['id']}:title"), Btn("الدكتور", callback_data=f"s:F:{x['id']}:doctor")],
            [Btn("النوع (أونلاين/حضوري)", callback_data=f"s:F:{x['id']}:type"),
             Btn("استبدال الملف", callback_data=f"s:F:{x['id']}:file")],
            [Btn("🔙 رجوع", callback_data=f"s:v:{x['id']}")]])
    elif act == "F" and len(p) > 3:
        x = lstore.find(ldata, p[2])
        if not x or p[3] not in ("title", "doctor", "type", "file") or not astore.can_manage(adata, uid, "edit", x, cat, owner):
            await q.answer("لا تملك الصلاحية", show_alert=True)
            return
        if p[3] == "type":
            new_type = "inperson" if x["type"] == "online" else "online"
            if lstore.duplicate(ctx["full_cat"], ldata, x["sid"], x["no"], new_type, skip_id=x["id"], kind=x.get("kind")):
                await q.answer("يوجد رقم مطابق بهذا النوع", show_alert=True)
                return
            fields = {"type": new_type}
            if x["status"] == "live" and astore.needs_review(adata, uid, owner):
                fields["status"] = "pending"
            lstore.update(ldata, x["id"], **fields)
            lstore.save(lpath, ldata)
            astore.log(adata, uid, "edit", f"{x['id']} type")
            astore.save(ctx["admin_path"], adata)
            await show("تم تغيير النوع ✅", [[Btn("🔙 المحاضرة", callback_data=f"s:v:{x['id']}")]])
        else:
            ud["edit"] = {"id": x["id"], "field": p[3]}
            prompt = "أرسل ملف PDF الجديد." if p[3] == "file" else "اكتب القيمة الجديدة."
            await show(prompt, [cancel_row()])
    elif act in ("u", "r", "R", "n") and len(p) > 2:
        x = lstore.find(ldata, p[2])
        perm = {"u": "pause", "r": "delete", "R": "delete", "n": "renumber"}[act]
        if not x or not astore.can_manage(adata, uid, perm, x, cat, owner):
            await q.answer("لا تملك الصلاحية", show_alert=True)
            return
        if act == "u":
            if x["status"] == "pending" and uid != owner:
                await q.answer("بانتظار موافقة المعد", show_alert=True)
                return
            new = "paused" if x["status"] == "live" else "live"
            lstore.set_status(ldata, x["id"], new)
            lstore.save(lpath, ldata)
            astore.log(adata, uid, new, x["id"])
            astore.save(ctx["admin_path"], adata)
            await show(f"تم: {lec_title(x)}", [[Btn("🔙 المحاضرات", callback_data="s:m")]])
        elif act == "r":
            await show("تأكيد حذف: " + lec_title(x),
                       [[Btn("نعم، احذف", callback_data=f"s:R:{x['id']}"), Btn("إلغاء", callback_data=f"s:v:{x['id']}")]])
        elif act == "R":
            lstore.remove(ldata, x["id"])
            lstore.save(lpath, ldata)
            astore.log(adata, uid, "delete", x["id"])
            astore.save(ctx["admin_path"], adata)
            await show("تم الحذف.", [[Btn("🔙 المحاضرات", callback_data="s:m")]])
        else:
            ud["renum"] = x["id"]
            await show("اكتب الرقم الجديد للمحاضرة.", [cancel_row()])
    elif act == "U" and uid == owner:
        ok = lstore.undo(ldata)
        if ok:
            lstore.save(lpath, ldata)
            astore.log(adata, uid, "undo", "")
            astore.save(ctx["admin_path"], adata)
        await show("تم التراجع عن آخر تغيير." if ok else "لا يوجد ما يُتراجع عنه.", [home])
    elif act == "w" and uid == owner:
        pend = [x for x in ldata["items"] if x["status"] == "pending"]
        rows = []
        for x in pend[:20]:
            rows.append([Btn(lec_title(x), callback_data=f"s:v:{x['id']}")])
            rows.append([Btn("✅ موافقة", callback_data=f"s:k:{x['id']}"), Btn("❌ رفض", callback_data=f"s:R:{x['id']}")])
        await show("بانتظار المراجعة" + ("" if pend else ": لا شيء"), rows + [home])
    elif act == "k" and uid == owner and len(p) > 2:
        if lstore.set_status(ldata, p[2], "live"):
            lstore.save(lpath, ldata)
            astore.log(adata, uid, "approve", p[2])
            astore.save(ctx["admin_path"], adata)
        await show("تمت الموافقة ونُشرت ✅", [home])


async def on_message(update, context, ctx):
    """Text or document while an add/renumber flow is active. Returns True if it consumed the message."""
    ud = context.user_data
    msg = update.message
    uid = update.effective_user.id
    owner = ctx["owner"]
    adata = astore.load(ctx["admin_path"])
    if uid != owner and not astore.is_active(adata, uid):
        ud.pop("add", None)
        ud.pop("renum", None)
        ud.pop("edit", None)
        return False
    if ud.get("edit"):
        ldata = lstore.load(ctx["lectures_path"])
        x = lstore.find(ldata, ud["edit"]["id"])
        field = ud["edit"]["field"]
        if not x or not astore.can_manage(adata, uid, "edit", x, ctx["cat"], owner):
            ud.pop("edit", None)
            return False
        if field == "file":
            d = msg.document
            if d is None or d.mime_type != "application/pdf" or (d.file_size or 0) > MAX_PDF:
                await msg.reply_text("أرسل ملف PDF فقط (حتى 45 ميجابايت).")
                return True
            fields = {"tg_file_id": d.file_id}
        else:
            text = (msg.text or "").strip()
            if not text or len(text) > (80 if field == "title" else 60):
                await msg.reply_text("القيمة فارغة أو طويلة. أعد المحاولة.")
                return True
            fields = {field: text}
        if x["status"] == "live" and astore.needs_review(adata, uid, owner):
            fields["status"] = "pending"
        lstore.update(ldata, x["id"], **fields)
        lstore.save(ctx["lectures_path"], ldata)
        astore.log(adata, uid, "edit", f"{x['id']} {field}")
        astore.save(ctx["admin_path"], adata)
        ud.pop("edit", None)
        await msg.reply_text("تم التعديل ✅" + (" وهي الآن بانتظار مراجعة المعد." if fields.get("status") == "pending" else ""))
        return True
    if ud.get("renum") and msg.text:
        ldata = lstore.load(ctx["lectures_path"])
        x = lstore.find(ldata, ud["renum"])
        text = msg.text.strip()
        if not x or not text.isdigit():
            await msg.reply_text("اكتب رقما فقط.")
            return True
        no = int(text)
        if lstore.duplicate(ctx["full_cat"], ldata, x["sid"], no, x["type"], skip_id=x["id"], kind=x.get("kind")):
            await msg.reply_text("يوجد رقم مطابق في نفس المادة والنوع.")
            return True
        if lstore.set_number(ldata, x["id"], no):
            lstore.save(ctx["lectures_path"], ldata)
            astore.log(adata, uid, "renumber", f"{x['id']}={no}")
            astore.save(ctx["admin_path"], adata)
            await msg.reply_text("تم تغيير الرقم ✅")
        ud.pop("renum", None)
        return True
    a = ud.get("add")
    if not a:
        return False
    step = a["step"]
    if step == "file":
        d = msg.document
        if d is None or d.mime_type != "application/pdf":
            await msg.reply_text("أرسل ملف PDF فقط.")
            return True
        if d.file_size and d.file_size > MAX_PDF:
            await msg.reply_text("الملف كبير. الحد الأقصى 45 ميجابايت.")
            return True
        a["file_id"] = d.file_id
        a["step"] = "no"
        await msg.reply_text(STEP_PROMPTS["no"], reply_markup=Markup([cancel_row()]))
        return True
    if not msg.text:
        return True
    text = msg.text.strip()
    if step == "no":
        if not text.isdigit() or not 1 <= int(text) <= 99:
            await msg.reply_text("اكتب رقما من 1 إلى 99.")
            return True
        a["no"] = int(text)
        a["step"] = "title"
    elif step == "title":
        if len(text) > 80:
            await msg.reply_text("العنوان طويل. أقل من 80 حرفا.")
            return True
        a["title"] = text
        a["step"] = "doctor"
    elif step == "doctor":
        if len(text) > 60:
            await msg.reply_text("الاسم طويل. أقل من 60 حرفا.")
            return True
        a["doctor"] = text
        a["step"] = "type"
        sup = adata["supervisors"].get(str(uid))
        a["by"] = (sup or {}).get("name") or ctx.get("owner_name", "المعد")
        await msg.reply_text("ماذا ترفع؟ (النوع والملف):", reply_markup=Markup([
            [Btn("المحاضرة أونلاين", callback_data="s:t:online"), Btn("المحاضرة حضوري", callback_data="s:t:inperson")],
            [Btn("ملخص أونلاين", callback_data="s:t:online:summary"), Btn("ملخص حضوري", callback_data="s:t:inperson:summary")],
            [Btn("📝 نموذج امتحان", callback_data="s:t:online:exam"), Btn("📎 مادة مهمة", callback_data="s:t:online:extra")],
            *([[Btn("الأصل أونلاين", callback_data="s:t:online:original"),
                Btn("الأصل حضوري", callback_data="s:t:inperson:original")]] if menu.ENABLE_ORIGINAL else []),
            cancel_row()]))
        return True
    else:
        return True
    await msg.reply_text(STEP_PROMPTS[a["step"]], reply_markup=Markup([cancel_row()]))
    return True
