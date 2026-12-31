"""Personal achievements blueprint."""

from flask import Blueprint

achievements_bp = Blueprint("achievements", __name__, url_prefix="/achievements")

from app.achievements import routes  # noqa: E402, F401
