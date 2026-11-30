# -*- coding: utf-8 -*-
"""
admin_io.py - นำเข้าทะเบียนหนังสือรับ/ส่ง จาก Excel (สำหรับโรงเรียนที่มีทะเบียนเดิม)
ไฟล์เดียว 2 ชีต: หนังสือรับ / หนังสือส่ง  (แถว 1 = คำอธิบาย, แถว 2 = หัวตาราง, แถว 3+ = ข้อมูล)
"""
from io import BytesIO
from datetime import datetime, date
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, Alignment, Border, Side, PatternFill

from app.database import get_data_dir
from app.models import IncomingLetter, OutgoingLetter
from app.thai_utils import current_fiscal_year, parse_be_date

THAI_FONT = "TH Sarabun New"
_thin = Side(style="thin")
_BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
_HEAD = PatternFill("solid", fgColor="EDE9FE")     # ม่วงอ่อน (ธีมธุรการ)
_NOTE = PatternFill("solid", fgColor="FFF2CC")

SHEETS = {
    "หนังสือรับ": {
        "headers": ["เลขรับ", "วันที่รับ", "ที่หนังสือ", "ลงวันที่", "จาก", "ถึง/มอบให้", "เรื่อง", "การปฏิบัติ"],
        "note": "กรอกทะเบียนหนังสือรับตั้งแต่แถวที่ 3 (วันที่เป็น พ.ศ. เช่น 09/06/2569)",
        "widths": [10, 16, 16, 16, 24, 20, 34, 20],
    },
    "หนังสือส่ง": {
        "headers": ["เลขที่ส่ง", "ลงวันที่", "ถึง", "เรื่อง"],
        "note": "กรอกทะเบียนหนังสือส่งตั้งแต่แถวที่ 3 (เลขที่ส่ง เช่น ศธ 04123/45)",
        "widths": [22, 16, 28, 40],
    },
}


def _style_head(c):
    c.font = Font(name=THAI_FONT, bold=True, size=14)
    c.alignment = Alignment(horizontal="center", vertical="center")
    c.border = _BORDER; c.fill = _HEAD


def build_admin_template() -> str:
    wb = Workbook(); wb.remove(wb.active)
    for title, spec in SHEETS.items():
        ws = wb.create_sheet(title)
        last = chr(64 + len(spec["headers"]))
        ws.merge_cells(f"A1:{last}1")
        ws["A1"] = spec["note"]
        ws["A1"].font = Font(name=THAI_FONT, bold=True, size=12, color="9C6500")
        ws["A1"].fill = _NOTE
        ws["A1"].alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        for col, h in enumerate(spec["headers"], start=1):
            _style_head(ws.cell(row=2, column=col, value=h))
        for i, w in enumerate(spec["widths"], start=1):
            ws.column_dimensions[chr(64 + i)].width = w
        ws.row_dimensions[1].height = 30
        ws.freeze_panes = "A3"
    out_dir = get_data_dir() / "documents"; out_dir.mkdir(exist_ok=True)
    path = out_dir / "เทมเพลตนำเข้าทะเบียนหนังสือ.xlsx"
    wb.save(str(path))
    return str(path)


def export_admin_register(incoming, outgoing, fiscal_year: int, incoming_only: bool = False) -> str:
    """ส่งออกทะเบียนหนังสือรับ + หนังสือส่ง เป็นไฟล์ Excel (2 ชีต)"""
    from app.thai_utils import thai_date
    wb = Workbook(); wb.remove(wb.active)

    def _sheet(title, headers, widths, rows):
        ws = wb.create_sheet(title)
        ws.append([f"{title} ประจำปี พ.ศ. {fiscal_year}"])
        ws.append([]); ws.append(headers)
        n = len(headers)
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n)
        tc = ws.cell(row=1, column=1)
        tc.font = Font(name=THAI_FONT, bold=True, size=18)
        tc.alignment = Alignment(horizontal="center", vertical="center")
        for col in range(1, n + 1):
            _style_head(ws.cell(row=3, column=col, value=headers[col - 1]))
        for r in rows:
            ws.append(r)
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[chr(64 + i)].width = w
        for row in ws.iter_rows(min_row=4):
            for cell in row:
                cell.font = Font(name=THAI_FONT, size=14); cell.border = _BORDER
                cell.alignment = Alignment(vertical="top", wrap_text=True)

    _sheet("หนังสือรับ",
           ["เลขรับ", "วันที่รับ", "ที่หนังสือ", "ลงวันที่", "จาก", "ถึง/มอบให้", "เรื่อง", "การปฏิบัติ"],
           [10, 16, 16, 16, 24, 20, 34, 20],
           [[r.recv_no or "", thai_date(r.recv_date) if r.recv_date else "", r.letter_no or "",
             thai_date(r.letter_date) if r.letter_date else "", r.from_org or "", r.to_person or "",
             r.subject or "", r.action_note or ""] for r in incoming])
    if not incoming_only:
        _sheet("หนังสือส่ง",
               ["เลขที่ส่ง", "ลงวันที่", "ถึง", "เรื่อง"],
               [22, 16, 28, 40],
               [[r.send_no or "", thai_date(r.date) if r.date else "", r.to_org or "", r.subject or ""]
                for r in outgoing])

    out_dir = get_data_dir() / "documents"; out_dir.mkdir(exist_ok=True)
    path = out_dir / (f"ทะเบียนหนังสือรับ_พศ{fiscal_year}.xlsx" if incoming_only else f"ทะเบียนหนังสือ_{fiscal_year}.xlsx")
    wb.save(str(path))
    return str(path)


