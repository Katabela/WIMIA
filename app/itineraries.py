from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from urllib.parse import quote, urlencode
from flask import abort
from flask_login import current_user
from app.models import Assignment, Event

DEFAULT_PACKING = ("Photo ID and travel documents", "Coaching attire and shoes", "Chargers and adapters", "Personal essentials", "Event schedule and travel confirmations")


def can_manage(event):
    return current_user.role == "admin" or (current_user.role == "manager" and event.created_by == current_user.id)


def managed_event(event_id):
    event = Event.query.get_or_404(event_id)
    if not can_manage(event):
        abort(403)
    return event


def accessible_event(event_id):
    event = Event.query.get_or_404(event_id)
    if not can_manage(event) and (event.status == "draft" or not Assignment.query.filter_by(event_id=event.id, user_id=current_user.id).first()):
        abort(403)
    return event


def packing_items(event):
    return list(dict.fromkeys(item.strip() for item in (event.packing_list.splitlines() if event.packing_list else DEFAULT_PACKING) if item.strip()))


def own_flights(event, user):
    return [f for f in event.flights if f.email.strip().casefold() == user.email.strip().casefold()]


def event_dates(event):
    days = sorted(event.event_days, key=lambda d: d.start_datetime)
    if not days:
        return "Dates to be confirmed"
    start, end = days[0].start_datetime, max(d.end_datetime for d in days)
    if start.date() == end.date():
        return f"{start:%b %d, %Y}"
    if start.year == end.year:
        return f"{start:%b %d} – {end:%b %d, %Y}"
    return f"{start:%b %d, %Y} – {end:%b %d, %Y}"


def email_links(event, user):
    if not event.coach_email:
        return None
    recipient = event.coach_email
    subject = f"Question about {event.name} | {event_dates(event)}"
    body = f"Hi {event.coach_name or 'there'},\n\nI have a question about {event.name}:\n\n\nThank you,\n{user.fullname}"
    return {
        "default": "mailto:" + quote(recipient, safe="@") + "?" + urlencode({"subject": subject, "body": body}, quote_via=quote),
        "gmail": "https://mail.google.com/mail/?" + urlencode({"view": "cm", "fs": "1", "to": recipient, "su": subject, "body": body}),
        "outlook": "https://outlook.live.com/mail/0/deeplink/compose?" + urlencode({"to": recipient, "subject": subject, "body": body}),
        "work": "https://outlook.office.com/mail/deeplink/compose?" + urlencode({"to": recipient, "subject": subject, "body": body}),
    }


def today_for(event):
    return datetime.now(timezone.utc).astimezone(ZoneInfo(event.timezone)).date()
