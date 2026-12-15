# -*- coding: utf-8 -*-
"""
proc_alt_doc.py
---------------
สร้างไฟล์ Word เอกสารจัดซื้อ "วิธีพิเศษ" แบบย่อ (สร้าง docx ตรงตอนรันไทม์)
- render_w804(proc, school)    : ว.804 ซื้อไม่เกิน 50,000 (ชุด 4 ส่วน)
- render_w119_t1(proc, school) : ว.119 ตารางที่ 1 ซื้อพัสดุไม่เกิน 10,000 (บันทึกเดียว)
- render_w119_t2(proc, school) : ว.119 ตารางที่ 2 ค่าบริหาร/ฝึกอบรม (บันทึกเดียว)

อ้างถ้อยคำ/โครงสร้างจากไฟล์ตัวอย่างราชการที่โรงเรียนใช้จริง ใช้ helper ร่วมกับ build_templates
(ฟอนต์ TH Sarabun, ครุฑ, จัดกระจายแบบไทย) เหมือน finance_doc.py / asset_dispose_doc.py
"""
from pathlib import Path

from docx.shared import Cm, Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_UNDERLINE
from docx.oxml.ns import qn

from app.services.doc_page import set_a4

from app.database import get_data_dir
from app.thai_utils import thai_date, bahttext
from app.services.build_templates import (
    _font, _krut_and_title, _hr, _p, _p_runs, _sign_table, _set_cell,
    _repeat_header_row, _no_split_row, THAI_FONT, _csize, _bcs,
)
from app.services.org_names import head_title, head_title_short

_ALIGN = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
          "right": WD_ALIGN_PARAGRAPH.RIGHT}


def _cell_ml(cell, lines, *, size=15):
    """เขียนหลายบรรทัดในเซลล์เดียว (ฟอนต์ไทย) - lines = [(text, align, bold), ...]"""
    cell.text = ""
    for i, (text, align, bold) in enumerate(lines):
        p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
        p.alignment = _ALIGN[align]
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.space_before = Pt(0)
        r = p.add_run(text)
        r.font.name = THAI_FONT
        _csize(r, size)
        _bcs(r, bold)
        r._element.rPr.rFonts.set(qn("w:cs"), THAI_FONT)


def _fill_cell(cell, lines, *, size=14):
    """เติมหลายบรรทัดในเซลล์ (ฟอนต์ไทย) รองรับบรรทัดหลาย run + ขีดเส้นใต้แบบจุด
    lines = [(text, align, bold)  หรือ  {'align':.., 'runs':[(text, bold, dotted), ...]}]"""
    cell.text = ""
    for i, ln in enumerate(lines):
        p = cell.paragraphs[0] if i == 0 else cell.add_paragraph()
        p.paragraph_format.space_after = Pt(2)
        p.paragraph_format.space_before = Pt(0)
        if isinstance(ln, dict):
            p.alignment = _ALIGN[ln.get("align", "left")]
            segs = ln["runs"]
        else:
            text, align, bold = ln
            p.alignment = _ALIGN[align]
            segs = [(text, bold, False)]
        for text, bold, dotted in segs:
            r = p.add_run(text)
            r.font.name = THAI_FONT
            _csize(r, size)
            _bcs(r, bold)
            if dotted:
                r.font.underline = WD_UNDERLINE.DOTTED
            r._element.rPr.rFonts.set(qn("w:cs"), THAI_FONT)


def _opinion_box(doc, head_officer, approver, acting=""):
    """กล่องมีเส้นขอบ 2 คอลัมน์ (ตาม template ว.804):
    ซ้าย = ความเห็นของหัวหน้าเจ้าหน้าที่ + ช่องลงนาม
    ขวา = ☐ เห็นชอบ / ☐ ลงนามแล้ว + ช่องลงนาม"""
    t = doc.add_table(rows=1, cols=2)
    t.style = "Table Grid"
    t.autofit = False
    left, right = t.rows[0].cells
    left.width = Cm(8.0)
    right.width = Cm(8.0)
    _line = "ลงชื่อ......................................."
    _date = "วันที่......................................."
    _cell_ml(left, [
        ("ความเห็นของหัวหน้าเจ้าหน้าที่", "left", True),
        ("", "left", False),
        (_line, "center", False),
        (f"( {head_officer} )", "center", False),
        (_date, "center", False),
    ])
    _cell_ml(right, [
        ("☐  เห็นชอบ", "left", False),
        ("☐  ลงนามแล้ว", "left", False),
        ("", "left", False),
        (_line, "center", False),
        (f"( {approver} )", "center", False),
    ] + [(ln, "center", False) for ln in acting.split("\n") if acting] + [   # เลือกรอง ผอ. ลงนามแทน: บอกฐานะใต้ชื่อ
        (_date, "center", False),
    ])
    return t

_BLANK = "............................"
_BLANK_S = "................"


def _safe(text: str) -> str:
    from app.services.filenames import fit_name
    return fit_name(_safe_chars(text))


def _safe_chars(text: str) -> str:
    for ch in '<>:"/\\|?*\n\r\t':
        text = text.replace(ch, "_")
    return text.strip()[:80]


def _school_office(school) -> str:
    parts = [school.name or "", school.address or ""]
    return "  ".join(p for p in parts if p).strip()


def _director_office(school) -> str:
    return head_title(school)


