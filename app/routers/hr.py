# -*- coding: utf-8 -*-
"""
hr.py - งานบุคคล (บริหารงานบุคคล)
เฟส 1: ทะเบียนบุคลากร + ทะเบียนวันลา (คำนวณวันลาคงเหลือ) + ใบลา + หนังสือรับรอง
ทะเบียนบุคลากรใช้ตาราง Person ร่วมกับทั้งระบบ (เพิ่มฟิลด์งานบุคคล)
"""
from datetime import datetime

from fastapi import APIRouter, Request, Depends, Form, File, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (Person, LeaveRecord, LeaveEntitlement, TravelRecord,
                        Decoration, RankHistory, LeaveRequest, TravelRequest)
from app.thai_utils import parse_be_date, be_date_input, thai_date, current_academic_year
from app.templating import templates
from app.routers.pages import get_school, _to_int, _to_float, serve_generated

router = APIRouter()

_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

PERSON_TYPES = ["ครู", "ผู้บริหาร", "ธุรการ", "นักการภารโรง", "อื่นๆ"]

# ประเภทการลา (ตามระเบียบการลาของข้าราชการ)
LEAVE_TYPES = {
    "sick": "ลาป่วย",
    "personal": "ลากิจส่วนตัว",
    "vacation": "ลาพักผ่อน",
    "maternity": "ลาคลอดบุตร",
    "ordain": "ลาอุปสมบท/ประกอบพิธีทางศาสนา",
}
# สิทธิ์ลาต่อปีตามระเบียบราชการ (วันทำการ) - กดปุ่มตั้งให้อัตโนมัติได้
STD_ENTITLEMENT = {"sick": 60, "personal": 45, "vacation": 10, "maternity": 90, "ordain": 120}


def _cur_year() -> int:
    """ปี พ.ศ. ปัจจุบัน (วันลานับตามปีปฏิทิน)"""
    return datetime.now().year + 543


def _director_person(school, persons):
    """บุคลากรที่ชื่อตรงกับผู้อำนวยการในตั้งค่าโรงเรียน (จับคู่แบบเดียวกับไกด์เริ่มต้นงานบุคคล)"""
    director = " ".join((school.director_name or "").split())
    if not director:
        return None
    return next((p for p in persons if " ".join((p.name or "").split()) == director), None)


# ==================== หน้าหลัก ====================
@router.get("/hr", response_class=HTMLResponse)
def hr_home(request: Request, db: Session = Depends(get_db), year: int | None = None):
    from app.services.dashboard_tasks import hr_tasks
    year = year or _cur_year()
    years = sorted({_cur_year(), year} | {r[0] for r in db.query(LeaveRecord.year).distinct() if r[0]}
                   | {r[0] for r in db.query(TravelRecord.year).distinct() if r[0]}, reverse=True)
    persons = db.query(Person).filter(Person.active == True).all()  # noqa: E712
    leaves_year = db.query(LeaveRecord).filter(LeaveRecord.year == year).all()
    from app.services.hr_overview import overview
    return templates.TemplateResponse("hr_home.html", {
        "request": request, "school": get_school(db), "year": year, "years": years,
        "n_staff": len(persons), "n_leaves": len(leaves_year),
        "days_leaves": sum(l.days or 0 for l in leaves_year),
        "setup": _hr_setup(db), **overview(db, persons),
        "times_limit": (getattr(get_school(db), "leave_times_limit", None) or 6),
        "director_person": _director_person(get_school(db), persons),
    })


def _hr_setup(db):
    from app.services.module_setup import hr_steps
    return hr_steps(db, get_school(db))


# ==================== ทะเบียนบุคลากร ====================
@router.get("/hr/staff", response_class=HTMLResponse)
def hr_staff(request: Request, db: Session = Depends(get_db), edit: int | None = None,
             incomplete: int = 0, status: str = "active", add: int = 0):
    from app.services.module_setup import person_checks
    persons = db.query(Person).order_by(Person.active.desc(), Person.id).all()
    checks = {p.id: person_checks(p) for p in persons}
    active = [p for p in persons if p.active]
    n_full = sum(1 for p in active if all(c["ok"] for c in checks[p.id]))
    n_left = sum(1 for p in persons if not p.active)
    status = status if status in ("active", "left", "all") else "active"
    if incomplete:                       # ดูเฉพาะคนที่ข้อมูลยังไม่ครบ
        persons = [p for p in persons if p.active and not all(c["ok"] for c in checks[p.id])]
    elif status == "active":
        persons = [p for p in persons if p.active]
    elif status == "left":
        persons = [p for p in persons if not p.active]
    return templates.TemplateResponse("hr_staff.html", {
        "request": request, "school": get_school(db), "persons": persons,
        "checks": checks, "n_active": len(active), "n_full": n_full, "incomplete": incomplete,
        "n_left": n_left, "status": status, "adding": bool(add),
        "person_types": PERSON_TYPES, "edit": db.get(Person, edit) if edit else None,
        "today_be": be_date_input(datetime.now()),
    })


def _apply_person_form(p: Person, f: dict):
    p.name = (f.get("name") or "").strip()
    p.position = (f.get("position") or "ครู").strip()
    p.person_type = (f.get("person_type") or "ครู").strip()
    p.rank = (f.get("rank") or "").strip()
    p.id_card = (f.get("id_card") or "").strip()
    p.birthdate = parse_be_date(f.get("birthdate") or "")
    p.start_date = parse_be_date(f.get("start_date") or "")
    p.phone = (f.get("phone") or "").strip()
    p.email = (f.get("email") or "").strip()
    p.salary = _to_float(f.get("salary"), 0.0)
    p.active = (f.get("active") or "1") == "1"


@router.post("/hr/staff/add")
async def hr_staff_add(request: Request, db: Session = Depends(get_db)):
    f = await request.form()
    if (f.get("name") or "").strip():
        p = Person()
        _apply_person_form(p, f)
        db.add(p); db.commit()
    return RedirectResponse("/hr/staff", status_code=303)


@router.post("/hr/staff/{pid}/update")
async def hr_staff_update(pid: int, request: Request, db: Session = Depends(get_db)):
    p = db.get(Person, pid)
    if p:
        f = await request.form()
        if (f.get("name") or "").strip():
            _apply_person_form(p, f)
            db.commit()
    return RedirectResponse("/hr/staff", status_code=303)


@router.post("/hr/staff/{pid}/kp7")
async def hr_staff_kp7_upload(pid: int, request: Request, db: Session = Depends(get_db),
                             kp7: UploadFile = File(None)):
    """อัปโหลดไฟล์ ก.พ.7 (จากเขต) เก็บกับบุคลากร"""
    p = db.get(Person, pid)
    if p and kp7 and kp7.filename:
        data = await kp7.read()
        if data and len(data) <= 15 * 1024 * 1024:      # จำกัด ~15MB
            p.kp7_file = data
            p.kp7_name = (kp7.filename or "kp7").strip()
            db.commit()
    return RedirectResponse("/hr/staff", status_code=303)


