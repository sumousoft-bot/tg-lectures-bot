"""Telegram lectures bot: Taiz University, Faculty of Applied Sciences.

Menu flow: college > year > specialization > level > semester > subject > lecture.
Every step is shown, unavailable ones are marked "قريباً". Content: catalog.json (see menu.py).

Run on a PC (polling):   python bot.py
Needs BOT_TOKEN in the environment (never in code, never in chat).
Optional env: ADMIN_ID (owner's Telegram user id), OWNER_LINK (owner's Telegram link).
"""
import asyncio
import html
import json
import logging
import os
import time
from pathlib import Path

from telegram.constants import ParseMode
from telegram.error import BadRequest
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions, Update
from telegram.ext import (Application, CallbackQueryHandler, CommandHandler, ContextTypes,
                          MessageHandler, filters)

import admin
import admin_store
import feedback
import lectures_store
import stats
import sup
import menu
from profile_setup import post_init, owner_url

BASE = Path(__file__).resolve().parent
CATALOG = BASE / "catalog.json"
CONFIG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))

TOKEN = os.environ.get("BOT_TOKEN", "")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "").rstrip("/")
PORT = int(os.environ.get("PORT", "10000"))

NO_PREVIEW = LinkPreviewOptions(is_disabled=True)  # no big profile card under messages with his link

TITLES = {0: "اختر الكلية:", 1: "اختر العام الدراسي:", 2: "اختر التخصص:",
          3: "اختر المستوى:", 4: "اختر الفصل الدراسي:"}

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

# Last choice per user. Kept in a small JSON file. On Railway the disk is wiped on
# every deploy, so a redeploy forgets everyone's last choice (they just start over).
DATA_DIR = Path(os.environ.get("DATA_DIR") or "/tmp/lectures_bot_data")
LAST_FILE = DATA_DIR / "last_choice.json"


_LAST = None        # user id -> last path, kept in memory
_LAST_DIRTY = False  # written to disk by flush_last() every few seconds, not on every tap


def load_last():
    global _LAST
    if _LAST is None:
        try:
            _LAST = json.loads(LAST_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _LAST = {}
    return _LAST


def save_last(user_id, path):
    global _LAST_DIRTY
    data = load_last()
    if data.get(str(user_id)) == path:
        return
    data[str(user_id)] = path
    _LAST_DIRTY = True


def flush_last():
    """Write the last-choice map if it changed. Called by a timer and at shutdown."""
    global _LAST_DIRTY
    if not _LAST_DIRTY or _LAST is None:
        return
    _LAST_DIRTY = False
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = LAST_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(_LAST), encoding="utf-8")
        tmp.replace(LAST_FILE)
    except OSError as exc:
        _LAST_DIRTY = True
        logging.getLogger("last").warning("could not save last choice (%s)", type(exc).__name__)


async def flush_loop():
    n = 0
    while True:
        await asyncio.sleep(20)
        flush_last()
        n += 1
        if n % 3 == 0:
            stats.flush()


def last_path(cat, user_id):
    path = load_last().get(str(user_id))
    if not isinstance(path, list) or not path or not all(isinstance(i, int) for i in path):
        return None
    if menu.build_view(cat, path)["kind"] == "empty":
        return None
    return path


_CAT = {}  # file path -> ((mtime_ns, size), parsed). Re-read only when the file changes.


def _stamp(path):
    try:
        st = path.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def base_catalog():
    key = _stamp(CATALOG)
    hit = _CAT.get("base")
    if hit and hit[0] == key:
        return hit[1]
    value = menu.load(CATALOG)
    _CAT["base"] = (key, value)
    _CAT.pop("merged", None)
    return value


def catalog():
    """Base catalog plus live lectures added from Telegram (volume). Cached until a file changes."""
    base = base_catalog()
    extra_path = DATA_DIR / "lectures_extra.json"
    key = (_CAT["base"][0], _stamp(extra_path))
    hit = _CAT.get("merged")
    if hit and hit[0] == key:
        return hit[1]
    value = lectures_store.merge(base, lectures_store.load(extra_path))
    _CAT["merged"] = (key, value)
    return value


def owner_id():
    """Owner's Telegram user id from the environment. 0 means nobody is owner."""
    try:
        return int(os.environ.get("ADMIN_ID") or CONFIG.get("admin_id") or 0)
    except ValueError:
        return 0


def is_owner(update):
    uid = owner_id()
    return bool(uid) and update.effective_user is not None and update.effective_user.id == uid


def _numbered(view):
    """Long-name entries shown as a numbered list in the text with short number buttons."""
    if view["kind"] == "section":
        return view["entries"]
    if view["kind"] == "lectures":
        return [(l, p) for l, p in view["entries"]
                if p is not None and p[menu.LECTURES_DEPTH] >= 0]
    return []


