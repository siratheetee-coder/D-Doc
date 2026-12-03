# -*- coding: utf-8 -*-
"""
admin.py - งานธุรการ
หน้าหลักธุรการ + ทะเบียนหนังสือรับ/ส่ง + บันทึกข้อความ + คำสั่งโรงเรียน (ออก Word) + นำเข้า Excel
เลขบันทึกข้อความ/คำสั่ง ใช้ชุดเลขกลางร่วมกับทุกงาน (suggest_doc_no/commit_doc_no)
"""
import re
import uuid
import urllib.request
from urllib.parse import quote, urlparse
from pathlib import Path
from datetime import datetime

from fastapi import APIRouter, Request, Depends, Form, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse, Response
from sqlalchemy.orm import Session

from app.database import get_db, get_data_dir
from app.models import (
    School, IncomingLetter, OutgoingLetter, OfficeMemo, SchoolOrder, Person, Department,
    OfficialLetter, CertificateBatch, Student, IssuedDocNo, LetterRecipient,
)
from app.services import file_upload, incoming_register as receipt_register
from app.services.letter_tracking import task_context, read_assignment, configure_tasks
from app.routers.letter_tracking import back as _letter_back
from app.services.doc_number import (
    suggest_next, commit_number, suggest_doc_no, commit_doc_no, check_doc_no, format_doc_no, doc_year,
    parse_seq, parse_outgoing_seq, remove_issued,
)
from app.services.office_doc import render_memo, render_order, render_official_letter
from app.services.admin_io import build_admin_template, import_admin_workbook, export_admin_register
from app.services.pdf_extract import extract_letter_fields
from app.thai_utils import current_fiscal_year, parse_be_date, be_date_input, SCHOOL_LEVELS
from app.templating import templates
from app.routers.pages import get_school, _to_int, _to_float, serve_generated
from app.thai_utils import fiscal_year_options

router = APIRouter()

_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_PDF = "application/pdf"


def _ai_key() -> str:
    """AI key กลาง (หลังบ้าน) เฉพาะสมาชิก - คืน '' ถ้าไม่ใช่สมาชิก/ไม่ได้ตั้ง key"""
    from app.tenancy import current_school_id
    from app.accounts import ai_key_for
    return ai_key_for(current_school_id.get())

# ใช้ฟังก์ชันกลางจาก file_upload (alias ชื่อเดิมเพื่อความเข้ากันได้)
from app.services.file_upload import (
    SAFE_FILE_NAME as _SAFE_FILE_NAME, uploads_dir as _uploads_dir,
    detect_ext as _detect_ext, save_upload as _save_upload, fetch_file as _fetch_file,
)


def _ai_read_fields(data: bytes, ext: str) -> dict:
    """อ่านฟิลด์หนังสือด้วย AI (vision) สำหรับ PDF/รูป; docx หรือไม่มี key -> อ่านแบบข้อความ
    คืน dict คีย์เดียวกับ extract_letter_fields เสมอ (มี fallback ให้ใช้งานได้เสมอ)"""
    key = _ai_key()
    if key and ext in ("pdf", "png", "jpg", "webp"):
        from app.services.ai_extract import read_letter_fields_ai
        r = read_letter_fields_ai(data, ext, key)
        if r.get("ok"):
            return r
    # สำรอง: docx / ไม่มี key / AI พลาด -> อ่านจากข้อความตามเดิม
    return None


def _read_and_confirm(request, db, kind: str, data: bytes, ext: str, use_ai: bool):
    """เซฟไฟล์ + อ่านฟิลด์ (AI ถ้า use_ai ไม่งั้นข้อความ) + แสดงหน้าตรวจก่อนบันทึก"""
    name = _save_upload(data, ext)
    fields = None
    if use_ai:
        fields = _ai_read_fields(data, ext)
    if fields is None:
        fields = extract_letter_fields(str(_uploads_dir() / name))
    return _render_letter_confirm(request, db, kind, name, fields)


def _render_letter_confirm(request, db, kind: str, pending_file: str, fields: dict):
    """หน้ายืนยันลงทะเบียน (เติมค่าจากการอ่านไฟล์ให้แล้ว) - รองรับ incoming/outgoing/memo"""
    fy = current_fiscal_year()
    ctx = {
        "request": request, "kind": kind, "fiscal_year": fy,
        "pending_file": pending_file, "fields": fields,
        "letter_date_be": be_date_input(fields.get("letter_date")),
        "is_pdf": pending_file.lower().endswith(".pdf"),
        "is_img": pending_file.lower().endswith((".png", ".jpg", ".jpeg", ".webp")),
    }
    if kind == "incoming":
        ctx["calendar_year"] = receipt_register.current_year()
        ctx["recv_date_default"] = be_date_input(datetime.now())
        ctx["sug_recv"] = receipt_register.next_number(db, ctx["calendar_year"])
    elif kind == "outgoing":
        school = get_school(db)
        seq = suggest_next(db, "outgoing", fy)
        ctx["sug_no"] = f"{school.doc_prefix or 'ศธ'} {seq}/{doc_year('outgoing', fy)}"
    elif kind == "memo":
        ctx["school"] = get_school(db)
        ctx["sug_memo"] = suggest_doc_no(db, "memo", fy)
    else:  # order
        ctx["school"] = get_school(db)
        ctx["sug_order"] = suggest_doc_no(db, "command", fy)
    return templates.TemplateResponse("letter_confirm.html", ctx)


def _incoming_retry(request, db, msg, field, pending_file, calendar_year, v):
    """หน้าลงทะเบียนหนังสือรับแบบเติมค่าที่กรอกไว้กลับ (ไม่ต้องกรอกใหม่) + ข้อความผิดตรงช่อง"""
    fields = {"ok": True, "letter_no": v["letter_no"], "from_org": v["from_org"], "addressee": v["to_person"],
              "subject": v["subject"], "raw_text": ""}
    cy = calendar_year or receipt_register.current_year()
    ctx = {
        "request": request, "kind": "incoming", "fiscal_year": current_fiscal_year(),
        "pending_file": pending_file, "fields": fields, "letter_date_be": v["letter_date"],
        "is_pdf": pending_file.lower().endswith(".pdf"),
        "is_img": pending_file.lower().endswith((".png", ".jpg", ".jpeg", ".webp")),
        "calendar_year": cy, "recv_date_default": v["recv_date"], "sug_recv": v["recv_no"],
        "action_note": v["action_note"], "err": msg, "err_field": field,
        "next_free": receipt_register.next_number(db, cy) if 2443 <= cy <= 2743 else "",
    }
    return templates.TemplateResponse("letter_confirm.html", ctx, status_code=400)


# ---------------- Dashboard ----------------
@router.get("/admin", response_class=HTMLResponse)
def admin_dashboard(request: Request, db: Session = Depends(get_db)):
    fy = current_fiscal_year()
    return templates.TemplateResponse("admin_dashboard.html", {
        "request": request, "school": get_school(db), "fiscal_year": fy,
        "calendar_year": receipt_register.current_year(),
        "n_in": db.query(IncomingLetter).filter_by(calendar_year=receipt_register.current_year()).count(),
        # นับตามปีทะเบียน (ปีของชุดเลข) แบบเดียวกับหน้ารายการ ไม่ใช่ฟิลด์ปีงบประมาณ
        "n_out": sum(1 for r in db.query(OutgoingLetter).all()
                     if doc_year("outgoing", r.fiscal_year, r.send_no, r.date) == receipt_register.current_year()),
        "n_memo": sum(1 for r in db.query(OfficeMemo).all()
                      if doc_year("memo", r.fiscal_year, r.memo_no, r.date) == receipt_register.current_year()),
        "n_order": sum(1 for r in db.query(SchoolOrder).all()
                       if doc_year("command", r.fiscal_year, r.order_no, r.date) == receipt_register.current_year()),
        "recent_memos": db.query(OfficeMemo).order_by(OfficeMemo.id.desc()).limit(5).all(),
        "recent_orders": db.query(SchoolOrder).order_by(SchoolOrder.id.desc()).limit(5).all(),
        "setup": _admin_setup(db, get_school(db)),
        **__import__("app.services.admin_overview", fromlist=["x"]).overview(db, receipt_register.current_year()),
    })


def _admin_setup(db, school):
    from app.services.module_setup import admin_steps
    return admin_steps(db, school)


# ---------------- ทะเบียนหนังสือรับ ----------------
@router.get("/admin/incoming", response_class=HTMLResponse)
def incoming_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    cy = year if year is not None else receipt_register.current_year()
    if cy != -1 and not 2443 <= cy <= 2743:
        cy = receipt_register.current_year()
    query = db.query(IncomingLetter)
    query = query.filter(IncomingLetter.calendar_year.is_(None)) if cy == -1 else query.filter_by(calendar_year=cy)
    rows = query.order_by(IncomingLetter.recv_no, IncomingLetter.id).all()
    pending = db.query(IncomingLetter).filter(IncomingLetter.calendar_year.is_(None)).count()
    from collections import Counter
    numbers = Counter(r.recv_no for r in rows)
    return templates.TemplateResponse("incoming.html", {
        "request": request, "rows": rows, "calendar_year": cy,
        "years": receipt_register.year_options(db, cy), "pending_years": pending,
        "duplicate_numbers": {n for n, count in numbers.items() if count > 1},
        "recv_date_default": be_date_input(datetime.now()) if cy == receipt_register.current_year() else "",
        "sug_recv": receipt_register.next_number(db, cy) if cy > 0 else "",
    })


@router.post("/admin/incoming")
def incoming_add(request: Request, db: Session = Depends(get_db), fiscal_year: int = Form(0), calendar_year: int = Form(0),
                 recv_no: str = Form(""), recv_date: str = Form(""), letter_no: str = Form(""),
                 letter_date: str = Form(""), from_org: str = Form(""), to_person: str = Form(""),
                 subject: str = Form(""), action_note: str = Form(""), pending_file: str = Form("")):
    fp = pending_file.strip() if _SAFE_FILE_NAME.match(pending_file.strip()) else ""

    def retry(msg, field):
        """กรอกผิด: กลับไปหน้าฟอร์มพร้อมข้อมูลที่กรอกไว้ครบ ไฟล์แนบยังอยู่ และบอกช่องที่ผิด"""
        return _incoming_retry(request, db, msg, field, fp, calendar_year, dict(
            recv_no=recv_no, recv_date=recv_date, letter_no=letter_no, letter_date=letter_date,
            from_org=from_org, to_person=to_person, subject=subject, action_note=action_note))

    received = parse_be_date(recv_date)
    cy = calendar_year or (received.year + 543 if received else receipt_register.current_year())
    if recv_date.strip() and not received:
        return retry("วันที่รับไม่ถูกต้อง กรุณาตรวจสอบ", "recv_date")
    if not received:
        if cy != receipt_register.current_year():
            return retry("กรุณาระบุวันที่รับสำหรับทะเบียนย้อนหลัง", "recv_date")
        received = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    if cy != received.year + 543 or not 2443 <= cy <= 2743:
        calendar_year = received.year + 543
        return retry(f"วันที่รับอยู่ในปีทะเบียน {received.year + 543} ระบบเปลี่ยนปีทะเบียนให้แล้ว ตรวจเลขรับแล้วกดบันทึกอีกครั้ง", "recv_no")
    fy = received.year + 543 + (1 if received.month >= 10 else 0)
    rno = _to_int(recv_no, 0) or receipt_register.next_number(db, cy)
    if rno < 1 or receipt_register.duplicate(db, cy, rno):
        return retry(f"เลขรับ {recv_no or rno} มีในปีทะเบียน {cy} แล้ว เลขถัดไปที่ว่างคือ {receipt_register.next_number(db, cy)}", "recv_no")
    db.add(IncomingLetter(
        fiscal_year=fy, calendar_year=cy, recv_no=rno, recv_date=received,
        letter_no=letter_no.strip(), letter_date=parse_be_date(letter_date),
        from_org=from_org.strip(), to_person=to_person.strip(),
        subject=subject.strip(), action_note=action_note.strip(), file_path=fp,
    ))
    receipt_register.reserve(db, cy, rno)
    db.commit()
    return RedirectResponse(f"/admin/incoming?year={cy}", status_code=303)


