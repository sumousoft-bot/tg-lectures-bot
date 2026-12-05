"""Nightly backup of DATA_DIR/admin.json to a private GitHub repo (env BACKUP_TOKEN, BACKUP_REPO)."""
import base64
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com/repos/{repo}/contents/{path}"


def _call(method, url, token, body=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                          "User-Agent": "lectures-bot-backup"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def push_files(files, repo, token, message):
    """files: {repo_path: bytes}. Returns number of files written. Raises on failure."""
    n = 0
    for path, data in files.items():
        url = API.format(repo=repo, path=path)
        sha = None
        try:
            sha = _call("GET", url, token)["sha"]
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
        body = {"message": message, "content": base64.b64encode(data).decode()}
        if sha:
            body["sha"] = sha
        _call("PUT", url, token, body)
        n += 1
    return n


def collect(data_dir):
    d = Path(data_dir)
    out = {}
    for name in ("admin.json", "last_choice.json", "lectures_extra.json", "stats.json"):
        f = d / name
        if f.is_file():
            out[name] = f.read_bytes()
    return out


def run(data_dir):
    """Returns (ok, text). Never includes the token."""
    token = os.environ.get("BACKUP_TOKEN")
    repo = os.environ.get("BACKUP_REPO", "sumousoft-bot/tg-lectures-backup")
    if not token:
        return False, "BACKUP_TOKEN غير موجود"
    files = collect(data_dir)
    if not files:
        return False, "لا توجد بيانات للنسخ بعد"
    try:
        n = push_files(files, repo, token, "Backup")
    except Exception as exc:
        return False, f"فشل النسخ: {type(exc).__name__} {getattr(exc, 'code', '')}"
    return True, f"تم نسخ {n} ملف إلى المستودع الخاص"