def keyboard(view, resume=None):
    rows = []
    if resume:
        rows.append([InlineKeyboardButton("↩️ متابعة: " + resume, callback_data="l")])
    numbered = _numbered(view)
    nset = {tuple(p) for _, p in numbered}
    row = []
    for i, (label, path) in enumerate(numbered):
        row.append(InlineKeyboardButton(str(i + 1), callback_data=menu.encode(path)))
        if len(row) == 5:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    for label, path in view["entries"]:
        if path is not None and tuple(path) in nset:
            continue
        data = menu.SOON_DATA if path is None else menu.encode(path)
        rows.append([InlineKeyboardButton(label, callback_data=data)])
    if not view["path"]:
        rows.append([InlineKeyboardButton("💬 الملاحظات والمشاكل والاقتراحات", callback_data="f")])
    if view["path"]:
        rows.append([InlineKeyboardButton("🔙 رجوع", callback_data=menu.encode(view["back"])),
                     InlineKeyboardButton("🏠 الرئيسية", callback_data=menu.encode([]))])
    url = owner_url()
    if url:
        rows.append([InlineKeyboardButton("👤 تواصل مع المعد", url=url)])
    return InlineKeyboardMarkup(rows)


def view_text(cat, view):
    crumbs = menu.breadcrumb(cat, view["path"])
    head = ("📍 " + " › ".join(crumbs) + "\n\n") if crumbs else ""
    if view["kind"] == "empty":
        return head + "لا يوجد محتوى هنا بعد. جرب لاحقا."
    if view["kind"] == "lectures":
        text = head + "اختر المحاضرة ويصلك ملفها PDF:"
        lines = "\n".join(f"{i}. {label}" for i, (label, _) in enumerate(_numbered(view), 1))
        return text + ("\n\n" + lines if lines else "")
    if view["kind"] == "section":
        text = head + view["title"] + "\n\nاختر الملف:"
        lines = "\n".join(f"{i}. {label}" for i, (label, _) in enumerate(_numbered(view), 1))
        return text + ("\n\n" + lines if lines else "")
    if view["kind"] == "subjects":
        return head + "اختر المادة:"
    return head + TITLES.get(len(view["path"]), "اختر:")


def resume_label(cat, path):
    names = menu.breadcrumb(cat, path)
    if len(path) > menu.SUBJECTS_DEPTH:
        sids = menu._subject_ids(cat, path)
        if path[menu.SUBJECTS_DEPTH] < len(sids):
            names.append(cat["subjects"][sids[path[menu.SUBJECTS_DEPTH]]]["name"])
    return " › ".join(names[-3:])


def welcome_html():
    """Welcome text as HTML. The owner's name is a link to his Telegram account."""
    name = html.escape(CONFIG.get("owner_name", "الطالب عبدالله مبارك"))
    url = owner_url()
    link = f'<a href="{html.escape(url, quote=True)}">{name}</a>' if url else name
    return html.escape(CONFIG["welcome"]).replace("{owner}", link)


def admin_ctx(context):
    return {"owner": owner_id(), "cat": base_catalog(), "full_cat": catalog(),
            "data_path": DATA_DIR / "admin.json", "admin_path": DATA_DIR / "admin.json",
            "lectures_path": DATA_DIR / "lectures_extra.json", "owner_name": CONFIG.get("owner_name", "المعد"),
            "data_dir": DATA_DIR, "bot_username": context.bot.username}


async def admin_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if is_owner(update):
        await update.message.reply_text("لوحة التحكم", reply_markup=admin.home_markup())
    elif admin_store.is_active(admin_store.load(DATA_DIR / "admin.json"), uid):
        await update.message.reply_text("لوحة المشرف", reply_markup=InlineKeyboardMarkup(sup.home_rows(owner_id(), uid)))
    elif str(uid) in admin_store.load(DATA_DIR / "admin.json")["supervisors"]:
        await update.message.reply_text("حسابك كمشرف معلّق من المعد مؤقتا.")
    # anyone else: silent


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("fb", None)
    arg = context.args[0] if context.args else ""
    if arg.startswith("inv_") and len(arg) < 40:
        await admin.join_with_invite(update, context, arg[4:], admin_ctx(context))
        return
    stats.start(update.effective_user.id)
    cat = catalog()
    view = menu.build_view(cat, [])
    text = welcome_html()
    if view["kind"] != "empty":
        text += "\n\n" + html.escape(view_text(cat, view))
    last = last_path(cat, update.effective_user.id)
    resume = resume_label(cat, last) if last else None
    await update.message.reply_text(text, reply_markup=keyboard(view, resume=resume), parse_mode=ParseMode.HTML,
                                    link_preview_options=NO_PREVIEW)