@router.get("/hr/staff/{pid}/kp7")
def hr_staff_kp7_download(pid: int, db: Session = Depends(get_db)):
    """ดาวน์โหลด/เปิดไฟล์ ก.พ.7 ที่อัปโหลดไว้"""
    p = db.get(Person, pid)
    if not p or not p.kp7_file:
        return RedirectResponse("/hr/staff", status_code=303)
    return _serve_blob(p.kp7_file, p.kp7_name or f"kp7_{pid}")


@router.post("/hr/staff/{pid}/delete")
def hr_staff_delete(pid: int, db: Session = Depends(get_db)):
    p = db.get(Person, pid)
    if p:
        db.delete(p); db.commit()
    return RedirectResponse("/hr/staff", status_code=303)


# ==================== ทะเบียนวันลา ====================
def _entitlements(db, year) -> dict:
    ent = {e.leave_type: (e.days or 0) for e in
           db.query(LeaveEntitlement).filter(LeaveEntitlement.year == year).all()}
    return {k: ent.get(k, 0) for k in LEAVE_TYPES}


@router.get("/hr/leave", response_class=HTMLResponse)
def hr_leave(request: Request, db: Session = Depends(get_db), year: int | None = None):
    year = year or _cur_year()
    ent = _entitlements(db, year)
    records = (db.query(LeaveRecord).filter(LeaveRecord.year == year)
               .order_by(LeaveRecord.start_date.desc(), LeaveRecord.id.desc()).all())
    persons = db.query(Person).filter(Person.active == True).order_by(Person.id).all()  # noqa: E712
    # สรุปวันลาต่อคน แยกประเภท (ใช้ไป / คงเหลือ)
    used = {}   # {person_id: {leave_type: days}}
    for r in records:
        used.setdefault(r.person_id, {}).setdefault(r.leave_type, 0.0)
        used[r.person_id][r.leave_type] += r.days or 0
    summary = []
    for p in persons:
        u = used.get(p.id, {})
        rows = {lt: {"used": u.get(lt, 0.0), "remain": (ent.get(lt, 0) - u.get(lt, 0.0))}
                for lt in LEAVE_TYPES}
        summary.append({"p": p, "rows": rows, "total_used": sum(u.values())})
    years = sorted({year} | {r[0] for r in db.query(LeaveRecord.year).distinct()}, reverse=True)
    return templates.TemplateResponse("hr_leave.html", {
        "request": request, "school": get_school(db), "year": year, "years": years,
        "leave_types": LEAVE_TYPES, "ent": ent, "records": records, "persons": persons,
        "summary": summary, "std": STD_ENTITLEMENT, "today_be": be_date_input(datetime.now()),
    })


@router.post("/hr/leave/add")
def hr_leave_add(db: Session = Depends(get_db), person_id: str = Form(""),
                 leave_type: str = Form("sick"), start_date: str = Form(""),
                 end_date: str = Form(""), days: str = Form("0"),
                 reason: str = Form(""), contact: str = Form(""),
                 doc_no: str = Form(""), year: str = Form("")):
    pid = _to_int(person_id, 0)
    yr = _to_int(year, _cur_year())
    lt = leave_type if leave_type in LEAVE_TYPES else "sick"
    if pid and db.get(Person, pid):
        db.add(LeaveRecord(person_id=pid, year=yr, leave_type=lt,
                           start_date=parse_be_date(start_date), end_date=parse_be_date(end_date),
                           days=_to_float(days, 0.0), reason=reason.strip(),
                           contact=contact.strip(), doc_no=doc_no.strip()))
        db.commit()
    return RedirectResponse(f"/hr/leave?year={yr}", status_code=303)


@router.post("/hr/leave/{lid}/delete")
def hr_leave_delete(lid: int, db: Session = Depends(get_db)):
    r = db.get(LeaveRecord, lid)
    yr = r.year if r else _cur_year()
    if r:
        db.delete(r); db.commit()
    return RedirectResponse(f"/hr/leave?year={yr}", status_code=303)


def _set_entitlement(db, year, mapping):
    for lt in LEAVE_TYPES:
        e = (db.query(LeaveEntitlement)
             .filter(LeaveEntitlement.year == year, LeaveEntitlement.leave_type == lt).first())
        if not e:
            e = LeaveEntitlement(year=year, leave_type=lt)
            db.add(e)
        e.days = float(mapping.get(lt, 0) or 0)
    db.commit()


@router.post("/hr/leave/entitlement")
async def hr_leave_entitlement(request: Request, db: Session = Depends(get_db)):
    f = await request.form()
    year = _to_int(f.get("year"), _cur_year())
    _set_entitlement(db, year, {lt: _to_float(f.get(f"ent_{lt}"), 0.0) for lt in LEAVE_TYPES})
    return RedirectResponse(f"/hr/leave?year={year}", status_code=303)


@router.post("/hr/leave/entitlement/standard")
def hr_leave_entitlement_std(db: Session = Depends(get_db), year: str = Form("")):
    yr = _to_int(year, _cur_year())
    _set_entitlement(db, yr, STD_ENTITLEMENT)
    return RedirectResponse(f"/hr/leave?year={yr}", status_code=303)


# ==================== ประวัติบุคลากร (ก.พ.7) ====================
@router.get("/hr/staff/{pid}", response_class=HTMLResponse)
def hr_profile(pid: int, request: Request, db: Session = Depends(get_db)):
    p = db.get(Person, pid)
    if not p:
        return RedirectResponse("/hr/staff", status_code=303)
    leaves = sorted(p.leaves, key=lambda l: (l.start_date or datetime.min), reverse=True)
    travels = sorted(p.travels, key=lambda t: (t.start_date or datetime.min), reverse=True)
    return templates.TemplateResponse("hr_profile.html", {
        "request": request, "school": get_school(db), "p": p,
        "leave_types": LEAVE_TYPES, "leaves": leaves[:20], "travels": travels[:20],
        "decorations": sorted(p.decorations, key=lambda d: (d.year or 0)),
        "rank_history": sorted(p.rank_history, key=lambda r: (r.date or datetime.min)),
        "leave_days": sum(l.days or 0 for l in p.leaves),
        "travel_days": sum(t.days or 0 for t in p.travels),
        "checks": __import__("app.services.module_setup", fromlist=["x"]).person_checks(p),
    })


@router.post("/hr/staff/{pid}/decoration/add")
def hr_decoration_add(pid: int, db: Session = Depends(get_db), name: str = Form(""),
                      year: str = Form(""), ref: str = Form("")):
    if db.get(Person, pid) and name.strip():
        db.add(Decoration(person_id=pid, name=name.strip(),
                          year=_to_int(year, 0) or None, ref=ref.strip()))
        db.commit()
    return RedirectResponse(f"/hr/staff/{pid}#deco", status_code=303)


@router.post("/hr/decoration/{did}/update")
def hr_decoration_update(did: int, db: Session = Depends(get_db), name: str = Form(""),
                         year: str = Form(""), ref: str = Form("")):
    """แก้รายการเครื่องราชฯ ที่กรอกผิด"""
    d = db.get(Decoration, did)
    if not d:
        return RedirectResponse("/hr/staff", status_code=303)
    if name.strip():
        d.name, d.year, d.ref = name.strip(), _to_int(year, 0) or None, ref.strip()
        db.commit()
    return RedirectResponse(f"/hr/staff/{d.person_id}#deco", status_code=303)


