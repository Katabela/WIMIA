from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse
import re
from werkzeug.datastructures import MultiDict
from app.extensions import db
from app.models import Assignment, Event, EventDay, FlightInfo, Notification, User, PackingCheck
from app.notifications import activation_token, queue_reminders, process_notifications, utcnow
from app.itineraries import email_links
from tests.conftest import login_as
from tests.test_security import make_user


def csrf(client, url):
    response = client.get(url)
    assert response.status_code == 200, response.get_data(as_text=True)
    return re.search(r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True)).group(1)


def make_event_data(token, **updates):
    soon = datetime.now() + timedelta(days=6)
    data = dict(csrf_token=token, name="Nationals", location="Orlando", coach_name="Coordinator",
                coach_email="lead@example.com", status="published", timezone="America/New_York",
                event_start_times=soon.strftime("%Y-%m-%dT09:00"), event_end_times=soon.strftime("%Y-%m-%dT17:00"),
                new_invite_email="coach@example.com", new_invite_name="New Coach",
                packing_list="Shoes\nPhoto ID")
    data.update(updates)
    return data


def test_public_home_and_auth_render(client):
    home = client.get("/")
    assert home.status_code == 200
    assert b"plane.png" in home.data and b"scroll-quote" in home.data
    for url in ("/auth/login", "/auth/register"):
        assert client.get(url).status_code == 200


def test_publish_invite_activate_checklist_and_contact(app, client):
    with app.app_context():
        admin = make_user("admin@example.com", "admin")
        admin_id = admin.id
    login_as(client, admin_id)
    form_url = "/admin/event/add"
    data = make_event_data(csrf(client, form_url))
    assert client.post(form_url, data=data).status_code == 302
    with app.app_context():
        event = Event.query.one()
        user = User.query.filter_by(email="coach@example.com").one()
        assert user.invite_pending
        assert event.assignments[0].user_id == user.id
        assert Notification.query.one().kind == "assigned"
        assert Notification.query.one().state == "pending"
        token = activation_token(user)
        event_id = event.id
        assert parse_qs(urlparse(email_links(event, user)["gmail"]).query)["to"] == ["lead@example.com"]
    coach = app.test_client()
    activation = f"/auth/activate/{token}"
    assert coach.post(activation, data=dict(csrf_token=csrf(coach, activation),
        fullname="Coach", password="strong password 123", confirm_password="strong password 123")).status_code == 302
    assert b"Nationals" in coach.get("/dashboard").data
    detail = f"/event/{event_id}"
    assert b"Ask a question" in coach.get(detail).data
    assert coach.post(detail+"/packing", data={"csrf_token": csrf(coach, detail), "items": "Shoes"}).status_code == 302
    with app.app_context():
        assert PackingCheck.query.one().item == "Shoes"
        assert not User.query.filter_by(email="coach@example.com").one().invite_pending
    assert app.test_client().get(activation).status_code == 302


def test_private_draft_then_publish_with_flights(app, client):
    with app.app_context():
        admin = make_user("admin@example.com", "admin")
        admin_id = admin.id
    login_as(client, admin_id)
    data = make_event_data(csrf(client, "/admin/event/add"), status="draft")
    fields = {"flight_email": ["coach@example.com","other@example.com"],
    "flight_name": ["Coach","Other"],"flight_departure_datetime":["",""],"flight_return_datetime":["",""],
    "flight_airline":["Delta","United"],"flight_bag_info":["carry-on","checked"],
    "flight_confirmation_code":["OWNCODE","OTHERCODE"],"flight_departure_airport":["JAX","BOS"],
    "flight_arrival_airport":["MCO","MCO"],"flight_number":["123","456"],"flight_travel_notes":["",""]}
    data.update(fields)
    assert client.post("/admin/event/add", data=data).status_code == 302
    with app.app_context():
        event=Event.query.one()
        event_id=event.id
        coach_id=event.assignments[0].user_id
        assert len(event.flights)==2
        assert Notification.query.count()==0
    coach=app.test_client()
    login_as(coach, coach_id)
    assert coach.get(f"/event/{event_id}").status_code==403
    edit=f"/admin/event/{event_id}/edit"
    response=client.get(edit)
    assert b"OWNCODE" in response.data and b"OTHERCODE" in response.data
    data.update(csrf_token=csrf(client,edit),status="published")
    assert client.post(edit,data=data).status_code==302
    detail=coach.get(f"/event/{event_id}")
    assert detail.status_code==200 and b"OWNCODE" in detail.data and b"OTHERCODE" not in detail.data


