"""Focused test suite verifying ROSY DIARY core modules:
- Authentication & Profile
- Dashboard
- Photo Memories & Albums
- Timeline 2027
- Daily Journal
- Achievements
- Confirmation that removed modules return 404
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from app import create_app
from app.extensions import db
from app.models import Album, Memory, User


def _make_png_bytes(color=(230, 197, 203), size=(120, 90)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color=color).save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


@pytest.fixture()
def app(tmp_path: Path):
    application = create_app("testing")
    application.config.update(
        WTF_CSRF_ENABLED=False,
        UPLOAD_FOLDER=str(tmp_path / "uploads"),
    )
    with application.app_context():
        db.drop_all()
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def _register(client, name: str, username: str, email: str, password: str = "RosySecret123!"):
    return client.post(
        "/auth/register",
        data={
            "full_name": name,
            "username": username,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
        follow_redirects=True,
    )


def _login(client, identifier: str, password: str = "RosySecret123!"):
    return client.post(
        "/auth/login",
        data={"identifier": identifier, "password": password},
        follow_redirects=True,
    )


def _logout(client):
    return client.post("/auth/logout", follow_redirects=True)


def test_auth_dashboard_and_password_hashing(app, client):
    res = _register(client, "Rosy Reader", "rosy", "rosy@example.com")
    assert res.status_code == 200
    body = res.get_data(as_text=True)
    assert "Welcome back, Rosy" in body
    assert "Photo Memories" in body
    assert "Timeline" in body
    assert "Daily Journal" in body
    assert "Achievements" in body
    # Removed items must not appear in sidebar
    assert "Travel Diary" not in body
    assert "Friends &amp; Family" not in body
    assert "Video Memories" not in body
    assert "Future Letters" not in body
    assert "2027 Wrapped" not in body

    with app.app_context():
        user = User.query.filter_by(email="rosy@example.com").first()
        assert user is not None
        assert user.password_hash != "RosySecret123!"
        assert user.check_password("RosySecret123!") is True

    _logout(client)
    res_protected = client.get("/dashboard", follow_redirects=False)
    assert res_protected.status_code == 302
    assert "/auth/login" in res_protected.headers["Location"]


def test_photo_memories_albums_timeline_and_privacy(app, client):
    _register(client, "Alice", "alice", "alice@example.com")

    res_alb = client.post(
        "/memories/albums",
        data={"title": "Spring 2027", "description": "Blossoms", "cover_color": "#E6C5CB"},
        follow_redirects=True,
    )
    assert res_alb.status_code == 200
    with app.app_context():
        album_id = Album.query.filter_by(title="Spring 2027").first().id

    res_mem = client.post(
        "/memories/create",
        data={
            "title": "Cherry Blossom Picnic",
            "caption": "Soft pink afternoon",
            "description": "Unforgettable day in the park.",
            "memory_date": "2027-04-12",
            "location_name": "Botanical Garden",
            "tags": "spring, picnic",
            "album_id": str(album_id),
            "is_favorite": "on",
            "photos": [
                (io.BytesIO(_make_png_bytes()), "pic1.png"),
                (io.BytesIO(_make_png_bytes((200, 150, 160))), "pic2.png"),
            ],
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert res_mem.status_code == 200
    assert "Cherry Blossom Picnic" in res_mem.get_data(as_text=True)

    with app.app_context():
        mem = Memory.query.filter_by(title="Cherry Blossom Picnic").first()
        assert len(mem.media_items) == 2
        mem_id = mem.id
        media_id = mem.media_items[0].id

    assert client.get(f"/media/{media_id}").status_code == 200
    assert client.get(f"/media/{media_id}?variant=thumb").status_code == 200

    # Invalid image rejected
    res_bad = client.post(
        "/memories/create",
        data={
            "title": "Bad Upload",
            "memory_date": "2027-04-13",
            "photos": (io.BytesIO(b"not-a-real-image"), "fake.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "not a valid image" in res_bad.get_data(as_text=True)

    # Timeline 2027, 2026 & All Years + album ZIP download
    assert "Cherry Blossom Picnic" in client.get("/memories/timeline?year=2027&month=4").get_data(as_text=True)
    assert "Cherry Blossom Picnic" in client.get("/memories/timeline?year=all").get_data(as_text=True)
    assert "Cherry Blossom Picnic" not in client.get("/memories/timeline?year=2026").get_data(as_text=True)
    res_zip = client.get(f"/memories/albums/{album_id}/download")
    assert res_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(res_zip.data)) as zf:
        assert "manifest.txt" in zf.namelist()
        assert len(zf.namelist()) == 3

    # Strict privacy: another user cannot view Alice's memory, album, or media, or delete a photo
    _logout(client)
    _register(client, "Bob", "bob", "bob@example.com")
    assert client.get(f"/memories/{mem_id}").status_code == 403
    assert client.get(f"/memories/albums/{album_id}").status_code == 403
    assert client.get(f"/media/{media_id}").status_code == 403
    assert client.post(f"/memories/{mem_id}/media/{media_id}/delete").status_code == 403

    # Owner can delete a single photo without deleting the entire memory
    _logout(client)
    _login(client, "alice@example.com")
    res_del_one = client.post(f"/memories/{mem_id}/media/{media_id}/delete", follow_redirects=True)
    assert res_del_one.status_code == 200
    with app.app_context():
        remaining = db.session.get(Memory, mem_id)
        assert remaining is not None
        assert len(remaining.media_items) == 1


def test_journal_xss_safety_and_export(app, client):
    _register(client, "Bella", "bella", "bella@example.com")

    res = client.post(
        "/journal/create",
        data={
            "title": "Quiet Sunday",
            "entry_date": "2027-02-14",
            "mood": "grateful",
            "content": "**Warm tea** and <script>alert(1)</script> peace.",
            "tags": "cozy",
        },
        follow_redirects=True,
    )
    html_body = res.get_data(as_text=True)
    assert "<strong>Warm tea</strong>" in html_body
    assert "<script>alert(1)</script>" not in html_body
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html_body

    assert b"Quiet Sunday" in client.get("/journal/export/md").data
    assert b"Quiet Sunday" in client.get("/journal/export/json").data

    # Journal entry also appears in Timeline 2027 and has quick Delete/Edit on list page
    assert "Quiet Sunday" in client.get("/memories/timeline?year=2027&category=journal").get_data(as_text=True)
    list_html = client.get("/journal/").get_data(as_text=True)
    assert "/delete" in list_html
    assert "/edit" in list_html

    # Delete entry from list route
    with app.app_context():
        from app.models import Journal
        entry_id = Journal.query.filter_by(title="Quiet Sunday").first().id
    res_del = client.post(f"/journal/{entry_id}/delete", follow_redirects=True)
    assert res_del.status_code == 200
    assert "Quiet Sunday" not in client.get("/journal/").get_data(as_text=True)


def test_achievements_certificate_and_backup(app, client):
    _register(client, "Clara", "clara", "clara@example.com")

    pdf_bytes = b"%PDF-1.4\n% Rosy Diary Test Certificate\n"
    res_ach = client.post(
        "/achievements/",
        data={
            "title": "Graduated Honors",
            "category": "Academic",
            "achieved_date": "2027-06-10",
            "description": "Years of dedication.",
            "certificate": (io.BytesIO(pdf_bytes), "degree.pdf"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert "Graduated Honors" in res_ach.get_data(as_text=True)
    assert "degree.pdf" in res_ach.get_data(as_text=True)

    # Achievement appears in Timeline 2027
    assert "Graduated Honors" in client.get("/memories/timeline?year=2027&category=achievement").get_data(as_text=True)

    # Full backup ZIP contains backup.json
    res_backup = client.get("/auth/backup/download")
    assert res_backup.status_code == 200
    with zipfile.ZipFile(io.BytesIO(res_backup.data)) as zf:
        assert "backup.json" in zf.namelist()


def test_removed_modules_return_404(app, client):
    _register(client, "Dana", "dana", "dana@example.com")
    for path in [
        "/travel/",
        "/people/",
        "/videos/",
        "/sharing/",
        "/journal/letters",
        "/memories/calendar",
        "/memories/on-this-day",
        "/memories/monthly",
        "/memories/search",
        "/memories/wrapped",
    ]:
        assert client.get(path).status_code == 404, f"Expected 404 for removed route: {path}"


def test_csrf_protection_enabled_in_default_config():
    dev_app = create_app("development")
    assert dev_app.config["WTF_CSRF_ENABLED"] is True
    assert dev_app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert dev_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
