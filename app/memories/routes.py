"""Routes for photo memories, albums, and the 2027 chronological timeline."""

from __future__ import annotations

import calendar
import random
from datetime import date

from flask import abort, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy import extract, func, or_
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.memories import memories_bp
from app.models import Achievement, Album, Journal, Media, Memory
from app.services.access_service import (
    can_delete_memory,
    can_edit_memory,
    can_manage_album,
    can_view_album,
    can_view_memory,
)
from app.services.ai_service import (
    CATEGORY_META,
    PhotoAnalysis,
    analyze_photo_memory,
    is_gemini_configured,
)
from app.services.backup_service import build_album_zip
from app.services.image_service import UploadValidationError, delete_media_files, save_certificate_media, save_image_media


def _parse_date(raw: str | None, fallback: date | None = None) -> date:
    if raw:
        try:
            return date.fromisoformat(raw.strip())
        except ValueError:
            pass
    return fallback or date.today()


@memories_bp.route("/")
@login_required
def index():
    q = (request.args.get("q") or "").strip()
    album_id = request.args.get("album_id", type=int)
    month = request.args.get("month", type=int)
    fav_only = request.args.get("favorites") == "1"

    query = Memory.query.filter_by(owner_id=current_user.id, category="photo")
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                Memory.title.ilike(like),
                Memory.caption.ilike(like),
                Memory.description.ilike(like),
                Memory.tags.ilike(like),
                Memory.location_name.ilike(like),
            )
        )
    if album_id:
        query = query.filter(Memory.album_id == album_id)
    if month and 1 <= month <= 12:
        query = query.filter(extract("month", Memory.memory_date) == month)
    if fav_only:
        query = query.filter(Memory.is_favorite.is_(True))

    memories = query.options(selectinload(Memory.media_items)).order_by(Memory.memory_date.desc(), Memory.created_at.desc()).all()
    albums = Album.query.filter_by(owner_id=current_user.id).order_by(Album.title.asc()).all()
    months = [(m, calendar.month_name[m]) for m in range(1, 13)]

    return render_template(
        "memories/index.html",
        memories=memories,
        albums=albums,
        months=months,
        filters={"q": q, "album_id": album_id, "month": month, "favorites": fav_only},
    )


def _get_or_create_ai_album(owner_id: int, category_name: str) -> Album:
    """Find an existing album matching the AI category, or create a private one."""
    existing = Album.query.filter(
        Album.owner_id == owner_id,
        func.lower(Album.title) == category_name.lower(),
    ).first()
    if existing:
        return existing

    meta = CATEGORY_META.get(category_name, {})
    album = Album(
        owner_id=owner_id,
        title=category_name[:140],
        description=meta.get("description", "Auto-organized by Rosy Diary AI."),
        album_type="photo",
        cover_color=meta.get("color", "#E6C5CB"),
        is_private=True,
    )
    db.session.add(album)
    db.session.flush()
    return album


@memories_bp.route("/analyze", methods=["POST"])
@login_required
def analyze_preview():
    """Analyze an uploaded photo and return AI category/title/caption suggestions as JSON."""
    photo = request.files.get("photo")
    if not photo or not photo.filename:
        return jsonify({"error": "Please select a photo first."}), 400

    hint_title = (request.form.get("title") or "").strip()
    max_preview_bytes = 15 * 1024 * 1024
    raw = photo.stream.read(max_preview_bytes + 1)
    if not raw:
        return jsonify({"error": "Selected file is empty."}), 400
    if len(raw) > max_preview_bytes:
        return jsonify({"error": "Image is too large for preview analysis (max 15 MB)."}), 400

    analysis = analyze_photo_memory(raw, filename=photo.filename, hint_title=hint_title)
    return jsonify(analysis.to_dict())


