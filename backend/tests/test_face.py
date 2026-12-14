"""بصمة الوجه: الروابط، التسجيل المشفّر، الحضور الذاتي مع QR ديناميكي وحيوية، ووضع Kiosk."""
import io

import numpy as np
from openpyxl import load_workbook
from sqlalchemy import select

from app.db import SessionLocal
from app.models import FaceTemplate
from app.security import current_window, session_qr_code
from app.tenancy import set_tenant
from tests.conftest import auth

rng = np.random.default_rng(42)
DIM = 1024


def person():
    v = rng.normal(size=DIM)
    return v / np.linalg.norm(v)


def sample(base, noise=0.25):
    v = base + rng.normal(size=DIM) * noise / np.sqrt(DIM) * 3
    return (v / np.linalg.norm(v)).tolist()


LIVE = {"real": 0.9, "live": 0.9, "steps": [{"step": "turn_left"}, {"step": "turn_right"}, {"step": "blink"}]}


def links_for(client, h, student_ids):
    r = client.post("/api/enroll-links/students", headers=h, json={"student_ids": student_ids})
    assert r.status_code == 200, r.text
    ws = load_workbook(io.BytesIO(r.content)).active
    rows = list(ws.iter_rows(min_row=2, values_only=True))
    return {row[1]: row[4].rsplit("/", 1)[1] for row in rows}, rows


def enroll(client, token, faces):
    info = client.get(f"/api/public/enroll/{token}")
    assert info.status_code == 200, info.text
    return client.post(f"/api/public/enroll/{token}/submit", json={
        "ticket": info.json()["ticket"], "consent": True, "samples": faces, "liveness": LIVE, "device_id": "dev1"})


def setup(api, client, n=3):
    a = api.create_college("c1")
    s = api.structure(a["token"], n_students=n)
    return a, s, auth(a["token"])


def test_enrollment_link_flow_encrypted(api, client):
    a, s, h = setup(api, client)
    p0 = person()
    tokens, rows = links_for(client, h, [s["students"][0]["id"]])
    assert "S000" in tokens and rows[0][5].startswith("عزيزي الطالب")
    tok = tokens["S000"]
    # بدون موافقة
    info = client.get(f"/api/public/enroll/{tok}").json()
    assert info["student"]["full_name"] == "طالب 0"
    r = client.post(f"/api/public/enroll/{tok}/submit", json={"ticket": info["ticket"], "consent": False,
                                                               "samples": [sample(p0) for _ in range(3)], "liveness": LIVE})
    assert r.status_code == 400
    # لقطات لأشخاص مختلفين
    r = client.post(f"/api/public/enroll/{tok}/submit", json={"ticket": info["ticket"], "consent": True,
                                                               "samples": [sample(person()) for _ in range(3)],
                                                               "liveness": LIVE})
    assert r.status_code == 400
    r = enroll(client, tok, [sample(p0) for _ in range(4)])
    assert r.status_code == 200, r.text
    # الرابط لمرة واحدة
    assert client.get(f"/api/public/enroll/{tok}").status_code == 404
    # التخزين مشفّر: لا متجهات خام في القاعدة
    db = SessionLocal()
    set_tenant(db, a["college"]["id"])
    ft = db.scalar(select(FaceTemplate))
    raw = np.asarray(sample(p0), dtype=np.float32).tobytes()[:16]
    assert ft.embedding_encrypted[:2] == b"v1" and raw not in ft.embedding_encrypted and ft.samples == 4
    db.close()
    st = client.get("/api/students", headers=h, params={"face_status": "enrolled"}).json()
    assert st["total"] == 1


def test_group_link_with_pin(api, client):
    a, s, h = setup(api, client)
    r = client.post("/api/enroll-links/group", headers=h, json={"stage_id": s["stage"]["id"], "group_name": "A"})
    rows = list(load_workbook(io.BytesIO(r.content)).active.iter_rows(min_row=2, values_only=True))
    assert len(rows) == 3
    link_token = rows[0][5].rsplit("/", 1)[1]
    pin = rows[0][3]
    sno = rows[0][1]
    assert client.post(f"/api/public/enroll/{link_token}/identify", json={"student_no": sno, "pin": "000000" if pin != "000000" else "111111"}).status_code == 401
    ok = client.post(f"/api/public/enroll/{link_token}/identify", json={"student_no": sno, "pin": pin})
    assert ok.status_code == 200
    p = person()
    r = client.post(f"/api/public/enroll/{link_token}/submit", json={
        "ticket": ok.json()["ticket"], "consent": True, "samples": [sample(p) for _ in range(3)], "liveness": LIVE})
    assert r.status_code == 200, r.text


