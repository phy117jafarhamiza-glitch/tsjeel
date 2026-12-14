import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["ENV"] = "test"
os.environ["SUPERADMIN_USERNAME"] = "root"
os.environ["SUPERADMIN_PASSWORD"] = "RootPass123"
os.environ["LOGIN_RATE_LIMIT"] = "1000"
os.environ["STATIC_DIR"] = os.path.join(_tmp, "nostatic")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    from app.main import bootstrap_superadmin
    bootstrap_superadmin()
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def auth(token):
    return {"Authorization": f"Bearer {token}"}


class Api:
    """مساعد للاختبارات: ينشئ كليات ومستخدمين ويحتفظ بالرموز."""

    def __init__(self, client):
        self.c = client
        r = client.post("/api/auth/login", json={"username": "root", "password": "RootPass123"})
        assert r.status_code == 200, r.text
        self.root = r.json()["access_token"]

    def create_college(self, slug, name=None, max_students=5000):
        r = self.c.post("/api/super/colleges", headers=auth(self.root),
                        json={"name": name or f"كلية {slug}", "slug": slug, "max_students": max_students})
        assert r.status_code == 200, r.text
        data = r.json()
        # أول دخول ثم تغيير كلمة المرور
        r = self.c.post("/api/auth/login", json={"username": "admin", "password": data["temporary_password"],
                                                  "college_slug": slug})
        assert r.status_code == 200, r.text
        tok = r.json()["access_token"]
        r = self.c.post("/api/auth/change-password", headers=auth(tok),
                        json={"old_password": data["temporary_password"], "new_password": "AdminPass123"})
        assert r.status_code == 200, r.text
        data["token"] = tok
        return data

    def create_instructor(self, admin_token, slug, username="teacher"):
        r = self.c.post("/api/users", headers=auth(admin_token), json={"username": username, "full_name": "مدرس"})
        assert r.status_code == 200, r.text
        tmp = r.json()["temporary_password"]
        tok = self.c.post("/api/auth/login", json={"username": username, "password": tmp,
                                                   "college_slug": slug}).json()["access_token"]
        assert self.c.post("/api/auth/change-password", headers=auth(tok),
                           json={"old_password": tmp, "new_password": "TeachPass123"}).status_code == 200
        return r.json()["id"], tok

    def structure(self, tok, n_students=3, instructor_ids=()):
        h = auth(tok)
        dep = self.c.post("/api/departments", headers=h, json={"name": "قسم الحاسوب"}).json()
        stage = self.c.post("/api/stages", headers=h, json={"department_id": dep["id"], "name": "الأولى"}).json()
        subj = self.c.post("/api/subjects", headers=h, json={"name": "برمجة", "stage_id": stage["id"],
                                                             "instructor_ids": list(instructor_ids)}).json()
        students = []
        for i in range(n_students):
            r = self.c.post("/api/students", headers=h, json={"full_name": f"طالب {i}", "student_no": f"S{i:03d}",
                                                              "barcode": f"BC{i:03d}", "stage_id": stage["id"],
                                                              "group_name": "A"})
            assert r.status_code == 200, r.text
            students.append(r.json())
        r = self.c.post("/api/students/subjects", headers=h, json={"subject_id": subj["id"], "stage_id": stage["id"]})
        assert r.status_code == 200, r.text
        return {"dep": dep, "stage": stage, "subject": subj, "students": students}


@pytest.fixture
def api(client):
    return Api(client)
