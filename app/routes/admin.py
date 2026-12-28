from datetime import datetime
import os
import secrets
import uuid
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from email_validator import validate_email, EmailNotValidError
from flask import Blueprint, current_app, render_template, redirect, url_for, request, flash, abort
from flask_login import login_required, current_user
from app.models import Event, User, Assignment, FlightInfo, Notification, PackingCheck, db
from app.utils import admin_required
from app.itineraries import managed_event
from app.airlines import valid_checkin_url
from app.schedules import parse_event_days, replace_schedule, schedule_version, editor_sessions
from app.notifications import queue_notice
from werkzeug.utils import secure_filename

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")
ALLOWED_EXTENSIONS = {"pdf", "doc", "docx"}
EVENT_FIELDS = ("name", "location", "alternate_travel", "rental_car_info", "coach_name",
    "coach_email", "coach_phone", "accommodation_name", "accommodation_address",
    "accommodation_airbnb_link", "style", "cheer_level", "team_info", "packing_list", "emergency_contact")
FLIGHT_FIELDS = ("email", "name", "flight_departure_datetime", "flight_return_datetime", "flight_airline",
    "flight_bag_info", "flight_confirmation_code", "departure_airport", "arrival_airport", "flight_number", "travel_notes", "checkin_url")


def normalized_email(value):
    return validate_email(value.strip(), check_deliverability=False).normalized.lower()


def save_schedule_file(file):
    if not file or not file.filename:
        return None
    safe_name = secure_filename(file.filename)
    extension = safe_name.rsplit(".", 1)[-1].lower()
    if "." not in safe_name or extension not in ALLOWED_EXTENSIONS:
        raise ValueError("Upload a PDF, DOC, or DOCX schedule.")
    stored_name = f"{uuid.uuid4().hex}.{extension}"
    folder = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(folder, exist_ok=True)
    file.save(os.path.join(folder, stored_name))
    return stored_name


def parse_datetime(value):
    return datetime.fromisoformat(value) if value else None


def event_query():
    query = Event.query
    if current_user.role != "admin":
        query = query.filter_by(created_by=current_user.id)
    return query


def coach_directory(event=None):
    query = User.query.filter_by(role="employee")
    if current_user.role != "admin":
        query = query.join(Assignment).join(Event).filter(Event.created_by == current_user.id).distinct()
    return query.order_by(User.fullname).all()


def find_coach(email, name=None):
    if len(email) > 120:
        raise ValueError("Coach email must be 120 characters or fewer.")
    user = User.query.filter(db.func.lower(User.email) == email).first()
    if user and user.role != "employee":
        raise ValueError("Please use a coach's email address rather than a manager account.")
    if not user:
        user = User(email=email, fullname=(name or "Invited coach")[:120], role="employee", invite_pending=True)
        user.set_password(secrets.token_urlsafe(32))
        db.session.add(user)
        db.session.flush()
    return user


def read_flights(form):
    rows = [form.getlist(key if key.startswith("flight_") else "flight_" + key) for key in FLIGHT_FIELDS]
    if not rows[0]:
        return []
    if not rows[-1]:
        rows[-1] = [""] * len(rows[0])  # Compatibility with old flight forms.
    if any(len(row) != len(rows[0]) for row in rows):
        raise ValueError("Please complete or remove each flight entry.")
    flights = []
    for values in zip(*rows):
        data = dict(zip(FLIGHT_FIELDS, values))
        if not any(v.strip() for v in values):
            continue
        if not data["email"].strip():
            raise ValueError("Each flight needs a coach email.")
        data["email"] = normalized_email(data["email"])
        for field, value in data.items():
            max_length = getattr(FlightInfo.__table__.columns[field].type, "length", None)
            if max_length and len(value) > max_length:
                raise ValueError(f"{field.replace('_', ' ').capitalize()} must be at most {max_length} characters.")
        for field in ("flight_departure_datetime", "flight_return_datetime"):
            data[field] = parse_datetime(data[field])
            if data[field] and data[field].tzinfo:
                raise ValueError("Enter flight times in local airport time.")
        data["checkin_url"] = data["checkin_url"].strip() or None
        if data["checkin_url"] and not valid_checkin_url(data["checkin_url"]):
            raise ValueError("Use an official HTTPS airline check-in link (no login credentials).")
        flights.append(data)
    return flights


