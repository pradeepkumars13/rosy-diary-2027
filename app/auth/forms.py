"""WTForms for registration, login, profile management, and password changes."""

from __future__ import annotations

from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from wtforms import BooleanField, PasswordField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, EqualTo, Length, Optional, Regexp

EMAIL_REGEX = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class RegisterForm(FlaskForm):
    full_name = StringField("Full Name", validators=[DataRequired(), Length(min=2, max=120)])
    username = StringField(
        "Username",
        validators=[
            DataRequired(),
            Length(min=3, max=40),
            Regexp(r"^[A-Za-z0-9_.-]+$", message="Use only letters, numbers, dots, hyphens, or underscores."),
        ],
    )
    email = StringField(
        "Email Address",
        validators=[
            DataRequired(),
            Regexp(EMAIL_REGEX, message="Please enter a valid email address."),
            Length(max=180),
        ],
    )
    password = PasswordField("Password", validators=[DataRequired(), Length(min=8, max=128)])
    confirm_password = PasswordField(
        "Confirm Password",
        validators=[DataRequired(), EqualTo("password", message="Passwords must match.")],
    )
    submit = SubmitField("Create My Diary")


class LoginForm(FlaskForm):
    identifier = StringField("Email or Username", validators=[DataRequired(), Length(max=180)])
    password = PasswordField("Password", validators=[DataRequired()])
    remember = BooleanField("Keep me signed in")
    submit = SubmitField("Open My Diary")


class ProfileForm(FlaskForm):
    full_name = StringField("Full Name", validators=[DataRequired(), Length(min=2, max=120)])
    bio = TextAreaField("About Me", validators=[Optional(), Length(max=500)])
    theme_preference = SelectField(
        "Default Theme",
        choices=[("light", "Blush Light"), ("dark", "Velvet Dark")],
        validators=[DataRequired()],
    )
    avatar = FileField(
        "Profile Photo",
        validators=[Optional(), FileAllowed(["png", "jpg", "jpeg", "webp"], "Images only.")],
    )
    submit = SubmitField("Save Profile")


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField("Current Password", validators=[DataRequired()])
    new_password = PasswordField("New Password", validators=[DataRequired(), Length(min=8, max=128)])
    confirm_password = PasswordField(
        "Confirm New Password",
        validators=[DataRequired(), EqualTo("new_password", message="Passwords must match.")],
    )
    submit = SubmitField("Update Password")