def _acting(school) -> str:
    """ตำแหน่งผู้ลงนามที่เลือกรายเรื่อง (ว่าง = ผอ. ตัวจริง ไม่ต้องพิมพ์เพิ่ม ตามแบบ ว.804)"""
    pos = head_title(school)
    return pos if pos != head_title(_real(school)) else ""


def _real(school):
    from app.services.staff import real_school
    return real_school(school)


def _director_line(school) -> str:
    # ผู้รับหนังสือ (เรียน) = ผอ. จริงเสมอ แม้เรื่องนี้เลือกรอง ผอ. ลงนามแทน
    from app.services.staff import real_school
    return head_title(real_school(school))


def _money(x) -> str:
    x = round(float(x or 0), 2)
    return f"{int(x):,}" if x == int(x) else f"{x:,.2f}"


def _project(proc) -> str:
    return (proc.project_name or (proc.project.name if getattr(proc, "project", None) else "")
            or proc.subject or "").strip()


def _items(proc) -> list:
    return list(proc.items or [])


def _total(proc) -> float:
    items = _items(proc)
    if proc.total_amount:
        return float(proc.total_amount)
    return float(sum((i.quantity or 0) * (i.unit_price or 0) for i in items))


def _extra(proc) -> dict:
    """อ่านฟิลด์เสริมเฉพาะรูปแบบจาก proc.case_extra (JSON)"""
    import json
    try:
        return json.loads(proc.case_extra) if getattr(proc, "case_extra", "") else {}
    except Exception:
        return {}


def _x(extra: dict, key: str, blank: str = _BLANK_S) -> str:
    """ค่าฟิลด์เสริม หรือจุดไข่ปลาถ้าเว้นว่าง"""
    v = (extra.get(key) or "").strip()
    return v or blank


def _xdate(extra: dict, key: str, blank: str = _BLANK_S) -> str:
    """ค่าฟิลด์เสริมชนิดวันที่ -> แปลงเป็นวันที่ไทยเต็ม (เช่น ๒๒ มิถุนายน พ.ศ. ๒๕๖๙)"""
    from app.thai_utils import parse_be_date
    v = (extra.get(key) or "").strip()
    if not v:
        return blank
    d = parse_be_date(v)
    return thai_date(d) if d else v


def _save(doc, name: str) -> str:
    out_dir = get_data_dir() / "documents"
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / (_safe(name) + ".docx")
    _finish_before_save(doc)
    doc.save(str(out_path))
    return str(out_path)


def _grid(doc, headers, widths):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.autofit = False
    hdr = t.rows[0]
    _repeat_header_row(hdr)
    _no_split_row(hdr)
    for c, h, w in zip(hdr.cells, headers, widths):
        _set_cell(c, h, bold=True, align="center", size=14)
        c.width = w
    return t


def _grow(t, values, widths, aligns, *, bold=False):
    r = t.add_row()
    _no_split_row(r)
    for c, v, w, a in zip(r.cells, values, widths, aligns):
        _set_cell(c, v, align=a, size=14, bold=bold)
        c.width = w
    return r


def _header(doc, *, subject_line: str, school, doc_no="", doc_date=None,
            via_head=False, page_break=False):
    """หัวบันทึกข้อความ: ครุฑ + ส่วนราชการ/ที่/วันที่/เรื่อง/เรียน
    page_break=True: ขึ้นหน้าใหม่ก่อนหัวเรื่อง (ใช้ page_break_before บนย่อหน้าครุฑ
    แทน add_page_break เพื่อไม่ให้เกิดหน้าว่างคั่น)"""
    _krut_and_title(doc)
    if page_break:
        doc.paragraphs[-1].paragraph_format.page_break_before = True
    if isinstance(doc_date, str):
        date_txt = doc_date.strip() or _BLANK
    else:
        date_txt = thai_date(doc_date) if doc_date else _BLANK
    _p_runs(doc, [("ส่วนราชการ  ", True), (_school_office(school), False)])
    _p_runs(doc, [("ที่  ", True), (doc_no or _BLANK, False),
                  ("\t", False), ("วันที่ ", True), (date_txt, False)], tab_cm=8)
    _p_runs(doc, [("เรื่อง  ", True), (subject_line, False)])
    rian = _director_line(school) + ("  ผ่าน หัวหน้าเจ้าหน้าที่" if via_head else "")
    _p_runs(doc, [("เรียน  ", True), (rian, False)])
    _hr(doc)


# ============================================================
# ว.804 - ซื้อไม่เกิน 50,000 บาท (ชุด 4 ส่วน)
# ============================================================
_W804_REF = ("หนังสือคณะกรรมการวินิจฉัยปัญหาการจัดซื้อจัดจ้างและการบริหารพัสดุภาครัฐ "
             "ด่วนที่สุด ที่ กค (กวจ) 0405.2/ว 804 ลงวันที่ 12 พฤศจิกายน 2568 "
             "เรื่อง แนวทางปฏิบัติสำหรับการจัดซื้อวงเงินไม่เกิน 50,000 บาท")


