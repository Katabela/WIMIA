"""Session overview, nested activity planning and offline schedule exports."""
import csv
from datetime import date, datetime, time, timedelta
from hashlib import sha256
from io import StringIO
from itertools import groupby
import json
import re
from zoneinfo import ZoneInfo

from app.models import EventDay, SessionActivity

MAX_SCHEDULE_ENTRIES = 200
MAX_ACTIVITY_ENTRIES = 500
ACTIVITY_FIELDS = ("activity_session_key", "activity_date", "activity_start", "activity_end",
                   "activity_title", "activity_location", "activity_notes")


def parse_event_days(form, sort=True):
    starts, ends = form.getlist("event_start_times"), form.getlist("event_end_times")
    if not starts or len(starts) != len(ends) or len(starts) > MAX_SCHEDULE_ENTRIES:
        raise ValueError("Add between 1 and 200 complete event sessions.")
    optional = []
    for field in ("schedule_title", "schedule_location", "schedule_notes"):
        values = form.getlist(field) or [""] * len(starts)
        if len(values) != len(starts):
            raise ValueError("Please complete or remove each session.")
        optional.append(values)
    rows = []
    for a, b, title, location, notes in zip(starts, ends, *optional):
        start, end = datetime.fromisoformat(a) if a else None, datetime.fromisoformat(b) if b else None
        if not start or not end:
            raise ValueError("Every session needs a start and end time.")
        if start.tzinfo or end.tzinfo or end <= start:
            raise ValueError("Each session must end after it starts; use local times.")
        title, location, notes = (v.strip() for v in (title, location, notes))
        if len(title) > 150 or len(location) > 200 or len(notes) > 2000:
            raise ValueError("Use up to 150 characters for session name, 200 for location, and 2,000 for notes.")
        rows.append((start, end, title or None, location or None, notes or None))
    return sorted(rows, key=lambda row: (row[0], row[1])) if sort else rows


def sorted_entries(event):
    return sorted(event.event_days, key=lambda d: (d.start_datetime, d.end_datetime, d.id or 0))


def sorted_activities(session):
    return sorted(session.activities, key=lambda a: (a.start_datetime, a.end_datetime, a.id or 0))


def schedule_groups(event):
    return [(day, list(rows)) for day, rows in groupby(sorted_entries(event), lambda d: d.start_datetime.date())]


def row_values(row):
    return (row.start_datetime, row.end_datetime, row.title, row.location, row.notes)


def schedule_values(event):
    return [row_values(r) for r in sorted_entries(event)]


def activity_values(session):
    return [row_values(a) for a in sorted_activities(session)]


def schedule_version(event):
    payload = (event.timezone, [(row_values(s), activity_values(s)) for s in sorted_entries(event)])
    return sha256(json.dumps(payload, default=str, ensure_ascii=False).encode()).hexdigest()


def session_label(session):
    return session.title or f"Session {session.day_number}"


def event_time_label(event):
    """Use familiar regional abbreviations instead of IANA identifiers."""
    zone = event.timezone or "UTC"
    aliases = {
        "America/New_York": "ET", "America/Toronto": "ET", "US/Eastern": "ET",
        "America/Chicago": "CT", "America/Winnipeg": "CT", "US/Central": "CT",
        "America/Denver": "MT", "America/Edmonton": "MT", "US/Mountain": "MT",
        "America/Phoenix": "MST", "US/Arizona": "MST",
        "America/Los_Angeles": "PT", "America/Vancouver": "PT", "US/Pacific": "PT",
        "America/Anchorage": "AKT", "Pacific/Honolulu": "HST"
    }
    if zone in aliases:
        return aliases[zone]
    tz = ZoneInfo(zone)
    dates = [t for s in sorted_entries(event) for t in (s.start_datetime, s.end_datetime)] or [datetime.now(tz)]
    labels = []
    for t in dates:
        local = t.replace(tzinfo=tz)
        label = local.tzname() or "UTC"
        if label.startswith(("+", "-")):
            offset = local.strftime("%z")
            label = "UTC" + offset[:3] + ":" + offset[3:5]
        if label not in labels:
            labels.append(label)
    return " / ".join(labels)


