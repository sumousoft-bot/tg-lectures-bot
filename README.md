# Taiz University lectures bot (Telegram)

Students pick college, year, specialization, level, semester, subject and get the lecture PDF.

## Files
- `bot.py` handlers, `menu.py` menu logic, `catalog.json` base content, `config.json` texts.
- `profile_setup.py` sets the bot name, short and long description on start.
- `feedback.py` notes/problems/suggestions forwarded to the owner (cooldown 60 s, 5 per hour).
- `admin.py`, `admin_store.py` owner panel (`/admin`), supervisors, invites, audit log, settings.
- `sup.py`, `lectures_store.py` lecture upload and management by supervisors, stored as Telegram file_ids.
- `backup.py` nightly copy of the data files to a private repo.
- `add_lecture.py` adds a lecture to the base catalog from a PDF on a PC.
- `add_set.py` adds a whole subject (lectures, summaries, extras) from a folder of PDFs and creates any missing college/year/specialization/level/semester. `check_catalog.py` checks the catalog is tidy.
- `test_bot.py` offline tests: `python3 test_bot.py`.

## Environment (set in the host, never in code)
- `BOT_TOKEN` required.
- `ADMIN_ID` the owner's Telegram user id.
- `DATA_DIR` persistent folder (a volume), holds `admin.json`, `lectures_extra.json`, `last_choice.json`.
- `BACKUP_TOKEN`, `BACKUP_REPO` for the nightly backup (token limited to the private backup repo).
- `OWNER_LINK` optional, overrides the owner link in `config.json`.

Supervisor ids and secrets are never stored in this repository.
