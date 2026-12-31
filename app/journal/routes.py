"""Routes for Daily Journal (moods, calendar browsing, and export)."""

from __future__ import annotations

import calendar
from datetime import date

from flask import abort, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy import extract, or_

from app.extensions import db
from app.journal import journal_bp
from app.models import Journal
from app.services.ai_service import draft_journal_entry, is_gemini_configured
from app.services.backup_service import export_journals_json, export_journals_markdown
from app.services.formatting_service import render_safe_rich_text


def _parse_date(raw: str | None, fallback: date | None = None) -> date:
    if raw:
        try:
            return date.fromisoformat(raw.strip())
        except ValueError:
            pass
    return fallback or date.today()


@journal_bp.route("/")
@login_required
def index():
    q = (request.args.get("q") or "").strip()
    mood = (request.args.get("mood") or "").strip()
    selected_date = (request.args.get("date") or "").strip()
    cal_month = request.args.get("month", date.today().month, type=int)
    cal_year = request.args.get("year", 2027, type=int)
    cal_month = max(1, min(12, cal_month))

    query = Journal.query.filter_by(user_id=current_user.id)
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Journal.title.ilike(like), Journal.content.ilike(like), Journal.tags.ilike(like)))
    if mood:
        query = query.filter(Journal.mood == mood)
    if selected_date:
        query = query.filter(Journal.entry_date == _parse_date(selected_date))

    entries = query.order_by(Journal.entry_date.desc(), Journal.created_at.desc()).all()

    month_entries = (
        Journal.query.filter(
            Journal.user_id == current_user.id,
            extract("year", Journal.entry_date) == cal_year,
            extract("month", Journal.entry_date) == cal_month,
        ).all()
    )
    entry_days = {e.entry_date.day for e in month_entries}
    weeks = calendar.Calendar(firstweekday=6).monthdayscalendar(cal_year, cal_month)

    prev_month, prev_year = (12, cal_year - 1) if cal_month == 1 else (cal_month - 1, cal_year)
    next_month, next_year = (1, cal_year + 1) if cal_month == 12 else (cal_month + 1, cal_year)

    return render_template(
        "journal/index.html",
        entries=entries,
        mood_options=Journal.MOOD_OPTIONS,
        filters={"q": q, "mood": mood, "date": selected_date},
        cal_year=cal_year,
        cal_month=cal_month,
        cal_month_name=calendar.month_name[cal_month],
        weeks=weeks,
        entry_days=entry_days,
        prev_month=prev_month,
        prev_year=prev_year,
        next_month=next_month,
        next_year=next_year,
    )


@journal_bp.route("/ai-write", methods=["POST"])
@login_required
def ai_write():
    """Turn casual user notes (English, Tanglish, or Tamil) into a proper journal entry."""
    notes = (request.form.get("notes") or "").strip()
    if not notes:
        return jsonify({"error": "Please tell me a little about your day first."}), 400
    if len(notes) > 4000:
        return jsonify({"error": "Notes are too long (max 4000 characters)."}), 400

    language = (request.form.get("language") or "english").strip().lower()
    if language not in {"english", "tanglish", "tamil"}:
        language = "english"
    entry_date = (request.form.get("entry_date") or "").strip()

    draft = draft_journal_entry(notes, language=language, entry_date=entry_date)
    return jsonify(draft.to_dict())


@journal_bp.route("/create", methods=["GET", "POST"])
@login_required
def create():
    gemini_active = is_gemini_configured()
    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        content = (request.form.get("content") or "").strip()
        if not title or not content:
            flash("Please add both a title and your journal reflection.", "error")
            return render_template(
                "journal/form.html",
                entry=None,
                mood_options=Journal.MOOD_OPTIONS,
                today=date.today(),
                gemini_active=gemini_active,
            )

        entry = Journal(
            user_id=current_user.id,
            title=title[:180],
            content=content,
            mood=request.form.get("mood") or "happy",
            entry_date=_parse_date(request.form.get("entry_date")),
            tags=(request.form.get("tags") or "").strip()[:255],
            is_favorite=request.form.get("is_favorite") == "on",
            is_private=True,
        )
        db.session.add(entry)
        db.session.commit()
        flash("Journal entry saved.", "success")
        return redirect(url_for("journal.detail", entry_id=entry.id))

    return render_template(
        "journal/form.html",
        entry=None,
        mood_options=Journal.MOOD_OPTIONS,
        today=date.today(),
        gemini_active=gemini_active,
    )


@journal_bp.route("/<int:entry_id>")
@login_required
def detail(entry_id: int):
    entry = db.session.get(Journal, entry_id) or abort(404)
    if entry.user_id != current_user.id:
        abort(403)
    return render_template("journal/detail.html", entry=entry, rendered_html=render_safe_rich_text(entry.content))


@journal_bp.route("/<int:entry_id>/edit", methods=["GET", "POST"])
@login_required
def edit(entry_id: int):
    entry = db.session.get(Journal, entry_id) or abort(404)
    if entry.user_id != current_user.id:
        abort(403)

    if request.method == "POST":
        title = (request.form.get("title") or "").strip()
        content = (request.form.get("content") or "").strip()
        if not title or not content:
            flash("Title and content cannot be empty.", "error")
            return render_template(
        "journal/form.html",
        entry=entry,
        mood_options=Journal.MOOD_OPTIONS,
        today=date.today(),
        gemini_active=is_gemini_configured(),
    )

        entry.title = title[:180]
        entry.content = content
        entry.mood = request.form.get("mood") or entry.mood
        entry.entry_date = _parse_date(request.form.get("entry_date"), fallback=entry.entry_date)
        entry.tags = (request.form.get("tags") or "").strip()[:255]
        entry.is_favorite = request.form.get("is_favorite") == "on"
        db.session.commit()
        flash("Journal entry updated.", "success")
        return redirect(url_for("journal.detail", entry_id=entry.id))

    return render_template(
        "journal/form.html",
        entry=entry,
        mood_options=Journal.MOOD_OPTIONS,
        today=date.today(),
        gemini_active=is_gemini_configured(),
    )


@journal_bp.route("/<int:entry_id>/delete", methods=["POST"])
@login_required
def delete(entry_id: int):
    entry = db.session.get(Journal, entry_id) or abort(404)
    if entry.user_id != current_user.id:
        abort(403)
    db.session.delete(entry)
    db.session.commit()
    flash("Journal entry deleted.", "info")
    return redirect(url_for("journal.index"))


@journal_bp.route("/export/<string:fmt>")
@login_required
def export(fmt: str):
    if fmt == "json":
        buf, filename = export_journals_json(current_user)
        return send_file(buf, as_attachment=True, download_name=filename, mimetype="application/json")
    buf, filename = export_journals_markdown(current_user)
    return send_file(buf, as_attachment=True, download_name=filename, mimetype="text/markdown")
