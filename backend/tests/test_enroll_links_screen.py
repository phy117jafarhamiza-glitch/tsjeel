"""عرض روابط التسجيل على الشاشة (format=json) مع أزرار واتساب، ورسالة واضحة عند عدم وجود طلبة."""
import base64
import io

from openpyxl import load_workbook

from tests.conftest import auth


def test_student_links_json(api, client):
    a = api.create_college("c1")
    s = api.structure(a["token"], n_students=2)
    h = auth(a["token"])
    r = client.post("/api/enroll-links/students?format=json", headers=h,
                    json={"stage_id": s["stage"]["id"], "message": "مرحباً {name} {oops}"})  # متغير مجهول لا يُسقط العملية
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["count"] == 2 and len(d["items"]) == 2
    it = d["items"][0]
    assert it["link"].startswith("http://testserver/enroll/")
    assert it["link"] in it["message"]                      # الرابط مضاف حتى لو غاب {link} من النص
    assert it["whatsapp"].startswith("https://wa.me/?text=")  # لا يوجد هاتف: مشاركة يختار فيها المحادثة
    # ملف Excel نفسه مضمّن ويحتوي الروابط ذاتها
    ws = load_workbook(io.BytesIO(base64.b64decode(d["xlsx_base64"]))).active
    assert {row[4] for row in ws.iter_rows(min_row=2, values_only=True)} == {i["link"] for i in d["items"]}
    # الرابط يعمل فعلاً
    assert client.get(f"/api/public/enroll/{it['link'].rsplit('/', 1)[1]}").status_code == 200


def test_group_link_json(api, client):
    a = api.create_college("c1")
    s = api.structure(a["token"], n_students=3)
    r = client.post("/api/enroll-links/group?format=json", headers=auth(a["token"]), json={"stage_id": s["stage"]["id"]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["link"].startswith("http://testserver/enroll/")
    assert len({i["pin"] for i in d["items"]}) == 3 and all(len(i["pin"]) == 6 for i in d["items"])


def test_no_students_gives_clear_error(api, client):
    a = api.create_college("c1")
    h = auth(a["token"])
    dep = client.post("/api/departments", headers=h, json={"name": "قسم"}).json()
    stage = client.post("/api/stages", headers=h, json={"department_id": dep["id"], "name": "الأولى"}).json()
    for path in ("/api/enroll-links/students?format=json", "/api/enroll-links/group?format=json"):
        r = client.post(path, headers=h, json={"stage_id": stage["id"]})
        assert r.status_code == 400 and "طلبة" in r.json()["detail"]