@router.post("/admin/incoming/{rid}/calendar-year")
def confirm_incoming_year(rid: int, calendar_year: int = Form(...), db: Session = Depends(get_db)):
    r = db.get(IncomingLetter, rid)
    if not r:
        return _letter_back("/admin/incoming?year=-1", "ไม่พบหนังสือ", True)
    if r.calendar_year is not None:
        return _letter_back(f"/admin/incoming/{rid}", "หนังสือนี้มีปีทะเบียนแล้ว", True)
    if not 2443 <= calendar_year <= 2743:
        return _letter_back(f"/admin/incoming/{rid}", "กรุณาระบุปีทะเบียนเป็น พ.ศ. 4 หลัก", True)
    if r.recv_date and r.recv_date.year + 543 != calendar_year:
        return _letter_back(f"/admin/incoming/{rid}", "ปีทะเบียนต้องตรงกับปีของวันที่รับ", True)
    if receipt_register.duplicate(db, calendar_year, r.recv_no, r.id):
        return _letter_back(f"/admin/incoming/{rid}", "เลขรับนี้ซ้ำกับหนังสือในปีที่เลือก กรุณาตรวจทะเบียนต้นฉบับก่อน ระบบไม่ได้เปลี่ยนเลขรับ", True)
    r.calendar_year = calendar_year
    receipt_register.reserve(db, calendar_year, r.recv_no or 0)
    db.commit()
    return _letter_back(f"/admin/incoming/{rid}", "ยืนยันปีทะเบียนแล้ว โดยคงเลขรับและประวัติรับทราบเดิม")


@router.get("/admin/incoming/export.xlsx")
def incoming_export(db: Session = Depends(get_db), year: int | None = None):
    cy = year if year is not None else receipt_register.current_year()
    if cy < 2443 or cy > 2743:
        return _letter_back("/admin/incoming?year=-1", "กรุณาตรวจปีทะเบียนก่อนส่งออก", True)
    rows = db.query(IncomingLetter).filter_by(calendar_year=cy).order_by(IncomingLetter.recv_no).all()
    return serve_generated(export_admin_register(rows, [], cy, incoming_only=True), _XLSX)


@router.post("/admin/incoming/upload")
async def incoming_upload(request: Request, db: Session = Depends(get_db),
                          file: UploadFile = File(...), ai: str = Form("")):
    data = await file.read()
    ext = _detect_ext(data, file.filename or "")
    if not ext:
        return RedirectResponse("/admin/incoming?err=notpdf", status_code=303)
    return _read_and_confirm(request, db, "incoming", data, ext, use_ai=bool(ai))


@router.post("/admin/incoming/fetch")
async def incoming_fetch(request: Request, db: Session = Depends(get_db), url: str = Form("")):
    data, ext, err = _fetch_file(url)
    if err:
        return RedirectResponse(f"/admin/incoming?err={err}", status_code=303)
    name = _save_upload(data, ext)
    fields = extract_letter_fields(str(_uploads_dir() / name))
    return _render_letter_confirm(request, db, "incoming", name, fields)


@router.post("/admin/incoming/{rid}/delete")
def incoming_delete(rid: int, db: Session = Depends(get_db)):
    r = db.get(IncomingLetter, rid)
    fy = (r.calendar_year or -1) if r else receipt_register.current_year()
    if r:
        db.delete(r); db.commit()
    return RedirectResponse(f"/admin/incoming?year={fy}", status_code=303)


# ---------------- เวียนหนังสือรับ: ธุรการเสนอ -> ผอ. สั่งการ -> ครูรับทราบ ----------------
_ROUTE_LABEL = {"": "ยังไม่เวียน", "director": "รอ ผอ. สั่งการ", "sent": "เวียนแล้ว"}


def _can_endorse(request) -> bool:
    """ผู้สั่งการได้ = ผอ./รองผอ. หรือไอดีหลัก (โรงเรียนเล็กที่ ผอ. ใช้ไอดีหลักเอง)"""
    s = request.session
    return bool(s.get("director") or s.get("owner"))


def _staff_options(db, tid):
    """บุคลากรที่เลือกเป็นผู้รับได้ + ธงว่ามีบัญชีเข้าระบบไหม (ไม่มีบัญชี = ธุรการบันทึกรับทราบแทน)"""
    from app.accounts import list_teacher_accounts
    linked = {a["person_id"] for a in list_teacher_accounts(tid) if a["active"]} if tid else set()
    people = db.query(Person).filter(Person.active == True).order_by(Person.id).all()  # noqa: E712
    return [{"id": p.id, "name": p.name, "position": p.position or "", "has_account": p.id in linked,
             "has_email": bool((p.email or "").strip())} for p in people]


def _pick_ids(form) -> list:
    out = []
    for v in form.getlist("pid"):
        n = _to_int(v, 0)
        if n and n not in out:
            out.append(n)
    return out


def _add_recipients(db, r, ids, notify=True) -> list:
    """เพิ่มผู้รับ (ข้ามคนที่มีอยู่แล้ว) คืนแถวที่เพิ่มจริง · notify = แจ้งกระดิ่งรายคนเลย"""
    have = {x.person_id for x in r.recipients}
    added = []
    for pid in ids:
        p = db.get(Person, pid)
        if not p or pid in have:
            continue
        rc = LetterRecipient(person_id=pid, name=p.name)
        r.recipients.append(rc)
        added.append(rc)
    db.flush()
    if notify:
        _notify(db, r, added)
    return added


def _notify(db, r, rows) -> tuple:
    """แจ้งกระดิ่งรายคน + ส่งอีเมล คืน (ส่งอีเมลกี่คน, ไม่มีอีเมลกี่คน)"""
    from app.services.nav import create_notice
    for rc in rows:
        create_notice(db, rc.person_id, f"หนังสือเวียน: {r.subject or 'หนังสือรับ'}",
                      reason=(r.director_order or r.from_org or "")[:120],
                      link=f"/me/letters/{rc.id}", level="warn")
    return _email_letter(db, r, rows)


def _sent_msg(head: str, n: int, mail: tuple) -> str:
    """ข้อความหลังเวียน บอกครบว่าใครได้อีเมล ใครไม่มีอีเมล"""
    n_mail, n_none = mail
    msg = f"{head} {n} คน"
    if n_mail:
        msg += f" ส่งอีเมล {n_mail} คน"
    if n_none:
        msg += f" ไม่มีอีเมล {n_none} คน (แจ้งในระบบอย่างเดียว ใส่อีเมลได้ที่หน้าบัญชีครูและอีเมล)"
    return msg


def _save_emails(db, form) -> int:
    """อีเมลที่ธุรการพิมพ์ใส่ตอนเลือกผู้รับ (ช่อง email_<person_id>) บันทึกเข้าข้อมูลบุคลากร"""
    n = 0
    for key in form.keys():
        if not key.startswith("email_"):
            continue
        pid = _to_int(key[6:], 0)
        v = _clean_email(form.get(key))
        p = db.get(Person, pid) if pid else None
        if p and v and v != (p.email or "").strip():
            p.email = v
            n += 1
    if n:
        db.flush()
    return n


_MAIL_ATTACH_MAX = 10 * 1024 * 1024     # ไฟล์ใหญ่กว่านี้ไม่แนบ ให้กดลิงก์เปิดในระบบแทน


def _esc(s) -> str:
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _letter_mail_html(school, r, rcid, attached) -> str:
    from app.seller_config import SELLER
    from urllib.parse import quote
    base = (SELLER.get("base_url") or "").rstrip("/")
    path = f"/me/letters/{rcid}"
    link = (base + "/login?next=" + quote(path, safe="")) if base else path
    who = f"{_esc(r.director_name)} สั่งการ" if r.director_name else "ข้อความจากธุรการ"
    order = (f'<div style="background:#eef2ff;border-radius:10px;padding:12px 14px;margin:14px 0">'
             f'<b style="color:#4338ca">{who}</b><br>{_esc(r.director_order).replace(chr(10), "<br>")}</div>'
             if r.director_order else "")
    note = "ไฟล์หนังสือแนบมากับอีเมลนี้" if attached else "เปิดอ่านตัวหนังสือได้ที่ปุ่มด้านล่าง"
    return f"""<div style="font-family:'Sarabun','Leelawadee UI','Segoe UI',Tahoma,sans-serif;max-width:620px;margin:0 auto;color:#334155;font-size:15px;line-height:1.6">
  <div style="background:linear-gradient(135deg,#4f46e5,#7c3aed);color:#fff;padding:16px 20px;border-radius:12px 12px 0 0">
    <div style="font-size:13px;opacity:.9">หนังสือเวียน {_esc(school)}</div>
    <h2 style="margin:4px 0 0;font-size:19px">{_esc(r.subject or 'หนังสือรับ')}</h2>
  </div>
  <div style="padding:16px 20px;background:#fff">
    จาก {_esc(r.from_org or '-')}{(' ที่ ' + _esc(r.letter_no)) if r.letter_no else ''}
    {order}
    <p style="margin:0">{note} อ่านแล้วกดปุ่มรับทราบในระบบด้วย</p>
    <p style="margin:18px 0"><a href="{link}" style="background:#16a34a;color:#fff;text-decoration:none;padding:11px 24px;border-radius:9px;font-weight:700;display:inline-block">เปิดหนังสือและกดรับทราบ</a></p>
  </div>
  <div style="padding:10px 20px;color:#7b8190;font-size:12.5px">อีเมลนี้ส่งอัตโนมัติจากระบบ Easy Ekkasan เพราะคุณใส่อีเมลไว้รับหนังสือเวียน</div>
</div>"""