def read_event(form, users):
    values = {field: form.get(field, "").strip() or None for field in EVENT_FIELDS}
    if not values["name"] or not values["location"]:
        raise ValueError("Event name and location are required.")
    for field in EVENT_FIELDS:
        column = Event.__table__.columns[field]
        max_length = getattr(column.type, "length", None)
        if values[field] and max_length and len(values[field]) > max_length:
            raise ValueError(f"{field.replace('_', ' ').capitalize()} must be at most {max_length} characters.")
    if values["coach_email"]:
        values["coach_email"] = normalized_email(values["coach_email"])
    if values["accommodation_airbnb_link"]:
        link = urlsplit(values["accommodation_airbnb_link"])
        if link.scheme not in ("http", "https") or not link.netloc:
            raise ValueError("Use a valid http or https accommodation link.")
    if any(len(i.strip()) > 180 for i in (values["packing_list"] or "").splitlines()):
        raise ValueError("Each packing item must be 180 characters or fewer.")
    values["timezone"] = form.get("timezone", "America/New_York")
    try:
        ZoneInfo(values["timezone"])
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Choose a valid event time zone.")
    status = form.get("status", "published")
    if status not in {"draft", "published", "cancelled"}:
        raise ValueError("Invalid event status.")
    if status == "published" and (not values["coach_name"] or not values["coach_email"]):
        raise ValueError("Add an event coordinator name and email before publishing.")
    values["status"] = status
    selected = {int(id) for id in form.getlist("assigned_users")}
    if not selected.issubset({u.id for u in users}):
        raise ValueError("Select coaches from your directory.")
    invite = form.get("new_invite_email", "").strip()
    invite = normalized_email(invite) if invite else None
    return values, parse_event_days(form, sort=False), read_flights(form), selected, invite


def ordered_events(query):
    return sorted(query.all(), key=lambda e: min((d.start_datetime for d in e.event_days), default=datetime.max))


@admin_bp.get("/dashboard")
@login_required
@admin_required
def dashboard():
    events = ordered_events(event_query().filter(Event.status != "draft"))
    return render_template("admin/dashboard.html", events=events, drafts=False)


@admin_bp.get("/drafts")
@login_required
@admin_required
def drafts():
    events = ordered_events(event_query().filter_by(status="draft"))
    return render_template("admin/dashboard.html", events=events, drafts=True)


@admin_bp.get("/coaches")
@login_required
@admin_required
def coaches():
    return render_template("admin/coaches.html", users=coach_directory())


@admin_bp.get("/email")
@login_required
@admin_required
def email_delivery():
    # Admins see the entire outbox. Managers see notices for their events and
    # standalone invitations they initiated, never another manager's contacts.
    query = Notification.query
    if current_user.role != "admin":
        own_events = event_query().with_entities(Event.id)
        query = query.filter(db.or_(Notification.event_id.in_(own_events),
            db.and_(Notification.event_id.is_(None), Notification.requested_by_id == current_user.id)))
    states = dict(query.with_entities(Notification.state, db.func.count(Notification.id))
                  .group_by(Notification.state).all())
    counts = {key: states.get(key, 0) for key in ("pending", "sending", "sent", "failed", "skipped")}
    status = request.args.get("status", "all")
    if status not in ("all", "queued", "sent", "failed", "skipped"):
        status = "all"
    filtered = query
    if status == "queued":
        filtered = query.filter(Notification.state.in_(("pending", "sending")))
    elif status != "all":
        filtered = query.filter_by(state=status)
    page = filtered.order_by(Notification.id.desc()).paginate(per_page=30, max_per_page=30, error_out=False)
    return render_template("admin/email_delivery.html", delivery_counts=counts, page=page, status=status)



def save_event(event=None):
    users = coach_directory(event)
    template = "admin/edit_event.html" if event else "admin/add_event.html"
    if request.method == "GET":
        return render_template(template, event=event, users=users, schedule_revision=schedule_version(event) if event else "", schedule_sessions=editor_sessions(event))
    try:
        values, days, flights, selected, invite = read_event(request.form, users)
        if event and request.form.get("schedule_version") and request.form["schedule_version"] != schedule_version(event):
            raise ValueError("The schedule has changed since you opened it. Review the latest version and save again.")
        if event and event.status == "published" and values["status"] == "draft":
            raise ValueError("Published itineraries cannot be hidden silently. Cancel the event if plans change.")
        if invite:
            user = find_coach(invite, request.form.get("new_invite_name", "").strip())
            selected.add(user.id)
        uploaded = save_schedule_file(request.files.get("schedule_file"))
        old_status = event.status if event else None
        old_users = {a.user_id for a in event.assignments} if event else set()
        if not event:
            event = Event(created_by=current_user.id)
            db.session.add(event)
        for key, value in values.items():
            setattr(event, key, value)
        if uploaded:
            event.schedule_file = uploaded
        replace_schedule(event, days, request.form)
        event.flights = [FlightInfo(**data) for data in flights]
        event.assignments = [a for a in event.assignments if a.user_id in selected]
        for uid in selected - old_users:
            event.assignments.append(Assignment(user_id=uid))
        db.session.flush()
        if event.status == "published":
            for assignment in event.assignments:
                kind = "assigned" if old_status != "published" or assignment.user_id not in old_users else "updated"
                queue_notice(assignment.user, kind, event)
        elif event.status == "cancelled" and old_status == "published":
            for uid in old_users | selected:
                queue_notice(db.session.get(User, uid), "cancelled", event)
        db.session.commit()
        flash("Itinerary saved. " + ("Coach notifications are queued for delivery." if event.status != "draft" else "This draft is private."), "success")
        return redirect(url_for("admin.drafts" if event.status == "draft" else "admin.dashboard"))
    except (ValueError, EmailNotValidError) as error:
        db.session.rollback()
        flash(str(error), "danger")
        return render_template(template, event=event if event and event.id else None, users=users, schedule_revision=schedule_version(event) if event and event.id else "", schedule_sessions=editor_sessions(event if event and event.id else None)), 400


