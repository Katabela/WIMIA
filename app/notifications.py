"""Database-backed notification worker. Execute regularly as a single Railway cron service."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo
from flask import current_app
from itsdangerous import URLSafeTimedSerializer
from sqlalchemy.exc import IntegrityError
from app.extensions import db
from app.models import Assignment, Event, Notification
from app.itineraries import event_dates, own_flights, packing_items
from app.email import send_email


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def invitation_serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="wimia-coach-activation-v1")


def activation_token(user):
    return invitation_serializer().dumps({"id": user.id, "email": user.email})


def queue_notice(user, kind, event=None, key=None, requested_by_id=None):
    db.session.add(Notification(user_id=user.id, event_id=event.id if event else None,
        kind=kind, dedupe_key=key or uuid4().hex, available_at=utcnow(), state="pending", attempts=0,
        requested_by_id=requested_by_id))


def queue_reminders(now=None):
    now = now or utcnow()
    for event in Event.query.filter_by(status="published").all():
        if not event.event_days:
            continue
        local_today = now.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(event.timezone)).date()
        first = min(day.start_datetime.date() for day in event.event_days)
        for assignment in event.assignments:
            user = assignment.user
            # Earlier travel means preparation should begin earlier, not after departure.
            departures = [f.flight_departure_datetime.date() for f in own_flights(event, user) if f.flight_departure_datetime]
            trip_start = min([first] + departures)
            days = (trip_start - local_today).days
            if 2 <= days <= 7:
                kind = "week"
            elif days == 1:
                kind = "day"
            else:
                continue
            key = f"{event.id}:{user.id}:{trip_start.isoformat()}:{kind}"
            if not Notification.query.filter_by(dedupe_key=key).first():
                try:
                    with db.session.begin_nested():
                        queue_notice(user, kind, event, key)
                        db.session.flush()
                except IntegrityError:
                    pass
    db.session.commit()


def deliver(notice):
    event, user = notice.event, notice.user
    kind = notice.kind
    if event and kind != "cancelled":
        if event.status != "published" or not Assignment.query.filter_by(event_id=event.id, user_id=user.id).first():
            return "skipped"
    if kind == "invite" and not user.invite_pending:
        return "skipped"
    if event and kind in {"week", "day"}:
        if not event.event_days:
            return "skipped"
        today = utcnow().replace(tzinfo=timezone.utc).astimezone(ZoneInfo(event.timezone)).date()
        starts = [d.start_datetime.date() for d in event.event_days]
        starts += [f.flight_departure_datetime.date() for f in own_flights(event, user) if f.flight_departure_datetime]
        days = (min(starts) - today).days
        if (kind == "week" and not 2 <= days <= 7) or (kind == "day" and days != 1):
            return "skipped"
    domain = current_app.config.get("DOMAIN_URL", "").rstrip("/")
    if not domain.startswith(("https://", "http://")):
        raise RuntimeError("DOMAIN_URL must be configured")
    link = (f"{domain}/auth/activate/{activation_token(user)}" if user.invite_pending
            else f"{domain}/event/{event.id}" if event else f"{domain}/auth/login")
    titles = {"invite": "You're invited to WIMIA", "assigned": "Your itinerary is ready",
        "updated": "Itinerary updated", "week": "Your trip is coming up", "day": "Your trip starts tomorrow",
        "cancelled": "Event cancelled"}
    title = titles[kind]
    sent = send_email(user.email, f"{title}: {event.name}" if event else title, "itinerary_notice.html",
        fullname=user.fullname, event=event, title=title, kind=kind, pending=user.invite_pending,
        link=link, dates=event_dates(event) if event else "", flights=own_flights(event, user) if event else [],
        packing=packing_items(event) if event else [], reply_to=event.coach_email if event else None)
    return "sent" if sent else "failed"


def process_notifications(limit=100):
    now = utcnow()
    # Recover a worker interrupted during delivery; provider ambiguity can still cause duplicates.
    Notification.query.filter(Notification.state == "sending", Notification.claimed_at < now - timedelta(minutes=30)).update({"state": "pending"})
    db.session.commit()
    ids = [n.id for n in Notification.query.filter(Notification.state == "pending", Notification.available_at <= now)
           .order_by(Notification.id).limit(limit)]
    for notice_id in ids:
        claimed = Notification.query.filter_by(id=notice_id, state="pending").update({"state": "sending", "claimed_at": utcnow()})
        db.session.commit()
        if not claimed:
            continue
        notice = db.session.get(Notification, notice_id)
        if not notice:
            continue
        try:
            result = deliver(notice)
        except Exception:
            current_app.logger.exception("Notification %s failed", notice_id)
            result = "failed"
        notice.attempts += 1
        if result == "failed" and notice.attempts < 5:
            notice.state = "pending"
            notice.available_at = utcnow() + timedelta(minutes=15 * 2 ** (notice.attempts - 1))
        else:
            notice.state = result
            if result == "sent":
                notice.sent_at = utcnow()
        db.session.commit()


def register_commands(app):
    @app.cli.command("send-notifications")
    def send_notifications():
        """Queue due trip reminders, then deliver pending notices."""
        queue_reminders()
        process_notifications()
