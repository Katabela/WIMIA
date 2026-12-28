import csv
import io
import re
from datetime import datetime
from werkzeug.datastructures import MultiDict
from app.extensions import db
from app.models import Event, Notification, SessionActivity
from app.schedules import event_time_label, parse_event_days, replace_schedule, schedule_version
from tests.conftest import login_as
from tests.test_itineraries import csrf
from tests.test_schedule_checkin import example


def build_plan(client, eid, existing_key):
    path = f"/admin/event/{eid}/schedule/edit"
    html = client.get(path).get_data(as_text=True)
    revision = re.search(r'name="schedule_version" value="([^"]+)"', html).group(1)
    token = csrf(client, path)
    form = MultiDict([
        ("csrf_token", token), ("schedule_version", revision),
        ("session_key", existing_key), ("event_start_times", "2027-01-02T09:00"),
        ("event_end_times", "2027-01-02T13:00"), ("schedule_title", ""), ("schedule_location", ""), ("schedule_notes", ""),
        ("session_key", "new-next"), ("event_start_times", "2027-01-03T09:00"),
        ("event_end_times", "2027-01-03T13:00"), ("schedule_title", ""), ("schedule_location", ""), ("schedule_notes", ""),
        ("activity_session_key", existing_key), ("activity_date", ""), ("activity_start", "09:00"), ("activity_end", "09:30"),
        ("activity_title", "Warm-up drills"), ("activity_location", "Mat 1"), ("activity_notes", ""),
        ("activity_session_key", existing_key), ("activity_date", ""), ("activity_start", "09:30"), ("activity_end", "10:30"),
        ("activity_title", "Basket tosses"), ("activity_location", ""), ("activity_notes", "Listen for safe spotting cues"),
        ("activity_session_key", "new-next"), ("activity_date", ""), ("activity_start", "09:00"), ("activity_end", "10:00"),
        ("activity_title", "Stunt progressions"), ("activity_location", ""), ("activity_notes", ""),
    ])
    return path, form


def test_nested_schedule_overview_download_and_permissions(app, client):
    eid, owner, other, coach, stranger = example(app)
    with app.app_context():
        original_id = db.session.get(Event, eid).event_days[0].id
    login_as(client, owner)
    path, form = build_plan(client, eid, f"s-{original_id}")
    assert client.post(path, data=form).status_code == 302
    with app.app_context():
        event = db.session.get(Event,eid)
        assert len(event.event_days) == 2 and event.event_days[0].id == original_id
        assert [a.title for a in event.event_days[0].activities] == ["Warm-up drills","Basket tosses"]
        assert [a.title for a in event.event_days[1].activities] == ["Stunt progressions"]
        assert len(event.flights) == 2 and Notification.query.count() == 1
    assert client.post(path, data=form).status_code == 400
    coach_client = app.test_client()
    login_as(coach_client, coach)
    detail = f"/event/{eid}"
    html = coach_client.get(detail).get_data(as_text=True)
    overview = html[html.index('id="schedule"'):html.index('id="full-schedule"')]
    assert "Saturday, January 02, 2027" in overview and "Sunday, January 03, 2027" in overview
    assert "Session 1" in overview and "Session 2" in overview and "Local time · ET" in overview
    assert "Warm-up drills" not in overview and "Basket tosses" not in overview
    assert "3 detailed activities across 2 sessions" in html and "Edit full schedule" not in html
    assert coach_client.get(path).status_code == 403
    assert coach_client.post(path, data=form).status_code in (400,403)
    rows = list(csv.reader(io.StringIO(coach_client.get(detail+"/schedule/download").data.decode("utf-8-sig"))))
    assert rows[0][-2:] == ["Session","Row type"]
    assert [r[5] for r in rows[1:]] == ["Session 1","Warm-up drills","Basket tosses","Session 2","Stunt progressions"]
    assert [r[-1] for r in rows[1:]] == ["Session","Activity","Activity","Session","Activity"]
    assert all(r[2]=="ET" for r in rows[1:])
    assert b"Basket tosses" in coach_client.get(detail+"/schedule/print").data
    assert b"Stunt progressions" in coach_client.get(detail+"/schedule/notes").data
    for uid in (other,stranger):
        login_as(client,uid)
        assert client.get(path).status_code == 403
        assert client.get(detail+"/schedule/download").status_code == 403


def test_invalid_breakdown_and_overview_preserves_activity_dates(app,client):
    eid, owner, *_ = example(app)
    with app.app_context(): key=f"s-{db.session.get(Event,eid).event_days[0].id}"
    login_as(client,owner)
    path,form=build_plan(client,eid,key)
    broken=form.copy(); broken.setlist("activity_end",["08:30","10:30","10:00"])
    result=client.post(path,data=broken)
    assert result.status_code==400 and b"within its session" in result.data
    assert b"Warm-up drills" in result.data and b'value="08:30"' in result.data
    overlapping=form.copy();overlapping.setlist("activity_start",["09:00","09:15","09:00"])
    assert client.post(path,data=overlapping).status_code==400
    with app.app_context(): assert SessionActivity.query.count()==0
    assert client.post(path,data=form).status_code==302
    with app.app_context():
        event=db.session.get(Event,eid)
        s1,s2=event.event_days
        # Keep child records when an overview session moves to another date.
        overview=MultiDict([("session_key",f"s-{s1.id}"),("event_start_times","2027-01-04T09:00"),("event_end_times","2027-01-04T13:00"),
                           ("session_key",f"s-{s2.id}"),("event_start_times","2027-01-05T09:00"),("event_end_times","2027-01-05T13:00")])
        assert replace_schedule(event,parse_event_days(overview,sort=False),overview)
        db.session.commit()
        assert len(event.event_days)==2 and SessionActivity.query.count()==3
        assert event.event_days[0].activities[0].start_datetime==datetime(2027,1,4,9)
        # No silent erasure from the lightweight editor.
        old_id=event.event_days[0].id
        remove=MultiDict([("session_key",f"s-{old_id}"),("event_start_times","2027-01-04T09:00"),("event_end_times","2027-01-04T13:00")])
        import pytest
        with pytest.raises(ValueError,match="Remove sessions with activities"):
            replace_schedule(event,parse_event_days(remove,sort=False),remove)
        with pytest.raises(ValueError,match="within its session"):
            narrowed=overview.copy();narrowed.setlist("event_end_times",["2027-01-04T09:10","2027-01-05T13:00"])
            replace_schedule(event,parse_event_days(narrowed,sort=False),narrowed)
        event.timezone="America/Denver";assert event_time_label(event)=="MT"
        event.timezone="Australia/Sydney";assert event_time_label(event)=="AEDT"
