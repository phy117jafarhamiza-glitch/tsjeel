"""الصلاحيات وتسجيل الدخول."""
from urllib.parse import parse_qs, urlparse

from tests.conftest import auth


def test_must_change_password_first(api, client):
    r = client.post("/api/super/colleges", headers=auth(api.root), json={"name": "كلية", "slug": "c1"}).json()
    tok = client.post("/api/auth/login", json={"username": "admin", "password": r["temporary_password"],
                                               "college_slug": "c1"}).json()["access_token"]
    assert client.get("/api/students", headers=auth(tok)).status_code == 403
    assert client.get("/api/auth/me", headers=auth(tok)).json()["must_change_password"] is True
    weak = client.post("/api/auth/change-password", headers=auth(tok),
                       json={"old_password": r["temporary_password"], "new_password": "123"})
    assert weak.status_code == 400


def test_wrong_password_and_wrong_college(api, client):
    a = api.create_college("c1")
    api.create_college("c2")
    assert client.post("/api/auth/login", json={"username": "admin", "password": "bad",
                                                "college_slug": "c1"}).status_code == 401
    # كلمة مرور صحيحة لكن من رابط كلية أخرى (اسم المستخدم admin موجود في الكليتين بكلمات مختلفة)
    ok = client.post("/api/auth/login", json={"username": "admin", "password": "AdminPass123", "college_slug": "c2"})
    assert ok.status_code == 200
    me = client.get("/api/auth/me", headers=auth(ok.json()["access_token"])).json()
    assert me["college"]["slug"] == "c2"
    assert client.post("/api/auth/login", json={"username": "admin", "password": "AdminPass123",
                                                "college_slug": "nope"}).status_code == 401


def test_setup_link(api, client):
    r = client.post("/api/super/colleges", headers=auth(api.root), json={"name": "كلية", "slug": "c1"}).json()
    token = parse_qs(urlparse(r["setup_link"]).query)["token"][0]
    assert client.get("/api/auth/college/c1").json()["name"] == "كلية"
    res = client.post("/api/auth/setup", json={"token": token, "new_password": "NewPass123"})
    assert res.status_code == 200
    tok = res.json()["access_token"]
    assert client.get("/api/departments", headers=auth(tok)).status_code == 200
    # الرابط لمرة واحدة
    assert client.post("/api/auth/setup", json={"token": token, "new_password": "NewPass456"}).status_code == 400


def test_suspended_college_blocked(api, client):
    a = api.create_college("c1")
    cid = a["college"]["id"]
    assert client.patch(f"/api/super/colleges/{cid}", headers=auth(api.root), json={"is_active": False}).status_code == 200
    assert client.get("/api/departments", headers=auth(a["token"])).status_code == 403
    assert client.post("/api/auth/login", json={"username": "admin", "password": "AdminPass123",
                                                "college_slug": "c1"}).status_code == 403


def test_roles(api, client):
    a = api.create_college("c1")
    _, t = api.create_instructor(a["token"], "c1")
    assert client.get("/api/super/colleges", headers=auth(a["token"])).status_code == 403
    assert client.get("/api/super/colleges", headers=auth(t)).status_code == 403
    assert client.put("/api/settings", headers=auth(t), json={"absence_limit_count": 1}).status_code == 403
    assert client.get("/api/students").status_code == 401
    assert client.get("/api/students", headers=auth("garbage")).status_code == 401


def test_refresh_rotation(api, client):
    api.create_college("c1")
    r = client.post("/api/auth/login", json={"username": "admin", "password": "AdminPass123", "college_slug": "c1"})
    assert "att_refresh" in r.cookies
    r2 = client.post("/api/auth/refresh")
    assert r2.status_code == 200 and r2.json()["access_token"]
    old = r.cookies["att_refresh"]
    client.cookies.clear()
    client.cookies.set("att_refresh", old)
    assert client.post("/api/auth/refresh").status_code == 401  # الرمز القديم أُلغي
    client.cookies.clear()
    assert client.post("/api/auth/refresh").status_code == 401


def test_rate_limit(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "login_rate_limit", 3)
    codes = [client.post("/api/auth/login", json={"username": "x", "password": "y"}).status_code for _ in range(5)]
    assert codes[:3] == [401] * 3 and codes[3:] == [429, 429]


def test_student_capacity_limit(api, client):
    a = api.create_college("c1", max_students=2)
    h = auth(a["token"])
    for i in range(2):
        assert client.post("/api/students", headers=h, json={"full_name": f"ط {i}", "student_no": str(i)}).status_code == 200
    assert client.post("/api/students", headers=h, json={"full_name": "ط 3", "student_no": "3"}).status_code == 403