@router.post("/hr/decoration/{did}/delete")
def hr_decoration_delete(did: int, db: Session = Depends(get_db)):
    d = db.get(Decoration, did)
    pid = d.person_id if d else None
    if d:
        db.delete(d); db.commit()
    return RedirectResponse(f"/hr/staff/{pid}#deco" if pid else "/hr/staff", status_code=303)


@router.post("/hr/staff/{pid}/rank/add")
def hr_rank_add(pid: int, db: Session = Depends(get_db), date: str = Form(""),
                position: str = Form(""), rank: str = Form(""), doc_no: str = Form(""),
                note: str = Form("")):
    if db.get(Person, pid) and (position.strip() or rank.strip()):
        db.add(RankHistory(person_id=pid, date=parse_be_date(date), position=position.strip(),
                           rank=rank.strip(), doc_no=doc_no.strip(), note=note.strip()))
        db.commit()
    return RedirectResponse(f"/hr/staff/{pid}#rank", status_code=303)


@router.post("/hr/rank/{rid}/update")
def hr_rank_update(rid: int, db: Session = Depends(get_db), date: str = Form(""),
                   position: str = Form(""), rank: str = Form(""), doc_no: str = Form("")):
    """แก้ประวัติตำแหน่งที่กรอกผิด"""
    r = db.get(RankHistory, rid)
    if not r:
        return RedirectResponse("/hr/staff", status_code=303)
    if position.strip() or rank.strip():
        r.date, r.position, r.rank, r.doc_no = parse_be_date(date), position.strip(), rank.strip(), doc_no.strip()
        db.commit()
    return RedirectResponse(f"/hr/staff/{r.person_id}#rank", status_code=303)


@router.post("/hr/rank/{rid}/delete")
def hr_rank_delete(rid: int, db: Session = Depends(get_db)):
    r = db.get(RankHistory, rid)
    pid = r.person_id if r else None
    if r:
        db.delete(r); db.commit()
    return RedirectResponse(f"/hr/staff/{pid}#rank" if pid else "/hr/staff", status_code=303)


@router.get("/hr/staff/{pid}/kp7.docx")
def hr_kp7_docx(pid: int, db: Session = Depends(get_db)):
    from app.services.hr_doc import render_kp7
    p = db.get(Person, pid)
    if not p:
        return RedirectResponse("/hr/staff", status_code=303)
    path = render_kp7(get_school(db), p)
    return serve_generated(path, _DOCX)


# ==================== ทะเบียนไปราชการ ====================
@router.get("/hr/travel", response_class=HTMLResponse)
def hr_travel(request: Request, db: Session = Depends(get_db), year: int | None = None):
    year = year or _cur_year()
    records = (db.query(TravelRecord).filter(TravelRecord.year == year)
               .order_by(TravelRecord.start_date.desc(), TravelRecord.id.desc()).all())
    persons = db.query(Person).filter(Person.active == True).order_by(Person.id).all()  # noqa: E712
    # สรุปวันไปราชการต่อคน
    by_person = {}
    for r in records:
        by_person.setdefault(r.person_id, {"days": 0.0, "n": 0, "budget": 0.0})
        by_person[r.person_id]["days"] += r.days or 0
        by_person[r.person_id]["n"] += 1
        by_person[r.person_id]["budget"] += r.budget or 0
    summary = [{"p": p, **by_person[p.id]} for p in persons if p.id in by_person]
    years = sorted({year} | {r[0] for r in db.query(TravelRecord.year).distinct()}, reverse=True)
    # record_id ที่มีไฟล์บันทึกซึ่งครูแนบมาตอนยื่นคำขอ (โชว์ปุ่มเปิดไฟล์จริงแทนบันทึกที่ระบบสร้าง)
    rids = [r.id for r in records]
    req_atts = {}
    if rids:
        req_atts = {q.record_id: q.attachment_name for q in
                    db.query(TravelRequest).filter(TravelRequest.record_id.in_(rids),
                                                   TravelRequest.attachment_name != "").all()}
    return templates.TemplateResponse("hr_travel.html", {
        "request": request, "school": get_school(db), "year": year, "years": years,
        "records": records, "persons": persons, "summary": summary,
        "req_atts": req_atts,
        "total_days": sum(r.days or 0 for r in records),
        "total_budget": sum(r.budget or 0 for r in records),
    })


@router.post("/hr/travel/add")
def hr_travel_add(db: Session = Depends(get_db), person_id: str = Form(""),
                  subject: str = Form(""), place: str = Form(""), start_date: str = Form(""),
                  end_date: str = Form(""), days: str = Form("0"), budget: str = Form("0"),
                  doc_no: str = Form(""), doc_date: str = Form(""), note: str = Form(""),
                  year: str = Form("")):
    pid = _to_int(person_id, 0)
    yr = _to_int(year, _cur_year())
    if pid and db.get(Person, pid):
        db.add(TravelRecord(person_id=pid, year=yr, subject=subject.strip(), place=place.strip(),
                            start_date=parse_be_date(start_date), end_date=parse_be_date(end_date),
                            days=_to_float(days, 0.0), budget=_to_float(budget, 0.0),
                            doc_no=doc_no.strip(), doc_date=parse_be_date(doc_date), note=note.strip()))
        db.commit()
    return RedirectResponse(f"/hr/travel?year={yr}", status_code=303)


@router.post("/hr/travel/{tid}/delete")
def hr_travel_delete(tid: int, db: Session = Depends(get_db)):
    r = db.get(TravelRecord, tid)
    yr = r.year if r else _cur_year()
    if r:
        db.delete(r); db.commit()
    return RedirectResponse(f"/hr/travel?year={yr}", status_code=303)


def _serve_blob(data: bytes, name: str):
    """ส่งไฟล์ BLOB (ครูแนบ) ให้เปิด/ดาวน์โหลด - RFC5987 กันชื่อไฟล์ไทย 500"""
    import mimetypes
    from urllib.parse import quote
    from fastapi.responses import Response
    ctype = mimetypes.guess_type(name or "")[0] or "application/octet-stream"
    fn = quote(name or "attachment")
    return Response(content=data, media_type=ctype,
                    headers={"Content-Disposition": f"inline; filename*=UTF-8''{fn}"})


@router.get("/hr/travel/{tid}/request.docx")
def hr_travel_request_docx(tid: int, db: Session = Depends(get_db)):
    """บันทึกขออนุญาตไปราชการ - ถ้าครูแนบไฟล์ตอนยื่นคำขอ ให้เปิดไฟล์นั้น
    (ไฟล์ที่เซ็นสมบูรณ์) มิฉะนั้น fallback เป็นบันทึกที่ระบบสร้างให้"""
    from app.services.gov_forms import render_travel_official
    r = db.get(TravelRecord, tid)
    if not r:
        return RedirectResponse("/hr/travel", status_code=303)
    q = db.query(TravelRequest).filter_by(record_id=tid).first()
    if q and q.attachment:
        return _serve_blob(q.attachment, q.attachment_name)
    # ผอ. อนุมัติแล้ว -> ติ๊ก 'อนุญาต' + ใส่ชื่อ ผอ. บนบันทึก
    approver = _approver_for(db, q) if q else None
    return serve_generated(render_travel_official(get_school(db), r.person, q or r, db=db, approver=approver,
                                                  approve_date=(q.decided_at if q else None)), _DOCX)


