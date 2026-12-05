"""Owner panel (/admin): supervisors, invite links, permissions, audit log, settings, backup.

Callback data starts with "a:". Supervisor data is in admin_store (volume), never in the repo.
"""
import asyncio
import time

from telegram import InlineKeyboardButton as Btn, InlineKeyboardMarkup as Markup

import admin_store as store
import stats
import backup

DAY = 24 * 3600


def spec_list(cat):
    """[(key 'i.j.k', label)] for every specialization."""
    out = []
    for i, col in enumerate(cat.get("colleges", [])):
        for j, yr in enumerate(col.get("years", [])):
            for k, sp in enumerate(yr.get("specializations", [])):
                out.append((f"{i}.{j}.{k}", f"{sp['name']} ({col['name']} {yr['name']})"))
    return out


def spec_label(cat, key):
    return dict(spec_list(cat)).get(key, key)


def fmt_time(t):
    return time.strftime("%m-%d %H:%M", time.gmtime(t + 3 * 3600))  # Arabia time


def audit_text(data, limit=15):
    rows = data["audit"][-limit:][::-1]
    if not rows:
        return "السجل فارغ."
    return "\n".join(f"{fmt_time(r['t'])} | {r['by']} | {r['act']} {r['d']}" for r in rows)


def home_markup():
    return Markup([
        [Btn("👥 المشرفون", callback_data="a:s"), Btn("➕ دعوة مشرف", callback_data="a:i")],
        [Btn("📜 سجل العمليات", callback_data="a:l"), Btn("⚙️ الإعدادات", callback_data="a:g")],
        [Btn("➕ إضافة محاضرة", callback_data="s:a"), Btn("📚 المحاضرات", callback_data="s:m")],
        [Btn("✅ بانتظار المراجعة", callback_data="s:w")],
        [Btn("📊 الإحصائيات", callback_data="a:k:t")],
        [Btn("💾 نسخ احتياطي الآن", callback_data="a:b")],
    ])


PERIODS = [("t", "اليوم"), ("w", "7 أيام"), ("m", "30 يوم"), ("a", "الكل"), ("c", "فترة مخصصة")]


def _lec_name(cat, key):
    sid, _, rest = key.partition(":")
    no, _, rest = rest.partition(":")
    typ, _, kind = rest.partition(":")
    name = cat.get("subjects", {}).get(sid, {}).get("name", sid)
    pre = {"summary": "ملخص محاضرة", "original": "المحاضرة الأصل", "exam": "نموذج امتحان", "extra": "مادة مهمة"}.get(kind, "محاضرة")
    return f"{name} - {pre} {no} ({menu_types.get(typ, typ)})"


menu_types = {"online": "أونلاين", "inperson": "حضوري"}


def stats_text(cat, data, period, custom=None):
    s = stats.summary(period, custom=custom)
    title = dict(PERIODS).get(period, "")
    if period == "c" and custom:
        title = f"{custom[0]} إلى {custom[1]}"
    lines = [f"📊 الإحصائيات ({title}، {s['days']} يوم مسجل)", "",
             f"👥 مستخدمون مختلفون: {s['users']}  (جدد: {s['new']})",
             f"👆 ضغطات: {s['taps']}   🚀 /start: {s['starts']}",
             f"📥 محاضرات منزلة: {s['downloads']}",
             f"🧮 كل المستخدمين منذ البداية: {s['all_users']}"]
    def block(head, items, fmt):
        if items:
            lines.extend(["", head] + [f"{i}. {fmt(k)} : {v}" for i, (k, v) in enumerate(items, 1)])
    block("🔥 أكثر المحاضرات تنزيلا:", stats.top(s["dl"]), lambda k: _lec_name(cat, k))
    block("🎓 أكثر التخصصات استخداما:", stats.top(s["sp"]), lambda k: spec_label(cat, k))
    block("📚 أكثر المواد فتحا:", stats.top(s["sb"]), lambda k: cat.get("subjects", {}).get(k, {}).get("name", k))
    if s["ac"]:
        lines.extend(["", "🧑‍🏫 نشاط المشرفين:"])
        for actor, acts in sorted(s["ac"].items(), key=lambda kv: -sum(kv[1].values()))[:8]:
            who = data["supervisors"].get(actor, {}).get("name", "المعد" if actor else actor)
            lines.append(f"• {who}: " + "، ".join(f"{k} {v}" for k, v in sorted(acts.items(), key=lambda kv: -kv[1])[:4]))
    return "\n".join(lines)