def render_w804(proc, school) -> str:
    from app.services.staff import school_for
    school = school_for(proc, school)
    doc = _font_doc()
    items = _items(proc)
    total = _total(proc)
    subject = (proc.subject or "").strip()
    fy = proc.fiscal_year or ""
    officer = (getattr(school, "officer_name", "") or "").strip()
    n = len(items) or 1
    ex = _extra(proc)

    # ---------- ส่วนที่ 1: รายงานขอซื้อ ----------
    _header(doc, subject_line=f"รายงานขอซื้อ{subject} โดยวิธีเฉพาะเจาะจง",
            school=school, doc_no=(proc.memo_no or "").strip(),
            doc_date=proc.request_date, via_head=True)
    _p(doc, f"ด้วย {school.name or 'โรงเรียน'} มีความประสงค์จะซื้อ{subject} "
            f"จำนวน {n} รายการ สำหรับโครงการ/กิจกรรม{_project(proc)} โดยวิธีเฉพาะเจาะจง "
            f"ประจำปีงบประมาณ พ.ศ. {fy} ซึ่งมีรายละเอียดดังต่อไปนี้",
       align="justify", indent=1.25, after=2)
    _p(doc, "๑. รายละเอียดคุณลักษณะเฉพาะของพัสดุและขอบเขตงาน : รายละเอียดตามคุณลักษณะเฉพาะ"
            "ของพัสดุหรือขอบเขตของงานที่แนบ", align="justify", indent=1.25, after=2)
    _p(doc, f"๒. วงเงินที่จะซื้อ : วงเงินงบประมาณ {_money(total)} บาท ({bahttext(total)}) "
            f"โดยใช้จ่ายจากเงินงบประมาณรายจ่ายประจำปีงบประมาณ พ.ศ. {fy}",
       align="justify", indent=1.25, after=2)
    _p(doc, "๓. ราคากลางของพัสดุที่จะซื้อ : ให้ถือวงเงินตามข้อ ๒ เป็นราคากลางของพัสดุที่จะซื้อในครั้งนี้",
       align="justify", indent=1.25, after=2)
    _p(doc, f"๔. ผู้รับผิดชอบในการจัดซื้อ : มอบหมายให้ {officer or _BLANK} "
            f"ตำแหน่ง {_BLANK_S} เป็นผู้มีหน้าที่ดำเนินการจัดซื้อกับผู้ประกอบการที่มีอาชีพขายพัสดุ"
            "โดยตรง และเป็นผู้ตรวจรับพัสดุในครั้งนี้", align="justify", indent=1.25, after=2)
    _p(doc, f"การดำเนินการจัดซื้อครั้งนี้ เป็นไปตาม{_W804_REF}",
       align="justify", indent=1.25, after=2)
    _p(doc, "จึงเรียนมาเพื่อโปรดพิจารณา หากเห็นชอบได้โปรด", align="justify", indent=1.25, after=2)
    _p(doc, "๑. เห็นชอบรายละเอียดคุณลักษณะเฉพาะของพัสดุหรือขอบเขตของงานตามข้อ ๑",
       align="justify", indent=1.25, after=2)
    _p(doc, "๒. อนุมัติให้ดำเนินการ และมอบหมายผู้รับผิดชอบดำเนินการจัดซื้อ ตามรายละเอียด"
            "ในรายงานขอซื้อดังกล่าวข้างต้น", align="justify", indent=1.25, after=6)
    _sign_table(doc, [[
        ("ลงชื่อ.........................................", "center"),
        (f"( {officer or _BLANK} )", "center"),
        ("เจ้าหน้าที่", "center"),
    ]])
    head_officer = (getattr(school, "head_officer_name", "") or "").strip() or _BLANK
    director = (getattr(school, "director_name", "") or "").strip() or _BLANK
    _opinion_box(doc, head_officer, director, _acting(school))

    # ---------- ส่วนที่ 2: รายละเอียดคุณลักษณะเฉพาะ (แนบท้าย) ----------
    p2 = _p(doc, "รายละเอียดคุณลักษณะเฉพาะของพัสดุที่จะดำเนินการซื้อ", align="center", bold=True, after=2)
    p2.paragraph_format.page_break_before = True
    _p(doc, f"งานจัดซื้อวัสดุโครงการ/กิจกรรม{_project(proc)} จำนวน {n} รายการ",
       align="center", after=1)
    _p(doc, f"แนบท้ายบันทึกข้อความ ที่ {(proc.memo_no or '').strip() or _BLANK_S} "
            f"ลงวันที่ {thai_date(proc.request_date) if proc.request_date else _BLANK_S}",
       align="center", after=4)
    w = [Cm(1.5), Cm(9.75), Cm(2.5), Cm(2.5)]   # รวม 16.25 = พื้นที่พิมพ์ A4
    t = _grid(doc, ["ลำดับ", "ชื่อพัสดุ และรายละเอียดคุณลักษณะเฉพาะ", "จำนวน", "หน่วยนับ"], w)
    for i, it in enumerate(items, 1):
        _grow(t, [str(i), (it.name or "").strip(), _money(it.quantity), (it.unit or "").strip()],
              w, ["center", "left", "center", "center"])
    if not items:
        _grow(t, ["", "", "", ""], w, ["center", "left", "center", "center"])
    _p(doc, "", after=8)
    _sign_table(doc, [[
        ("ผู้รับผิดชอบจัดทำคุณลักษณะเฉพาะ", "center"),
        ("ลงชื่อ..................................................................", "center"),
        (f"( {_x(ex, 'spec_author', officer or _BLANK)} )", "center"),
    ]])

    # ---------- ส่วนที่ 3: รายงานสรุปผล + ขออนุมัติเบิกจ่าย ----------
    _header(doc, subject_line=f"รายงานสรุปผลการจัดซื้อ{subject} โดยวิธีเฉพาะเจาะจง และอนุมัติเบิกจ่าย",
            school=school, doc_no=ex.get("report2_no", "").strip() or (proc.memo_no or "").strip(),
            doc_date=(ex.get("report2_date", "").strip() or proc.request_date), page_break=True)
    _p(doc, f"ตามที่ {school.name or 'โรงเรียน'} เห็นชอบให้ดำเนินการซื้อ{subject} "
            f"จำนวน {n} รายการ สำหรับโครงการ/กิจกรรม{_project(proc)} โดยวิธีเฉพาะเจาะจง "
            f"ประจำปีงบประมาณ พ.ศ. {fy} นั้น", align="justify", indent=1.25, after=1)
    _p(doc, f"เจ้าหน้าที่ผู้รับผิดชอบได้ดำเนินการจัดซื้อกับผู้ประกอบการโดยตรงตาม{_W804_REF} "
            "ขอรายงานผลการดำเนินการ ดังนี้", align="justify", indent=1.25, after=1)
    _p_runs(doc, [("ชื่อผู้ประกอบการ บริษัท/ห้าง/ร้าน  ", False),
                  ((proc.vendor.name if proc.vendor else _BLANK), False)], indent=1.25)
    w2 = [Cm(6.75), Cm(2.0), Cm(2.0), Cm(2.7), Cm(2.8)]   # รวม 16.25 = พื้นที่พิมพ์ A4
    t2 = _grid(doc, ["รายการจัดซื้อ", "จำนวน", "หน่วยนับ", "ราคาต่อหน่วย", "จำนวนเงิน"], w2)
    for it in items:
        amt = (it.quantity or 0) * (it.unit_price or 0)
        _grow(t2, [(it.name or "").strip(), _money(it.quantity), (it.unit or "").strip(),
                   _money(it.unit_price), _money(amt)], w2,
              ["left", "center", "center", "right", "right"])
    rtot = t2.add_row()
    _no_split_row(rtot)
    _set_cell(rtot.cells[0], "รวมเป็นเงิน", bold=True, align="center", size=14)
    rtot.cells[0].merge(rtot.cells[3])
    _set_cell(rtot.cells[4], _money(total), bold=True, align="right", size=14)
    _p(doc, "**ซึ่งเป็นราคาที่รวมภาษีมูลค่าเพิ่มและค่าใช้จ่ายทั้งปวงไว้แล้วด้วย",
       align="justify", indent=0, after=1, size=14)
    pay = (ex.get("pay_source") or "").strip()
    if pay == "เงินยืม":
        pay_txt = f"ได้ใช้เงินยืม ตามสัญญา เลขที่ {_x(ex, 'loan_no')} ลงวันที่ {_xdate(ex, 'loan_date')}"
    elif pay == "เงินสดสำรองจ่าย":
        pay_txt = "ได้ใช้เงินสดสำรองจ่าย"
    else:   # ไม่ได้เลือก -> คงรูปเดิม (เว้นจุดให้เติมมือทั้งสองแบบ)
        pay_txt = f"ได้ใช้เงินยืม{_BLANK_S} ตามสัญญา เลขที่{_BLANK_S} ลงวันที่{_BLANK_S} / ใช้เงินสดสำรองจ่าย"
    _p(doc, "การจัดซื้อคราวนี้ไม่เกินวงเงินที่ประมาณไว้ และเห็นว่าเป็นราคาที่เหมาะสม และ"
            f"{pay_txt} "
            f"ชำระให้ผู้ขายเรียบร้อยแล้ว ตามหลักฐานการรับเงิน ใบเสร็จรับเงิน "
            f"เล่มที่ {_x(ex,'receipt_book')} เลขที่ {_x(ex,'receipt_no')} ลงวันที่ {_xdate(ex,'receipt_date')} "
            f"และได้รับมอบพัสดุไว้ครบถ้วนเรียบร้อยแล้ว เมื่อวันที่ {_xdate(ex,'deliver_date')}",
       align="justify", indent=1.25, after=2)
    _sign_table(doc, [[
        ("ลงชื่อ…………………………………………ผู้ตรวจรับพัสดุ (ผู้ได้รับมอบหมาย)", "center"),
        (f"( {_x(ex, 'inspector', officer or _BLANK)} )", "center"),
    ]], gap=False)
    _p(doc, "จึงเรียนมาเพื่อโปรดทราบและขออนุมัติเบิกจ่ายต่อไป", align="justify", indent=1.25, after=2)
    _sign_table(doc, [[
        ("ลงชื่อ…………………………………………เจ้าหน้าที่", "center"),
        (f"( {officer or _BLANK} )", "center"),
    ]], gap=False)
    _p(doc, "☐  ทราบ", after=1)
    _p(doc, "☐  อนุมัติ", after=4)
    _sign_table(doc, [[
        ("ลงชื่อ…………………………………………", "center"),
        (f"( {(getattr(school, 'director_name', '') or '').strip() or _BLANK} )", "center"),
        ("ตำแหน่ง " + _director_office(school), "center"),
        ("วันที่........................................", "center"),
    ]])

    # ---------- ส่วนที่ 4: ใบติดใบเสร็จรับเงิน ----------
    p4 = _p(doc, "ใบติดใบเสร็จรับเงิน", align="center", bold=True, size=18, after=2)
    p4.paragraph_format.page_break_before = True
    # เว้นพื้นที่ว่างกลางหน้าไว้สำหรับติดใบเสร็จจริง แล้วดันข้อความ+ลายเซ็นไปอยู่ล่างหน้า
    spacer = doc.add_paragraph()
    spacer.paragraph_format.space_after = Cm(18)
    _p(doc, f"จำนวนเงินตามใบเสร็จรับเงิน เล่มที่ {_x(ex,'receipt_book')} เลขที่ {_x(ex,'receipt_no')} "
            f"ลงวันที่ {_xdate(ex,'receipt_date')}", align="justify", indent=1.25, after=2)
    _p(doc, f"ข้าพเจ้าได้ทดรองจ่ายไปก่อนแล้ว เป็นจำนวนเงิน {_money(total)} บาท ({bahttext(total)}) "
            f"และได้รับมอบพัสดุไว้ครบถ้วนถูกต้องแล้ว ข้าพเจ้าขอเบิกเงินจัดซื้อ{subject} "
            f"โดยวิธีเฉพาะเจาะจง จำนวนเงิน {_money(total)} บาท ({bahttext(total)})",
       align="justify", indent=1.25, after=5)
    _sign_table(doc, [[
        ("ลงชื่อ..............................................ผู้ขอเบิก", "center"),
        (f"( {officer or _BLANK} )", "center"),
        ("ตำแหน่ง.......................................................", "center"),
    ]])

    return _save(doc, f"ว804_{(proc.memo_no or proc.id)}_{subject}")


