"""Shared Flask extension instances for ROSY DIARY.

Extensions are instantiated here without binding to a specific app so they
can be imported safely across blueprints and models, then initialized inside
``create_app()``.
"""

from __future__ import annotations

from flask_login import LoginManager
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect

db = SQLAlchemy()
login_manager = LoginManager()
csrf = CSRFProtect()

login_manager.login_view = "auth.login"
login_manager.login_message = "Please sign in to open your Rosy Diary."
login_manager.login_message_category = "info"
login_manager.session_protection = "basic"
