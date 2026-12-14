"""استيراد Excel وتصدير SIS/CSV/PDF."""
import io

from openpyxl import Workbook, load_workbook

from tests.conftest import auth

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def make_xlsx(rows, title_rows=()):
    wb = Workbook()
    ws = wb.active
    for r in title_rows:
        ws.append(r)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def base(api, client):
    a = api.create_college("c1")
    h = auth(a["token"])
    dep = client.post("/api/departments", headers=h, json={"name": "الحاسوب"}).json()
    st = client.post("/api/stages", headers=h, json={"department_id": dep["id"], "name": "الأولى"}).json()
    subj = client.post("/api/subjects", headers=h, json={"name": "برمجة", "stage_id": st["id"]}).json()
    return a, h, st, subj


def test_import_preview_reports_errors_then_commit(api, client):
    a, h, st, subj = base(api, client)
    client.post("/api/students", headers=h, json={"full_name": "موجود سابقاً", "student_no": "100", "barcode": "B100"})
    data = make_xlsx([
        ["الاسم", "الرقم الجامعي", "المرحله", "الشعبة", "الباركود"],
        ["علي حسن", "101", "الاولى", "A", "B101"],
        ["زينب كاظم", "102", "الأولى", "B", ""],
        ["مكرر", "101", "الأولى", "A", "B999"],     # رقم مكرر داخل الملف
        ["", "103", "الأولى", "A", ""],             # اسم فارغ
        ["مرحلة خطأ", "104", "العاشرة", "A", ""],   # مرحلة غير معرّفة
        ["موجود محدث", "100", "الأولى", "A", "B100"],  # تحديث
        ["باركود مأخوذ", "105", "الأولى", "A", "B100"],
    ], title_rows=[["جامعة تجريبية - كشف أسماء"], []])
    r = client.post("/api/students/import/preview", headers=h, files={"file": ("s.xlsx", data, XLSX)})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["total"] == 7 and p["errors"] == 4 and p["to_create"] == 2 and p["to_update"] == 1
    errs = {row["row"]: row["errors"] for row in p["rows"] if row["errors"]}
    assert set(errs) == {6, 7, 8, 10}
    # لا شيء يُحفظ قبل التأكيد
    assert client.get("/api/students", headers=h).json()["total"] == 1
    c = client.post(f"/api/students/import/{p['import_id']}/commit", headers=h,
                    json={"subject_ids": [subj["id"]]}).json()
    assert c == {"created": 2, "updated": 1, "enrolled": 3, "skipped": 4}
    lst = {s["student_no"]: s for s in client.get("/api/students", headers=h).json()["items"]}
    assert lst["100"]["full_name"] == "موجود محدث"
    assert lst["102"]["barcode"] and lst["102"]["barcode"].isdigit()  # باركود مولّد
    assert lst["101"]["stage_id"] == st["id"]
    assert client.post(f"/api/students/import/{p['import_id']}/commit", headers=h, json={}).status_code == 409


def test_import_rejects_bad_file(api, client):
    a, h, st, subj = base(api, client)
    assert client.post("/api/students/import/preview", headers=h,
                       files={"file": ("s.xlsx", b"not excel", XLSX)}).status_code == 400
    bad = make_xlsx([["عمود", "آخر"], ["x", "y"]])
    r = client.post("/api/students/import/preview", headers=h, files={"file": ("s.xlsx", bad, XLSX)})
    assert r.status_code == 400 and "الاسم" in r.json()["detail"]


def _attendance(client, h, subj_id, codes_per_session):
    for codes in codes_per_session:
        sess = client.post("/api/sessions", headers=h, json={"subject_id": subj_id}).json()
        for c in codes:
            client.post(f"/api/sessions/{sess['id']}/scan", headers=h, json={"code": c})
        client.post(f"/api/sessions/{sess['id']}/close", headers=h)


