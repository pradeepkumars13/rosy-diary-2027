# ROSY DIARY — My 2027 Memories

> *"Every moment tells a story."*

A focused, private, Polaroid-inspired digital scrapbook built with **Python Flask**, **SQLAlchemy**, **Flask-Login**, **Pillow**, and **pytest**.

## Modules Included

- **Authentication & Profile:** Register, login, logout, PBKDF2 password hashing, profile & avatar editing, password change, CSRF protection, and full ZIP backup download.
- **Dashboard:** Responsive sidebar & mobile drawer, light/dark themes, 2027 cover badge, totals, Jan–Dec 2027 monthly chart, recent Polaroids, latest journal entry, and recent achievements.
- **Photo Memories & Albums:** Multi-photo uploads with Pillow optimization & thumbnails, Polaroid gallery with lightbox preview, favorites, search/filters, albums, and album ZIP downloads.
- **Timeline 2027:** Chronological Jan–Dec 2027 feed combining Photo Memories, Daily Journal entries, and Achievements with month & category filters.
- **Daily Journal:** Rich-text formatting toolbar (XSS-safe HTML escaping), mood tags, calendar date browsing, and Markdown/JSON export.
- **Achievements:** Milestones timeline with private PDF/image certificate uploads.

## Quick Start (Windows PowerShell)

```powershell
cd rosy_diary
.\.venv\Scripts\Activate.ps1
python run.py
```

Open `http://127.0.0.1:5000` in your browser.

## Run Tests

```powershell
pytest -v
```