def _open_self_session(client, h, subject_id, settings=None):
    if settings:
        client.put("/api/settings", headers=h, json=settings)
    sess = client.post("/api/sessions", headers=h, json={"subject_id": subject_id, "self_checkin": True,
                                                         "lat": 33.3, "lng": 44.4}).json()
    qr = client.get(f"/api/sessions/{sess['id']}/qr", headers=h).json()
    # بدون PUBLIC_BASE_URL يُبنى الرابط من عنوان الطلب نفسه (هنا عميل الاختبار)
    assert qr["url"].startswith("http://testserver/checkin/"), qr["url"]
    return sess, qr


def test_self_checkin(api, client):
    a, s, h = setup(api, client)
    p0, p1 = person(), person()
    tokens, _ = links_for(client, h, [s["students"][0]["id"], s["students"][1]["id"]])
    assert enroll(client, tokens["S000"], [sample(p0) for _ in range(3)]).status_code == 200
    assert enroll(client, tokens["S001"], [sample(p1) for _ in range(3)]).status_code == 200
    sess, qr = _open_self_session(client, h, s["subject"]["id"], {"require_gps": True, "device_binding": True})
    pid, code = sess["public_id"], qr["code"]
    assert client.get(f"/api/public/checkin/{pid}", params={"t": "WRONG"}).status_code == 403
    assert client.get(f"/api/public/checkin/{pid}", params={"t": code}).json()["require_gps"] is True

    def attempt(sno, emb, live=LIVE, lat=33.3, lng=44.4, device="dev1"):
        ch = client.post(f"/api/public/checkin/{pid}/challenge", json={"t": code, "student_no": sno, "device_id": device})
        if ch.status_code != 200:
            return ch
        live = dict(live)
        if live.get("steps"):  # ينفذ الطالب الحركات التي طلبها السيرفر بالترتيب
            live["steps"] = [{"step": x} for x in ch.json()["steps"]]
        return client.post(f"/api/public/checkin/{pid}/verify", json={
            "nonce": ch.json()["nonce"], "embedding": emb, "liveness": live, "lat": lat, "lng": lng, "device_id": device})

    # وجه شخص آخر (انتحال)
    assert attempt("S000", sample(p1)).status_code == 403
    # صورة على شاشة: نموذج anti-spoof يعطي درجة منخفضة
    assert attempt("S000", sample(p0), live={**LIVE, "real": 0.1}).status_code == 403
    # لم ينفذ حركات التحقق
    assert attempt("S000", sample(p0), live={"real": 0.9, "live": 0.9, "steps": []}).status_code == 403
    # خارج القاعة
    assert attempt("S000", sample(p0), lat=34.0).status_code == 403
    # جهاز آخر
    assert attempt("S000", sample(p0), device="other").status_code == 403
    # طالب لم يسجل بصمته
    assert attempt("S002", sample(p0)).status_code == 400
    ok = attempt("S000", sample(p0))
    assert ok.status_code == 200 and ok.json()["result"] == "recorded"
    assert attempt("S000", sample(p0)).json()["result"] == "duplicate"
    # إعادة استخدام nonce مرفوضة
    ch = client.post(f"/api/public/checkin/{pid}/challenge", json={"t": code, "student_no": "S001", "device_id": "dev1"}).json()
    body = {"nonce": ch["nonce"], "embedding": sample(p1),
            "liveness": {**LIVE, "steps": [{"step": x} for x in ch["steps"]]}, "lat": 33.3, "lng": 44.4, "device_id": "dev1"}
    assert client.post(f"/api/public/checkin/{pid}/verify", json=body).status_code == 200
    assert client.post(f"/api/public/checkin/{pid}/verify", json=body).status_code == 403
    # رمز QR قديم (نافذة سابقة بمرتين) مرفوض
    from app.db import SessionLocal as SL
    from app.models import LectureSession
    db = SL()
    set_tenant(db, a["college"]["id"])
    secret = db.get(LectureSession, sess["id"]).qr_secret
    db.close()
    old = session_qr_code(secret, current_window(20) - 3)
    assert client.get(f"/api/public/checkin/{pid}", params={"t": old}).status_code == 403