@memories_bp.route("/create", methods=["GET", "POST"])
@login_required
def create():
    albums = Album.query.filter_by(owner_id=current_user.id).order_by(Album.title.asc()).all()
    gemini_active = is_gemini_configured()
    auto_default = bool(current_app.config.get("AI_AUTO_CATEGORIZE", True))

    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        caption = (request.form.get("caption") or "").strip()
        description = (request.form.get("description") or "").strip()
        tags = (request.form.get("tags") or "").strip()
        memory_date = _parse_date(request.form.get("memory_date"))
        album_id = request.form.get("album_id", type=int)
        auto_categorize = request.form.get("auto_categorize") == "on"
        files = [f for f in request.files.getlist("photos") if f and f.filename]

        if not title and not (auto_categorize and files):
            flash("Please add a title or upload a photo for AI to analyze.", "error")
            return render_template(
                "memories/form.html",
                memory=None,
                albums=albums,
                today=date.today(),
                gemini_active=gemini_active,
                auto_default=auto_default,
            )

        album = None
        if album_id:
            album = db.session.get(Album, album_id)
            if not album or not can_manage_album(current_user, album):
                abort(403)

        analysis = None
        if auto_categorize and files:
            cached_cat = (request.form.get("ai_cached_category") or "").strip()
            cached_mod = (request.form.get("ai_cached_module") or "").strip().lower()
            cached_src = (request.form.get("ai_cached_source") or "local").strip().lower()

            if cached_cat in CATEGORY_META and cached_mod in {"photo", "achievement"}:
                # Reuse the live preview result to avoid a slow duplicate Gemini API call
                analysis = PhotoAnalysis(
                    category=cached_cat,
                    target_module=cached_mod,
                    title=title or f"{cached_cat} Moment",
                    caption=caption or "Saved to remember forever",
                    description=description,
                    tags=[t.strip() for t in tags.split(",") if t.strip()],
                    source="gemini" if cached_src == "gemini" else "local",
                )
            else:
                first_file = files[0]
                first_file.stream.seek(0)
                preview_bytes = first_file.stream.read(15 * 1024 * 1024)
                first_file.stream.seek(0)
                analysis = analyze_photo_memory(preview_bytes, filename=first_file.filename, hint_title=title)

                if not title:
                    title = analysis.title
                if not caption:
                    caption = analysis.caption
                if not description and analysis.description:
                    description = analysis.description
                if analysis.tags_csv:
                    existing_tags = [t.strip().lower() for t in tags.split(",") if t.strip()]
                    for t in analysis.tags_csv.split(","):
                        t_clean = t.strip().lower()
                        if t_clean and t_clean not in existing_tags:
                            existing_tags.append(t_clean)
                    tags = ", ".join(existing_tags)[:255]

        # Smart route: Certificates/Awards detected by AI -> Achievements module
        if analysis and analysis.target_module == "achievement" and album is None:
            ach = Achievement(
                user_id=current_user.id,
                title=(title or analysis.title)[:180],
                category="Personal",
                achieved_date=memory_date,
                description=description or analysis.reason,
                is_favorite=request.form.get("is_favorite") == "on",
            )
            db.session.add(ach)
            db.session.flush()
            try:
                for f in files:
                    save_certificate_media(
                        f,
                        owner_id=current_user.id,
                        achievement_id=ach.id,
                        caption=caption or ach.title,
                    )
            except UploadValidationError as exc:
                db.session.rollback()
                flash(str(exc), "error")
                return render_template(
                    "memories/form.html",
                    memory=None,
                    albums=albums,
                    today=date.today(),
                    gemini_active=gemini_active,
                    auto_default=auto_default,
                )

            db.session.commit()
            engine_label = "Gemini AI" if analysis.source == "gemini" else "Smart Analyzer"
            flash(
                f"{engine_label} detected an Achievement and saved it automatically to Achievements!",
                "success",
            )
            return redirect(url_for("achievements.index"))

        # Otherwise auto-select / create the matching smart album when user didn't pick one
        if analysis and album is None:
            album = _get_or_create_ai_album(current_user.id, analysis.category)

        memory = Memory(
            owner_id=current_user.id,
            created_by_id=current_user.id,
            album_id=album.id if album else None,
            title=title[:180],
            caption=caption[:255],
            description=description,
            category="photo",
            memory_date=memory_date,
            location_name=(request.form.get("location_name") or "").strip()[:180],
            tags=tags[:255],
            is_favorite=request.form.get("is_favorite") == "on",
            is_private=True,
            rotation_deg=round(random.uniform(-2.6, 2.6), 2),
        )
        db.session.add(memory)
        db.session.flush()

        try:
            for f in files:
                save_image_media(f, owner_id=current_user.id, category="photos", caption=caption, memory_id=memory.id)
        except UploadValidationError as exc:
            db.session.rollback()
            flash(str(exc), "error")
            return render_template(
                "memories/form.html",
                memory=None,
                albums=albums,
                today=date.today(),
                gemini_active=gemini_active,
                auto_default=auto_default,
            )

        db.session.commit()
        if analysis:
            engine_label = "Gemini AI" if analysis.source == "gemini" else "Smart Analyzer"
            flash(
                f"{engine_label} analyzed your photo and saved it under '{album.title if album else analysis.category}'!",
                "success",
            )
        else:
            flash("Photo memory added to your scrapbook!", "success")
        return redirect(url_for("memories.detail", memory_id=memory.id))

    return render_template(
        "memories/form.html",
        memory=None,
        albums=albums,
        today=date.today(),
        preselected_album_id=request.args.get("album_id", type=int),
        gemini_active=gemini_active,
        auto_default=auto_default,
    )


