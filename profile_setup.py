"""Sets the bot's public profile (name, description, commands) in Arabic on startup.

Runs from post_init. Only sets a field when it differs, to stay inside Telegram's
rate limits. Never logs the token.
"""
import json
import logging
import os
import re
from pathlib import Path

from telegram import BotCommand

log = logging.getLogger("profile")

NAME = "محاضرات جامعة تعز"
SHORT = "ملخصات محاضرات جامعة تعز بصيغة PDF، مرتبة بالكلية والتخصص والمستوى والمادة، مجانا لكل الطلاب."
DESCRIPTION = (
    "🎓 محاضرات جامعة تعز\n\n"
    "ملخصات محاضرات بصيغة PDF، مرتبة بالكلية والعام الدراسي والتخصص والمستوى والفصل والمادة.\n\n"
    "اضغط ابدأ، اختر المادة، واستلم ملف المحاضرة مباشرة.\n\n"
    "💬 لديك ملاحظة أو اقتراح؟ تجدها داخل البوت.\n\n"
    "🤝 تريد إضافة كليتك أو تخصصك والانضمام لفريق الإشراف؟ تواصل مع المعد من زر «تواصل مع المعد» داخل البوت."
)


def owner_url():
    """OWNER_LINK (env, else owner_link in config.json) as an https link ("@name", "t.me/name" or a full link)."""
    raw = (os.environ.get("OWNER_LINK") or "").strip()
    if not raw:
        try:
            cfg = json.loads((Path(__file__).resolve().parent / "config.json").read_text(encoding="utf-8"))
            raw = str(cfg.get("owner_link") or "").strip()
        except (OSError, ValueError):
            raw = ""
    if not raw:
        return ""
    if raw.startswith("@"):
        raw = "https://t.me/" + raw[1:]
    elif re.match(r"^(t\.me|telegram\.me)/", raw):
        raw = "https://" + raw
    return raw if raw.startswith("https://") else ""


def description():
    # Telegram descriptions cannot hold named links, so no link and no name line here.
    # The tappable name lives in the welcome message and the contact button.
    return DESCRIPTION


COMMANDS = [
    BotCommand("start", "القائمة الرئيسية للمحاضرات"),
    BotCommand("id", "اعرض رقمك في تليجرام"),
]


async def _safe(label, coro):
    try:
        await coro
    except Exception as exc:  # profile is cosmetic; never stop the bot for it
        log.warning("profile step failed: %s (%s)", label, type(exc).__name__)


async def post_init(app):
    bot = app.bot
    for lang in (None, "ar"):
        kw = {"language_code": lang} if lang else {}
        cur = await bot.get_my_name(**kw)
        if cur.name != NAME:
            await _safe("name", bot.set_my_name(NAME, **kw))
        cur = await bot.get_my_short_description(**kw)
        if cur.short_description != SHORT:
            await _safe("short", bot.set_my_short_description(SHORT, **kw))
        cur = await bot.get_my_description(**kw)
        if cur.description != description():
            await _safe("description", bot.set_my_description(description(), **kw))
        await _safe("commands", bot.set_my_commands(COMMANDS, **kw))
    log.info("profile set")