def _email_letter(db, r, rows):
    """ส่งหนังสือเวียนเข้าอีเมลผู้รับที่ใส่อีเมลไว้ (เธรดแยก หน้าเว็บไม่ต้องรอ)"""
    jobs = []
    school = get_school(db).name or ""
    attach = None
    if r.file_path and _SAFE_FILE_NAME.match(r.file_path):
        f = _uploads_dir() / r.file_path
        try:
            if f.exists() and f.stat().st_size <= _MAIL_ATTACH_MAX:
                ext = Path(r.file_path).suffix
                attach = (f"หนังสือ{(' ' + str(r.recv_no)) if r.recv_no else ''}{ext}", f.read_bytes())
        except OSError:
            attach = None
    n_none = 0
    for rc in rows:
        p = db.get(Person, rc.person_id)
        to = ((p.email if p else "") or "").strip()
        if to:
            rc.email_status, rc.email_to = "sending", to
            jobs.append((rc.id, to, f"[หนังสือเวียน] {r.subject or 'หนังสือรับ'}",
                         _letter_mail_html(school, r, rc.id, bool(attach))))
        else:
            rc.email_status, rc.email_to = "none", ""
            n_none += 1
    db.flush()
    if not jobs:
        return 0, n_none
    import contextvars
    import threading
    from sqlalchemy import event
    from app.services.mailer import send_email
    from app.tenancy import current_school_id, session_for

    def run():
        sid = current_school_id.get()
        for rcid, to, subject, html in jobs:
            try:
                ok = send_email(to, subject, html, attachments=[attach] if attach else None)
            except Exception as e:      # noqa: BLE001
                print("[letter-mail] ส่งไม่สำเร็จ:", e)
                ok = False
            try:                        # บันทึกผลรายคน ให้ธุรการเห็นว่าใครได้อีเมล ใครส่งไม่สำเร็จ
                with session_for(sid) as s2:
                    rc2 = s2.get(LetterRecipient, rcid)
                    if rc2:
                        rc2.email_status = "sent" if ok else "failed"
                        rc2.email_at = datetime.now()
                        s2.commit()
            except Exception as e:      # noqa: BLE001
                print("[letter-mail] บันทึกผลไม่สำเร็จ:", e)

    def start(_session):
        # copy_context: ให้เธรดรู้ว่าเป็นโรงเรียนไหน (ระบบตัวอย่างจะไม่ส่งอีเมลจริง)
        ctx = contextvars.copy_context()
        threading.Thread(target=ctx.run, args=(run,), daemon=True).start()

    # เริ่มส่งหลังบันทึกผู้รับลงฐานข้อมูลแล้ว (เธรดจะได้เจอแถวผู้รับและเขียนผลกลับได้)
    event.listen(db, "after_commit", start, once=True)
    return len(jobs), n_none


def _signer(db, request):
    """ชื่อ + ไฟล์ลายเซ็นของผู้สั่งการ: บัญชีที่ผูกบุคลากร > ชื่อ ผอ. ในตั้งค่า"""
    from app.services.signature import _norm
    p = db.get(Person, request.session.get("person_id") or 0)
    if p:
        return p.name, p.signature or ""
    name = (get_school(db).director_name or "").strip() or (request.session.get("name") or "")
    for q in db.query(Person).filter(Person.signature != "").all():
        if _norm(q.name) == _norm(name):
            return name, q.signature
    return name, ""


def _signer_self(db, request):
    """ชื่อ + ลายเซ็นของคนที่กดเอง (ธุรการ) ไม่เดาเป็น ผอ."""
    p = db.get(Person, request.session.get("person_id") or 0)
    if p:
        return p.name, p.signature or ""
    return (request.session.get("name") or ""), ""


def _stamped_response(db, r):
    from app.services.letter_stamp import stamp_letter
    from urllib.parse import quote
    if not r.file_path or not _SAFE_FILE_NAME.match(r.file_path):
        return None
    src = _uploads_dir() / r.file_path
    if not src.exists() or src.suffix.lower() not in (".pdf", ".png", ".jpg", ".jpeg", ".webp"):
        return None
    data = stamp_letter(src, r, get_school(db).name or "")
    name = f"หนังสือรับ {r.recv_no or ''} เกษียณ.pdf".replace("  ", " ")
    return Response(content=data, media_type=_PDF,
                    headers={"Content-Disposition": f"inline; filename*=utf-8''{quote(name)}"})


@router.get("/admin/incoming/{rid}/stamped.pdf")
def incoming_stamped(rid: int, db: Session = Depends(get_db)):
    r = db.get(IncomingLetter, rid)
    resp = _stamped_response(db, r) if r else None
    return resp or RedirectResponse(f"/admin/incoming/{rid}", status_code=303)


@router.get("/admin/incoming/{rid}", response_class=HTMLResponse)
def incoming_detail(rid: int, request: Request, db: Session = Depends(get_db), msg: str = "", err: str = ""):
    r = db.get(IncomingLetter, rid)
    if not r:
        return RedirectResponse("/admin/incoming", status_code=303)
    acked = sum(1 for x in r.recipients if x.ack_at)
    return templates.TemplateResponse("incoming_detail.html", {
        "calendar_year": r.calendar_year, "calendar_current_year": receipt_register.current_year(),
        "request": request, "r": r, "msg": msg, "status_label": _ROUTE_LABEL.get(r.route_status or "", ""),
        "staff": _staff_options(db, request.session.get("tid")), "acked": acked,
        "picked": {x.person_id for x in r.recipients}, "can_endorse": _can_endorse(request),
        "director_name": get_school(db).director_name or "",
        "err": err, "can_review": _can_endorse(request), **task_context(r),
    })


# ---------------- แก้ไขข้อมูลทะเบียน (ไม่แตะการเวียน/รับทราบ/รายงานผล) ----------------
def _who(request):
    return (request.session.get("name") or request.session.get("username") or "").strip()


async def _replace_file(upload):
    """ไฟล์ใหม่ (ถ้าเลือก) -> ชื่อไฟล์ที่เก็บแล้ว, '' = ไม่เปลี่ยน, None = ไฟล์ไม่รองรับ"""
    if not upload or not getattr(upload, "filename", ""):
        return ""
    data = await upload.read()
    if not data:
        return ""
    ext = _detect_ext(data, upload.filename or "")
    return _save_upload(data, ext) if ext else None


@router.get("/admin/incoming/{rid}/edit", response_class=HTMLResponse)
def incoming_edit_page(rid: int, request: Request, db: Session = Depends(get_db), err: str = ""):
    from app.services.letter_edit import INCOMING_FIELDS, history_rows
    r = db.get(IncomingLetter, rid)
    if not r:
        return RedirectResponse("/admin/incoming", status_code=303)
    return templates.TemplateResponse("letter_edit.html", {
        "request": request, "kind": "incoming", "r": r, "err": err, "be": be_date_input,
        "history": history_rows(r, INCOMING_FIELDS), "back": f"/admin/incoming/{rid}",
    })


@router.post("/admin/incoming/{rid}/edit")
async def incoming_edit_save(rid: int, request: Request, db: Session = Depends(get_db),
                             subject: str = Form(""), letter_no: str = Form(""), letter_date: str = Form(""),
                             from_org: str = Form(""), to_person: str = Form(""), recv_date: str = Form(""),
                             action_note: str = Form(""), file: UploadFile = File(None)):
    from app.services.letter_edit import INCOMING_FIELDS, apply
    r = db.get(IncomingLetter, rid)
    if not r:
        return RedirectResponse("/admin/incoming", status_code=303)
    back = f"/admin/incoming/{rid}/edit"
    if not subject.strip():
        return RedirectResponse(back + "?err=" + quote("กรอกเรื่องก่อนบันทึก"), status_code=303)
    new = {"subject": subject.strip(), "letter_no": letter_no.strip(), "from_org": from_org.strip(),
           "to_person": to_person.strip(), "action_note": action_note.strip()}
    if letter_date.strip():
        d = parse_be_date(letter_date)
        if not d:
            return RedirectResponse(back + "?err=" + quote("ลงวันที่ไม่ถูกต้อง (วว/ดด/ปปปป พ.ศ.)"), status_code=303)
        new["letter_date"] = d
    else:
        new["letter_date"] = None
    if recv_date.strip():
        d = parse_be_date(recv_date)
        if not d:
            return RedirectResponse(back + "?err=" + quote("วันที่รับไม่ถูกต้อง (วว/ดด/ปปปป พ.ศ.)"), status_code=303)
        if r.calendar_year and d.year + 543 != r.calendar_year:
            return RedirectResponse(back + "?err=" + quote(
                f"วันที่รับต้องอยู่ในปีทะเบียน {r.calendar_year} เพราะเลขรับ {r.recv_no} เป็นของปีนั้น"), status_code=303)
        new["recv_date"] = d.replace(hour=r.recv_date.hour, minute=r.recv_date.minute) if r.recv_date else d
    fp = await _replace_file(file)
    if fp is None:
        return RedirectResponse(back + "?err=" + quote("ไฟล์ต้องเป็น PDF Word หรือรูปภาพ"), status_code=303)
    if fp:
        new["file_path"] = fp
    changed = apply(r, new, INCOMING_FIELDS, _who(request))
    db.commit()
    msg = ("แก้ไขแล้ว: " + " ".join(changed)) if changed else "ไม่มีข้อมูลที่เปลี่ยน"
    return RedirectResponse(f"/admin/incoming/{rid}?msg=" + quote(msg), status_code=303)


@router.get("/admin/outgoing/{rid}/edit", response_class=HTMLResponse)
def outgoing_edit_page(rid: int, request: Request, db: Session = Depends(get_db), err: str = ""):
    from app.services.letter_edit import OUTGOING_FIELDS, history_rows
    r = db.get(OutgoingLetter, rid)
    if not r:
        return RedirectResponse("/admin/outgoing", status_code=303)
    return templates.TemplateResponse("letter_edit.html", {
        "request": request, "kind": "outgoing", "r": r, "err": err, "be": be_date_input,
        "history": history_rows(r, OUTGOING_FIELDS), "back": "/admin/outgoing",
    })


@router.post("/admin/outgoing/{rid}/edit")
async def outgoing_edit_save(rid: int, request: Request, db: Session = Depends(get_db),
                             subject: str = Form(""), date: str = Form(""), to_org: str = Form(""),
                             file: UploadFile = File(None)):
    from app.models import IssuedDocNo
    from app.services.letter_edit import OUTGOING_FIELDS, apply
    r = db.get(OutgoingLetter, rid)
    if not r:
        return RedirectResponse("/admin/outgoing", status_code=303)
    back = f"/admin/outgoing/{rid}/edit"
    if not subject.strip():
        return RedirectResponse(back + "?err=" + quote("กรอกเรื่องก่อนบันทึก"), status_code=303)
    new = {"subject": subject.strip(), "to_org": to_org.strip()}
    if date.strip():
        d = parse_be_date(date)
        if not d:
            return RedirectResponse(back + "?err=" + quote("ลงวันที่ไม่ถูกต้อง (วว/ดด/ปปปป พ.ศ.)"), status_code=303)
        if r.date and doc_year("outgoing", r.fiscal_year, r.send_no, d) != doc_year("outgoing", r.fiscal_year, r.send_no, r.date):
            return RedirectResponse(back + "?err=" + quote("ลงวันที่ใหม่อยู่คนละปีทะเบียนกับเลขที่ส่ง"), status_code=303)
        new["date"] = d
    fp = await _replace_file(file)
    if fp is None:
        return RedirectResponse(back + "?err=" + quote("ไฟล์ต้องเป็น PDF Word หรือรูปภาพ"), status_code=303)
    if fp:
        new["file_path"] = fp
    changed = apply(r, new, OUTGOING_FIELDS, _who(request))
    # ทะเบียนเลขกลาง: เรื่อง/วันที่ของเลขนี้ให้ตรงกัน
    for row in db.query(IssuedDocNo).filter_by(source="outgoing_register", ref_id=r.id).all():
        row.subject = r.subject
        if r.date:
            row.date = r.date
    db.commit()
    msg = ("แก้ไขแล้ว: " + " ".join(changed)) if changed else "ไม่มีข้อมูลที่เปลี่ยน"
    return RedirectResponse("/admin/outgoing?msg=" + quote(msg), status_code=303)