def validate_activities(rows, session):
    start, end = session[:2]
    previous_end = None
    for a, b, title, location, notes in sorted(rows, key=lambda r: (r[0], r[1])):
        if b <= a or a < start or b > end:
            raise ValueError(f"Activity '{title}' must start and finish within its session. Review the full schedule.")
        if previous_end is not None and a < previous_end:
            raise ValueError(f"Activity '{title}' overlaps another activity in the same session.")
        previous_end = b
    return sorted(rows, key=lambda r: (r[0], r[1]))


def parse_activities(form, sessions):
    columns = [form.getlist(field) for field in ACTIVITY_FIELDS]
    count = len(columns[0])
    if count > MAX_ACTIVITY_ENTRIES or any(len(column) != count for column in columns):
        raise ValueError("Complete or remove each activity (up to 500 per event).")
    result = {key: [] for key in sessions}
    for key, day, start, end, title, location, notes in zip(*columns):
        if key not in sessions:
            raise ValueError("An activity is missing its session. Reload the editor.")
        title, location, notes = (v.strip() for v in (title, location, notes))
        if not (start and end and title):
            raise ValueError("Every activity needs a start time, end time and skill or activity name.")
        if len(title) > 150 or len(location) > 200 or len(notes) > 2000:
            raise ValueError("Activity names can be up to 150 characters, locations 200, and notes 2,000.")
        session_start, session_end = sessions[key][:2]
        start_clock, end_clock = time.fromisoformat(start), time.fromisoformat(end)
        if start_clock.tzinfo or end_clock.tzinfo:
            raise ValueError("Enter activity times in the event's local time.")
        activity_day = date.fromisoformat(day) if day else session_start.date()
        a = datetime.combine(activity_day, start_clock)
        b = datetime.combine(activity_day, end_clock)
        if b < a and session_end.date() > activity_day:
            b += timedelta(days=1)
        result[key].append((a, b, title, location or None, notes or None))
    return {key: validate_activities(rows, sessions[key]) for key, rows in result.items()}


def replace_schedule(event, rows, form=None, full=False):
    """Keep stable session IDs. Overview edits preserve nested activity records."""
    keys = form.getlist("session_key") if form is not None else []
    existing = {f"s-{s.id}": s for s in event.event_days}
    if not keys:
        # Existing flat-form clients may edit legacy sessions, but cannot erase a breakdown.
        rows = sorted(rows, key=lambda r: (r[0], r[1]))
        if schedule_values(event) == rows:
            return False
        if any(s.activities for s in event.event_days):
            raise ValueError("Reload the editor to preserve existing session breakdowns.")
        event.event_days = [EventDay(day_number=i, start_datetime=a, end_datetime=b, title=t, location=l, notes=n)
                           for i, (a, b, t, l, n) in enumerate(rows, 1)]
        return True
    if len(keys) != len(rows) or len(set(keys)) != len(keys) or any(
            key not in existing and not re.fullmatch(r"new-[A-Za-z0-9-]{1,64}", key) for key in keys):
        raise ValueError("Invalid or duplicate session. Reload the schedule editor.")
    sessions = dict(zip(keys, rows))
    if full:
        breakdowns = parse_activities(form, sessions)
    else:
        # Never discard detailed activities from a lightweight event edit.
        if any(s.activities for key, s in existing.items() if key not in sessions):
            raise ValueError("Remove sessions with activities from Edit full schedule instead.")
        breakdowns = {}
        for key, row in sessions.items():
            old = existing.get(key)
            values = activity_values(old) if old else []
            # Moving a session to another date also moves its activities to that date.
            if old:
                delta = row[0].date() - old.start_datetime.date()
                values = [(a + delta, b + delta, t, l, n) for a, b, t, l, n in values]
            breakdowns[key] = validate_activities(values, row)
    ordered = sorted(keys, key=lambda key: sessions[key][:2])
    old_snapshot = [(row_values(s), activity_values(s)) for s in sorted_entries(event)]
    new_snapshot = [(sessions[key], breakdowns[key]) for key in ordered]
    if old_snapshot == new_snapshot:
        return False
    kept = []
    for i, key in enumerate(ordered, 1):
        day = existing.get(key) or EventDay()
        day.day_number = i
        day.start_datetime, day.end_datetime, day.title, day.location, day.notes = sessions[key]
        if activity_values(day) != breakdowns[key]:
            day.activities = [SessionActivity(start_datetime=a, end_datetime=b, title=t, location=l, notes=n)
                              for a, b, t, l, n in breakdowns[key]]
        kept.append(day)
    event.event_days = kept
    return True


