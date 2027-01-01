"""Image and certificate upload validation & processing service.

Uses Pillow to verify image integrity, fix EXIF rotation, resize oversized
photos, and generate Polaroid-friendly thumbnails.
"""

from __future__ import annotations

import io
from pathlib import Path

from flask import current_app
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import Media
from app.services.storage_service import generate_storage_key, get_storage_backend

MAX_IMAGE_SIDE = 1920
THUMB_SIZE = (640, 640)


class UploadValidationError(ValueError):
    """Raised when an uploaded file fails type, integrity, or size validation."""


def _extract_extension(filename: str) -> str:
    return Path(filename).suffix.lower().lstrip(".")


def _read_upload_bytes(file_storage: FileStorage, max_bytes: int) -> bytes:
    file_storage.stream.seek(0)
    data = file_storage.stream.read(max_bytes + 1)
    if not data:
        raise UploadValidationError("Uploaded file is empty.")
    if len(data) > max_bytes:
        mb = max_bytes // (1024 * 1024)
        raise UploadValidationError(f"File exceeds the maximum allowed size of {mb} MB.")
    return data


def _process_image_bytes(raw_bytes: bytes, ext: str) -> tuple[bytes, bytes, int, int, str, str]:
    from PIL import Image, ImageOps, UnidentifiedImageError

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img = ImageOps.exif_transpose(img)
            img.load()

            if ext == "gif":
                width, height = img.size
                thumb_img = img.convert("RGB")
                thumb_img.thumbnail(THUMB_SIZE, Image.Resampling.LANCZOS)
                thumb_buf = io.BytesIO()
                thumb_img.save(thumb_buf, format="JPEG", quality=82, optimize=True)
                return raw_bytes, thumb_buf.getvalue(), width, height, "gif", "image/gif"

            save_format = "PNG" if ext == "png" else ("WEBP" if ext == "webp" else "JPEG")
            out_ext = "png" if save_format == "PNG" else ("webp" if save_format == "WEBP" else "jpg")
            mime_type = f"image/{'jpeg' if out_ext == 'jpg' else out_ext}"

            if save_format == "JPEG" and img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            elif save_format in ("PNG", "WEBP") and img.mode not in ("RGB", "RGBA", "L"):
                img = img.convert("RGBA")

            if max(img.size) > MAX_IMAGE_SIDE:
                img.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE), Image.Resampling.LANCZOS)

            width, height = img.size
            full_buf = io.BytesIO()
            if save_format == "JPEG":
                img.save(full_buf, format="JPEG", quality=88, optimize=True)
            elif save_format == "WEBP":
                img.save(full_buf, format="WEBP", quality=86)
            else:
                img.save(full_buf, format="PNG", optimize=True)

            thumb = img.copy()
            thumb.thumbnail(THUMB_SIZE, Image.Resampling.LANCZOS)
            thumb_buf = io.BytesIO()
            if save_format == "PNG" and thumb.mode == "RGBA":
                thumb.save(thumb_buf, format="PNG", optimize=True)
            else:
                if thumb.mode != "RGB":
                    thumb = thumb.convert("RGB")
                thumb.save(thumb_buf, format="JPEG", quality=82, optimize=True)

            return full_buf.getvalue(), thumb_buf.getvalue(), width, height, out_ext, mime_type
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise UploadValidationError("Uploaded file is not a valid image.") from exc


def save_image_media(
    file_storage: FileStorage,
    *,
    owner_id: int,
    category: str = "photos",
    caption: str = "",
    memory_id: int | None = None,
    achievement_id: int | None = None,
    commit: bool = False,
) -> Media:
    if not file_storage or not file_storage.filename:
        raise UploadValidationError("Please choose an image file.")

    original_name = secure_filename(file_storage.filename) or "photo.jpg"
    ext = _extract_extension(original_name)
    allowed = current_app.config["ALLOWED_IMAGE_EXTENSIONS"]
    if ext not in allowed:
        raise UploadValidationError(
            f"Unsupported image format '.{ext}'. Allowed: {', '.join(sorted(allowed))}."
        )

    max_bytes = min(int(current_app.config["MAX_CONTENT_LENGTH"]), 15 * 1024 * 1024)
    raw = _read_upload_bytes(file_storage, max_bytes=max_bytes)
    full_bytes, thumb_bytes, width, height, out_ext, mime_type = _process_image_bytes(raw, ext)

    backend = get_storage_backend()
    storage_key = generate_storage_key(owner_id, category, out_ext)
    thumb_ext = "png" if (out_ext == "png" and thumb_bytes[:4] == b"\x89PNG") else "jpg"
    thumb_key = generate_storage_key(owner_id, f"{category}_thumbs", thumb_ext)

    backend.save_bytes(storage_key, full_bytes, content_type=mime_type)
    backend.save_bytes(thumb_key, thumb_bytes, content_type=f"image/{'jpeg' if thumb_ext == 'jpg' else thumb_ext}")

    media = Media(
        owner_id=owner_id,
        memory_id=memory_id,
        achievement_id=achievement_id,
        storage_backend=backend.name,
        storage_key=storage_key,
        thumb_storage_key=thumb_key,
        original_filename=original_name,
        mime_type=mime_type,
        media_type="image",
        caption=(caption or "")[:255],
        file_size=len(full_bytes),
        width=width,
        height=height,
    )
    db.session.add(media)
    if commit:
        db.session.commit()
    return media


def save_certificate_media(
    file_storage: FileStorage,
    *,
    owner_id: int,
    achievement_id: int,
    caption: str = "",
    commit: bool = False,
) -> Media:
    if not file_storage or not file_storage.filename:
        raise UploadValidationError("Please choose a certificate file.")

    original_name = secure_filename(file_storage.filename) or "certificate.pdf"
    ext = _extract_extension(original_name)
    allowed = current_app.config["ALLOWED_DOC_EXTENSIONS"]
    if ext not in allowed:
        raise UploadValidationError(
            f"Unsupported certificate format '.{ext}'. Allowed: {', '.join(sorted(allowed))}."
        )

    if ext in current_app.config["ALLOWED_IMAGE_EXTENSIONS"]:
        return save_image_media(
            file_storage,
            owner_id=owner_id,
            category="certificates",
            caption=caption,
            achievement_id=achievement_id,
            commit=commit,
        )

    max_bytes = min(int(current_app.config["MAX_CONTENT_LENGTH"]), 15 * 1024 * 1024)
    raw = _read_upload_bytes(file_storage, max_bytes=max_bytes)

    if ext == "pdf" and not raw.startswith(b"%PDF"):
        raise UploadValidationError("Uploaded file is not a valid PDF document.")

    backend = get_storage_backend()
    storage_key = generate_storage_key(owner_id, "certificates", "pdf")
    backend.save_bytes(storage_key, raw, content_type="application/pdf")

    media = Media(
        owner_id=owner_id,
        achievement_id=achievement_id,
        storage_backend=backend.name,
        storage_key=storage_key,
        original_filename=original_name,
        mime_type="application/pdf",
        media_type="document",
        caption=(caption or "")[:255],
        file_size=len(raw),
    )
    db.session.add(media)
    if commit:
        db.session.commit()
    return media


def delete_media_files(media: Media) -> None:
    backend = get_storage_backend(media.storage_backend)
    backend.delete(media.storage_key)
    if media.thumb_storage_key:
        backend.delete(media.thumb_storage_key)