@router.get("/hr/travel/{tid}/order.docx")
def hr_travel_order_docx(tid: int, db: Session = Depends(get_db)):
    from app.services.hr_doc import render_travel_order
    r = db.get(TravelRecord, tid)
    if not r:
        return RedirectResponse("/hr/travel", status_code=303)
    path = render_travel_order(get_school(db), r.person, r)
    return serve_generated(path, _DOCX)


# ==================== เอกสาร (Word) ====================
@router.get("/hr/leave/{lid}/form.docx")
def hr_leave_form_docx(lid: int, db: Session = Depends(get_db)):
    from app.services.gov_forms import render_leave_official
    r = db.get(LeaveRecord, lid)
    if not r:
        return RedirectResponse("/hr/leave", status_code=303)
    # ถ้าใบลานี้มาจากคำขอในระบบ -> ดึงผู้ตรวจสอบ/ผอ + วันที่ + ลายเซ็น
    q = db.query(LeaveRequest).filter_by(record_id=lid).first()
    checker = db.get(Person, q.personnel_by) if (q and q.personnel_by) else None
    approver = _approver_for(db, q) if q else None
    path = render_leave_official(
        get_school(db), r.person, r, db=db,
        checker=checker, checker_date=(q.personnel_at if q else None),
        approver=approver, approve_date=(q.decided_at if q else None),
        work_group=(getattr(q, "work_group", "") if q else ""))
    return serve_generated(path, _DOCX)


@router.get("/hr/staff/{pid}/certificate.docx")
def hr_certificate_docx(pid: int, db: Session = Depends(get_db)):
    """หนังสือรับรองบุคลากร (ฟอร์มราชการ + ลายเซ็น ผอ.)"""
    from app.services.hr_doc import render_certificate
    p = db.get(Person, pid)
    if not p:
        return RedirectResponse("/hr/staff", status_code=303)
    path = render_certificate(get_school(db), p)
    return serve_generated(path, _DOCX)


# ==================== ใบลาที่ครูส่งเข้าระบบ (อนุมัติ + แจ้งผล) ====================
_ST_ORDER = {"pending": 0, "returned": 1, "personnel": 2, "approved": 3, "rejected": 4}
_TH_MONTH = ["", "มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน", "กรกฎาคม",
             "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"]
_PER_PAGE = 20