def editor_sessions(event, submitted=None):
    """Form-friendly values; retain invalid submitted activity input for correction."""
    if submitted is not None:
        keys = submitted.getlist("session_key")
        starts = submitted.getlist("event_start_times")
        ends = submitted.getlist("event_end_times")
        details = [submitted.getlist(f) or [""] * len(keys) for f in ("schedule_title","schedule_location","schedule_notes")]
        columns = [submitted.getlist(f) for f in ACTIVITY_FIELDS]
        if keys and len(keys) <= MAX_SCHEDULE_ENTRIES and len(set(keys)) == len(keys) and all(
                len(v) == len(keys) for v in (starts, ends, *details)) and len(columns[0]) <= MAX_ACTIVITY_ENTRIES and all(
                len(c) == len(columns[0]) for c in columns):
            by_key = {key: [] for key in keys}
            for key, d, a, b, t, l, n in zip(*columns):
                if key in by_key:
                    by_key[key].append(dict(date=d,start=a,end=b,title=t,location=l,notes=n))
            return [dict(key=key,start=a,end=b,title=t,location=l,notes=n,activities=by_key[key])
                    for key,a,b,t,l,n in zip(keys,starts,ends,*details)]
    data = []
    for s in sorted_entries(event) if event else []:
        data.append(dict(key=f"s-{s.id}", start=s.start_datetime.strftime("%Y-%m-%dT%H:%M"),
            end=s.end_datetime.strftime("%Y-%m-%dT%H:%M"),title=s.title or "", location=s.location or "", notes=s.notes or "",
            activities=[dict(date=a.start_datetime.date().isoformat() if s.start_datetime.date() != s.end_datetime.date() else "",
                            start=a.start_datetime.strftime("%H:%M"),end=a.end_datetime.strftime("%H:%M"),
                            title=a.title,location=a.location or "",notes=a.notes or "") for a in sorted_activities(s)]))
    return data or [dict(key="new-0",start="",end="",title="",location="",notes="",activities=[])]


def safe_cell(value):
    value = str(value or "")
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value


def schedule_csv(event):
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Event", "Event location", "Time zone", "Start (local)", "End (local)", "Activity", "Location", "Notes", "Session", "Row type"])
    zone_label = event_time_label(event)
    for session in sorted_entries(event):
        label = session_label(session)
        for entry, kind in [(session,"Session")] + [(a,"Activity") for a in sorted_activities(session)]:
            writer.writerow([safe_cell(v) for v in (event.name,event.location,zone_label,
                entry.start_datetime.strftime("%Y-%m-%d %H:%M"),entry.end_datetime.strftime("%Y-%m-%d %H:%M"),
                label if kind == "Session" else entry.title,entry.location,entry.notes,label,kind)])
    return output.getvalue()


def time_range(entry):
    start = entry.start_datetime.strftime("%I:%M %p").lstrip("0")
    end = entry.end_datetime.strftime("%I:%M %p").lstrip("0")
    if entry.start_datetime.date() != entry.end_datetime.date():
        end = entry.end_datetime.strftime("%b %d, ") + end
    return f"{start} – {end}"


def schedule_text(event):
    lines = [event.name,event.location,f"Full session schedule · Local time: {event_time_label(event)}"]
    if event.status == "cancelled":
        lines.append("CANCELLED")
    for day, sessions in schedule_groups(event):
        lines.extend(["",day.strftime("%A, %B %d, %Y")])
        for session in sessions:
            lines.append(f"{time_range(session)} | {session_label(session)}")
            if session.location: lines.append(f"Location: {session.location}")
            if session.notes: lines.extend(session.notes.splitlines())
            for a in sorted_activities(session):
                prefix = a.start_datetime.strftime("%b %d, ") if a.start_datetime.date() != day else ""
                lines.append(f"  {prefix}{time_range(a)} | {a.title}")
                if a.location: lines.append(f"    Location: {a.location}")
                if a.notes: lines.extend("    "+line for line in a.notes.splitlines())
            lines.append("")
    if not event.event_days:
        lines.extend(["","Schedule to be confirmed."])
    lines.extend(["","Offline copy · Check WIMIA for the latest updates."])
    return "\n".join(lines).strip()+"\n"