@router.post("/admin/incoming/{rid}/route")
async def incoming_route(rid: int, request: Request, db: Session = Depends(get_db)):
    """ธุรการ: director = เสนอ ผอ. สั่งการ, send = เวียนเลย (ไม่ผ่าน ผอ.), add = เวียนเพิ่ม, recall = ดึงกลับ"""
    r = db.get(IncomingLetter, rid)
    if not r:
        return RedirectResponse("/admin/incoming", status_code=303)
    form = await request.form()
    action = form.get("action", "")
    note = (form.get("note") or "").strip()[:2000]
    ids = _pick_ids(form)
    back = f"/admin/incoming/{rid}"
    if action != "recall":
        _save_emails(db, form)
    if action == "recall" and r.route_status == "director":
        r.route_status = ""
        db.commit()
        return RedirectResponse(back + "?msg=ดึงกลับจาก ผอ. แล้ว", status_code=303)
    assignment = None
    if action in ("director", "send", "add"):
        valid = {p.id for p in db.query(Person).filter(Person.id.in_(ids), Person.active == True).all()}
        ids = [pid for pid in ids if pid in valid]
        if action in ("send", "add") and not ids:
            return _letter_back(back, "เลือกผู้รับอย่างน้อย 1 คน", True)
        if action == "add" and r.route_status != "sent":
            return _letter_back(back, "กรุณาสั่งการหรือส่งเวียนหนังสือก่อนเพิ่มผู้รับ", True)
        if action in ("director", "send") and r.route_status != "sent":
            try:
                assignment = read_assignment(form, ids)
            except ValueError as e:
                return _letter_back(back, str(e), True)
    if action == "director" and r.route_status != "sent":
        r.route_status, r.route_note = "director", note
        r.route_by, r.route_sig = _signer_self(db, request)
        r.route_at = datetime.now()
        # ผู้รับที่ธุรการเลือก = ข้อเสนอ ผอ. แก้ได้ตอนสั่งการ (ยังไม่แจ้งครูจนกว่า ผอ. จะสั่ง)
        r.recipients = [x for x in r.recipients if x.person_id in ids]
        _add_recipients(db, r, ids, notify=False)
        configure_tasks(r, assignment)
        db.commit()
        return RedirectResponse(back + "?msg=เสนอ ผอ. แล้ว รอ ผอ. สั่งการ", status_code=303)
    if action in ("send", "add"):
        first_send = action == "send" and r.route_status != "sent"
        if action == "send" and r.route_status != "sent":
            r.director_order = note or r.director_order
            r.route_status, r.sent_at = "sent", datetime.now()
            if note and not r.action_note:
                r.action_note = note[:200]
        if first_send:
            r.recipients = [x for x in r.recipients if x.person_id in ids]
        added = _add_recipients(db, r, ids, notify=False)
        if first_send:
            configure_tasks(r, assignment)
        notified = r.recipients if first_send else added
        mail = _notify(db, r, notified)
        db.commit()
        return RedirectResponse(back + "?msg=" + _sent_msg("เวียนถึง", len(notified), mail), status_code=303)
    return RedirectResponse(back, status_code=303)


@router.post("/admin/incoming/{rid}/endorse")
async def incoming_endorse(rid: int, request: Request, db: Session = Depends(get_db)):
    """ผอ. สั่งการ + เลือกผู้รับ -> เวียนถึงครูทันที"""
    if not _can_endorse(request):
        return RedirectResponse(f"/admin/incoming/{rid}", status_code=303)
    r = db.get(IncomingLetter, rid)
    if not r or r.route_status == "sent":
        return RedirectResponse("/approvals?err=หนังสือนี้สั่งการไปแล้ว", status_code=303)
    form = await request.form()
    order = (form.get("order") or "").strip()[:2000] or "ทราบ"
    ids = _pick_ids(form)
    valid = {p.id for p in db.query(Person).filter(Person.id.in_(ids), Person.active == True).all()}
    ids = [pid for pid in ids if pid in valid]
    if not ids:
        return _letter_back(f"/admin/incoming/{rid}", "เลือกผู้รับอย่างน้อย 1 คนก่อนสั่งการและเวียนหนังสือ", True)
    try:
        assignment = read_assignment(form, ids)
    except ValueError as e:
        return _letter_back(f"/admin/incoming/{rid}", str(e), True)
    _save_emails(db, form)
    r.director_order = order
    r.director_name, r.director_sig = _signer(db, request)
    r.director_at = r.sent_at = datetime.now()
    r.route_status = "sent"
    if not r.action_note:
        r.action_note = order[:200]
    r.recipients = [x for x in r.recipients if x.person_id in ids]
    _add_recipients(db, r, ids, notify=False)
    configure_tasks(r, assignment)
    mail = _notify(db, r, r.recipients)
    n = len(r.recipients)
    db.commit()
    dest = "/approvals" if request.session.get("director") and not request.session.get("owner") else f"/admin/incoming/{rid}"
    return RedirectResponse(dest + "?msg=" + _sent_msg("สั่งการแล้ว เวียนถึง", n, mail), status_code=303)


@router.post("/admin/incoming/{rid}/remind")
def incoming_remind(rid: int, db: Session = Depends(get_db)):
    """ส่งอีเมลเตือนอีกครั้ง เฉพาะคนที่ยังไม่รับทราบ (ใช้อีเมลล่าสุดในข้อมูลบุคลากร)"""
    r = db.get(IncomingLetter, rid)
    if not r or r.route_status != "sent":
        return RedirectResponse(f"/admin/incoming/{rid}", status_code=303)
    waiting = [x for x in r.recipients if not x.ack_at]
    mail = _email_letter(db, r, waiting) if waiting else (0, 0)
    db.commit()
    msg = ("ทุกคนรับทราบแล้ว" if not waiting
           else _sent_msg("เตือนคนที่ยังไม่รับทราบ", len(waiting), mail))
    return RedirectResponse(f"/admin/incoming/{rid}?msg={msg}#recipients", status_code=303)


@router.post("/admin/incoming/{rid}/ack/{rcid}")
def incoming_ack_for(rid: int, rcid: int, request: Request, db: Session = Depends(get_db)):
    """ธุรการบันทึกรับทราบแทน (ครูที่ไม่มีบัญชี/ลงชื่อในกระดาษ) กดซ้ำ = ยกเลิก"""
    rc = db.get(LetterRecipient, rcid)
    if rc and rc.letter_id == rid:
        if rc.ack_at and rc.ack_by:
            rc.ack_at, rc.ack_by = None, ""
        elif not rc.ack_at:
            rc.ack_at, rc.ack_by = datetime.now(), (request.session.get("name") or "ธุรการ")
        db.commit()
    return RedirectResponse(f"/admin/incoming/{rid}#recipients", status_code=303)


# ---------------- บัญชีครู + อีเมลรับหนังสือ (หน้าในงานธุรการ) ----------------
_EMAIL_RX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _clean_email(v) -> str | None:
    """คืนอีเมลที่ใช้ได้ / '' = ลบ / None = รูปแบบผิด"""
    v = (v or "").strip()[:200]
    if not v:
        return ""
    return v if _EMAIL_RX.match(v) else None


def _random_password() -> str:
    """รหัสอ่านออกเสียงได้ + ตัวเลข 3 หลัก (เกณฑ์เดียวกับปุ่มสุ่มหน้าบัญชีครู)"""
    import secrets
    from app.accounts import password_problem
    c, v = "bcdfghjkmnpqrstvwxz", "aeiou"
    while True:
        s = "".join(secrets.choice(c) + secrets.choice(v) for _ in range(3)).capitalize()
        s += "".join(secrets.choice("23456789") for _ in range(3))
        if not password_problem(s):
            return s


def _staff_accounts_ctx(request, db, **extra):
    from app.accounts import list_teacher_accounts
    tid = request.session.get("tid")
    acc = {a["person_id"]: a for a in list_teacher_accounts(tid)} if tid else {}
    people = db.query(Person).filter(Person.active == True).order_by(Person.id).all()  # noqa: E712
    rows = [{"p": p, "acc": acc.get(p.id)} for p in people]
    ctx = {"request": request, "rows": rows, "is_owner": bool(request.session.get("owner")),
           "n_none": sum(1 for x in rows if not x["acc"]),
           "n_email": sum(1 for x in rows if (x["p"].email or "").strip()),
           "msg": "", "err": "", "created": None}
    ctx.update(extra)
    return ctx


@router.get("/admin/staff-accounts", response_class=HTMLResponse)
def staff_accounts_page(request: Request, db: Session = Depends(get_db), msg: str = "", err: str = ""):
    # ย้ายไปจัดการผู้ใช้: อีเมล -> /users/emails, สร้างบัญชีครู -> /users/teachers/new
    return RedirectResponse("/users/emails", status_code=303)


@router.post("/admin/staff-accounts/create", response_class=HTMLResponse)
async def staff_accounts_create(request: Request, db: Session = Depends(get_db)):
    """ไอดีหลักกดสร้างบัญชีครูให้หลายคนทีเดียว ระบบตั้งไอดี+รหัสให้ แสดงรหัสครั้งเดียว"""
    if not request.session.get("owner"):
        return RedirectResponse("/admin/staff-accounts?err=ให้ไอดีหลักของโรงเรียนเป็นคนสร้างบัญชี", status_code=303)
    from app.accounts import add_teacher_account, audit
    tid = request.session.get("tid")
    created, failed = [], []
    for pid in _pick_ids(await request.form()):
        p = db.get(Person, pid)
        if not p or not p.active:
            continue
        pw = _random_password()
        res = add_teacher_account(tid, pid, f"kru{pid}", pw, display_name=p.name)
        if res.get("ok"):
            created.append({"name": p.name, "username": res["username"], "password": pw})
            audit("teacher.add", request=request, target=res["username"], detail=f"ผูกกับบุคลากร: {p.name}")
        else:
            failed.append(f"{p.name}: {res.get('error', '')}")
    if not created:
        return RedirectResponse("/admin/staff-accounts?err=" + ("ไม่ได้เลือกครู" if not failed else " ".join(failed)),
                                status_code=303)
    # เรนเดอร์ตรง (ไม่ redirect) รหัสผ่านอยู่ในหน้านี้ครั้งเดียว ไม่ผ่าน URL/session
    return templates.TemplateResponse("staff_accounts.html", _staff_accounts_ctx(
        request, db, created=created, err=" ".join(failed)))