def test_manager_cannot_read_or_edit_other_manager_event(app, client):
    with app.app_context():
        manager=make_user("manager@example.com","manager")
        owner=make_user("owner@example.com","manager")
        event=Event(name="Private",location="NY",created_by=owner.id)
        db.session.add(event);db.session.commit()
        uid,eid=manager.id,event.id
    login_as(client,uid)
    assert client.get(f"/event/{eid}").status_code==403
    assert client.get(f"/admin/event/{eid}/edit").status_code==403


def test_reminder_queue_deduplicates_and_sends_only_assigned(app, monkeypatch):
    app.config["DOMAIN_URL"]="https://example.com"
    sent=[]
    monkeypatch.setattr("app.notifications.send_email", lambda *a,**kw: sent.append((a,kw)) or True)
    with app.app_context():
        user=make_user("coach@example.com")
        event=Event(name="Clinic",location="Orlando",timezone="UTC")
        start=utcnow()+timedelta(days=7)
        event.event_days=[EventDay(day_number=1,start_datetime=start,end_datetime=start+timedelta(hours=2))]
        event.assignments=[Assignment(user_id=user.id)]
        db.session.add(event);db.session.commit()
        queue_reminders();queue_reminders()
        assert Notification.query.count()==1
        process_notifications();process_notifications()
        assert len(sent)==1 and sent[0][0][0]=="coach@example.com"
        notice=Notification.query.one()
        assert notice.state=="sent"
        event.event_days[0].start_datetime=utcnow()+timedelta(days=1)
        db.session.commit()
        queue_reminders();process_notifications()
        assert len(sent)==2 and "tomorrow" in sent[1][0][1]


def test_failed_notification_is_retried(app, monkeypatch):
    app.config["DOMAIN_URL"]="https://example.com"
    from app.notifications import queue_notice
    monkeypatch.setattr("app.notifications.send_email", lambda *a,**kw: False)
    with app.app_context():
        coach=make_user("retry@example.com")
        coach.invite_pending=True
        queue_notice(coach,"invite")
        db.session.commit()
        process_notifications()
        notice=Notification.query.one()
        assert notice.state=="pending" and notice.attempts==1 and notice.sent_at is None
        notice.available_at=utcnow()-timedelta(minutes=1)
        db.session.commit()
        monkeypatch.setattr("app.notifications.send_email",lambda *a,**kw: True)
        process_notifications()
        assert Notification.query.one().state=="sent"


def test_cancelled_event_does_not_send_old_assignment(app, monkeypatch):
    app.config["DOMAIN_URL"]="https://example.com"
    from app.notifications import queue_notice
    sent=[]
    monkeypatch.setattr("app.notifications.send_email",lambda *a,**kw: sent.append(a) or True)
    with app.app_context():
        coach=make_user("cancel@example.com")
        event=Event(name="Cancelled clinic",location="Maine",status="cancelled")
        event.assignments=[Assignment(user_id=coach.id)]
        db.session.add(event);db.session.flush()
        queue_notice(coach,"assigned",event)
        queue_notice(coach,"cancelled",event)
        db.session.commit()
        process_notifications()
        assert len(sent)==1 and "cancelled" in sent[0][1].lower()
        assert {n.state for n in Notification.query.all()}=={"skipped","sent"}
