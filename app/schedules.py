"""Shared schedule parsing, grouping and download logic."""
import csv
from datetime import datetime
from hashlib import sha256
from io import StringIO
import json
from itertools import groupby

from app.models import EventDay

MAX_SCHEDULE_ENTRIES = 200


def parse_event_days(form):
    starts, ends = form.getlist("event_start_times"), form.getlist("event_end_times")
    if not starts or len(starts) != len(ends) or len(starts) > MAX_SCHEDULE_ENTRIES:
        raise ValueError("Add between 1 and 200 complete schedule entries.")
    optional = []
    for field in ("schedule_title", "schedule_location", "schedule_notes"):
        values = form.getlist(field)
        # Backward compatible with the simple day-only form.
        if not values:
            values = [""] * len(starts)
        if len(values) != len(starts):
            raise ValueError("Please complete or remove each schedule entry.")
        optional.append(values)

    rows = []
    for a, b, title, location, notes in zip(starts, ends, *optional):
        start, end = datetime.fromisoformat(a) if a else None, datetime.fromisoformat(b) if b else None
        if not start or not end:
            raise ValueError("Every schedule entry needs a start and end time.")
        if start.tzinfo or end.tzinfo or end <= start:
            raise ValueError("Each schedule entry must end after it starts; use local times.")
        title, location, notes = (v.strip() for v in (title, location, notes))
        if len(title) > 150 or len(location) > 200 or len(notes) > 2000:
            raise ValueError("Use up to 150 characters for activity, 200 for location, and 2,000 for notes.")
        rows.append((start, end, title or None, location or None, notes or None))
    return sorted(rows, key=lambda row: (row[0], row[1]))


def sorted_entries(event):
    return sorted(event.event_days, key=lambda d: (d.start_datetime, d.end_datetime, d.id or 0))


def schedule_groups(event):
    return [(date, list(rows)) for date, rows in groupby(sorted_entries(event), lambda d: d.start_datetime.date())]


def schedule_values(event):
    return [(r.start_datetime, r.end_datetime, r.title, r.location, r.notes) for r in sorted_entries(event)]


def schedule_version(event):
    return sha256(json.dumps(schedule_values(event), default=str, ensure_ascii=False).encode()).hexdigest()


def replace_schedule(event, rows):
    if schedule_values(event) == rows:
        return False
    event.event_days = [
        EventDay(day_number=i, start_datetime=start, end_datetime=end, title=title, location=location, notes=notes)
        for i, (start, end, title, location, notes) in enumerate(rows, 1)
    ]
    return True


def safe_cell(value):
    # Spreadsheet formula injection protection, including leading whitespace.
    value = str(value or "")
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value


def schedule_csv(event):
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Event", "Event location", "Time zone", "Start (local)", "End (local)", "Activity", "Location", "Notes"])
    for entry in sorted_entries(event):
        writer.writerow([safe_cell(v) for v in (event.name, event.location, event.timezone,
            entry.start_datetime.strftime("%Y-%m-%d %H:%M"),
            entry.end_datetime.strftime("%Y-%m-%d %H:%M"),
            entry.title or "Event session", entry.location, entry.notes)])
    return output.getvalue()


def schedule_text(event):
    """A plain-text snapshot suitable for Notes, with no private flight data."""
    lines = [event.name, event.location, f"Event schedule · Local time: {event.timezone}"]
    if event.status == "cancelled":
        lines.append("CANCELLED")
    for day, entries in schedule_groups(event):
        lines.extend(["", day.strftime("%A, %B %d, %Y")])
        for entry in entries:
            start = entry.start_datetime.strftime("%I:%M %p").lstrip("0")
            end = entry.end_datetime.strftime("%I:%M %p").lstrip("0")
            if entry.end_datetime.date() != day:
                end = entry.end_datetime.strftime("%b %d, ") + end
            lines.append(f"{start} – {end} | {entry.title or 'Event session'}")
            if entry.location:
                lines.append(f"Location: {entry.location}")
            if entry.notes:
                lines.extend(entry.notes.splitlines())
            lines.append("")
    if not event.event_days:
        lines.extend(["", "Schedule to be confirmed."])
    lines.extend(["", "Offline copy · Check WIMIA for the latest updates."])
    return "\n".join(lines).strip() + "\n"
