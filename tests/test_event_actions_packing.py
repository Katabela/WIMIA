from app.extensions import db
from app.models import Event, Notification, PackingCheck
from tests.conftest import login_as
from tests.test_itineraries import csrf
from tests.test_schedule_checkin import example


def test_cancel_action_in_editor_and_cancellation_notices(app, client):
    eid, owner, other, coach, stranger = example(app)
    login_as(client, owner)
    action = f"/admin/event/{eid}/delete"
    edit = f"/admin/event/{eid}/edit"
    assert f'action="{action}"' not in client.get("/admin/dashboard").get_data(as_text=True)
    html = client.get(edit).get_data(as_text=True)
    assert 'id="cancel-event"' in html and f'action="{action}"' in html
    assert "Cancel this event and notify all assigned coaches?" in html
    token = csrf(client, edit)
    login_as(client, coach)
    assert client.get(edit).status_code == 403
    assert client.post(action, data={"csrf_token": csrf(client, f"/event/{eid}")}).status_code == 403
    login_as(client, owner)
    response = client.post(action, data={"csrf_token": csrf(client, edit)})
    assert response.status_code == 302
    with app.app_context():
        assert db.session.get(Event, eid).status == "cancelled"
        notice = Notification.query.one()
        assert notice.kind == "cancelled" and notice.user_id == coach
    assert 'id="cancel-event"' not in client.get(edit).get_data(as_text=True)


def test_packing_for_coordinators_and_coaches(app, client):
    eid, owner, other, coach, stranger = example(app)
    path = f"/event/{eid}"
    with app.app_context():
        event = db.session.get(Event, eid)
        event.packing_list = "Shoes\nPhoto ID\nCharger\nTraining uniform"
        db.session.add(PackingCheck(event_id=eid, user_id=owner, item="Removed old item"))
        db.session.commit()
    login_as(client, owner)
    html = client.get(path).get_data(as_text=True)
    assert "Your personal checklist" in html
    assert 'data-packing-form' in html
    assert 'value="0" max="4"' in html  # stale removed items do not count
    assert 'type="checkbox" name="items" value="Shoes"' in html
    token = csrf(client, path)
    result = client.post(path + "/packing", data={"csrf_token": token, "items": ["Photo ID", "Charger"]},
                         headers={"Accept": "application/json"})
    assert result.status_code == 200
    assert result.json == {"saved": True, "checked": 2, "total": 4}
    assert 'value="2" max="4"' in client.get(path).get_data(as_text=True)
    with app.app_context():
        assert {c.item for c in PackingCheck.query.filter_by(event_id=eid, user_id=owner)} == {"Photo ID", "Charger"}
        assert {c.item for c in PackingCheck.query.filter_by(event_id=eid, user_id=coach)} == {"Shoes"}
    assert client.post(path + "/packing", data={"csrf_token": token, "items": "Not a packing item"},
                       headers={"Accept": "application/json"}).status_code == 400
    login_as(client, coach)
    html = client.get(path).get_data(as_text=True)
    assert 'value="1" max="4"' in html
    assert client.post(path + "/packing", data={"csrf_token": csrf(client, path), "items": ["Shoes", "Training uniform"]}).status_code == 302
    assert 'value="2" max="4"' in client.get(path).get_data(as_text=True)
    for uid in (other, stranger):
        login_as(client, uid)
        assert client.get(path).status_code == 403
        token = csrf(client, "/dashboard") if uid == stranger else csrf(client, "/admin/dashboard")
        assert client.post(path + "/packing", data={"csrf_token": token, "items": "Shoes"}).status_code == 403
    login_as(client, owner)
    token = csrf(client, path)
    with app.app_context():
        db.session.get(Event, eid).status = "draft"
        db.session.commit()
    assert "data-packing-form" in client.get(path).get_data(as_text=True)
    assert client.post(path + "/packing", data={"csrf_token": token}).status_code == 302
    with app.app_context():
        assert PackingCheck.query.filter_by(event_id=eid, user_id=owner).count() == 0
        db.session.get(Event, eid).status = "cancelled"
        db.session.commit()
    html = client.get(path).get_data(as_text=True)
    assert "data-packing-form" not in html and 'type="checkbox" disabled' in html
    assert client.post(path + "/packing", data={"csrf_token": token, "items": "Shoes"}).status_code == 403