# ============================================================
# ว.119 - ตารางที่ 1 / ตารางที่ 2 (โครงสร้างร่วม)
# ============================================================
_W119_REF = ("หนังสือด่วนที่สุด ที่ กค (กวจ) 0405.2/ว 119 ลงวันที่ 7 มีนาคม 2561 "
             "เรื่อง แนวทางการปฏิบัติในการดำเนินการจัดหาพัสดุที่เกี่ยวกับค่าใช้จ่ายในการบริหารงาน "
             "ค่าใช้จ่ายในการฝึกอบรม การจัดงาน และการประชุมของหน่วยงานของรัฐ")


def _w119_box(doc, *, school, responsible, director_line, total_txt, baht_txt, advance_payer, fin,
              budget_kind, budget_other, director, director_office, table2=False):
    """กล่องความเห็น ว.119 - ตาราง 2×2 มีเส้นขอบ (ตาม template) · ฟอนต์ 14
    ใช้ร่วมกันทั้งตาราง 1 และตาราง 2
    ซ้ายบน=ผู้รับผิดชอบ · ขวาบน=การเงิน · ซ้ายล่าง=แผน/พัสดุ(ติ๊กงบ) · ขวาล่าง=ผอ."""
    def CHK(on): return "☑" if on else "☐"
    def RAD(on): return "●" if on else "○"
    plan = budget_kind in ("รายหัว", "15 ปี", "ตามแผน")
    t = doc.add_table(rows=2, cols=2)
    t.style = "Table Grid"
    t.autofit = False
    for row in t.rows:
        for cell in row.cells:
            cell.width = Cm(8.1)
    _fill_cell(t.rows[0].cells[0], [
        ("ผู้รับผิดชอบกิจกรรม", "left", True), ("", "left", False),
        ("(ลงชื่อ).......................................", "center", False),
        (f"( {responsible} )", "center", False),
        ("ตำแหน่ง.......................................", "center", False),
    ])
    _fill_cell(t.rows[0].cells[1], [
        ("ความเห็นของงานการเงิน", "left", True),
        (f"เรียน  {director_line}", "left", False),
    ] + (
        # ตาราง 2 ไม่ใช่การจัดซื้อจัดจ้าง -> ขอแค่อนุมัติจ่ายเงิน บรรทัดเดียว ไม่ต้องแยกข้อ
        # (ประหยัดพื้นที่ให้เอกสารจบหน้าเดียว ลายเซ็น ผอ. ไม่หลุดไปหน้า 2)
        [(f"โปรดพิจารณา อนุมัติให้จ่ายเงิน จำนวน {total_txt} บาท", "left", False)]
        if table2 else
        [("โปรดพิจารณา", "left", False),
         ("๑. ให้ความเห็นชอบการจัดซื้อจัดจ้างดังกล่าวข้างต้น", "left", False),
         (f"๒. อนุมัติให้จ่ายเงิน จำนวน {total_txt} บาท", "left", False)]
    ) + [
        (f"( {baht_txt} )", "left", False),
        (f"ให้แก่ {advance_payer} ผู้ทดรองจ่าย/ผู้ยืมเงิน", "left", False),
        ("(ลงชื่อ).............................. เจ้าหน้าที่การเงิน", "left", False),
        (f"( {fin} )", "left", False),
    ])
    # บรรทัดงบ: ส่วน "อื่นๆ" ตามด้วยรายละเอียดที่ขีดเส้นใต้แบบจุด (ว่าง = เส้นจุดให้เติมมือ)
    other_seg = ("  " + budget_other + "  ") if budget_other else "                              "
    _fill_cell(t.rows[1].cells[0], [
        ("ความเห็นของงานแผนงานและงานพัสดุ", "left", True),
        (f"{CHK(plan)} ใช้งบตามกิจกรรม / โครงการที่อนุมัติไว้ตามแผน", "left", False),
        {"align": "left", "runs": [
            (f"     งบ  {RAD(budget_kind=='รายหัว')} รายหัว   {RAD(budget_kind=='15 ปี')} 15 ปี   "
             f"{CHK(budget_kind=='อื่นๆ')} อื่นๆ", False, False),
            (other_seg, False, True),
        ]},
        ("", "left", False),
        ("(ลงชื่อ)..............................เจ้าหน้าที่พัสดุ", "left", False),
        ("(ลงชื่อ)..............................หัวหน้าเจ้าหน้าที่", "left", False),
    ])
    _fill_cell(t.rows[1].cells[1], [
        (f"ความเห็นของ{head_title_short(_real(school))}", "left", True),
        ("☐ อนุมัติ", "left", False),
        ("☐ ไม่อนุมัติ เนื่องจาก .............................", "left", False),
    ] + ([] if "\n" in director_office else [("", "left", False)]) + [   # ตำแหน่ง 2 บรรทัด: ตัดบรรทัดว่าง กันล้นหน้า
        ("(ลงชื่อ) ..............................", "center", False),
        (f"( {director} )", "center", False),
        (director_office, "center", False),
        ("วันที่ ..............................", "center", False),
    ])
    return t