@router.post("/admin/staff-accounts/email/{pid}")
def staff_email_set(pid: int, db: Session = Depends(get_db), email: str = Form("")):
    p = db.get(Person, pid)
    v = _clean_email(email)
    if not p:
        return RedirectResponse("/admin/staff-accounts", status_code=303)
    if v is None:
        return RedirectResponse(f"/admin/staff-accounts?err=อีเมลของ {p.name} ไม่ถูกรูปแบบ", status_code=303)
    p.email = v
    db.commit()
    return RedirectResponse(f"/admin/staff-accounts?msg=บันทึกอีเมลของ {p.name} แล้ว", status_code=303)


@router.post("/me/email")
def my_email_set(request: Request, db: Session = Depends(get_db), email: str = Form(""), back: str = Form("")):
    """ครูใส่อีเมลของตัวเอง ใช้รับหนังสือเวียนและแจ้งผลต่าง ๆ ทางอีเมล"""
    dest = back if back in ("/me/letters", "/account/profile") else "/me/letters"
    p = db.get(Person, request.session.get("person_id") or 0)
    v = _clean_email(email)
    if not p:
        return RedirectResponse(dest, status_code=303)
    if v is None:
        return RedirectResponse(dest + "?email=bad", status_code=303)
    p.email = v
    db.commit()
    return RedirectResponse(dest + ("?email=ok" if v else "?email=off"), status_code=303)


@router.post("/me/phone")
def my_phone_set(request: Request, db: Session = Depends(get_db), phone: str = Form("")):
    """ครูแก้เบอร์โทรของตัวเองในทะเบียนบุคลากร (ใช้ในใบลา ไปราชการ และให้งานบุคคลติดต่อ)"""
    p = db.get(Person, request.session.get("person_id") or 0)
    if not p:
        return RedirectResponse("/account/profile", status_code=303)
    v = re.sub(r"[^0-9+\- ]", "", phone or "").strip()[:20]
    if v and len(re.sub(r"\D", "", v)) < 9:
        return RedirectResponse("/account/profile?phone=bad#email", status_code=303)
    p.phone = v
    db.commit()
    return RedirectResponse("/account/profile?phone=ok#email", status_code=303)


# ---------------- หนังสือถึงฉัน (ครูทุกบัญชีที่ผูกบุคลากร ไม่ขึ้นกับงานที่ซื้อ) ----------------
def _my_rc(db, request, rcid):
    rc = db.get(LetterRecipient, rcid)
    pid = request.session.get("person_id")
    ok = rc and pid and rc.person_id == pid and rc.letter.route_status == "sent"
    return rc if ok else None


@router.get("/me/letters", response_class=HTMLResponse)
def my_letters(request: Request, db: Session = Depends(get_db), email: str = ""):
    pid = request.session.get("person_id") or 0
    me = db.get(Person, pid) if pid else None
    rows = (db.query(LetterRecipient).join(IncomingLetter)
            .filter(LetterRecipient.person_id == pid, IncomingLetter.route_status == "sent")
            .order_by(LetterRecipient.ack_at.isnot(None), LetterRecipient.id.desc()).limit(300).all())
    return templates.TemplateResponse("my_letters.html", {
        "request": request, "rows": rows, "linked": bool(pid),
        "pending": sum(1 for x in rows if not x.ack_at),
        "my_email": (me.email or "") if me else "", "email_msg": email,
    })


@router.get("/me/letters/{rcid}", response_class=HTMLResponse)
def my_letter(rcid: int, request: Request, db: Session = Depends(get_db), msg: str = "", err: str = ""):
    rc = _my_rc(db, request, rcid)
    if not rc:
        return RedirectResponse("/me/letters", status_code=303)
    return templates.TemplateResponse("my_letter.html", {"request": request, "rc": rc, "r": rc.letter, "msg": msg, "err": err, **task_context(rc.letter)})


@router.post("/me/letters/{rcid}/ack")
def my_letter_ack(rcid: int, request: Request, db: Session = Depends(get_db)):
    rc = _my_rc(db, request, rcid)
    if rc and not rc.ack_at:
        rc.ack_at, rc.ack_by = datetime.now(), ""
        db.commit()
    return RedirectResponse(f"/me/letters/{rcid}" if rc else "/me/letters", status_code=303)


@router.get("/me/letters/{rcid}/file")
def my_letter_file(rcid: int, request: Request, db: Session = Depends(get_db)):
    rc = _my_rc(db, request, rcid)
    if not rc or not rc.letter.file_path:
        return RedirectResponse("/me/letters", status_code=303)
    return serve_uploaded(rc.letter.file_path)


@router.get("/me/letters/{rcid}/stamped.pdf")
def my_letter_stamped(rcid: int, request: Request, db: Session = Depends(get_db)):
    rc = _my_rc(db, request, rcid)
    resp = _stamped_response(db, rc.letter) if rc else None
    return resp or RedirectResponse("/me/letters", status_code=303)


# ---------------- ทะเบียนหนังสือส่ง ----------------
@router.get("/admin/outgoing", response_class=HTMLResponse)
def outgoing_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    cy = year or doc_year('outgoing', current_fiscal_year())
    letters = db.query(OutgoingLetter).all()
    rows = sorted([r for r in letters if doc_year('outgoing',r.fiscal_year,r.send_no,r.date)==cy], key=lambda r:r.send_seq or 0)
    years = fiscal_year_options([doc_year('outgoing',r.fiscal_year,r.send_no,r.date) for r in letters],cy)
    fy = cy
    school = get_school(db)
    seq = suggest_next(db, 'outgoing', cy, exact_year=True)
    sug_no = f"{school.doc_prefix or 'ศธ'} {seq}/{cy}"
    from app.services.admin_lists import outgoing_items
    items = outgoing_items(db, cy, rows, db.query(OfficialLetter).all())
    return templates.TemplateResponse("outgoing.html", {
        "request": request, "rows": rows, "items": items, "fiscal_year": fy, "years": years, "sug_no": sug_no,
    })


@router.post("/admin/outgoing")
def outgoing_add(db: Session = Depends(get_db), fiscal_year: int = Form(...),
                 send_no: str = Form(""), date: str = Form(""), to_org: str = Form(""),
                 subject: str = Form(""), pending_file: str = Form("")):
    fy = _to_int(fiscal_year, current_fiscal_year())
    from app.services.doc_number import parse_outgoing_seq
    seq = parse_outgoing_seq(send_no) or suggest_next(db, "outgoing", fy)
    send_no = send_no.strip() or format_doc_no(seq, doc_year('outgoing',fy,date=parse_be_date(date)))
    fp = pending_file.strip() if _SAFE_FILE_NAME.match(pending_file.strip()) else ""
    letter = OutgoingLetter(
        fiscal_year=fy, send_seq=seq, send_no=send_no.strip(),
        date=parse_be_date(date), to_org=to_org.strip(), subject=subject.strip(), file_path=fp,
    )
    db.add(letter); db.flush()
    commit_doc_no(db, "outgoing", fy, send_no, source="outgoing_register", ref_id=letter.id,
                  subject=letter.subject, date=letter.date)
    db.commit()
    return RedirectResponse("/admin/outgoing", status_code=303)


@router.post("/admin/outgoing/upload")
async def outgoing_upload(request: Request, db: Session = Depends(get_db),
                          file: UploadFile = File(...), ai: str = Form("")):
    data = await file.read()
    ext = _detect_ext(data, file.filename or "")
    if not ext:
        return RedirectResponse("/admin/outgoing?err=notpdf", status_code=303)
    return _read_and_confirm(request, db, "outgoing", data, ext, use_ai=bool(ai))


@router.post("/admin/outgoing/fetch")
async def outgoing_fetch(request: Request, db: Session = Depends(get_db), url: str = Form("")):
    data, ext, err = _fetch_file(url)
    if err:
        return RedirectResponse(f"/admin/outgoing?err={err}", status_code=303)
    name = _save_upload(data, ext)
    fields = extract_letter_fields(str(_uploads_dir() / name))
    return _render_letter_confirm(request, db, "outgoing", name, fields)


# ---------------- เสิร์ฟไฟล์ PDF/Word ที่อัปโหลด/แนบ ----------------
@router.get("/admin/uploaded/{name}")
def serve_uploaded(name: str):
    if not _SAFE_FILE_NAME.match(name):     # กัน path traversal (รับ .pdf/.docx)
        return RedirectResponse("/admin", status_code=303)
    path = _uploads_dir() / name
    if not path.exists():
        return RedirectResponse("/admin", status_code=303)
    low = name.lower()
    if low.endswith(".pdf"):
        # PDF: inline ให้แสดงใน iframe/แท็บ ไม่บังคับดาวน์โหลด
        return FileResponse(str(path), media_type=_PDF, content_disposition_type="inline")
    img_mt = {".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp"}
    for ext, mt in img_mt.items():
        if low.endswith(ext):                # รูป: inline ใช้พรีวิวเกียรติบัตร
            return FileResponse(str(path), media_type=mt, content_disposition_type="inline")
    # Word: ให้เปิด/ดาวน์โหลด (เบราว์เซอร์เปิด docx ใน iframe ไม่ได้)
    return FileResponse(str(path), media_type=_DOCX, filename=name)


@router.post("/admin/outgoing/{rid}/delete")
def outgoing_delete(rid: int, db: Session = Depends(get_db)):
    r = db.get(OutgoingLetter, rid)
    if r:
        remove_issued(db, "outgoing_register", r.id, "outgoing")
        db.delete(r); db.commit()
    return RedirectResponse("/admin/outgoing", status_code=303)


# ---------------- บันทึกข้อความ ----------------
_SOURCE_LABEL = {"procurement": "พัสดุ", "finance": "การเงิน", "lunch": "อาหารกลางวัน"}


def _external_issued(db: Session, doc_type: str):
    """เลขในทะเบียนกลางที่ออกโดยงานอื่น (ไม่ใช่ธุรการ) - โชว์อ่านอย่างเดียว + ลิงก์ดูต้นทาง
    เพื่อให้หน้าธุรการเห็นเลขทั้งหมดของประเภทนั้น ไม่ใช่แค่ที่ธุรการสร้างเอง"""
    from app.services.doc_register import records
    rows = [r for r in records(db) if r.doc_type == doc_type and r.source and r.source != 'admin']
    rows.sort(key=lambda r:(r.fiscal_year,r.seq),reverse=True)
    labels = dict(_SOURCE_LABEL, asset_audit='ตรวจพัสดุประจำปี', outgoing_register='ทะเบียนหนังสือส่ง')
    return [{"full_no":r.full_no,"subject":r.subject,"date":r.date,"source":r.source,
             "source_label":labels.get(r.source,r.source),"href":r.href} for r in rows]



