"""SQLAlchemy relational models for ROSY DIARY.

Focused on core modules: Users, Albums, Photo Memories, Media, Daily Journal,
and Personal Achievements. All records are private to their owner.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


def utcnow() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class TimestampMixin:
    """Reusable created_at / updated_at columns."""

    created_at = db.Column(db.DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )


class User(UserMixin, TimestampMixin, db.Model):
    """Registered user account."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(180), unique=True, nullable=False, index=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(120), nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    bio = db.Column(db.Text, default="", nullable=False)
    avatar_media_id = db.Column(
        db.Integer,
        db.ForeignKey("media.id", ondelete="SET NULL", use_alter=True, name="fk_users_avatar_media"),
        nullable=True,
    )
    theme_preference = db.Column(db.String(16), default="light", nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)

    albums = db.relationship("Album", back_populates="owner", cascade="all, delete-orphan", lazy="dynamic")
    memories = db.relationship(
        "Memory",
        foreign_keys="Memory.owner_id",
        back_populates="owner",
        cascade="all, delete-orphan",
        lazy="dynamic",
    )
    journals = db.relationship("Journal", back_populates="user", cascade="all, delete-orphan", lazy="dynamic")
    achievements = db.relationship("Achievement", back_populates="user", cascade="all, delete-orphan", lazy="dynamic")

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password, method="pbkdf2:sha256", salt_length=16)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def __repr__(self) -> str:
        return f"<User {self.username}>"


class Album(TimestampMixin, db.Model):
    """Private photo album belonging to a user."""

    __tablename__ = "albums"

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(140), nullable=False)
    description = db.Column(db.Text, default="", nullable=False)
    album_type = db.Column(db.String(20), default="photo", nullable=False)
    cover_color = db.Column(db.String(20), default="#E6C5CB", nullable=False)
    is_private = db.Column(db.Boolean, default=True, nullable=False)

    owner = db.relationship("User", back_populates="albums")
    memories = db.relationship("Memory", back_populates="album", lazy="dynamic")

    def __repr__(self) -> str:
        return f"<Album {self.title}>"


class Memory(TimestampMixin, db.Model):
    """Photo memory entry."""

    __tablename__ = "memories"

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    album_id = db.Column(db.Integer, db.ForeignKey("albums.id", ondelete="SET NULL"), nullable=True, index=True)

    title = db.Column(db.String(180), nullable=False)
    description = db.Column(db.Text, default="", nullable=False)
    caption = db.Column(db.String(255), default="", nullable=False)
    category = db.Column(db.String(32), default="photo", nullable=False, index=True)
    memory_date = db.Column(db.Date, default=date.today, nullable=False, index=True)
    location_name = db.Column(db.String(180), default="", nullable=False)
    tags = db.Column(db.String(255), default="", nullable=False)
    is_favorite = db.Column(db.Boolean, default=False, nullable=False, index=True)
    is_private = db.Column(db.Boolean, default=True, nullable=False)
    rotation_deg = db.Column(db.Float, default=0.0, nullable=False)

    owner = db.relationship("User", foreign_keys=[owner_id], back_populates="memories")
    created_by = db.relationship("User", foreign_keys=[created_by_id])
    album = db.relationship("Album", back_populates="memories")
    media_items = db.relationship("Media", back_populates="memory", cascade="all, delete-orphan", order_by="Media.id")

    @property
    def primary_media(self) -> Media | None:
        return self.media_items[0] if self.media_items else None

    @property
    def tag_list(self) -> list[str]:
        return [t.strip() for t in self.tags.split(",") if t.strip()]

    def __repr__(self) -> str:
        return f"<Memory {self.title}>"


class Media(TimestampMixin, db.Model):
    """Metadata for privately stored photos, certificates, and avatars."""

    __tablename__ = "media"

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    memory_id = db.Column(db.Integer, db.ForeignKey("memories.id", ondelete="CASCADE"), nullable=True, index=True)
    achievement_id = db.Column(db.Integer, db.ForeignKey("achievements.id", ondelete="CASCADE"), nullable=True, index=True)

    storage_backend = db.Column(db.String(20), default="local", nullable=False)
    storage_key = db.Column(db.String(500), nullable=False, unique=True)
    thumb_storage_key = db.Column(db.String(500), nullable=True)
    original_filename = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(100), nullable=False)
    media_type = db.Column(db.String(20), nullable=False, default="image")  # image | document
    caption = db.Column(db.String(255), default="", nullable=False)
    file_size = db.Column(db.Integer, default=0, nullable=False)
    width = db.Column(db.Integer, nullable=True)
    height = db.Column(db.Integer, nullable=True)

    memory = db.relationship("Memory", back_populates="media_items")
    achievement = db.relationship("Achievement", back_populates="certificates")

    def __repr__(self) -> str:
        return f"<Media {self.id} {self.media_type}>"


class Journal(TimestampMixin, db.Model):
    """Daily journal entry with mood and rich formatted notes."""

    __tablename__ = "journals"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(180), nullable=False)
    content = db.Column(db.Text, nullable=False)
    mood = db.Column(db.String(32), default="happy", nullable=False)
    entry_date = db.Column(db.Date, default=date.today, nullable=False, index=True)
    is_favorite = db.Column(db.Boolean, default=False, nullable=False)
    tags = db.Column(db.String(255), default="", nullable=False)
    is_private = db.Column(db.Boolean, default=True, nullable=False)

    user = db.relationship("User", back_populates="journals")

    MOOD_OPTIONS = [
        ("happy", "Happy", "bi-emoji-smile"),
        ("grateful", "Grateful", "bi-heart"),
        ("calm", "Calm", "bi-cloud-sun"),
        ("excited", "Excited", "bi-stars"),
        ("reflective", "Reflective", "bi-moon-stars"),
        ("nostalgic", "Nostalgic", "bi-hourglass-split"),
        ("stressed", "Stressed", "bi-wind"),
    ]

    @property
    def mood_meta(self) -> tuple[str, str]:
        for code, label, icon in self.MOOD_OPTIONS:
            if code == self.mood:
                return label, icon
        return ("Reflective", "bi-journal-text")

    def __repr__(self) -> str:
        return f"<Journal {self.entry_date} {self.title}>"


class Achievement(TimestampMixin, db.Model):
    """Personal milestone or achievement with optional certificates."""

    __tablename__ = "achievements"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(180), nullable=False)
    category = db.Column(db.String(60), default="Personal", nullable=False)
    achieved_date = db.Column(db.Date, default=date.today, nullable=False, index=True)
    description = db.Column(db.Text, default="", nullable=False)
    is_favorite = db.Column(db.Boolean, default=False, nullable=False)

    user = db.relationship("User", back_populates="achievements")
    certificates = db.relationship("Media", back_populates="achievement", cascade="all, delete-orphan", order_by="Media.id")

    def __repr__(self) -> str:
        return f"<Achievement {self.title}>"