def render_w119_t1(proc, school) -> str:
    """ว.119 ตารางที่ 1 - ซื้อพัสดุไม่เกิน 10,000 บาท (มีตารางรายการ + ลงนาม 3 ฝ่าย)"""
    from app.services.staff import school_for
    school = school_for(proc, school)
    doc = _font_doc()
    items = _items(proc)
    total = _total(proc)
    officer = (getattr(school, "officer_name", "") or "").strip()
    n = len(items) or 1
    ex = _extra(proc)
    _header(doc, subject_line="รายงานขอความเห็นชอบการจัดซื้อจัดจ้าง และขออนุมัติเบิกจ่ายเงิน",
            school=school, doc_no=(proc.memo_no or "").strip(), doc_date=proc.request_date)
    _p(doc, f"ด้วยข้าพเจ้า {officer or _BLANK} ได้รับอนุมัติให้ดำเนินการตามกิจกรรม"
            f"{_project(proc)} โครงการ{_project(proc)} และได้ดำเนินการจัดซื้อจัดจ้าง "
            f"จำนวน {n} รายการ เพื่อใช้ในกิจกรรมดังกล่าว โดยมีรายละเอียด ดังนี้",
       align="justify", indent=1.25, after=4)
    w = [Cm(1.2), Cm(6.05), Cm(1.6), Cm(2.3), Cm(2.6), Cm(2.5)]   # รวม 16.25 = พื้นที่พิมพ์ A4
    t = _grid(doc, ["ที่", "รายการ", "จำนวน", "ราคาต่อหน่วย", "จำนวนเงิน", "หลักฐานลำดับที่"], w)
    for i, it in enumerate(items, 1):
        amt = (it.quantity or 0) * (it.unit_price or 0)
        _grow(t, [str(i), (it.name or "").strip(), _money(it.quantity),
                  _money(it.unit_price), _money(amt), str(i)], w,
              ["center", "left", "center", "right", "right", "center"])
    rtot = t.add_row()
    _no_split_row(rtot)
    _set_cell(rtot.cells[0], "รวมทั้งสิ้น", bold=True, align="center", size=14)
    rtot.cells[0].merge(rtot.cells[3])
    _set_cell(rtot.cells[4], _money(total), bold=True, align="right", size=14)
    _set_cell(rtot.cells[5], "", align="center", size=14)
    _p(doc, f"รวมทั้งสิ้น (ตัวอักษร) {bahttext(total)}", indent=1.25, after=4, size=16)
    _p(doc, f"ทั้งนี้ การดำเนินการจัดซื้อดังกล่าว เป็นการดำเนินการตาม{_W119_REF} "
            "ตามตารางที่ 1 รายการค่าใช้จ่ายที่เป็นการจัดซื้อจัดจ้าง ฯ",
       align="justify", indent=1.25, after=2)
    _p(doc, "จึงเรียนมาเพื่อโปรดพิจารณาให้ความเห็นชอบ และให้ถือรายงานนี้เป็นหลักฐานการตรวจรับพัสดุ "
            "โดยอนุโลม", align="justify", indent=1.25, after=6)
    _w119_box(doc, school=school,
              responsible=_x(ex, "responsible", officer or _BLANK),
              director_line=_director_line(school),
              total_txt=_money(total), baht_txt=bahttext(total),
              advance_payer=_x(ex, "advance_payer", "........................."),
              fin=(getattr(school, "finance_officer_name", "") or "").strip() or _BLANK,
              budget_kind=(ex.get("budget_kind") or "").strip(),
              budget_other=(ex.get("budget_other") or "").strip(),
              director=(getattr(school, "director_name", "") or "").strip() or _BLANK,
              director_office=_director_office(school))
    return _save(doc, f"ว119ตาราง1_{(proc.memo_no or proc.id)}_{(proc.subject or '').strip()}")


