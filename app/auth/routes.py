"""Routes for registration, login, logout, profile updates, and backup download."""

from __future__ import annotations

from urllib.parse import urlparse

from flask import flash, redirect, render_template, request, send_file, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func, or_

from app.auth import auth_bp
from app.auth.forms import ChangePasswordForm, LoginForm, ProfileForm, RegisterForm
from app.extensions import db
from app.models import Media, User
from app.services.backup_service import build_user_backup_zip
from app.services.image_service import UploadValidationError, delete_media_files, save_image_media


def _is_safe_redirect(target: str | None) -> bool:
    if not target:
        return False
    parsed = urlparse(target)
    return not parsed.scheme and not parsed.netloc and target.startswith("/")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.home"))

    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        username = form.username.data.strip().lower()

        if User.query.filter(func.lower(User.email) == email).first():
            flash("An account with that email address already exists.", "error")
            return render_template("auth/register.html", form=form)

        if User.query.filter(func.lower(User.username) == username).first():
            flash("That username is already taken. Please choose another.", "error")
            return render_template("auth/register.html", form=form)

        user = User(
            full_name=form.full_name.data.strip(),
            username=username,
            email=email,
        )
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()

        login_user(user)
        session.permanent = True
        flash("Welcome to ROSY DIARY! Your 2027 scrapbook is ready.", "success")
        return redirect(url_for("dashboard.home"))

    return render_template("auth/register.html", form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.home"))

    form = LoginForm()
    if form.validate_on_submit():
        identifier = form.identifier.data.strip().lower()
        user = User.query.filter(
            or_(func.lower(User.email) == identifier, func.lower(User.username) == identifier)
        ).first()

        if user is None or not user.is_active or not user.check_password(form.password.data):
            flash("Invalid email/username or password.", "error")
            return render_template("auth/login.html", form=form)

        login_user(user, remember=form.remember.data)
        session.permanent = bool(form.remember.data)
        flash(f"Welcome back, {user.full_name}!", "success")

        next_page = request.args.get("next")
        if _is_safe_redirect(next_page):
            return redirect(next_page)
        return redirect(url_for("dashboard.home"))

    return render_template("auth/login.html", form=form)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("Your diary has been safely closed. See you soon!", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    profile_form = ProfileForm(obj=current_user)
    password_form = ChangePasswordForm()

    if "submit_profile" in request.form and profile_form.validate_on_submit():
        current_user.full_name = profile_form.full_name.data.strip()
        current_user.bio = (profile_form.bio.data or "").strip()
        current_user.theme_preference = profile_form.theme_preference.data

        avatar_file = profile_form.avatar.data
        if avatar_file and avatar_file.filename:
            try:
                old_avatar = (
                    db.session.get(Media, current_user.avatar_media_id)
                    if current_user.avatar_media_id
                    else None
                )
                new_media = save_image_media(
                    avatar_file,
                    owner_id=current_user.id,
                    category="avatars",
                    caption=f"{current_user.full_name} avatar",
                )
                db.session.flush()
                current_user.avatar_media_id = new_media.id
                if old_avatar:
                    delete_media_files(old_avatar)
                    db.session.delete(old_avatar)
            except UploadValidationError as exc:
                db.session.rollback()
                flash(str(exc), "error")
                return render_template(
                    "auth/profile.html",
                    profile_form=profile_form,
                    password_form=password_form,
                )

        db.session.commit()
        flash("Profile updated successfully.", "success")
        return redirect(url_for("auth.profile"))

    if "submit_password" in request.form and password_form.validate_on_submit():
        if not current_user.check_password(password_form.current_password.data):
            flash("Current password is incorrect.", "error")
        else:
            current_user.set_password(password_form.new_password.data)
            db.session.commit()
            flash("Your password has been updated securely.", "success")
            return redirect(url_for("auth.profile"))

    return render_template(
        "auth/profile.html",
        profile_form=profile_form,
        password_form=password_form,
    )


@auth_bp.route("/backup/download")
@login_required
def download_backup():
    buf, filename = build_user_backup_zip(current_user)
    return send_file(buf, as_attachment=True, download_name=filename, mimetype="application/zip")