@admin_bp.route("/event/add", methods=["GET", "POST"])
@login_required
@admin_required
def add_event():
    return save_event()


@admin_bp.route("/event/<int:event_id>/edit", methods=["GET", "POST"])
@login_required
@admin_required
def edit_event(event_id):
    return save_event(managed_event(event_id))


@admin_bp.route("/event/<int:event_id>/schedule/edit", methods=["GET", "POST"])
@login_required
@admin_required
def edit_schedule(event_id):
    event = managed_event(event_id)
    if request.method == "POST":
        try:
            if request.form.get("schedule_version") != schedule_version(event):
                raise ValueError("The schedule has changed since you opened it. Review the latest version and try again.")
            rows = parse_event_days(request.form, sort=False)
            changed = replace_schedule(event, rows, request.form, full=True)
            if changed and event.status == "published":
                for assignment in event.assignments:
                    queue_notice(assignment.user, "updated", event)
            db.session.commit()
            flash("Schedule updated. Coaches can see the latest version." if changed else "Schedule is already up to date.", "success")
            return redirect(url_for("main.event_detail", event_id=event.id) + "#schedule")
        except ValueError as error:
            db.session.rollback()
            flash(str(error), "danger")
            return render_template("admin/edit_schedule.html", event=event, schedule_revision=schedule_version(event),
                schedule_sessions=editor_sessions(event, request.form if request.form.get("schedule_version") == schedule_version(event) else None)), 400
    return render_template("admin/edit_schedule.html", event=event, schedule_revision=schedule_version(event), schedule_sessions=editor_sessions(event))


@admin_bp.post("/event/<int:event_id>/delete")
@login_required
@admin_required
def delete_event(event_id):
    event = managed_event(event_id)
    was_draft = event.status == "draft"
    if was_draft:
        Notification.query.filter_by(event_id=event.id).delete()
        PackingCheck.query.filter_by(event_id=event.id).delete()
        db.session.delete(event)
        flash("Draft deleted.", "info")
    elif event.status == "published":
        event.status = "cancelled"
        for assignment in event.assignments:
            queue_notice(assignment.user, "cancelled", event)
        flash("Event cancelled. Coaches will be notified.", "info")
    db.session.commit()
    return redirect(url_for("admin.drafts" if was_draft else "admin.dashboard"))


@admin_bp.route("/event/<int:event_id>/assign", methods=["GET", "POST"])
@login_required
@admin_required
def assign_user(event_id):
    event = managed_event(event_id)
    users = coach_directory()
    if request.method == "POST":
        try:
            uid = int(request.form.get("user_id", ""))
            if uid not in {u.id for u in users}:
                raise ValueError("Choose a coach from your directory.")
            if not Assignment.query.filter_by(event_id=event.id, user_id=uid).first():
                user = db.session.get(User, uid)
                db.session.add(Assignment(event_id=event.id, user_id=uid))
                if event.status == "published":
                    queue_notice(user, "assigned", event)
                db.session.commit()
                flash("Coach assigned.", "success")
            else:
                flash("Coach is already assigned.", "info")
        except ValueError as error:
            flash(str(error), "danger")
        return redirect(url_for("admin.drafts" if event.status == "draft" else "admin.dashboard"))
    return render_template("admin/assign_user.html", event=event, users=users)


@admin_bp.post("/event/<int:event_id>/resend")
@login_required
@admin_required
def resend_event(event_id):
    event = managed_event(event_id)
    if event.status != "published":
        abort(400)
    for assignment in event.assignments:
        queue_notice(assignment.user, "assigned", event)
    db.session.commit()
    flash("Itinerary emails queued for delivery.", "success")
    return redirect(url_for("admin.dashboard"))


@admin_bp.route("/send-signup-link", methods=["GET", "POST"])
@login_required
@admin_required
def send_signup_link():
    if request.method == "POST":
        try:
            email = normalized_email(request.form.get("email", ""))
            user = find_coach(email)
            if user.invite_pending:
                queue_notice(user, "invite", requested_by_id=current_user.id)
                db.session.commit()
                flash("Activation email queued for delivery.", "success")
            else:
                flash("This coach already has an active account.", "info")
        except (ValueError, EmailNotValidError) as error:
            db.session.rollback()
            flash(str(error), "danger")
    return render_template("admin/send_signup_link.html")
