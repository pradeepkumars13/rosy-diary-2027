"""Server-side owner-only authorization helpers for ROSY DIARY."""

from __future__ import annotations

from app.models import Album, Media, Memory, User


def can_view_album(user: User, album: Album) -> bool:
    return bool(user and user.is_authenticated and album.owner_id == user.id)


def can_manage_album(user: User, album: Album) -> bool:
    return can_view_album(user, album)


def can_view_memory(user: User, memory: Memory) -> bool:
    return bool(user and user.is_authenticated and memory.owner_id == user.id)


def can_edit_memory(user: User, memory: Memory) -> bool:
    return can_view_memory(user, memory)


def can_delete_memory(user: User, memory: Memory) -> bool:
    return can_view_memory(user, memory)


def can_view_media(user: User, media: Media) -> bool:
    """Only the owner may access their private photos, certificates, and avatars."""
    return bool(user and user.is_authenticated and media.owner_id == user.id)
