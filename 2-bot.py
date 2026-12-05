"""Telegram lectures bot: Taiz University, Faculty of Applied Sciences.

Menu flow: specialization > academic year > level > subject > lecture PDF.
Levels with a single option are skipped automatically, so right now a student
goes /start > subject > lecture. The college is fixed in config.json.

Run on a PC (polling):      python bot.py
Run on Render (webhook):    set WEBHOOK_URL and PORT, python bot.py
Both need BOT_TOKEN in the environment (never in code, never in chat).
"""
import json
import logging
import os
from pathlib import Path

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

import menu
from profile_setup import post_init

BASE = Path(__file__).resolve().parent
CONTENT = BASE / "content"
CONFIG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))

TOKEN = os.environ.get("BOT_TOKEN", "")
WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "").rstrip("/")
PORT = int(os.environ.get("PORT", "10000"))

TITLES = {0: "اختر التخصص:", 1: "اختر السنة الدراسية:", 2: "اختر المستوى:", 3: "اختر المادة:"}

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)


def home_path():
    return menu.build_view(CONTENT, [])["path"]

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)


def keyboard(view, show_home):
    rows = [[InlineKeyboardButton(label, callback_data=menu.encode(path))] for label, path in view["entries"]]
    nav = []
    if view["back"] is not None:
        nav.append(InlineKeyboardButton("🔙 رجوع", callback_data=menu.encode(view["back"])))
    if show_home:
        nav.append(InlineKeyboardButton("🏠 الرئيسية", callback_data=menu.encode([])))
    if nav:
        rows.append(nav)
    return InlineKeyboardMarkup(rows)


def view_text(view):
    if view["kind"] == "empty":
        return "لا يوجد محتوى هنا بعد. جرب لاحقا."
    if view["kind"] == "files":
        return "اختر المحاضرة ويصلك ملفها PDF:"
    return TITLES.get(len(view["path"]), "اختر:")


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    view = menu.build_view(CONTENT, [])
    text = CONFIG["welcome"]
    if view["kind"] != "empty":
        text += "\n\n" + view_text(view)
    await update.message.reply_text(text, reply_markup=keyboard(view, show_home=False))


async def my_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"رقمك في تليجرام: {update.effective_user.id}")


async def stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    admin_id = int(os.environ.get("ADMIN_ID") or CONFIG.get("admin_id") or 0)
    if not admin_id or update.effective_user.id != admin_id:
        return
    lines = []
    for s in menu.stats(CONTENT):
        lines.append(
            f"{s['spec']}: {s['years']} سنة، {s['levels']} مستوى، "
            f"{s['subjects']} مادة، {s['files']} ملف"
        )
    await update.message.reply_text("\n".join(lines) if lines else "لا يوجد محتوى بعد.")


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    path = menu.decode(query.data or "")
    if path is None:
        return
    if len(path) == 5:
        pdf = menu.resolve_file(CONTENT, path)
        if pdf is None:
            await query.edit_message_text("الملف غير موجود. حدث القائمة بـ /start")
            return
        await query.message.reply_document(document=pdf.open("rb"), filename=menu.clean_filename(pdf.name))
        return
    view = menu.build_view(CONTENT, path)
    await query.edit_message_text(view_text(view), reply_markup=keyboard(view, show_home=view["path"] != home_path()))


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