# รายการค่าใช้จ่ายตามตารางที่ 2 ของ ว.119 (ไม่ถือเป็นการจัดซื้อจัดจ้าง)
# อ้างตามตัวหนังสือ ว.119 ตาราง 2 - ใช้เป็นตัวเลือกช่วยจำ ไม่ใช่การจำกัดรายการ
W119_T2_ITEMS = [
    "ค่าอาหารว่างและเครื่องดื่ม / ค่าอาหาร (กรณีประชุมคาบเกี่ยวมื้ออาหาร)",
    "ค่าอาหารว่างและเครื่องดื่ม (กรณีหน่วยงานอื่นเข้าดูงาน)",
    "ค่าธรรมเนียมในการคืนบัตร เปลี่ยนบัตรโดยสาร",
    "ค่าธรรมเนียมอื่น ๆ ที่มิใช่ค่าธรรมเนียมธนาคาร",
    "ค่าใช้บริการอินเทอร์เน็ตของผู้เดินทางไปราชการ",
    "ค่าผ่านทางด่วนพิเศษ",
    "ค่าพาหนะ (กรณีได้รับมอบหมายให้เดินทางไปปฏิบัติราชการ)",
    "ค่าตรวจสอบเพื่อการรับรองระบบการทำงาน",
    "ค่าระวาง",
    "ค่าตรวจร่างกาย",
    "ค่ารักษาสัตว์",
    "ค่าสาธารณูปโภค",
    "การบริจาคหรือการดำเนินการเพื่อการกุศล",
    "ค่าสมาชิกหรือค่าบำรุง",
    "ค่าตอบแทนวิทยากร",
]


