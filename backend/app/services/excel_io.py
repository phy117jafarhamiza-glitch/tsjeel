"""استيراد وتصدير Excel.

صيغة SIS:
- إذا رُفع للمادة "قالب SIS" (ملف Excel الأصلي من نظام معلومات الطلبة) فإن التصدير يملأ
  **نفس الملف** دون المساس ببنيته: لكل محاضرة عمود جديد بعد آخر عمود مستخدم، عنوانه التاريخ،
  ويُكتب وقت الحضور في خلية الطالب (يُطابق الطالب بالباركود ثم بالرقم الجامعي ثم بالاسم).
  هذا هو سلوك التطبيق القديم نفسه. الملخص (النسب والغيابات) يوضع في ورقة منفصلة "ملخص"
  حتى لا تتغير الورقة الأصلية التي يقرؤها SIS.
- إذا لم يُرفع قالب: نستخدم الصيغة الافتراضية:
  ت | الاسم | الرقم الجامعي | الباركود | الشعبة | <عمود لكل محاضرة> | عدد الحضور | عدد الغيابات | نسبة الحضور
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HEADER_SYNONYMS = {
    "name": ["الاسم", "اسم الطالب", "الاسم الكامل", "الاسم الثلاثي", "الاسم الرباعي", "name", "student name", "full name"],
    "student_no": ["الرقم الجامعي", "رقم الطالب", "الرقم الامتحاني", "رقم القيد", "student no", "student id",
                   "university id", "id"],
    "barcode": ["الباركود", "باركود", "barcode", "الكود", "code", "qr", "رمز الطالب"],
    "stage": ["المرحله", "stage", "level", "الصف"],
    "group": ["الشعبه", "المجموعه", "group", "section", "الكروب"],
    "phone": ["الهاتف", "رقم الهاتف", "الموبايل", "phone", "mobile", "واتساب", "whatsapp"],
}


def norm(s) -> str:
    """توحيد النص العربي للمقارنة: الهمزات، التاء المربوطة، الياء، التطويل، المسافات."""
    if s is None:
        return ""
    t = str(s).strip().lower().replace("ـ", "")
    t = re.sub("[إأآا]", "ا", t).replace("ة", "ه").replace("ى", "ي")
    t = re.sub(r"[ً-ْ]", "", t)  # التشكيل
    return re.sub(r"\s+", " ", t)


_NORM_SYN = {k: {norm(x) for x in v} for k, v in HEADER_SYNONYMS.items()}


def cell_str(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def detect_header(rows: list[tuple], max_scan: int = 15) -> tuple[int, dict[str, int]]:
    """يبحث في أول الصفوف عن صف العناوين ويعيد (رقم الصف، {الحقل: رقم العمود})."""
    best = (-1, {})
    for r_idx, row in enumerate(rows[:max_scan]):
        mapping = {}
        for c_idx, v in enumerate(row or ()):
            n = norm(v)
            for key, syns in _NORM_SYN.items():
                if key not in mapping and n in syns:
                    mapping[key] = c_idx
        if "name" in mapping and len(mapping) > len(best[1]):
            best = (r_idx, mapping)
    return best


@dataclass
class ParsedStudent:
    row: int
    full_name: str
    student_no: str
    barcode: str
    stage: str = ""
    group: str = ""
    phone: str = ""
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def read_rows(data: bytes) -> list[tuple]:
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001
        raise ValueError("ملف Excel غير صالح") from e
    ws = wb.active
    return [tuple(r) for r in ws.iter_rows(values_only=True)]


def parse_students(data: bytes) -> tuple[list[ParsedStudent], dict]:
    rows = read_rows(data)
    h_row, cols = detect_header(rows)
    if h_row < 0:
        raise ValueError("لم يُعثر على عمود الاسم. يجب أن يحتوي الملف على عنوان مثل: الاسم")
    if "student_no" not in cols and "barcode" not in cols:
        raise ValueError("يجب أن يحتوي الملف على عمود الرقم الجامعي أو الباركود")
    out: list[ParsedStudent] = []
    seen_no, seen_bc = {}, {}
    for i, row in enumerate(rows[h_row + 1:], start=h_row + 2):  # رقم الصف كما يظهر في Excel
        get = lambda k: cell_str(row[cols[k]]) if k in cols and cols[k] < len(row) else ""  # noqa: E731
        name = get("name")
        sno, bc = get("student_no"), get("barcode")
        if not name and not sno and not bc:
            continue  # صف فارغ
        p = ParsedStudent(row=i, full_name=name, student_no=sno or bc, barcode=bc,
                          stage=get("stage"), group=get("group"), phone=get("phone"))
        if not name:
            p.errors.append("الاسم فارغ")
        if not p.student_no:
            p.errors.append("الرقم الجامعي/الباركود فارغ")
        if p.student_no and p.student_no in seen_no:
            p.errors.append(f"رقم جامعي مكرر مع الصف {seen_no[p.student_no]}")
        if p.barcode and p.barcode in seen_bc:
            p.errors.append(f"باركود مكرر مع الصف {seen_bc[p.barcode]}")
        if p.student_no:
            seen_no.setdefault(p.student_no, i)
        if p.barcode:
            seen_bc.setdefault(p.barcode, i)
        out.append(p)
    return out, {"header_row": h_row + 1, "columns": cols}


def analyse_sis_template(data: bytes) -> dict:
    """يحفظ موقع صف العناوين والأعمدة وأول عمود فارغ لإضافة أعمدة المحاضرات."""
    wb = load_workbook(io.BytesIO(data))
    ws = wb.active
    rows = [tuple(c.value for c in r) for r in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 15))]
    h_row, cols = detect_header(rows)
    if h_row < 0:
        raise ValueError("لم يُعثر على صف العناوين (عمود الاسم) في قالب SIS")
    header_cells = rows[h_row]
    last_used = max((i for i, v in enumerate(header_cells) if v not in (None, "")), default=0)
    return {"sheet": ws.title, "header_row": h_row + 1, "columns": cols, "first_free_col": last_used + 2}


# ---------------- التصدير ----------------
STATUS_LABEL = {"present": None, "late": None, "excused": "مجاز", "absent": "غ", "pending": "?"}
HEAD_FILL = PatternFill("solid", fgColor="1F4E78")
WARN_FILL = PatternFill("solid", fgColor="F8CBAD")
HEAD_FONT = Font(bold=True, color="FFFFFF")


def cell_value(rec, time_format: str, absent_mark: str = "غ") -> str:
    """قيمة خلية الطالب: وقت الحضور (بصيغة SIS) أو رمز الحالة."""
    if rec is None:
        return absent_mark
    status = rec["status"]
    if status in ("present", "late"):
        t = rec["scanned_at"].strftime(time_format)
        return t + (" (متأخر)" if status == "late" else "")
    if status == "absent":
        return absent_mark
    return STATUS_LABEL.get(status) or ""


def session_header(s, date_format: str) -> str:
    return f"{s['date'].strftime(date_format)}" + (f" م{s['lecture_no']}" if s.get("lecture_no", 1) > 1 else "")


def session_headers(sessions: list[dict], date_format: str) -> list[str]:
    """عناوين أعمدة فريدة: جلستان بنفس التاريخ ورقم المحاضرة تُميَّزان بـ (2)، (3)…"""
    out, seen = [], {}
    for s in sessions:
        h = session_header(s, date_format)
        seen[h] = seen.get(h, 0) + 1
        out.append(h if seen[h] == 1 else f"{h} ({seen[h]})")
    return out


def export_default(matrix: dict, settings) -> bytes:
    """matrix من services.reports.build_matrix."""
    wb = Workbook()
    ws = wb.active
    ws.title = "الحضور"
    ws.sheet_view.rightToLeft = True
    sessions = matrix["sessions"]
    headers = ["ت", "الاسم", "الرقم الجامعي", "الباركود", "الشعبة"] + \
              session_headers(sessions, settings.date_format) + \
              ["عدد الحضور", "عدد الغيابات", "نسبة الحضور %"]
    ws.append(headers)
    for c in ws[1]:
        c.fill, c.font = HEAD_FILL, HEAD_FONT
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, st in enumerate(matrix["students"], start=1):
        cells = [cell_value(st["records"].get(s["id"]), settings.time_format) for s in sessions]
        ws.append([i, st["full_name"], st["student_no"], st["barcode"], st["group_name"]] + cells +
                  [st["present"], st["absent"], st["percent"]])
        if st["warning"]:
            for c in ws[ws.max_row]:
                c.fill = WARN_FILL
    ws.column_dimensions["B"].width = 32
    for col in range(3, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 14
    ws.freeze_panes = "F2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_into_sis_template(template: bytes, meta: dict, matrix: dict, settings) -> bytes:
    """يملأ قالب SIS الأصلي: نفس الأعمدة والترتيب، مع عمود لكل محاضرة ووقت الحضور في خلية الطالب."""
    wb = load_workbook(io.BytesIO(template))
    ws = wb[meta["sheet"]] if meta.get("sheet") in wb.sheetnames else wb.active
    h_row, cols = meta["header_row"], meta["columns"]
    # فهرسة صفوف الطلبة في القالب
    by_bc, by_no, by_name = {}, {}, {}
    for r in range(h_row + 1, ws.max_row + 1):
        def v(key):
            return cell_str(ws.cell(r, cols[key] + 1).value) if key in cols else ""
        if v("barcode"):
            by_bc[v("barcode")] = r
        if v("student_no"):
            by_no[v("student_no")] = r
        if v("name"):
            by_name[norm(v("name"))] = r
    # الأعمدة الموجودة مسبقاً بعناوين تواريخ (عند إعادة التصدير لا نكرر الأعمدة)
    existing = {cell_str(ws.cell(h_row, c).value): c for c in range(1, ws.max_column + 1)}
    last_header = max((c for c in range(1, ws.max_column + 1) if cell_str(ws.cell(h_row, c).value)), default=0)
    next_col = max(meta.get("first_free_col", 1), last_header + 1)
    unmatched = []
    for s, title in zip(matrix["sessions"], session_headers(matrix["sessions"], settings.date_format)):
        col = existing.get(title)
        if col is None:
            col = next_col
            next_col += 1
            ws.cell(h_row, col, title)
            existing[title] = col
        for st in matrix["students"]:
            r = by_bc.get(st["barcode"]) or by_no.get(st["student_no"]) or by_name.get(norm(st["full_name"]))
            if r is None:
                continue
            rec = st["records"].get(s["id"])
            # نفس سلوك التطبيق القديم: الخلية تحمل وقت الحضور، والغياب يترك فارغاً
            ws.cell(r, col, cell_value(rec, settings.time_format, absent_mark="") if rec else None)
    for st in matrix["students"]:
        if not (by_bc.get(st["barcode"]) or by_no.get(st["student_no"]) or by_name.get(norm(st["full_name"]))):
            unmatched.append(st)
    # ورقة الملخص
    name = "ملخص"
    if name in wb.sheetnames:
        del wb[name]
    sm = wb.create_sheet(name)
    sm.sheet_view.rightToLeft = True
    sm.append(["الاسم", "الرقم الجامعي", "الباركود", "عدد الحضور", "عدد الغيابات", "نسبة الحضور %", "تحذير",
               "موجود في القالب"])
    for c in sm[1]:
        c.fill, c.font = HEAD_FILL, HEAD_FONT
    unmatched_ids = {id(x) for x in unmatched}
    for st in matrix["students"]:
        sm.append([st["full_name"], st["student_no"], st["barcode"], st["present"], st["absent"], st["percent"],
                   "تجاوز حد الغياب" if st["warning"] else "", "لا" if id(st) in unmatched_ids else "نعم"])
    sm.column_dimensions["A"].width = 32
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def export_csv(matrix: dict, settings) -> bytes:
    import csv
    buf = io.StringIO()
    w = csv.writer(buf)
    sessions = matrix["sessions"]
    w.writerow(["ت", "الاسم", "الرقم الجامعي", "الباركود", "الشعبة"] +
               session_headers(sessions, settings.date_format) +
               ["عدد الحضور", "عدد الغيابات", "نسبة الحضور %"])
    for i, st in enumerate(matrix["students"], start=1):
        w.writerow([i, st["full_name"], st["student_no"], st["barcode"], st["group_name"]] +
                   [cell_value(st["records"].get(s["id"]), settings.time_format) for s in sessions] +
                   [st["present"], st["absent"], st["percent"]])
    return ("﻿" + buf.getvalue()).encode("utf-8")  # BOM ليفتحه Excel بالعربية بشكل صحيح


def simple_xlsx(headers: list[str], rows: list[list], title: str = "Sheet") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.sheet_view.rightToLeft = True
    ws.append(headers)
    for c in ws[1]:
        c.fill, c.font = HEAD_FILL, HEAD_FONT
    for r in rows:
        ws.append(r)
    for col in range(1, len(headers) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 22
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