@memories_bp.route("/<int:memory_id>")
@login_required
def detail(memory_id: int):
    memory = db.session.get(Memory, memory_id) or abort(404)
    if not can_view_memory(current_user, memory):
        abort(403)
    return render_template(
        "memories/detail.html",
        memory=memory,
        can_edit=can_edit_memory(current_user, memory),
        can_delete=can_delete_memory(current_user, memory),
    )


@memories_bp.route("/<int:memory_id>/edit", methods=["GET", "POST"])
@login_required
def edit(memory_id: int):
    memory = db.session.get(Memory, memory_id) or abort(404)
    if not can_edit_memory(current_user, memory):
        abort(403)

    albums = Album.query.filter_by(owner_id=current_user.id).order_by(Album.title.asc()).all()

    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        if not title:
            flash("Title cannot be empty.", "error")
            return render_template("memories/form.html", memory=memory, albums=albums, today=date.today())

        album_id = request.form.get("album_id", type=int)
        if album_id:
            target_album = db.session.get(Album, album_id)
            memory.album_id = target_album.id if target_album and target_album.owner_id == current_user.id else None
        else:
            memory.album_id = None

        memory.title = title[:180]
        memory.caption = (request.form.get("caption") or "").strip()[:255]
        memory.description = (request.form.get("description") or "").strip()
        memory.memory_date = _parse_date(request.form.get("memory_date"), fallback=memory.memory_date)
        memory.location_name = (request.form.get("location_name") or "").strip()[:180]
        memory.tags = (request.form.get("tags") or "").strip()[:255]
        memory.is_favorite = request.form.get("is_favorite") == "on"

        files = [f for f in request.files.getlist("photos") if f and f.filename]
        try:
            for f in files:
                save_image_media(f, owner_id=current_user.id, category="photos", caption=memory.caption, memory_id=memory.id)
        except UploadValidationError as exc:
            db.session.rollback()
            flash(str(exc), "error")
            return render_template("memories/form.html", memory=memory, albums=albums, today=date.today())

        db.session.commit()
        flash("Memory updated.", "success")
        return redirect(url_for("memories.detail", memory_id=memory.id))

    return render_template("memories/form.html", memory=memory, albums=albums, today=date.today())


@memories_bp.route("/<int:memory_id>/delete", methods=["POST"])
@login_required
def delete(memory_id: int):
    memory = db.session.get(Memory, memory_id) or abort(404)
    if not can_delete_memory(current_user, memory):
        abort(403)
    for m in list(memory.media_items):
        delete_media_files(m)
    db.session.delete(memory)
    db.session.commit()
    flash("Memory deleted.", "info")
    return redirect(url_for("memories.index"))


@memories_bp.route("/<int:memory_id>/media/<int:media_id>/delete", methods=["POST"])
@login_required
def delete_media_item(memory_id: int, media_id: int):
    """Remove a single photo from a memory without deleting the entire memory."""
    memory = db.session.get(Memory, memory_id) or abort(404)
    if not can_delete_memory(current_user, memory):
        abort(403)
    media = db.session.get(Media, media_id) or abort(404)
    if media.memory_id != memory.id or media.owner_id != current_user.id:
        abort(403)

    delete_media_files(media)
    db.session.delete(media)
    db.session.commit()
    flash("Photo removed from this memory.", "info")
    next_url = request.form.get("next") or url_for("memories.detail", memory_id=memory.id)
    if not next_url.startswith("/"):
        next_url = url_for("memories.detail", memory_id=memory.id)
    return redirect(next_url)


@memories_bp.route("/<int:memory_id>/favorite", methods=["POST"])
@login_required
def toggle_favorite(memory_id: int):
    memory = db.session.get(Memory, memory_id) or abort(404)
    if not can_view_memory(current_user, memory):
        abort(403)
    memory.is_favorite = not memory.is_favorite
    db.session.commit()
    if request.accept_mimetypes.best == "application/json":
        return jsonify({"is_favorite": memory.is_favorite})
    return redirect(request.referrer or url_for("memories.detail", memory_id=memory.id))


# ---------------- Albums ----------------
@memories_bp.route("/albums", methods=["GET", "POST"])
@login_required
def albums():
    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        if not title:
            flash("Please provide an album title.", "error")
        else:
            album = Album(
                owner_id=current_user.id,
                title=title[:140],
                description=(request.form.get("description") or "").strip(),
                album_type="photo",
                cover_color=request.form.get("cover_color") or "#E6C5CB",
                is_private=True,
            )
            db.session.add(album)
            db.session.commit()
            flash(f"Album '{album.title}' created!", "success")
            return redirect(url_for("memories.album_detail", album_id=album.id))

    my_albums = Album.query.filter_by(owner_id=current_user.id).order_by(Album.created_at.desc()).all()
    return render_template("memories/albums.html", albums=my_albums)