def render_w119_t2(proc, school) -> str:
    """ว.119 ตารางที่ 2 - ค่าใช้จ่ายที่ "ไม่ถือเป็นการจัดซื้อจัดจ้าง"

    ต่างจากตารางที่ 1 อย่างสำคัญ
      - ตาราง 1 = เป็นการจัดซื้อจัดจ้าง แต่วงเงินไม่เกิน 10,000 บาท ทำไปก่อนแล้ว
        "รายงานขอความเห็นชอบ" ภายใน 5 วันทำการ และถือรายงานเป็นการตรวจรับโดยอนุโลม
      - ตาราง 2 = ไม่ใช่การจัดซื้อจัดจ้างตาม พ.ร.บ.ฯ จึง **ไม่ต้องทำรายงานขอความเห็นชอบ
        และไม่มีเพดาน 10,000 บาท** ให้เบิกจ่ายตามระเบียบการเงิน/ระเบียบค่าใช้จ่ายเฉพาะเรื่อง
    เอกสารที่ออกตรงนี้จึงเป็น "บันทึกขออนุมัติเบิกจ่าย" ไม่ใช่รายงานขอความเห็นชอบ
    """
    from app.services.staff import school_for
    school = school_for(proc, school)
    doc = _font_doc()
    total = _total(proc)
    n = len(_items(proc)) or 1
    ex = _extra(proc)
    officer = (getattr(school, "officer_name", "") or "").strip()
    vendor = proc.vendor.name if proc.vendor else _BLANK
    dept = (proc.department or "").strip() or (school.name or "หน่วยงาน")
    _header(doc, subject_line="ขออนุมัติเบิกจ่ายเงิน",
            school=school, doc_no=(proc.memo_no or "").strip(), doc_date=proc.request_date)
    _p(doc, f"ด้วย {dept} ได้ดำเนินกิจกรรม{(proc.subject or '').strip()} "
            f"จำนวน {n} รายการ รวมเป็นจำนวนเงินทั้งสิ้น {_money(total)} บาท ({bahttext(total)}) "
            f"โดยมีหลักฐานการจ่ายเป็น ใบส่งของ/ใบแจ้งหนี้/ใบเสร็จรับเงิน/ใบสำคัญรับเงิน "
            f"ของ {vendor} เล่มที่ {_x(ex,'receipt_book')} เลขที่ {_x(ex,'receipt_no')} "
            f"วันที่ {_xdate(ex,'receipt_date')} เป็นเงิน {_money(total)} บาท ({bahttext(total)})",
       align="justify", indent=1.25, after=2)
    _p(doc, f"ค่าใช้จ่ายรายการนี้เป็นค่าใช้จ่ายตามตารางที่ 2 แนบท้าย{_W119_REF} "
            "ซึ่งไม่ถือเป็นการจัดซื้อจัดจ้างตามพระราชบัญญัติการจัดซื้อจัดจ้างและการบริหารพัสดุภาครัฐ "
            "พ.ศ. 2560 จึงไม่ต้องจัดทำรายงานขอความเห็นชอบตามตารางที่ 1 และไม่มีเพดานวงเงิน "
            "โดยให้เบิกจ่ายตามระเบียบกระทรวงการคลังว่าด้วยการเบิกค่าใช้จ่ายในการบริหารงานของส่วนราชการ "
            "หรือระเบียบค่าใช้จ่ายเฉพาะเรื่องที่เกี่ยวข้อง แล้วแต่กรณี",
       align="justify", indent=1.25, after=2)
    _p(doc, "จึงเรียนมาเพื่อโปรดพิจารณา", align="justify", indent=1.25, after=2)
    _p(doc, f"อนุมัติให้เบิกจ่ายเงินจำนวน {_money(total)} บาท ({bahttext(total)}) ให้แก่ {vendor}",
       indent=1.25, after=10)
    _w119_box(doc, school=school,
              responsible=_x(ex, "responsible", officer or _BLANK),
              director_line=_director_line(school),
              total_txt=_money(total), baht_txt=bahttext(total),
              advance_payer=_x(ex, "advance_payer", "........................."),
              fin=(getattr(school, "finance_officer_name", "") or "").strip() or _BLANK,
              budget_kind=(ex.get("budget_kind") or "").strip(),
              budget_other=(ex.get("budget_other") or "").strip(),
              director=(getattr(school, "director_name", "") or "").strip() or _BLANK,
              director_office=_director_office(school), table2=True)
    return _save(doc, f"ว119ตาราง2_{(proc.memo_no or proc.id)}_{(proc.subject or '').strip()}")