def _list_ctx(db, doc_type, rows, no_field, base, year):
    from app.services.admin_lists import doc_items
    items = doc_items(db, doc_type, rows, no_field, base)
    cy = year or doc_year(doc_type, current_fiscal_year())
    years = sorted({i["year"] for i in items if i["year"]} | {cy}, reverse=True)
    if year != 0:
        items = [i for i in items if i["year"] == cy]
    return {"items": items, "list_year": cy if year != 0 else 0, "list_years": years}


@router.get("/admin/memos", response_class=HTMLResponse)
def memos_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    return _memos_view(request, db, False, year)


@router.get("/admin/memos/new", response_class=HTMLResponse)
def memos_new(request: Request, db: Session = Depends(get_db)):
    return _memos_view(request, db, True, None)


def _memos_view(request, db, new, year):
    fy = current_fiscal_year()
    rows = db.query(OfficeMemo).order_by(OfficeMemo.id.desc()).all()
    school = get_school(db)
    return templates.TemplateResponse("memos.html", {
        "request": request, "rows": rows, "fiscal_year": fy, "school": school, "new": new,
        **_list_ctx(db, "memo", rows, "memo_no", "/admin/memos", year),
        "sug_memo": suggest_doc_no(db, "memo", fy),
        "external": _external_issued(db, "memo"),
        "persons": db.query(Person).order_by(Person.name).all(),
        "departments": db.query(Department).order_by(Department.name).all(),
    })


@router.post("/admin/memos")
def memo_create(db: Session = Depends(get_db), fiscal_year: str = Form(""), memo_no: str = Form(""),
                date: str = Form(""), from_dept: str = Form(""), to_person: str = Form(""),
                subject: str = Form(""), body: str = Form(""),
                signer_name: str = Form(""), signer_position: str = Form(""),
                pending_file: str = Form("")):
    fy = _to_int(fiscal_year, current_fiscal_year())
    no = memo_no.strip() or suggest_doc_no(db, "memo", fy)
    from app.services.doc_number import parse_seq
    fp = pending_file.strip() if _SAFE_FILE_NAME.match(pending_file.strip()) else ""
    m = OfficeMemo(fiscal_year=fy, memo_no=no, seq=parse_seq(no), date=parse_be_date(date),
                   from_dept=from_dept.strip(), to_person=to_person.strip(),
                   subject=subject.strip(), body=body, signer_name=signer_name.strip(),
                   signer_position=signer_position.strip(), file_path=fp)
    db.add(m); db.flush()
    commit_doc_no(db, "memo", fy, no, source="admin", ref_id=m.id, subject=m.subject, date=m.date)
    db.commit(); db.refresh(m)
    return RedirectResponse(f"/admin/memos/{m.id}", status_code=303)


@router.post("/admin/memos/upload")
async def memo_upload(request: Request, db: Session = Depends(get_db),
                      file: UploadFile = File(...), ai: str = Form("")):
    data = await file.read()
    ext = _detect_ext(data, file.filename or "")
    if not ext:
        return RedirectResponse("/admin/memos?err=notpdf", status_code=303)
    return _read_and_confirm(request, db, "memo", data, ext, use_ai=bool(ai))


@router.post("/admin/memos/fetch")
async def memo_fetch(request: Request, db: Session = Depends(get_db), url: str = Form("")):
    data, ext, err = _fetch_file(url)
    if err:
        return RedirectResponse(f"/admin/memos?err={err}", status_code=303)
    name = _save_upload(data, ext)
    fields = extract_letter_fields(str(_uploads_dir() / name))
    return _render_letter_confirm(request, db, "memo", name, fields)


@router.get("/admin/memos/{mid}", response_class=HTMLResponse)
def memo_detail(mid: int, request: Request, db: Session = Depends(get_db)):
    m = db.get(OfficeMemo, mid)
    if not m:
        return RedirectResponse("/admin/memos", status_code=303)
    from app.services.approval import box
    return templates.TemplateResponse("memo_detail.html", {
        "request": request, "m": m, "school": get_school(db),
        "ap_box": box(db, "memo", m.id, f"/admin/memos/{m.id}#approval"),
        "persons": db.query(Person).order_by(Person.name).all(),
        "departments": db.query(Department).order_by(Department.name).all(),
    })


@router.post("/admin/memos/{mid}/update")
def memo_update(mid: int, db: Session = Depends(get_db), memo_no: str = Form(""),
                date: str = Form(""), from_dept: str = Form(""), to_person: str = Form(""),
                subject: str = Form(""), body: str = Form(""),
                signer_name: str = Form(""), signer_position: str = Form("")):
    m = db.get(OfficeMemo, mid)
    if m:
        from app.services.doc_number import parse_seq
        m.memo_no = memo_no.strip(); m.seq = parse_seq(memo_no)
        m.date = parse_be_date(date); m.from_dept = from_dept.strip()
        m.to_person = to_person.strip(); m.subject = subject.strip(); m.body = body
        m.signer_name = signer_name.strip(); m.signer_position = signer_position.strip()
        remove_issued(db, "admin", m.id, "memo")   # ล้างเลขเก่า (กันค้างเมื่อเปลี่ยนเลข)
        commit_doc_no(db, "memo", m.fiscal_year, m.memo_no, source="admin", ref_id=m.id, subject=m.subject, date=m.date)
        db.commit()
    return RedirectResponse(f"/admin/memos/{mid}?saved=1", status_code=303)


@router.post("/admin/memos/{mid}/delete")
def memo_delete(mid: int, db: Session = Depends(get_db)):
    m = db.get(OfficeMemo, mid)
    if m:
        remove_issued(db, "admin", m.id, "memo")   # ลบเลขในทะเบียนกลางให้ตรงกัน
        db.delete(m); db.commit()
    return RedirectResponse("/admin/memos", status_code=303)


@router.get("/admin/memos/{mid}/generate")
def memo_generate(mid: int, db: Session = Depends(get_db)):
    m = db.get(OfficeMemo, mid)
    if not m:
        return RedirectResponse("/admin/memos", status_code=303)
    path = render_memo(m, get_school(db))
    return serve_generated(path, _DOCX)


# ---------------- คำสั่งโรงเรียน ----------------
@router.get("/admin/orders", response_class=HTMLResponse)
def orders_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    return _orders_view(request, db, False, year)


@router.get("/admin/orders/new", response_class=HTMLResponse)
def orders_new(request: Request, db: Session = Depends(get_db)):
    return _orders_view(request, db, True, None)


def _orders_view(request, db, new, year):
    fy = current_fiscal_year()
    rows = db.query(SchoolOrder).order_by(SchoolOrder.id.desc()).all()
    return templates.TemplateResponse("orders.html", {
        "request": request, "rows": rows, "fiscal_year": fy, "school": get_school(db), "new": new,
        **_list_ctx(db, "command", rows, "order_no", "/admin/orders", year),
        "sug_order": suggest_doc_no(db, "command", fy),
        "external": _external_issued(db, "command"),
    })


@router.post("/admin/orders")
def order_create(db: Session = Depends(get_db), fiscal_year: str = Form(""), order_no: str = Form(""),
                 date: str = Form(""), subject: str = Form(""), body: str = Form(""),
                 pending_file: str = Form("")):
    fy = _to_int(fiscal_year, current_fiscal_year())
    no = order_no.strip() or suggest_doc_no(db, "command", fy)
    from app.services.doc_number import parse_seq
    fp = pending_file.strip() if _SAFE_FILE_NAME.match(pending_file.strip()) else ""
    o = SchoolOrder(fiscal_year=fy, order_no=no, seq=parse_seq(no), date=parse_be_date(date),
                    subject=subject.strip(), body=body, file_path=fp)
    db.add(o); db.flush()
    commit_doc_no(db, "command", fy, no, source="admin", ref_id=o.id, subject=o.subject, date=o.date)
    db.commit(); db.refresh(o)
    return RedirectResponse(f"/admin/orders/{o.id}", status_code=303)


@router.post("/admin/orders/upload")
async def order_upload(request: Request, db: Session = Depends(get_db),
                       file: UploadFile = File(...), ai: str = Form("")):
    data = await file.read()
    ext = _detect_ext(data, file.filename or "")
    if not ext:
        return RedirectResponse("/admin/orders?err=notpdf", status_code=303)
    return _read_and_confirm(request, db, "order", data, ext, use_ai=bool(ai))


@router.post("/admin/orders/fetch")
async def order_fetch(request: Request, db: Session = Depends(get_db), url: str = Form("")):
    data, ext, err = _fetch_file(url)
    if err:
        return RedirectResponse(f"/admin/orders?err={err}", status_code=303)
    name = _save_upload(data, ext)
    fields = extract_letter_fields(str(_uploads_dir() / name))
    return _render_letter_confirm(request, db, "order", name, fields)


@router.get("/admin/orders/{oid}", response_class=HTMLResponse)
def order_detail(oid: int, request: Request, db: Session = Depends(get_db)):
    o = db.get(SchoolOrder, oid)
    if not o:
        return RedirectResponse("/admin/orders", status_code=303)
    from app.services.approval import box
    return templates.TemplateResponse("order_detail.html", {
        "request": request, "o": o, "school": get_school(db),
        "ap_box": box(db, "order", o.id, f"/admin/orders/{o.id}#approval"),
    })


@router.post("/admin/orders/{oid}/update")
def order_update(oid: int, db: Session = Depends(get_db), order_no: str = Form(""),
                 date: str = Form(""), subject: str = Form(""), body: str = Form("")):
    o = db.get(SchoolOrder, oid)
    if o:
        from app.services.doc_number import parse_seq
        o.order_no = order_no.strip(); o.seq = parse_seq(order_no)
        o.date = parse_be_date(date); o.subject = subject.strip(); o.body = body
        remove_issued(db, "admin", o.id, "command")   # ล้างเลขเก่า (กันค้างเมื่อเปลี่ยนเลข)
        commit_doc_no(db, "command", o.fiscal_year, o.order_no, source="admin", ref_id=o.id, subject=o.subject, date=o.date)
        db.commit()
    return RedirectResponse(f"/admin/orders/{oid}?saved=1", status_code=303)


@router.post("/admin/orders/{oid}/delete")
def order_delete(oid: int, db: Session = Depends(get_db)):
    o = db.get(SchoolOrder, oid)
    if o:
        remove_issued(db, "admin", o.id, "command")   # ลบเลขคำสั่งในทะเบียนกลางให้ตรงกัน
        db.delete(o); db.commit()
    return RedirectResponse("/admin/orders", status_code=303)


@router.get("/admin/orders/{oid}/generate")
def order_generate(oid: int, db: Session = Depends(get_db)):
    o = db.get(SchoolOrder, oid)
    if not o:
        return RedirectResponse("/admin/orders", status_code=303)
    path = render_order(o, get_school(db))
    return serve_generated(path, _DOCX)


