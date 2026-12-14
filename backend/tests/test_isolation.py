"""اختبارات العزل التام بين الكليات — الأهم في النظام."""
import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.models import Student
from app.tenancy import TenantViolation, set_tenant
from tests.conftest import auth


@pytest.fixture
def two(api):
    a = api.create_college("college-a")
    b = api.create_college("college-b")
    sa = api.structure(a["token"])
    sb = api.structure(b["token"])
    return api, a, b, sa, sb


def test_lists_only_show_own_college(two, client):
    api, a, b, sa, sb = two
    ra = client.get("/api/students", headers=auth(a["token"])).json()
    rb = client.get("/api/students", headers=auth(b["token"])).json()
    ids_a = {s["id"] for s in ra["items"]}
    ids_b = {s["id"] for s in rb["items"]}
    assert ids_a and ids_b and not (ids_a & ids_b)
    subj_a = client.get("/api/subjects", headers=auth(a["token"])).json()
    assert [s["id"] for s in subj_a] == [sa["subject"]["id"]]


@pytest.mark.parametrize("method,path", [
    ("put", "/api/students/{sid}"), ("delete", "/api/students/{sid}"),
    ("delete", "/api/students/{sid}/biometrics"), ("get", "/api/subjects/{subj}"),
    ("put", "/api/subjects/{subj}"), ("delete", "/api/subjects/{subj}"),
    ("get", "/api/reports/subject/{subj}"), ("get", "/api/reports/subject/{subj}/export?fmt=sis"),
    ("delete", "/api/departments/{dep}"), ("delete", "/api/stages/{stage}"),
])
def test_cannot_touch_other_college_objects(two, client, method, path):
    api, a, b, sa, sb = two
    url = path.format(sid=sa["students"][0]["id"], subj=sa["subject"]["id"], dep=sa["dep"]["id"],
                      stage=sa["stage"]["id"])
    body = {"full_name": "x y", "student_no": "Z1", "name": "x", "stage_id": sb["stage"]["id"]}
    kwargs = {"json": body} if method == "put" else {}
    r = getattr(client, method)(url, headers=auth(b["token"]), **kwargs)
    assert r.status_code in (403, 404), (url, r.status_code, r.text)
    # والبيانات الأصلية لم تتغير
    st = client.get("/api/students", headers=auth(a["token"]), params={"q": "S000"}).json()["items"]
    assert st and st[0]["full_name"] == "طالب 0"


def test_cannot_use_other_college_ids_in_payloads(two, client):
    api, a, b, sa, sb = two
    hb = auth(b["token"])
    # إنشاء مادة في مرحلة تابعة لكلية أخرى
    assert client.post("/api/subjects", headers=hb, json={"name": "x", "stage_id": sa["stage"]["id"]}).status_code == 404
    # ربط طلبة كلية أخرى بمادة
    r = client.post("/api/students/subjects", headers=hb, json={"subject_id": sb["subject"]["id"],
                                                                "student_ids": [s["id"] for s in sa["students"]]})
    assert r.status_code == 200 and r.json()["changed"] == 0
    # إسناد مدرّس من كلية أخرى
    t_id, _ = api.create_instructor(a["token"], "college-a")
    r = client.put(f"/api/subjects/{sb['subject']['id']}", headers=hb,
                   json={"name": "برمجة", "stage_id": sb["stage"]["id"], "instructor_ids": [t_id]})
    assert r.status_code == 400
    # فتح جلسة لمادة كلية أخرى
    assert client.post("/api/sessions", headers=hb, json={"subject_id": sa["subject"]["id"]}).status_code == 404


def test_scan_other_college_barcode_is_unknown(two, client):
    api, a, b, sa, sb = two
    hb = auth(b["token"])
    sess = client.post("/api/sessions", headers=hb, json={"subject_id": sb["subject"]["id"]}).json()
    # الباركود BC000 موجود في الكليتين — يجب أن يُطابق طالب كلية B فقط
    r = client.post(f"/api/sessions/{sess['id']}/scan", headers=hb, json={"code": "BC000"}).json()
    assert r["result"] == "recorded" and r["student"]["id"] == sb["students"][0]["id"]
    # وطلبة A لا يظهرون في سجل/تقرير B
    sa_sess = client.post("/api/sessions", headers=auth(a["token"]), json={"subject_id": sa["subject"]["id"]}).json()
    assert client.get(f"/api/sessions/{sa_sess['id']}/roster", headers=hb).status_code == 404
    assert client.post(f"/api/sessions/{sa_sess['id']}/scan", headers=hb, json={"code": "BC001"}).status_code == 404


