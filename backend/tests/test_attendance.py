"""الجلسات، المسح بالباركود، منع التكرار، المزامنة بدون إنترنت، التصحيح اليدوي."""
import datetime as dt

from app.db import SessionLocal
from app.models import AttendanceRecord, LectureSession
from app.tenancy import set_tenant
from tests.conftest import auth


def setup(api, client, n=3):
    a = api.create_college("c1")
    s = api.structure(a["token"], n_students=n)
    h = auth(a["token"])
    sess = client.post("/api/sessions", headers=h, json={"subject_id": s["subject"]["id"]}).json()
    return a, s, h, sess


def test_scan_flow_and_duplicates(api, client):
    a, s, h, sess = setup(api, client)
    url = f"/api/sessions/{sess['id']}/scan"
    r = client.post(url, headers=h, json={"code": "BC000"}).json()
    assert r["result"] == "recorded" and r["student"]["full_name"] == "طالب 0"
    assert client.post(url, headers=h, json={"code": "BC000"}).json()["result"] == "duplicate"
    assert client.post(url, headers=h, json={"code": "S001"}).json()["result"] == "recorded"  # الرقم الجامعي يعمل أيضاً
    assert client.post(url, headers=h, json={"code": "NOPE"}).json()["result"] == "unknown"
    # طالب غير مسجّل بالمادة
    client.post("/api/students", headers=h, json={"full_name": "خارجي", "student_no": "X9", "barcode": "OUT"})
    assert client.post(url, headers=h, json={"code": "OUT"}).json()["result"] == "not_enrolled"
    roster = client.get(f"/api/sessions/{sess['id']}/roster", headers=h).json()["students"]
    assert sum(1 for x in roster if x["status"] == "present") == 2


def test_closed_session(api, client):
    a, s, h, sess = setup(api, client)
    client.post(f"/api/sessions/{sess['id']}/close", headers=h)
    assert client.post(f"/api/sessions/{sess['id']}/scan", headers=h, json={"code": "BC000"}).json()["result"] == "closed"
    # تمديد/إعادة فتح
    client.patch(f"/api/sessions/{sess['id']}", headers=h, json={"extend_minutes": 10})
    assert client.post(f"/api/sessions/{sess['id']}/scan", headers=h, json={"code": "BC000"}).json()["result"] == "recorded"


def test_offline_sync_idempotent(api, client):
    a, s, h, sess = setup(api, client)
    now = dt.datetime.now(dt.timezone.utc)
    items = [{"code": "BC000", "client_uuid": "u1", "scanned_at": now.isoformat()},
             {"code": "BC001", "client_uuid": "u2", "scanned_at": now.isoformat()},
             {"code": "BC001", "client_uuid": "u3", "scanned_at": now.isoformat()}]
    # الجلسة أُغلقت قبل عودة الإنترنت، لكن المسح تم أثناءها => يُقبل
    client.post(f"/api/sessions/{sess['id']}/close", headers=h)
    db = SessionLocal()
    set_tenant(db, a["college"]["id"])
    ls = db.get(LectureSession, sess["id"])
    ls.closes_at = ls.closes_at + dt.timedelta(minutes=1)
    db.commit()
    db.close()
    r = client.post(f"/api/sessions/{sess['id']}/sync", headers=h, json={"items": items}).json()["results"]
    assert [x["result"] for x in r] == ["recorded", "recorded", "duplicate"]
    r2 = client.post(f"/api/sessions/{sess['id']}/sync", headers=h, json={"items": items}).json()["results"]
    assert all(x["result"] == "duplicate" for x in r2)
    db = SessionLocal()
    set_tenant(db, a["college"]["id"])
    assert db.query(AttendanceRecord).count() == 2
    db.close()


def test_manual_correction_audited(api, client):
    a, s, h, sess = setup(api, client)
    sid = s["students"][2]["id"]
    url = f"/api/sessions/{sess['id']}/records/{sid}"
    assert client.put(url, headers=h, json={"status": "excused", "note": "مرض"}).status_code == 200
    assert client.put(url, headers=h, json={"status": "late"}).status_code == 200
    assert client.put(url, headers=h, json={"status": None}).status_code == 200
    logs = [x for x in client.get("/api/audit", headers=h, params={"action": "attendance_changed"}).json()["items"]]
    assert [(x["details"]["from"], x["details"]["to"]) for x in reversed(logs)] == [
        (None, "excused"), ("excused", "late"), ("late", None)]
    assert all(x["actor"] == "admin" for x in logs)


def test_late_auto(api, client):
    a, s, h, sess = setup(api, client)
    client.put("/api/settings", headers=h, json={"late_after_minutes": 10})
    db = SessionLocal()
    set_tenant(db, a["college"]["id"])
    ls = db.get(LectureSession, sess["id"])
    ls.opened_at = ls.opened_at - dt.timedelta(minutes=30)
    db.commit()
    db.close()
    r = client.post(f"/api/sessions/{sess['id']}/scan", headers=h, json={"code": "BC000"}).json()
    assert r["record"]["status"] == "late"


def test_instructor_flow(api, client):
    a = api.create_college("c1")
    tid, tt = api.create_instructor(a["token"], "c1")
    s = api.structure(a["token"], instructor_ids=[tid])
    th = auth(tt)
    sess = client.post("/api/sessions", headers=th, json={"subject_id": s["subject"]["id"], "lecture_no": 2}).json()
    assert client.post(f"/api/sessions/{sess['id']}/scan", headers=th, json={"code": "BC000"}).json()["result"] == "recorded"
    lst = client.get("/api/sessions", headers=th).json()
    assert len(lst) == 1 and lst[0]["present_count"] == 1