# ---------------- นำเข้า Excel (ทะเบียนหนังสือรับ/ส่ง) ----------------
@router.get("/admin/import", response_class=HTMLResponse)
def admin_import_page(request: Request, db: Session = Depends(get_db),
                      imported: str | None = None, import_err: str | None = None):
    lines = []
    if imported and imported != "none":
        for part in imported.split(","):
            if ":" in part:
                sheet, n = part.split(":", 1)
                lines.append(f"{sheet}: เพิ่ม {n} รายการ")
    err = {"type": "ไฟล์ต้องเป็น .xlsx เท่านั้น",
           "read": "อ่านไฟล์ไม่สำเร็จ ตรวจสอบว่าใช้เทมเพลตที่ถูกต้อง"}.get(import_err)
    return templates.TemplateResponse("admin_import.html", {
        "request": request, "import_lines": lines, "import_err": err,
    })


@router.get("/admin/letters/export.xlsx")
def admin_letters_export(db: Session = Depends(get_db), year: int | None = None):
    fy = year or doc_year('outgoing',current_fiscal_year())
    incoming = (db.query(IncomingLetter).filter_by(calendar_year=fy)
                .order_by(IncomingLetter.recv_no).all())
    outgoing = sorted([r for r in db.query(OutgoingLetter)
                       if doc_year('outgoing',r.fiscal_year,r.send_no,r.date)==fy],
                      key=lambda r:parse_outgoing_seq(r.send_no) or r.send_seq or 0)
    path = export_admin_register(incoming, outgoing, fy)
    return serve_generated(path, _XLSX)


@router.get("/admin/template.xlsx")
def admin_template():
    path = build_admin_template()
    return serve_generated(path, _XLSX)


@router.post("/admin/import", response_class=HTMLResponse)
async def admin_import(request: Request, db: Session = Depends(get_db), file: UploadFile = File(...)):
    """อ่านไฟล์แล้วแสดงหน้าตรวจก่อน ยังไม่บันทึก"""
    from app.services.admin_io import parse_admin_workbook, check_rows
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        return RedirectResponse("/admin/import?import_err=type", status_code=303)
    content = await file.read()
    try:
        rows = parse_admin_workbook(content)
    except Exception:
        return RedirectResponse("/admin/import?import_err=read", status_code=303)
    if not rows:
        return RedirectResponse("/admin/import?imported=none", status_code=303)
    return _import_review(request, db, rows, file.filename)


def _import_review(request, db, rows, fname, msg=""):
    from app.services.admin_io import check_rows
    check_rows(rows, db)
    return templates.TemplateResponse("admin_import_review.html", {
        "request": request, "rows": rows, "fname": fname, "msg": msg,
        "n_ok": sum(1 for r in rows if not r["issues"]), "n_bad": sum(1 for r in rows if r["issues"]),
    })


@router.post("/admin/import/confirm", response_class=HTMLResponse)
async def admin_import_confirm(request: Request, db: Session = Depends(get_db)):
    from app.services.admin_io import IN_FIELDS, OUT_FIELDS, save_admin_rows, check_rows
    form = await request.form()
    rows = []
    for k in range(int(form.get("n") or 0)):
        sheet = form.get(f"r{k}_sheet")
        if sheet not in ("in", "out"):
            continue
        r = {"sheet": sheet, "row": form.get(f"r{k}_row") or "", "use": form.get(f"r{k}_use") == "1"}
        for f in (IN_FIELDS if sheet == "in" else OUT_FIELDS):
            r[f] = (form.get(f"r{k}_{f}") or "").strip()
        rows.append(r)
    picked = [r for r in rows if r["use"]]
    check_rows(picked, db)
    bad = [r for r in picked if "วันที่ไม่ถูกต้อง" in r["issues"]]
    if bad:
        return _import_review(request, db, rows, form.get("fname") or "",
                              f"ยังมีวันที่ไม่ถูกต้อง {len(bad)} แถว แก้หรือเอาเครื่องหมายเลือกออกก่อนยืนยัน")
    summary = save_admin_rows(picked, db)
    q = ",".join(f"{k}:{v}" for k, v in summary.items()) or "none"
    return RedirectResponse(f"/admin/import?imported={q}", status_code=303)


# ============================================================
# หนังสือราชการภายนอก (แม่แบบสำเร็จ + ออก Word)
# ============================================================
# แม่แบบสำเร็จ: key -> (label, เรื่อง, โครงร่างเนื้อความ)  ("…" = เว้นให้เติม)
LETTER_PRESETS = {
    "blank": ("ฟอร์มเปล่า", "", ""),
    "invite_meeting": ("เชิญประชุม", "ขอเชิญประชุม………………………",
        "ด้วย…………………………… กำหนดจัดประชุม…………………… ในวันที่…………… เวลา………… น. "
        "ณ…………………………………\n\nในการนี้ จึงขอเรียนเชิญท่านเข้าร่วมประชุมตามวัน เวลา และสถานที่ดังกล่าว "
        "จะเป็นพระคุณยิ่ง"),
    "invite_speaker": ("เชิญเป็นวิทยากร", "ขอเชิญเป็นวิทยากร",
        "ด้วย…………………………… กำหนดจัด…………………… ในวันที่…………… ณ……………………………\n\n"
        "ในการนี้ เห็นว่าท่านเป็นผู้มีความรู้ความสามารถ จึงขอเรียนเชิญท่านเป็นวิทยากรในหัวข้อ"
        "…………………………… จะเป็นพระคุณยิ่ง"),
    "ask_permission": ("ขออนุญาต", "ขออนุญาต……………………",
        "ด้วย…………………………… มีความประสงค์ขออนุญาต…………………… เนื่องด้วย……………………………\n\n"
        "จึงเรียนมาเพื่อโปรดพิจารณาอนุญาต"),
    "ask_support": ("ขอความอนุเคราะห์", "ขอความอนุเคราะห์……………………",
        "ด้วย…………………………… จึงใคร่ขอความอนุเคราะห์…………………… จากท่าน เพื่อ……………………………\n\n"
        "จึงเรียนมาเพื่อโปรดพิจารณาให้ความอนุเคราะห์"),
    "thanks": ("ขอบคุณ", "ขอขอบคุณ……………………",
        "ตามที่ท่านได้……………………………… นั้น\n\n…………………………… ขอขอบคุณในความอนุเคราะห์ของท่านมา ณ "
        "โอกาสนี้ และหวังเป็นอย่างยิ่งว่าจะได้รับความอนุเคราะห์จากท่านในโอกาสต่อไป"),
    "send_person": ("ส่งตัว", "ส่งตัว……………………",
        "ตามที่…………………………… นั้น\n\n…………………………… ขอส่งตัว…………………… เพื่อ……………………………"),
}


def _letter_ctx(db, extra=None):
    school = get_school(db)
    fy = current_fiscal_year()
    ctx = {
        "school": school, "fiscal_year": fy,
        "sug_no": suggest_doc_no(db, "outgoing", fy),
        "presets": LETTER_PRESETS,
        "persons": db.query(Person).order_by(Person.name).all(),
        "today_input": be_date_input(datetime.now()),
    }
    if extra:
        ctx.update(extra)
    return ctx


@router.get("/admin/letters", response_class=HTMLResponse)
def letters_page(request: Request, db: Session = Depends(get_db)):
    rows = db.query(OfficialLetter).order_by(OfficialLetter.id.desc()).all()
    return templates.TemplateResponse("official_letters.html",
                                      _letter_ctx(db, {"request": request, "rows": rows}))


@router.post("/admin/letters")
def letter_create(db: Session = Depends(get_db), fiscal_year: str = Form(""), doc_no: str = Form(""),
                  date: str = Form(""), subject: str = Form(""), to: str = Form(""),
                  ref: str = Form(""), enclosure: str = Form(""), body: str = Form(""),
                  closing: str = Form("ขอแสดงความนับถือ"), signer_name: str = Form(""),
                  signer_position: str = Form(""), preset: str = Form("")):
    fy = _to_int(fiscal_year, current_fiscal_year())
    no = doc_no.strip() or suggest_doc_no(db, "outgoing", fy)
    lt = OfficialLetter(fiscal_year=fy, doc_no=no, seq=parse_outgoing_seq(no), date=parse_be_date(date),
                        subject=subject.strip(), to=to.strip(), ref=ref.strip(),
                        enclosure=enclosure.strip(), body=body,
                        closing=closing.strip() or "ขอแสดงความนับถือ",
                        signer_name=signer_name.strip(), signer_position=signer_position.strip(),
                        preset=preset.strip())
    db.add(lt); db.flush()
    commit_doc_no(db, "outgoing", fy, no, source="admin", ref_id=lt.id, subject=lt.subject, date=lt.date)
    db.commit(); db.refresh(lt)
    return RedirectResponse(f"/admin/letters/{lt.id}", status_code=303)


@router.post("/admin/letters/ai-write")
def letter_ai_write(db: Session = Depends(get_db), subject: str = Form(""),
                    to: str = Form(""), points: str = Form(""), detail: str = Form("")):
    """ให้ AI ร่างเนื้อความหนังสือราชการจากข้อมูลสำคัญ -> คืน JSON {subject, body}"""
    from fastapi.responses import JSONResponse
    from app.services.ai_extract import write_official_letter
    school = get_school(db)
    key = _ai_key()
    if not key:
        return JSONResponse({"error": "ฟีเจอร์ AI สำหรับสมาชิกเท่านั้น - ต่ออายุ/เป็นสมาชิกเพื่อใช้งาน"}, status_code=400)
    res = write_official_letter({
        "school": school.name or "", "subject": subject, "to": to,
        "points": points, "detail": detail,
    }, key)
    if res.get("error"):
        return JSONResponse({"error": "AI เขียนไม่สำเร็จ" + (" สาเหตุ: " + res["detail"] if res.get("detail") else " ลองใหม่อีกครั้ง")}, status_code=502)
    return JSONResponse({"subject": res.get("subject", ""), "body": res.get("body", "")})


@router.post("/admin/memos/ai-write")
def memo_ai_write(db: Session = Depends(get_db), subject: str = Form(""),
                  from_dept: str = Form(""), to: str = Form(""), points: str = Form("")):
    """ให้ AI ร่างบันทึกข้อความ -> คืน JSON {subject, body}"""
    from fastapi.responses import JSONResponse
    from app.services.ai_extract import write_memo
    school = get_school(db)
    key = _ai_key()
    if not key:
        return JSONResponse({"error": "ฟีเจอร์ AI สำหรับสมาชิกเท่านั้น - ต่ออายุ/เป็นสมาชิกเพื่อใช้งาน"}, status_code=400)
    res = write_memo({"school": school.name or "", "subject": subject,
                      "from_dept": from_dept, "to": to, "points": points}, key)
    if res.get("error"):
        return JSONResponse({"error": "AI เขียนไม่สำเร็จ" + (" สาเหตุ: " + res["detail"] if res.get("detail") else " ลองใหม่อีกครั้ง")}, status_code=502)
    return JSONResponse({"subject": res.get("subject", ""), "body": res.get("body", "")})