def stats_markup(period):
    rows = [[Btn(("🔘 " if p == period else "") + label, callback_data=f"a:k:{p}")] for p, label in PERIODS]
    return Markup([[r[0] for r in rows[:3]], [r[0] for r in rows[3:]], back_row()])


async def on_range_text(update, context, ctx):
    """Owner typed 'YYYY-MM-DD YYYY-MM-DD' after choosing a custom period. True if consumed."""
    msg = update.message
    if not context.user_data.get("strange") or update.effective_user.id != ctx["owner"] or not msg or not msg.text:
        return False
    rng = stats.parse_range(msg.text)
    if not rng:
        await msg.reply_text("الصيغة: 2026-12-01 2026-12-05 (من تاريخ إلى تاريخ). أو اضغط لوحة التحكم.")
        return True
    context.user_data.pop("strange", None)
    await msg.reply_text(stats_text(ctx["cat"], store.load(ctx["data_path"]), "c", rng), reply_markup=stats_markup("c"))
    return True


def back_row():
    return [Btn("🔙 لوحة التحكم", callback_data="a:h")]


def sup_list_markup(data):
    rows = [[Btn(("⏸ " if s["paused"] else "✅ ") + s["name"], callback_data=f"a:v:{uid}")]
            for uid, s in data["supervisors"].items()]
    rows.append(back_row())
    return Markup(rows)


def part_text(allowed, universe):
    if allowed is None:
        return "الكل"
    names = dict(universe)
    return "، ".join(str(names.get(k, k)) for k in allowed)


def scope_text(cat, sc):
    lv, sm, sb = store.scope_label_universe(cat, sc["spec"])
    return (f"• {spec_label(cat, sc['spec'])}\n   المستويات: {part_text(sc['levels'], lv)}"
            f"\n   الفصول: {part_text(sc['sems'], sm)}\n   المواد: {part_text(sc['subjects'], sb)}")


def sup_text(cat, uid, s):
    scopes = "\n".join(scope_text(cat, sc) for sc in s["scopes"]) or "-"
    state = "معلّق" if s["paused"] else "نشط"
    return f"المشرف: {s['name']}\nالرقم: {uid}\nالحالة: {state}\nالنطاق:\n{scopes}"


def sup_markup(data, uid):
    s = data["supervisors"][uid]
    rows = [[Btn(("✅ " if s["perms"].get(p) else "❌ ") + label, callback_data=f"a:p:{uid}:{p}")]
            for p, label in store.PERMS.items()]
    rows.append([Btn("🎯 النطاق (سنة/تخصص/مستوى/فصل/مادة)", callback_data=f"a:c:{uid}")])
    rows.append([Btn("▶️ رفع التعليق" if s["paused"] else "⏸ تعليق المشرف", callback_data=f"a:t:{uid}"),
                 Btn("🗑 حذف", callback_data=f"a:d:{uid}")])
    rows.append([Btn("🔙 المشرفون", callback_data="a:s")])
    return Markup(rows)


def scopes_markup(cat, uid, s):
    rows = [[Btn(f"🎯 {spec_label(cat, sc['spec'])}"[:60], callback_data=f"a:q:{uid}:{n}")]
            for n, sc in enumerate(s["scopes"])]
    rows.append([Btn("➕ إضافة تخصص للنطاق", callback_data=f"a:w:{uid}")])
    rows.append([Btn("🔙 المشرف", callback_data=f"a:v:{uid}")])
    return Markup(rows)


def scope_markup(cat, uid, n, sc):
    lv, sm, sb = store.scope_label_universe(cat, sc["spec"])
    rows = []
    for field, code, universe in (("levels", "l", lv), ("sems", "m", sm), ("subjects", "j", sb)):
        rows.append([Btn({"levels": "— المستويات —", "sems": "— الفصول —", "subjects": "— المواد —"}[field],
                         callback_data="a:z")])
        for key, name in universe:
            on = sc[field] is None or key in sc[field]
            rows.append([Btn(("✅ " if on else "⬜ ") + str(name), callback_data=f"a:x:{uid}:{n}:{code}:{key}"[:64])])
    rows.append([Btn("🗑 إزالة هذا التخصص من النطاق", callback_data=f"a:y:{uid}:{n}")])
    rows.append([Btn("🔙 النطاق", callback_data=f"a:c:{uid}")])
    return Markup(rows)


