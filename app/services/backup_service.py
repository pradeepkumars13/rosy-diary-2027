"""Album download, journal export, and full personal backup services."""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import datetime, timezone

from app.models import Achievement, Album, Journal, Memory, User
from app.services.storage_service import get_storage_backend


def _safe_slug(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", text.strip()).strip("_")
    return slug[:60] or "export"


def build_album_zip(album: Album) -> tuple[io.BytesIO, str]:
    """Package all photos in an album along with a text manifest into a ZIP."""
    buf = io.BytesIO()
    manifest_lines = [
        f"ROSY DIARY — Album Export: {album.title}",
        f"Description: {album.description or '(none)'}",
        f"Exported: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "Memories:",
    ]

    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        memories = album.memories.order_by(Memory.memory_date.asc()).all()
        used_names: set[str] = set()
        for mem in memories:
            manifest_lines.append(f"- [{mem.memory_date}] {mem.title}: {mem.caption or mem.description}")
            for idx, media in enumerate(mem.media_items, start=1):
                backend = get_storage_backend(media.storage_backend)
                try:
                    raw = backend.read_bytes(media.storage_key)
                except Exception:
                    continue
                ext = media.original_filename.rsplit(".", 1)[-1] if "." in media.original_filename else "bin"
                base = f"{mem.memory_date}_{_safe_slug(mem.title)}_{idx}.{ext}"
                fname = base
                counter = 2
                while fname in used_names:
                    fname = f"{mem.memory_date}_{_safe_slug(mem.title)}_{idx}_{counter}.{ext}"
                    counter += 1
                used_names.add(fname)
                zf.writestr(fname, raw)
        zf.writestr("manifest.txt", "\n".join(manifest_lines).encode("utf-8"))

    buf.seek(0)
    return buf, f"rosy_diary_album_{_safe_slug(album.title)}.zip"


def export_journals_markdown(user: User) -> tuple[io.BytesIO, str]:
    """Export all journal entries owned by ``user`` as Markdown."""
    entries = Journal.query.filter_by(user_id=user.id).order_by(Journal.entry_date.asc()).all()
    lines = [
        "# ROSY DIARY — Personal Journal Export",
        f"Author: {user.full_name} (@{user.username})",
        f"Exported: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "---",
        "",
    ]
    for entry in entries:
        label, _ = entry.mood_meta
        lines.extend(
            [
                f"## {entry.title}",
                f"**Date:** {entry.entry_date} | **Mood:** {label}"
                + (f" | **Tags:** {entry.tags}" if entry.tags else ""),
                "",
                entry.content,
                "",
                "---",
                "",
            ]
        )

    buf = io.BytesIO("\n".join(lines).encode("utf-8"))
    buf.seek(0)
    return buf, f"rosy_diary_journal_{_safe_slug(user.username)}.md"


def export_journals_json(user: User) -> tuple[io.BytesIO, str]:
    """Export all journal entries owned by ``user`` as JSON."""
    entries = Journal.query.filter_by(user_id=user.id).order_by(Journal.entry_date.asc()).all()
    payload = {
        "app": "ROSY DIARY",
        "owner": {"username": user.username, "full_name": user.full_name},
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "entries": [
            {
                "id": e.id,
                "title": e.title,
                "entry_date": e.entry_date.isoformat(),
                "mood": e.mood,
                "tags": e.tags,
                "is_favorite": e.is_favorite,
                "content": e.content,
            }
            for e in entries
        ],
    }
    buf = io.BytesIO(json.dumps(payload, indent=2).encode("utf-8"))
    buf.seek(0)
    return buf, f"rosy_diary_journal_{_safe_slug(user.username)}.json"


def build_user_backup_zip(user: User) -> tuple[io.BytesIO, str]:
    """Create a JSON + photo media backup archive for the user."""
    snapshot = {
        "app": "ROSY DIARY",
        "year": 2027,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "profile": {
            "username": user.username,
            "full_name": user.full_name,
            "email": user.email,
            "bio": user.bio,
            "theme_preference": user.theme_preference,
        },
        "albums": [
            {"id": a.id, "title": a.title, "description": a.description}
            for a in Album.query.filter_by(owner_id=user.id).all()
        ],
        "memories": [
            {
                "id": m.id,
                "title": m.title,
                "description": m.description,
                "caption": m.caption,
                "memory_date": m.memory_date.isoformat(),
                "location_name": m.location_name,
                "tags": m.tags,
                "is_favorite": m.is_favorite,
                "album_id": m.album_id,
            }
            for m in Memory.query.filter_by(owner_id=user.id, category="photo").all()
        ],
        "journals": [
            {
                "id": j.id,
                "title": j.title,
                "content": j.content,
                "mood": j.mood,
                "entry_date": j.entry_date.isoformat(),
                "tags": j.tags,
                "is_favorite": j.is_favorite,
            }
            for j in Journal.query.filter_by(user_id=user.id).all()
        ],
        "achievements": [
            {
                "id": ac.id,
                "title": ac.title,
                "category": ac.category,
                "achieved_date": ac.achieved_date.isoformat(),
                "description": ac.description,
            }
            for ac in Achievement.query.filter_by(user_id=user.id).all()
        ],
    }

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("backup.json", json.dumps(snapshot, indent=2).encode("utf-8"))
        for mem in Memory.query.filter_by(owner_id=user.id, category="photo").all():
            for media in mem.media_items:
                try:
                    raw = get_storage_backend(media.storage_backend).read_bytes(media.storage_key)
                except Exception:
                    continue
                zf.writestr(f"media/{media.storage_key}", raw)

    buf.seek(0)
    return buf, f"rosy_diary_backup_{_safe_slug(user.username)}.zip"