async def my_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"رقمك في تليجرام: {update.effective_user.id}")


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update):
        return  # owner only, silent for everyone else
    lines = [f"{s['spec']}: {s['levels']} مستوى، {s['subjects']} مادة، {s['files']} ملف"
             for s in menu.stats(catalog())]
    await update.message.reply_text("\n".join(lines) if lines else "لا يوجد محتوى بعد.")


FEEDBACK_HISTORY = {}  # user id -> send times (memory only; resets on restart)


def feedback_keyboard():
    return InlineKeyboardMarkup([[InlineKeyboardButton("❌ إلغاء", callback_data="fc"),
                                  InlineKeyboardButton("🏠 الرئيسية", callback_data=menu.encode([]))]])


async def feedback_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not owner_id():
        await update.message.reply_text(feedback.NOT_READY)
        return
    context.user_data["fb"] = True
    await update.message.reply_text(feedback.ASK, reply_markup=feedback_keyboard())


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """A private text counts as a note only right after the student tapped the feedback button."""
    if context.user_data.get("strange") and await admin.on_range_text(update, context, admin_ctx(context)):
        return
    if (context.user_data.get("add") or context.user_data.get("renum") or context.user_data.get("edit")) and update.message is not None \
            and await sup.on_message(update, context, admin_ctx(context)):
        return
    if not context.user_data.get("fb") or update.message is None or not update.message.text:
        return
    user = update.effective_user
    text = update.message.text.strip()
    if len(text) > feedback.MAX_LEN:
        await update.message.reply_text(feedback.TOO_LONG)
        return
    wait = feedback.wait_seconds(FEEDBACK_HISTORY, user.id)
    if wait:
        await update.message.reply_text(feedback.wait_text(wait))
        return
    try:
        await context.bot.send_message(owner_id(), feedback.owner_message(user, text))
    except Exception as exc:  # owner never opened the bot, or blocked it
        logging.getLogger("feedback").warning("could not forward a note (%s)", type(exc).__name__)
        await update.message.reply_text(feedback.NOT_READY)
        return
    if len(FEEDBACK_HISTORY) > 2000:  # keep memory small: drop users whose notes are all older than an hour
        for uid_ in [u for u, ts in FEEDBACK_HISTORY.items() if not ts or time.time() - ts[-1] > 3600]:
            del FEEDBACK_HISTORY[uid_]
    feedback.record(FEEDBACK_HISTORY, user.id)
    context.user_data.pop("fb", None)
    await update.message.reply_text(feedback.THANKS)


async def on_doc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message is not None and (context.user_data.get("add") or context.user_data.get("edit")):
        await sup.on_message(update, context, admin_ctx(context))