def test_kiosk_identify_and_review(api, client):
    a, s, h = setup(api, client)
    people = [person() for _ in range(3)]
    tokens, _ = links_for(client, h, [x["id"] for x in s["students"]])
    for i, p in enumerate(people):
        assert enroll(client, tokens[f"S{i:03d}"], [sample(p) for _ in range(3)]).status_code == 200
    sess = client.post("/api/sessions", headers=h, json={"subject_id": s["subject"]["id"]}).json()
    url = f"/api/sessions/{sess['id']}/kiosk/identify"
    # وجه معروف بوضوح + وجه غريب + صورة مزيفة
    r = client.post(url, headers=h, json={"faces": [
        {"embedding": sample(people[0]), "real": 0.9, "client_uuid": "k1"},
        {"embedding": sample(person()), "real": 0.9, "client_uuid": "k2"},
        {"embedding": sample(people[1]), "real": 0.05, "client_uuid": "k3"},
    ]}).json()["results"]
    assert [x["result"] for x in r] == ["recorded", "unknown", "spoof"]
    # ثقة منخفضة => مراجعة
    client.put("/api/settings", headers=h, json={"match_threshold": 0.95, "review_threshold": 0.3})
    r = client.post(url, headers=h, json={"faces": [{"embedding": sample(people[2], noise=0.6), "real": 0.9}]}).json()
    assert r["results"][0]["result"] == "pending"
    rv = client.get(f"/api/sessions/{sess['id']}/reviews", headers=h).json()
    assert len(rv) == 1 and rv[0]["student_no"] == "S002"
    assert client.post(f"/api/sessions/{sess['id']}/reviews/{rv[0]['student_id']}", headers=h,
                       json={"accept": True}).status_code == 200
    roster = {x["student_no"]: x["status"] for x in
              client.get(f"/api/sessions/{sess['id']}/roster", headers=h).json()["students"]}
    assert roster == {"S000": "present", "S001": None, "S002": "present"}


def test_kiosk_only_matches_subject_students(api, client):
    """1:N ضمن طلبة المادة فقط وليس كل الكلية."""
    a, s, h = setup(api, client, n=2)
    p_out = person()
    out = client.post("/api/students", headers=h, json={"full_name": "خارج المادة", "student_no": "OUT1"}).json()
    tokens, _ = links_for(client, h, [out["id"]])
    assert enroll(client, tokens["OUT1"], [sample(p_out) for _ in range(3)]).status_code == 200
    sess = client.post("/api/sessions", headers=h, json={"subject_id": s["subject"]["id"]}).json()
    r = client.post(f"/api/sessions/{sess['id']}/kiosk/identify", headers=h,
                    json={"faces": [{"embedding": sample(p_out), "real": 0.9}]}).json()
    assert r["results"][0]["result"] == "unknown"


def test_delete_biometrics(api, client):
    a, s, h = setup(api, client)
    tokens, _ = links_for(client, h, [s["students"][0]["id"]])
    p = person()
    enroll(client, tokens["S000"], [sample(p) for _ in range(3)])
    sid = s["students"][0]["id"]
    assert client.delete(f"/api/students/{sid}/biometrics", headers=h).status_code == 200
    db = SessionLocal()
    set_tenant(db, a["college"]["id"])
    assert db.scalar(select(FaceTemplate)) is None
    db.close()
    st = client.get("/api/students", headers=h, params={"q": "S000"}).json()["items"][0]
    assert st["face_status"] == "none"
    logs = client.get("/api/audit", headers=h, params={"action": "biometrics_deleted"}).json()["items"]
    assert len(logs) == 1
    # لا تُسجّل البصمة في سجل التدقيق
    all_logs = str(client.get("/api/audit", headers=h).json())
    assert "embedding" not in all_logs
