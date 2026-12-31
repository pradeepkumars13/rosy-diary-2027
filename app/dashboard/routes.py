"""Dashboard and landing page routes for ROSY DIARY."""

from __future__ import annotations

import calendar
from datetime import date

from flask import render_template
from flask_login import current_user, login_required
from sqlalchemy import extract, func

from app.dashboard import dashboard_bp
from app.models import Achievement, Journal, Memory


@dashboard_bp.route("/")
def index():
    if current_user.is_authenticated:
        return home()
    return render_template("welcome.html")


@dashboard_bp.route("/dashboard")
@login_required
def home():
    today = date.today()
    stats_year = 2027

    photo_count = Memory.query.filter_by(owner_id=current_user.id, category="photo").count()
    journal_count = Journal.query.filter_by(user_id=current_user.id).count()
    achievement_count = Achievement.query.filter_by(user_id=current_user.id).count()
    total_memories = photo_count + journal_count + achievement_count

    recent_photos = (
        Memory.query.filter_by(owner_id=current_user.id, category="photo")
        .order_by(Memory.memory_date.desc(), Memory.created_at.desc())
        .limit(6)
        .all()
    )
    latest_journal = (
        Journal.query.filter_by(user_id=current_user.id)
        .order_by(Journal.entry_date.desc(), Journal.created_at.desc())
        .first()
    )
    recent_achievements = (
        Achievement.query.filter_by(user_id=current_user.id)
        .order_by(Achievement.achieved_date.desc(), Achievement.created_at.desc())
        .limit(4)
        .all()
    )

    # Monthly 2027 memory statistics (Jan–Dec)
    monthly_counts = [0] * 12
    for model, user_col, date_col in [
        (Memory, Memory.owner_id, Memory.memory_date),
        (Journal, Journal.user_id, Journal.entry_date),
        (Achievement, Achievement.user_id, Achievement.achieved_date),
    ]:
        rows = (
            model.query.with_entities(extract("month", date_col), func.count(model.id))
            .filter(user_col == current_user.id, extract("year", date_col) == stats_year)
            .group_by(extract("month", date_col))
            .all()
        )
        for month_num, cnt in rows:
            idx = int(month_num) - 1
            if 0 <= idx < 12:
                monthly_counts[idx] += int(cnt)

    max_monthly = max(monthly_counts) if any(monthly_counts) else 1
    monthly_stats = [
        {
            "month": m,
            "label": calendar.month_abbr[m],
            "count": monthly_counts[m - 1],
            "pct": round((monthly_counts[m - 1] / max_monthly) * 100) if monthly_counts[m - 1] else 4,
        }
        for m in range(1, 13)
    ]

    return render_template(
        "dashboard/index.html",
        today=today,
        stats_year=stats_year,
        total_memories=total_memories,
        photo_count=photo_count,
        journal_count=journal_count,
        achievement_count=achievement_count,
        recent_photos=recent_photos,
        latest_journal=latest_journal,
        recent_achievements=recent_achievements,
        monthly_stats=monthly_stats,
    )
