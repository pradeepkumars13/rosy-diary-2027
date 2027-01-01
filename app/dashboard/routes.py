"""Dashboard and landing page routes for ROSY DIARY."""

from __future__ import annotations

import calendar
from datetime import date

from flask import render_template
from flask_login import current_user, login_required
from sqlalchemy import extract, func, select
from sqlalchemy.orm import selectinload

from app.dashboard import dashboard_bp
from app.extensions import db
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

    # Combine all 3 total counts into a single SQL round-trip
    counts_stmt = select(
        select(func.count(Memory.id))
        .where(Memory.owner_id == current_user.id, Memory.category == "photo")
        .scalar_subquery(),
        select(func.count(Journal.id))
        .where(Journal.user_id == current_user.id)
        .scalar_subquery(),
        select(func.count(Achievement.id))
        .where(Achievement.user_id == current_user.id)
        .scalar_subquery(),
    )
    photo_count, journal_count, achievement_count = db.session.execute(counts_stmt).one()
    photo_count = int(photo_count or 0)
    journal_count = int(journal_count or 0)
    achievement_count = int(achievement_count or 0)
    total_memories = photo_count + journal_count + achievement_count

    # Eager-load media_items to eliminate N+1 lazy queries per Polaroid card
    recent_photos = (
        Memory.query.options(selectinload(Memory.media_items))
        .filter_by(owner_id=current_user.id, category="photo")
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

    # Monthly 2027 statistics combined into 1 UNION ALL query instead of 3 round-trips
    monthly_counts = [0] * 12
    mem_m = (
        select(extract("month", Memory.memory_date).label("m"), func.count(Memory.id).label("c"))
        .where(Memory.owner_id == current_user.id, extract("year", Memory.memory_date) == stats_year)
        .group_by(extract("month", Memory.memory_date))
    )
    jrn_m = (
        select(extract("month", Journal.entry_date).label("m"), func.count(Journal.id).label("c"))
        .where(Journal.user_id == current_user.id, extract("year", Journal.entry_date) == stats_year)
        .group_by(extract("month", Journal.entry_date))
    )
    ach_m = (
        select(extract("month", Achievement.achieved_date).label("m"), func.count(Achievement.id).label("c"))
        .where(Achievement.user_id == current_user.id, extract("year", Achievement.achieved_date) == stats_year)
        .group_by(extract("month", Achievement.achieved_date))
    )
    for month_num, cnt in db.session.execute(mem_m.union_all(jrn_m, ach_m)).all():
        if month_num is not None:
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
