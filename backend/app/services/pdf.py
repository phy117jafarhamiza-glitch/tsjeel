"""PDF: بطاقات الطلبة (QR + Code128) وتقارير الحضور، مع دعم العربية (reshaper + bidi)."""
from __future__ import annotations

import io
import os
from functools import lru_cache

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode import code128, qr
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

from ..config import get_settings

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "C:/Windows/Fonts/tahoma.ttf",
    "/Library/Fonts/Arial Unicode.ttf",
]


@lru_cache
def font_name() -> str:
    paths = [get_settings().pdf_font_path] + FONT_CANDIDATES
    for p in paths:
        if p and os.path.exists(p):
            pdfmetrics.registerFont(TTFont("ArabicFont", p))
            return "ArabicFont"
    return "Helvetica"  # احتياطي: لن تظهر الحروف العربية بشكل صحيح


def ar(text) -> str:
    """تشكيل الحروف العربية وترتيبها من اليمين لليسار للرسم في PDF."""
    if text is None:
        return ""
    return get_display(arabic_reshaper.reshape(str(text)))


# ---------------- بطاقات الطلبة ----------------
CARD_W, CARD_H = 85.6 * mm, 54 * mm  # مقاس البطاقة البنكية القياسي — سهل القص


def student_cards(college_name: str, students: list[dict]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    f = font_name()
    page_w, page_h = A4
    margin_x, margin_y = 12 * mm, 12 * mm
    cols, rows = 2, 5
    gap = 4 * mm
    for idx, st in enumerate(students):
        pos = idx % (cols * rows)
        if idx and pos == 0:
            c.showPage()
        col, row = pos % cols, pos // cols
        x = page_w - margin_x - (col + 1) * CARD_W - col * gap  # من اليمين
        y = page_h - margin_y - (row + 1) * CARD_H - row * gap
        c.setDash(2, 2)
        c.setStrokeColor(colors.grey)
        c.roundRect(x, y, CARD_W, CARD_H, 3 * mm)  # خط القص
        c.setDash()
        c.setFillColor(colors.HexColor("#1F4E78"))
        c.rect(x, y + CARD_H - 10 * mm, CARD_W, 10 * mm, fill=1, stroke=0)
        c.setFillColor(colors.white)
        c.setFont(f, 9)
        c.drawRightString(x + CARD_W - 4 * mm, y + CARD_H - 6.5 * mm, ar(college_name))
        c.setFillColor(colors.black)
        c.setFont(f, 10)
        c.drawRightString(x + CARD_W - 4 * mm, y + CARD_H - 17 * mm, ar(st["full_name"]))
        c.setFont(f, 8)
        c.drawRightString(x + CARD_W - 4 * mm, y + CARD_H - 23 * mm, ar(f"الرقم الجامعي: {st['student_no']}"))
        if st.get("stage"):
            c.drawRightString(x + CARD_W - 4 * mm, y + CARD_H - 28 * mm,
                              ar(f"{st['stage']}  {('شعبة ' + st['group']) if st.get('group') else ''}"))
        # QR (يُقرأ بالكاميرا) + Code128 (لقارئ USB)
        q = qr.QrCodeWidget(st["barcode"])
        b = q.getBounds()
        size = 30 * mm
        d = Drawing(size, size, transform=[size / (b[2] - b[0]), 0, 0, size / (b[3] - b[1]), 0, 0])
        d.add(q)
        renderPDF.draw(d, c, x + 3 * mm, y + CARD_H - 12 * mm - size)
        bc = code128.Code128(st["barcode"], barHeight=8 * mm, barWidth=0.32 * mm)
        bc.drawOn(c, x + CARD_W - bc.width - 4 * mm, y + 4 * mm)
        c.setFont("Helvetica", 6)
        c.drawRightString(x + CARD_W - 4 * mm, y + 1.5 * mm, st["barcode"])
    c.save()
    return buf.getvalue()


# ---------------- تقرير الحضور ----------------
def attendance_report(title: str, subtitle: str, matrix: dict, settings) -> bytes:
    from .excel_io import cell_value, session_headers
    buf = io.BytesIO()
    f = font_name()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), rightMargin=8 * mm, leftMargin=8 * mm,
                            topMargin=18 * mm, bottomMargin=10 * mm, title=title)
    sessions = matrix["sessions"]
    # الجدول من اليمين لليسار: نعكس ترتيب الأعمدة
    header = ["ت", "الاسم", "الرقم الجامعي"] + session_headers(sessions, "%m-%d") + \
             ["حضور", "غياب", "%"]
    data = [[ar(h) for h in header][::-1]]
    styles = []
    for i, st in enumerate(matrix["students"], start=1):
        row = [str(i), ar(st["full_name"]), st["student_no"]] + \
              [ar(cell_value(st["records"].get(s["id"]), settings.time_format).replace(" (متأخر)", "*"))
               for s in sessions] + [str(st["present"]), str(st["absent"]), str(st["percent"])]
        data.append(row[::-1])
        if st["warning"]:
            styles.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#F8CBAD")))
    t = Table(data, repeatRows=1)
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), f, 7),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F4E78")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ] + styles))

    def on_page(cv, _doc):
        cv.setFont(f, 13)
        cv.drawRightString(landscape(A4)[0] - 8 * mm, landscape(A4)[1] - 10 * mm, ar(title))
        cv.setFont(f, 9)
        cv.drawRightString(landscape(A4)[0] - 8 * mm, landscape(A4)[1] - 15 * mm, ar(subtitle))
        cv.drawString(8 * mm, 5 * mm, f"{_doc.page}")

    doc.build([t], onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