@router.post("/admin/orders/ai-write")
def order_ai_write(db: Session = Depends(get_db), subject: str = Form(""), points: str = Form("")):
    """ให้ AI ร่างคำสั่งโรงเรียน -> คืน JSON {subject, body}"""
    from fastapi.responses import JSONResponse
    from app.services.ai_extract import write_order
    school = get_school(db)
    key = _ai_key()
    if not key:
        return JSONResponse({"error": "ฟีเจอร์ AI สำหรับสมาชิกเท่านั้น - ต่ออายุ/เป็นสมาชิกเพื่อใช้งาน"}, status_code=400)
    res = write_order({"school": school.name or "", "subject": subject, "points": points}, key)
    if res.get("error"):
        return JSONResponse({"error": "AI เขียนไม่สำเร็จ" + (" สาเหตุ: " + res["detail"] if res.get("detail") else " ลองใหม่อีกครั้ง")}, status_code=502)
    return JSONResponse({"subject": res.get("subject", ""), "body": res.get("body", "")})


@router.get("/admin/letters/{lid}", response_class=HTMLResponse)
def letter_detail(lid: int, request: Request, db: Session = Depends(get_db)):
    lt = db.get(OfficialLetter, lid)
    if not lt:
        return RedirectResponse("/admin/letters", status_code=303)
    from app.services.approval import box
    return templates.TemplateResponse("official_letter_detail.html", _letter_ctx(db, {
        "request": request, "lt": lt, "ap_box": box(db, "letter", lt.id, f"/admin/letters/{lt.id}#approval")}))


@router.post("/admin/letters/{lid}/update")
def letter_update(lid: int, db: Session = Depends(get_db), doc_no: str = Form(""),
                  date: str = Form(""), subject: str = Form(""), to: str = Form(""),
                  ref: str = Form(""), enclosure: str = Form(""), body: str = Form(""),
                  closing: str = Form("ขอแสดงความนับถือ"), signer_name: str = Form(""),
                  signer_position: str = Form("")):
    lt = db.get(OfficialLetter, lid)
    if lt:
        lt.doc_no = doc_no.strip(); lt.seq = parse_outgoing_seq(doc_no)
        lt.date = parse_be_date(date); lt.subject = subject.strip(); lt.to = to.strip()
        lt.ref = ref.strip(); lt.enclosure = enclosure.strip(); lt.body = body
        lt.closing = closing.strip() or "ขอแสดงความนับถือ"
        lt.signer_name = signer_name.strip(); lt.signer_position = signer_position.strip()
        remove_issued(db, "admin", lt.id, "outgoing")   # ล้างเลขเก่า (กันค้างเมื่อเปลี่ยนเลข)
        commit_doc_no(db, "outgoing", lt.fiscal_year, lt.doc_no, source="admin",
                      ref_id=lt.id, subject=lt.subject, date=lt.date)
        db.commit()
    return RedirectResponse(f"/admin/letters/{lid}?saved=1", status_code=303)


@router.post("/admin/letters/{lid}/delete")
def letter_delete(lid: int, db: Session = Depends(get_db)):
    lt = db.get(OfficialLetter, lid)
    if lt:
        remove_issued(db, "admin", lt.id, "outgoing")   # ลบเลขหนังสือส่งในทะเบียนกลางให้ตรงกัน
        db.delete(lt); db.commit()
    return RedirectResponse("/admin/letters", status_code=303)


@router.get("/admin/letters/{lid}/generate")
def letter_generate(lid: int, db: Session = Depends(get_db)):
    lt = db.get(OfficialLetter, lid)
    if not lt:
        return RedirectResponse("/admin/letters", status_code=303)
    path = render_official_letter(lt, get_school(db))
    return serve_generated(path, _DOCX)


# ============================================================
# เกียรติบัตร (อัปโหลดพื้นหลัง + พิมพ์ชื่อทับ -> PDF หลายหน้า)
# ============================================================
from fastapi.responses import JSONResponse


@router.get("/admin/certificates", response_class=HTMLResponse)
def certificates_page(request: Request, db: Session = Depends(get_db)):
    batches = db.query(CertificateBatch).order_by(CertificateBatch.id.desc()).all()
    saved = [{
        "id": b.id, "title": b.title or f"ชุดที่ {b.id}", "bg_image": b.bg_image or "",
        "url": f"/admin/uploaded/{b.bg_image}" if b.bg_image else "",
        "name_x": b.name_x, "name_y": b.name_y, "name_size": b.name_size,
        "name_color": b.name_color or "#1a1a1a", "sub_text": b.sub_text or "",
        "cert_no_on": bool(getattr(b, "cert_no_on", 0)), "cert_no_prefix": getattr(b, "cert_no_prefix", "") or "",
        "cert_no_x": getattr(b, "cert_no_x", 50.0), "cert_no_y": getattr(b, "cert_no_y", 85.0),
        "cert_no_size": getattr(b, "cert_no_size", 26),
        "name_font": getattr(b, "name_font", "") or "semi", "name_align": getattr(b, "name_align", "") or "center",
    } for b in batches if b.bg_image]
    # รายชื่อนักเรียนจากทะเบียนกลาง จัดกลุ่มตามชั้น/ห้อง (เรียงตามลำดับชั้นมาตรฐาน) ให้เลือกในหน้าเกียรติบัตร
    def _lvl_key(s):
        lv = (s.level or "").strip()
        try:
            i = SCHOOL_LEVELS.index(lv)
        except ValueError:
            i = len(SCHOOL_LEVELS) + 1
        return (i, lv, (s.room or "").strip())
    groups, order = {}, []
    for s in sorted(db.query(Student).all(), key=_lvl_key):
        if not (s.name or "").strip():
            continue
        lv, rm = (s.level or "").strip(), (s.room or "").strip()
        label = (lv + ("/" + rm if rm else "")) if lv else "ไม่ระบุชั้น"
        if label not in groups:
            groups[label] = []; order.append(label)
        groups[label].append(s.name.strip())
    class_list = [{"label": lbl, "names": groups[lbl]} for lbl in order]
    return templates.TemplateResponse("certificates.html", {
        "request": request, "school": get_school(db), "saved": saved,
        "class_list": class_list,
    })


@router.post("/admin/certificates/{bid}/delete")
def certificate_delete(bid: int, db: Session = Depends(get_db)):
    """ลบชุดเกียรติบัตรที่บันทึกไว้"""
    b = db.get(CertificateBatch, bid)
    if b:
        db.delete(b); db.commit()
    return RedirectResponse("/admin/certificates", status_code=303)


@router.post("/admin/certificates/bg")
async def certificate_bg(file: UploadFile = File(...)):
    """อัปโหลดรูปพื้นหลังเกียรติบัตร -> คืนชื่อไฟล์ + ขนาด (สำหรับพรีวิว/ปักตำแหน่ง)"""
    data = await file.read()
    ext = file_upload.detect_ext(data, file.filename or "")
    if ext not in ("png", "jpg", "webp"):
        return JSONResponse({"error": "ไฟล์ต้องเป็นรูปภาพ (png/jpg/webp)"})
    name = file_upload.save_upload(data, ext)
    try:
        from PIL import Image
        import io
        w, h = Image.open(io.BytesIO(data)).size
    except Exception:
        w = h = 0
    return JSONResponse({"file": name, "w": w, "h": h, "url": f"/admin/uploaded/{name}"})


@router.post("/admin/certificates/template")
def certificate_template(db: Session = Depends(get_db), style: str = Form("gold"),
                         school: str = Form(""), activity: str = Form(""), line: str = Form("")):
    """แม่แบบสำเร็จ: สร้างรูปพื้นหลังจากชื่อโรงเรียนและกิจกรรม แล้วใช้เหมือนรูปที่อัปโหลด"""
    from app.services.cert_doc import render_template_bg
    data = render_template_bg(style, school or (get_school(db).name or ""), activity, line)
    name = file_upload.save_upload(data, "png")
    return JSONResponse({"file": name, "w": 1754, "h": 1240, "url": f"/admin/uploaded/{name}"})


@router.post("/admin/certificates/names-excel")
async def certificate_names_excel(file: UploadFile = File(...)):
    """อ่านรายชื่อจาก Excel (คอลัมน์แรก) -> คืนเป็นรายการ"""
    if not (file.filename or "").lower().endswith(".xlsx"):
        return JSONResponse({"error": "ไฟล์ต้องเป็น .xlsx"})
    data = await file.read()
    try:
        from openpyxl import load_workbook
        import io
        wb = load_workbook(io.BytesIO(data), data_only=True)
        ws = wb.active
        names = []
        for row in ws.iter_rows(values_only=True):
            if row and row[0] is not None:
                v = str(row[0]).strip()
                if v and v not in ("ชื่อ", "ชื่อ-นามสกุล", "รายชื่อ", "ลำดับ"):
                    names.append(v)
    except Exception:
        return JSONResponse({"error": "อ่านไฟล์ Excel ไม่สำเร็จ"})
    return JSONResponse({"names": names})


@router.post("/admin/certificates")
def certificate_generate(db: Session = Depends(get_db), title: str = Form(""),
                         sub_text: str = Form(""), bg_image: str = Form(""),
                         name_x: str = Form("50"), name_y: str = Form("45"),
                         name_size: str = Form("48"), name_color: str = Form("#1a1a1a"),
                         cert_no_on: str = Form(""), cert_no_prefix: str = Form(""),
                         cert_no_x: str = Form("50"), cert_no_y: str = Form("85"),
                         cert_no_size: str = Form("26"), names: str = Form(""),
                         name_font: str = Form("semi"), name_align: str = Form("center")):
    from app.services.cert_doc import render_certificates, FONT_FILES, ANCHORS
    name_list = [n.strip() for n in (names or "").splitlines() if n.strip()]
    if not bg_image.strip() or not name_list:
        return RedirectResponse("/admin/certificates?err=1", status_code=303)
    use_no = cert_no_on in ("1", "on", "true")
    batch = CertificateBatch(
        title=title.strip(), sub_text=sub_text.strip(), bg_image=bg_image.strip(),
        name_x=_to_float(name_x, 50.0), name_y=_to_float(name_y, 45.0),
        name_size=_to_int(name_size, 48), name_color=name_color.strip() or "#1a1a1a",
        cert_no_on=1 if use_no else 0, cert_no_prefix=(cert_no_prefix or "").strip(),
        cert_no_x=_to_float(cert_no_x, 50.0), cert_no_y=_to_float(cert_no_y, 85.0),
        cert_no_size=_to_int(cert_no_size, 26),
        name_font=name_font if name_font in FONT_FILES else "semi",
        name_align=name_align if name_align in ANCHORS else "center",
        names="\n".join(name_list))
    db.add(batch); db.commit(); db.refresh(batch)
    # เลขที่เกียรติบัตร: รันต่อเนื่องต่อโรงเรียน/ปี (ใช้ตัวนับเดียวกับเลขหนังสือ doc_type=certificate)
    numbers = None
    if use_no:
        be_year = datetime.now().year + 543
        start = suggest_next(db, "certificate", be_year)
        prefix = (cert_no_prefix or "").strip()
        numbers = [f"{prefix}{start + i:04d}/{be_year}" for i in range(len(name_list))]
        commit_number(db, "certificate", be_year, start + len(name_list) - 1)
    path = render_certificates(batch, name_list, get_school(db), numbers=numbers)
    return serve_generated(path, _PDF)
