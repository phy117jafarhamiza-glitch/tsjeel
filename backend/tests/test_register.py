"""صفحة إنشاء الحساب: كلية جديدة + مدير بكلمة مرور يختارها."""
from app.config import get_settings
from tests.conftest import auth

GOOD = {"college_name": "كلية التربية", "college_slug": "edu", "full_name": "مدير التربية",
        "username": "manager", "password": "MyPass2026"}


def test_register_then_login(client):
    assert client.get("/api/auth/options").json()["allow_registration"] is True
    r = client.post("/api/auth/register", json=GOOD)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["user"]["role"] == "college_admin" and d["user"]["must_change_password"] is False
    assert d["user"]["college"]["slug"] == "edu"
    # الحساب يعمل مباشرة، وكلمة المرور هي التي اختارها المستخدم
    assert client.get("/api/departments", headers=auth(d["access_token"])).status_code == 200
    ok = client.post("/api/auth/login", json={"username": "manager", "password": "MyPass2026", "college_slug": "edu"})
    assert ok.status_code == 200


def test_register_validation(client):
    assert client.post("/api/auth/register", json={**GOOD, "password": "123"}).status_code == 400
    assert client.post("/api/auth/register", json={**GOOD, "college_slug": "كلية"}).status_code == 400
    assert client.post("/api/auth/register", json={**GOOD, "username": "a b"}).status_code == 400
    assert client.post("/api/auth/register", json=GOOD).status_code == 200
    assert client.post("/api/auth/register", json=GOOD).status_code == 409  # الرمز مستخدم


def test_register_with_email_and_login_without_code(client):
    body = {"college_name": "كلية", "full_name": "مستخدم", "username": "Someone@Example.com", "password": "MyPass2026"}
    r = client.post("/api/auth/register", json=body)
    assert r.status_code == 200, r.text
    assert r.json()["user"]["college"]["slug"].startswith("college-")  # الرمز يُولَّد تلقائياً
    # الدخول بالبريد وحده دون رمز الكلية، وبغضّ النظر عن حالة الأحرف
    ok = client.post("/api/auth/login", json={"username": "someone@example.com", "password": "MyPass2026"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["user"]["role"] == "college_admin"
    assert client.post("/api/auth/login", json={"username": "someone@example.com", "password": "Wrong2026"}).status_code == 401
    # اسم المستخدم فريد على مستوى النظام
    assert client.post("/api/auth/register", json={**body, "username": "someone@example.com"}).status_code == 409


def test_login_without_code_ambiguous(api, client):
    api.create_college("c1")
    api.create_college("c2")  # "admin" موجود في كليتين
    r = client.post("/api/auth/login", json={"username": "admin", "password": "AdminPass123"})
    assert r.status_code == 400 and "رمز الكلية" in r.json()["detail"]


def test_register_is_isolated(api, client):
    other = api.create_college("c1")
    api.structure(other["token"], n_students=2)
    tok = client.post("/api/auth/register", json=GOOD).json()["access_token"]
    assert client.get("/api/students", headers=auth(tok)).json()["total"] == 0


def test_register_disabled(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_registration", False)
    assert client.get("/api/auth/options").json()["allow_registration"] is False
    assert client.post("/api/auth/register", json=GOOD).status_code == 403
