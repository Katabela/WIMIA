from app.extensions import db
from flask_login import UserMixin
from sqlalchemy.orm import deferred
from werkzeug.security import generate_password_hash, check_password_hash

class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    fullname = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(512), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="employee")
    email_opt_in = db.Column(db.Boolean, default=True)

    date_of_birth = db.Column(db.Date)
    profile_photo = deferred(db.Column(db.LargeBinary))
    profile_photo_version = db.Column(db.String(32))
    profile_prompt_dismissed = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())

    @property
    def initials(self):
        parts = self.fullname.strip().split() if self.fullname else []
        if not parts:
            return "?"
        return (parts[0][0] + parts[-1][0] if len(parts) > 1 else parts[0][:2]).upper()

    invite_pending = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())

    assignments = db.relationship("Assignment", back_populates="user", cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(
            password,
            method="pbkdf2:sha256:600000",
        )

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Event(db.Model):
    __tablename__ = "events"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)
    location = db.Column(db.String(150), nullable=False)

    status = db.Column(db.String(20), nullable=False, default="published", server_default="published")
    timezone = db.Column(db.String(80), nullable=False, default="America/New_York", server_default="America/New_York")
    packing_list = db.Column(db.Text)
    emergency_contact = db.Column(db.String(255))

    # Event Details
    alternate_travel = db.Column(db.Text)
    accommodation_name = db.Column(db.String(150), nullable=True)
    accommodation_address = db.Column(db.String(255), nullable=True)
    accommodation_airbnb_link = db.Column(db.String, nullable=True)
    rental_car_info = db.Column(db.String(255))
    coach_name = db.Column(db.String(100))
    coach_email = db.Column(db.String(100))
    coach_phone = db.Column(db.String(50))
    style = db.Column(db.String(50), nullable=True)
    cheer_level = db.Column(db.String(50), nullable=True)
    team_info = db.Column(db.Text, nullable=True)
    schedule_file = db.Column(db.String(255), nullable=True)

    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)

    assignments = db.relationship("Assignment", back_populates="event", cascade="all, delete-orphan")
    itinerary_details = db.relationship("ItineraryDetail", back_populates="event", uselist=False, cascade="all, delete-orphan")
    event_days = db.relationship("EventDay", backref="event", lazy=True, cascade="all, delete-orphan")
    flights = db.relationship("FlightInfo", back_populates="event", cascade="all, delete-orphan")


class FlightInfo(db.Model):
    __tablename__ = "flight_info"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False)

    email = db.Column(db.String(255), nullable=False)
    name = db.Column(db.String(100), nullable=True)

    flight_departure_datetime = db.Column(db.DateTime, nullable=True)
    flight_return_datetime = db.Column(db.DateTime, nullable=True)
    flight_airline = db.Column(db.String(100), nullable=True)
    flight_bag_info = db.Column(db.String(255), nullable=True)
    flight_confirmation_code = db.Column(db.String(100), nullable=True)

    departure_airport = db.Column(db.String(100))
    arrival_airport = db.Column(db.String(100))
    flight_number = db.Column(db.String(60))
    travel_notes = db.Column(db.Text)
    checkin_url = db.Column(db.String(500))

    event = db.relationship("Event", back_populates="flights")


class EventDay(db.Model):
    __tablename__ = "event_days"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False)
    day_number = db.Column(db.Integer, nullable=False)
    start_datetime = db.Column(db.DateTime, nullable=False)
    end_datetime = db.Column(db.DateTime, nullable=False)
    title = db.Column(db.String(150))
    location = db.Column(db.String(200))
    notes = db.Column(db.Text)
    activities = db.relationship("SessionActivity", back_populates="session", cascade="all, delete-orphan",
        order_by="SessionActivity.start_datetime")


class SessionActivity(db.Model):
    """A coaching activity within one event-local session."""
    __tablename__ = "session_activities"

    id = db.Column(db.Integer, primary_key=True)
    event_day_id = db.Column(db.Integer, db.ForeignKey("event_days.id", ondelete="CASCADE"), nullable=False, index=True)
    start_datetime = db.Column(db.DateTime, nullable=False)
    end_datetime = db.Column(db.DateTime, nullable=False)
    title = db.Column(db.String(150), nullable=False)
    location = db.Column(db.String(200))
    notes = db.Column(db.Text)
    session = db.relationship("EventDay", back_populates="activities")


class Assignment(db.Model):
    __tablename__ = "assignments"
    __table_args__ = (db.UniqueConstraint("user_id", "event_id", name="uq_assignment_user_event"),)

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False)

    user = db.relationship("User", back_populates="assignments")
    event = db.relationship("Event", back_populates="assignments")


class ItineraryDetail(db.Model):
    __tablename__ = "itinerary_details"

    id = db.Column(db.Integer, primary_key=True)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id"), nullable=False)

    flight_info = db.Column(db.Text)
    rental_car_info = db.Column(db.Text)
    hotel_info = db.Column(db.Text)
    pay_details = db.Column(db.Text)
    schedule_notes = db.Column(db.Text)

    event = db.relationship("Event", back_populates="itinerary_details")

class Notification(db.Model):
    """Durable, retryable email outbox. One unique key per scheduled notice."""
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=True)
    requested_by_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    kind = db.Column(db.String(30), nullable=False)
    dedupe_key = db.Column(db.String(160), unique=True, nullable=False)
    state = db.Column(db.String(20), nullable=False, default="pending")
    attempts = db.Column(db.Integer, nullable=False, default=0)
    available_at = db.Column(db.DateTime, nullable=False)
    claimed_at = db.Column(db.DateTime)
    sent_at = db.Column(db.DateTime)
    user = db.relationship("User", foreign_keys=[user_id])
    event = db.relationship("Event")


class PackingCheck(db.Model):
    __tablename__ = "packing_checks"
    __table_args__ = (db.UniqueConstraint("user_id", "event_id", "item", name="uq_packing_item"),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey("events.id", ondelete="CASCADE"), nullable=False)
    item = db.Column(db.String(180), nullable=False)
