"""Tests for AI photo analysis and automatic category/module routing."""

from __future__ import annotations

import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from app import create_app
from app.extensions import db
from app.models import Achievement, Album, Memory


def _png(color: tuple[int, int, int], size=(160, 120)) -> bytes:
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
        GEMINI_API_KEY="",
    )
    with application.app_context():
        db.drop_all()
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    c = app.test_client()
    c.post(
        "/auth/register",
        data={
            "full_name": "Rosy Tester",
            "username": "rosy_ai",
            "email": "rosy_ai@example.com",
            "password": "StrongPassword1!",
            "confirm_password": "StrongPassword1!",
        },
        follow_redirects=True,
    )
    return c


def test_analyze_preview_endpoint(client):
    res = client.post(
        "/memories/analyze",
        data={"photo": (io.BytesIO(_png((50, 145, 70))), "garden_flower.png")},
        content_type="multipart/form-data",
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["category"] == "Nature & Blooms"
    assert data["target_module"] == "photo"
    assert data["title"]
    assert data["caption"]
    assert data["source"] == "local"
    assert data["source_label"] == "Local Smart Analyzer"


def test_auto_categorize_creates_smart_album_without_manual_title(app, client):
    # Upload a blue sky/travel photo with blank title & auto-select album
    res = client.post(
        "/memories/create",
        data={
            "memory_date": "2027-05-10",
            "auto_categorize": "on",
            "photos": (io.BytesIO(_png((70, 155, 225))), "beach_trip.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert res.status_code == 200
    body = res.get_data(as_text=True)
    assert "Travel &amp; Outdoors" in body or "Travel & Outdoors" in body

    with app.app_context():
        alb = Album.query.filter_by(title="Travel & Outdoors").first()
        assert alb is not None
        mem = Memory.query.filter_by(album_id=alb.id).first()
        assert mem is not None
        assert mem.title
        assert mem.caption
        assert len(mem.media_items) == 1


def test_auto_routes_certificate_photo_to_achievements(app, client):
    res = client.post(
        "/memories/create",
        data={
            "memory_date": "2027-06-15",
            "auto_categorize": "on",
            "photos": (io.BytesIO(_png((245, 245, 245))), "graduation_certificate.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert res.status_code == 200
    body = res.get_data(as_text=True)
    assert "detected an Achievement" in body

    with app.app_context():
        ach = Achievement.query.first()
        assert ach is not None
        assert len(ach.certificates) == 1
        assert Memory.query.count() == 0


def test_manual_album_overrides_ai_routing(app, client):
    client.post("/memories/albums", data={"title": "My Custom Album"}, follow_redirects=True)
    with app.app_context():
        custom_id = Album.query.filter_by(title="My Custom Album").first().id

    res = client.post(
        "/memories/create",
        data={
            "title": "Custom Placed Cert",
            "memory_date": "2027-06-20",
            "album_id": str(custom_id),
            "auto_categorize": "on",
            "photos": (io.BytesIO(_png((245, 245, 245))), "award_photo.png"),
        },
        content_type="multipart/form-data",
        follow_redirects=True,
    )
    assert res.status_code == 200
    with app.app_context():
        mem = Memory.query.filter_by(title="Custom Placed Cert").first()
        assert mem is not None
        assert mem.album_id == custom_id
        assert Achievement.query.count() == 0


def test_gemini_vision_integration_mocked(app, client):
    app.config["GEMINI_API_KEY"] = "fake-key-for-test"
    fake_payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "category": "Celebrations",
                                    "target_module": "photo",
                                    "title": "Birthday Cake Candles",
                                    "caption": "Make a wish and smile",
                                    "description": "Warm birthday dinner surrounded by glowing candles.",
                                    "tags": ["birthday", "cake", "joy"],
                                    "confidence": 0.96,
                                    "reason": "Shows a decorated cake with lit candles.",
                                }
                            )
                        }
                    ]
                }
            }
        ]
    }
    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps(fake_payload).encode("utf-8")
    mock_resp.__enter__.return_value = mock_resp

    with patch("app.services.ai_service.urllib.request.urlopen", return_value=mock_resp):
        res = client.post(
            "/memories/create",
            data={
                "memory_date": "2027-08-18",
                "auto_categorize": "on",
                "photos": (io.BytesIO(_png((235, 190, 200))), "IMG_001.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
    assert res.status_code == 200
    body = res.get_data(as_text=True)
    assert "Birthday Cake Candles" in body
    assert "Gemini AI" in body
    with app.app_context():
        assert Album.query.filter_by(title="Celebrations").first() is not None


def test_journal_ai_writer_local_and_validation(client):
    assert client.post("/journal/ai-write", data={"notes": ""}).status_code == 400

    res = client.post(
        "/journal/ai-write",
        data={"notes": "inniku coffee kudichen, romba happy, semma fun day"},
    )
    assert res.status_code == 200
    data = res.get_json()
    assert data["title"]
    assert data["content"]
    assert data["mood"] in {"happy", "excited", "calm", "grateful", "reflective", "nostalgic", "stressed"}
    assert data["source"] == "local"


def test_journal_ai_writer_gemini_mocked(app, client):
    app.config["GEMINI_API_KEY"] = "fake-key-for-test"
    fake_payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps(
                                {
                                    "title": "Coffee, Laughter & Great News",
                                    "mood": "happy",
                                    "content": "Today felt truly bright. I shared coffee with my friend at college and had so much fun.\n\n**Best moment:** Hearing that my exam marks turned out really well!",
                                    "tags": ["college", "coffee", "friends", "exams"],
                                }
                            )
                        }
                    ]
                }
            }
        ]
    }
    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps(fake_payload).encode("utf-8")
    mock_resp.__enter__.return_value = mock_resp

    with patch("app.services.ai_service.urllib.request.urlopen", return_value=mock_resp):
        res = client.post(
            "/journal/ai-write",
            data={
                "notes": "inniku college la friend kooda coffee kudichen, semma fun, exam mark nalla vanthuchu",
                "language": "english",
            },
        )
    assert res.status_code == 200
    data = res.get_json()
    assert data["title"] == "Coffee, Laughter & Great News"
    assert data["mood"] == "happy"
    assert data["source"] == "gemini"
    assert "college" in data["tags"]
