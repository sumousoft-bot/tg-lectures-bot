"""Telegram lectures bot: Taiz University, Faculty of Applied Sciences.

Menu flow: specialization > level > semester > subject > lecture. Levels with a
single option are skipped, so right now a student goes /start > subject > lecture.
Content is described in catalog.json (see menu.py). The college is in config.json.

Run on a PC (polling):   python bot.py
Needs BOT_TOKEN in the environment (never in code, never in chat).
Optional env: ADMIN_ID (owner's Telegram user id), OWNER_LINK (owner's Telegram link).
"""
import json
import logging
import os
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

import menu
from profile_setup import post_init, owner_url

BASE = Path(__file__).resolve().parent
CATALOG = BASE / "catalog.json"
CONFIG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))

TOKEN = os.environ.get("BOT_TOKEN", "")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "").rstrip("/")
PORT = int(os.environ.get("PORT", "10000"))

TITLES = {0: "اختر التخصص:", 1: "اختر المستوى:", 2: "اختر الفصل الدراسي:"}

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


def catalog():
    return menu.load(CATALOG)  # read per request: small file, always current


def owner_id():
    """Owner's Telegram user id from the environment. 0 means nobody is owner."""
    try:
        return int(os.environ.get("ADMIN_ID") or CONFIG.get("admin_id") or 0)
    except ValueError:
        return 0


def is_owner(update):
    uid = owner_id()
    return bool(uid) and update.effective_user is not None and update.effective_user.id == uid


def keyboard(view, home):
    rows = [[InlineKeyboardButton(label, callback_data=menu.encode(path))] for label, path in view["entries"]]
    nav = []
    if view["back"] is not None:
        nav.append(InlineKeyboardButton("🔙 رجوع", callback_data=menu.encode(view["back"])))
    if view["path"] != home:
        nav.append(InlineKeyboardButton("🏠 الرئيسية", callback_data=menu.encode([])))
    if nav:
        rows.append(nav)
    url = owner_url()
    if url:
        rows.append([InlineKeyboardButton("👤 تواصل مع المُعِدّ", url=url)])
    return InlineKeyboardMarkup(rows)


def view_text(view):
    if view["kind"] == "empty":
        return "لا يوجد محتوى هنا بعد. جرب لاحقا."
    if view["kind"] == "lectures":
        return "اختر المحاضرة ويصلك ملفها PDF:"
    if view["kind"] == "subjects":
        return "اختر المادة:"
    return TITLES.get(len(view["path"]), "اختر:")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    cat = catalog()
    view = menu.build_view(cat, [])
    text = CONFIG["welcome"]
    if view["kind"] != "empty":
        text += "\n\n" + view_text(view)
    await update.message.reply_text(text, reply_markup=keyboard(view, home=view["path"]))


async def my_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"رقمك في تليجرام: {update.effective_user.id}")


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_owner(update):
        return  # owner only, silent for everyone else
    lines = [f"{s['spec']}: {s['levels']} مستوى، {s['subjects']} مادة، {s['files']} ملف"
             for s in menu.stats(catalog())]
    await update.message.reply_text("\n".join(lines) if lines else "لا يوجد محتوى بعد.")


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    path = menu.decode(query.data or "")
    if path is None:
        return
    cat = catalog()
    if len(path) == 5:
        found = menu.resolve_lecture(cat, path)
        pdf = (BASE / found[1]["file"]) if found else None
        if not found or not pdf.is_file():
            await query.edit_message_text("الملف غير موجود. حدث القائمة بـ /start")
            return
        subject, lec = found
        with pdf.open("rb") as fh:
            await query.message.reply_document(
                document=fh, filename=menu.lecture_filename(lec), caption=menu.lecture_caption(subject, lec))
        return
    view = menu.build_view(cat, path)
    home = menu.build_view(cat, [])["path"]
    await query.edit_message_text(view_text(view), reply_markup=keyboard(view, home=home))


def main():
    if not TOKEN:
        raise SystemExit("BOT_TOKEN is not set. Put it in the environment or a hosting secret, never in code.")
    app = Application.builder().token(TOKEN).post_init(post_init).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("id", my_id))
    app.add_handler(CommandHandler("stats", stats_cmd))
    app.add_handler(CallbackQueryHandler(on_button))
    if WEBHOOK_URL:
        app.run_webhook(listen="0.0.0.0", port=PORT, url_path=TOKEN, webhook_url=f"{WEBHOOK_URL}/{TOKEN}")
    else:
        app.run_polling()


if __name__ == "__main__":
    main()
