"""Dedicated, isolated staging entry point; never used by production."""
import os
from datetime import datetime, timedelta

from sqlalchemy.engine import make_url

from app import create_app
from app.extensions import db
from app.models import Assignment, Event, EventDay, FlightInfo, User
from app.preview_schema import ensure_preview_schema

if os.environ.get("WIMIA_PREVIEW_MODE") != "1":
    raise RuntimeError("Preview startup requires WIMIA_PREVIEW_MODE=1.")
db_uri = os.environ.get("DATABASE_URL") or os.environ.get("DATABASE_URI", "")
url = make_url(db_uri)
if url.get_backend_name() != "sqlite" or not url.database or not url.database.endswith("/wimia-preview.db"):
    raise RuntimeError("Preview must use a dedicated wimia-preview.db SQLite database.")
admin_password = os.environ.get("PREVIEW_ADMIN_PASSWORD")
coach_password = os.environ.get("PREVIEW_COACH_PASSWORD")
if not admin_password or not coach_password:
    raise RuntimeError("Configure separate preview-only account passwords.")
if admin_password == coach_password or min(len(admin_password), len(coach_password)) < 12:
    raise RuntimeError("Preview accounts need distinct passwords of at least 12 characters.")

app = create_app()
with app.app_context():
    db.create_all()
    ensure_preview_schema()
    admin = User.query.filter_by(email="admin@example.com").first()
    coach = User.query.filter_by(email="coach@example.com").first()
    seed = admin is None and coach is None
    if admin is None:
        admin = User(fullname="Taylor Morgan", email="admin@example.com", role="admin")
        admin.set_password(admin_password)
        db.session.add(admin)
    if coach is None:
        coach = User(fullname="Jordan Lee", email="coach@example.com", role="employee")
        coach.set_password(coach_password)
        db.session.add(coach)
    db.session.flush()
    if seed:
        for i, (name, location, arrival) in enumerate([
            ("Orlando Stunt Clinic", "Orlando, Florida", "MCO"),
            ("Boston Coaches Workshop", "Boston, Massachusetts", "BOS"),
            ("Winter Training Camp", "Denver, Colorado", "DEN"),
        ]):
            start = (datetime.now() + timedelta(days=(i + 1) * 6)).replace(hour=9, minute=0, second=0, microsecond=0)
            event = Event(
                name=name, location=location, created_by=admin.id, status="published",
                coach_name="Taylor Morgan", coach_email="coordinator@example.com",
                coach_phone="555-0100", packing_list="Photo ID and boarding pass\nCoaching apparel\nTraining shoes\nPhone charger",
                accommodation_name="Example Conference Hotel",
                accommodation_address=f"100 Example Street, {location}",
                rental_car_info="Pickup at arrivals", team_info="Meet in the main gym lobby.",
            )
            event.event_days = [
                EventDay(day_number=1, start_datetime=start, end_datetime=start + timedelta(hours=4)),
                EventDay(day_number=2, start_datetime=start + timedelta(days=1), end_datetime=start + timedelta(days=1, hours=4)),
            ]
            event.assignments = [Assignment(user_id=coach.id)]
            event.flights = [FlightInfo(
                email=coach.email, name=coach.fullname, departure_airport="JAX", arrival_airport=arrival,
                flight_airline="Example Air", flight_number="123",
                flight_departure_datetime=start-timedelta(days=1),
                flight_return_datetime=start+timedelta(days=2), flight_bag_info="Carry-on",
                flight_confirmation_code="DEMO123",
            )]
            db.session.add(event)
    db.session.commit()
