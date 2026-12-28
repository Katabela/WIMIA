from app.extensions import db
from app.models import Assignment, Event, Notification, User
from app.notifications import queue_notice
from tests.conftest import login_as
from tests.test_itineraries import csrf, make_event_data
from tests.test_security import make_user


def test_coordinator_pages_and_email_permissions(app, client):
    with app.app_context():
        admin = make_user("admin@example.com", "admin")
        manager = make_user("manager@example.com", "manager")
        other = make_user("other-manager@example.com", "manager")
        own_coach = make_user("own-coach@example.com")
        other_coach = make_user("other-coach@example.com")
        event = Event(name="My published event", location="Orlando", status="published", created_by=manager.id,
                      assignments=[Assignment(user_id=own_coach.id)])
        draft = Event(name="My private draft", location="Orlando", status="draft", created_by=manager.id)
        foreign_event = Event(name="Other published event", location="Boston", status="published", created_by=other.id,
                              assignments=[Assignment(user_id=other_coach.id)])
        foreign_draft = Event(name="Other private draft", location="Boston", status="draft", created_by=other.id)
        db.session.add_all([event, draft, foreign_event, foreign_draft]); db.session.flush()
        queue_notice(own_coach, "assigned", event)
        queue_notice(own_coach, "week", event)
        queue_notice(other_coach, "assigned", foreign_event)
        queue_notice(other_coach, "invite", requested_by_id=other.id)
        queue_notice(other_coach, "invite")  # old standalone invite, only admins can see it
        db.session.flush()
        Notification.query.filter_by(kind="week").one().state = "sent"
        db.session.commit()
        admin_id, manager_id, coach_id = admin.id, manager.id, own_coach.id

    login_as(client, manager_id)
    html = client.get("/admin/dashboard").get_data(as_text=True)
    assert "My published event" in html and "My private draft" not in html
    assert "Other published event" not in html
    assert "Published events" not in html and "Email delivery" not in html
    assert 'href="/admin/drafts"' in html and 'href="/admin/coaches"' in html and 'href="/admin/email"' in html
    assert 'class="paper-title">Manage events' in html
    html = client.get("/admin/drafts").get_data(as_text=True)
    assert "My private draft" in html and "Other private draft" not in html and "My published event" not in html
    html = client.get("/admin/coaches").get_data(as_text=True)
    assert "own-coach@example.com" in html and "other-coach@example.com" not in html
    assert "profile-avatar-lg" in html
    response = client.post("/admin/send-signup-link", data={"csrf_token": csrf(client, "/admin/send-signup-link"), "email": "new-invite@example.com"})
    assert response.status_code == 200
    with app.app_context():
        invitee = User.query.filter_by(email="new-invite@example.com").one()
        assert Notification.query.filter_by(user_id=invitee.id).one().requested_by_id == manager_id
    html = client.get("/admin/email").get_data(as_text=True)
    assert "own-coach@example.com" in html and "new-invite@example.com" in html
    assert "other-coach@example.com" not in html and "Other published event" not in html
    assert "Showing 3 notices" in html
    assert "Showing 1 notice" in client.get("/admin/email?status=sent").get_data(as_text=True)
    assert "Showing 2 notices" in client.get("/admin/email?status=queued").get_data(as_text=True)
    assert "No failed email notices yet." in client.get("/admin/email?status=failed").get_data(as_text=True)

    login_as(client, admin_id)
    html = client.get("/admin/email").get_data(as_text=True)
    assert "Showing 6 notices" in html and "other-coach@example.com" in html
    assert "Other private draft" in client.get("/admin/drafts").get_data(as_text=True)
    login_as(client, coach_id)
    for path in ("/admin/dashboard", "/admin/drafts", "/admin/coaches", "/admin/email"):
        assert client.get(path).status_code == 403
    assert b'href="/admin/email"' not in client.get("/dashboard").data
    assert b'class="paper-title">Welcome,' in client.get("/dashboard").data


def test_draft_crud_returns_to_drafts(app, client):
    with app.app_context():
        manager_id = make_user("manager@example.com", "manager").id
    login_as(client, manager_id)
    data = make_event_data(csrf(client, "/admin/event/add"), status="draft")
    response = client.post("/admin/event/add", data=data)
    assert response.status_code == 302 and response.headers["Location"].endswith("/admin/drafts")
    with app.app_context():
        event_id = Event.query.one().id
        assert Notification.query.count() == 0
    path = f"/admin/event/{event_id}/edit"
    assert 'href="/admin/drafts"' in client.get(path).get_data(as_text=True)
    response = client.post(f"/admin/event/{event_id}/delete", data={"csrf_token": csrf(client, "/admin/drafts")})
    assert response.status_code == 302 and response.headers["Location"].endswith("/admin/drafts")
    with app.app_context():
        assert db.session.get(Event, event_id) is None
