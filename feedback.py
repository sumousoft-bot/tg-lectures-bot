"""Notes, problems and suggestions from students, forwarded to the owner.

Pure helpers (rate limit and message format) so tests run offline.
"""
import time

MIN_GAP = 60          # seconds between two notes from one user
MAX_PER_HOUR = 5
MAX_LEN = 1500        # characters per note

ASK = "اكتب ملاحظتك أو مشكلتك أو اقتراحك في رسالة واحدة وأرسلها الآن، وسأوصلها للمعد."
THANKS = "وصلت ملاحظتك للمعد. شكرا لك 🌷"
TOO_LONG = f"الرسالة طويلة. اختصرها في أقل من {MAX_LEN} حرف وأعد المحاولة."
NOT_READY = "خدمة الملاحظات غير متاحة الآن. حاول لاحقا."


def wait_seconds(history, user_id, now=None):
    """0 if the user may send now, else seconds to wait. Records nothing."""
    now = time.time() if now is None else now
    stamps = [t for t in history.get(user_id, []) if now - t < 3600]
    history[user_id] = stamps
    if stamps and now - stamps[-1] < MIN_GAP:
        return int(MIN_GAP - (now - stamps[-1])) + 1
    if len(stamps) >= MAX_PER_HOUR:
        return int(3600 - (now - stamps[0])) + 1
    return 0


def record(history, user_id, now=None):
    history.setdefault(user_id, []).append(time.time() if now is None else now)


def wait_text(seconds):
    if seconds >= 120:
        return f"أرسلت ملاحظات كثيرة. حاول بعد {seconds // 60 + 1} دقيقة."
    return f"انتظر {seconds} ثانية قبل إرسال ملاحظة جديدة."


def owner_message(user, text):
    """Plain text for the owner: who wrote it and what."""
    name = " ".join(x for x in (user.first_name, user.last_name) if x) or "-"
    uname = f"@{user.username}" if user.username else "-"
    return f"📩 ملاحظة جديدة\n👤 الاسم: {name}\n🔗 المعرف: {uname}\n🆔 الرقم: {user.id}\n\n{text}"
