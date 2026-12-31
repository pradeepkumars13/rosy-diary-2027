"""Photo memories, albums, timeline, calendar, and wrapped blueprint."""

from flask import Blueprint

memories_bp = Blueprint("memories", __name__, url_prefix="/memories")

from app.memories import routes  # noqa: E402, F401
