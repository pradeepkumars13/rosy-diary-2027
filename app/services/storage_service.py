"""Private media storage service supporting Local disk, Vercel Blob, and Supabase.

All files remain private and are never exposed via public unauthenticated URLs.
Access is always mediated by Flask routes that verify authentication and
authorization via ``access_service``.
"""

from __future__ import annotations

import mimetypes
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from flask import current_app


def _safe_local_path(storage_key: str) -> Path:
    """Resolve a storage key inside UPLOAD_FOLDER and prevent path traversal."""
    root = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    candidate = (root / storage_key).resolve()
    if root != candidate and root not in candidate.parents:
        raise ValueError("Invalid storage path.")
    return candidate


def generate_storage_key(owner_id: int, category: str, extension: str) -> str:
    """Generate an unpredictable, collision-free private storage key."""
    safe_ext = extension.lower().lstrip(".")
    safe_category = "".join(ch for ch in category.lower() if ch.isalnum() or ch in {"_", "-"}) or "misc"
    return f"user_{owner_id}/{safe_category}/{uuid.uuid4().hex}.{safe_ext}"


class LocalPrivateStorage:
    """Store private files inside the local UPLOAD_FOLDER directory."""

    name = "local"

    def save_bytes(self, storage_key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        target = _safe_local_path(storage_key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def read_bytes(self, storage_key: str) -> bytes:
        target = _safe_local_path(storage_key)
        if not target.is_file():
            raise FileNotFoundError(f"Stored file not found: {storage_key}")
        return target.read_bytes()

    def get_local_path(self, storage_key: str) -> Path:
        target = _safe_local_path(storage_key)
        if not target.is_file():
            raise FileNotFoundError(f"Stored file not found: {storage_key}")
        return target

    def delete(self, storage_key: str) -> None:
        if not storage_key:
            return
        try:
            target = _safe_local_path(storage_key)
            if target.is_file():
                target.unlink()
        except (ValueError, OSError):
            pass


class VercelBlobPrivateStorage:
    """Store and fetch private objects in Vercel Blob using ``vercel-blob``."""

    name = "vercel_blob"

    def save_bytes(self, storage_key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        from vercel.blob.sync import put_blob

        put_blob(
            pathname=storage_key,
            body=data,
            access="private",
            content_type=content_type,
            allow_overwrite=True,
            add_random_suffix=False,
        )

    def read_bytes(self, storage_key: str) -> bytes:
        from vercel.blob.sync import BlobNotFoundError, get_blob

        try:
            result = get_blob(storage_key, access="private")
            return result.body
        except BlobNotFoundError as exc:
            raise FileNotFoundError(f"Blob not found: {storage_key}") from exc

    def get_local_path(self, storage_key: str) -> Path | None:
        return None

    def delete(self, storage_key: str) -> None:
        if not storage_key:
            return
        from vercel.blob.sync import BlobError, delete_blob

        try:
            delete_blob(storage_key)
        except BlobError:
            pass


class SupabasePrivateStorage:
    """Store and fetch private objects from a Supabase Storage bucket via REST API."""

    name = "supabase"

    def __init__(self, url: str, key: str, bucket: str) -> None:
        self.base_url = url.rstrip("/")
        self.key = key
        self.bucket = bucket

    def _object_url(self, storage_key: str) -> str:
        encoded_key = urllib.parse.quote(storage_key, safe="/")
        return f"{self.base_url}/storage/v1/object/{self.bucket}/{encoded_key}"

    def _headers(self, content_type: str | None = None) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.key}",
            "apikey": self.key,
        }
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def save_bytes(self, storage_key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        req = urllib.request.Request(
            self._object_url(storage_key),
            data=data,
            headers={**self._headers(content_type), "x-upsert": "true"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            if resp.status not in (200, 201):
                raise RuntimeError(f"Supabase upload failed with status {resp.status}.")

    def read_bytes(self, storage_key: str) -> bytes:
        req = urllib.request.Request(
            self._object_url(storage_key),
            headers=self._headers(),
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read()

    def get_local_path(self, storage_key: str) -> Path | None:
        return None

    def delete(self, storage_key: str) -> None:
        if not storage_key:
            return
        req = urllib.request.Request(
            self._object_url(storage_key),
            headers=self._headers(),
            method="DELETE",
        )
        try:
            with urllib.request.urlopen(req, timeout=15):
                pass
        except urllib.error.URLError:
            pass


def _has_vercel_blob_env() -> bool:
    return bool(os.getenv("BLOB_READ_WRITE_TOKEN") or os.getenv("BLOB_STORE_ID"))


def get_storage_backend(backend_name: str | None = None):
    """Return the active storage backend instance."""
    name = (backend_name or current_app.config.get("STORAGE_BACKEND", "local")).strip().lower()

    if name == "vercel_blob":
        return VercelBlobPrivateStorage()

    if name == "supabase":
        url = current_app.config.get("SUPABASE_URL", "")
        key = current_app.config.get("SUPABASE_KEY", "")
        bucket = current_app.config.get("SUPABASE_BUCKET", "rosy-diary-private")
        if url and key:
            return SupabasePrivateStorage(url=url, key=key, bucket=bucket)

    # Auto-activate Vercel Blob private storage when running on Vercel with a connected store
    if name == "local" and os.getenv("VERCEL") and _has_vercel_blob_env():
        return VercelBlobPrivateStorage()

    return LocalPrivateStorage()


def guess_mime_type(filename: str, fallback: str = "application/octet-stream") -> str:
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or fallback