def _s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _i(v) -> int:
    s = _s(v)
    try:
        return int(float(s)) if s else 0
    except ValueError:
        return 0


IN_FIELDS = ["recv_no", "recv_date", "letter_no", "letter_date", "from_org", "to_person", "subject", "action_note"]
OUT_FIELDS = ["send_no", "date", "to_org", "subject"]


def _ds(v) -> str:
    """วันที่จาก Excel เป็นข้อความ วว/ดด/ปปปป (พ.ศ.) ให้แก้ในหน้าตรวจได้"""
    if isinstance(v, (date, datetime)):
        y = v.year if v.year > 2400 else v.year + 543
        return f"{v.day:02d}/{v.month:02d}/{y}"
    return _s(v)


def parse_admin_workbook(file_bytes: bytes) -> list:
    """อ่านไฟล์เป็นแถวข้อความ (ยังไม่บันทึก) [{sheet:'in'|'out', row:เลขแถว, ...ช่อง}]"""
    wb = load_workbook(BytesIO(file_bytes), data_only=True)
    rows = []
    if "หนังสือรับ" in wb.sheetnames:
        for n, row in enumerate(wb["หนังสือรับ"].iter_rows(min_row=3, values_only=True), start=3):
            if not row or not any(row):
                continue
            row = list(row) + [None] * 8
            if not (_s(row[6]) or _s(row[0])):
                continue
            r = {"sheet": "in", "row": n}
            for k, f in enumerate(IN_FIELDS):
                r[f] = _ds(row[k]) if f in ("recv_date", "letter_date") else (str(_i(row[k]) or "") if f == "recv_no" else _s(row[k]))
            rows.append(r)
    if "หนังสือส่ง" in wb.sheetnames:
        for n, row in enumerate(wb["หนังสือส่ง"].iter_rows(min_row=3, values_only=True), start=3):
            if not row or not any(row):
                continue
            row = list(row) + [None] * 4
            if not (_s(row[0]) or _s(row[3])):
                continue
            r = {"sheet": "out", "row": n}
            for k, f in enumerate(OUT_FIELDS):
                r[f] = _ds(row[k]) if f == "date" else _s(row[k])
            rows.append(r)
    return rows


def check_rows(rows: list, db) -> list:
    """ใส่ issues ให้แต่ละแถว: วันที่ไม่ถูกต้อง เลขซ้ำในระบบ เลขซ้ำในไฟล์ ไม่มีเรื่อง"""
    have_in = {(r.calendar_year, r.recv_no) for r in db.query(IncomingLetter)}
    have_out = {(r.send_no or "").replace(" ", "") for r in db.query(OutgoingLetter) if r.send_no}
    seen = set()
    for r in rows:
        iss = []
        dkeys = ("recv_date", "letter_date") if r["sheet"] == "in" else ("date",)
        for k in dkeys:
            if r.get(k) and not parse_be_date(r[k]):
                iss.append("วันที่ไม่ถูกต้อง")
                break
        if not r.get("subject"):
            iss.append("ไม่มีชื่อเรื่อง")
        if r["sheet"] == "in":
            d = parse_be_date(r.get("recv_date") or "")
            key = ("in", d.year + 543 if d else None, _i(r.get("recv_no")))
            if key[2] and key[1] and (key[1], key[2]) in have_in:
                iss.append("เลขรับซ้ำกับในระบบ")
        else:
            key = ("out", (r.get("send_no") or "").replace(" ", ""))
            if key[1] and key[1] in have_out:
                iss.append("เลขส่งซ้ำกับในระบบ")
        if key[-1] and key in seen:
            iss.append("เลขซ้ำในไฟล์")
        seen.add(key)
        r["issues"] = iss
    return rows


def save_admin_rows(rows: list, db) -> dict:
    from app.services.doc_number import parse_outgoing_seq
    fy = current_fiscal_year()
    summary = {}
    for r in rows:
        if r["sheet"] == "in":
            d = parse_be_date(r.get("recv_date") or "")
            db.add(IncomingLetter(
                # ปีทะเบียนรับมาจากวันที่รับ; ไม่มีวันที่ต้องให้ผู้ใช้ตรวจปีเดิม
                fiscal_year=current_fiscal_year(d) if d else fy,
                calendar_year=d.year + 543 if d else None, recv_no=_i(r.get("recv_no")),
                recv_date=d, letter_no=r.get("letter_no", ""),
                letter_date=parse_be_date(r.get("letter_date") or ""),
                from_org=r.get("from_org", ""), to_person=r.get("to_person", ""),
                subject=r.get("subject", ""), action_note=r.get("action_note", ""),
            ))
            summary["หนังสือรับ"] = summary.get("หนังสือรับ", 0) + 1
        else:
            d = parse_be_date(r.get("date") or "")
            send_no = r.get("send_no", "")
            db.add(OutgoingLetter(
                fiscal_year=current_fiscal_year(d) if d else fy, send_no=send_no,
                send_seq=parse_outgoing_seq(send_no), date=d,
                to_org=r.get("to_org", ""), subject=r.get("subject", ""),
            ))
            summary["หนังสือส่ง"] = summary.get("หนังสือส่ง", 0) + 1
    db.commit()
    return summary


def import_admin_workbook(file_bytes: bytes, db) -> dict:
    """นำเข้าทันทีโดยไม่ผ่านหน้าตรวจ (ใช้ในสคริปต์และเทสต์)"""
    return save_admin_rows(parse_admin_workbook(file_bytes), db)
