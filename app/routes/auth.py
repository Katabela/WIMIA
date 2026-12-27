import hashlib
import hmac
import secrets
import time
import uuid
from urllib.parse import urlsplit
from email_validator import validate_email, EmailNotValidError
from flask import Blueprint, current_app, render_template, redirect, url_for, request, flash, session
from flask_login import login_user, logout_user, login_required, current_user
from itsdangerous import BadSignature
from werkzeug.security import generate_password_hash
from sqlalchemy.exc import IntegrityError
from app.extensions import db
from app.models import User
from app.email import send_email
from app.notifications import invitation_serializer

auth = Blueprint("auth", __name__)


def email_address(value):
    return validate_email(value.strip(), check_deliverability=False).normalized.lower()


def find_user(email):
    return User.query.filter(db.func.lower(User.email) == email).first()


def dashboard_url(user):
    return url_for("admin.dashboard" if user.role in {"admin", "manager"} else "main.dashboard")


@auth.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = find_user(email)
        if user and not user.invite_pending and user.check_password(request.form.get("password", "")):
            login_user(user, remember=request.form.get("remember") == "on")
            next_url = request.args.get("next", "")
            parts = urlsplit(next_url)
            if next_url.startswith("/") and not next_url.startswith("//") and not parts.netloc and not parts.scheme and "\\" not in next_url:
                return redirect(next_url)
            return redirect(dashboard_url(user))
        flash("Invalid credentials or account not activated. Check your invitation email.", "danger")
    return render_template("auth/login.html")


@auth.route("/activate/<token>", methods=["GET", "POST"])
def activate(token):
    try:
        data = invitation_serializer().loads(token, max_age=7*24*60*60)
        user = db.session.get(User, data["id"])
        if not user or not user.invite_pending or user.email != data["email"] or user.role != "employee":
            raise BadSignature("Invalid activation")
    except (BadSignature, KeyError, TypeError):
        flash("This activation link is invalid, expired, or already used. Ask your coordinator for a new link or sign in.", "warning")
        return redirect(url_for("auth.login"))
    if current_user.is_authenticated:
        flash("Sign out before activating another account.", "warning")
        return redirect(dashboard_url(current_user))
    if request.method == "POST":
        name = request.form.get("fullname", "").strip()
        password = request.form.get("password", "")
        if not name or len(name) > 120 or len(password) < 12 or len(password) > 256 or password != request.form.get("confirm_password"):
            flash("Enter your name and matching passwords of 12–256 characters.", "danger")
        else:
            # Atomic one-time use, including simultaneous requests.
            changed = User.query.filter_by(id=user.id, invite_pending=True).update({
                "fullname": name, "password_hash": generate_password_hash(password, method="pbkdf2:sha256:600000"),
                "invite_pending": False})
            db.session.commit()
            if changed:
                login_user(user)
                flash("Your account is ready. Your assigned itineraries are below.", "success")
                return redirect(dashboard_url(user))
            flash("This link has already been used.", "warning")
            return redirect(url_for("auth.login"))
    return render_template("auth/activate.html", invited=user)


def code_digest(code, nonce):
    return hmac.new(current_app.secret_key.encode(), f"{nonce}:{code}".encode(), hashlib.sha256).hexdigest()


@auth.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        try:
            email = email_address(request.form.get("email", ""))
        except EmailNotValidError:
            flash("Enter a valid email address.", "danger")
            return render_template("auth/register.html"), 400
        name = request.form.get("fullname", "").strip()
        password = request.form.get("password", "")
        if not name or len(name) > 120 or len(password) < 12 or len(password) > 256 or password != request.form.get("confirm_password"):
            flash("Enter your name and matching passwords of 12–256 characters.", "danger")
            return render_template("auth/register.html"), 400
        if find_user(email):
            flash("An account or invitation already exists. Sign in or use your activation link.", "warning")
            return render_template("auth/register.html"), 400
        code = f"{secrets.randbelow(1000000):06d}"
        nonce = uuid.uuid4().hex
        if not send_email(email, "Verify your WIMIA email", "verification_email.html", verification_code=code):
            flash("We couldn't send the verification email. Please try again later.", "danger")
            return render_template("auth/register.html"), 503
        session["registration"] = {"email": email, "fullname": name, "password_hash": generate_password_hash(password, method="pbkdf2:sha256:600000"),
            "nonce": nonce, "code_digest": code_digest(code, nonce), "expires": time.time()+600, "attempts": 0,
            "remember": request.form.get("remember") == "on", "email_opt_in": request.form.get("email_opt_in") == "on"}
        flash("Check your inbox for a verification code.", "info")
        return redirect(url_for("auth.verify_email"))
    return render_template("auth/register.html")


@auth.route("/verify-email", methods=["GET", "POST"])
def verify_email():
    pending = session.get("registration")
    if not pending or pending["expires"] < time.time() or pending["attempts"] >= 5:
        session.pop("registration", None)
        flash("Verification expired. Please register again.", "warning")
        return redirect(url_for("auth.register"))
    if request.method == "POST":
        if hmac.compare_digest(pending["code_digest"], code_digest(request.form.get("code", ""), pending["nonce"])):
            if find_user(pending["email"]):
                session.pop("registration", None)
                return redirect(url_for("auth.login"))
            user = User(email=pending["email"], fullname=pending["fullname"], password_hash=pending["password_hash"],
                        email_opt_in=pending["email_opt_in"])
            db.session.add(user)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                session.pop("registration", None)
                return redirect(url_for("auth.login"))
            session.pop("registration", None)
            login_user(user, remember=pending["remember"])
            return redirect(dashboard_url(user))
        pending["attempts"] += 1
        session["registration"] = pending
        flash("Incorrect verification code.", "danger")
    return render_template("auth/verify_email.html")


@auth.post("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("main.index"))