def test_export_default_sis_format(api, client):
    a = api.create_college("c1")
    s = api.structure(a["token"], n_students=3)
    h = auth(a["token"])
    client.put("/api/settings", headers=h, json={"absence_limit_count": 2})
    _attendance(client, h, s["subject"]["id"], [["BC000", "BC001"], ["BC000"], ["BC000"]])
    r = client.get(f"/api/reports/subject/{s['subject']['id']}/export", headers=h, params={"fmt": "sis"})
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.content)).active
    header = [c.value for c in ws[1]]
    assert header[:5] == ["ت", "الاسم", "الرقم الجامعي", "الباركود", "الشعبة"]
    assert header[-3:] == ["عدد الحضور", "عدد الغيابات", "نسبة الحضور %"]
    assert len(header) == 5 + 3 + 3
    rows = {r[1]: r for r in ws.iter_rows(min_row=2, values_only=True)}
    import re
    assert re.fullmatch(r"\d\d:\d\d", rows["طالب 0"][5])  # وقت الحضور بصيغة HH:MM
    assert rows["طالب 0"][-3:] == (3, 0, 100.0)
    assert rows["طالب 2"][-3:] == (0, 3, 0.0) and rows["طالب 2"][5] == "غ"
    m = client.get(f"/api/reports/subject/{s['subject']['id']}", headers=h).json()
    warn = {x["full_name"]: x["warning"] for x in m["students"]}
    assert warn == {"طالب 0": False, "طالب 1": True, "طالب 2": True}


def test_sis_template_roundtrip_preserves_layout(api, client):
    """قالب SIS الأصلي: نفس الأعمدة والترتيب، ويُضاف عمود لكل محاضرة بوقت الحضور."""
    a, h, st, subj = base(api, client)
    template = make_xlsx([
        ["ت", "الرقم الجامعي", "اسم الطالب", "الباركود", "ملاحظات SIS"],
        [1, "201", "أحمد", "Q201", "x"],
        [2, "202", "سارة", "Q202", ""],
    ], title_rows=[["وزارة التعليم العالي — كشف الحضور"]])
    r = client.post(f"/api/subjects/{subj['id']}/sis-template", headers=h, files={"file": ("sis.xlsx", template, XLSX)})
    assert r.status_code == 200, r.text
    assert r.json()["students_created"] == 2 and r.json()["students_enrolled"] == 2
    _attendance(client, h, subj["id"], [["Q201"], ["Q201", "Q202"]])
    out = client.get(f"/api/reports/subject/{subj['id']}/export", headers=h, params={"fmt": "sis"})
    wb = load_workbook(io.BytesIO(out.content))
    ws = wb.worksheets[0]
    assert ws["A1"].value == "وزارة التعليم العالي — كشف الحضور"
    hdr = [c.value for c in ws[2]]
    assert hdr[:5] == ["ت", "الرقم الجامعي", "اسم الطالب", "الباركود", "ملاحظات SIS"]
    assert len(hdr) == 7  # عمودان جديدان للمحاضرتين
    assert ws["E3"].value == "x"  # البيانات الأصلية لم تُمس
    assert ws["F3"].value and ws["G3"].value and ws["F4"].value is None and ws["G4"].value
    assert "ملخص" in wb.sheetnames
    # إعادة التصدير لا تكرر الأعمدة
    out2 = client.get(f"/api/reports/subject/{subj['id']}/export", headers=h, params={"fmt": "sis"})
    assert load_workbook(io.BytesIO(out2.content)).worksheets[0].max_column == 7


def test_csv_pdf_cards(api, client):
    a = api.create_college("c1")
    s = api.structure(a["token"], n_students=2)
    h = auth(a["token"])
    _attendance(client, h, s["subject"]["id"], [["BC000"]])
    csv = client.get(f"/api/reports/subject/{s['subject']['id']}/export", headers=h, params={"fmt": "csv"})
    text = csv.content.decode("utf-8-sig")
    assert "الاسم" in text and "طالب 0" in text
    pdf = client.get(f"/api/reports/subject/{s['subject']['id']}/export", headers=h, params={"fmt": "pdf"})
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    cards = client.get("/api/students/cards.pdf", headers=h)
    assert cards.status_code == 200 and cards.content[:4] == b"%PDF"


def test_bulk_subjects(api, client):
    a, h, st, subj = base(api, client)
    r = client.post("/api/subjects/bulk-text", headers=h,
                    json={"stage_id": st["id"], "text": "رياضيات | MATH101\nفيزياء\n\nبرمجة\nفيزياء"}).json()
    assert r["created"] == 2 and r["skipped_duplicates"] == ["برمجة", "فيزياء"]
    data = make_xlsx([["اسم المادة", "الرمز"], ["كيمياء", "CH1"], ["أحياء", None]])
    r = client.post("/api/subjects/bulk-excel", headers=h, params={"stage_id": st["id"]},
                    files={"file": ("s.xlsx", data, XLSX)}).json()
    assert r["created"] == 2
    names = {x["name"]: x["code"] for x in client.get("/api/subjects", headers=h).json()}
    assert names["رياضيات"] == "MATH101" and "كيمياء" in names