async def send_lecture(message, subject, lec, sid):
    """Send one file. Returns False if it is missing."""
    stats.download(f"{sid}:{lec['no']}:{lec.get('type', '')}" + (":" + lec["kind"] if lec.get("kind") else ""))
    if menu.kind_of(lec) == "audio":
        caption = menu.lecture_caption(subject, lec)
        if lec.get("tg_file_id"):
            await message.reply_audio(audio=lec["tg_file_id"], caption=caption, title=lec.get("title", ""))
            return True
        f = BASE / lec["file"] if lec.get("file") else None
        if not f or not f.is_file():
            return False
        with f.open("rb") as fh:
            await message.reply_audio(audio=fh, filename=menu.lecture_filename(lec),
                                      caption=caption, title=lec.get("title", ""))
        return True
    if lec.get("tg_file_id"):
        await message.reply_document(document=lec["tg_file_id"], caption=menu.lecture_caption(subject, lec))
        return True
    pdf = BASE / lec["file"] if lec.get("file") else None
    if not pdf or not pdf.is_file():
        return False
    with pdf.open("rb") as fh:
        await message.reply_document(document=fh, filename=menu.lecture_filename(lec),
                                     caption=menu.lecture_caption(subject, lec))
    return True


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    data = query.data or ""
    if data == menu.SOON_DATA:
        await query.answer(menu.SOON + " ⏳", show_alert=True)
        return
    await query.answer()
    if data.startswith("s:"):
        await sup.handle(update, context, admin_ctx(context))
        return
    if data.startswith("a:"):
        await admin.handle(update, context, admin_ctx(context))
        return
    if data == "f":
        if not owner_id():
            await query.edit_message_text(feedback.NOT_READY)
            return
        context.user_data["fb"] = True
        await query.edit_message_text(feedback.ASK, reply_markup=feedback_keyboard())
        return
    stats.touch(query.from_user.id)
    if data in ("fc", "l") or data.startswith("m"):
        context.user_data.pop("fb", None)
    cat = catalog()
    if data == "fc":
        data = "m"
    if data == "l":
        path = last_path(cat, query.from_user.id) or []
    else:
        path = menu.decode(data)
    if path is None:
        return
    if len(path) in (menu.LECTURES_DEPTH + 1, menu.LECTURES_DEPTH + 2) and path[menu.LECTURES_DEPTH] < 0:
        sec = menu.resolve_section(cat, path[:menu.LECTURES_DEPTH + 1])
        if not sec:
            await query.edit_message_text("لا يوجد محتوى هنا. حدث القائمة بـ /start")
            return
        if len(path) == menu.LECTURES_DEPTH + 1:
            view = menu.section_view(cat, path)
            await query.edit_message_text(view_text(cat, view), reply_markup=keyboard(view),
                                          link_preview_options=NO_PREVIEW)
            return
        i = path[-1]
        if 0 <= i < len(sec[2]):
            sid = menu._subject_ids(cat, path)[path[5]]
            if not await send_lecture(query.message, sec[0], sec[2][i], sid):
                await query.edit_message_text("الملف غير موجود. حدث القائمة بـ /start")
        return
    if len(path) in (menu.LECTURES_DEPTH + 1, menu.LECTURES_DEPTH + 2):
        found = menu.resolve_group(cat, path[:menu.LECTURES_DEPTH + 1])
        if not found:
            await query.edit_message_text("الملف غير موجود. حدث القائمة بـ /start")
            return
        subject, group = found
        if len(path) == menu.LECTURES_DEPTH + 1:
            if len(group) > 1:  # several kinds for this number: let the student pick
                rows = [[InlineKeyboardButton(label, callback_data=menu.encode(p))]
                        for label, p in menu.choice_entries(group, path)]
                rows.append([InlineKeyboardButton("🔙 رجوع", callback_data=menu.encode(path[:-1])),
                             InlineKeyboardButton("🏠 الرئيسية", callback_data=menu.encode([]))])
                await query.edit_message_text(menu.lecture_label(group[0]) + "\n\nماذا تريد؟",
                                              reply_markup=InlineKeyboardMarkup(rows))
                return
            todo = group
        else:
            k = path[-1]
            if k == len(group):
                todo = group
            elif 0 <= k < len(group):
                todo = [group[k]]
            else:
                return
        sid = menu._subject_ids(cat, path)[path[5]]
        for lec_ in todo:
            if not await send_lecture(query.message, subject, lec_, sid):
                await query.edit_message_text("الملف غير موجود. حدث القائمة بـ /start")
                return
        return
    view = menu.build_view(cat, path)
    if len(path) == 3:
        stats.spec_open(".".join(map(str, path)))
    elif len(path) == menu.LECTURES_DEPTH and view["kind"] != "empty":
        stats.subject_open(menu._subject_ids(cat, path)[path[5]])
    if path and view["kind"] != "empty":
        save_last(query.from_user.id, path)
    await query.edit_message_text(view_text(cat, view), reply_markup=keyboard(view),
                                  link_preview_options=NO_PREVIEW)


async def on_error(update, context):
    """Double taps give harmless BadRequests ("not modified", "query too old"). Log everything else briefly."""
    err = context.error
    if isinstance(err, BadRequest) and ("not modified" in str(err) or "too old" in str(err)):
        return
    logging.getLogger("bot").warning("handler error: %s", type(err).__name__)


async def startup(app):
    await post_init(app)
    stats.init(DATA_DIR / "stats.json")
    admin_store.LOG_HOOK = lambda actor, action: stats.act(actor, action)
    app.bot_data["backup_task"] = asyncio.create_task(admin.nightly_backup(app, DATA_DIR, owner_id()))
    app.bot_data["flush_task"] = asyncio.create_task(flush_loop())


async def shutdown(app):
    for name in ("backup_task", "flush_task"):
        task = app.bot_data.get(name)
        if task:
            task.cancel()
    flush_last()
    stats.flush()


def main():
    if not TOKEN:
        raise SystemExit("BOT_TOKEN is not set. Put it in the environment or a hosting secret, never in code.")
    app = Application.builder().token(TOKEN).post_init(startup).post_shutdown(shutdown).build()
    app.add_handler(CommandHandler("start", start))
    app.add_error_handler(on_error)
    app.add_handler(CommandHandler("id", my_id))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CommandHandler("admin", admin_cmd, filters.ChatType.PRIVATE))
    app.add_handler(CommandHandler("feedback", feedback_cmd, filters.ChatType.PRIVATE))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.Document.ALL & filters.ChatType.PRIVATE, on_doc))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & filters.ChatType.PRIVATE, on_text))
    if WEBHOOK_URL:
        app.run_webhook(listen="0.0.0.0", port=PORT, url_path=TOKEN, webhook_url=f"{WEBHOOK_URL}/{TOKEN}")
    else:
        app.run_polling()


if __name__ == "__main__":
    main()
