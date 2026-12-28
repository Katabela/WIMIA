import csv
import io
import re
from datetime import datetime

from sqlalchemy import inspect
from werkzeug.datastructures import MultiDict

from app.airlines import airline_checkin, valid_checkin_url
from app.extensions import db
from app.models import Assignment, Event, EventDay, FlightInfo, Notification, PackingCheck
from app.preview_schema import ensure_preview_schema
from app.schedules import schedule_version
from tests.conftest import login_as
from tests.test_itineraries import csrf, make_event_data
from tests.test_security import make_user


def example(app):
    with app.app_context():
        owner = make_user("owner@example.com", "manager")
        other_manager = make_user("other@example.com", "manager")
        coach = make_user("coach@example.com")
        unassigned = make_user("unassigned@example.com")
        event = Event(name="Clinic", location="Orlando", created_by=owner.id,
                      timezone="America/New_York", coach_name="Lead", coach_email="lead@example.com",
                      packing_list="Shoes", schedule_file="original.pdf")
        event.event_days = [EventDay(day_number=1, start_datetime=datetime(2027, 1, 5, 9),
                                     end_datetime=datetime(2027, 1, 5, 12))]
        event.flights = [FlightInfo(email=coach.email, flight_airline="Delta Air Lines", flight_confirmation_code="PRIVATE"),
                         FlightInfo(email=unassigned.email, flight_airline="United", flight_confirmation_code="OTHER")]
        event.assignments = [Assignment(user_id=coach.id)]
        db.session.add(event)
        db.session.flush()
        db.session.add(PackingCheck(event_id=event.id, user_id=coach.id, item="Shoes"))
        db.session.commit()
        return event.id, owner.id, other_manager.id, coach.id, unassigned.id


def schedule_form(client, path):
    response = client.get(path)
    assert response.status_code == 200
    revision = re.search(r'name="schedule_version" value="([^"]+)"', response.get_data(as_text=True)).group(1)
    return MultiDict([
        ("csrf_token", csrf(client,path)), ("schedule_version", revision),
        ("event_start_times", "2027-01-05T11:00"), ("event_end_times", "2027-01-05T12:00"),
        ("schedule_title", "Coaching"), ("schedule_location", "Gym"), ("schedule_notes", "Meet at reception"),
        ("event_start_times", "2027-01-05T09:00"), ("event_end_times", "2027-01-05T10:00"),
        ("schedule_title", "Warm-up"), ("schedule_location", "Court 2"), ("schedule_notes", "=1+1"),
    ])


def test_live_schedule_editor_permissions_download_and_persistence(app, client):
    eid, owner, other, cid, stranger = example(app)
    path = f"/admin/event/{eid}/schedule/edit"
    detail = f"/event/{eid}"
    login_as(client, owner)
    form = schedule_form(client, path)
    result = client.post(path, data=form)
    assert result.status_code == 302 and result.headers["Location"].endswith("#schedule")
    with app.app_context():
        event = db.session.get(Event, eid)
        assert [r.title for r in sorted(event.event_days, key=lambda r:r.start_datetime)] == ["Warm-up","Coaching"]
        assert event.schedule_file == "original.pdf" and len(event.flights) == 2
        assert PackingCheck.query.count() == 1
        assert [n.kind for n in Notification.query.all()] == ["updated"]
    assert client.post(path, data=form).status_code == 400  # stale tab
    coach = app.test_client()
    login_as(coach, cid)
    page = coach.get(detail)
    assert page.status_code == 200
    assert b"Warm-up" in page.data and b"Coaching" in page.data and b"Court 2" in page.data
    assert page.data.index(b"Warm-up") < page.data.index(b"Coaching")
    assert b"Edit schedule" not in page.data
    assert b"https://www.delta.com/my-trips/search" in page.data and b"OTHER" not in page.data
    assert b"united.com" not in page.data
    assert coach.get(path).status_code == 403
    assert coach.post(path, data=form).status_code in {400,403}
    download = coach.get(detail+"/schedule/download")
    assert download.status_code == 200
    assert "attachment" in download.headers["Content-Disposition"]
    assert "no-store" in download.headers["Cache-Control"]
    rows = list(csv.reader(io.StringIO(download.data.decode("utf-8-sig"))))
    assert rows[1][5:] == ["Warm-up","Court 2","'=1+1","Warm-up","Session"]
    assert rows[2][2] == "ET"
    printable = coach.get(detail+"/schedule/print")
    assert printable.status_code == 200 and b"Print / Save as PDF" in printable.data and b"Warm-up" in printable.data
    assert b"PRIVATE" not in download.data and b"PRIVATE" not in printable.data
    for uid in [other, stranger]:
        login_as(client, uid)
        assert client.get(path).status_code == 403
        assert client.get(detail+"/schedule/download").status_code == 403
        assert client.get(detail+"/schedule/print").status_code == 403


