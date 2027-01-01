"""Routes for personal achievements timeline and private certificate uploads."""

from __future__ import annotations

from datetime import date

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.orm import selectinload

from app.achievements import achievements_bp
from app.extensions import db
from app.models import Achievement
from app.services.image_service import UploadValidationError, delete_media_files, save_certificate_media


def _parse_date(raw: str | None) -> date:
    if raw:
        try:
            return date.fromisoformat(raw.strip())
        except ValueError:
            pass
    return date.today()


@achievements_bp.route("/", methods=["GET", "POST"])
@login_required
def index():
    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        if not title:
            flash("Please provide a title for your achievement.", "error")
            return redirect(url_for("achievements.index"))

        ach = Achievement(
            user_id=current_user.id,
            title=title[:180],
            category=(request.form.get("category") or "Personal").strip()[:60],
            achieved_date=_parse_date(request.form.get("achieved_date")),
            description=(request.form.get("description") or "").strip(),
            is_favorite=request.form.get("is_favorite") == "on",
        )
        db.session.add(ach)
        db.session.flush()

        cert = request.files.get("certificate")
        if cert and cert.filename:
            try:
                save_certificate_media(cert, owner_id=current_user.id, achievement_id=ach.id, caption=title)
            except UploadValidationError as exc:
                db.session.rollback()
                flash(str(exc), "error")
                return redirect(url_for("achievements.index"))

        db.session.commit()
        flash("Milestone added to your Achievements timeline!", "success")
        return redirect(url_for("achievements.index"))

    achievements = (
        Achievement.query.options(selectinload(Achievement.certificates))
        .filter_by(user_id=current_user.id)
        .order_by(Achievement.achieved_date.desc(), Achievement.created_at.desc())
        .all()
    )
    return render_template("achievements/index.html", achievements=achievements, today=date.today())


@achievements_bp.route("/<int:achievement_id>/delete", methods=["POST"])
@login_required
def delete(achievement_id: int):
    ach = db.session.get(Achievement, achievement_id) or abort(404)
    if ach.user_id != current_user.id:
        abort(403)
    for cert in list(ach.certificates):
        delete_media_files(cert)
    db.session.delete(ach)
    db.session.commit()
    flash("Achievement removed.", "info")
    return redirect(url_for("achievements.index"))