async def handle(update, context, ctx):
    """Owner callbacks. ctx: dict with cat, data_path, owner id, bot username, data_dir."""
    q = update.callback_query
    uid = q.from_user.id
    if uid != ctx["owner"]:
        await q.answer("غير مسموح", show_alert=True)
        return
    path = ctx["data_path"]
    data = store.load(path)
    cat = ctx["cat"]
    parts = q.data.split(":")
    act = parts[1] if len(parts) > 1 else "h"

    async def show(text, markup):
        await q.edit_message_text(text, reply_markup=markup)

    if act == "h":
        await show("لوحة التحكم", home_markup())
    elif act == "s":
        await show(f"المشرفون ({len(data['supervisors'])})", sup_list_markup(data))
    elif act == "v" and len(parts) > 2 and parts[2] in data["supervisors"]:
        await show(sup_text(cat, parts[2], data["supervisors"][parts[2]]), sup_markup(data, parts[2]))
    elif act == "p" and len(parts) > 3:
        if store.toggle_perm(data, parts[2], parts[3], uid) is not None:
            store.save(path, data)
            await show(sup_text(cat, parts[2], data["supervisors"][parts[2]]), sup_markup(data, parts[2]))
    elif act == "t" and len(parts) > 2 and parts[2] in data["supervisors"]:
        now_paused = not data["supervisors"][parts[2]]["paused"]
        store.set_paused(data, parts[2], now_paused, uid)
        store.save(path, data)
        await show(sup_text(cat, parts[2], data["supervisors"][parts[2]]), sup_markup(data, parts[2]))
        try:
            await context.bot.send_message(int(parts[2]), "تم تعليق صلاحياتك كمشرف من المعد مؤقتا." if now_paused
                                           else "أعاد المعد تفعيل صلاحياتك كمشرف ✅ استخدم /admin.")
        except Exception:
            pass
    elif act == "c" and len(parts) > 2 and parts[2] in data["supervisors"]:
        s = data["supervisors"][parts[2]]
        await show("نطاق " + s["name"] + "\nاختر تخصصا لتعديل مستوياته وفصوله ومواده:\n\n" +
                   ("\n".join(scope_text(cat, sc) for sc in s["scopes"]) or "-"), scopes_markup(cat, parts[2], s))
    elif act == "q" and len(parts) > 3 and parts[2] in data["supervisors"]:
        s = data["supervisors"][parts[2]]
        n = int(parts[3])
        if n < len(s["scopes"]):
            await show(scope_text(cat, s["scopes"][n]) + "\n\n✅ = مسموح. اضغط لتبديل الاختيار.",
                       scope_markup(cat, parts[2], n, s["scopes"][n]))
    elif act == "x" and len(parts) > 5 and parts[2] in data["supervisors"]:
        s = data["supervisors"][parts[2]]
        n = int(parts[3])
        if n < len(s["scopes"]):
            sc = s["scopes"][n]
            field = {"l": "levels", "m": "sems", "j": "subjects"}.get(parts[4])
            lv, sm, sb = store.scope_label_universe(cat, sc["spec"])
            universe = {"levels": lv, "sems": sm, "subjects": sb}[field]
            key = parts[5] if field == "subjects" else int(parts[5])
            if store.toggle_scope_item(sc, field, key, [k for k, _ in universe]):
                store.log(data, uid, "scope", f"{parts[2]}:{sc['spec']}:{field}")
                store.save(path, data)
            else:
                await q.answer("لا يمكن ترك الخيارات فارغة", show_alert=True)
            await show(scope_text(cat, sc) + "\n\n✅ = مسموح. اضغط لتبديل الاختيار.", scope_markup(cat, parts[2], n, sc))
    elif act == "y" and len(parts) > 3 and parts[2] in data["supervisors"]:
        s = data["supervisors"][parts[2]]
        n = int(parts[3])
        if n < len(s["scopes"]) and len(s["scopes"]) > 1:
            gone = s["scopes"].pop(n)
            store.log(data, uid, "scope-del", f"{parts[2]}:{gone['spec']}")
            store.save(path, data)
        await show("نطاق " + s["name"], scopes_markup(cat, parts[2], s))
    elif act == "w" and len(parts) > 2 and parts[2] in data["supervisors"]:
        have = store.sup_specs(data["supervisors"][parts[2]])
        rows = [[Btn(label[:60], callback_data=f"a:u:{parts[2]}:{key}")] for key, label in spec_list(cat) if key not in have]
        await show("اختر التخصص الذي تضيفه للنطاق:", Markup(rows + [[Btn("🔙 النطاق", callback_data=f"a:c:{parts[2]}")]]))
    elif act == "u" and len(parts) > 3 and parts[2] in data["supervisors"] and parts[3] in dict(spec_list(cat)):
        s = data["supervisors"][parts[2]]
        if parts[3] not in store.sup_specs(s):
            s["scopes"].append(store.full_scope(parts[3]))
            store.log(data, uid, "scope-add", f"{parts[2]}:{parts[3]}")
            store.save(path, data)
        await show("نطاق " + s["name"], scopes_markup(cat, parts[2], s))
    elif act == "z":
        await q.answer()
    elif act == "d" and len(parts) > 2 and parts[2] in data["supervisors"]:
        await show("تأكيد حذف المشرف " + data["supervisors"][parts[2]]["name"] + "؟",
                   Markup([[Btn("نعم، احذف", callback_data=f"a:D:{parts[2]}"), Btn("إلغاء", callback_data=f"a:v:{parts[2]}")]]))
    elif act == "D" and len(parts) > 2:
        store.remove(data, parts[2], uid)
        store.save(path, data)
        await show(f"المشرفون ({len(data['supervisors'])})", sup_list_markup(data))
    elif act == "i":
        specs = spec_list(cat)
        rows = [[Btn(label, callback_data=f"a:n:{key}")] for key, label in specs]
        rows.append(back_row())
        await show("اختر التخصص الذي سيشرف عليه المشرف الجديد:", Markup(rows))
    elif act == "n" and len(parts) > 2:
        if parts[2] not in dict(spec_list(cat)):
            return
        code = store.new_invite(data, [parts[2]], uid)
        store.save(path, data)
        link = f"https://t.me/{ctx['bot_username']}?start=inv_{code}"
        await show(f"رابط دعوة لتخصص: {spec_label(cat, parts[2])}\n\n{link}\n\nيعمل مرة واحدة ويصلح 24 ساعة. أرسله للمشرف فقط.",
                   Markup([[Btn("➕ دعوة أخرى", callback_data="a:i")], back_row()]))
    elif act == "k" and len(parts) > 2 and parts[2] in dict(PERIODS):
        stats.flush()
        if parts[2] == "c":
            context.user_data["strange"] = True
            await show("أرسل الفترة هكذا: من تاريخ إلى تاريخ\nمثال: 2026-12-01 2026-12-05", Markup([back_row()]))
        else:
            context.user_data.pop("strange", None)
            await show(stats_text(cat, data, parts[2]), stats_markup(parts[2]))
    elif act == "l":
        await show(audit_text(data), Markup([back_row()]))
    elif act == "g":
        on = data["settings"]["review"]
        await show("الإعدادات\n\nمراجعة المحاضرات قبل النشر: " + ("مفعلة" if on else "متوقفة"),
                   Markup([[Btn("إيقاف المراجعة" if on else "تفعيل المراجعة", callback_data="a:r")], back_row()]))
    elif act == "r":
        store.toggle_review(data, uid)
        store.save(path, data)
        on = data["settings"]["review"]
        await show("الإعدادات\n\nمراجعة المحاضرات قبل النشر: " + ("مفعلة" if on else "متوقفة"),
                   Markup([[Btn("إيقاف المراجعة" if on else "تفعيل المراجعة", callback_data="a:r")], back_row()]))
    elif act == "b":
        ok, text = await asyncio.to_thread(backup.run, ctx["data_dir"])
        store.log(data, uid, "backup", "ok" if ok else "fail")
        store.save(path, data)
        await show(("✅ " if ok else "⚠️ ") + text, Markup([back_row()]))