def test_airline_links_and_safe_override():
    flight = FlightInfo(flight_airline="DELTA AIR LINES")
    assert airline_checkin(flight) == "https://www.delta.com/my-trips/search"
    flight.flight_airline = "WN"
    assert airline_checkin(flight) == "https://www.southwest.com/air/check-in/"
    flight.flight_airline = "Example Airline"
    assert airline_checkin(flight) is None
    flight.checkin_url = "https://carrier.example.com/check-in"
    assert airline_checkin(flight) == flight.checkin_url
    for malicious in ["javascript:alert(1)", "http://example.com", "https://someone:password@example.com",
                      "https://example.com\\@other.com", "https://example.com\n/foo", "https://example.com:123/"]:
        assert not valid_checkin_url(malicious)
        flight.checkin_url = malicious
        assert airline_checkin(flight) is None


def test_full_form_accepts_schedule_and_checkin(app, client):
    with app.app_context():
        admin = make_user("admin@example.com", "admin")
        aid = admin.id
    login_as(client, aid)
    path = "/admin/event/add"
    data = make_event_data(csrf(client,path), schedule_title="Practice", schedule_location="Gym", schedule_notes="Bring shoes",
        flight_email="coach@example.com", flight_name="Coach", flight_departure_datetime="", flight_return_datetime="",
        flight_airline="Example Air", flight_bag_info="", flight_confirmation_code="", flight_departure_airport="JAX",
        flight_arrival_airport="MCO", flight_number="123", flight_travel_notes="", flight_checkin_url="javascript:alert(1)")
    assert client.post(path, data=data).status_code == 400
    data["flight_checkin_url"] = "https://carrier.example.com/check-in"
    assert client.post(path, data=data).status_code == 302
    with app.app_context():
        event = Event.query.one()
        assert event.event_days[0].title == "Practice"
        assert event.flights[0].checkin_url == data["flight_checkin_url"]


def test_preview_additive_migration_preserves_rows(app):
    eid, *_ = example(app)
    with app.app_context():
        db.session.remove()
        with db.engine.begin() as conn:
            for col in ["notes", "location", "title"]:
                conn.exec_driver_sql(f"ALTER TABLE event_days DROP COLUMN {col}")
            conn.exec_driver_sql("ALTER TABLE flight_info DROP COLUMN checkin_url")
        ensure_preview_schema()
        ensure_preview_schema()  # repeated startup
        assert {"title", "location", "notes"} <= {c["name"] for c in inspect(db.engine).get_columns("event_days")}
        event = db.session.get(Event, eid)
        assert len(event.event_days) == 1 and event.event_days[0].title is None
        assert event.flights[0].flight_confirmation_code == "PRIVATE"


def test_hero_tagline(client):
    response = client.get("/")
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'aria-label="What’s my itinerary again?"' in html
    assert 'journal-cutout' in html and 'journal-sign-heading' in html
    assert 'How it works</a>' not in html and 'Sample itinerary</a>' not in html
    assert 'href="/auth/login"' in html and 'href="/auth/register"' in html
    assert 'Example itinerary · demo data' in html
    assert 'Your next trip, <em>at a glance.</em>' in html
    assert 'Less organizing.' not in html
    assert 'id="sample"' in html and 'id="demo-packing-count"' in html
    for section in ("schedule", "flights", "stay", "packing"):
        assert f'aria-controls="panel-{section}"' in html
        assert f'id="panel-{section}"' in html
    assert b"plane.png" in response.data and b"scroll-quote" in response.data