@memories_bp.route("/albums/<int:album_id>")
@login_required
def album_detail(album_id: int):
    album = db.session.get(Album, album_id) or abort(404)
    if not can_view_album(current_user, album):
        abort(403)
    memories = (
        album.memories.options(selectinload(Memory.media_items))
        .filter_by(category="photo")
        .order_by(Memory.memory_date.desc(), Memory.created_at.desc())
        .all()
    )
    return render_template("memories/album_detail.html", album=album, memories=memories)


@memories_bp.route("/albums/<int:album_id>/delete", methods=["POST"])
@login_required
def delete_album(album_id: int):
    album = db.session.get(Album, album_id) or abort(404)
    if not can_manage_album(current_user, album):
        abort(403)
    db.session.delete(album)
    db.session.commit()
    flash("Album deleted. Its photos remain safely in your gallery.", "info")
    return redirect(url_for("memories.albums"))


@memories_bp.route("/albums/<int:album_id>/download")
@login_required
def download_album(album_id: int):
    album = db.session.get(Album, album_id) or abort(404)
    if not can_view_album(current_user, album):
        abort(403)
    buf, filename = build_album_zip(album)
    return send_file(buf, as_attachment=True, download_name=filename, mimetype="application/zip")


# ---------------- Timeline ----------------
@memories_bp.route("/timeline")
@login_required
def timeline():
    raw_year = (request.args.get("year") or "2027").strip().lower()
    if raw_year == "all":
        selected_year: int | None = None
        year_param = "all"
    else:
        try:
            selected_year = int(raw_year)
            year_param = str(selected_year)
        except ValueError:
            selected_year = 2027
            year_param = "2027"

    month = request.args.get("month", type=int)
    cat = (request.args.get("category") or "all").strip().lower()

    # Build available years dynamically (always include 2026 & 2027)
    year_set = {2026, 2027}
    for model, user_col, date_col in [
        (Memory, Memory.owner_id, Memory.memory_date),
        (Journal, Journal.user_id, Journal.entry_date),
        (Achievement, Achievement.user_id, Achievement.achieved_date),
    ]:
        rows = model.query.with_entities(extract("year", date_col)).filter(user_col == current_user.id).distinct().all()
        for (yr,) in rows:
            if yr is not None:
                year_set.add(int(yr))
    available_years = sorted(year_set, reverse=True)

    items: list[dict] = []

    if cat in {"all", "photo"}:
        q = Memory.query.options(selectinload(Memory.media_items)).filter(
            Memory.owner_id == current_user.id,
            Memory.category == "photo",
        )
        if selected_year is not None:
            q = q.filter(extract("year", Memory.memory_date) == selected_year)
        if month:
            q = q.filter(extract("month", Memory.memory_date) == month)
        for m in q.all():
            items.append({
                "date": m.memory_date,
                "kind": "photo",
                "title": m.title,
                "subtitle": m.caption or m.description[:160],
                "url": url_for("memories.detail", memory_id=m.id),
                "icon": "bi-camera",
                "media_id": m.primary_media.id if m.primary_media else None,
            })

    if cat in {"all", "journal"}:
        q = Journal.query.filter(Journal.user_id == current_user.id)
        if selected_year is not None:
            q = q.filter(extract("year", Journal.entry_date) == selected_year)
        if month:
            q = q.filter(extract("month", Journal.entry_date) == month)
        for j in q.all():
            label, icon = j.mood_meta
            items.append({
                "date": j.entry_date,
                "kind": "journal",
                "title": j.title,
                "subtitle": f"{label} — {j.content[:160]}",
                "url": url_for("journal.detail", entry_id=j.id),
                "icon": icon,
                "media_id": None,
            })

    if cat in {"all", "achievement"}:
        q = Achievement.query.filter(Achievement.user_id == current_user.id)
        if selected_year is not None:
            q = q.filter(extract("year", Achievement.achieved_date) == selected_year)
        if month:
            q = q.filter(extract("month", Achievement.achieved_date) == month)
        for a in q.all():
            items.append({
                "date": a.achieved_date,
                "kind": "achievement",
                "title": a.title,
                "subtitle": f"{a.category} — {a.description[:160]}",
                "url": url_for("achievements.index"),
                "icon": "bi-trophy-fill",
                "media_id": None,
            })

    items.sort(key=lambda x: x["date"], reverse=True)
    months = [(m, calendar.month_abbr[m]) for m in range(1, 13)]
    return render_template(
        "memories/timeline.html",
        items=items,
        year=year_param,
        selected_year=selected_year,
        available_years=available_years,
        month=month,
        category=cat,
        months=months,
    )
