"""لوحة الإحصاءات، الفترات الزمنية، والإعدادات."""
import datetime as dt

from tests.conftest import auth


def test_dashboard_and_period_filter(api, client):
    a = api.create_college("c1")
    s = api.structure(a["token"], n_students=4)
    h = auth(a["token"])
    old = (dt.date.today() - dt.timedelta(days=60)).isoformat()
    s1 = client.post("/api/sessions", headers=h, json={"subject_id": s["subject"]["id"], "date": old}).json()
    s2 = client.post("/api/sessions", headers=h, json={"subject_id": s["subject"]["id"]}).json()
    for code in ("BC000", "BC001", "BC002", "BC003"):
        client.post(f"/api/sessions/{s1['id']}/scan", headers=h, json={"code": code})
    client.post(f"/api/sessions/{s2['id']}/scan", headers=h, json={"code": "BC000"})
    d = client.get("/api/stats/dashboard", headers=h).json()
    assert d["totals"]["students"] == 4 and d["totals"]["sessions"] == 2
    assert d["by_subject"][0]["rate"] == 62.5  # 5 من 8
    assert d["top_absent"][0]["absent"] == 1
    assert d["best_sessions"][0]["rate"] == 100.0 and d["worst_sessions"][0]["rate"] == 25.0
    # تصفية الفترة (التراكم لأي فصل/سنة)
    recent = client.get("/api/reports/subject/{}".format(s["subject"]["id"]), headers=h,
                        params={"date_from": (dt.date.today() - dt.timedelta(days=7)).isoformat()}).json()
    assert len(recent["sessions"]) == 1


def test_settings_validation(api, client):
    a = api.create_college("c1")
    h = auth(a["token"])
    assert client.put("/api/settings", headers=h, json={"match_threshold": 0.5, "review_threshold": 0.7}).status_code == 400
    assert client.put("/api/settings", headers=h, json={"match_threshold": 2}).status_code == 422
    r = client.put("/api/settings", headers=h, json={"absence_limit_count": 3, "time_format": "%I:%M %p"})
    assert r.json()["absence_limit_count"] == 3


def test_super_stats(api, client):
    api.create_college("c1")
    r = client.get("/api/super/stats", headers=auth(api.root)).json()
    assert r["colleges"] == 1 and r["active_colleges"] == 1
