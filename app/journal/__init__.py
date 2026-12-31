"""Daily journal and Future Me letters blueprint."""

from flask import Blueprint

journal_bp = Blueprint("journal", __name__, url_prefix="/journal")

from app.journal import routes  # noqa: E402, F401
