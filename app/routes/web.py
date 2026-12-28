from datetime import date, datetime
from uuid import uuid4
from io import BytesIO
from flask import Blueprint, current_app, render_template, redirect, send_file, send_from_directory, url_for, request, flash, abort, jsonify
from flask_login import current_user, login_required
from app.extensions import db
from app.models import Assignment, Event, PackingCheck, User
from app.itineraries import accessible_event, can_manage, own_flights, packing_items, email_links, today_for

from app.airlines import airline_checkin
from app.schedules import schedule_groups, schedule_csv, schedule_text
from app.profiles import can_view_avatar, prepare_avatar, parse_birthday, safe_return_path
from werkzeug.utils import secure_filename

web = Blueprint("main", __name__)

@web.route("/")
def index():
    return render_template("index.html")

@web.route("/dashboard")
@login_required
def dashboard():
    if current_user.role in {"admin", "manager"}:
        return redirect(url_for("admin.dashboard"))
    events = sorted([a.event for a in current_user.assignments if a.event.status != "draft"],
                    key=lambda e: min((d.start_datetime for d in e.event_days), default=datetime.max))
    upcoming, past = [], []
    for event in events:
        if event.status == "cancelled" or (event.event_days and max(d.end_datetime.date() for d in event.event_days) < today_for(event)):
            past.append(event)
        else:
            upcoming.append(event)
    return render_template("dashboard.html", user=current_user, upcoming=upcoming, past=past)

@web.route("/settings")
@login_required
def settings():
    return render_template("settings.html", user=current_user, setup=request.args.get("setup") == "1",
        return_to=safe_return_path(request.args.get("next")), today=date.today().isoformat(),
        form_name=current_user.fullname, form_birthday=current_user.date_of_birth.isoformat() if current_user.date_of_birth else "")


@web.post("/update_profile")
@login_required
def update_profile():
    name = request.form.get("fullname", "").strip()
    # Older name-only forms must not erase an existing birthday.
    birthday_text = request.form.get("date_of_birth")
    if birthday_text is None:
        birthday_text = current_user.date_of_birth.isoformat() if current_user.date_of_birth else ""
    birthday_text = birthday_text.strip()
    setup = request.form.get("setup") == "1"
    return_to = safe_return_path(request.form.get("next"))
    try:
        if not name or len(name) > 120:
            raise ValueError("Enter a name of 1–120 characters.")
        birthday = parse_birthday(birthday_text)
        photo = request.files.get("profile_photo")
        remove = request.form.get("remove_photo") == "on"
        new_image = None
        if photo and photo.filename:
            if remove:
                raise ValueError("Choose either a new picture or remove the existing picture.")
            new_image = prepare_avatar(photo)
        current_user.fullname = name
        current_user.date_of_birth = birthday
        if new_image is not None:
            current_user.profile_photo = new_image
            current_user.profile_photo_version = uuid4().hex
        elif remove:
            current_user.profile_photo = None
            current_user.profile_photo_version = None
        current_user.profile_prompt_dismissed = True
        db.session.commit()
    except ValueError as error:
        db.session.rollback()
        flash(str(error), "danger")
        return render_template("settings.html", user=current_user, setup=setup, return_to=return_to,
            today=date.today().isoformat(), form_name=name, form_birthday=birthday_text), 400
    flash("Profile saved.", "success")
    return redirect(return_to if setup and return_to else url_for("main.settings"))


@web.post("/profile/dismiss-setup")
@login_required
def dismiss_profile_setup():
    current_user.profile_prompt_dismissed = True
    db.session.commit()
    return redirect(safe_return_path(request.form.get("next")) or url_for("main.dashboard"))


@web.get("/profile-photo/<int:user_id>/<version>")
@login_required
def profile_photo(user_id, version):
    owner = db.session.get(User, user_id)
    if not owner or not can_view_avatar(current_user, owner) or owner.profile_photo_version != version or not owner.profile_photo:
        abort(404)
    response = send_file(BytesIO(owner.profile_photo), mimetype="image/jpeg", max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@web.route("/event/<int:event_id>")
@login_required
def event_detail(event_id):
    event = accessible_event(event_id)
    flights = event.flights if can_manage(event) else own_flights(event, current_user)
    packing = packing_items(event)
    checked = {c.item for c in PackingCheck.query.filter_by(user_id=current_user.id, event_id=event.id)} & set(packing)
    return render_template("event_detail.html", event=event, flights=flights,
        packing=packing, checked=checked, packing_editable=event.status in ("published", "draft"), contact=email_links(event, current_user), managing=can_manage(event),
        checkin_links={f.id: airline_checkin(f) for f in flights}, schedule_groups=schedule_groups(event), schedule_notes_text=schedule_text(event))

@web.post("/event/<int:event_id>/packing")
@login_required
def update_packing(event_id):
    event = accessible_event(event_id)
    # accessible_event enforces assignment or management permission. Each user
    # saves only their own checklist, including coordinators viewing the event.
    if event.status not in ("published", "draft"):
        abort(403)
    selected = set(request.form.getlist("items"))
    allowed = set(packing_items(event))
    if not selected.issubset(allowed):
        abort(400)
    PackingCheck.query.filter_by(user_id=current_user.id, event_id=event.id).delete()
    for item in selected:
        db.session.add(PackingCheck(user_id=current_user.id, event_id=event.id, item=item))
    db.session.commit()
    if request.accept_mimetypes.best_match(["text/html", "application/json"]) == "application/json":
        response = jsonify(saved=True, checked=len(selected), total=len(allowed))
        response.headers["Cache-Control"] = "private, no-store"
        return response
    flash("Packing checklist saved.", "success")
    return redirect(url_for("main.event_detail", event_id=event.id) + "#packing")

@web.get("/event/<int:event_id>/schedule")
@login_required
def event_schedule(event_id):
    event = accessible_event(event_id)
    if not event.schedule_file:
        abort(404)
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], event.schedule_file, as_attachment=True)

@web.get("/event/<int:event_id>/schedule/download")
@login_required
def download_schedule(event_id):
    event = accessible_event(event_id)
    filename = (secure_filename(event.name) or f"event-{event.id}") + "-schedule.csv"
    response = send_file(BytesIO(schedule_csv(event).encode("utf-8-sig")), mimetype="text/csv",
                         as_attachment=True, download_name=filename, max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@web.get("/event/<int:event_id>/schedule/notes")
@login_required
def download_schedule_notes(event_id):
    event = accessible_event(event_id)
    filename = (secure_filename(event.name) or f"event-{event.id}") + "-schedule.txt"
    response = send_file(BytesIO(schedule_text(event).encode("utf-8")), mimetype="text/plain",
                         as_attachment=True, download_name=filename, max_age=0)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@web.get("/event/<int:event_id>/schedule/print")
@login_required
def print_schedule(event_id):
    event = accessible_event(event_id)
    response = current_app.make_response(render_template("schedule_print.html", event=event, schedule_groups=schedule_groups(event)))
    response.headers["Cache-Control"] = "private, no-store"
    return response


@web.get("/event/new")
@login_required
def add_event():
    if current_user.role not in {"admin", "manager"}:
        abort(403)
    return redirect(url_for("admin.add_event"), code=308)

@web.get("/event/<int:event_id>/edit")
@login_required
def edit_event(event_id):
    if not can_manage(Event.query.get_or_404(event_id)):
        abort(403)
    return redirect(url_for("admin.edit_event", event_id=event_id), code=308)

@web.route("/privacy")
def privacy():
    return render_template("privacy.html")