async def join_with_invite(update, context, code, ctx):
    """Called from /start inv_<code>. Returns True if the code was valid."""
    user = update.effective_user
    data = store.load(ctx["data_path"])
    name = " ".join(x for x in (user.first_name, user.last_name) if x) or str(user.id)
    sup = store.accept_invite(data, code, user.id, name)
    store.save(ctx["data_path"], data)
    if not sup:
        await update.message.reply_text("رابط الدعوة غير صالح أو منتهي. اطلب رابطا جديدا من المعد.")
        return False
    specs = "، ".join(spec_label(ctx["cat"], k) for k in store.sup_specs(sup))
    await update.message.reply_text(f"تم تسجيلك مشرفا على: {specs} ✅\nاستخدم /admin لفتح لوحتك.")
    try:
        await context.bot.send_message(ctx["owner"], f"مشرف جديد انضم: {name} ({user.id})\n{specs}")
    except Exception:
        pass
    return True


async def nightly_backup(app, data_dir, owner):
    """Runs once a day. First run 5 minutes after start, then every 24h."""
    import logging
    await asyncio.sleep(300)
    while True:
        ok, text = await asyncio.to_thread(backup.run, data_dir)
        logging.getLogger("backup").info("%s %s", "ok" if ok else "skip/fail", text)
        if not ok and owner and "لا توجد" not in text:
            try:
                await app.bot.send_message(owner, "⚠️ " + text)
            except Exception:
                pass
        await asyncio.sleep(DAY)