def test_users_isolated(two, client):
    api, a, b, sa, sb = two
    users_b = client.get("/api/users", headers=auth(b["token"])).json()
    assert all(u["username"] == "admin" for u in users_b) and len(users_b) == 1
    a_admin_id = client.get("/api/auth/me", headers=auth(a["token"])).json()["id"]
    assert client.patch(f"/api/users/{a_admin_id}", headers=auth(b["token"]),
                        json={"is_active": False}).status_code == 404
    assert client.post(f"/api/users/{a_admin_id}/reset-password", headers=auth(b["token"])).status_code == 404


def test_audit_isolated(two, client):
    api, a, b, sa, sb = two
    assert client.delete(f"/api/students/{sa['students'][0]['id']}", headers=auth(a["token"])).status_code == 200
    logs_a = client.get("/api/audit", headers=auth(a["token"])).json()["items"]
    logs_b = client.get("/api/audit", headers=auth(b["token"])).json()["items"]
    assert "student_deleted" in {x["action"] for x in logs_a}
    assert "student_deleted" not in {x["action"] for x in logs_b}
    assert not ({x["id"] for x in logs_a} & {x["id"] for x in logs_b})


def test_superadmin_cannot_read_student_details(two, client, api):
    root = auth(api.root)
    assert client.get("/api/students", headers=root).status_code == 403
    assert client.get(f"/api/reports/subject/1", headers=root).status_code == 403
    cols = client.get("/api/super/colleges", headers=root).json()
    assert {c["slug"] for c in cols} == {"college-a", "college-b"}
    assert all(c["stats"]["students"] == 3 for c in cols)
    # لا يحتوي الرد على أي بيانات طلبة — أعداد فقط
    assert set(cols[0]) == {"id", "name", "slug", "is_active", "max_students", "created_at", "link", "stats"}
    assert all(isinstance(v, int) for v in cols[0]["stats"].values())


def test_orm_guard_fail_closed(two):
    """طبقة ORM نفسها: بدون سياق كلية لا تُعاد أي بيانات، ولا يمكن الكتابة لكلية أخرى."""
    api, a, b, sa, sb = two
    db = SessionLocal()
    try:
        assert db.scalars(select(Student)).all() == []  # بلا سياق => لا شيء
        set_tenant(db, a["college"]["id"])
        names = db.scalars(select(Student.college_id)).all()
        assert names and set(names) == {a["college"]["id"]}
        db.add(Student(college_id=b["college"]["id"], full_name="x", student_no="X", barcode="X"))
        with pytest.raises(TenantViolation):
            db.flush()
        db.rollback()
        set_tenant(db, None)
        db.add(Student(college_id=a["college"]["id"], full_name="x", student_no="X", barcode="X"))
        with pytest.raises(TenantViolation):
            db.flush()
    finally:
        db.rollback()
        db.close()


def test_instructor_sees_only_assigned_subjects(api, client):
    a = api.create_college("college-a")
    t_id, t_tok = api.create_instructor(a["token"], "college-a")
    s1 = api.structure(a["token"], instructor_ids=[t_id])
    h = auth(a["token"])
    other = client.post("/api/subjects", headers=h, json={"name": "رياضيات", "stage_id": s1["stage"]["id"]}).json()
    th = auth(t_tok)
    names = [s["name"] for s in client.get("/api/subjects", headers=th).json()]
    assert names == ["برمجة"]
    assert client.get(f"/api/reports/subject/{other['id']}", headers=th).status_code == 404
    assert client.post("/api/sessions", headers=th, json={"subject_id": other["id"]}).status_code == 404
    # المدرّس لا يستطيع إدارة الطلبة أو المواد
    assert client.post("/api/subjects", headers=th, json={"name": "x", "stage_id": s1["stage"]["id"]}).status_code == 403
    assert client.delete(f"/api/students/{s1['students'][0]['id']}", headers=th).status_code == 403
    assert client.get("/api/users", headers=th).status_code == 403
