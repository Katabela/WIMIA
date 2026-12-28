from datetime import date, datetime, timedelta
from io import BytesIO
from PIL import Image

from app.extensions import db
from app.models import Assignment, Event, EventDay, FlightInfo, User
from app.preview_schema import ensure_preview_schema
from tests.conftest import login_as
from tests.test_itineraries import csrf
from tests.test_security import make_user


def setup_people(app):
    with app.app_context():
        admin = make_user("admin@example.com", "admin")
        manager = make_user("manager@example.com", "manager")
        unrelated_manager = make_user("other-manager@example.com", "manager")
        coach = make_user("coach@example.com")
        coach.fullname = "Jordan Lee"
        other = make_user("other@example.com")
        event = Event(name="Orlando Clinic", location="Orlando", created_by=manager.id)
        event.assignments = [Assignment(user_id=coach.id)]
        event.event_days = [EventDay(day_number=1, start_datetime=datetime(2027,1,9,9), end_datetime=datetime(2027,1,9,11),
                                     title="Training",location="Main gym",notes="Bring shoes\nMeet at reception")]
        event.flights = [FlightInfo(email=coach.email, flight_confirmation_code="DONOTSHARE")]
        db.session.add(event)
        db.session.commit()
        return admin.id, manager.id, unrelated_manager.id, coach.id, other.id, event.id


def png_photo():
    output = BytesIO()
    image = Image.new("RGB", (800, 500), (92, 42, 162))
    exif = image.getexif()
    exif[270] = "Private metadata"
    image.save(output, "JPEG", exif=exif)
    output.seek(0)
    return output


def test_profile_prompt_initials_and_persistent_dismissal(app, client):
    aid,mid,unrelated,cid,oid,eid = setup_people(app)
    login_as(client, aid)
    response=client.get("/admin/dashboard")
    assert b"Set up your account" in response.data
    assert b"JL" in response.data and b"1 assigned coach" in response.data
    login_as(client, cid)
    assert b"Set up your account" in client.get("/dashboard").data
    assert b"Set up your account" in client.get(f"/event/{eid}").data
    response=client.post("/profile/dismiss-setup",data={"csrf_token":csrf(client,"/dashboard"),"next":f"/event/{eid}"})
    assert response.status_code==302 and response.headers["Location"].endswith(f"/event/{eid}")
    assert b"Set up your account" not in client.get("/dashboard").data
    login_as(client, cid)
    assert b"Set up your account" not in client.get("/dashboard").data
    with app.app_context():
        user=db.session.get(User,cid)
        assert user.profile_prompt_dismissed and not user.profile_photo_version


def test_photo_and_dob_are_saved_private_and_removable(app, client):
    aid,mid,unrelated,cid,oid,eid = setup_people(app)
    login_as(client,cid)
    assert b"Date of birth (optional)" in client.get("/settings").data
    response=client.post("/update_profile",data={"csrf_token":csrf(client,"/settings"),
        "fullname":"Jordan Lee","date_of_birth":"1995-08-12","profile_photo":(png_photo(),"portrait.jpg"),
        "setup":"1","next":f"/event/{eid}"},content_type="multipart/form-data")
    assert response.status_code==302 and response.headers["Location"].endswith(f"/event/{eid}")
    with app.app_context():
        user=db.session.get(User,cid)
        assert user.date_of_birth==date(1995,8,12)
        assert user.initials=="JL" and user.profile_prompt_dismissed
        old_version=user.profile_photo_version
        with Image.open(BytesIO(user.profile_photo)) as image:
            assert image.format=="JPEG" and image.size==(384,384)
            assert not image.getexif()
    photo=f"/profile-photo/{cid}/{old_version}"
    response=client.get(photo)
    assert response.status_code==200 and response.mimetype=="image/jpeg" and "no-store" in response.headers["Cache-Control"]
    assert b"1995-08-12" in client.get("/settings").data
    assert b"1995-08-12" not in client.get(f"/event/{eid}").data
    for viewer in (aid,mid):
        login_as(client,viewer)
        response=client.get("/admin/dashboard")
        assert photo.encode() in response.data and b"1995-08-12" not in response.data
        assert client.get(photo).status_code==200
    for viewer in (unrelated,oid):
        login_as(client,viewer)
        assert client.get(photo).status_code==404
    assert app.test_client().get(photo).status_code==302
    login_as(client,cid)
    result=client.post("/update_profile",data={"csrf_token":csrf(client,"/settings"),"fullname":"Jordan Lee",
                 "date_of_birth":"","remove_photo":"on"})
    assert result.status_code==302
    assert client.get(photo).status_code==404
    with app.app_context():
        user=db.session.get(User,cid)
        assert user.date_of_birth is None and user.profile_photo is None and user.profile_photo_version is None


def test_invalid_upload_and_future_birth_date_do_not_save(app,client):
    *_,cid,oid,eid=setup_people(app)
    login_as(client,cid)
    for data in [
        {"profile_photo":(BytesIO(b"<svg></svg>"),"photo.svg")},
        {"date_of_birth":(date.today()+timedelta(days=2)).isoformat()},
        {"profile_photo":(BytesIO(b"x"*(5*1024*1024+1)),"big.jpg")},
    ]:
        post={"csrf_token":csrf(client,"/settings"),"fullname":"Unexpected change","date_of_birth":""}
        post.update(data)
        response=client.post("/update_profile",data=post,content_type="multipart/form-data")
        assert response.status_code==400
    with app.app_context():
        user=db.session.get(User,cid)
        assert user.fullname=="Jordan Lee" and not user.profile_photo_version and not user.profile_prompt_dismissed
    result=client.post("/profile/dismiss-setup",data={"csrf_token":csrf(client,"/dashboard"),"next":"//evil.example"})
    assert result.status_code==302 and result.headers["Location"].endswith("/dashboard")


def test_notes_download_and_access_permissions(app,client):
    aid,mid,unrelated,cid,oid,eid=setup_people(app)
    login_as(client,cid)
    uri=f"/event/{eid}"
    page=client.get(uri)
    assert b"Share to Notes" in page.data and b"Copy for Notes" in page.data and b"Notes-ready text" in page.data
    response=client.get(uri+"/schedule/notes")
    assert response.status_code==200 and response.mimetype=="text/plain"
    assert "attachment" in response.headers["Content-Disposition"]
    t=response.data.decode("utf-8")
    assert "Training" in t and "9:00 AM" in t and "Main gym" in t and "Meet at reception" in t
    assert "DONOTSHARE" not in t and "Offline copy" in t
    assert "no-store" in response.headers["Cache-Control"]
    login_as(client,oid)
    assert client.get(uri+"/schedule/notes").status_code==403
    login_as(client,unrelated)
    assert client.get(uri+"/schedule/notes").status_code==403
    login_as(client,mid)
    assert client.get(uri+"/schedule/notes").status_code==200


def test_additive_profile_migration_preserves_users(app):
    _,_,_,cid,_,_=setup_people(app)
    with app.app_context():
        db.session.remove()
        with db.engine.begin() as conn:
            for col in ["profile_prompt_dismissed","profile_photo_version","profile_photo","date_of_birth"]:
                conn.exec_driver_sql(f"ALTER TABLE users DROP COLUMN {col}")
        ensure_preview_schema()
        ensure_preview_schema()
        user=db.session.get(User,cid)
        assert user.fullname=="Jordan Lee" and not user.profile_prompt_dismissed
        assert user.date_of_birth is None and user.profile_photo_version is None
