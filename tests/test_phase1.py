"""Phase 1 smoke tests for the initial ROSY DIARY Flask application."""

from __future__ import annotations

import pytest

from app import create_app


@pytest.fixture()
def app():
    """Create a Flask application configured for testing."""
    return create_app("testing")


@pytest.fixture()
def client(app):
    """Return a Flask test client."""
    return app.test_client()


def test_app_factory_testing_config(app):
    """Verify core testing configuration values are loaded correctly."""
    assert app.config["TESTING"] is True
    assert app.config["APP_NAME"] == "ROSY DIARY"
    assert app.config["APP_YEAR"] == 2027
    assert app.config["SQLALCHEMY_DATABASE_URI"] == "sqlite:///:memory:"
    assert app.config["WTF_CSRF_ENABLED"] is True
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert app.config["MAX_CONTENT_LENGTH"] == 50 * 1024 * 1024


def test_welcome_page_renders(client):
    """Verify the Phase 1 starter welcome page loads cleanly."""
    response = client.get("/")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "ROSY DIARY" in body
    assert "Every moment tells a story." in body
    assert "2027" in body


def test_health_endpoint(client):
    """Verify the /health JSON endpoint reports ok status."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.get_json()
    assert data["status"] == "ok"
    assert data["app"] == "ROSY DIARY"
    assert data["year"] == 2027
    assert data["environment"] == "testing"


def test_production_requires_secret_key(monkeypatch):
    """Ensure production mode fails fast when SECRET_KEY is missing."""
    from config import ProductionConfig

    monkeypatch.setattr(ProductionConfig, "SECRET_KEY", None)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app("production")