def _req_list(request, rows, text_of, date_of, extra_ok=None):
    """กรองคำขอตามแท็บสถานะ ค้นหา เดือน + นับจำนวนแต่ละแท็บ + แบ่งหน้า"""
    qp = request.query_params
    status = qp.get("status") or "all"
    q = (qp.get("q") or "").strip().lower()
    month = qp.get("month") or ""
    months = sorted({(d.year, d.month) for d in (date_of(r) for r in rows) if d}, reverse=True)

    def keep(r, ignore_status=False):
        if not ignore_status and status != "all" and r.status != status:
            return False
        if q and q not in text_of(r).lower():
            return False
        d = date_of(r)
        if month and not (d and f"{d.year}-{d.month:02d}" == month):
            return False
        return extra_ok(r) if extra_ok else True
    counts = {"all": 0}
    for r in rows:
        if keep(r, ignore_status=True):
            counts["all"] += 1
            counts[r.status] = counts.get(r.status, 0) + 1
    shown = [r for r in rows if keep(r)]
    shown.sort(key=lambda r: (_ST_ORDER.get(r.status, 9), -(r.submitted_at.timestamp() if r.submitted_at else 0)))
    try:
        page = max(1, int(qp.get("page") or 1))
    except ValueError:
        page = 1
    pages = max(1, -(-len(shown) // _PER_PAGE))
    page = min(page, pages)
    return {"reqs": shown[(page - 1) * _PER_PAGE: page * _PER_PAGE], "total_shown": len(shown),
            "counts": counts, "status": status, "q": qp.get("q") or "", "month": month, "page": page, "pages": pages,
            "first": (page - 1) * _PER_PAGE + 1 if shown else 0, "last": min(page * _PER_PAGE, len(shown)),
            "months": [(f"{y}-{m:02d}", f"{_TH_MONTH[m]} {y + 543}") for y, m in months]}


@router.get("/hr/leave-requests", response_class=HTMLResponse)
def leave_requests_page(request: Request, db: Session = Depends(get_db), msg: str = "", err: str = ""):
    ltype = request.query_params.get("ltype") or ""
    rows = db.query(LeaveRequest).all()
    ctx = _req_list(request, rows, lambda r: (r.person.name if r.person else ""), lambda r: r.start_date,
                    (lambda r: (r.leave_type or "") == ltype) if ltype else None)
    from app.services.leave_stats import HALF_LABEL
    stats = {r.id: _req_stats(db, r) for r in ctx["reqs"] if r.status in ("pending", "personnel")}
    types = sorted({r.leave_type for r in rows if r.leave_type})
    return templates.TemplateResponse("hr_leave_requests.html", {
        "request": request, "school": get_school(db), **ctx, "ltype": ltype, "types": types,
        "be_date": be_date_input, "msg": msg, "err": err,
        "stats": stats, "half_label": HALF_LABEL,
        "times_limit": (getattr(get_school(db), "leave_times_limit", None) or 6),
    })


def _req_stats(db, r):
    """สถิติครึ่งปีของผู้ลา ณ วันเริ่มลา + รวมใบลานี้ถ้ายังไม่ลงทะเบียน (นับเฉพาะลาป่วย/ลากิจ)"""
    from app.services.leave_stats import leave_stats, COUNT_TYPES
    counted = _LEAVE_KEY.get((r.leave_type or "").strip(), "personal") in COUNT_TYPES
    extra = (r.days or 0) if (counted and not r.record_id) else None
    return leave_stats(db, r.person_id, on=r.start_date, extra=extra, exclude_req=r.id)


@router.post("/hr/leave-limit")
def leave_limit_save(request: Request, db: Session = Depends(get_db), times_limit: str = Form("6")):
    """ตั้งเกณฑ์จำนวนครั้งลาป่วย+ลากิจต่อครึ่งปี (ค่าเริ่ม 6)"""
    try:
        n = max(1, min(60, int(times_limit)))
    except ValueError:
        return RedirectResponse("/hr/leave-requests?err=กรอกเป็นตัวเลข", status_code=303)
    get_school(db).leave_times_limit = n
    db.commit()
    return RedirectResponse(f"/hr/leave-requests?msg=ตั้งเกณฑ์จำนวนครั้งเป็น {n} ครั้งต่อครึ่งปีแล้ว", status_code=303)


# แปลงประเภทลา (ป้ายไทยจากใบลา) -> คีย์ในทะเบียนวันลา
_LEAVE_KEY = {"ลาป่วย": "sick", "ลากิจส่วนตัว": "personal", "ลากิจ": "personal",
              "ลาพักผ่อน": "vacation", "ลาคลอดบุตร": "maternity",
              "ลาอุปสมบท": "ordain", "ลาอุปสมบท/ประกอบพิธีทางศาสนา": "ordain"}


def _notify(to, subject, html):
    to = (to or "").strip()
    if not to:
        return
    try:
        from app.services.mailer import send_email
        send_email(to, subject, html)
    except Exception:
        pass


def _notify_academic_substitute(db, person, kind, sd, ed, days):
    """แจ้งฝ่ายวิชาการ (อีเมล + กระดิ่ง) ให้จัดครูสอนแทน เมื่อ ผอ. อนุมัติลา/ไปราชการ"""
    name = person.name if person else ""
    school = get_school(db)
    from app.seller_config import SELLER
    from urllib.parse import quote
    base = (SELLER.get("base_url") or "").rstrip("/")
    link = (base + "/login?next=" + quote("/academic/substitute")) if base else "/academic/substitute"
    _notify((school.academic_head_email or "").strip(),
            f"[จัดสอนแทน] {name} {kind} {be_date_input(sd)}-{be_date_input(ed)}",
            f"<p>ครู <b>{name}</b> ได้รับอนุมัติ<b>{kind}</b> ระหว่างวันที่ "
            f"{be_date_input(sd)} ถึง {be_date_input(ed)} ({days:g} วัน)</p>"
            f"<p>กรุณาจัดครูสอนแทนในคาบที่ครูท่านนี้สอน</p>"
            f"<p style='margin:16px 0;'><a href='{link}' style='background:#7c3aed;color:#fff;"
            f"text-decoration:none;padding:11px 24px;border-radius:9px;font-weight:700;"
            f"display:inline-block;'>จัดคาบสอนแทน</a></p>")


def _notify_directors(db, title, reason, link="/approvals"):
    """แจ้ง ผอ./รองผอ. ว่ามีเรื่องรอลงนาม - ทั้งกระดิ่งในระบบ และอีเมล (ถ้าตั้งไว้)"""
    from app.services.nav import create_notice
    try:
        from app.tenancy import current_school_id
        from app.accounts import director_person_ids
        for pid in director_person_ids(current_school_id.get()):
            if pid:
                create_notice(db, pid, title, reason=reason, link=link, level="info")
    except Exception:
        pass

    # อีเมลแจ้ง ผอ. (ถ้าตั้งอีเมลไว้ในหน้าตั้งค่าโรงเรียน)
    try:
        school = get_school(db)
        to = (getattr(school, "director_email", "") or "").strip()
        if to:
            from app.seller_config import SELLER
            from urllib.parse import quote
            base = (SELLER.get("base_url") or "").rstrip("/")
            url = (base + "/login?next=" + quote(link)) if base else link
            _notify(to, f"[รอลงนาม] {title}",
                    f"<p>มีเรื่องรอการพิจารณาของท่าน</p>"
                    f"<p><b>{title}</b><br>{reason}</p>"
                    f"<p style='margin:16px 0;'><a href='{url}' style='background:#2563eb;color:#fff;"
                    f"text-decoration:none;padding:11px 24px;border-radius:9px;font-weight:700;"
                    f"display:inline-block;'>เปิดกล่องรออนุมัติ</a></p>"
                    f"<p style='color:#64748b;font-size:13px'>อีเมลนี้ส่งอัตโนมัติจากระบบ Easy Ekkasan</p>")
    except Exception:
        pass


def _approver_for(db, r):
    """ผู้อนุมัติ (ผอ.) ของคำขอที่อนุมัติแล้ว - ไว้ติ๊ก 'อนุญาต' + แปะลายเซ็นบนแบบฟอร์ม
    คืน Person ถ้าบัญชี ผอ. ผูก Person ไว้ · มิฉะนั้น stub ใช้ชื่อ ผอ. จากตั้งค่าโรงเรียน
    (ยังติ๊กอนุญาตให้ · แปะลายเซ็นถ้าชื่อนั้นมีในทะเบียน) · None ถ้ายังไม่อนุมัติ"""
    if not r or r.status != "approved":
        return None
    if r.director_by:
        p = db.get(Person, r.director_by)
        if p:
            return p
    from types import SimpleNamespace
    return SimpleNamespace(name=(getattr(get_school(db), "director_name", "") or ""))


# ชื่อเดิม (เผื่อมีที่อื่นเรียก)
_leave_approver = _approver_for


def _send_back(db, request, r, comment, kind, edit_link, what, back):
    """ขั้นบุคคล: ส่งกลับให้ผู้ขอแก้ (ต้องบอกเหตุผล) ผู้ขอแก้แล้วส่งใหม่ได้ที่คำขอเดิม"""
    comment = (comment or "").strip()
    if not comment:
        return RedirectResponse(f"{back}/{r.id}?err=บอกสิ่งที่ต้องแก้ในช่องความเห็นก่อนส่งกลับ", status_code=303)
    from app.services.nav import create_notice
    r.status = "returned"
    r.personnel_by = request.session.get("person_id")
    r.personnel_at = datetime.now()
    r.personnel_comment = comment
    create_notice(db, r.person_id, f"{kind}ถูกส่งกลับให้แก้", reason=f"{what}  {comment}"[:200],
                  link=edit_link, level="warn")
    db.commit()
    person = db.get(Person, r.person_id)
    if person and (person.email or "").strip():
        _notify(person.email, f"[ส่งกลับให้แก้] {kind} {what}",
                f"<p>งานบุคคลส่ง{kind}ของท่านกลับให้แก้ไข</p><p>สิ่งที่ต้องแก้: {comment}</p>"
                f"<p>เปิดระบบแล้วกด แก้ไขและส่งใหม่ ที่รายการนี้</p>")
    return RedirectResponse(f"{back}?msg=ส่งกลับให้ผู้ขอแก้ไขแล้ว", status_code=303)


@router.post("/hr/travel-requests/{tid}/no-reimburse")
def travel_request_no_reimburse(tid: int, db: Session = Depends(get_db)):
    """งานบุคคลแก้เป็นไม่ขอเบิก (ตรวจแล้วเอกสารไม่ได้ขอเบิก) ระหว่างรอบุคคลตรวจ"""
    r = db.get(TravelRequest, tid)
    if not r or r.status != "pending":
        return RedirectResponse(f"/hr/travel-requests/{tid}?err=แก้ได้เฉพาะคำขอที่รอบุคคลตรวจ", status_code=303)
    r.reimburse = "no"
    r.cost_types = ""; r.car_plate = ""; r.cost_other = ""
    r.budget = 0; r.budget_words = ""; r.cost_detail = ""
    db.commit()
    return RedirectResponse(f"/hr/travel-requests/{tid}?msg=เปลี่ยนเป็นไม่ขอเบิกค่าใช้จ่ายแล้ว", status_code=303)


@router.post("/hr/leave-requests/{lid}/decide")
def leave_request_decide(lid: int, request: Request, db: Session = Depends(get_db),
                         status: str = Form(""), comment: str = Form("")):
    """ขั้นบุคคล: 'forward' = ตรวจแล้วส่งต่อ ผอ. · 'rejected' = ไม่อนุมัติ (จบ)"""
    r = db.get(LeaveRequest, lid)
    if not r or r.status not in ("pending",):
        return RedirectResponse("/hr/leave-requests?err=รายการนี้ผ่านขั้นบุคคลแล้ว", status_code=303)
    from app.services.nav import create_notice
    if status == "forward":
        r.status = "personnel"
        r.personnel_by = request.session.get("person_id")
        r.personnel_at = datetime.now()
        r.personnel_comment = (comment or "").strip()
        _notify_directors(db, "ใบลารออนุมัติ",
                          f"{(r.person.name if r.person else '')} · {r.leave_type}")
        db.commit()
        return RedirectResponse("/hr/leave-requests?msg=ส่งต่อ ผอ. เพื่ออนุมัติแล้ว", status_code=303)
    if status == "return":
        return _send_back(db, request, r, comment, "ใบลา", f"/me/leave?edit={r.id}",
                          f"{r.leave_type} {be_date_input(r.start_date)}", "/hr/leave-requests")
    # ไม่อนุมัติตั้งแต่ขั้นบุคคล
    r.status = "rejected"
    r.comment = (comment or "").strip()
    r.decided_at = datetime.now()
    create_notice(db, r.person_id, "ผลใบลา: ไม่อนุมัติ",
                  reason=f"{r.leave_type} {be_date_input(r.start_date)}-{be_date_input(r.end_date)}"
                         + (f" · {r.comment}" if r.comment else ""),
                  link="/me/leave", level="warn")
    db.commit()
    person = db.get(Person, r.person_id)
    if person and (person.email or "").strip():
        _notify(person.email, f"[ผลใบลา] {r.leave_type} - ไม่อนุมัติ",
                f"<p>ใบลา ({r.leave_type}) ไม่อนุมัติ</p><p>ความเห็น: {r.comment or '-'}</p>")
    return RedirectResponse("/hr/leave-requests?msg=บันทึกผลการพิจารณาแล้ว", status_code=303)


@router.get("/hr/leave-requests/{lid}", response_class=HTMLResponse)
def leave_request_detail(lid: int, request: Request, db: Session = Depends(get_db),
                         msg: str = "", err: str = ""):
    """หน้ารายละเอียดใบลา - ผอ. ดู + อนุมัติ/ลงนาม"""
    r = db.get(LeaveRequest, lid)
    if not r:
        return RedirectResponse("/hr/leave-requests", status_code=303)
    personnel = db.get(Person, r.personnel_by) if r.personnel_by else None
    director = db.get(Person, r.director_by) if r.director_by else None
    from app.services.leave_stats import HALF_LABEL
    return templates.TemplateResponse("leave_request_detail.html", {
        "request": request, "school": get_school(db), "r": r,
        "stats": _req_stats(db, r), "half_label": HALF_LABEL,
        "person": r.person, "personnel": personnel, "director": director,
        "is_director": bool(request.session.get("director")),
        "be_date": be_date_input, "msg": msg, "err": err,
    })


@router.post("/hr/leave-requests/{lid}/approve")
def leave_request_approve(lid: int, request: Request, db: Session = Depends(get_db),
                          decision: str = Form(""), comment: str = Form("")):
    """ขั้น ผอ.: อนุมัติ (ลงทะเบียนวันลา + ลงนาม) หรือไม่อนุมัติ"""
    if not request.session.get("director"):
        return RedirectResponse("/", status_code=303)
    r = db.get(LeaveRequest, lid)
    if not r or r.status != "personnel":
        return RedirectResponse("/approvals?err=รายการนี้ไม่รอ ผอ. อนุมัติแล้ว", status_code=303)
    r.comment = (comment or "").strip()
    r.decided_at = datetime.now()
    from app.services.nav import create_notice
    if decision == "approve":
        r.status = "approved"
        r.director_by = request.session.get("person_id")
        if not r.record_id:
            yr = (r.start_date.year + 543) if r.start_date else _cur_year()
            rec = LeaveRecord(person_id=r.person_id, year=yr,
                              leave_type=_LEAVE_KEY.get((r.leave_type or "").strip(), "personal"),
                              start_date=r.start_date, end_date=r.end_date,
                              days=r.days or 0, contact=r.contact or "",
                              reason=((("ครึ่งวันเช้า" if r.half_day == "am" else "ครึ่งวันบ่าย") + " ")
                                      if getattr(r, "half_day", "") in ("am", "pm") else "") + (r.reason or ""))
            db.add(rec); db.flush(); r.record_id = rec.id
        res = "อนุมัติ"
    else:
        r.status = "rejected"
        res = "ไม่อนุมัติ"
    create_notice(db, r.person_id, f"ผลใบลา: {res}",
                  reason=f"{r.leave_type} {be_date_input(r.start_date)}-{be_date_input(r.end_date)}"
                         + (f" · {r.comment}" if r.comment else ""),
                  link="/me/leave", level=("info" if res == "อนุมัติ" else "warn"))
    db.commit()
    person = db.get(Person, r.person_id)
    if person and (person.email or "").strip():
        _notify(person.email, f"[ผลใบลา] {r.leave_type} - {res}",
                f"<p>ใบลา ({r.leave_type} {be_date_input(r.start_date)} ถึง {be_date_input(r.end_date)}): "
                f"<b>{res}</b></p><p>ความเห็น ผอ.: {r.comment or '-'}</p>")
    if res == "อนุมัติ":       # แจ้งวิชาการให้จัดครูสอนแทน
        _notify_academic_substitute(db, person, "ลา" + (r.leave_type or ""),
                                    r.start_date, r.end_date, r.days or 0)
    return RedirectResponse(f"/hr/leave-requests/{lid}?msg=บันทึกผลการพิจารณาแล้ว", status_code=303)


@router.post("/hr/leave-requests/{lid}/delete")
def leave_request_delete(lid: int, db: Session = Depends(get_db)):
    """ลบคำขอใบลา · ถ้าเคยอนุมัติแล้ว (มี record_id) ลบรายการในทะเบียนวันลาที่ผูกกันด้วย"""
    r = db.get(LeaveRequest, lid)
    if r:
        if r.record_id:
            rec = db.get(LeaveRecord, r.record_id)
            if rec:
                db.delete(rec)
        db.delete(r); db.commit()
    return RedirectResponse("/hr/leave-requests?msg=ลบคำขอใบลาแล้ว", status_code=303)


# ==================== ขอไปราชการที่ครูส่งเข้าระบบ (อนุมัติ + ลงทะเบียน + แจ้ง) ====================
@router.get("/hr/travel-requests", response_class=HTMLResponse)
def travel_requests_page(request: Request, db: Session = Depends(get_db), msg: str = "", err: str = ""):
    rows = db.query(TravelRequest).all()
    ctx = _req_list(request, rows, lambda r: f"{r.person.name if r.person else ''} {r.subject or ''} {r.place or ''}",
                    lambda r: r.start_date)
    # การเงิน: คำขอที่อนุมัติและขอเบิก ทำเรื่องเบิกแล้วหรือยัง จ่ายแล้วหรือยัง (จากข้อมูลจริง)
    from app.models import DisburseMemo, FinanceTxn
    fin = {}
    for r in ctx["reqs"]:
        if r.status == "approved" and r.reimburse == "yes":
            m = db.query(DisburseMemo).filter_by(travel_request_id=r.id).order_by(DisburseMemo.id.desc()).first()
            paid = bool(m and db.query(FinanceTxn.id).filter_by(disburse_id=m.id).first())
            fin[r.id] = ("paid" if paid else "memo" if m else "none", m)
    return templates.TemplateResponse("hr_travel_requests.html", {
        "request": request, "school": get_school(db), **ctx, "fin": fin,
        "be_date": be_date_input, "msg": msg, "err": err,
    })


@router.post("/hr/travel-requests/{tid}/decide")
def travel_request_decide(tid: int, request: Request, db: Session = Depends(get_db),
                          status: str = Form(""), comment: str = Form("")):
    """ขั้นบุคคล: 'forward' = ส่งต่อ ผอ. · 'rejected' = ไม่อนุมัติ (จบ)"""
    r = db.get(TravelRequest, tid)
    if not r or r.status not in ("pending",):
        return RedirectResponse("/hr/travel-requests?err=รายการนี้ผ่านขั้นบุคคลแล้ว", status_code=303)
    from app.services.nav import create_notice
    if status == "forward":
        r.status = "personnel"
        r.personnel_by = request.session.get("person_id")
        r.personnel_at = datetime.now()
        r.personnel_comment = (comment or "").strip()
        _notify_directors(db, "คำขอไปราชการรออนุมัติ",
                          f"{(r.person.name if r.person else '')} · {r.subject}")
        db.commit()
        return RedirectResponse("/hr/travel-requests?msg=ส่งต่อ ผอ. เพื่ออนุมัติแล้ว", status_code=303)
    if status == "return":
        return _send_back(db, request, r, comment, "คำขอไปราชการ", f"/me/travel?edit={r.id}",
                          r.subject or "", "/hr/travel-requests")
    r.status = "rejected"
    r.comment = (comment or "").strip()
    r.decided_at = datetime.now()
    create_notice(db, r.person_id, "ผลขอไปราชการ: ไม่อนุมัติ",
                  reason=(r.subject or "") + (f" · {r.comment}" if r.comment else ""),
                  link="/me/travel", level="warn")
    db.commit()
    person = db.get(Person, r.person_id)
    if person and (person.email or "").strip():
        _notify(person.email, f"[ผลขอไปราชการ] {r.subject} - ไม่อนุมัติ",
                f"<p>คำขอไปราชการ ({r.subject}) ไม่อนุมัติ</p><p>ความเห็น: {r.comment or '-'}</p>")
    return RedirectResponse("/hr/travel-requests?msg=บันทึกผลการพิจารณาแล้ว", status_code=303)


@router.get("/hr/travel-requests/{tid}", response_class=HTMLResponse)
def travel_request_detail(tid: int, request: Request, db: Session = Depends(get_db),
                          msg: str = "", err: str = ""):
    """หน้ารายละเอียดคำขอไปราชการ - ผอ. ดู + อนุมัติ/ลงนาม"""
    r = db.get(TravelRequest, tid)
    if not r:
        return RedirectResponse("/hr/travel-requests", status_code=303)
    personnel = db.get(Person, r.personnel_by) if r.personnel_by else None
    director = db.get(Person, r.director_by) if r.director_by else None
    from app.models import DisburseMemo, Project
    claim = db.query(DisburseMemo).filter_by(travel_request_id=r.id).order_by(DisburseMemo.id.desc()).first()
    claim_project = db.get(Project, claim.project_id) if claim and claim.project_id else None
    from app.models import FinanceTxn
    from app.services.travel_claim import eligible
    claim_posted = bool(claim and db.query(FinanceTxn.id).filter_by(disburse_id=claim.id).first())
    from app.services import budget_request as brs
    from app.accounts import get_account_access
    from app.services.access import denied
    br_req = brs.for_travel(db, r.id)
    try:
        acc = get_account_access(request.session.get("uid"))
        can_budget = bool(request.session.get("owner")) or (bool(acc) and not denied("/budget-requests/new", acc))
    except Exception:
        can_budget = False
    can_budget = can_budget and r.status != "rejected" and float(r.budget or 0) > 0
    from app.services.travel_cost import detail_lines
    sub = db.get(Person, r.substitute_person_id) if getattr(r, "substitute_person_id", None) else None
    return templates.TemplateResponse("travel_request_detail.html", {
        "cost_lines": detail_lines(r), "substitute": sub,
        "request": request, "school": get_school(db), "r": r, "claim": claim, "claim_project": claim_project, "can_claim": eligible(r), "claim_posted": claim_posted,
        "br_req": br_req, "br_total": brs.total(br_req) if br_req else 0, "can_budget": can_budget,
        "person": r.person, "personnel": personnel, "director": director,
        "is_director": bool(request.session.get("director")),
        "be_date": be_date_input, "msg": msg, "err": err,
    })


@router.post("/hr/travel-requests/{tid}/approve")
def travel_request_approve(tid: int, request: Request, db: Session = Depends(get_db),
                           decision: str = Form(""), comment: str = Form("")):
    """ขั้น ผอ.: อนุมัติ (ลงทะเบียนไปราชการ + ลงนาม) หรือไม่อนุมัติ"""
    if not request.session.get("director"):
        return RedirectResponse("/", status_code=303)
    from datetime import datetime as _dt
    r = db.get(TravelRequest, tid)
    if not r or r.status != "personnel":
        return RedirectResponse("/approvals?err=รายการนี้ไม่รอ ผอ. อนุมัติแล้ว", status_code=303)
    r.comment = (comment or "").strip()
    r.decided_at = _dt.now()
    from app.services.nav import create_notice
    if decision == "approve":
        r.status = "approved"
        r.director_by = request.session.get("person_id")
        if not r.record_id:
            yr = (r.start_date.year + 543) if r.start_date else _cur_year()
            sd = _dt(r.start_date.year, r.start_date.month, r.start_date.day) if r.start_date else None
            ed = _dt(r.end_date.year, r.end_date.month, r.end_date.day) if r.end_date else None
            rec = TravelRecord(person_id=r.person_id, year=yr, subject=r.subject or "",
                               place=r.place or "", start_date=sd, end_date=ed,
                               days=r.days or 0, budget=r.budget or 0, note=r.note or "")
            db.add(rec); db.flush(); r.record_id = rec.id
        res = "อนุมัติ"
    else:
        r.status = "rejected"
        res = "ไม่อนุมัติ"
    create_notice(db, r.person_id, f"ผลขอไปราชการ: {res}",
                  reason=(r.subject or "") + (f" · {r.comment}" if r.comment else ""),
                  link="/me/travel", level=("info" if res == "อนุมัติ" else "warn"))
    db.commit()
    person = db.get(Person, r.person_id)
    if person and (person.email or "").strip():
        _notify(person.email, f"[ผลขอไปราชการ] {r.subject} - {res}",
                f"<p>คำขอไปราชการ ({r.subject}): <b>{res}</b></p>"
                f"<p>ความเห็น ผอ.: {r.comment or '-'}</p>")
    if res == "อนุมัติ":       # แจ้งวิชาการให้จัดครูสอนแทน
        _notify_academic_substitute(db, person, "ไปราชการ", r.start_date, r.end_date, r.days or 0)
    return RedirectResponse(f"/hr/travel-requests/{tid}?msg=บันทึกผลการพิจารณาแล้ว", status_code=303)


@router.post("/hr/travel-requests/{tid}/delete")
def travel_request_delete(tid: int, db: Session = Depends(get_db)):
    """ลบคำขอไปราชการ · ถ้าเคยอนุมัติแล้ว (มี record_id) ลบรายการในทะเบียนไปราชการที่ผูกกันด้วย"""
    r = db.get(TravelRequest, tid)
    if r:
        if r.record_id:
            rec = db.get(TravelRecord, r.record_id)
            if rec:
                db.delete(rec)
        db.delete(r); db.commit()
    return RedirectResponse("/hr/travel-requests?msg=ลบคำขอไปราชการแล้ว", status_code=303)


# ==================== ภาระงานบุคลากร ====================
# ภาพรวมทั้งโรงเรียน: บัญชีที่มีสิทธิ์งานบุคคล (ด่านงานใน main.py) · ครูดูของตัวเองที่ /me/workload
def _wl_year(db, year=None):
    from app.routers.academic import _acad_year
    return year or _acad_year(db)


def _wl_back(pid, msg, year):
    from urllib.parse import quote
    return RedirectResponse((f"/hr/workload/{pid}" if pid else "/hr/workload") + f"?year={year}&msg=" + quote(msg), 303)


@router.get("/hr/workload", response_class=HTMLResponse)
def workload_page(request: Request, db: Session = Depends(get_db), year: int | None = None, msg: str = ""):
    from app.services import hr_workload as wl
    from app.routers.academic import _years
    y = _wl_year(db, year)
    data = wl.compute(db, y)
    return templates.TemplateResponse("hr_workload.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y), "d": data, "msg": msg,
        "people": [r["p"] for r in data["rows"]],
    })


@router.get("/hr/workload/{pid}", response_class=HTMLResponse)
def workload_person(pid: int, request: Request, db: Session = Depends(get_db), year: int | None = None, msg: str = ""):
    from fastapi import HTTPException
    from app.services import hr_workload as wl
    y = _wl_year(db, year)
    r, data = wl.person_row(db, y, pid)
    if not r:
        raise HTTPException(404)
    return templates.TemplateResponse("hr_workload_person.html", {
        "request": request, "school": get_school(db), "year": y, "r": r, "d": data, "msg": msg, "own": False,
        "label": __import__("app.routers.academic", fromlist=["_class_label"])._class_label,
    })


@router.get("/me/workload", response_class=HTMLResponse)
def workload_me(request: Request, db: Session = Depends(get_db)):
    """ครูดูภาระงานของตัวเองเท่านั้น (ไม่เห็นของคนอื่น ตามที่เจ้าของกำหนด)"""
    from app.services import hr_workload as wl
    pid = request.session.get("person_id")
    if not pid:
        return RedirectResponse("/hr/workload", 303)
    y = _wl_year(db)
    r, data = wl.person_row(db, y, int(pid))
    if not r:
        return RedirectResponse("/", 303)
    return templates.TemplateResponse("hr_workload_person.html", {
        "request": request, "school": get_school(db), "year": y, "r": r, "d": data, "msg": "", "own": True,
        "label": __import__("app.routers.academic", fromlist=["_class_label"])._class_label,
    })


@router.post("/hr/workload/duty")
def workload_duty_add(request: Request, db: Session = Depends(get_db), name: str = Form(""), weight: str = Form("1"),
                      person_ids: list[str] = Form([]), year: int = Form(0), back: int = Form(0)):
    from app.models import StaffDuty
    y = _wl_year(db, year or None)
    name = (name or "").strip()[:200]
    try:
        w = max(0.0, min(50.0, float(weight or 1)))
    except ValueError:
        w = 1.0
    ids = [int(x) for x in person_ids if str(x).isdigit() and db.get(Person, int(x))]
    if not name or not ids:
        return _wl_back(back, "ใส่ชื่อหน้าที่และเลือกบุคลากรอย่างน้อย 1 คน", y)
    for pid in dict.fromkeys(ids):
        db.add(StaffDuty(person_id=pid, year=y, name=name, weight=w))
    db.commit()
    return _wl_back(back, f"เพิ่มหน้าที่ \"{name}\" ให้ {len(ids)} คนแล้ว", y)


@router.post("/hr/workload/duty/{did}/delete")
def workload_duty_delete(did: int, db: Session = Depends(get_db), back: int = Form(0)):
    from app.models import StaffDuty
    d = db.get(StaffDuty, did)
    y = d.year if d else _wl_year(db)
    if d:
        db.delete(d)
        db.commit()
    return _wl_back(back, "ลบหน้าที่แล้ว", y)


@router.post("/hr/workload/copy-duties")
def workload_copy(db: Session = Depends(get_db), year: int = Form(0)):
    """คัดลอกหน้าที่จากปีการศึกษาก่อน (ต้นปีใหม่ไม่ต้องกรอกใหม่ทั้งหมด) ข้ามรายการที่มีอยู่แล้ว"""
    from app.models import StaffDuty
    y = _wl_year(db, year or None)
    have = {(d.person_id, d.name) for d in db.query(StaffDuty).filter_by(year=y)}
    n = 0
    for d in db.query(StaffDuty).filter_by(year=y - 1).all():
        if (d.person_id, d.name) not in have:
            db.add(StaffDuty(person_id=d.person_id, year=y, name=d.name, weight=d.weight, note=d.note))
            n += 1
    db.commit()
    return _wl_back(0, f"คัดลอกหน้าที่จากปี {y - 1} มา {n} รายการ", y)


@router.post("/hr/workload/settings")
async def workload_settings(request: Request, db: Session = Depends(get_db)):
    from app.services import hr_workload as wl
    f = await request.form()
    st = wl.setting(db)
    for k in ("w_period", "w_homeroom", "w_cohome", "w_sub", "w_proc", "w_lunch", "w_trip", "w_project"):
        try:
            setattr(st, k, max(0.0, min(50.0, float(f.get(k) or 0))))
        except ValueError:
            pass
    for k, lo, hi in (("high_pct", 100, 500), ("low_pct", 0, 100)):
        try:
            setattr(st, k, max(lo, min(hi, int(f.get(k) or getattr(st, k)))))
        except ValueError:
            pass
    db.commit()
    return _wl_back(0, "บันทึกน้ำหนักภาระงานแล้ว", _wl_year(db, int(f.get("year") or 0) or None))