# ============================================================
# ข้อ 79 วรรค 2 - กรณีจำเป็นเร่งด่วน (ดำเนินการไปก่อน) - บันทึกเดียวจบ
# ============================================================
def render_clause79(proc, school) -> str:
    """ข้อ 79 วรรคสอง - รายงานขอความเห็นชอบ (จำเป็นเร่งด่วน)
    เจ้าหน้าที่รายงาน ผ่านหัวหน้าเจ้าหน้าที่ ต่อหัวหน้าหน่วยงานของรัฐ (ผอ.) ผู้ให้ความเห็นชอบ"""
    from app.services.staff import school_for
    school = school_for(proc, school)
    doc = _font_doc()
    total = _total(proc)
    n = len(_items(proc)) or 1
    ex = _extra(proc)
    officer = (getattr(school, "officer_name", "") or "").strip()
    head = (getattr(school, "head_officer_name", "") or "").strip()
    vendor = proc.vendor.name if proc.vendor else _BLANK
    who = officer or _BLANK
    purpose = (proc.purpose or "").strip()
    if purpose.startswith("เพื่อ"):        # กัน "เพื่อเพื่อ..." เมื่อ purpose ขึ้นต้นด้วยเพื่ออยู่แล้ว
        purpose = purpose[len("เพื่อ"):].strip()
    purpose_txt = ("เพื่อ" + purpose + " ") if purpose else ""
    _header(doc, subject_line="รายงานขอความเห็นชอบการจัดซื้อจัดจ้างตามระเบียบฯ ข้อ 79 วรรคสอง",
            school=school, doc_no=(proc.memo_no or "").strip(), doc_date=proc.request_date,
            via_head=True)
    _p(doc, f"ด้วย {who} มีความจำเป็นต้องซื้อ{(proc.subject or '').strip()} {purpose_txt}"
            f"จำนวน {n} รายการ เป็นจำนวนเงิน {_money(total)} บาท ({bahttext(total)}) "
            f"จาก {vendor} ตาม (ใบเสร็จรับเงิน/ใบส่งของ) เล่มที่ {_x(ex,'receipt_book')} "
            f"เลขที่ {_x(ex,'receipt_no')} วันที่ {_xdate(ex,'receipt_date')} "
            "เนื่องจากเป็นกรณีที่มีความจำเป็นเร่งด่วนที่เกิดขึ้นโดยไม่ได้คาดหมายไว้ก่อนและไม่อาจ"
            "ดำเนินการตามปกติได้ทัน จึงได้ดำเนินการจัดซื้อ/จัดจ้างไปก่อน ทั้งนี้ตามระเบียบกระทรวง"
            "การคลังว่าด้วยการจัดซื้อจัดจ้างและการบริหารพัสดุภาครัฐ พ.ศ. 2560 ข้อ 79 วรรคสอง",
       align="justify", indent=1.25, after=2)
    _p(doc, "จึงเรียนมาเพื่อโปรดพิจารณา หากเห็นชอบได้โปรด", align="justify", indent=1.25, after=2)
    _p(doc, "๑. ให้ความเห็นชอบการจัดซื้อ/จัดจ้างดังกล่าวข้างต้น และให้ถือรายงานนี้เป็นหลักฐาน"
            "การตรวจรับพัสดุโดยอนุโลม ตามระเบียบฯ ข้อ 79 วรรคสอง", align="justify", indent=1.25, after=2)
    _p(doc, f"๒. อนุมัติให้จ่ายเงินจำนวน {_money(total)} บาท ({bahttext(total)})",
       align="justify", indent=1.25, after=6)
    _sign_table(doc, [[
        ("ลงชื่อ.........................................", "center"),
        (f"( {who} )", "center"),
        ("เจ้าหน้าที่", "center"),
    ]])
    director = (getattr(school, "director_name", "") or "").strip() or _BLANK
    _opinion_box(doc, head or _BLANK, director, _acting(school))
    return _save(doc, f"ข้อ79วรรค2_{(proc.memo_no or proc.id)}_{(proc.subject or '').strip()}")


def _font_doc():
    from docx import Document
    doc = Document(); set_a4(doc)
    _font(doc)
    return doc


# ตารางส่งออก: kind -> ฟังก์ชัน
RENDERERS = {
    "w804": render_w804,
    "w119t1": render_w119_t1,
    "w119t2": render_w119_t2,
    "clause79": render_clause79,
}


def _finish_before_save(doc):
    """เว้นที่ให้เซ็น + พยายามให้จบหน้าเดียว (ดู page_fit.finish_doc)"""
    try:
        from app.services.page_fit import finish_doc
        finish_doc(doc)
    except Exception:
        pass
