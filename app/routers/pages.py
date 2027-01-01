"""
pages.py
--------
เส้นทาง (URL) ของทุกหน้าในระบบ (เฟส 2)

หน้าหลัก:
  /                      Dashboard + ทะเบียนจัดซื้อ
  /settings              ตั้งค่าโรงเรียน + เกณฑ์วงเงิน + ผู้ลงนาม
  /masters               จัดการรายชื่อบุคลากร / ฝ่าย / โครงการ
  /vendors               ผู้ขาย/ผู้รับจ้าง
  /procurement/new       สร้างเรื่องจัดซื้อใหม่ (เลือกผู้ตรวจรับคนเดียว/คณะกรรมการ)
  /procurement/{id}      รายละเอียด + ออกเอกสารจากแม่แบบ
  /register.xlsx         ดาวน์โหลดทะเบียน Excel
"""
from pathlib import Path
from datetime import datetime, timedelta
from types import SimpleNamespace

from fastapi import APIRouter, Request, Depends, Form, UploadFile, File, Response, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse, JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy import or_, func

from app.database import get_db
from app.models import (
    School, Vendor, Procurement, ProcurementItem, Document,
    Person, Department, Project, ProjectBudgetRevision, ProjectReport, Committee, CommitteeMember,
    Asset, MaterialItem, MaterialTxn, Requisition, RequisitionItem, IssuedDocNo,
    DocNumberCounter, OfficeMemo, SchoolOrder, IncomingLetter, OutgoingLetter,
    DisburseMemo, ItemCatalog, Student, ProcurementPlan, Contract,
    AssetDisposal, AssetDisposalItem, ProjectActivity,
)
from app.services.project_activity import activity_maps, valid_activity
from app.services.asset_utils import (
    CATEGORIES, CATEGORY_LIFE, LEGACY_CATEGORY_LIFE, annual_depreciation, accumulated_depreciation,
    net_book_value, depreciation_schedule, material_balance, ASSET_STATUSES,
    ASSET_BAD_STATUSES,
)
from app.services.doc_number import (suggest_doc_no, commit_doc_no, check_doc_no,
                                     COUNTER_TYPES, parse_seq, remove_issued)
from app.services.budget import current_plan_year, plan_year_label, project_budget, project_spent
from app.services.render import (render_document, render_bundle, AVAILABLE_KINDS,
                                 kinds_for, book_purchase_of, WHT_KIND, spec_mode_of)
from app.services.register_export import export_register
from app.services.thai_holidays import holiday_map, year_range_for
from app.services.bulk_io import build_import_template, import_workbook
from app.services import file_upload
from app.services.pdf_extract import extract_letter_fields, extract_procurement_fields, extract_text_any
from app.services.ai_extract import extract_with_ai
from app.thai_utils import (current_fiscal_year, thai_date, bahttext, be_date_input, parse_be_date,
                            SCHOOL_LEVELS, GRADUATED, current_academic_year)
from app.templating import templates
from app.services.org_names import head_title, org_display
from app.thai_utils import fiscal_year_options

from app.services import staff

router = APIRouter()


def _to_int(v, default=0):
    """แปลงเป็นจำนวนเต็มแบบปลอดภัย (คืน default ถ้าไม่ใช่ตัวเลข)"""
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return default


def _to_float(v, default=0.0):
    """แปลงเป็นทศนิยมแบบปลอดภัย (คืน default ถ้าไม่ใช่ตัวเลข)"""
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return default


def _order_sort_key(p):
    """เรียงตามเลขใบสั่งซื้อ/จ้าง (ลำดับตัวเลข น้อย->มาก) เรื่องที่ยังไม่ออกใบสั่งไปท้าย"""
    return (0, parse_seq(p.order_no)) if (p.order_no or "").strip() else (1, p.id)


def get_school(db: Session) -> School:
    school = db.query(School).first()
    if school is None:
        school = School()
        db.add(school)
        db.commit()
        db.refresh(school)
    return school


# ลำดับเดือนตามปีงบประมาณไทย (ต.ค. -> ก.ย.) + ป้ายเดือน
_FY_MONTHS = [10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9]
_FY_MONTH_LABELS = ["ต.ค.", "พ.ย.", "ธ.ค.", "ม.ค.", "ก.พ.", "มี.ค.",
                    "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย."]
# สถานะเอกสาร + สีโดนัท (เรียงตามขั้นตอนงาน)
_STATUS_COLORS = [("ร่าง", "#9aa6b8"), ("อนุมัติ", "#16b364"),
                  ("ตรวจรับแล้ว", "#4880FF"), ("เบิกจ่ายแล้ว", "#3568e0")]


def _dashboard_charts(procurements):
    """คำนวณข้อมูลกราฟแดชบอร์ด: ยอดจัดซื้อรายเดือน (แท่ง) + สถานะเอกสาร (โดนัท)
    คืน dict สำหรับวาด SVG ในเทมเพลต (ออฟไลน์ ไม่ใช้ไลบรารีภายนอก)"""
    # --- รายเดือน ---
    sums = {m: 0.0 for m in _FY_MONTHS}
    for p in procurements:
        if p.order_date:                     # อิงวันที่ใบสั่งซื้อ/จ้าง (เรื่องที่ยังไม่ออกใบสั่ง = ยังไม่นับเป็นยอดซื้อ)
            sums[p.order_date.month] = sums.get(p.order_date.month, 0) + (p.total_amount or 0)
    maxv = max(sums.values()) or 1
    bars = [{"label": lab, "value": sums[m], "frac": sums[m] / maxv}
            for m, lab in zip(_FY_MONTHS, _FY_MONTH_LABELS)]
    monthly_max = max(sums.values())

    # --- สถานะ (โดนัท) ---
    counts = {s: 0 for s, _ in _STATUS_COLORS}
    for p in procurements:
        st = p.status if p.status in counts else "ร่าง"
        counts[st] += 1
    total = sum(counts.values())
    circ = 2 * 3.141592653589793 * 70.0       # รัศมีวงโดนัท r=70
    acc = 0.0
    segs = []
    for s, color in _STATUS_COLORS:
        frac = (counts[s] / total) if total else 0
        segs.append({
            "label": s, "color": color, "count": counts[s],
            "pct": round(frac * 100),
            "dash": frac * circ, "gap": circ - frac * circ,
            "offset": -acc * circ,
        })
        acc += frac
    return {
        "bars": bars, "monthly_max": monthly_max,
        "segs": segs, "status_total": total, "circ": circ,
    }


# ---------------- หน้าเลือกงาน (Hub) ----------------
def _is_director(request: Request) -> bool:
    """ผอ./รองผอ. ของโรงเรียน (อนุมัติเอกสารขั้นสุดท้าย)"""
    return bool(request.session.get("uid") and request.session.get("director")
                and request.session.get("role") != "superadmin")


def director_pending_counts(db: Session) -> dict:
    """จำนวนเอกสารที่รอ ผอ. อนุมัติ (ใช้ทั้งกล่องรออนุมัติและ badge บนเมนู)"""
    from app.models import LessonPlan, LeaveRequest, TravelRequest
    plans = db.query(LessonPlan).filter(LessonPlan.status == "director").count()
    leaves = db.query(LeaveRequest).filter(LeaveRequest.status == "personnel").count()
    travels = db.query(TravelRequest).filter(TravelRequest.status == "personnel").count()
    letters = db.query(IncomingLetter).filter(IncomingLetter.route_status == "director").count()
    from app.services.approval import pending_count
    docs = pending_count(db)
    return {"plans": plans, "leaves": leaves, "travels": travels, "letters": letters, "docs": docs,
            "total": plans + leaves + travels + letters + docs}


@router.get("/approvals", response_class=HTMLResponse)
def director_inbox(request: Request, db: Session = Depends(get_db), msg: str = "", err: str = ""):
    """กล่องรออนุมัติของ ผอ./รองผอ. - รวมแผนการสอน(ผ่านวิชาการ) + ลา/ไปราชการ(ผ่านบุคคล)"""
    if not _is_director(request):
        return RedirectResponse("/", status_code=303)
    from app.models import LessonPlan, LeaveRequest, TravelRequest
    plans = (db.query(LessonPlan).filter(LessonPlan.status == "director")
             .order_by(LessonPlan.reviewed_at.desc()).all())
    leaves = (db.query(LeaveRequest).filter(LeaveRequest.status == "personnel")
              .order_by(LeaveRequest.personnel_at.desc()).all())
    travels = (db.query(TravelRequest).filter(TravelRequest.status == "personnel")
               .order_by(TravelRequest.personnel_at.desc()).all())
    letters = (db.query(IncomingLetter).filter(IncomingLetter.route_status == "director")
               .order_by(IncomingLetter.id).all())
    from app.services.approval import KINDS as ap_kinds, is_acting, pending as ap_pending
    from app.routers.approval_flow import _decider_name, _director_sig_ok
    my_name = _decider_name(request, db)
    acting = is_acting(db, request.session.get("person_id"), my_name)
    return templates.TemplateResponse("director_inbox.html", {
        "sig_ok": _director_sig_ok(db, request),
        "acting": acting, "my_name": my_name if acting else "",
        "school_director": (get_school(db).director_name or "") if acting else "",
        "request": request, "school": get_school(db), "ap_docs": ap_pending(db), "ap_kinds": ap_kinds,
        "plans": plans, "leaves": leaves, "travels": travels, "letters": letters,
        "counts": director_pending_counts(db), "msg": msg, "err": err,
    })


@router.get("/", response_class=HTMLResponse)
def hub(request: Request, db: Session = Depends(get_db), msg: str = ""):
    """หน้าหลัก: เลือกเข้าใช้งาน ธุรการ / พัสดุ / การเงิน + ภาพรวมปีงบ"""
    # ผอ./รองผอ. = หน้าหลักเฉพาะ (งานต่างๆ อ่านอย่างเดียว + นิเทศ + กล่องรออนุมัติ)
    if request.session.get("director") and not request.session.get("owner"):
        school = get_school(db)
        return templates.TemplateResponse("director_hub.html", {
            "request": request, "school": school,
            "counts": director_pending_counts(db),
            "fiscal_year": current_fiscal_year(),
            "acad_year": school.academic_year or current_academic_year(),
        })
    # บัญชีครู: หน้าหลักเฉพาะหนังสือและงานที่ส่งถึงตนเอง
    if request.session.get("person_id") and not request.session.get("owner"):
        from app.services.home_dashboard import build
        return templates.TemplateResponse('teacher_home.html',dict(request=request,school=get_school(db),home=build(db,request.session)))
    fy = current_fiscal_year()
    stats = {
        "proc": db.query(Procurement).filter(Procurement.fiscal_year == fy).count(),
        "proc_amount": db.query(func.coalesce(func.sum(Procurement.total_amount), 0.0))
                         .filter(Procurement.fiscal_year == fy).scalar() or 0,
        "memo": db.query(OfficeMemo).filter(OfficeMemo.fiscal_year == fy).count(),
        "order": db.query(SchoolOrder).filter(SchoolOrder.fiscal_year == fy).count(),
        "incoming": db.query(IncomingLetter).filter(IncomingLetter.calendar_year == datetime.now().year + 543).count(),
        "outgoing": db.query(OutgoingLetter).filter(OutgoingLetter.fiscal_year == fy).count(),
        "asset": db.query(Asset).count(),
        "material": db.query(MaterialItem).count(),
    }
    admin_total = stats["memo"] + stats["order"] + stats["incoming"] + stats["outgoing"]

    # ---- เริ่มต้นใช้งานใน 10 นาที (ติ๊กอัตโนมัติจากรายการเริ่มต้นของทุกงานที่โรงเรียนใช้ · หน้าเต็มที่ /start) ----
    school = get_school(db)
    from app.services.quick_start import build as quick_start, tenant_modules
    qs = quick_start(db, school, tenant_modules(request.session.get("tid")))

    # แจ้งเตือนไอดีหลัก: มีงานที่โรงเรียนซื้อเพิ่มแต่ยังไม่ได้มอบสิทธิ์ให้ทีม
    from app.accounts import owner_new_modules
    from app.modules import MODULE_LABELS
    new_mods = owner_new_modules(request.session.get("uid")) if request.session.get("owner") else []
    new_mod_labels = [MODULE_LABELS.get(k, k) for k in new_mods]

    acad_year = school.academic_year or current_academic_year()
    from app.services.home_dashboard import build
    home = build(db,request.session)
    return templates.TemplateResponse("hub.html", {
        "request": request, "school": school, "fiscal_year": fy,
        "stats": stats, "admin_total": admin_total, "home":home,
        "qs": qs,
        "new_mod_labels": new_mod_labels,
        "acad_year": acad_year, "acad_year_auto": not school.academic_year,
        "acad_year_calc": current_academic_year(), "msg": msg,
        "banners": _home_banners(request),
    })


def _home_banners(request):
    """แบนเนอร์เลื่อนหน้าภาพรวม จัดการที่ /admin-console/banners
    ยังไม่เคยตั้งในคอนโซล = กรอบตัวอย่าง (เห็นเฉพาะตอนเปิดในเครื่อง)"""
    from app.services.home_banners import load, has_saved
    local = (request.url.hostname or "") in ("localhost", "127.0.0.1")
    items = load()
    if not has_saved():
        return items if local else []
    return [b for b in items if b.get("img") and b.get("on", True)]


@router.get("/start", response_class=HTMLResponse)
def quick_start_page(request: Request, db: Session = Depends(get_db)):
    """เริ่มต้นใช้งานใน 10 นาที: ขั้นจำเป็นของทุกงานที่โรงเรียนใช้ หน้าเดียว ตามลำดับ"""
    if request.session.get("person_id") and not request.session.get("owner"):
        return RedirectResponse("/academic", status_code=303)
    from app.services.quick_start import build, tenant_modules
    school = get_school(db)
    return templates.TemplateResponse("quick_start.html", {
        "request": request, "school": school,
        "qs": build(db, school, tenant_modules(request.session.get("tid"))),
    })


@router.post("/academic-year/advance")
def academic_year_advance(request: Request, db: Session = Depends(get_db)):
    """ครูแอดมิน (เจ้าของ) กดขึ้นปีการศึกษาใหม่ (+1) · กระทบค่าปริยายทุกงานวิชาการ"""
    from urllib.parse import quote
    if not request.session.get("owner"):
        return RedirectResponse("/", status_code=303)
    school = get_school(db)
    cur = school.academic_year or current_academic_year()
    school.academic_year = cur + 1
    db.commit()
    return RedirectResponse("/?msg=" + quote(f"ขึ้นปีการศึกษา {cur + 1} แล้ว"), status_code=303)


@router.post("/academic-year/reset")
def academic_year_reset(request: Request, db: Session = Depends(get_db)):
    """คืนค่าให้ระบบคำนวณปีการศึกษาตามปฏิทินเอง (ล้างค่าที่ตั้งไว้)"""
    from urllib.parse import quote
    if not request.session.get("owner"):
        return RedirectResponse("/", status_code=303)
    school = get_school(db)
    school.academic_year = None
    db.commit()
    return RedirectResponse("/?msg=" + quote("คืนค่าคำนวณปีการศึกษาอัตโนมัติแล้ว"), status_code=303)


# ---------------- ค้นหากลาง (ข้ามทุกงาน) ----------------
def _search_groups(request, db, q, limit):
    from app.services.search import search, allowed_modules
    sess = request.session
    teacher = bool(sess.get("person_id")) and not sess.get("owner")
    return search(db, q, allowed_modules(sess, sess.get("tid")), limit=limit, data=not teacher)


@router.get("/search", response_class=HTMLResponse)
def global_search(request: Request, db: Session = Depends(get_db), q: str | None = None):
    """ค้นหารวมทุกงาน (ดู services/search.py)"""
    from app.services.search import MOD_SHORT
    q = (q or "").strip()
    groups = _search_groups(request, db, q, 20) if q else []
    return templates.TemplateResponse("search_results.html", {
        "request": request, "q": q, "groups": groups, "mod_short": MOD_SHORT,
        "total": sum(len(g["items"]) for g in groups),
    })


@router.get("/search/suggest")
def search_suggest(request: Request, db: Session = Depends(get_db), q: str = ""):
    """ผลค้นหาย่อ ๆ ให้กล่องค้นหาในแถบบนแสดงระหว่างพิมพ์"""
    q = q.strip()
    if len(q) < 2:
        return {"groups": []}
    groups = _search_groups(request, db, q, 4)
    return {"groups": [dict(label=g["label"], items=g["items"][:4]) for g in groups[:6]]}


# ---------------- ทะเบียนเลขหนังสือกลาง (ใช้ร่วมทุกงาน) ----------------
@router.get("/docnos", response_class=HTMLResponse)
def docnos_page(request: Request, db: Session = Depends(get_db),
                year: int | None = None):
    from app.services.doc_number import doc_year
    from app.services.doc_register import records, summary as register_summary
    fy = year or doc_year("memo", current_fiscal_year())
    buckets = {t: year if year else doc_year(t, current_fiscal_year()) for t in COUNTER_TYPES}
    all_rows = records(db)
    rows = [r for r in all_rows if r.fiscal_year == buckets.get(r.doc_type, fy)]
    groups = {}
    for r in rows: groups.setdefault(r.doc_type, []).append(r)
    years = fiscal_year_options([r.fiscal_year for r in all_rows], fy)
    return templates.TemplateResponse("docnos.html", {
        "request": request, "groups": groups, "type_labels": COUNTER_TYPES,
        "fiscal_year": fy, "years": years, "current_sets": not bool(year),
        "summary": register_summary(db, buckets),
    })


@router.get("/docnos/peek")
def docnos_peek(request: Request, db: Session = Depends(get_db), year: int | None = None):
    from app.services.doc_number import doc_year
    from app.services.doc_register import summary as register_summary
    fy = year or current_fiscal_year()
    items = register_summary(db, {t: doc_year(t,fy) for t in COUNTER_TYPES})
    for item in items: item['date'] = thai_date(item['date']) if item['date'] else ''
    from app.services import loan_no
    used = loan_no.used(db, fy)
    if used:
        last = max(used, key=lambda r: (loan_no._seq(r.contract_no), r.id))
        items.append({"label": "สัญญายืมเงิน", "last": last.contract_no, "next": loan_no.next_no(db, fy),
                      "date": thai_date(last.date) if last.date else "", "subject": " ".join(x for x in (last.borrower, last.purpose) if x)[:80],
                      "gap": False, "reserved": "", "conflict": False})
    else:
        items.append({"label": "สัญญายืมเงิน", "last": "-", "next": loan_no.next_no(db, fy), "date": "", "subject": "",
                      "gap": False, "reserved": "", "conflict": False})
    return JSONResponse({"year": fy, "items": items})


@router.get("/docnos/check")
def docnos_check(db: Session = Depends(get_db), type: str = "memo", no: str = "", fy: str = "",
                 date: str = "", source: str = "", ref: str = ""):
    """เช็กเลขซ้ำระหว่างกรอก ใช้กับทุกฟอร์มที่ออกเลข (memo-no-check.js)"""
    from app.services.doc_number import used_by_other, doc_year, parse_outgoing_seq, COUNTER_TYPES
    no = no.strip()
    if not no or type not in COUNTER_TYPES:
        return JSONResponse({"ok": True})
    try: year = int(fy)
    except ValueError: year = current_fiscal_year()
    seq = parse_outgoing_seq(no) if type == "outgoing" else parse_seq(no)
    if not seq:
        return JSONResponse({"ok": True})
    try: ref_id = int(ref) if ref.strip() else None
    except ValueError: ref_id = None
    d = parse_be_date(date) if date.strip() else None
    used = used_by_other(db, type, doc_year(type, year, no, d), seq, source if ref_id else "", ref_id)
    if not used:
        return JSONResponse({"ok": True})
    return JSONResponse({"ok": False, "no": used.full_no, "subject": used.subject or "ไม่ระบุเรื่อง",
                         "href": getattr(used, "href", "") or "", "next": suggest_doc_no(db, type, year)})


@router.post("/docnos/{did}/update")
def docno_update(did: int, request: Request, db: Session = Depends(get_db), subject: str = Form(""),
                 date: str = Form("")):
    """แก้ไขเรื่อง/วันที่ของเลขที่ในทะเบียนกลาง"""
    r = db.get(IssuedDocNo, did)
    if r and r.source and r.ref_id is not None:
        from app.services.doc_register import source_link
        raise HTTPException(409, "กรุณาจัดการรายการนี้ที่งานต้นทาง: " + (source_link(r.doc_type,r.source,r.ref_id) or r.source))
    fy = r.fiscal_year if r else current_fiscal_year()
    if r:
        r.subject = (subject or "").strip()
        d = parse_be_date(date)
        if d:
            r.date = d
        db.commit()
    if request.headers.get("X-Requested-With") == "fetch":
        return JSONResponse({"ok": bool(r)})
    return RedirectResponse(f"/docnos?year={fy}&saved=1", status_code=303)


@router.post("/docnos/{did}/delete")
def docno_delete(did: int, request: Request, db: Session = Depends(get_db)):
    """ลบเลขที่ออกจากทะเบียนกลาง - ถ้ามาจากงานธุรการ (บันทึกข้อความ/คำสั่ง/หนังสือส่ง)
    ลบเอกสารต้นทางในงานธุรการให้ด้วย เพื่อให้ทะเบียนกับงานธุรการตรงกัน (AJAX ไม่รีเฟรชหน้า)"""
    r = db.get(IssuedDocNo, did)
    if r and r.source and r.ref_id is not None:
        from app.services.doc_register import source_link
        raise HTTPException(409, "กรุณาจัดการรายการนี้ที่งานต้นทาง: " + (source_link(r.doc_type,r.source,r.ref_id) or r.source))
    fy = r.fiscal_year if r else current_fiscal_year()
    removed_source = False
    if r:
        if r.source == "admin" and r.ref_id:
            from app.models import OfficeMemo, SchoolOrder, OfficialLetter
            model = {"memo": OfficeMemo, "command": SchoolOrder,
                     "outgoing": OfficialLetter}.get(r.doc_type)
            src = db.get(model, r.ref_id) if model else None
            if src:
                db.delete(src); removed_source = True
        db.delete(r); db.commit()
    if request.headers.get("X-Requested-With") == "fetch":
        return JSONResponse({"ok": bool(r), "removed_source": removed_source})
    return RedirectResponse(f"/docnos?year={fy}", status_code=303)


@router.get("/docnos/register.docx")
def docnos_register_doc(request: Request, db: Session = Depends(get_db), year: int | None = None):
    """ออกไฟล์ทะเบียนหนังสือราชการ (Word แนวนอน) แยกตารางตามประเภทเอกสาร"""
    from app.services.docno_register import render_docno_register
    from app.services.doc_number import doc_year
    from app.services.doc_register import records
    fy = year or doc_year("memo",current_fiscal_year())
    rows = [r for r in records(db) if r.fiscal_year == (year if year else doc_year(r.doc_type,current_fiscal_year()))]
    groups = {}
    for r in rows:
        groups.setdefault(r.doc_type, []).append(r)
    label = fy if year else f"ชุดปัจจุบัน (หนังสือราชการ {doc_year('memo',current_fiscal_year())} / ใบสั่งซื้อและใบสั่งจ้าง {current_fiscal_year()})"
    path = render_docno_register(groups, COUNTER_TYPES, label, get_school(db))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# ---------------- งานพัสดุ: Dashboard / ทะเบียน ----------------
@router.get("/procurement", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db),
              year: int | None = None, q: str | None = None):
    from app.services.procurement_setup import setup_steps as proc_setup_steps
    fy = year or current_fiscal_year()
    q = (q or "").strip()
    if q:
        # ค้นหาข้ามทุกปีงบ: เรื่อง / เลขที่บันทึก / ชื่อผู้ขาย
        like = f"%{q}%"
        procurements = (
            db.query(Procurement)
            .outerjoin(Procurement.vendor)
            .filter(or_(Procurement.subject.ilike(like),
                        Procurement.memo_no.ilike(like),
                        Vendor.name.ilike(like)))
            .order_by(Procurement.id.desc()).all()
        )
    else:
        procurements = (
            db.query(Procurement).filter(Procurement.fiscal_year == fy)
            .order_by(Procurement.id.desc()).all()
        )
    years = fiscal_year_options(
        [r[0] for r in db.query(Procurement.fiscal_year).distinct()], fy)
    total_amount = sum(p.total_amount or 0 for p in procurements)
    # กราฟแสดงเฉพาะมุมมองรายปีงบ (ไม่แสดงตอนค้นหาข้ามปี)
    charts = None if q else _dashboard_charts(procurements)
    # แยกทะเบียนคุม: จัดซื้อ (ซื้อ) / จัดจ้าง (จ้าง) เป็นคนละเล่ม
    buys = sorted([p for p in procurements if (p.proc_type or "ซื้อ") == "ซื้อ"], key=_order_sort_key)
    hires = sorted([p for p in procurements if (p.proc_type or "ซื้อ") == "จ้าง"], key=_order_sort_key)
    return templates.TemplateResponse("dashboard.html", {
        "request": request, "school": get_school(db), "procurements": procurements,
        "buys": buys, "hires": hires, "today_dt": datetime.now(),
        "buy_total": sum(p.total_amount or 0 for p in buys),
        "hire_total": sum(p.total_amount or 0 for p in hires),
        "fiscal_year": fy, "years": years, "total_amount": total_amount,
        "count": len(procurements), "q": q, "charts": charts,
        **_paid_before_box(db),
        "setup": proc_setup_steps(db, fy, get_school(db)),
    })


# ---------------- ตั้งค่าโรงเรียน ----------------
@router.get("/settings", response_class=HTMLResponse)
def settings_form(request: Request, db: Session = Depends(get_db),
                  imported: str | None = None, import_err: str | None = None):
    err_msg = {"type": "ไฟล์ต้องเป็น .xlsx เท่านั้น",
               "read": "อ่านไฟล์ไม่สำเร็จ ตรวจสอบว่าใช้เทมเพลตที่ถูกต้อง"}.get(import_err)
    return templates.TemplateResponse("settings.html", {
        "request": request, "school": get_school(db),
        "persons": db.query(Person).order_by(Person.name).all(),
        "officer_roles": staff.ROLES, "officer_choices": staff.roster(db, get_school(db)),
        "import_lines": _decode_import_summary(imported),
        "import_err": err_msg,
    })


@router.post("/settings")
def settings_save(
    db: Session = Depends(get_db),
    name: str = Form(""), address: str = Form(""),
    district: str = Form(""), province: str = Form(""), area_office: str = Form(""),
    tax_id: str = Form(""),
    director_name: str = Form(""), director_position: str = Form("ผู้อำนวยการโรงเรียน"),
    officer_name: str = Form(""), head_officer_name: str = Form(""),
    finance_officer_name: str = Form(""), finance_head_name: str = Form(""),
    admin_officer_name: str = Form(""), academic_head_name: str = Form(""),
    academic_head_email: str = Form(""), hr_head_email: str = Form(""),
    director_email: str = Form(""),
    doc_prefix: str = Form("ศธ"), doc_set_threshold: str = Form(""),
    delegation_cmd_no: str = Form(""), delegation_cmd_date: str = Form(""),
    project_year_mode: str = Form("budget"),
    attendance_by_subject: str = Form(""),
    approval_on: str = Form(""),
    thai_digits: str = Form(""),
):
    s = get_school(db)
    s.name, s.address, s.district, s.province = name, address, district, province
    s.area_office = area_office.strip()
    s.tax_id = "".join(ch for ch in tax_id if ch.isdigit())    # เก็บเฉพาะตัวเลข (พิมพ์ขีด/เว้นวรรคมาได้)
    s.director_name, s.director_position = director_name, director_position
    s.officer_name, s.head_officer_name = officer_name, head_officer_name
    s.finance_officer_name = finance_officer_name.strip()
    s.finance_head_name = finance_head_name.strip()
    s.admin_officer_name = admin_officer_name.strip()
    s.academic_head_name = academic_head_name.strip()
    s.academic_head_email = academic_head_email.strip()
    s.hr_head_email = hr_head_email.strip()
    s.director_email = director_email.strip()
    s.project_year_mode = "academic" if project_year_mode == "academic" else "budget"
    s.attendance_by_subject = bool(attendance_by_subject)
    s.approval_on = bool(approval_on)
    s.thai_digits = bool(thai_digits)
    s.doc_prefix, s.doc_set_threshold = doc_prefix, _to_float(doc_set_threshold, 5000.0)
    s.delegation_cmd_no = (delegation_cmd_no or "").strip()
    s.delegation_cmd_date = parse_be_date(delegation_cmd_date) if delegation_cmd_date.strip() else None
    db.commit()
    return RedirectResponse("/settings?saved=1", status_code=303)


@router.get("/notices/{nid}")
def notice_open(nid: int, request: Request, db: Session = Depends(get_db)):
    """เปิดแจ้งเตือน -> ทำเครื่องหมายอ่านแล้ว + ไปหน้าเป้าหมาย"""
    from app.models import Notification
    from datetime import datetime as _dt
    n = db.get(Notification, nid)
    dest = "/"
    if n and n.person_id == request.session.get("person_id"):
        if not n.read_at:
            n.read_at = _dt.now(); db.commit()
        dest = n.link or "/"
    return RedirectResponse(dest, status_code=303)


# ---------------- วิธีใช้งาน (คู่มือในแอป) ----------------
def _youtube_id(url: str) -> str:
    """ดึงรหัสวิดีโอ YouTube จากลิงก์หลายรูปแบบ (watch?v= / youtu.be / embed / shorts) คืน '' ถ้าไม่พบ"""
    import re
    u = (url or "").strip()
    if not u:
        return ""
    m = re.search(r"(?:youtu\.be/|youtube\.com/(?:watch\?v=|embed/|shorts/|live/|v/)|[?&]v=)([A-Za-z0-9_-]{8,})", u)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{8,}", u):   # วางเฉพาะรหัสวิดีโอมาก็ได้
        return u
    return ""


def _guide_videos() -> dict:
    """อ่านลิงก์วิดีโอสอนการใช้งานจาก app/static/guide/videos.json -> {section: youtube_id}
    เจ้าของแค่วางลิงก์ YouTube ในไฟล์นั้น (เว้นว่าง = ไม่แสดงวิดีโอ) · อ่านสดทุกครั้ง แก้แล้วเห็นทันที"""
    import json
    from pathlib import Path
    out = {}
    try:
        p = Path(__file__).resolve().parents[1] / "static" / "guide" / "videos.json"
        raw = json.loads(p.read_text(encoding="utf-8"))
        for k, v in raw.items():
            if k.startswith("_"):
                continue
            vid = _youtube_id(v if isinstance(v, str) else "")
            if vid:
                out[k] = vid
    except Exception:
        pass
    return out


@router.get("/guide", response_class=HTMLResponse)
def guide_page(request: Request):
    from app.seller_config import pricing_context
    from app.routers.auth import site_url
    return templates.TemplateResponse("guide.html",
                                      {"request": request, "videos": _guide_videos(), "site_url": site_url(),
                                       **pricing_context()})


# ---------------- ติดต่อเจ้าหน้าที่ / รีวิว ----------------
@router.get("/support", response_class=HTMLResponse)
def support_page(request: Request):
    selector = request.query_params.get('setup')
    if selector:
        from app.routers.setup_service import support_panel
        return support_panel(request, selector)
    from app.seller_config import SELLER
    return templates.TemplateResponse("support.html", {
        "request": request, "facebook": SELLER.get("facebook", ""),
        "sent": request.query_params.get("sent"), "rated": request.query_params.get("rated"),
        "contact_open": request.query_params.get("contact") == '1' or bool(request.query_params.get('sent') or request.query_params.get('rated')),
    })


@router.post("/support")
def support_submit(request: Request, message: str = Form("")):
    from app.accounts import add_lead
    if message.strip():
        add_lead(kind="support", school_name=request.session.get("name", ""),
                 email=request.session.get("username", ""), tenant_id=request.session.get("tid"),
                 login_user=request.session.get("username", ""), note=message.strip(), status="ใหม่")
    return RedirectResponse("/support?sent=1", status_code=303)


@router.post("/support/review")
def support_review(request: Request, stars: str = Form("5"), comment: str = Form("")):
    from app.accounts import add_lead
    add_lead(kind="review", school_name=request.session.get("name", ""),
             email=request.session.get("username", ""), tenant_id=request.session.get("tid"),
             login_user=request.session.get("username", ""), amount=_to_float(stars, 5),
             note=comment.strip(), status="ใหม่")
    return RedirectResponse("/support?rated=1", status_code=303)


# ---------------- สำรอง / กู้คืนข้อมูล ----------------
# ไฟล์สำรองของโรงเรียน = .zip (ข้อมูลทุกงาน + บัญชีผู้ใช้) เซ็นด้วยคีย์เซิร์ฟเวอร์ (services/backup_file.py)
# กู้คืน 2 ขั้น: อัปโหลด -> หน้าตรวจ (ไฟล์ของใคร วันไหน มีอะไร) -> กดยืนยัน
# บัญชีทดลองใช้กู้คืนได้เฉพาะไฟล์ของบัญชีตัวเอง (กันสมัครใหม่แล้วกู้ไฟล์เดิมเพื่อใช้ฟรีต่อ)


def _backup_zip_bytes(request: Request) -> tuple:
    """สร้างไฟล์สำรอง .zip ในหน่วยความจำ -> (bytes, จำนวนบัญชีที่ใส่ไป)"""
    from app.accounts import export_accounts
    from app.database import current_db_path, _checkpoint
    from app.services import backup_file
    _checkpoint()                       # เขียนข้อมูลที่ยังค้างใน WAL ลงไฟล์ก่อน
    from app.accounts import tenant_state
    tid = request.session.get("tid")
    users = export_accounts(tid)
    # ชื่อโรงเรียนจากบัญชีโรงเรียน (session "name" เป็นชื่อผู้ใช้ที่ล็อกอิน ไม่ใช่ชื่อโรงเรียน)
    school_name = (tenant_state(tid) or {}).get("name") or ""
    data = backup_file.build(tid, school_name, current_db_path(), users)
    return data, len(users)


@router.get("/backup")
def backup_download(request: Request):
    """ดาวน์โหลดไฟล์สำรองของโรงเรียน (.zip = ข้อมูลทุกงาน + บัญชีผู้ใช้)"""
    from urllib.parse import quote
    from app.accounts import audit
    data, n_users = _backup_zip_bytes(request)
    audit("data.download", request=request,
          detail=f"ดาวน์โหลดไฟล์สำรองของโรงเรียน (ข้อมูลทั้งหมด + บัญชีผู้ใช้ {n_users} บัญชี)")
    fname = f"school-backup-{datetime.now():%Y%m%d-%H%M}.zip"
    return Response(
        content=data, media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename*=utf-8''" + quote(fname)})


def _tenant_plan(request: Request) -> str:
    from app.accounts import tenant_state
    st = tenant_state(request.session.get("tid")) or {}
    return st.get("plan") or "member"


@router.get("/settings/backup", response_class=HTMLResponse)
def settings_backup(request: Request):
    """สำรอง (โซนปลอดภัย) / กู้คืน (โซนเตือน)"""
    return templates.TemplateResponse("settings_backup.html", {
        "request": request, "plan": _tenant_plan(request), "check": None})


@router.post("/restore")
async def restore_upload(request: Request, file: UploadFile = File(...)):
    """กู้คืนขั้นที่ 1: อัปโหลดแล้วแสดงรายละเอียดไฟล์ (ยังไม่เขียนทับอะไร)"""
    from app.accounts import audit
    from app.services import backup_file
    tid = request.session.get("tid")
    data = await file.read()
    info = backup_file.read(data)
    plan = _tenant_plan(request)
    allowed, why = backup_file.decide(info, tid, plan)
    token = backup_file.stash(tid, "restore", data) if allowed else ""
    if info.get("ok") and not allowed:
        audit("data.restore_blocked", request=request,
              detail=f"บล็อกกู้คืนไฟล์ {file.filename}: {why} (ต้นทาง {info.get('origin') or 'ไม่ระบุ'})")
    meta = info.get("meta") or {}
    return templates.TemplateResponse("settings_backup.html", {
        "request": request, "plan": plan,
        "check": {"ok": info.get("ok"), "allowed": allowed, "why": why, "token": token,
                  "filename": file.filename, "size_kb": len(data) // 1024,
                  "school": meta.get("school_name") or "", "created": meta.get("created_at") or "",
                  "accounts": len(info.get("users") or []), "counts": info.get("counts") or [],
                  "signed": info.get("signed"), "same": str(info.get("origin")) == str(tid)}})


@router.post("/restore/confirm")
async def restore_confirm(request: Request, token: str = Form("")):
    """กู้คืนขั้นที่ 2: กดยืนยันแล้วจึงเขียนทับ (ตรวจกติกาซ้ำอีกรอบ)"""
    from app.accounts import audit, import_accounts
    from app.database import restore_db
    from app.services import backup_file
    tid = request.session.get("tid")
    data = backup_file.load(tid, "restore", token)
    if data is None:
        return RedirectResponse("/settings/backup?restore_err=expired", status_code=303)
    info = backup_file.read(data)
    allowed, _why = backup_file.decide(info, tid, _tenant_plan(request))
    if not allowed:
        backup_file.drop(tid, "restore", token)
        return RedirectResponse("/settings/backup?restore_err=blocked", status_code=303)
    try:
        restore_db(info["db_bytes"])
    except Exception:
        audit("data.restore", request=request, detail="กู้คืนไม่สำเร็จ (ไฟล์เสีย)")
        return RedirectResponse("/settings/backup?restore_err=fail", status_code=303)
    backup_file.drop(tid, "restore", token)
    detail = f"เขียนทับข้อมูลทั้งโรงเรียนจากไฟล์สำรอง ({len(data)//1024} KB)"
    q = "restored=1"
    users = info.get("users")
    if users:
        res = import_accounts(tid, users, keep_username=request.session.get("username", ""))
        detail += f" บัญชีผู้ใช้: เพิ่ม {res['added']} แก้ไข {res['updated']} ข้าม {res['skipped']}"
        q += f"&users={res['added'] + res['updated']}"
    audit("data.restore", request=request, detail=detail)
    return RedirectResponse(f"/settings/backup?{q}", status_code=303)


# ---------------- มาสเตอร์ลิสต์ (บุคลากร/ฝ่าย/โครงการ) ----------------
def _decode_import_summary(imported: str | None) -> list:
    """แปลง query 'บุคลากร:12+2,โครงการ:5+0,โรงเรียน:u6' เป็นข้อความอ่านง่าย"""
    if not imported or imported == "none":
        return []
    lines = []
    for part in imported.split(","):
        if ":" not in part:
            continue
        sheet, val = part.split(":", 1)
        if val.startswith("u"):
            lines.append(f"{sheet}: อัปเดต {val[1:]} ช่อง")
        elif "+" in val:
            added, skipped = val.split("+", 1)
            msg = f"{sheet}: เพิ่ม {added} รายการ"
            if skipped and skipped != "0":
                msg += f" (ข้ามชื่อซ้ำ {skipped})"
            lines.append(msg)
    return lines


@router.get("/masters", response_class=HTMLResponse)
def masters_page(request: Request, db: Session = Depends(get_db),
                 imported: str | None = None, import_err: str | None = None):
    err_msg = {"type": "ไฟล์ต้องเป็น .xlsx เท่านั้น",
               "read": "อ่านไฟล์ไม่สำเร็จ ตรวจสอบว่าใช้เทมเพลตที่ถูกต้อง"}.get(import_err)
    from app.accounts import list_teacher_accounts
    linked = {a["person_id"]: a for a in list_teacher_accounts(request.session.get("tid"))}
    return templates.TemplateResponse("masters.html", {
        "request": request, "linked": linked,
        "persons": db.query(Person).order_by(Person.name).all(),
        "departments": db.query(Department).order_by(Department.name).all(),
        "projects": db.query(Project).order_by(Project.name).all(),
        "positions": POSITION_CHOICES,
        "import_lines": _decode_import_summary(imported),
        "import_err": err_msg,
    })


@router.get("/masters/person/{pid}", response_class=HTMLResponse)
def person_detail(pid: int, request: Request, db: Session = Depends(get_db), tab: str = "info"):
    from app.accounts import list_teacher_accounts
    p = db.get(Person, pid)
    if not p:
        return RedirectResponse("/masters", status_code=303)
    acct = next((a for a in list_teacher_accounts(request.session.get("tid"))
                 if a["person_id"] == pid), None)
    return templates.TemplateResponse("masters_person.html", {
        "request": request, "p": p, "acct": acct, "tab": tab,
        "positions": POSITION_CHOICES, "is_owner": bool(request.session.get("owner")),
        "bd": be_date_input(p.birthdate) if p.birthdate else "",
        "sd": be_date_input(p.start_date) if p.start_date else "",
    })


@router.post("/masters/person/{pid}/save")
def person_save(pid: int, db: Session = Depends(get_db), name: str = Form(...),
                position: str = Form(""), person_type: str = Form("ครู"), rank: str = Form(""),
                id_card: str = Form(""), birthdate: str = Form(""), start_date: str = Form(""),
                phone: str = Form(""), email: str = Form(""), salary: str = Form("0"),
                active: str = Form("")):
    p = db.get(Person, pid)
    if not p:
        return RedirectResponse("/masters", status_code=303)
    p.name = name.strip() or p.name
    p.position = position.strip()
    p.person_type = (person_type or "ครู").strip()
    p.rank = rank.strip(); p.id_card = id_card.strip()
    p.birthdate = parse_be_date(birthdate); p.start_date = parse_be_date(start_date)
    p.phone = phone.strip(); p.email = email.strip()
    p.salary = _to_float(salary, 0.0)
    p.active = bool(active)
    db.commit()
    return RedirectResponse(f"/masters/person/{pid}?saved=1", status_code=303)


@router.get("/masters/template.xlsx")
def masters_template():
    """ดาวน์โหลดเทมเพลต Excel สำหรับกรอกข้อมูลตั้งต้นทีละมาก ๆ"""
    path = build_import_template()
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def _import_query(summary: dict) -> str:
    # เข้ารหัสสรุปผลเป็น query string สั้น ๆ เช่น บุคลากร:12+2,โครงการ:5+0
    parts = []
    for sheet, r in summary.items():
        if "updated" in r:
            parts.append(f"{sheet}:u{r['updated']}")
        else:
            parts.append(f"{sheet}:{r.get('added', 0)}+{r.get('skipped', 0)}")
    return ",".join(parts) if parts else "none"


@router.get("/settings/import", response_class=HTMLResponse)
def settings_import(request: Request, imported: str | None = None, import_err: str | None = None):
    """นำเข้าข้อมูลตั้งต้นจาก Excel 3 ขั้น: ดาวน์โหลดเทมเพลต > อัปโหลด > ตรวจก่อนนำเข้า"""
    err_msg = {"type": "ไฟล์ต้องเป็น .xlsx เท่านั้น",
               "read": "อ่านไฟล์ไม่สำเร็จ ตรวจสอบว่าใช้เทมเพลตที่ถูกต้อง",
               "expired": "ไฟล์ที่อัปโหลดหมดเวลารอยืนยันแล้ว อัปโหลดใหม่อีกครั้ง"}.get(import_err)
    return templates.TemplateResponse("settings_import.html", {
        "request": request, "import_lines": _decode_import_summary(imported), "import_err": err_msg,
        "preview": None})


@router.post("/masters/import")
async def masters_import(request: Request, db: Session = Depends(get_db), file: UploadFile = File(...)):
    """อัปโหลดไฟล์ Excel: ขั้นตรวจก่อนนำเข้า (ลองนำเข้าแล้วย้อนกลับ ยังไม่บันทึกอะไร)"""
    from app.services import backup_file
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        return RedirectResponse("/settings/import?import_err=type", status_code=303)
    content = await file.read()
    try:
        summary = import_workbook(content, db, dry_run=True)
    except Exception:
        db.rollback()
        return RedirectResponse("/settings/import?import_err=read", status_code=303)
    token = backup_file.stash(request.session.get("tid"), "import", content)
    return templates.TemplateResponse("settings_import.html", {
        "request": request, "import_lines": [], "import_err": None,
        "preview": {"token": token, "filename": file.filename,
                    "lines": _decode_import_summary(_import_query(summary)),
                    "empty": not any((r.get("added") or r.get("updated")) for r in summary.values())}})


@router.post("/masters/import/confirm")
async def masters_import_confirm(request: Request, db: Session = Depends(get_db), token: str = Form("")):
    """กดยืนยันแล้วจึงนำเข้าจริง"""
    from app.services import backup_file
    tid = request.session.get("tid")
    content = backup_file.load(tid, "import", token)
    if content is None:
        return RedirectResponse("/settings/import?import_err=expired", status_code=303)
    try:
        summary = import_workbook(content, db)
    except Exception:
        db.rollback()
        return RedirectResponse("/settings/import?import_err=read", status_code=303)
    backup_file.drop(tid, "import", token)
    return RedirectResponse(f"/settings/import?imported={_import_query(summary)}", status_code=303)


@router.post("/masters/person")
def add_person(db: Session = Depends(get_db), name: str = Form(...), position: str = Form("ครู"),
               person_type: str = Form("ครู"), rank: str = Form(""), id_card: str = Form(""),
               birthdate: str = Form(""), start_date: str = Form(""), phone: str = Form(""),
               email: str = Form(""), salary: str = Form("0")):
    from app.thai_utils import parse_be_date
    db.add(Person(name=name.strip(), position=(position or "ครู").strip(),
                  person_type=(person_type or "ครู").strip(), rank=rank.strip(),
                  id_card=id_card.strip(), birthdate=parse_be_date(birthdate),
                  start_date=parse_be_date(start_date), phone=phone.strip(),
                  email=email.strip(), salary=_to_float(salary, 0.0)))
    db.commit()
    return RedirectResponse("/masters?added_p=1", status_code=303)


@router.post("/masters/department")
def add_department(db: Session = Depends(get_db), name: str = Form(...)):
    db.add(Department(name=name.strip())); db.commit()
    return RedirectResponse("/masters?tab=dept&saved=1", status_code=303)


@router.post("/masters/project")
def add_project(db: Session = Depends(get_db), name: str = Form(...),
                budget: str = Form("0"), budget_note: str = Form("")):
    db.add(Project(name=name, budget=_to_float(budget, 0.0),
                   budget_note=(budget_note or "").strip()))
    db.commit()
    return RedirectResponse("/masters", status_code=303)


@router.post("/masters/{kind}/{item_id}/update")
def update_master(kind: str, item_id: int, db: Session = Depends(get_db),
                  name: str = Form(...), position: str = Form("ครู"),
                  budget: str = Form("0"), budget_note: str = Form(""), email: str | None = Form(None)):
    model = {"person": Person, "department": Department, "project": Project}.get(kind)
    if model:
        obj = db.get(model, item_id)
        if obj:
            obj.name = name
            if kind == "person":
                obj.position = position
                if email is not None:          # อีเมลรับแจ้งเตือน (ใบลา/หนังสือเวียน/ผลอนุมัติ)
                    obj.email = email.strip()
            elif kind == "project":
                obj.budget = _to_float(budget, 0.0)
                obj.budget_note = (budget_note or "").strip()
            db.commit()
    return RedirectResponse("/masters?tab=dept&saved=1" if kind == "department" else "/masters?saved=1", status_code=303)


@router.post("/masters/{kind}/{item_id}/delete")
def delete_master(kind: str, item_id: int, db: Session = Depends(get_db)):
    model = {"person": Person, "department": Department, "project": Project}.get(kind)
    if model:
        obj = db.get(model, item_id)
        if obj:
            if kind == 'project':
                from app.services.plan_funding import drop_project
                drop_project(db, obj)
            if kind == "person" and getattr(obj, "signature", ""):
                from app.services.signature import delete_signature
                delete_signature(obj.signature)
            db.delete(obj); db.commit()
    return RedirectResponse("/masters?tab=dept" if kind == "department" else "/masters", status_code=303)


# ---------------- ลายเซ็นบุคลากร ----------------
@router.post("/masters/person/{pid}/signature")
async def upload_signature(pid: int, db: Session = Depends(get_db),
                           file: UploadFile = File(...), mode: str = Form("")):
    from app.services.signature import process_signature, delete_signature
    p = db.get(Person, pid)
    if not p:
        return RedirectResponse("/masters", status_code=303)
    data = await file.read()
    if len(data) > 8 * 1024 * 1024:      # จำกัด ~8MB
        return RedirectResponse("/masters?sig=big", status_code=303)
    # mode=client -> ผู้ใช้ปรับ/ลบพื้นหลังเองจาก editor แล้ว เซิร์ฟเวอร์แค่ตัดขอบ+ย่อ (ไม่ลบขาวซ้ำ)
    new_name = process_signature(data, remove_white=(mode != "client"))
    if not new_name:
        return RedirectResponse("/masters?sig=bad", status_code=303)
    if p.signature:                       # ลบไฟล์เก่า
        delete_signature(p.signature)
    p.signature = new_name
    db.commit()
    return RedirectResponse(f"/masters/person/{pid}?tab=sig&sig=ok", status_code=303)


@router.post("/masters/person/{pid}/signature/delete")
def remove_signature(pid: int, db: Session = Depends(get_db)):
    from app.services.signature import delete_signature
    p = db.get(Person, pid)
    if p and p.signature:
        delete_signature(p.signature)
        p.signature = ""
        db.commit()
    return RedirectResponse(f"/masters/person/{pid}?tab=sig", status_code=303)


@router.get("/signatures/{name}")
def serve_signature(name: str):
    from app.services.signature import signature_full_path
    path = signature_full_path(name)
    if not path:
        raise HTTPException(status_code=404)
    return FileResponse(str(path), media_type="image/png",
                        headers={"Cache-Control": "no-cache"})


# ---------------- คลังรายการพัสดุมาตรฐาน (ItemCatalog) ----------------
def _catalog_upsert(db, name: str, unit: str, price: float) -> None:
    """เก็บรายการพัสดุเข้าคลังอัตโนมัติ (dedupe ตามชื่อ, อัปเดตหน่วย/ราคาล่าสุด)"""
    name = (name or "").strip()
    if not name:
        return
    row = db.query(ItemCatalog).filter(ItemCatalog.name == name).first()
    if row:
        if unit:
            row.unit = unit
        if price:
            row.unit_price = price
    else:
        db.add(ItemCatalog(name=name, unit=unit or "ชิ้น", unit_price=price or 0))


@router.get("/catalog", response_class=HTMLResponse)
def catalog_page(request: Request, db: Session = Depends(get_db), saved: str | None = None):
    rows = db.query(ItemCatalog).order_by(ItemCatalog.category, ItemCatalog.name).all()
    return templates.TemplateResponse("catalog.html", {
        "request": request, "school": get_school(db), "rows": rows, "saved": saved,
    })


@router.post("/catalog/add")
def catalog_add(db: Session = Depends(get_db), name: str = Form(""), unit: str = Form("ชิ้น"),
                unit_price: str = Form("0"), category: str = Form("")):
    nm = (name or "").strip()
    if nm and not db.query(ItemCatalog).filter(ItemCatalog.name == nm).first():
        db.add(ItemCatalog(name=nm, unit=(unit or "ชิ้น").strip(),
                           unit_price=_to_float(unit_price, 0.0), category=(category or "").strip()))
        db.commit()
    return RedirectResponse("/catalog?saved=1", status_code=303)


@router.post("/catalog/{item_id}/update")
def catalog_update(item_id: int, db: Session = Depends(get_db), name: str = Form(""),
                   unit: str = Form("ชิ้น"), unit_price: str = Form("0"), category: str = Form("")):
    row = db.get(ItemCatalog, item_id)
    if row:
        row.name = (name or "").strip() or row.name
        row.unit = (unit or "ชิ้น").strip()
        row.unit_price = _to_float(unit_price, 0.0)
        row.category = (category or "").strip()
        db.commit()
    return RedirectResponse("/catalog?saved=1", status_code=303)


@router.post("/catalog/{item_id}/delete")
def catalog_delete(item_id: int, db: Session = Depends(get_db)):
    row = db.get(ItemCatalog, item_id)
    if row:
        db.delete(row); db.commit()
    return RedirectResponse("/catalog", status_code=303)


# ---------------- ทะเบียนนักเรียนกลาง (Student master) ----------------
_SEX_MAP = {"ช": "M", "ชาย": "M", "m": "M", "M": "M",
            "ญ": "F", "หญิง": "F", "f": "F", "F": "F"}


def _xlsx_download(wb, filename: str) -> Response:
    """ส่งไฟล์ Excel จากหน่วยความจำ (ไม่เขียนดิสก์) - กันปัญหา path/permission บนเซิร์ฟเวอร์"""
    import io as _io
    from urllib.parse import quote
    buf = _io.BytesIO()
    wb.save(buf)
    dispo = f"attachment; filename*=utf-8''{quote(filename)}"
    return Response(content=buf.getvalue(), media_type=_XLSX_MT,
                    headers={"Content-Disposition": dispo})


def serve_generated(path, media_type: str | None = None, *,
                    inline: bool = False, download_name: str | None = None,
                    count: bool = True) -> Response:
    """อ่านไฟล์ที่สร้างไว้เข้าหน่วยความจำแล้วส่งกลับ พร้อม Content-Disposition แบบ RFC 5987
    (filename*=utf-8'') - เลี่ยงปัญหา FileResponse กับชื่อไฟล์ภาษาไทยบนเซิร์ฟเวอร์
    count=True: นับโควตาเอกสาร (ทดลองใช้) - ครบแล้วพาไปหน้าต่ออายุ
    หักโควตาเฉพาะงานที่ยังไม่ได้ซื้อ (งานที่จ่ายเงินแล้วออกเอกสารได้ไม่จำกัด)"""
    if count:
        from app.tenancy import current_school_id, current_module
        from app.accounts import consume_doc_quota
        ok, _info = consume_doc_quota(current_school_id.get(), current_module.get())
        if not ok:
            return RedirectResponse("/trial-limit", status_code=303)
    from urllib.parse import quote
    p = Path(path)
    data = p.read_bytes()
    name = download_name or p.name
    if name.lower().endswith(".docx"):
        from app.services.thai_digits import maybe_thai_digits
        data = maybe_thai_digits(data)
    disp = "inline" if inline else "attachment"
    dispo = f"{disp}; filename*=utf-8''{quote(name)}"
    return Response(content=data, media_type=media_type or "application/octet-stream",
                    headers={"Content-Disposition": dispo})


def _ai_key() -> str:
    """AI key กลาง (หลังบ้าน) ของโรงเรียนที่ล็อกอิน - คืน '' ถ้าไม่ใช่สมาชิก/ไม่ได้ตั้ง key"""
    from app.tenancy import current_school_id
    from app.accounts import ai_key_for
    return ai_key_for(current_school_id.get())


def _norm_sex(s: str) -> str:
    return _SEX_MAP.get((s or "").strip(), "")


# ฟิลด์ข้อมูลส่วนตัวนักเรียน (สมุดพก ปพ.6) : (field, header ในเทมเพลต Excel, label ในฟอร์ม)
# ใช้ร่วมกันทั้งฟอร์มแก้ไข, เทมเพลต/นำเข้า Excel เพื่อไม่ให้หลุดจากกัน
# ข้อมูลนักเรียนที่ระบบ "เก็บ" ได้ - เหลือเฉพาะข้อมูลทางทะเบียนที่ไม่ใช่ข้อมูลอ่อนไหว
# ตั้งใจไม่เก็บ: เลขบัตรประชาชน · ที่อยู่ · เบอร์โทร · ชื่อ/อาชีพบิดามารดา-ผู้ปกครอง ·
# เชื้อชาติ · ศาสนา · หมู่เลือด · โรคประจำตัว · รูปถ่าย
# เหตุผล: เป็นข้อมูลอ่อนไหวตาม PDPA ม.26 และเป็นข้อมูลของผู้เยาว์/บุคคลที่สาม
# ถ้าโรงเรียนต้องใช้ในเอกสาร ให้เขียนลงในไฟล์ Word ที่ดาวน์โหลดไปเอง (ระบบเว้นช่องไว้ให้)
STUDENT_PERSONAL_FIELDS = [
    ("nationality", "สัญชาติ", "สัญชาติ"),
    ("enroll_date", "วันเข้าเรียน (วว/ดด/ปปปป)", "วันเข้าเรียน"),
    ("prev_school", "โรงเรียนเดิม", "โรงเรียนเดิม"),
]


def _student_personal_kwargs(cell_get) -> dict:
    """cell_get(field_key)->str ; คืน kwargs ข้อมูลส่วนตัวสำหรับสร้าง/อัปเดต Student"""
    kw = {}
    for field, *_ in STUDENT_PERSONAL_FIELDS:
        v = (cell_get(field) or "").strip()
        if field == "enroll_date":
            kw["enroll_date"] = parse_be_date(v) if v else None
        else:
            kw[field] = v
    return kw


_LVL_PREFIX_ORDER = {"อ": 0, "ป": 1, "ม": 2}   # อนุบาล -> ประถม -> มัธยม


def _student_sort_key(s):
    """เรียงตามชั้นแบบธรรมชาติ: อ.<ป.<ม. แล้วเลขชั้น แล้วห้อง(เลข) แล้วชื่อ"""
    import re
    lvl = (s.level or "").strip()
    room = (s.room or "").strip()
    m = re.match(r"^\s*([ก-ฮA-Za-z]+)\.?\s*(\d+)?", lvl)
    pfx = _LVL_PREFIX_ORDER.get(m.group(1)[:1], 5) if m else 9
    num = int(m.group(2)) if (m and m.group(2)) else 0
    room_num = int(room) if room.isdigit() else 999
    return (pfx, num, lvl, room_num, room, (s.name or ""))


@router.get("/students", response_class=HTMLResponse)
def students_page(request: Request, db: Session = Depends(get_db)):
    rows = sorted(db.query(Student).all(), key=_student_sort_key)
    grad = sum(1 for s in rows if (s.level or "").strip() == "จบการศึกษา")
    # จัดกลุ่มตาม (ชั้น, ห้อง) + นับจำนวน
    from itertools import groupby
    groups = []
    for (lvl, room), members in groupby(rows, key=lambda s: ((s.level or "").strip(), (s.room or "").strip())):
        members = list(members)
        groups.append({"level": lvl, "room": room, "count": len(members), "students": members})
    return templates.TemplateResponse("students.html", {
        "request": request, "school": get_school(db), "rows": rows, "groups": groups,
        "graduated": grad, "today_input": be_date_input(datetime.now()),
        "no_level": sum(1 for x in rows if not (x.level or "").strip()),
        "moved_out": sum(1 for x in rows if (x.level or "").strip() == "ย้ายออก"),
    })


@router.post("/students")
def student_add(db: Session = Depends(get_db), name: str = Form(""), sex: str = Form(""),
                birthdate: str = Form(""), level: str = Form(""), room: str = Form(""),
                student_no: str = Form("")):
    nm = (name or "").strip()
    if nm:
        db.add(Student(name=nm, sex=_norm_sex(sex), birthdate=parse_be_date(birthdate),
                       level=(level or "").strip(), room=(room or "").strip(),
                       student_no=(student_no or "").strip()))
        db.commit()
    return RedirectResponse("/students", status_code=303)


@router.get("/students/{sid:int}", response_class=HTMLResponse)
def student_detail(sid: int, request: Request, db: Session = Depends(get_db)):
    """หน้าแก้ไขข้อมูลนักเรียนรายคน (ข้อมูลพื้นฐาน + ข้อมูลส่วนตัวสำหรับสมุดพก ปพ.6)"""
    s = db.get(Student, sid)
    if not s:
        return RedirectResponse("/students", status_code=303)
    return templates.TemplateResponse("student_detail.html", {
        "request": request, "school": get_school(db), "s": s,
        "personal_fields": STUDENT_PERSONAL_FIELDS,
        "birth_input": be_date_input(s.birthdate) if s.birthdate else "",
        "enroll_input": be_date_input(s.enroll_date) if s.enroll_date else "",
    })


@router.post("/students/{sid}/update")
async def student_master_update(sid: int, request: Request, db: Session = Depends(get_db)):
    """อัปเดตนักเรียน - รับได้ทั้งจากตาราง inline (6 ช่องหลัก) และหน้ารายคน (ครบทุกช่อง)
    อ่านฟอร์มดิบเพื่อรองรับจำนวนช่องที่ต่างกัน; เติมเฉพาะช่องที่ส่งมา"""
    form = await request.form()
    s = db.get(Student, sid)
    if s:
        def has(k):
            return k in form

        def val(k):
            return (form.get(k) or "").strip()

        if has("name"):
            s.name = val("name") or s.name
        if has("sex"):
            s.sex = _norm_sex(val("sex"))
        if has("birthdate"):
            s.birthdate = parse_be_date(val("birthdate"))
        if has("level"):
            s.level = val("level")
        if has("room"):
            s.room = val("room")
        if has("student_no"):
            s.student_no = val("student_no")
        # ข้อมูลส่วนตัว (มีเฉพาะหน้ารายคน)
        for field, *_ in STUDENT_PERSONAL_FIELDS:
            if not has(field):
                continue
            if field == "enroll_date":
                s.enroll_date = parse_be_date(val(field)) if val(field) else None
            else:
                setattr(s, field, val(field))
        db.commit()
    if request.headers.get("x-requested-with") == "fetch":
        return JSONResponse({"ok": bool(s)})
    if form.get("_from") == "detail":
        return RedirectResponse(f"/students/{sid}?saved=1", status_code=303)
    return RedirectResponse("/students?saved=1", status_code=303)


@router.post("/students/{sid}/delete")
def student_master_delete(sid: int, db: Session = Depends(get_db)):
    s = db.get(Student, sid)
    if s:
        db.delete(s); db.commit()
    return RedirectResponse("/students", status_code=303)


@router.post("/students/bulk-delete")
def students_bulk_delete(ids: str = Form(""), confirmed: str = Form(""), db: Session = Depends(get_db)):
    from app.models import Arrival, AcadStudent, LunchStudent, FieldTripStudent
    try:
        selected = {int(value) for value in ids.split(',') if value.strip()}
    except ValueError:
        selected = set()
    if confirmed != 'yes' or not selected or any(value <= 0 for value in selected):
        return RedirectResponse('/students?delete_error=1', status_code=303)
    rows = db.query(Student).filter(Student.id.in_(selected)).all()
    if len(rows) != len(selected):
        return RedirectResponse('/students?delete_error=1', status_code=303)
    # Keep copied academic/trip/lunch records; detach their central-roster links.
    for model in (AcadStudent, LunchStudent, FieldTripStudent):
        db.query(model).filter(model.student_id.in_(selected)).update(
            {model.student_id: None}, synchronize_session=False)
    db.query(Arrival).filter(Arrival.student_id.in_(selected)).delete(synchronize_session=False)
    for student in rows:
        db.delete(student)  # Includes measurements owned by the central roster.
    db.commit()
    return RedirectResponse(f'/students?deleted={len(rows)}', status_code=303)


@router.get("/students/growth", response_class=HTMLResponse)
def students_growth(request: Request, db: Session = Depends(get_db), year: str = ""):
    """หน้ากรอกน้ำหนัก/ส่วนสูง (ภาวะโภชนาการ) ในทะเบียนนักเรียนกลาง - ใช้ร่วมกับสมุดพก ปพ.6"""
    from app.services import growth
    yr = _to_int(year, 0) or growth.current_academic_year()
    ctx = growth.build_ctx(db, yr)
    ctx.update({"request": request, "school": get_school(db), "slots": growth.SLOTS,
                "years": growth.available_years(db), "today_be": be_date_input(datetime.now()),
                "page_title": "น้ำหนัก/ส่วนสูง (ภาวะโภชนาการ)", "page_url": "/students/growth",
                "report_url": None})
    return templates.TemplateResponse("growth.html", ctx)


@router.post("/students/{sid:int}/measure")
def student_measure(sid: int, request: Request, db: Session = Depends(get_db),
                    year: str = Form(""), term: str = Form("1"), times: str = Form("1"),
                    weight: str = Form(""), height: str = Form(""), date: str = Form("")):
    """บันทึกการชั่งน้ำหนัก/ส่วนสูง 1 ครั้ง ลงทะเบียนกลาง (ใช้ทั้งหน้าทะเบียนและหน้าอาหารกลางวัน)"""
    from app.services import growth

    def _f(v):
        try:
            return float(str(v).replace(",", "").strip() or 0)
        except ValueError:
            return 0.0

    if db.get(Student, sid):
        yr = _to_int(year, 0) or growth.current_academic_year()
        growth.set_measure(db, sid, yr, _to_int(term, 1), _f(weight), _f(height),
                           parse_be_date(date), times=_to_int(times, 1))
    back = request.headers.get("referer") or "/students/growth"
    return RedirectResponse(back, status_code=303)


def _process_logo(data: bytes):
    """ย่อโลโก้โรงเรียน (ด้านยาวสุด 600px) · เก็บ PNG ถ้ามีพื้นโปร่งใส ไม่งั้น JPEG
    คืน (bytes, ext) หรือ None ถ้าไม่ใช่รูป"""
    import io as _io
    from PIL import Image, ImageOps
    try:
        img = ImageOps.exif_transpose(Image.open(_io.BytesIO(data)))
    except Exception:
        return None
    has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
    m = 600
    if max(img.width, img.height) > m:
        scale = m / max(img.width, img.height)
        img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    buf = _io.BytesIO()
    if has_alpha:
        img.convert("RGBA").save(buf, "PNG", optimize=True)
        return buf.getvalue(), "png"
    img.convert("RGB").save(buf, "JPEG", quality=85, optimize=True)
    return buf.getvalue(), "jpg"


@router.post("/settings/logo")
async def school_logo_upload(db: Session = Depends(get_db), file: UploadFile = File(...)):
    """อัปโหลดโลโก้/ตราโรงเรียน (ใช้บนหัว ปพ.5 / ปพ.6)"""
    school = get_school(db)
    data = await file.read()
    out = _process_logo(data)
    if out:
        school.logo, school.logo_ext = out
        db.commit()
        return RedirectResponse("/settings?saved=1#logo", status_code=303)
    return RedirectResponse("/settings?logo_err=1#logo", status_code=303)


@router.post("/settings/logo/delete")
def school_logo_delete(db: Session = Depends(get_db)):
    school = get_school(db)
    if school.logo:
        school.logo = None
        school.logo_ext = ""
        db.commit()
    return RedirectResponse("/settings?saved=1#logo", status_code=303)


@router.get("/settings/logo")
def school_logo(db: Session = Depends(get_db)):
    """ส่งโลโก้โรงเรียน (คืน 404 ถ้ายังไม่มี)"""
    from fastapi.responses import Response
    school = get_school(db)
    if not school or not school.logo:
        return Response(status_code=404)
    mime = "image/png" if (school.logo_ext == "png") else "image/jpeg"
    return Response(content=school.logo, media_type=mime,
                    headers={"Cache-Control": "no-cache"})


# ลำดับชั้นเรียนสำหรับเลื่อนชั้นขึ้นปีใหม่
_LEVEL_LADDER = SCHOOL_LEVELS          # ใช้ลิสต์ร่วมจาก thai_utils (แหล่งความจริงเดียว)
_GRADUATED = GRADUATED


MOVED_OUT = "ย้ายออก"


def _next_level(level: str) -> str:
    idx = {lv: i for i, lv in enumerate(_LEVEL_LADDER)}
    i = idx.get((level or "").strip())
    if i is None:
        return ""
    return _GRADUATED if i >= len(_LEVEL_LADDER) - 1 else _LEVEL_LADDER[i + 1]


def _promote_groups(db):
    """กลุ่มชั้น/ห้องที่เลื่อนชั้นได้ (ข้ามจบการศึกษา/ย้ายออก/ไม่ระบุชั้น) + ชั้นปลายทางที่แนะนำ"""
    from itertools import groupby
    rows = [x for x in sorted(db.query(Student).all(), key=_student_sort_key)
            if (x.level or "").strip() in _LEVEL_LADDER]
    out = []
    for (lvl, room), members in groupby(rows, key=lambda x: ((x.level or "").strip(), (x.room or "").strip())):
        out.append({"level": lvl, "room": room, "target": _next_level(lvl), "students": list(members)})
    return out


@router.get("/students/promote", response_class=HTMLResponse)
def students_promote_page(request: Request, db: Session = Depends(get_db)):
    """ขึ้นปีการศึกษาใหม่ 3 ขั้น: เลือกปี > ตรวจชั้นปลายทาง (ซ้ำชั้น/ย้ายออกรายคน) > ยืนยัน"""
    from app.routers.academic import _acad_year
    yr = _acad_year(db)
    return templates.TemplateResponse("students_promote.html", {
        "request": request, "school": get_school(db), "groups": _promote_groups(db),
        "year_from": yr, "year_to": yr + 1, "targets": _LEVEL_LADDER[1:] + [_GRADUATED],
    })


@router.post("/students/promote")
async def students_promote(request: Request, db: Session = Depends(get_db)):
    """เลื่อนชั้น: ชั้นปลายทางรายกลุ่ม (t_<ชั้น>|<ห้อง>) + รายคน x_<id> = keep (ซ้ำชั้น) / out (ย้ายออก)
    ไม่ส่งอะไรมาเลย = เลื่อนทุกคนขึ้น 1 ระดับตามเดิม"""
    form = await request.form()
    valid = set(_LEVEL_LADDER) | {_GRADUATED}
    n = kept = out = 0
    for g in _promote_groups(db):
        tgt = (form.get(f"t_{g['level']}|{g['room']}") or g["target"]).strip()
        if tgt not in valid:
            tgt = g["target"]
        for st in g["students"]:
            act = form.get(f"x_{st.id}") or ""
            if act == "keep":
                kept += 1
            elif act == "out":
                st.level = MOVED_OUT
                out += 1
            else:
                st.level = tgt
                n += 1
    db.commit()
    return RedirectResponse(f"/students?promoted={n}&kept={kept}&out={out}", status_code=303)


@router.post("/students/remove-graduated")
def students_remove_graduated(db: Session = Depends(get_db)):
    """ลบนักเรียนที่จบการศึกษาแล้ว"""
    rows = db.query(Student).filter(Student.level == _GRADUATED).all()
    n = len(rows)
    for s in rows:
        db.delete(s)
    db.commit()
    return RedirectResponse(f"/students?removed={n}", status_code=303)


@router.post("/students/bulk-set")
def students_bulk_set(db: Session = Depends(get_db), ids: str = Form(""),
                      level: str = Form(""), room: str = Form("")):
    """ตั้งชั้น/ห้องให้นักเรียนหลายคนที่ติ๊กเลือกไว้ (เว้นช่องไหนว่าง = ไม่แก้ช่องนั้น)"""
    idl = [_to_int(x, 0) for x in (ids or "").split(",") if x.strip()]
    lv, rm = (level or "").strip(), (room or "").strip()
    n = 0
    if idl and (lv or rm):
        for s in db.query(Student).filter(Student.id.in_(idl)).all():
            if lv:
                s.level = lv
            if rm:
                s.room = rm
            n += 1
        db.commit()
    return RedirectResponse(f"/students?bulkset={n}", status_code=303)


@router.post("/students/bulk")
def students_master_bulk(db: Session = Depends(get_db), bulk: str = Form("")):
    """เพิ่มนักเรียนทีละหลายคน: 1 บรรทัด = ชื่อ, เพศ(ช/ญ), วันเกิด, ชั้น, ห้อง, เลขประจำตัว"""
    import re as _re
    n = 0
    for line in (bulk or "").splitlines():
        parts = [p.strip() for p in _re.split(r"[,\t]", line.strip())]
        if not parts or not parts[0]:
            continue
        db.add(Student(
            name=parts[0], sex=_norm_sex(parts[1] if len(parts) > 1 else ""),
            birthdate=parse_be_date(parts[2]) if len(parts) > 2 else None,
            level=parts[3] if len(parts) > 3 else "",
            room=parts[4] if len(parts) > 4 else "",
            student_no=parts[5] if len(parts) > 5 else ""))
        n += 1
    db.commit()
    return RedirectResponse(f"/students?added={n}", status_code=303)


@router.get("/students/template.xlsx")
def students_template():
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    wb = Workbook(); ws = wb.active; ws.title = "นักเรียน"
    headers = (["ชื่อ-นามสกุล", "เพศ (ช/ญ)", "วันเกิด (วว/ดด/ปปปป)", "ระดับชั้น", "ห้อง", "เลขประจำตัว"]
               + [hdr for _, hdr, _ in STUDENT_PERSONAL_FIELDS])
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        ws.cell(1, c).font = Font(name="TH Sarabun New", bold=True, size=14)
        ws.column_dimensions[get_column_letter(c)].width = 22
    ws.append(["เด็กชายสมชาย ใจดี", "ช", "15/05/2562", "ป.1", "1", "10001"])
    return _xlsx_download(wb, "แบบฟอร์มนำเข้านักเรียน.xlsx")


# จับคู่หัวคอลัมน์ -> ฟิลด์ เรียง "เจาะจงก่อนกว้าง" กันหัวคอลัมน์ชนกัน
# (เช่น "ชื่อบิดา" ต้องไม่ไปเป็น name, "โรคประจำตัว"/"เลขประจำตัวประชาชน" ต้องไม่ไปเป็น student_no)
_STUDENT_HEADER_MATCH = [
    # อาชีพ/ผู้ปกครอง ต้องมาก่อนชื่อบิดา/มารดา/ผู้ปกครอง (กัน "อาชีพบิดา" ไปชน "บิดา")
    ("father_job", ["อาชีพบิดา"]),
    ("mother_job", ["อาชีพมารดา"]),
    ("guardian_relation", ["ความสัมพันธ์"]),
    ("guardian_job", ["อาชีพผู้ปกครอง"]),
    ("guardian_name", ["ชื่อผู้ปกครอง", "ผู้ปกครอง"]),
    ("father_name", ["ชื่อบิดา", "บิดา"]),
    ("mother_name", ["ชื่อมารดา", "มารดา"]),
    ("congenital_disease", ["โรคประจำตัว", "โรค"]),
    ("blood_group", ["หมู่เลือด"]),
    ("id_card", ["ประชาชน", "บัตร"]),
    ("prev_school", ["โรงเรียนเดิม"]),
    ("enroll_date", ["เข้าเรียน"]),
    ("addr_no", ["บ้านเลขที่"]),
    ("addr_moo", ["หมู่"]),
    ("addr_soi", ["ซอย"]),
    ("addr_road", ["ถนน"]),
    ("addr_tambon", ["ตำบล"]),
    ("addr_amphoe", ["อำเภอ"]),
    ("addr_province", ["จังหวัด"]),
    ("addr_zip", ["ไปรษณีย์"]),
    ("phone", ["โทรศัพท์", "โทร"]),
    ("race", ["เชื้อชาติ"]),
    ("nationality", ["สัญชาติ"]),
    ("religion", ["ศาสนา"]),
    ("student_no", ["ประจำตัว"]),
    ("sex", ["เพศ"]),
    ("birthdate", ["วันเกิด", "เกิด"]),
    ("level", ["ระดับชั้น", "ชั้น"]),
    ("room", ["ห้อง"]),
    ("name", ["ชื่อ"]),
]


def _student_col_map(header_row) -> dict:
    """จับคู่หัวคอลัมน์ -> ฟิลด์ (นำเข้าไฟล์แม่แบบได้ทุกยุค ไม่ยึดตำแหน่งตายตัว)
    เทียบทีละเซลล์ตามลำดับเจาะจงก่อนกว้าง 1 เซลล์ = 1 ฟิลด์
    คืน {} ถ้าไม่พบหัวคอลัมน์ "ชื่อ" -> ผู้เรียกใช้ลำดับตายตัวแทน"""
    m = {}
    for i, h in enumerate(header_row or ()):
        s = str(h or "").strip()
        if not s:
            continue
        for field, aliases in _STUDENT_HEADER_MATCH:
            if field in m:
                continue
            if any(a in s for a in aliases):
                m[field] = i
                break
    return m if "name" in m else {}


_IMPORT_FIELDS = ["name", "sex", "birthdate", "level", "room", "student_no"] + [f for f, *_ in STUDENT_PERSONAL_FIELDS]


def _student_import_check(rows, db):
    """ตรวจแถวนำเข้า: ใส่ status (ready/dup/bad) + msg + match_id (นักเรียนเดิมที่ซ้ำ)"""
    olds = db.query(Student).all()
    by_no = {(x.student_no or "").strip(): x.id for x in olds if (x.student_no or "").strip()}
    by_name = {}
    for x in olds:
        by_name.setdefault((x.name or "").strip(), x.id)
    seen = set()
    for r in rows:
        name = (r.get("name") or "").strip()
        no = (r.get("student_no") or "").strip()
        bad = []
        if not name:
            bad.append("ไม่มีชื่อ")
        sx = (r.get("sex") or "").strip()
        if sx and sx not in _SEX_MAP:
            bad.append("เพศต้องเป็น ช หรือ ญ")
        for k, lbl in (("birthdate", "วันเกิด"), ("enroll_date", "วันเข้าเรียน")):
            v = (r.get(k) or "").strip()
            if v and not parse_be_date(v):
                bad.append(lbl + "อ่านไม่ได้ (วว/ดด/ปปปป)")
        lv = (r.get("level") or "").strip()
        if lv and lv not in SCHOOL_LEVELS and lv not in (GRADUATED, "ย้ายออก"):
            bad.append("ไม่รู้จักชั้น " + lv)
        key = no or name
        if key and key in seen:
            bad.append("ซ้ำกับแถวก่อนหน้าในไฟล์")
        seen.add(key)
        r["match_id"] = by_no.get(no) if no else by_name.get(name)
        if bad:
            r["status"], r["msg"] = "bad", " ".join(bad)
        elif r["match_id"]:
            r["status"], r["msg"] = "dup", ("เลขประจำตัวซ้ำกับนักเรียนเดิม" if no and no in by_no else "ชื่อซ้ำกับนักเรียนเดิม")
        else:
            r["status"], r["msg"] = "ready", ""
    return rows


@router.post("/students/import", response_class=HTMLResponse)
async def students_import(request: Request, db: Session = Depends(get_db), file: UploadFile = File(...)):
    """ขั้นตรวจก่อนนำเข้า: อ่านไฟล์ แสดงพร้อม/ซ้ำ/ผิด ให้แก้ในหน้าเว็บ ยังไม่บันทึก"""
    import io as _io
    import json
    from openpyxl import load_workbook
    data = await file.read()
    rows = []
    try:
        ws = load_workbook(_io.BytesIO(data), data_only=True).active
        header = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), None)
        cm = _student_col_map(header)
        if not cm:   # ไม่มีหัวคอลัมน์ที่รู้จัก -> ลำดับแบบเดิม (ชื่อ เพศ เกิด ชั้น เลขประจำตัว ห้อง)
            cm = {"name": 0, "sex": 1, "birthdate": 2, "level": 3, "student_no": 4, "room": 5}

        def _cell(row, key):
            i = cm.get(key)
            v = row[i] if (i is not None and len(row) > i) else None
            if v is None:
                return ""
            if hasattr(v, "strftime"):
                return be_date_input(v)
            if isinstance(v, float) and v.is_integer():
                v = int(v)
            return str(v).strip()

        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row or not any(c not in (None, "") for c in row):
                continue
            rows.append({k: _cell(row, k) for k in _IMPORT_FIELDS})
    except Exception:
        return RedirectResponse("/students?err=read", status_code=303)
    _student_import_check(rows, db)
    olds = db.query(Student).all()
    return templates.TemplateResponse("students_import.html", {
        "request": request, "rows": rows, "filename": file.filename or "",
        "levels": SCHOOL_LEVELS, "fields": _IMPORT_FIELDS,
        "known": json.dumps({"no": {(x.student_no or "").strip(): x.id for x in olds if (x.student_no or "").strip()},
                             "name": {(x.name or "").strip(): x.id for x in olds}}, ensure_ascii=False),
    })


@router.post("/students/import/confirm")
def students_import_confirm(db: Session = Depends(get_db), payload: str = Form("[]"), dup_mode: str = Form("skip")):
    """บันทึกจริง: ตรวจซ้ำอีกรอบฝั่งเซิร์ฟเวอร์ แถวผิดข้าม แถวซ้ำข้ามหรืออัปเดตตามที่เลือก"""
    import json
    try:
        rows = [r for r in json.loads(payload or "[]") if isinstance(r, dict)]
    except Exception:
        rows = []
    rows = [{k: str(r.get(k) or "").strip() for k in _IMPORT_FIELDS} | {"dup": r.get("dup", "")} for r in rows]
    _student_import_check(rows, db)
    added = updated = skipped = 0
    for r in rows:
        if r["status"] == "bad":
            skipped += 1
            continue
        kw = dict(name=r["name"], sex=_norm_sex(r["sex"]),
                  birthdate=parse_be_date(r["birthdate"]) if r["birthdate"] else None,
                  level=r["level"], room=r["room"], student_no=r["student_no"],
                  **_student_personal_kwargs(lambda k: r.get(k, "")))
        if r["status"] == "dup":
            mode = r.get("dup") or dup_mode
            st = db.get(Student, r["match_id"]) if mode == "update" else None
            if not st:
                skipped += 1
                continue
            for k, v in kw.items():
                if v not in ("", None):        # อัปเดตเฉพาะช่องที่ไฟล์มีค่า ไม่ล้างของเดิม
                    setattr(st, k, v)
            updated += 1
        else:
            db.add(Student(**kw))
            added += 1
    db.commit()
    return RedirectResponse(f"/students?added={added}&updated={updated}&skipped={skipped}", status_code=303)


# ---------------- แผนการจัดซื้อจัดจ้างประจำปี ----------------
@router.get("/procurement/plan", response_class=HTMLResponse)
def proc_plan_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    fy = year or current_fiscal_year()
    rows = (db.query(ProcurementPlan).filter_by(fiscal_year=fy)
            .order_by(ProcurementPlan.seq, ProcurementPlan.id).all())
    years = sorted({r[0] for r in db.query(ProcurementPlan.fiscal_year).distinct()} |
                   set(range(fy - 2, fy + 2)), reverse=True)
    return templates.TemplateResponse("proc_plan.html", {
        "request": request, "school": get_school(db), "rows": rows, "fiscal_year": fy,
        "years": years, "total": sum(float(r.budget or 0) for r in rows),
        "today_input": be_date_input(datetime.now()),
    })


@router.post("/procurement/plan/add")
def proc_plan_add(db: Session = Depends(get_db), fiscal_year: str = Form(""), name: str = Form(""),
                  budget: str = Form("0"), method: str = Form("เฉพาะเจาะจง"),
                  expected_period: str = Form(""), source: str = Form("เงินอุดหนุน")):
    fy = _to_int(fiscal_year, current_fiscal_year())
    nm = (name or "").strip()
    if nm:
        seq = (db.query(ProcurementPlan).filter_by(fiscal_year=fy).count()) + 1
        db.add(ProcurementPlan(fiscal_year=fy, seq=seq, name=nm, budget=_to_float(budget, 0.0),
                               method=(method or "").strip(), expected_period=(expected_period or "").strip(),
                               source=(source or "").strip()))
        db.commit()
    return RedirectResponse(f"/procurement/plan?year={fy}", status_code=303)


@router.post("/procurement/plan/{pid}/update")
def proc_plan_update(pid: int, request: Request, db: Session = Depends(get_db), name: str = Form(""),
                     budget: str = Form("0"), method: str = Form(""),
                     expected_period: str = Form(""), source: str = Form("")):
    p = db.get(ProcurementPlan, pid)
    fy = p.fiscal_year if p else current_fiscal_year()
    if p:
        p.name = (name or "").strip() or p.name
        p.budget = _to_float(budget, 0.0)
        p.method = (method or "").strip()
        p.expected_period = (expected_period or "").strip()
        if source:
            p.source = source.strip()
        db.commit()
    if request.headers.get("x-requested-with") == "fetch":
        return JSONResponse({"ok": bool(p)})
    return RedirectResponse(f"/procurement/plan?year={fy}&saved=1", status_code=303)


@router.post("/procurement/plan/{pid}/delete")
def proc_plan_delete(pid: int, db: Session = Depends(get_db)):
    p = db.get(ProcurementPlan, pid)
    fy = p.fiscal_year if p else current_fiscal_year()
    if p:
        db.delete(p); db.commit()
    return RedirectResponse(f"/procurement/plan?year={fy}", status_code=303)


@router.post("/procurement/plan/pull-projects")
def proc_plan_pull(db: Session = Depends(get_db), fiscal_year: str = Form("")):
    """ดึงรายการจากโครงการ/แผนงบ (ปีเดียวกัน) มาเป็นแผนจัดซื้อ (ข้ามชื่อที่มีแล้ว)"""
    fy = _to_int(fiscal_year, current_fiscal_year())
    have = {(p.name or "").strip() for p in db.query(ProcurementPlan).filter_by(fiscal_year=fy).all()}
    projs = db.query(Project).filter(Project.plan_year == fy).order_by(Project.name).all()
    seq = len(have)
    for pj in projs:
        nm = (pj.name or "").strip()
        if not nm or nm in have:
            continue
        seq += 1
        db.add(ProcurementPlan(fiscal_year=fy, seq=seq, name=nm, budget=pj.budget or 0.0,
                               project_id=pj.id, source="เงินอุดหนุน"))
        have.add(nm)
    db.commit()
    return RedirectResponse(f"/procurement/plan?year={fy}", status_code=303)


@router.get("/procurement/plan/announce.docx")
def proc_plan_announce(db: Session = Depends(get_db), year: int | None = None, date: str = ""):
    from app.services.proc_plan_doc import render_plan_announcement
    fy = year or current_fiscal_year()
    rows = (db.query(ProcurementPlan).filter_by(fiscal_year=fy)
            .order_by(ProcurementPlan.seq, ProcurementPlan.id).all())
    path = render_plan_announcement(get_school(db), fy, rows, parse_be_date(date))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# ---------------- ทะเบียนคุมสัญญา + แจ้งเตือนครบกำหนด ----------------
from app.services.contract_registry import TYPES as CONTRACT_TYPES, STATUSES as CONTRACT_STATUS

def _contract_alert(c,today):
    from app.services.contract_registry import alert
    return alert(c,today)


@router.get("/procurement/contracts", response_class=HTMLResponse)
def contracts_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    from app.services import contract_registry as cr
    fy=year or current_fiscal_year()
    rows=db.query(Contract).filter_by(fiscal_year=fy).order_by(Contract.end_date.is_(None),Contract.end_date).all()
    items=[dict(c=c,**{k:v for k,v in cr.serialize(c).items() if k not in ('id','fiscal_year')},href=cr.source_link(c)) for c in rows]
    def priority(it):
        rank=0 if it['level']=='overdue' else 1 if it['level']=='soon' else 2 if it['missing_due'] else 3 if it['status']=='ระหว่างดำเนินการ' else 4
        return rank,it['c'].end_date or datetime.max,it['c'].id
    items.sort(key=priority)
    kind=request.query_params.get('import','')
    reviews={k:cr.preview(db,fy,k) for k in ('procurement','lunch')}
    return templates.TemplateResponse('contracts.html',dict(request=request,school=get_school(db),items=items,
        fiscal_year=fy,years=sorted({r[0] for r in db.query(Contract.fiscal_year).distinct()}|set(range(fy-2,fy+2)),reverse=True),
        types=cr.TYPES,statuses=cr.STATUSES,vendors=db.query(Vendor).order_by(Vendor.name).all(),
        preview=reviews.get(kind),import_counts={k:v['selectable'] for k,v in reviews.items()},
        added=_to_int(request.query_params.get('added'),0),updated=_to_int(request.query_params.get('updated'),0)))


@router.post("/procurement/contracts/add")
async def contract_add(request: Request,db: Session = Depends(get_db)):
    from app.services import contract_registry as cr
    form=await request.form()
    try:
        fy=int(form.get('fiscal_year') or current_fiscal_year())
        if not 2500<=fy<=2800:raise ValueError('ปีงบประมาณไม่ถูกต้อง')
        data=cr.validate(form)
        from app.services.subsidy import lock
        lock(db)
        if data['contract_no'] and data['party'] and db.query(Contract).filter_by(fiscal_year=fy,
                contract_no=data['contract_no'],party=data['party']).first():
            raise cr.InvalidContract({'contract_no':'มีเลขที่และคู่สัญญานี้ในปีงบนี้แล้ว กรุณาตรวจรายการเดิม'})
        c=Contract(fiscal_year=fy,**data);db.add(c);db.commit()
    except cr.InvalidContract as e:
        db.rollback();return JSONResponse(dict(ok=False,detail=str(e),errors=e.errors),status_code=422)
    except ValueError as e:
        db.rollback();return JSONResponse(dict(ok=False,detail=str(e)),status_code=422)
    return RedirectResponse(f'/procurement/contracts?year={fy}&added=1',303)


@router.post("/procurement/contracts/{cid}/update")
async def contract_update(cid:int,request:Request,db:Session=Depends(get_db)):
    from app.services import contract_registry as cr
    c=db.get(Contract,cid)
    if not c:return JSONResponse(dict(ok=False,detail='ไม่พบสัญญานี้ อาจถูกลบไปแล้ว กรุณาเปิดหน้าใหม่'),status_code=404)
    form=await request.form()
    try:
        data=cr.validate(form,c)
        for k,v in data.items():setattr(c,k,v)
        db.commit()
    except cr.InvalidContract as e:
        db.rollback();return JSONResponse(dict(ok=False,detail=str(e),errors=e.errors),status_code=422)
    if request.headers.get('X-Requested-With')=='fetch':return JSONResponse(dict(ok=True,contract=cr.serialize(c)))
    return RedirectResponse(f'/procurement/contracts?year={c.fiscal_year}&saved=1',303)


@router.post("/procurement/contracts/{cid}/delete")
def contract_delete(cid:int,db:Session=Depends(get_db)):
    c=db.get(Contract,cid);fy=c.fiscal_year if c else current_fiscal_year()
    if c:db.delete(c);db.commit()
    return RedirectResponse(f'/procurement/contracts?year={fy}',303)


async def _contracts_import(request,db,kind):
    from app.services import contract_registry as cr
    form=await request.form()
    fy=_to_int(form.get('fiscal_year'),current_fiscal_year())
    if not form.get('token'):return RedirectResponse(f'/procurement/contracts?year={fy}&import={kind}#contract-import',303)
    try:
        added,updated=cr.apply(db,fy,kind,form.getlist('selected'),form.get('token'));db.commit()
    except ValueError as e:
        db.rollback();return JSONResponse(dict(ok=False,detail=str(e)),status_code=409)
    return RedirectResponse(f'/procurement/contracts?year={fy}&added={added}&updated={updated}',303)


@router.post("/procurement/contracts/pull-procurement")
async def contracts_pull_procurement(request:Request,db:Session=Depends(get_db)):
    return await _contracts_import(request,db,'procurement')


@router.post("/procurement/contracts/pull-lunch")
async def contracts_pull_lunch(request:Request,db:Session=Depends(get_db)):
    return await _contracts_import(request,db,'lunch')


@router.get("/procurement/contracts/export.xlsx")
def contracts_export(db: Session = Depends(get_db), year: int | None = None):
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
    fy = year or current_fiscal_year()
    today = datetime.now().date()
    rows = (db.query(Contract).filter_by(fiscal_year=fy)
            .order_by(Contract.end_date.is_(None), Contract.end_date).all())
    wb = Workbook(); ws = wb.active; ws.title = f"ทะเบียนคุมสัญญา {fy}"[:31]
    ws.append([f"ทะเบียนคุมสัญญา/ใบสั่งซื้อสั่งจ้าง ประจำปีงบประมาณ {fy}"])
    ws.append([])
    headers = ["ลำดับ", "เลขที่สัญญา/ใบสั่ง", "ประเภท", "คู่สัญญา", "เรื่อง/งาน", "วงเงิน (บาท)",
               "วันทำสัญญา", "ครบกำหนด", "สถานะ", "คงเหลือ (วัน)"]
    ws.append(headers)
    thin = Side(style="thin"); border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for c in range(1, len(headers) + 1):
        cell = ws.cell(3, c); cell.font = Font(name="TH Sarabun New", bold=True, size=14)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border; cell.fill = PatternFill("solid", fgColor="D9E1F2")
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
    ws.cell(1, 1).font = Font(name="TH Sarabun New", bold=True, size=16)
    ws.cell(1, 1).alignment = Alignment(horizontal="center")
    for i, c in enumerate(rows, start=1):
        dl, lvl = _contract_alert(c, today)
        left = ("เกินกำหนด %d วัน" % abs(dl)) if lvl == "overdue" else (str(dl) if dl is not None else "-")
        ws.append([i, c.contract_no or "-", c.ctype, c.party or "-", c.subject or "-", c.amount or 0,
                   thai_date(c.sign_date) if c.sign_date else "-",
                   thai_date(c.end_date) if c.end_date else "-", c.status, left])
    widths = [7, 16, 12, 22, 30, 14, 16, 16, 16, 14]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = w
    for row in ws.iter_rows(min_row=4):
        for cell in row:
            cell.font = Font(name="TH Sarabun New", size=13); cell.border = border
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        row[5].number_format = "#,##0.00"
    return _xlsx_download(wb, f"ทะเบียนคุมสัญญา_ปีงบ{fy}.xlsx")


# ---------------- ผู้ขาย ----------------
@router.get("/vendors", response_class=HTMLResponse)
def vendors_page(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse("vendors.html", {
        "request": request, "vendors": db.query(Vendor).order_by(Vendor.name).all(),
    })


@router.get("/vendors/template.xlsx")
def vendors_template():
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook(); ws = wb.active; ws.title = "ผู้ขาย"
    headers = ["ชื่อร้าน/บริษัท", "ชื่อเจ้าของ/ผู้ลงนาม", "เลขประจำตัวผู้เสียภาษี",
               "ที่อยู่", "เบอร์โทร", "เลขบัญชีธนาคาร"]
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        ws.cell(1, c).font = Font(name="TH Sarabun New", bold=True, size=14)
        ws.column_dimensions[chr(64 + c)].width = 24
    ws.append(["หจก. ตัวอย่างการค้า", "นายสมชาย ใจดี", "0123456789012", "123 ต.ในเมือง", "0812345678", ""])
    return _xlsx_download(wb, "แบบฟอร์มนำเข้าผู้ขาย.xlsx")


@router.post("/vendors/import")
async def vendors_import(db: Session = Depends(get_db), file: UploadFile = File(...)):
    import io as _io
    from openpyxl import load_workbook
    data = await file.read()
    existing = {v.name for v in db.query(Vendor).all()}
    n = 0
    try:
        ws = load_workbook(_io.BytesIO(data), data_only=True).active
        for row in ws.iter_rows(min_row=2, values_only=True):
            nm = (str(row[0]).strip() if row and row[0] else "")
            if not nm or nm in existing:
                continue
            db.add(Vendor(name=nm,
                          owner_name=str(row[1]).strip() if len(row) > 1 and row[1] else "",
                          tax_id=str(row[2]).strip() if len(row) > 2 and row[2] else "",
                          address=str(row[3]).strip() if len(row) > 3 and row[3] else "",
                          phone=str(row[4]).strip() if len(row) > 4 and row[4] else "",
                          bank_account=str(row[5]).strip() if len(row) > 5 and row[5] else ""))
            existing.add(nm); n += 1
        db.commit()
    except Exception:
        return RedirectResponse("/vendors?err=read", status_code=303)
    return RedirectResponse(f"/vendors?added={n}", status_code=303)


@router.post("/vendors")
def vendor_add(db: Session = Depends(get_db), name: str = Form(...), tax_id: str = Form(""),
               address: str = Form(""), phone: str = Form(""), bank_account: str = Form(""),
               owner_name: str = Form("")):
    db.add(Vendor(name=name, tax_id=tax_id, address=address, phone=phone,
                  bank_account=bank_account, owner_name=owner_name))
    db.commit()
    return RedirectResponse("/vendors", status_code=303)


@router.post("/vendors/quick-add")
def vendor_quick_add(db: Session = Depends(get_db), name: str = Form(...), tax_id: str = Form(""),
                     address: str = Form(""), phone: str = Form(""), bank_account: str = Form(""),
                     owner_name: str = Form("")):
    """เพิ่มผู้ขายแบบ AJAX (จาก modal หน้าสร้างเรื่อง) คืน JSON ไม่เปลี่ยนหน้า
    ถ้าชื่อซ้ำ ใช้รายเดิม (ไม่สร้างซ้ำ)"""
    name = (name or "").strip()
    if not name:
        return JSONResponse({"ok": False, "error": "no_name"}, status_code=400)
    v = db.query(Vendor).filter(Vendor.name == name).first()
    if not v:
        v = Vendor(name=name, tax_id=tax_id.strip(), address=address.strip(),
                   phone=phone.strip(), bank_account=bank_account.strip(), owner_name=owner_name.strip())
        db.add(v); db.commit(); db.refresh(v)
    return JSONResponse({"ok": True, "id": v.id, "name": v.name})


@router.post("/vendors/{vendor_id}/update")
def vendor_update(vendor_id: int, db: Session = Depends(get_db), name: str = Form(...),
                  tax_id: str = Form(""), address: str = Form(""),
                  phone: str = Form(""), bank_account: str = Form(""),
                  owner_name: str = Form("")):
    v = db.get(Vendor, vendor_id)
    if v:
        v.name, v.tax_id, v.address = name, tax_id, address
        v.phone, v.bank_account = phone, bank_account
        v.owner_name = owner_name
        db.commit()
    return RedirectResponse("/vendors?saved=1", status_code=303)


@router.post("/vendors/{vendor_id}/delete")
def vendor_delete(vendor_id: int, db: Session = Depends(get_db)):
    v = db.get(Vendor, vendor_id)
    if v:
        db.delete(v); db.commit()
    return RedirectResponse("/vendors", status_code=303)


# ---------------- สร้าง/แก้ไขเรื่องจัดซื้อ ----------------
def _next_memo_after(db: Session, proc) -> str:
    """เลขบันทึกข้อความถัดไป ไม่ชนกับเลขรายงานขอซื้อของเรื่องเดียวกันที่ยังไม่ได้ลงทะเบียน"""
    from app.services.doc_number import suggest_next, format_doc_no, doc_year
    fy = proc.fiscal_year or current_fiscal_year()
    seq = suggest_next(db, "memo", fy)
    mine = (proc.memo_no or "").split("/")[0].strip()
    if mine.isdigit() and int(mine) >= seq:
        seq = int(mine) + 1
    return format_doc_no(seq, doc_year("memo", fy))


def _form_lists(db: Session) -> dict:
    """รายการมาสเตอร์ลิสต์ที่ฟอร์มสร้าง/แก้ไขใช้ร่วมกัน"""
    persons = db.query(Person).order_by(Person.name).all()
    return {
        "vendors": db.query(Vendor).order_by(Vendor.name).all(),
        "persons": persons,
        "departments": db.query(Department).order_by(Department.name).all(),
        "projects": db.query(Project).order_by(Project.name).all(),
        "pj_acts": activity_maps(db),
        "catalog": db.query(ItemCatalog).order_by(ItemCatalog.name).all(),
        # แผนที่ ชื่อ -> ตำแหน่ง สำหรับเติมตำแหน่งอัตโนมัติเมื่อเลือกชื่อ
        "persons_pos": {p.name: p.position for p in persons},
        "cost_types": COST_TYPES,
    }


# ตำแหน่งมาตรฐานในโรงเรียน (ไว้ทำ dropdown ให้เลือก) เรียงผู้บริหารบนสุด
from app.services.budget_memo import COST_TYPES, extra_from_form as budget_extra_from_form  # noqa: E402

POSITION_CHOICES = [
    # ผู้บริหาร
    "ผู้อำนวยการโรงเรียน", "รองผู้อำนวยการโรงเรียน", "รักษาการในตำแหน่งผู้อำนวยการโรงเรียน",
    # ครู
    "ครู", "ครูผู้ช่วย", "ครูชำนาญการ", "ครูชำนาญการพิเศษ", "ครูเชี่ยวชาญ",
    "ครูอัตราจ้าง", "พนักงานราชการ",
    # เจ้าหน้าที่/สนับสนุน
    "หัวหน้าเจ้าหน้าที่", "เจ้าหน้าที่", "เจ้าหน้าที่พัสดุ", "เจ้าหน้าที่การเงิน",
    "ธุรการ", "นักการภารโรง",
    # คณะกรรมการสถานศึกษา / ผู้มีส่วนได้ส่วนเสีย
    "ประธานคณะกรรมการสถานศึกษาขั้นพื้นฐาน", "กรรมการสถานศึกษาขั้นพื้นฐาน",
    "ผู้แทนผู้ปกครอง", "ผู้แทนครู", "ผู้แทนองค์กรชุมชน", "ผู้แทนศิษย์เก่า",
    "ผู้ทรงคุณวุฒิ", "ผู้นำชุมชน", "ผู้ใหญ่บ้าน", "กำนัน",
]


def _assign_roles(members, kind: str) -> None:
    """เติมบทบาทอัตโนมัติ 'เฉพาะช่องที่ผู้ใช้ไม่ได้เลือก' (ปล่อยว่าง)
    ค่าที่ผู้ใช้เลือกเองจะไม่ถูกเขียนทับ
    - 1 คน: ผู้ตรวจรับ (ชุดตรวจรับ) / ประธานกรรมการ (ชุดคุณลักษณะ)
    - หลายคน: คนแรก=ประธานกรรมการ, คนสุดท้าย=กรรมการและเลขานุการ, ที่เหลือ=กรรมการ
    """
    n = len(members)
    for i, m in enumerate(members):
        if m.role:               # ผู้ใช้เลือกเองแล้ว -> ไม่ทับ
            continue
        if n == 1:
            m.role = "ผู้ตรวจรับ" if kind == "inspect" else "ประธานกรรมการ"
        elif i == 0:
            m.role = "ประธานกรรมการ"
        elif i == n - 1:
            m.role = "กรรมการและเลขานุการ"
        else:
            m.role = "กรรมการ"


def _build_committee(form, kind: str, mode: str, prefix: str) -> Committee:
    """สร้างคณะกรรมการจากฟิลด์ในฟอร์ม (prefix แยกชุด เช่น '' หรือ 'spec_')
    ใช้บทบาทที่ผู้ใช้เลือก ถ้าเว้นว่างจะเติมค่าอัตโนมัติให้"""
    committee = Committee(kind=kind, mode=mode)
    m_names = form.getlist(prefix + "member_name")
    m_pos = form.getlist(prefix + "member_position")
    m_role = form.getlist(prefix + "member_role")
    for i, mn in enumerate(m_names):
        mn = (mn or "").strip()
        if not mn:
            continue
        committee.members.append(CommitteeMember(
            name=mn,
            position=(m_pos[i] if i < len(m_pos) else "") or "ครู",
            role=(m_role[i] if i < len(m_role) else "").strip(),   # ค่าที่ผู้ใช้เลือก
            seq=i,
        ))
    _assign_roles(committee.members, kind)   # เติมเฉพาะช่องที่ปล่อยว่าง
    return committee


def _resolve_vendor(db: Session, form) -> int | None:
    """หา vendor_id จากชื่อที่กรอก - ถ้ายังไม่มีในระบบให้สร้างผู้ขายใหม่ให้อัตโนมัติ
    (รองรับ vendor_id เดิมเพื่อความเข้ากันได้ย้อนหลัง)"""
    name = (form.get("vendor_name") or "").strip()
    if name:
        v = db.query(Vendor).filter(Vendor.name == name).first()
        if not v:
            v = Vendor(name=name)
            db.add(v)
            db.flush()
        return v.id
    vid = form.get("vendor_id")
    return _to_int(vid, None) if vid else None


# รูปแบบการจัดซื้อ -> ป้าย/คำอธิบาย/เอกสารวิธีพิเศษ (altkind=None แปลว่าชุดเอกสารปกติ)
PROC_CASES = {
    "normal": {"label": "จัดซื้อ/จัดจ้าง (ปกติ)", "altkind": None,
               "short": "เฉพาะเจาะจงเต็มรูปแบบ",
               "desc": "ชุดเอกสารครบ (รายงานขอซื้อ/ตั้งกรรมการ/ใบสั่ง/ตรวจรับ/เบิกจ่าย ฯลฯ) ใช้กับงานจัดซื้อทั่วไป"},
    "w804": {"label": "ว.804 (ซื้อไม่เกิน 50,000 บาท)", "altkind": "w804",
             "short": "ซื้อของไม่เกิน 50,000 บาท",
             "desc": "เอกสารแบบย่อ เจ้าหน้าที่คนเดียวเป็นทั้งผู้ซื้อและผู้ตรวจรับ ไม่ต้องตั้งคณะกรรมการ"},
    "w119t1": {"label": "ว.119 ตาราง 1 (ซื้อพัสดุไม่เกิน 10,000 บาท)", "altkind": "w119t1",
               "short": "ซื้อพัสดุไม่เกิน 10,000 บาท",
               "desc": "ซื้อของ/วัสดุ/ครุภัณฑ์ จ่ายไปก่อนได้ แล้วรายงานผลภายใน 5 วันทำการ เอกสารใบเดียวจบ"},
    "w119t2": {"label": "ว.119 ตาราง 2 (ไม่ถือเป็นการจัดซื้อจัดจ้าง)", "altkind": "w119t2",
               "short": "ค่าบริหารงาน/ฝึกอบรม",
               "desc": "ค่าอาหาร/อาหารว่าง ค่าตอบแทนวิทยากร ค่าสาธารณูปโภค ค่าธรรมเนียม "
                       "ค่าพาหนะ ฯลฯ ไม่ใช่การจัดซื้อจัดจ้างตาม พ.ร.บ.ฯ จึงไม่ต้องทำรายงาน"
                       "ขอความเห็นชอบและไม่มีเพดานวงเงิน ออกเป็นบันทึกขออนุมัติเบิกจ่ายใบเดียว"},
    "clause79": {"label": "ข้อ 79 วรรค 2 (จำเป็นเร่งด่วน)", "altkind": "clause79",
                 "short": "จำเป็นเร่งด่วน ทำไปก่อน",
                 "desc": "กรณีจำเป็นเร่งด่วนที่ไม่ได้คาดหมายไว้ก่อนและทำตามปกติไม่ทัน ดำเนินการจัดซื้อไปก่อน แล้วรายงานขอความเห็นชอบต่อ ผอ. (หัวหน้าหน่วยงานของรัฐ) ถือรายงานเป็นการตรวจรับโดยอนุโลม"},
}


# ฟิลด์เสริมเฉพาะรูปแบบ (key, ป้ายกำกับ, ชนิด) - ใช้สร้างช่องกรอกในฟอร์ม + เก็บลง case_extra (JSON)
CASE_EXTRA_FIELDS = {
    "w804": [
        ("spec_author", "ผู้รับผิดชอบจัดทำคุณลักษณะเฉพาะ", "person"),
        ("inspector", "ผู้ตรวจรับพัสดุ (ผู้ได้รับมอบหมาย)", "person"),
        ("report2_no", "เลขที่รายงานสรุปผล", "text"),
        ("report2_date", "วันที่รายงานสรุปผล", "date"),
        ("receipt_book", "ใบเสร็จรับเงิน เล่มที่", "text"),
        ("receipt_no", "ใบเสร็จรับเงิน เลขที่", "text"),
        ("receipt_date", "วันที่ใบเสร็จรับเงิน", "date"),
        ("deliver_date", "วันที่รับมอบพัสดุ", "date"),
        ("pay_source", "แหล่งเงินที่จ่าย (เอกสารจะเขียนตามที่เลือก)", "select"),
        ("loan_no", "เลขที่สัญญายืมเงิน", "text"),
        ("loan_date", "วันที่สัญญายืมเงิน", "date"),
    ],
    "w119t1": [
        ("responsible", "ผู้รับผิดชอบกิจกรรม", "person"),
        ("budget_kind", "งบประมาณ (ระบบจะติ๊กให้ในเอกสาร)", "select"),
        ("budget_other", "งบอื่น ๆ (ระบุ ถ้าเลือก “อื่นๆ”)", "text"),
        ("advance_payer", "ผู้ทดรองจ่าย/ผู้ยืมเงิน", "person"),
    ],
    "w119t2": [
        ("t2_item", "รายการค่าใช้จ่าย (ตารางที่ 2)", "select"),
        ("pay_mode", "วิธีจ่ายเงิน", "select"),
        ("responsible", "ผู้รับผิดชอบกิจกรรม", "person"),
        ("receipt_book", "ใบเสร็จ/ใบส่งของ เล่มที่", "text"),
        ("receipt_no", "ใบเสร็จ/ใบส่งของ เลขที่", "text"),
        ("receipt_date", "วันที่ใบเสร็จ/ใบส่งของ", "date"),
        ("budget_kind", "งบประมาณ (ระบบจะติ๊กให้ในเอกสาร)", "select"),
        ("budget_other", "งบอื่น ๆ (ระบุ ถ้าเลือก “อื่นๆ”)", "text"),
        # --- กรณีอบรม/ประชุม/มีวิทยากร (เว้นว่างได้ถ้าไม่ใช้) ---
        ("event_place", "สถานที่จัดกิจกรรม", "text"),
        ("event_date", "วันที่จัดกิจกรรม", "date"),
        ("event_time", "เวลา (เช่น 08.30 - 16.30 น.)", "text"),
        ("participants", "จำนวนผู้เข้าร่วม (คน)", "text"),
        ("speaker_name", "ชื่อวิทยากร", "person"),
        ("speaker_addr", "ที่อยู่วิทยากร", "text"),
        ("speaker_hours", "จำนวนชั่วโมงบรรยาย", "text"),
        ("speaker_rate", "อัตราค่าตอบแทน/ชั่วโมง (บาท)", "text"),
        # --- กรณียืมเงิน ---
        ("advance_payer", "ผู้ทดรองจ่าย/ผู้ยืมเงิน", "person"),
        ("borrower", "ผู้ยืมเงิน (ชื่อในสัญญายืม)", "person"),
        ("borrower_pos", "ตำแหน่งผู้ยืม", "text"),
        ("contract_no", "เลขที่สัญญายืมเงิน", "text"),
        ("borrow_date", "วันที่ยืมเงิน", "date"),
        ("due_date", "วันครบกำหนดส่งใช้", "date"),
    ],
    "clause79": [
        ("receipt_book", "ใบเสร็จ/ใบส่งของ เล่มที่", "text"),
        ("receipt_no", "ใบเสร็จ/ใบส่งของ เลขที่", "text"),
        ("receipt_date", "วันที่ใบเสร็จ/ใบส่งของ", "date"),
    ],
}

# ตัวเลือกสำหรับฟิลด์ชนิด select ในฟอร์มรูปแบบพิเศษ (คีย์ = ชื่อฟิลด์)
def _t2_options():
    from app.services.w119_doc import T2_ITEMS, PAY_MODES
    return T2_ITEMS, PAY_MODES


CASE_SELECT_OPTIONS = {
    "budget_kind": ["รายหัว", "15 ปี", "ตามแผน", "อื่นๆ"],
    "pay_source": ["เงินสดสำรองจ่าย", "เงินยืม"],
    "t2_item": _t2_options()[0],
    "pay_mode": _t2_options()[1],
}


def _collect_case_extra(proc: Procurement, form) -> None:
    """เก็บค่าฟิลด์เสริมเฉพาะรูปแบบ -> JSON ลง proc.case_extra"""
    import json
    spec = CASE_EXTRA_FIELDS.get(proc.proc_case or "normal")
    if not spec:
        proc.case_extra = ""
        return
    data = {key: (form.get(key) or "").strip() for key, _label, _t in spec}
    proc.case_extra = json.dumps(data, ensure_ascii=False)


def _populate_tor_fields(proc, form):
    """Save only submitted TOR fields; reference-only forms must preserve them."""
    for key in ('objective', 'warranty_text'):
        if key in form:
            value = (form.get(key) or '').strip()
            setattr(proc, key, value or ('1 ปี' if key == 'warranty_text' else ''))
    for key, default in (('quote_valid_days', 30), ('fix_days', 7)):
        if key in form:
            setattr(proc, key, max(1, _to_int(form.get(key), default)))


def _populate_proc_from_form(proc: Procurement, form, db: Session, threshold: float = 0) -> None:
    """อ่านค่าจากฟอร์ม เติมลง proc + สร้างรายการพัสดุ + คณะกรรมการ (ตรวจรับ + คุณลักษณะ)
    (ใช้ทั้งตอนสร้างและแก้ไข ไม่ยุ่งกับเลขที่/วันที่เอกสาร)"""
    staff.apply(db, proc, form.get("staff_selection"))
    proc.fiscal_year = _to_int(form.get("fiscal_year"), current_fiscal_year())
    proc.subject = (form.get("subject") or "").strip()
    proc.project_name = (form.get("project_name") or "").strip()
    # ผูกกับโครงการในแผน (ถ้าชื่อตรงกับโครงการที่มีอยู่) -> ใช้ติดตามงบโครงการ
    proc.project_id = None
    if proc.project_name:
        q = db.query(Project).filter(Project.name == proc.project_name)
        proj = q.filter(Project.plan_year == current_plan_year(get_school(db))).first() or q.first()
        if proj:
            proc.project_id = proj.id
    proc.activity_id = valid_activity(db, form.get("activity_id"), proc.project_id)
    proc.department = (form.get("department") or "").strip()
    proc.purpose = (form.get("purpose") or "").strip()
    _populate_tor_fields(proc, form)
    proc.proc_type = form.get("proc_type") or "ซื้อ"
    proc.method = form.get("method") or "เฉพาะเจาะจง"
    case = (form.get("proc_case") or "").strip()
    if case in PROC_CASES:
        proc.proc_case = case
    elif not proc.proc_case:
        proc.proc_case = "normal"
    _collect_case_extra(proc, form)
    proc.budget_source = (form.get("budget_source") or "อุดหนุน").strip()
    proc.price_ref_source = (form.get("price_ref_source") or "การสืบราคาจากท้องตลาด").strip()
    proc.price_ref = max(_to_float((form.get("price_ref") or "").replace(",", ""), 0.0), 0.0)
    proc.delivery_days = _to_int(form.get("delivery_days"), 7)
    proc.vat_mode = form.get("vat_mode") or "none"
    proc.wht_rate = _to_float(form.get("wht_rate"), 0.0)
    proc.order_signer = form.get("order_signer") or "director"
    try:
        _pr = float(form.get("penalty_rate") or 0)
        if 0.01 <= _pr <= 0.2:
            proc.penalty_rate = _pr
    except ValueError:
        pass
    proc.inspection_mode = form.get("inspection_mode") or "single"
    proc.vendor_id = _resolve_vendor(db, form)
    # เลขที่/วันที่รายงานขอซื้อ/จ้าง (กรอกได้ทั้งตอนสร้าง และตอนแก้ไขรูปแบบพิเศษ)
    # เซ็ตเฉพาะเมื่อมีค่าส่งมา -> ถ้าฟอร์มไม่มีช่องนี้ (แก้ไขแบบปกติ) จะไม่ล้างของเดิม
    mn = (form.get("memo_no") or "").strip()
    if mn:
        proc.memo_no = mn
    rd = (form.get("request_date") or "").strip()
    if rd:
        d = parse_be_date(rd)
        if d:
            proc.request_date = d

    # รายการพัสดุ (ล้างของเดิมแล้วสร้างใหม่)
    proc.items.clear()
    names, qtys = form.getlist("item_name"), form.getlist("item_qty")
    units, prices = form.getlist("item_unit"), form.getlist("item_price")
    specs = form.getlist("item_spec")       # คุณลักษณะเฉพาะรายรายการ (คอลัมน์ใน TOR)
    ctypes = form.getlist("item_cost_type")  # ประเภทค่าใช้จ่าย (บันทึกขอใช้งบประมาณ) ว่าง = ตามประเภทเรื่อง
    total = 0.0
    for i, nm in enumerate(names):
        nm = (nm or "").strip()
        if not nm:
            continue
        qty = _to_float(qtys[i]) if i < len(qtys) else 0
        price = _to_float(prices[i]) if i < len(prices) else 0
        unit = (units[i] if i < len(units) else "") or "หน่วย"
        ct = ((ctypes[i] if i < len(ctypes) else "") or "").strip()
        proc.items.append(ProcurementItem(name=nm, quantity=qty, unit=unit, unit_price=price,
                                          spec=((specs[i] if i < len(specs) else "") or "").strip(),
                                          cost_type=ct if ct in COST_TYPES else ""))
        total += qty * price
        _catalog_upsert(db, nm, unit, price)   # เก็บเข้าคลังรายการพัสดุอัตโนมัติ
    proc.total_amount = total

    # บันทึกขอใช้งบประมาณ (เลือกออกหรือไม่ก็ได้)
    proc.budget_memo_on = form.get("budget_memo_on") == "1"
    if proc.budget_memo_on:
        proc.budget_owner = (form.get("budget_owner") or "").strip()
        bad = (form.get("budget_activity_date") or "").strip()
        proc.budget_activity_date = parse_be_date(bad) if bad else None
        proc.budget_extra = budget_extra_from_form(form)
        bmn = (form.get("budget_memo_no") or "").strip()
        if bmn:
            proc.budget_memo_no = bmn
        elif not (proc.budget_memo_no or "").strip():
            proc.budget_memo_no = _next_memo_after(db, proc)

    # บังคับโหมดตามวงเงิน: เกินเกณฑ์ต้องใช้คณะกรรมการตรวจรับ
    if threshold and total > threshold:
        proc.inspection_mode = "committee"

    # ลบคณะกรรมการเดิมทั้งหมด แล้วสร้างใหม่ (ตรวจรับ + คุณลักษณะ)
    for c in list(proc.committees):
        proc.committees.remove(c)
    inspect = _build_committee(form, "inspect", proc.inspection_mode, "")
    if inspect.members:
        proc.committees.append(inspect)
    # ข้อ 21: มอบหมายบุคคลเดียว (ค่าตั้งต้น) หรือแต่งตั้งคณะกรรมการ
    spec_mode = form.get("spec_mode") or "single"
    spec = _build_committee(form, "spec", spec_mode, "spec_")
    if spec_mode == "single":
        del spec.members[1:]        # มอบหมายคนเดียว เก็บชื่อแรกพอ
        for m in spec.members:
            m.role = "ผู้ได้รับมอบหมาย"
    if spec.members:
        proc.committees.append(spec)
    purchase = _build_committee(form, "purchase", "committee", "purchase_")
    if purchase.members:
        proc.committees.append(purchase)


@router.post("/procurement/ocr-items")
async def procurement_ocr_items(file: UploadFile = File(...)):
    """OCR รูปรายการพัสดุ -> คืนรายการ (JSON) ให้ฟอร์มเติมในตารางรายการ (ไม่ออกจากหน้า)"""
    from app.services.pdf_extract import ocr_image, _parse_items_from_text
    import tempfile, os
    data = await file.read()
    ext = file_upload.detect_ext(data, file.filename or "")
    if ext not in ("png", "jpg", "webp"):
        return JSONResponse({"items": [], "error": "ไฟล์ต้องเป็นรูปภาพ (png/jpg/webp)"})
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(suffix="." + ext, delete=False) as tf:
            tf.write(data)
            tmp = tf.name
        text = ocr_image(tmp)
        items = _parse_items_from_text(text)
    finally:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
    return JSONResponse({"items": items, "ocr": bool((text or '').strip())})


@router.post("/procurement/ai-items")
async def procurement_ai_items(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """ให้ AI (vision) อ่านรูปรายการพัสดุ -> คืนรายการ (JSON) ใช้ API key ของโรงเรียน"""
    from app.services.ai_extract import extract_items_from_image
    key = _ai_key()
    if not key:
        return JSONResponse({"items": [], "error": "ฟีเจอร์ AI สำหรับสมาชิก - ต่ออายุ/เป็นสมาชิกเพื่อใช้งาน"})
    data = await file.read()
    ext = file_upload.detect_ext(data, file.filename or "")
    if ext not in ("png", "jpg", "webp"):
        return JSONResponse({"items": [], "error": "ไฟล์ต้องเป็นรูปภาพ (png/jpg/webp)"})
    # ย่อรูปก่อนส่ง (ลดค่าใช้จ่าย + เข้าขนาดที่โมเดลรองรับ) แล้วส่งเป็น JPEG
    try:
        from PIL import Image, ImageOps
        import io as _io
        img = ImageOps.exif_transpose(Image.open(_io.BytesIO(data))).convert("RGB")
        img.thumbnail((1600, 1600))
        buf = _io.BytesIO(); img.save(buf, "JPEG", quality=85)
        img_bytes, media = buf.getvalue(), "image/jpeg"
    except Exception:
        media = {"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[ext]
        img_bytes = data
    res = extract_items_from_image(img_bytes, media, key)
    if res.get("error"):
        msg = {"request": "เรียก AI ไม่สำเร็จ (ตรวจ API key/อินเทอร์เน็ต)",
               "no_json": "AI ตอบไม่เป็นรูปแบบที่อ่านได้", "bad_json": "AI ตอบไม่เป็นรูปแบบที่อ่านได้"}
        base = msg.get(res["error"], res["error"])
        if res.get("detail"):
            base += " สาเหตุ: " + res["detail"]
        return JSONResponse({"items": [], "error": base})
    return JSONResponse({"items": res.get("items", []), "ok": True})


def _trip_of(db, proc_id):
    """เรื่องจัดซื้อที่สร้างจากหน้าทัศนศึกษา -> คืน FieldTrip (ไว้ทำปุ่มกลับ)"""
    from app.models import FieldTripCost
    x = db.query(FieldTripCost).filter_by(procurement_id=proc_id).first()
    return x.trip if x else None


@router.get("/procurement/wizard", response_class=HTMLResponse)
def procurement_wizard(request: Request):
    """ตัวช่วยจัดซื้อจัดจ้าง - ถามทีละข้อแล้วแนะนำรูปแบบเอกสาร (กฎอยู่ที่ proc_wizard.py)"""
    from app.services.proc_wizard import NODES, RESULTS, W877_NOTE
    return templates.TemplateResponse("procurement_wizard.html", {
        "request": request, "nodes": NODES, "results": RESULTS, "w877": W877_NOTE,
        "cases": {k: v["label"] for k, v in PROC_CASES.items()},
    })


@router.get("/procurement/project-budget")
def procurement_project_budget(name: str = "", exclude: int = 0, db: Session = Depends(get_db)):
    """งบโครงการคงเหลือ ให้ฟอร์มสร้างเรื่องจัดซื้อโชว์ระหว่างกรอก (หาโครงการแบบเดียวกับตอนบันทึก)"""
    from app.services.budget import project_budget, project_remaining
    name = (name or "").strip()
    proj = None
    if name:
        q = db.query(Project).filter(Project.name == name)
        proj = q.filter(Project.plan_year == current_plan_year(get_school(db))).first() or q.first()
    if not proj:
        return JSONResponse({"found": False})
    left = project_remaining(proj)
    own = db.get(Procurement, exclude) if exclude else None
    if own and own.project_id == proj.id:      # แก้ไขเรื่องเดิม: ไม่นับยอดของเรื่องนี้ซ้ำ
        left += float(own.total_amount or 0)
    return JSONResponse({"found": True, "name": proj.name, "budget": project_budget(proj), "left": round(left, 2)})


@router.get("/procurement/new", response_class=HTMLResponse)
def procurement_new_form(request: Request, db: Session = Depends(get_db),
                         case: str | None = None, project: int | None = None, activity: int | None = None,
                         br: int | None = None, br_m: str = ""):
    school = get_school(db)
    fy = current_fiscal_year()
    from app.routers.budget_request import br_source
    src = br_source(db, br, br_m)   # มาจากปุ่มในคำขอใช้งบประมาณ
    if src:
        project, activity = src[0].project_id, src[0].activity_id
    pj = db.get(Project, project) if project else None   # มาจากปุ่มหน้าโครงการ: เลือกโครงการไว้ให้
    # ยังไม่เลือกรูปแบบ -> แสดงหน้าเลือกรูปแบบก่อน
    if case not in PROC_CASES:
        from urllib.parse import quote as _q
        return templates.TemplateResponse("procurement_choose.html", {
            "request": request, "cases": PROC_CASES, "project_q": pj.id if pj else None,
            "activity_q": valid_activity(db, activity, pj.id if pj else None),
            "br_q": f"br={src[0].id}&br_m={_q(src[1])}" if src else "",
        })
    extra = {}
    if src:
        req, m, pre = src
        names = [x.strip() for x in (req.inspectors or "").splitlines() if x.strip()]
        roles = (["ประธานกรรมการ"] + ["กรรมการ"] * (len(names) - 2) + ["กรรมการและเลขานุการ"]) if len(names) > 1 else ["ผู้ตรวจรับ"]
        extra = {
            "from_br": req, "from_br_m": m, "prefill_subject": pre["subject"], "prefill_purpose": pre["purpose"],
            "prefill_type": "จ้าง" if m == "จัดจ้าง" else "ซื้อ", "prefill_dept": req.department or "",
            "prefill_items": [SimpleNamespace(name=ln.name, spec="", cost_type=ln.cost_type, quantity=ln.qty,
                                              unit=ln.unit or "หน่วย", unit_price=ln.price) for ln in pre["rows"]],
            "prefill_members": [SimpleNamespace(name=n, position="ครู", role=r) for n, r in zip(names, roles)],
            "prefill_mode": "committee" if len(names) > 1 else "single",
        }
    return templates.TemplateResponse("procurement_form.html", {
        "request": request, "p": None, "action": "/procurement/new",
        "prefill_items": [], "prefill_members": [], "prefill_spec_members": [],
        "prefill_subject": "", "prefill_memo": "", "prefill_date": "", "pending_file": "",
        "today_input": be_date_input(datetime.now()),
        "fiscal_year": fy, "today_thai": thai_date(),
        "sug_memo": suggest_doc_no(db, "memo", fy),
        "threshold": school.doc_set_threshold or 5000, "positions": POSITION_CHOICES,
        "proc_case": case, "case_info": PROC_CASES[case],
        "case_extra_fields": CASE_EXTRA_FIELDS.get(case, []), "case_extra": {},
        "case_select_options": CASE_SELECT_OPTIONS,
        "case_limits": _case_limits(),
        **_form_lists(db),
        "prefill_project": pj.name if pj else "",
        "prefill_activity": valid_activity(db, activity, pj.id if pj else None) or "",
        **extra,
    })


@router.post("/procurement/new")
async def procurement_create(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    fy = _to_int(form.get("fiscal_year"), current_fiscal_year())
    # เลขบันทึก: ถ้าไม่ได้กรอกมา ระบบออกเลขถัดไปให้
    memo_no = (form.get("memo_no") or "").strip() or suggest_doc_no(db, "memo", fy)
    proc = Procurement(memo_no=memo_no)
    _populate_proc_from_form(proc, form, db, get_school(db).doc_set_threshold or 5000)
    # ไฟล์แนบ (กรณีสร้างเรื่องจากไฟล์)
    pf = (form.get("pending_file") or "").strip()
    if file_upload.SAFE_FILE_NAME.match(pf):
        proc.file_path = pf
    db.add(proc)
    db.flush()
    _sync_proc_docnos(db, proc)
    from app.routers.budget_request import link_from_form
    link_from_form(db, form, proc.id)
    db.commit()
    db.refresh(proc)
    return RedirectResponse(f"/procurement/{proc.id}", status_code=303)


# ---------------- สร้างเรื่องจากไฟล์ (อ่าน PDF/Word อัตโนมัติ) ----------------
def _norm_items(raw):
    """แปลงรายการพัสดุจากการสกัด -> objects ที่เทมเพลตใช้ (name/quantity/unit/unit_price)"""
    out = []
    for it in (raw or []):
        if not isinstance(it, dict):
            continue
        name = (it.get("name") or "").strip()
        if not name:
            continue
        out.append(SimpleNamespace(
            name=name, quantity=_to_float(it.get("qty", it.get("quantity", 1)), 1) or 1,
            unit=(it.get("unit") or "ชิ้น"), unit_price=_to_float(it.get("unit_price", 0), 0)))
    return out


def _norm_members(raw):
    out = []
    for m in (raw or []):
        if not isinstance(m, dict):
            continue
        name = (m.get("name") or "").strip()
        if not name:
            continue
        out.append(SimpleNamespace(name=name, position=(m.get("position") or "ครู"),
                                   role=(m.get("role") or "กรรมการ")))
    return out


def _render_proc_from_file(request, db, pending_file: str, fields: dict, ai_note=None):
    """แสดงฟอร์มสร้างเรื่องที่เติมค่าจากการสกัดไฟล์ (heuristic หรือ AI)"""
    school = get_school(db)
    fy = current_fiscal_year()
    items = _norm_items(fields.get("items"))
    members = _norm_members(fields.get("inspectors"))
    ptype = "จ้าง" if "จ้าง" in (fields.get("proc_type") or "") else "ซื้อ"
    return templates.TemplateResponse("procurement_form.html", {
        "request": request, "p": None, "action": "/procurement/new",
        "prefill_items": items, "prefill_members": members, "prefill_spec_members": [],
        "prefill_subject": fields.get("subject", ""),
        "prefill_memo": fields.get("memo_no", "") or fields.get("letter_no", ""),
        "prefill_type": ptype,
        "prefill_project": fields.get("project_name", ""),
        "prefill_dept": fields.get("department", ""),
        "prefill_purpose": fields.get("purpose", ""),
        "prefill_budget": fields.get("budget_source", ""),
        "prefill_delivery": _to_int(fields.get("delivery_days"), 7) or 7,
        "prefill_vendor": fields.get("vendor_name", ""),
        "prefill_mode": "committee" if len(members) > 1 else "single",
        "prefill_date": be_date_input(fields.get("request_date")),
        "today_input": be_date_input(datetime.now()),
        "pending_file": pending_file, "ai_note": ai_note,
        "fiscal_year": fy, "today_thai": thai_date(),
        "sug_memo": suggest_doc_no(db, "memo", fy),
        "threshold": school.doc_set_threshold or 5000, "positions": POSITION_CHOICES,
        **_form_lists(db),
    })


def _extract_proc(path: str, use_ai: bool, db):
    """สกัดข้อมูล: ถ้าเลือก AI และตั้งค่า key ไว้ ใช้ AI ไม่งั้น heuristic; คืน (fields, ai_note)"""
    if use_ai:
        key = _ai_key()
        if not key:
            return extract_procurement_fields(path), "ฟีเจอร์ AI สำหรับสมาชิก - ใช้การอ่านแบบปกติแทน (ต่ออายุเพื่อเปิด AI)"
        res = extract_with_ai(extract_text_any(path), key)
        if res.get("ok"):
            return res, "อ่านด้วย AI สำเร็จ - โปรดตรวจสอบความถูกต้องก่อนบันทึก"
        return extract_procurement_fields(path), "อ่านด้วย AI ไม่สำเร็จ ใช้การอ่านแบบปกติแทน (ตรวจ API key/อินเทอร์เน็ต)"
    return extract_procurement_fields(path), None


@router.get("/procurement/from-file", response_class=HTMLResponse)
def proc_from_file_page(request: Request, db: Session = Depends(get_db), err: str | None = None):
    err_msg = {"notpdf": "ไฟล์/ลิงก์ไม่ใช่ PDF หรือ Word (.docx) หรือต้องล็อกอินก่อน",
               "url": "ลิงก์ไม่ถูกต้อง",
               "fetch": "ดึงไฟล์จากลิงก์ไม่สำเร็จ (เครื่องต้องต่อเน็ตและเข้าถึงลิงก์ได้)"}.get(err)
    return templates.TemplateResponse("procurement_from_file.html", {
        "request": request, "err": err_msg, "has_ai_key": bool(_ai_key()),
    })


@router.post("/procurement/from-file/upload")
async def proc_from_file_upload(request: Request, db: Session = Depends(get_db),
                                file: UploadFile = File(...), use_ai: str = Form("")):
    data = await file.read()
    ext = file_upload.detect_ext(data, file.filename or "")
    if not ext:
        return RedirectResponse("/procurement/from-file?err=notpdf", status_code=303)
    name = file_upload.save_upload(data, ext)
    fields, ai_note = _extract_proc(str(file_upload.uploads_dir() / name), bool(use_ai), db)
    return _render_proc_from_file(request, db, name, fields, ai_note)


@router.post("/procurement/from-file/fetch")
async def proc_from_file_fetch(request: Request, db: Session = Depends(get_db),
                               url: str = Form(""), use_ai: str = Form("")):
    data, ext, err = file_upload.fetch_file(url)
    if err:
        return RedirectResponse(f"/procurement/from-file?err={err}", status_code=303)
    name = file_upload.save_upload(data, ext)
    fields, ai_note = _extract_proc(str(file_upload.uploads_dir() / name), bool(use_ai), db)
    return _render_proc_from_file(request, db, name, fields, ai_note)


@router.get("/procurement/file/{name}")
def proc_serve_file(name: str):
    if not file_upload.SAFE_FILE_NAME.match(name):
        return RedirectResponse("/procurement", status_code=303)
    path = file_upload.uploads_dir() / name
    if not path.exists():
        return RedirectResponse("/procurement", status_code=303)
    if name.lower().endswith(".pdf"):
        return serve_generated(str(path), "application/pdf", inline=True)
    return serve_generated(str(path), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/procurement/{proc_id}/edit", response_class=HTMLResponse)
def procurement_edit_form(proc_id: int, request: Request, db: Session = Depends(get_db)):
    proc = db.get(Procurement, proc_id)
    if not proc:
        return RedirectResponse("/procurement", status_code=303)
    school = get_school(db)
    inspect = next((c for c in proc.committees if c.kind == "inspect"), None)
    spec = next((c for c in proc.committees if c.kind == "spec"), None)
    purchase = next((c for c in proc.committees if c.kind == "purchase"), None)
    import json
    try:
        extra_vals = json.loads(proc.case_extra) if proc.case_extra else {}
    except Exception:
        extra_vals = {}
    return templates.TemplateResponse("procurement_form.html", {
        "request": request, "p": proc, "action": f"/procurement/{proc.id}/edit",
        "prefill_items": list(proc.items),
        "prefill_members": list(inspect.members) if inspect else [],
        "prefill_spec_members": list(spec.members) if spec else [],
        "spec_mode": spec_mode_of(proc),
        "prefill_purchase_members": list(purchase.members) if purchase else [],
        "fiscal_year": proc.fiscal_year, "today_thai": thai_date(),
        "threshold": school.doc_set_threshold or 5000, "positions": POSITION_CHOICES,
        "case_extra_fields": CASE_EXTRA_FIELDS.get(proc.proc_case or "normal", []),
        "case_extra": extra_vals, "case_select_options": CASE_SELECT_OPTIONS,
        "case_limits": _case_limits(),
        "case_info": PROC_CASES.get(proc.proc_case or "normal", PROC_CASES["normal"]),
        "bm_extra": __import__("app.services.budget_memo", fromlist=["parse_extra"]).parse_extra(proc.budget_extra),
        **_form_lists(db),
    })


def _sync_proc_docnos(db, proc) -> None:
    """ลงทะเบียนเลขหนังสือของเรื่องพัสดุนี้ใหม่ทั้งชุด (bump counter ด้วย)

    ล้างเลขเดิมของเรื่องนี้ก่อนเสมอ แล้วค่อยลงใหม่ตามค่าปัจจุบัน
    ไม่งั้นพอแก้เลข (เช่น ใบสั่งซื้อ 21 -> 22) เลขเก่าจะค้างในทะเบียน
    กลายเป็นเอกสารใบเดียวมีสองเลข และชื่อเรื่องเก่า เช่น "(สำเนา)" ก็ค้างตาม
    """
    remove_issued(db, "procurement", proc.id)
    fy = proc.fiscal_year
    subj = f"{proc.proc_type or ''}{proc.subject or ''}".strip()
    # แต่ละบันทึกมีชื่อรายงานนำหน้า (ในทะเบียนจะได้รู้ว่าเป็นบันทึกฉบับใด ไม่ใช่แค่ชื่อเรื่อง)
    pt = proc.proc_type or ""
    base = (proc.subject or "").strip()
    for no, title in (
        (proc.memo_no, f"รายงานขอ{pt}{base}"),
        (proc.budget_memo_no if getattr(proc, "budget_memo_on", False) else "",
         f"ขออนุมัติใช้งบประมาณ {proc.project_name or base}".strip()),
        (proc.result_memo_no, f"รายงานผลการพิจารณาและขออนุมัติสั่ง{pt} {base}".strip()),
        (proc.spec_memo_no, f"ขออนุมัติแต่งตั้งคณะกรรมการกำหนดคุณลักษณะเฉพาะและราคากลาง {base}".strip()),
        (proc.inspect_memo_no, f"รายงานผลการตรวจรับพัสดุและอนุมัติเบิกจ่ายเงิน {base}".strip()),
    ):
        commit_doc_no(db, "memo", fy, no, source="procurement", ref_id=proc.id, subject=title,
                      date=proc.request_date)
    commit_doc_no(db, "command", fy, proc.command_no, source="procurement", ref_id=proc.id,
                  subject=f"แต่งตั้งผู้ตรวจรับ {subj}".strip(), date=proc.command_date)
    # คำสั่งแต่งตั้งกรรมการอื่น ๆ ใช้เลขรันคำสั่งชุดเดียวกัน (ลงทะเบียนกันเลขซ้ำ)
    commit_doc_no(db, "command", fy, proc.spec_cmd_no, source="procurement", ref_id=proc.id,
                  subject=f"แต่งตั้งคณะกรรมการกำหนดคุณลักษณะเฉพาะ (TOR) และราคากลาง {subj}".strip(),
                  date=proc.spec_cmd_date)
    commit_doc_no(db, "command", fy, proc.purchase_cmd_no, source="procurement", ref_id=proc.id,
                  subject=f"แต่งตั้งคณะกรรมการ{subj}".strip(), date=proc.purchase_cmd_date)
    commit_doc_no(db, "purchase_order" if proc.proc_type == "ซื้อ" else "hire_order", fy,
                  proc.order_no, source="procurement", ref_id=proc.id, subject=subj,
                  date=proc.order_date)


@router.post("/procurement/{proc_id}/edit")
async def procurement_edit_save(proc_id: int, request: Request, db: Session = Depends(get_db)):
    proc = db.get(Procurement, proc_id)
    if not proc:
        return RedirectResponse("/procurement", status_code=303)
    form = await request.form()
    _populate_proc_from_form(proc, form, db, get_school(db).doc_set_threshold or 5000)
    db.flush()
    _sync_proc_docnos(db, proc)   # แก้ชื่อเรื่อง/เลขบันทึก -> ทะเบียนเลขหนังสือต้องตามด้วย
    db.commit()
    return RedirectResponse(f"/procurement/{proc_id}?saved=1", status_code=303)


# ---------------- รายละเอียด ----------------
def _case_limits():
    from app.services.proc_wizard import case_limits
    return case_limits()


def _case_warnings(proc):
    from app.services.proc_wizard import case_warnings
    return case_warnings(proc)


def _w119t2_checklist(proc):
    from app.services.w119_doc import checklist
    return checklist(proc)


def _ap_proc_states(db, proc):
    """กล่องส่ง ผอ. อนุมัติ 3 ขั้น (เปิดใช้ที่ตั้งค่าโรงเรียน) None = ไม่แสดง"""
    from app.services import approval
    if not approval.enabled(db):
        return None
    states = approval.proc_states(db, proc)
    for st in states:
        if st["kind"] == "proc_alt":
            st["docs"] = [_alt_label(proc, d) for d in st["docs"]]
    return states or None


@router.get("/procurement/{proc_id}", response_class=HTMLResponse)
def procurement_detail(proc_id: int, request: Request, db: Session = Depends(get_db)):
    proc = db.get(Procurement, proc_id)
    if not proc:
        return RedirectResponse("/procurement", status_code=303)
    # เรื่องนี้มาจากงานอาหารกลางวัน (ระบบผูกให้อัตโนมัติจากรอบจ้างเหมา)
    # -> ไปจัดการที่งานอาหารกลางวัน ไม่ใช่แก้ในงานพัสดุ (กด ?keep=1 จากปุ่มในงานอาหารกลางวันเพื่อดูเอกสารจัดจ้าง)
    if request.query_params.get("keep") != "1":
        from app.models import LunchHireRound
        lr = db.query(LunchHireRound).filter_by(procurement_id=proc_id).first()
        if lr:
            return RedirectResponse(f"/lunch/round/{lr.id}/plan#committee", status_code=303)
    inspect = next((c for c in proc.committees if c.kind == "inspect"), None)
    fy = proc.fiscal_year
    order_type = "purchase_order" if proc.proc_type == "ซื้อ" else "hire_order"
    docs = sorted(proc.documents, key=lambda d: d.id, reverse=True)
    # ปฏิทินวันหยุด (สำหรับเตือนเมื่อวันที่ลงนามตรงวันหยุด) - ครอบคลุมปีที่เกี่ยวข้อง
    holiday_years = year_range_for(proc.request_date, proc.order_date,
                                   proc.delivery_due_date, proc.inspect_date)
    # ข้อมูลเลขที่ใช้ไปแล้ว (สำหรับเตือนเลขซ้ำ/เลยเลข) แยกตามชนิด - ไม่รวมเลขของเรื่องนี้เอง
    from app.services.doc_number import doc_year
    docno_used = {}
    for dt in ("memo", "command", order_type):
        rows = (db.query(IssuedDocNo)
                .filter(IssuedDocNo.fiscal_year == doc_year(dt, fy), IssuedDocNo.doc_type == dt)
                .all())
        counter = next((c for c in db.query(DocNumberCounter)
                        .filter_by(doc_type=dt, fiscal_year=doc_year(dt, fy))), None)
        docno_used[dt] = {
            "last": counter.last_number if counter else 0,
            "used": {r.seq: (r.subject or "") for r in rows
                     if not (r.source == "procurement" and r.ref_id == proc.id)},
        }
    return templates.TemplateResponse("procurement_detail.html", {
        "request": request, "p": proc, "school": get_school(db),
        "doc_kinds": kinds_for(proc), "wht_kind": WHT_KIND, "inspect": inspect, "documents": docs,
        "statuses": ["ร่าง", "อนุมัติ", "ตรวจรับแล้ว", "เบิกจ่ายแล้ว"],
        # เลขที่ที่ระบบเสนอ (ไว้เติมช่องว่างในฟอร์มแก้ไข)
        "sug_order": suggest_doc_no(db, order_type, fy),
        "sug_command": suggest_doc_no(db, "command", fy),
        "sug_memo": suggest_doc_no(db, "memo", fy),
        "holidays_json": holiday_map(holiday_years),
        "docno_used": docno_used, "order_type": order_type,
        "case_info": PROC_CASES.get(proc.proc_case or "normal", PROC_CASES["normal"]),
        # เรื่องที่มาจาก "จัดซื้อหนังสือเรียน" -> บอกที่มา + TOR ใช้ฉบับหนังสือเรียน
        "book_tp": book_purchase_of(proc),
        "trip_src": _trip_of(db, proc.id),
        # ว.119 ตาราง 2: เอกสารที่ต้องออก/ต้องแนบ ขึ้นกับรายการและวิธีจ่ายเงิน
        "w119t2": (_w119t2_checklist(proc) if (proc.proc_case or "") == "w119t2" else None),
        "case_warnings": _case_warnings(proc),
        "paid_in_system": proc.id in _paid_in_system(db),
        # โครงการที่ผูกด้วย project_id (เรื่องใหม่ไม่ได้เก็บชื่อโครงการเป็นข้อความ เดิมช่องนี้จึงขึ้นเป็นขีด)
        "proj": db.get(Project, proc.project_id) if proc.project_id else None,
        "track": _proc_track(db, proc),
        "ap_states": _ap_proc_states(db, proc),
    })


def _alt_label(proc, kind: str) -> str:
    """ชื่อเอกสารรูปแบบพิเศษที่เก็บในประวัติการออกเอกสาร"""
    from app.services.w119_doc import checklist
    if kind == (PROC_CASES.get(proc.proc_case or "normal") or {}).get("altkind") and kind != "w119t2":
        return "เอกสาร " + PROC_CASES[proc.proc_case]["label"]
    return dict(checklist(proc)["docs"]).get(kind) or {
        "w119_borrow": "บันทึกขออนุมัติยืมเงิน + สัญญาการยืมเงิน (แบบ 8500)",
        "w119_repay": "บันทึกขอส่งใช้เงินยืม", "w119_attend": "ใบลงเวลาผู้เข้าร่วม",
        "w119_speaker": "ใบสำคัญรับเงินสำหรับวิทยากร", "w119t2": "บันทึกขออนุมัติเบิกจ่ายเงิน",
    }.get(kind, kind)


def _case_track(db, proc, reg, paid) -> list:
    """ขั้นตอนของรูปแบบพิเศษ (ว.804 / ว.119 ตาราง 1-2 / ข้อ 79) ตามเอกสารและลำดับงานจริงของแต่ละแบบ
    ข้อมูลเฉพาะแบบกรอกในหน้าแก้ไขเรื่อง ขั้น "ข้อมูลเอกสาร" (#step-2) เลขที่รายงานอยู่ขั้นแรก (#step-0)"""
    from app.services.w119_doc import extra, checklist
    case, ex = proc.proc_case, extra(proc)
    edit = f"/procurement/{proc.id}/edit"
    has = lambda *keys: all((ex.get(k) or "").strip() for k in keys)
    issued = lambda *labels: any(d.doc_kind in labels for d in proc.documents)
    main_doc = "เอกสาร " + PROC_CASES[case]["label"]
    bought = bool(proc.items) and bool(proc.total_amount) and proc.vendor_id is not None
    memo = bool((proc.memo_no or "").strip())
    tail = []
    if proc.items and proc.proc_type == "ซื้อ" and case != "w119t2":
        tail.append({"label": "เข้าทะเบียน", "sub": "วัสดุ/ครุภัณฑ์", "done": reg, "href": f"/procurement/{proc.id}/to-register"})
    pay = {"label": "เบิกจ่าย", "sub": "ออกบันทึกขอเบิกจ่าย", "done": paid, "href": f"/finance/disburse?proc={proc.id}", "finance": True}
    if case == "w804":
        return [
            {"label": "ลงเลขที่และผู้ตรวจรับ", "sub": "เลขรายงานขอซื้อ และผู้ตรวจรับ", "done": memo and has("inspector"), "href": edit + "#step-2"},
            {"label": "ออกรายงานขอซื้อ", "sub": "ก่อนไปซื้อของ", "done": issued(main_doc), "href": "#issue"},
            {"label": "ซื้อและรับของ", "sub": "ลงใบเสร็จ และวันที่รับมอบ", "done": has("receipt_no", "deliver_date"), "href": edit + "#step-2"},
            {"label": "รายงานสรุปผล", "sub": "ลงเลขที่แล้วออกเอกสารอีกครั้ง", "done": has("report2_no"), "href": edit + "#step-2"},
        ] + tail + [pay]
    if case == "w119t1":
        return [
            {"label": "ซื้อไปก่อน", "sub": "ลงรายการ ราคา และผู้ขาย", "done": bought, "href": edit + "#step-1"},
            {"label": "ลงเลขรายงาน", "sub": "รายงานภายใน 5 วันทำการ", "done": memo, "href": edit + "#step-0"},
            {"label": "ออกเอกสาร", "sub": "รายงานขอความเห็นชอบ + เบิกจ่าย", "done": issued(main_doc), "href": "#issue"},
        ] + tail + [pay]
    if case == "clause79":
        return [
            {"label": "ซื้อ/จ้างไปก่อน", "sub": "ลงรายการ ราคา และผู้ขาย", "done": bought, "href": edit + "#step-1"},
            {"label": "ลงใบเสร็จ", "sub": "ใบเสร็จ/ใบส่งของ", "done": has("receipt_no"), "href": edit + "#step-2"},
            {"label": "ลงเลขรายงาน", "sub": "เลขที่และวันที่รายงาน", "done": memo, "href": edit + "#step-0"},
            {"label": "ออกรายงาน", "sub": "ผอ. ให้ความเห็นชอบ", "done": issued(main_doc), "href": "#issue"},
        ] + tail + [pay]
    # w119t2: ไม่ใช่การจัดซื้อจัดจ้าง ไม่มีรายงานขอความเห็นชอบ ไม่เข้าทะเบียน
    borrow = checklist(proc)["borrow"]
    rows = [{"label": "เลือกรายการ", "sub": "รายการค่าใช้จ่าย และวิธีจ่ายเงิน", "done": has("t2_item", "pay_mode"), "href": edit + "#step-2"}]
    if borrow:
        rows.append({"label": "ยืมเงิน", "sub": "บันทึกขอยืม + สัญญายืมเงิน", "done": has("contract_no") or issued(_alt_label(proc, "w119_borrow")), "href": "#issue"})
    rows += [
        {"label": "ลงใบเสร็จ", "sub": "ใบเสร็จ/ใบส่งของ", "done": has("receipt_no"), "href": edit + "#step-2"},
        {"label": "ออกบันทึกเบิกจ่าย", "sub": "บันทึกขออนุมัติเบิกจ่ายเงิน", "done": issued(_alt_label(proc, "w119t2")), "href": "#issue"},
    ]
    if borrow:
        rows.append({"label": "ส่งใช้เงินยืม", "sub": "บันทึกขอส่งใช้เงินยืม", "done": issued(_alt_label(proc, "w119_repay")), "href": "#issue"})
    return rows + [pay]


def _proc_track(db, proc) -> list:
    """ขั้นตอนต่อไปของเรื่องนี้ (กล่องบนหน้าเรื่อง) พร้อมสถานะว่าทำแล้วหรือยัง"""
    from app.models import ProcurementRegisterImport
    received = proc.status in ("ตรวจรับแล้ว", "เบิกจ่ายแล้ว") or bool(proc.inspect_date)
    paid = (proc.status == "เบิกจ่ายแล้ว" or bool(proc.paid_before_system)
            or db.query(DisburseMemo).filter_by(procurement_id=proc.id).first() is not None)
    reg = db.query(ProcurementRegisterImport).filter_by(procurement_id=proc.id).first() is not None
    if (proc.proc_case or "normal") != "normal":
        rows = _case_track(db, proc, reg, paid)
        cur = next((i for i, r in enumerate(rows) if not r["done"]), None)
        for i, r in enumerate(rows):
            r["current"] = i == cur
        return rows
    # ลำดับตามงานจริง: ลงเลขที่/วันที่ก่อน (เลขต้องไปอยู่ในเอกสาร) แล้วจึงออกเอกสาร
    rows = [
        {"label": "ลงเลขที่และวันที่", "sub": "เลขใบสั่ง" + proc.proc_type + " และวันที่ลงนาม", "done": bool((proc.order_no or "").strip()), "href": "#dn-order"},
        {"label": "ออกเอกสาร", "sub": "ทั้งชุด ออกซ้ำได้เมื่อแก้เลข", "done": bool(proc.documents), "href": "#issue"},
        {"label": "ส่งมอบ/ตรวจรับ", "sub": "วันที่ส่งมอบ และวันที่ตรวจรับ", "done": received, "href": "#dn-inspect"},
    ]
    if proc.items and proc.proc_type == "ซื้อ":
        rows.append({"label": "เข้าทะเบียน", "sub": "วัสดุ/ครุภัณฑ์", "done": reg, "href": f"/procurement/{proc.id}/to-register"})
    rows.append({"label": "เบิกจ่าย", "sub": "ออกบันทึกขอเบิกจ่าย", "done": paid, "href": f"/finance/disburse?proc={proc.id}", "finance": True})
    cur = next((i for i, r in enumerate(rows) if not r["done"]), None)
    for i, r in enumerate(rows):
        r["current"] = i == cur
    return rows


def _paid_before_box(db):
    """กล่อง "เรื่องพัสดุที่ทำก่อนเริ่มใช้ระบบและจ่ายไปแล้ว" ด้านบนหน้าหลักพัสดุ (เฉพาะโรงเรียนที่เริ่มใช้กลางทาง)"""
    from app.services import paid_before as pb
    try:
        cut, rows = pb.pending(db)
    except Exception as e:  # noqa: BLE001  กล่องเสริม ไม่ควรทำให้หน้าหลักพัง
        print("[paid-before]", repr(e))
        cut, rows = None, []
    return {"pb_rows": rows, "pb_cutoff": cut, "pb_projects": pb.project_map(db, rows) if rows else {},
            "pb_date": pb.proc_date}


def _paid_in_system(db):
    from app.services.paid_before import paid_in_system
    return paid_in_system(db)


@router.get("/document/{doc_id}/download")
def document_download(doc_id: int, db: Session = Depends(get_db)):
    """ดาวน์โหลดไฟล์เอกสารที่เคยสร้างไว้ (ถ้าไฟล์ยังอยู่)"""
    doc = db.get(Document, doc_id)
    if not doc or not doc.file_path or not Path(doc.file_path).exists():
        # ไฟล์ถูกลบ/ย้าย ให้กลับไปหน้ารายละเอียดเพื่อสร้างใหม่
        ref = doc.procurement_id if doc else ""
        return RedirectResponse(f"/procurement/{ref}", status_code=303)
    return serve_generated(doc.file_path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.post("/procurement/{proc_id}/status")
def procurement_set_status(proc_id: int, status: str = Form(...),
                           ajax: str = Form(""), db: Session = Depends(get_db)):
    proc = db.get(Procurement, proc_id)
    if proc:
        proc.status = status; db.commit()
    if ajax:                              # เรียกจาก dropdown ในตาราง (ไม่ต้องเปลี่ยนหน้า)
        return Response(status_code=204)
    return RedirectResponse(f"/procurement/{proc_id}", status_code=303)


def _parse_date(s: str):
    """แปลงวันที่จากช่องกรอก (พ.ศ. วว/ดด/ปปปป) เป็น datetime"""
    return parse_be_date(s)


@router.post("/procurement/{proc_id}/update-refs")
async def procurement_update_refs(proc_id: int, request: Request, db: Session = Depends(get_db)):
    """แก้ไขเลขที่เอกสารและวันที่ภายหลัง (ใบสั่งซื้อ/จ้าง, คำสั่ง, วันที่ตรวจรับ ฯลฯ)"""
    from datetime import timedelta
    proc = db.get(Procurement, proc_id)
    if not proc:
        return RedirectResponse("/procurement", status_code=303)
    form = await request.form()

    # เลขที่เอกสาร (ข้อความ)
    proc.memo_no = (form.get("memo_no") or "").strip()
    proc.result_memo_no = (form.get("result_memo_no") or "").strip()
    proc.spec_memo_no = (form.get("spec_memo_no") or "").strip()
    _populate_tor_fields(proc, form)
    proc.inspect_memo_no = (form.get("inspect_memo_no") or "").strip()
    proc.command_no = (form.get("command_no") or "").strip()
    proc.order_no = (form.get("order_no") or "").strip()
    if "purchase_cmd_no" in form:            # ช่องนี้โชว์เฉพาะเรื่องที่มี กก.ซื้อ/จ้าง
        proc.purchase_cmd_no = (form.get("purchase_cmd_no") or "").strip()
    if "spec_cmd_no" in form:                # ช่องนี้โชว์เฉพาะเรื่องที่มี กก.กำหนดคุณลักษณะ
        proc.spec_cmd_no = (form.get("spec_cmd_no") or "").strip()

    # วันที่หลักของแต่ละเอกสาร
    rd = _parse_date(form.get("request_date"))
    if rd:
        proc.request_date = rd
    proc.spec_memo_date   = _parse_date(form.get("spec_memo_date"))
    proc.command_date     = _parse_date(form.get("command_date"))
    proc.result_memo_date = _parse_date(form.get("result_memo_date"))
    proc.quotation_no     = (form.get("quotation_no") or "").strip()
    proc.quotation_date   = _parse_date(form.get("quotation_date"))
    proc.winner_no        = (form.get("winner_no") or "").strip()
    proc.winner_date      = _parse_date(form.get("winner_date"))
    if "purchase_cmd_date" in form:
        proc.purchase_cmd_date = _parse_date(form.get("purchase_cmd_date"))
    if "spec_cmd_date" in form:
        proc.spec_cmd_date = _parse_date(form.get("spec_cmd_date"))
    proc.order_date       = _parse_date(form.get("order_date"))
    proc.inspect_date     = _parse_date(form.get("inspect_date"))

    # วันครบกำหนดส่งมอบ - ถ้าไม่ได้กรอกให้คำนวณอัตโนมัติจากวันที่ใบสั่ง + จำนวนวัน
    due = _parse_date(form.get("delivery_due_date"))
    if due:
        proc.delivery_due_date = due
    elif proc.order_date:
        proc.delivery_due_date = proc.order_date + timedelta(days=int(proc.delivery_days or 7))
    # วันที่ส่งมอบจริง (ใบส่งมอบงาน) - ถ้าเว้นว่างใช้วันครบกำหนดในเอกสารแทน
    proc.delivery_date = _parse_date(form.get("delivery_date"))

    # ค่าปรับ + ใบส่งของ (ตรวจรับ)
    proc.overdue_days = _to_int(form.get("overdue_days"), 0)
    proc.delivery_note_no = (form.get("delivery_note_no") or "").strip()
    proc.delivery_note_book = (form.get("delivery_note_book") or "").strip()

    _sync_proc_docnos(db, proc)

    db.commit()
    return RedirectResponse(f"/procurement/{proc_id}?saved=1", status_code=303)


@router.post("/procurement/{proc_id}/duplicate")
def procurement_duplicate(proc_id: int, db: Session = Depends(get_db)):
    """คัดลอกเรื่องเดิมเป็นฉบับร่างใหม่ (เลขบันทึกใหม่ ไม่ก๊อปเลข/วันที่เอกสารอื่น)"""
    src = db.get(Procurement, proc_id)
    if not src:
        return RedirectResponse("/procurement", status_code=303)
    fy = src.fiscal_year
    new = Procurement(
        fiscal_year=fy, memo_no=suggest_doc_no(db, "memo", fy),
        subject=(src.subject or "") + " (สำเนา)", project_name=src.project_name,
        department=src.department, purpose=src.purpose, proc_type=src.proc_type,
        method=src.method, budget_source=src.budget_source, price_ref_source=src.price_ref_source,
        total_amount=src.total_amount, delivery_days=src.delivery_days, penalty_rate=src.penalty_rate,
        vat_mode=src.vat_mode, order_signer=src.order_signer,
        inspection_mode=src.inspection_mode, vendor_id=src.vendor_id, status="ร่าง",
    )
    for it in src.items:
        new.items.append(ProcurementItem(name=it.name, quantity=it.quantity,
                                         unit=it.unit, unit_price=it.unit_price))
    for c in src.committees:
        nc = Committee(kind=c.kind, mode=c.mode)
        for m in c.members:
            nc.members.append(CommitteeMember(name=m.name, position=m.position, role=m.role, seq=m.seq))
        new.committees.append(nc)
    db.add(new)
    db.flush()
    # ผูกเลขกับเรื่องใหม่ (source/ref_id) ไม่งั้นทะเบียนจะมีเลขลอยที่แก้ชื่อ/ลบตามไม่ได้
    _sync_proc_docnos(db, new)
    db.commit()
    db.refresh(new)
    return RedirectResponse(f"/procurement/{new.id}/edit", status_code=303)


@router.post("/procurement/{proc_id}/delete")
def procurement_delete(proc_id: int, db: Session = Depends(get_db)):
    proc = db.get(Procurement, proc_id)
    if proc:
        remove_issued(db, "procurement", proc.id)   # ลบเลขในทะเบียนกลางให้ตรงกัน
        db.delete(proc); db.commit()
    return RedirectResponse("/procurement", status_code=303)


class DocGenError(Exception):
    pass


def _render_retry(fn):
    """ออกเอกสาร ถ้าเจอไฟล์ Word เสีย (เช่น ถูกเขียนทับพร้อมกันจากการกดซ้อน) ลองใหม่อีกครั้ง
    ถ้ายังไม่ได้ แจ้งผู้ใช้เป็นข้อความแทนหน้า error 500"""
    import zipfile
    for attempt in (1, 2):
        try:
            return fn()
        except zipfile.BadZipFile as e:
            if attempt == 2:
                try:
                    from app.services.error_alert import report_background
                    report_background("ออกเอกสารพัสดุ: ไฟล์ Word เสีย", e)
                except Exception:
                    pass
                raise DocGenError("ออกเอกสารไม่สำเร็จ เพราะไฟล์แม่แบบเอกสารเสียหาย "
                                  "ระบบแจ้งผู้ดูแลแล้ว ลองกดออกเอกสารใหม่อีกครั้งในอีกสักครู่") from e


def _doc_error_page(proc_id, msg):
    from html import escape
    return HTMLResponse(
        f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<div style="font-family:sans-serif;max-width:520px;margin:60px auto;padding:24px;border-radius:16px;
background:linear-gradient(135deg,#fff7ed,#fef2f2)"><h2 style="margin-top:0">ออกเอกสารไม่สำเร็จ</h2>
<p>{escape(msg)}</p><p><a href="/procurement/{int(proc_id)}">กลับไปหน้าเรื่องนี้</a></p></div>""",
        status_code=503)


@router.post("/procurement/{proc_id}/generate")
def procurement_generate(proc_id: int, doc_kind: str = Form(...), db: Session = Depends(get_db)):
    proc = db.get(Procurement, proc_id)
    if not proc or doc_kind not in AVAILABLE_KINDS:
        return RedirectResponse(f"/procurement/{proc_id}", status_code=303)
    try:
        file_path = _render_retry(lambda: render_document(doc_kind, proc, get_school(db)))
    except DocGenError as e:
        return _doc_error_page(proc_id, str(e))
    db.add(Document(procurement_id=proc.id, doc_kind=doc_kind, file_path=file_path))
    db.commit()
    return serve_generated(file_path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/procurement/{proc_id}/receipt-voucher")
def procurement_receipt_voucher(proc_id: int, db: Session = Depends(get_db)):
    """ใบสำคัญรับเงิน (ผู้ขาย/ผู้รับจ้าง ลงชื่อรับเงิน) - ดึงผู้ขาย/รายการ/วงเงินมาให้"""
    from app.services.receipt_voucher import render_receipt_voucher
    proc = db.get(Procurement, proc_id)
    if not proc:
        return RedirectResponse("/procurement", status_code=303)
    school = staff.school_for(proc, get_school(db))
    v = proc.vendor
    payee = (v.name if v else "") or ""
    payee_addr = (getattr(v, "address", "") or "").strip() if v else ""
    items = [(it.name, round((it.quantity or 0) * (it.unit_price or 0), 2)) for it in proc.items]
    if not items:
        items = [(proc.subject or "", round(float(proc.total_amount or 0), 2))]
    payer = (getattr(school, "finance_officer_name", "") or "").strip() \
        or (getattr(school, "director_name", "") or "").strip()
    path = render_receipt_voucher(
        school, payee=payee, payee_address=payee_addr, items=items,
        total=round(float(proc.total_amount or 0), 2), payer=payer,
        subject=(proc.order_no or proc.memo_no or str(proc.id)))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/procurement/{proc_id}/altdoc/{kind}")
def procurement_altdoc(proc_id: int, kind: str, db: Session = Depends(get_db)):
    """ออกเอกสารจัดซื้อวิธีพิเศษ (ว.804 / ว.119 ตาราง 1 / ว.119 ตาราง 2)"""
    from app.services.proc_alt_doc import RENDERERS
    from app.services.w119_doc import RENDERERS as W119_RENDERERS
    proc = db.get(Procurement, proc_id)
    renderer = RENDERERS.get(kind) or W119_RENDERERS.get(kind)
    if not proc or renderer is None:
        return RedirectResponse(f"/procurement/{proc_id}", status_code=303)
    school = staff.school_for(proc, get_school(db))
    file_path = renderer(proc, school)
    from app.services.approval import alt_docs, stamp_current
    if kind in alt_docs(proc):          # ผอ. อนุมัติเรื่องแบบพิเศษแล้ว แปะลายเซ็น + ติ๊ก เห็นชอบ/อนุมัติ
        stamp_current("proc_alt", proc.id, file_path, school.director_name or "", tick=("เห็นชอบ", "อนุมัติ"))
    db.add(Document(procurement_id=proc.id, doc_kind=_alt_label(proc, kind), file_path=file_path))
    db.commit()
    return serve_generated(file_path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# ---------------- ทะเบียน Excel ----------------
# เอกสารที่ "ไม่ติ๊กอัตโนมัติ" (ยังเลือกเองได้) แยกตามวงเงิน
# คำสั่งแต่งตั้งผู้ตรวจรับ ติ๊กเสมอ (ใช้บ่อยที่สุด)
EXCLUDE_SMALL = {"ประกาศผู้ชนะ"}   # วงเงิน ≤ เกณฑ์: ไม่ต้องประกาศผู้ชนะ
EXCLUDE_LARGE = set()
# ชุดเอกสาร กก.กำหนดคุณลักษณะ/TOR -> ติ๊กเฉพาะเรื่องที่กรอกรายชื่อ กก.คุณลักษณะไว้
SPEC_KINDS = {"แต่งตั้งกรรมการคุณลักษณะ", "คำสั่งแต่งตั้งกรรมการคุณลักษณะ",
              "รายละเอียดคุณลักษณะ(TOR)"}
# (คำสั่งแต่งตั้ง กก.ซื้อ/จ้าง ไม่ต้องจัดการที่นี่ - kinds_for ตัดทิ้งอยู่แล้วถ้าไม่มีรายชื่อ
#  ถ้ามีรายชื่อ = โผล่มาและติ๊กให้เลย)


# แผนที่ "การเบิกจ่าย" -> งบใน/นอก พรบ.รายจ่าย (e-GP)
_EGP_INPB = {"เงินงบประมาณ", "งบประมาณ", "เงินรายได้แผ่นดิน"}  # เงินในงบ พรบ.รายจ่าย

# คำนำหน้าชื่อที่พบบ่อย (เรียงยาว->สั้น เพื่อจับแบบ longest-match) สำหรับแยกคำนำหน้า/ชื่อ/สกุล
_NAME_PREFIXES = [
    "ว่าที่ร้อยตรีหญิง", "ว่าที่ร้อยตรี", "ว่าที่ร้อยเอก", "ว่าที่ร้อยโท", "ว่าที่พันตรี",
    "นางสาว", "นาง", "นาย", "ดร.", "ดร",
]


def _split_name(full: str) -> dict:
    """แยกชื่อเต็ม -> {prefix, first, last} สำหรับช่อง P1/P2/P3 ใน e-GP (เดาแบบง่าย แก้เองได้)"""
    full = (full or "").strip()
    prefix = ""
    for p in _NAME_PREFIXES:
        if full.startswith(p):
            prefix = p
            full = full[len(p):].strip()
            break
    parts = full.split()
    first = parts[0] if parts else ""
    last = " ".join(parts[1:]) if len(parts) > 1 else ""
    return {"prefix": prefix, "first": first, "last": last}


@router.get("/procurement/{proc_id}/egp", response_class=HTMLResponse)
def procurement_egp(proc_id: int, request: Request, db: Session = Depends(get_db)):
    """หน้า 'ช่วยกรอก e-GP' (copy-assist) - จัดข้อมูลเรื่องจัดซื้อให้คัดลอกไปวางลง e-GP ทีละช่อง/ทีละขั้นตอน
    อิงโครงสร้างจริงของ e-GP (จัดทำโครงการ + รายงานขอซื้อขอจ้าง + ผู้ค้า/ราคา)
    ไม่ยุ่งกับบัญชี/รหัสผ่าน e-GP และไม่ทำ autofill อัตโนมัติ"""
    proc = db.get(Procurement, proc_id)
    if not proc:
        return RedirectResponse("/procurement", status_code=303)
    school = staff.school_for(proc, get_school(db))
    src = (proc.budget_source or "").strip()
    in_pb = any(k in src for k in _EGP_INPB)   # เงินในงบ พรบ.รายจ่าย ?
    buy_word = "ซื้อ" if (proc.proc_type or "ซื้อ") == "ซื้อ" else "จ้าง"

    # เรียน = ตำแหน่งผู้บริหารตามที่ตั้งไว้ (ต่อชื่อหน่วยงานให้ถ้าตำแหน่งยังกลาง ๆ)
    sname = org_display(school)
    attn = head_title(school)

    # ผู้ลงนามในรายงานขอซื้อขอจ้าง = เจ้าหน้าที่พัสดุ (ผู้รายงาน) ถ้าไม่มีใช้หัวหน้าเจ้าหน้าที่
    signer = (school.officer_name or school.head_officer_name or "").strip()
    signer_pos = "เจ้าหน้าที่พัสดุ" if school.officer_name else "หัวหน้าเจ้าหน้าที่พัสดุ"

    egp = {
        "in_pb": in_pb,
        "buy_word": buy_word,                       # ซื้อ / จ้าง
        "school_name": sname,
        "attn": attn,                               # เรียน
        "report_subject": f"รายงานขอ{buy_word}",    # B2 เรื่อง
        "committee": "ไม่จัดทำ" if (proc.inspection_mode or "single") == "single" else "จัดทำ",
        "duration_text": f"{proc.delivery_days or 7} วัน",
        "signer_name": signer,
        "signer_pos": signer_pos,
        "signer_split": _split_name(signer),
        "owner_split": _split_name(proc.vendor.owner_name if proc.vendor else ""),
    }
    # คณะกรรมการ/ผู้ตรวจรับ (สำหรับช่อง "ชื่อผู้ตรวจรับ")
    inspect = next((c for c in proc.committees if c.kind == "inspect"), None)
    # e-GP ค้นหารายชื่อด้วย "ชื่อ" กับ "นามสกุล" แยกช่อง ถ้าวางชื่อเต็มจะหาไม่เจอ
    # จึงแยกไว้ให้คัดลอกทีละช่อง (คำนำหน้าเป็น dropdown ใน e-GP คัดลอกไม่ได้)
    inspectors = [dict(_split_name(m.name), name=m.name, role=m.role, position=m.position)
                  for m in (inspect.members if inspect else [])]
    return templates.TemplateResponse("egp_helper.html", {
        "request": request, "p": proc, "school": school,
        "vendor": proc.vendor, "items": proc.items,
        "budget_in_pb": in_pb, "egp": egp, "inspect": inspect,
        "inspectors": inspectors,
    })


@router.get("/procurement/{proc_id}/bundle", response_class=HTMLResponse)
def bundle_page(proc_id: int, request: Request, db: Session = Depends(get_db)):
    """หน้าเลือกเอกสารที่จะออกเป็นชุด (ติ๊กเลือกได้)"""
    proc = db.get(Procurement, proc_id)
    if not proc:
        return RedirectResponse("/procurement", status_code=303)
    school = get_school(db)
    threshold = school.doc_set_threshold or 5000
    is_large = (proc.total_amount or 0) > threshold
    # ติ๊กให้อัตโนมัติ = ทุกใบ ยกเว้นรายการที่ไม่จำเป็นตามวงเงิน (ยังเลือกเองได้)
    exclude = set(EXCLUDE_LARGE if is_large else EXCLUDE_SMALL)
    spec = next((c for c in proc.committees if c.kind == "spec"), None)
    if not (spec and spec.members):
        exclude |= SPEC_KINDS
    kinds = [{"name": k, "checked": k not in exclude} for k in kinds_for(proc)]
    # หนังสือรับรองหักภาษี ณ ที่จ่าย ให้เห็นในรายการเสมอ จะได้รู้ว่ามีใบนี้ให้ออก
    # แต่ถ้ายังไม่ได้ตั้งอัตราหักไว้ ออกไม่ได้ (จะได้ใบเปล่า) จึงล็อกไว้พร้อมบอกวิธีแก้
    if WHT_KIND not in {k["name"] for k in kinds}:
        kinds.append({"name": WHT_KIND, "checked": False,
                      "blocked": "ยังไม่ได้ตั้งอัตราภาษีหัก ณ ที่จ่ายของเรื่องนี้"})
    return templates.TemplateResponse("bundle.html", {
        "request": request, "p": proc, "kinds": kinds,
        "is_large": is_large, "threshold": threshold,
    })


@router.post("/procurement/{proc_id}/bundle")
async def bundle_generate(proc_id: int, request: Request, db: Session = Depends(get_db)):
    """สร้างเอกสารทุกใบที่เลือก แล้วรวมเป็นไฟล์ .docx เดียว (แต่ละใบขึ้นหน้าใหม่)"""
    proc = db.get(Procurement, proc_id)
    if not proc:
        return RedirectResponse("/procurement", status_code=303)
    form = await request.form()
    # คงลำดับตาม AVAILABLE_KINDS (ขั้นตอนเอกสาร) ไม่ใช่ลำดับที่ติ๊ก
    chosen = set(form.getlist("kinds"))
    selected = [k for k in kinds_for(proc) if k in chosen]
    if not selected:
        return RedirectResponse(f"/procurement/{proc_id}/bundle", status_code=303)

    school = get_school(db)
    try:
        out_path = _render_retry(lambda: render_bundle(selected, proc, school))
    except DocGenError as e:
        return _doc_error_page(proc_id, str(e))
    db.add(Document(procurement_id=proc.id,
                    doc_kind=f"ชุดเอกสาร ({len(selected)} ใบ)", file_path=out_path))
    db.commit()

    # เสิร์ฟจากหน่วยความจำ + Content-Disposition แบบ RFC 5987 (รองรับชื่อไฟล์ไทยบนเซิร์ฟเวอร์)
    return serve_generated(out_path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/register.xlsx")
def download_register(db: Session = Depends(get_db), year: int | None = None,
                      kind: str = "all"):
    """ดาวน์โหลดทะเบียนคุม Excel - kind: all / buy (จัดซื้อ) / hire (จัดจ้าง)
    แยกเล่มจัดซื้อ-จัดจ้างตามระเบียบพัสดุ"""
    fy = year or current_fiscal_year()
    query = db.query(Procurement).filter(Procurement.fiscal_year == fy)
    if kind == "buy":
        query = query.filter(Procurement.proc_type == "ซื้อ")
    elif kind == "hire":
        query = query.filter(Procurement.proc_type == "จ้าง")
    procurements = sorted(query.all(), key=_order_sort_key)   # เรียงตามเลขใบสั่ง น้อย->มาก
    path = export_register(procurements, fy, kind=kind)
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.get("/summary.xlsx")
def download_monthly_summary(db: Session = Depends(get_db), year: int | None = None):
    """ดาวน์โหลดแบบ สขร.1 (สรุปผลการจัดซื้อจัดจ้างรายเดือน) แยกชีตตามเดือน"""
    from app.services.register_export import export_monthly_summary
    fy = year or current_fiscal_year()
    procurements = db.query(Procurement).filter(Procurement.fiscal_year == fy).all()
    school = get_school(db)
    path = export_monthly_summary(procurements, fy, school_name=(school.name if school else ""))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ============================================================
# เฟส 3.1 - ทะเบียนครุภัณฑ์ + ค่าเสื่อมราคา
# ============================================================
_XLSX_MT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ============================================================
# โครงการ / แผนปฏิบัติการ (งบรายปี + ใช้จริง + ประวัติการปรับงบ)
# ============================================================
def _plan_years(db, cur):
    # ปีที่มีโครงการอยู่จริง + ช่วงปีรอบ ๆ ปีปัจจุบัน (ย้อนหลัง 3 ปี ถึงปีหน้า) ให้เลือกล่วงหน้าได้
    ys = {r[0] for r in db.query(Project.plan_year).distinct() if r[0]}
    ys.update(range(cur - 3, cur + 2))
    return sorted(ys, reverse=True)


@router.get("/projects", response_class=HTMLResponse)
def projects_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    from app.services.finance_setup import setup_steps as finance_setup_steps, project_steps as project_setup_steps
    from app.models import ProjectFunding
    can_fin = _can_finance(request)
    school = get_school(db)
    cur = year or current_plan_year(school)
    rows = db.query(Project).filter(Project.plan_year == cur).order_by(Project.name).all()
    # โครงการเดิมที่ยังไม่ระบุปี (ก่อนมีโมดูลนี้) แสดงให้กำหนดปีได้ เมื่อดูปีปัจจุบัน
    legacy = []
    if cur == current_plan_year(school):
        legacy = db.query(Project).filter(Project.plan_year.is_(None)).order_by(Project.name).all()
    return templates.TemplateResponse("projects.html", {
        "request": request, "school": school, "rows": rows, "legacy": legacy,
        # ช่องค้นหาโครงการ: ค้นได้ทุกปี (ปีที่เปิดอยู่ขึ้นก่อน)
        "find_list": [{"id": x.id, "name": x.name, "year": x.plan_year or "", "resp": x.responsible or ""}
                      for x in db.query(Project).order_by(Project.plan_year.desc(), Project.name)],
        "fiscal_year": cur, "year_label": plan_year_label(school,cur),
        "years": _plan_years(db, cur),
        "departments": db.query(Department).order_by(Department.name).all(),
        "total_budget": sum(project_budget(p) for p in rows),
        "total_spent": sum(project_spent(p) for p in rows),
        # โรงเรียนที่เพิ่งมาใช้: มีโครงการแล้วแต่ยังไม่มีรายจ่ายและยังไม่เคยตั้งยอด
        "suggest_start": bool(rows) and not any(project_spent(p) for p in rows),
        "suggest_next": _suggest_next_year(db, cur, rows),
        # โรงเรียนที่เคยจัดสรรเงินให้โครงการ (เลิกใช้แล้ว) เห็นการ์ดแจ้งครั้งเดียว
        "had_alloc": db.query(ProjectFunding.id).first() is not None,
        "realign_n": len(_realign_rows(db, cur)),
        "can_finance": can_fin,
        "setup": (finance_setup_steps(db, cur + (1 if plan_year_label(school, cur) == "ปีการศึกษา" else 0), school, selected_plan_year=cur) if can_fin
                  else project_setup_steps(db, cur, plan_year_label(school, cur))),
    })


def _can_finance(request) -> bool:
    """ผู้ใช้คนนี้เข้างานการเงินได้ไหม (โรงเรียนเปิดงานการเงิน และบัญชีได้รับสิทธิ์) ตรงกับที่ main.py กั้น"""
    from app.accounts import can_use_module
    from app.modules import parse_modules
    sess = request.session
    if not can_use_module(sess.get("tid"), "finance"):
        return False
    return bool(sess.get("owner")) or "finance" in parse_modules(sess.get("mods") or "")


def _suggest_next_year(db, year, rows) -> str:
    """ใกล้สิ้นปีแผน (เหลือไม่เกิน 60 วัน หรือเลยแล้ว) และปีถัดไปยังไม่มีโครงการ -> ชวนยกโครงการ

    คืน "" = ไม่ต้องชวน · "near" = ใกล้สิ้นปี · "ended" = สิ้นปีไปแล้ว (คำบนการ์ดต่างกัน)
    """
    if not rows or db.query(Project).filter(Project.plan_year == year + 1).count():
        return ""
    try:
        _mode, end = _plan_mode(db, year)
    except Exception:
        return ""
    now = datetime.now()
    if now > end + timedelta(days=1):
        return "ended"
    return "near" if now >= end - timedelta(days=60) else ""


def _project_rows(db, year):
    """โครงการของปีนั้น + สรุปงบ/การใช้จ่าย (ใช้ร่วมกันทั้ง Word และ Excel)"""
    from app.services.project_summary import build_rows
    projects = db.query(Project).filter(Project.plan_year == year).order_by(Project.name).all()
    return build_rows(db, projects)


@router.get("/projects/summary.docx")
def project_summary_docx(db: Session = Depends(get_db), year: int | None = None,
                         detail: int = 1):
    """รายงานสรุปการใช้งบประมาณรายโครงการ (Word) - แนบรายการงานด้วยถ้า detail=1"""
    from app.services.project_summary import render_project_summary
    school = get_school(db)
    cur = year or current_plan_year(school)
    path = render_project_summary(school, cur, plan_year_label(school,cur),
                                  _project_rows(db, cur), detail=bool(detail))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/projects/summary.xlsx")
def project_summary_xlsx(db: Session = Depends(get_db), year: int | None = None):
    """รายงานสรุปการใช้งบประมาณรายโครงการ (Excel) - ชีตสรุป + ชีตรายการทั้งหมด"""
    from app.services.project_summary import export_project_summary
    school = get_school(db)
    cur = year or current_plan_year(school)
    path = export_project_summary(school, cur, plan_year_label(school,cur), _project_rows(db, cur))
    return serve_generated(path, _XLSX_MT)


@router.post("/projects")
def project_add(db: Session = Depends(get_db), name: str = Form(...), budget: str = Form("0"),
                responsible: str = Form(""), plan_year: str = Form("")):
    py = _to_int(plan_year, current_plan_year(get_school(db)))
    if name.strip():
        db.add(Project(name=name.strip(), budget=_to_float(budget, 0.0),
                       responsible=responsible.strip(), plan_year=py, active=True))
        db.commit()
    return RedirectResponse(f"/projects?year={py}", status_code=303)


def _parse_projects_xlsx(content: bytes) -> list[dict]:
    """อ่านไฟล์ Excel โครงการ คืนค่า [{name, budget, responsible}] (รองรับมีหัวตาราง/ไม่มี)"""
    from openpyxl import load_workbook
    import io as _io
    wb = load_workbook(_io.BytesIO(content), data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []
    header = [str(c or "").strip() for c in rows[0]]

    def find(*keys):
        for i, h in enumerate(header):
            if any(k in h for k in keys):
                return i
        return None

    ci_name = find("ชื่อโครงการ", "โครงการ", "ชื่อ")
    ci_budget = find("งบประมาณ", "งบ", "จำนวนเงิน", "วงเงิน")
    ci_resp = find("ผู้รับผิดชอบ", "รับผิดชอบ", "ฝ่าย")
    has_header = ci_name is not None
    if not has_header:
        ci_name, ci_budget, ci_resp = 0, 1, 2
    data = rows[1:] if has_header else rows
    out = []
    for r in data:
        if not r:
            continue
        def cell(i):
            return r[i] if (i is not None and i < len(r) and r[i] is not None) else None
        name = str(cell(ci_name)).strip() if cell(ci_name) is not None else ""
        if not name:
            continue
        b = cell(ci_budget)
        budget = _to_float(str(b).replace(",", ""), 0.0) if b is not None else 0.0
        resp = str(cell(ci_resp)).strip() if cell(ci_resp) is not None else ""
        out.append({"name": name, "budget": budget, "responsible": resp})
    return out


@router.get("/projects/import", response_class=HTMLResponse)
def projects_import_form(request: Request, db: Session = Depends(get_db)):
    school = get_school(db)
    cur = current_plan_year(school)
    return templates.TemplateResponse("projects_import.html", {
        "request": request, "school": school, "rows": None,
        "year_label": plan_year_label(school), "years": _plan_years(db, cur),
        "fiscal_year": cur,
    })


@router.get("/projects/import/template.xlsx")
def projects_import_template():
    from openpyxl import Workbook
    import tempfile
    wb = Workbook(); ws = wb.active; ws.title = "โครงการ"
    ws.append(["ชื่อโครงการ", "งบประมาณ", "ฝ่าย/ผู้รับผิดชอบ"])
    ws.append(["โครงการพัฒนาการเรียนการสอน", 50000, "ฝ่ายบริหารงานวิชาการ"])
    ws.append(["โครงการกีฬาสี", 20000, "ฝ่ายบริหารงานทั่วไป"])
    for col, w in (("A", 40), ("B", 16), ("C", 28)):
        ws.column_dimensions[col].width = w
    path = Path(tempfile.gettempdir()) / "ตัวอย่างนำเข้าโครงการ.xlsx"
    wb.save(path)
    return serve_generated(path, _XLSX_MT)


@router.post("/projects/import")
async def projects_import_preview(request: Request, db: Session = Depends(get_db),
                                  file: UploadFile = File(...), plan_year: str = Form("")):
    school = get_school(db)
    py = _to_int(plan_year, current_plan_year(school))
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        return RedirectResponse("/projects/import?err=type", status_code=303)
    content = await file.read()
    try:
        rows = _parse_projects_xlsx(content)
    except Exception:
        return RedirectResponse("/projects/import?err=read", status_code=303)
    import json
    # ทำเครื่องหมายแถวที่ชื่อซ้ำกับโครงการเดิมในปีเดียวกัน (จะอัปเดตงบ ไม่สร้างซ้ำ)
    existing = {p.name for p in db.query(Project).filter(Project.plan_year == py).all()}
    for r in rows:
        r["dup"] = r["name"] in existing
    n_update = sum(1 for r in rows if r["dup"])
    return templates.TemplateResponse("projects_import.html", {
        "request": request, "school": school, "rows": rows,
        "year_label": plan_year_label(school), "fiscal_year": py,
        "years": _plan_years(db, py), "payload": json.dumps(rows, ensure_ascii=False),
        "total_budget": sum(r["budget"] for r in rows),
        "n_update": n_update, "n_new": len(rows) - n_update,
    })


@router.post("/projects/import/confirm")
def projects_import_confirm(db: Session = Depends(get_db),
                            payload: str = Form(""), plan_year: str = Form("")):
    import json
    py = _to_int(plan_year, current_plan_year(get_school(db)))
    try:
        rows = json.loads(payload or "[]")
    except Exception:
        rows = []
    # โครงการเดิมในปีนี้ (ไว้เช็คชื่อซ้ำ -> อัปเดตงบแทนสร้างใหม่)
    existing = {p.name: p for p in db.query(Project).filter(Project.plan_year == py).all()}
    added = updated = 0
    for r in rows:
        name = (r.get("name") or "").strip()
        if not name:
            continue
        budget = _to_float(str(r.get("budget", 0)), 0.0)
        resp = (r.get("responsible") or "").strip()
        if name in existing:
            p = existing[name]
            p.budget = budget
            if resp:
                p.responsible = resp
            updated += 1
        else:
            p = Project(name=name, budget=budget, responsible=resp,
                        plan_year=py, active=True)
            db.add(p)
            existing[name] = p
            added += 1
    db.commit()
    return RedirectResponse(f"/projects?year={py}&added={added}&updated={updated}", status_code=303)


def _start_rows(db, year):
    """แถวของหน้าตั้งยอดตั้งต้น: งบ / ใช้ในระบบ / ใช้ก่อนใช้ระบบ / เหลือตอนนี้ ของแต่ละโครงการ"""
    from app.services.budget import project_spent_in_system
    out = []
    for p in (db.query(Project).filter(Project.plan_year == year, Project.active == True)  # noqa: E712
              .order_by(Project.name).all()):
        b = round(project_budget(p), 2)
        used = round(project_spent_in_system(p), 2)
        before = round(float(p.spent_before or 0), 2)
        out.append({"p": p, "budget": b, "used": used, "before": before,
                    "remain": round(b - used - before, 2), "room": round(b - used, 2)})
    return out


def _realign_rows(db, year):
    from app.services.project_realign import find
    try:
        return find(db, year)
    except Exception as e:  # noqa: BLE001  ตรวจไม่ได้ไม่ควรทำให้หน้าโครงการพัง
        print("[realign]", e)
        return []


@router.get("/projects/realign", response_class=HTMLResponse)
def projects_realign_page(request: Request, db: Session = Depends(get_db), year: int | None = None,
                          done: str = "", created: str = "", err: str = ""):
    """เรื่องที่ลงวันที่นอกช่วงปีของแผน แต่หักงบโครงการปีนี้ -> ย้ายไปโครงการชื่อเดียวกันของปีที่ถูกต้อง (ตรวจก่อนยืนยัน)"""
    from app.services import project_realign as pr
    school = get_school(db)
    cur = year or current_plan_year(school)
    rows = pr.find(db, cur)
    tg = pr.targets(db, rows)
    start, end = pr.plan_range(db, cur)
    for r in rows:
        r["target"] = tg.get(((r["project"].name or "").strip(), r["target_year"]))
    return templates.TemplateResponse("projects_realign.html", {
        "request": request, "school": school, "year": cur, "year_label": plan_year_label(school, cur),
        "years": _plan_years(db, cur), "rows": rows, "token": pr.token(rows), "start": start, "end": end,
        "kind_label": pr.KIND_LABEL, "total": round(sum(r["amount"] for r in rows), 2),
        "n_new": sum(1 for v in tg.values() if v is None),
        "done": done, "created": created, "err": err,
    })


@router.post("/projects/realign")
def projects_realign_save(db: Session = Depends(get_db), year: str = Form(""), token: str = Form("")):
    from urllib.parse import quote
    from app.services.project_realign import apply
    y = _to_int(year, current_plan_year(get_school(db)))
    try:
        res = apply(db, y, token)
    except ValueError as e:
        db.rollback()
        return RedirectResponse(f"/projects/realign?year={y}&err=" + quote(str(e)), status_code=303)
    return RedirectResponse(f"/projects/realign?year={y}&done={res['moved']}&created={res['created']}", status_code=303)


@router.get("/projects/start", response_class=HTMLResponse)
def projects_start_page(request: Request, db: Session = Depends(get_db), year: int | None = None,
                        err: str = "", saved: str = ""):
    """ตั้งยอดตั้งต้นสำหรับโรงเรียนที่เริ่มใช้ระบบกลางปี

    ถามโครงการละข้อเดียวว่า "ตอนนี้เหลืองบกี่บาท" แล้วระบบคำนวณเองว่าใช้ไปก่อนเริ่มใช้ระบบเท่าไร
    ผู้ใช้ไม่ต้องเข้าใจศัพท์บัญชี และไม่ต้องย้อนลงรายการจ่ายทีละรายการ
    """
    school = get_school(db)
    cur = year or current_plan_year(school)
    rows = _start_rows(db, cur)
    return templates.TemplateResponse("projects_start.html", {
        "request": request, "school": school, "year": cur, "year_label": plan_year_label(school, cur),
        "years": _plan_years(db, cur), "rows": rows, "err": err, "saved": saved,
    })


@router.post("/projects/start")
async def projects_start_save(request: Request, db: Session = Depends(get_db)):
    """บันทึกยอดตั้งต้น: ใช้ไปก่อนเริ่มใช้ระบบ = งบ - ใช้ในระบบแล้ว - เหลือตอนนี้

    ช่องที่เว้นว่างไม่แตะ · กรอก "เหลือ" เท่ากับงบที่ยังไม่ได้ใช้ในระบบ = ล้างยอดตั้งต้นทิ้ง
    """
    from urllib.parse import quote
    form = await request.form()
    year = _to_int(form.get("year"), current_plan_year(get_school(db)))
    rows = {r["p"].id: r for r in _start_rows(db, year)}
    bad, changed = [], 0
    for key, raw in form.items():
        if not key.startswith("remain_"):
            continue
        txt = str(raw or "").replace(",", "").strip()
        if not txt:
            continue
        pid = _to_int(key[len("remain_"):], 0)
        r = rows.get(pid)
        if r is None:
            continue
        try:
            remain = round(float(txt), 2)
        except ValueError:
            bad.append(f"{r['p'].name}: กรอกเป็นตัวเลข"); continue
        if remain < 0:
            bad.append(f"{r['p'].name}: ยอดเหลือติดลบไม่ได้"); continue
        if remain > r["room"]:
            bad.append(f"{r['p'].name}: เหลือได้ไม่เกิน {r['room']:,.2f} บาท "
                       f"(งบ {r['budget']:,.2f} หักที่ใช้ในระบบแล้ว {r['used']:,.2f})"); continue
        before = round(r["room"] - remain, 2)
        if before != r["before"]:
            r["p"].spent_before = before
            r["p"].spent_before_at = datetime.now() if before > 0 else None
            changed += 1
    if bad:
        db.rollback()
        return RedirectResponse(f"/projects/start?year={year}&err=" + quote(" ".join(bad)), status_code=303)
    db.commit()
    return RedirectResponse(f"/projects/start?year={year}&saved={changed}", status_code=303)


def _plan_mode(db, year):
    """โหมดของแผนปีนั้น (ใช้ค่าที่บันทึกไว้ในแผน ถ้าไม่มีใช้ค่าตั้งค่าโรงเรียน)"""
    from app.models import PlanBudget
    saved = db.query(PlanBudget).filter_by(year=year).first()
    if saved:
        return saved.mode, saved.end_date
    from app.services.plan_funding import defaults
    mode = getattr(get_school(db), "project_year_mode", "budget") or "budget"
    return mode, defaults(year, mode)[1]


def _next_year_rows(db, year):
    """โครงการของปี year พร้อมบอกว่ามีชื่อเดียวกันในปีถัดไปแล้วหรือยัง (กันสร้างซ้ำ)"""
    nxt = {(n or "").strip() for (n,) in db.query(Project.name).filter(Project.plan_year == year + 1)}
    out = []
    for p in db.query(Project).filter(Project.plan_year == year).order_by(Project.name).all():
        b = round(project_budget(p), 2)
        sp = round(project_spent(p), 2)
        out.append({"p": p, "budget": b, "spent": sp, "left": round(b - sp, 2),
                    "exists": (p.name or "").strip() in nxt})
    return out


@router.get("/projects/next-year", response_class=HTMLResponse)
def projects_next_year_page(request: Request, db: Session = Depends(get_db), year: int | None = None,
                            err: str = ""):
    """ปิดปีแผน: ยกโครงการที่ทำต่อไปปีถัดไป + บอกขั้นเรื่องเงินที่เหลือ

    เรื่องเงินมีของเดิมอยู่แล้ว (ยกยอดเงินในหน้าหลักการเงิน และนำเงินเหลือเข้าแผนใหม่ที่หน้างบประมาณ
    ที่ใช้จัดทำแผน) หน้านี้จึงทำเฉพาะส่วนที่ยังไม่มี คือยกโครงการ แล้วชี้ทางไปส่วนเงินตามลำดับ
    """
    from app.models import AccountOpening, FinanceAccount
    school = get_school(db)
    cur = year or current_plan_year(school)
    mode, _end = _plan_mode(db, cur)
    rows = _next_year_rows(db, cur)
    n_acc = db.query(FinanceAccount).count()
    carried = bool(n_acc) and db.query(AccountOpening).filter_by(fiscal_year=cur + 1).count() >= n_acc
    return templates.TemplateResponse("projects_next_year.html", {
        "request": request, "school": school, "year": cur, "next": cur + 1, "mode": mode,
        "year_label": plan_year_label(school, cur), "years": _plan_years(db, cur), "rows": rows,
        "carried": carried, "n_acc": n_acc, "err": err,
        "total_budget": round(sum(r["budget"] for r in rows), 2),
        "total_spent": round(sum(r["spent"] for r in rows), 2),
    })


@router.post("/projects/next-year")
async def projects_next_year_save(request: Request, db: Session = Depends(get_db)):
    """สร้างโครงการปีถัดไปจากโครงการที่ติ๊กไว้ ใช้ชื่อและฝ่ายเดิม งบตามที่กรอก

    ไม่ยกยอดใช้ไป ยอดตั้งต้น การปรับงบ หรือการจัดสรรเงินไปด้วย เพราะปีใหม่เริ่มนับใหม่
    ชื่อที่มีในปีถัดไปแล้วข้าม (กดซ้ำได้ไม่สร้างซ้ำ)
    """
    from urllib.parse import quote
    form = await request.form()
    year = _to_int(form.get("year"), current_plan_year(get_school(db)))
    rows = {r["p"].id: r for r in _next_year_rows(db, year)}
    picked = {_to_int(v, 0) for v in form.getlist("copy")}
    bad, made = [], 0
    for pid in picked:
        r = rows.get(pid)
        if r is None or r["exists"]:
            continue
        txt = str(form.get(f"budget_{pid}") or "").replace(",", "").strip()
        try:
            budget = round(float(txt), 2) if txt else 0.0
        except ValueError:
            bad.append(f"{r['p'].name}: งบต้องเป็นตัวเลข"); continue
        if budget < 0:
            bad.append(f"{r['p'].name}: งบติดลบไม่ได้"); continue
        db.add(Project(name=r["p"].name, budget=budget, responsible=r["p"].responsible or "",
                       plan_year=year + 1, active=True))
        made += 1
    if bad:
        db.rollback()
        return RedirectResponse(f"/projects/next-year?year={year}&err=" + quote(" ".join(bad)), status_code=303)
    db.commit()
    return RedirectResponse(f"/projects?year={year + 1}&copied={made}&from={year}", status_code=303)


@router.get("/projects/years", response_class=HTMLResponse)
def projects_years(request: Request, db: Session = Depends(get_db), year: int | None = None):
    """จัดการปีของโครงการ: เลือกหลายโครงการ ดูผลก่อนย้ายไปปีอื่น"""
    school = get_school(db)
    cur = year or current_plan_year(school)
    rows = db.query(Project).filter(Project.plan_year == cur).order_by(Project.name).all()
    return templates.TemplateResponse("projects_years.html", {
        "request": request, "school": school, "rows": rows, "fiscal_year": cur,
        "year_label": plan_year_label(school, cur), "years": _plan_years(db, cur),
        "legacy": db.query(Project).filter(Project.plan_year.is_(None)).order_by(Project.name).all(),
    })


@router.post("/projects/move-year")
async def projects_move_year(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    py = _to_int(form.get("plan_year"), 0)
    src = _to_int(form.get("from_year"), 0)
    ids = [_to_int(x, 0) for x in form.getlist("pid")]
    n = 0
    if py:
        for p in db.query(Project).filter(Project.id.in_([i for i in ids if i])).all():
            p.plan_year = py; n += 1
        db.commit()
    return RedirectResponse(f"/projects/years?year={src or py}&moved={n}&to={py}", status_code=303)


@router.get("/projects/{pid}", response_class=HTMLResponse)
def project_detail(pid: int, request: Request, db: Session = Depends(get_db), err: str = ""):
    p = db.get(Project, pid)
    if not p:
        return RedirectResponse("/projects", status_code=303)
    from app.services.budget import project_procurements
    procs = project_procurements(p)
    # บันทึกขอเบิกที่ทำจากเรื่องจัดซื้อ แสดงอยู่ในแถวเรื่องจัดซื้อแล้ว ไม่ขึ้นซ้ำเป็น "เบิกค่าอื่น"
    # (ตรงกับยอดในงบโครงการ project_money_summary และรายงานโครงการ)
    disb = (db.query(DisburseMemo).filter(DisburseMemo.project_id == pid,
                                          DisburseMemo.procurement_id.is_(None))
            .order_by(DisburseMemo.id.desc()).all())
    next_seq = max([r.seq or 0 for r in p.revisions], default=0) + 1
    from app.services.project_activity import activity_groups
    from app.services.budget import project_loans
    groups = activity_groups(db, p, procs, disb, project_loans(p, db))
    reports = (db.query(ProjectReport).filter_by(project_id=pid)
               .order_by(ProjectReport.date_start.is_(None), ProjectReport.date_start,
                         ProjectReport.id).all())
    from app.services.finance_setup import project_detail_steps
    from app.services.approval import box as ap_box
    return templates.TemplateResponse("project_detail.html", {
        "request": request, "school": get_school(db), "p": p, "reports": reports,
        "ap_box": ap_box(db, "project", p.id, f"/projects/{p.id}#approval"),
        "setup": project_detail_steps(p, procs, disb, reports),
        "procs": procs, "disb": disb, "next_seq": next_seq, "err": err, "groups": groups,
        "can_finance": _can_finance(request),
        "year_label": plan_year_label(get_school(db),p.plan_year),
        "departments": db.query(Department).order_by(Department.name).all(),
        "years": _plan_years(db, p.plan_year or current_plan_year(get_school(db))),
    })


def _budget_saved_redirect(p):
    return RedirectResponse(f"/projects/{p.id}?saved=1", status_code=303)


def _budget_err(pid: int, msg: str):
    from urllib.parse import quote
    return RedirectResponse(f"/projects/{pid}?err=" + quote(msg), status_code=303)


@router.post("/projects/{pid}/revise")
def project_revise(pid: int, db: Session = Depends(get_db), amount: str = Form("0"),
                   date: str = Form(""), reason: str = Form("")):
    p = db.get(Project, pid)
    if not p:
        return RedirectResponse("/projects", status_code=303)
    value = _to_float(amount, 0.0)
    seq = max([r.seq or 0 for r in p.revisions], default=0) + 1
    db.add(ProjectBudgetRevision(project_id=pid, seq=seq, amount=value,
                                 date=parse_be_date(date) or datetime.now(), reason=reason.strip()))
    db.commit()
    return _budget_saved_redirect(p)


@router.post("/projects/{pid}/set-budget")
def project_set_budget(pid: int, db: Session = Depends(get_db), amount: str = Form("")):
    """ใส่หรือแก้งบโครงการตรง ๆ (งบตั้งต้น) ได้เฉพาะโครงการที่ยังไม่เคยปรับงบ

    เดิมฟอร์มแก้ไขโครงการไม่มีช่องงบ ทางเดียวคือ "ปรับงบ ครั้งที่ 1" ซึ่งบันทึกเป็นการปรับงบ
    ทั้งที่แค่ใส่งบครั้งแรกหรือแก้ที่พิมพ์ผิด · เมื่อเคยปรับงบแล้วต้องใช้หัวข้อปรับงบ เพื่อเก็บประวัติ
    """
    p = db.get(Project, pid)
    if not p:
        return RedirectResponse("/projects", status_code=303)
    if p.revisions:
        return _budget_err(pid, "โครงการนี้เคยปรับงบแล้ว เปลี่ยนงบที่หัวข้อปรับงบ เพื่อเก็บประวัติ")
    try:
        value = round(float(str(amount).replace(",", "").strip()), 2)
    except ValueError:
        return _budget_err(pid, "งบต้องเป็นตัวเลข")
    if value < 0:
        return _budget_err(pid, "งบติดลบไม่ได้")
    p.budget = value
    db.commit()
    return _budget_saved_redirect(p)


@router.post("/projects/{pid}/update")
def project_update(pid: int, db: Session = Depends(get_db), name: str = Form(...),
                   responsible: str = Form(""), plan_year: str = Form(""), active: str = Form("")):
    p = db.get(Project, pid)
    if p:
        p.name = name.strip()
        p.responsible = responsible.strip()
        p.plan_year = _to_int(plan_year, p.plan_year)
        p.active = (active == "1")
        db.commit()
    return RedirectResponse(f"/projects/{pid}?saved=1", status_code=303)


@router.post("/projects/{pid}/set-year")
def project_set_year(pid: int, db: Session = Depends(get_db),
                     plan_year: str = Form(""), back: str = Form("")):
    """เปลี่ยนปีของโครงการเดียว (จากตารางหรือหน้ารายละเอียด)"""
    p = db.get(Project, pid)
    if p:
        p.plan_year = _to_int(plan_year, p.plan_year)
        db.commit()
        py = p.plan_year
    else:
        py = current_plan_year(get_school(db))
    return RedirectResponse(back or f"/projects?year={py}", status_code=303)


@router.post("/projects/{pid}/set-responsible")
def project_set_responsible(pid: int, db: Session = Depends(get_db),
                            responsible: str = Form(""), back: str = Form("")):
    """เปลี่ยนฝ่าย/ผู้รับผิดชอบของโครงการเดียว (เรียกแบบ AJAX จากตาราง ไม่ reload หน้า)"""
    p = db.get(Project, pid)
    if p:
        p.responsible = responsible.strip()
        db.commit()
    # back มีค่า = ฟอร์มแบบเดิม (ไม่มี JS) ให้ redirect; ปกติเรียกผ่าน fetch ตอบ 204
    if back:
        return RedirectResponse(back, status_code=303)
    return Response(status_code=204)


@router.post("/projects/assign-year")
def projects_assign_year(db: Session = Depends(get_db),
                         plan_year: str = Form(""), only_legacy: str = Form("1")):
    """กำหนดปีให้หลายโครงการพร้อมกัน (ค่าเริ่มต้น = เฉพาะที่ยังไม่ระบุปี)"""
    py = _to_int(plan_year, current_plan_year(get_school(db)))
    q = db.query(Project)
    if only_legacy == "1":
        q = q.filter(Project.plan_year.is_(None))
    for p in q.all():
        p.plan_year = py
    db.commit()
    return RedirectResponse(f"/projects?year={py}", status_code=303)


@router.post("/projects/{pid}/delete")
def project_delete(pid: int, db: Session = Depends(get_db)):
    p = db.get(Project, pid)
    if p:
        from app.services.plan_funding import drop_project
        drop_project(db, p)
        for a in db.query(ProjectActivity).filter_by(project_id=p.id).all():
            _unlink_activity(db, a.id); db.delete(a)
        py = p.plan_year
        db.delete(p); db.commit()
        return RedirectResponse(f"/projects?year={py}" if py else "/projects", status_code=303)
    return RedirectResponse("/projects", status_code=303)


# ---------------- กิจกรรมในโครงการ ----------------
def _unlink_activity(db, aid):
    db.query(Procurement).filter_by(activity_id=aid).update({"activity_id": None})
    db.query(DisburseMemo).filter_by(activity_id=aid).update({"activity_id": None})


@router.post("/projects/{pid}/activities")
def project_activity_add(pid: int, db: Session = Depends(get_db), name: str = Form(""), budget: str = Form("")):
    p = db.get(Project, pid)
    if p and name.strip():
        seq = max([a.seq or 0 for a in db.query(ProjectActivity).filter_by(project_id=pid)], default=0) + 1
        db.add(ProjectActivity(project_id=pid, name=name.strip()[:200], budget=max(_to_float(budget, 0.0), 0), seq=seq))
        db.commit()
    return RedirectResponse(f"/projects/{pid}#activities", status_code=303)


@router.post("/projects/{pid}/activities/{aid}/update")
def project_activity_update(pid: int, aid: int, db: Session = Depends(get_db), name: str = Form(""), budget: str = Form("")):
    a = db.get(ProjectActivity, aid)
    if a and a.project_id == pid and name.strip():
        a.name = name.strip()[:200]; a.budget = max(_to_float(budget, 0.0), 0)
        db.commit()
    return RedirectResponse(f"/projects/{pid}#activities", status_code=303)


@router.post("/projects/{pid}/assign")
def project_activity_assign(pid: int, db: Session = Depends(get_db), kind: str = Form(""),
                            doc_id: str = Form(""), activity_id: str = Form("")):
    """ย้ายเรื่องจัดซื้อ/บันทึกขอเบิกของโครงการนี้เข้ากิจกรรม (จากกล่อง รอเลือกกิจกรรม หน้าโครงการ)"""
    from app.models import MoneyLoan
    model = {"proc": Procurement, "memo": DisburseMemo, "loan": MoneyLoan}.get(kind)
    doc = db.get(model, _to_int(doc_id, 0)) if model else None
    if doc and doc.project_id == pid:
        doc.activity_id = valid_activity(db, activity_id, pid)
        db.commit()
    return RedirectResponse(f"/projects/{pid}#activities", status_code=303)


@router.post("/projects/{pid}/activities/{aid}/delete")
def project_activity_delete(pid: int, aid: int, db: Session = Depends(get_db)):
    """ลบกิจกรรม: เอกสารที่เคยผูกยังอยู่ในโครงการ แค่ย้ายไปกลุ่ม "ยังไม่ระบุกิจกรรม\""""
    a = db.get(ProjectActivity, aid)
    if a and a.project_id == pid:
        _unlink_activity(db, aid); db.delete(a); db.commit()
    return RedirectResponse(f"/projects/{pid}#activities", status_code=303)


@router.get("/assets/export.xlsx")
def assets_export(db: Session = Depends(get_db)):
    from app.services.asset_export import export_asset_register
    assets = db.query(Asset).order_by(Asset.id).all()
    path = export_asset_register(assets)
    return serve_generated(path, _XLSX_MT)


@router.get("/assets/form.xlsx")
def assets_form_export(db: Session = Depends(get_db)):
    """ออกแบบฟอร์มทะเบียนคุมทรัพย์สิน (แบบ 2) - การ์ดต่อ 1 ครุภัณฑ์"""
    from app.services.asset_export import export_asset_cards
    assets = db.query(Asset).order_by(Asset.id).all()
    path = export_asset_cards(assets, get_school(db))
    return serve_generated(path, _XLSX_MT)


@router.get("/assets/new", response_class=HTMLResponse)
def asset_new_page(request: Request, db: Session = Depends(get_db)):
    from app.services.asset_import import FUND_TYPES, METHODS
    from app.services.asset_catalog import series_options
    a = Asset(name="", asset_code="", category="ครุภัณฑ์สำนักงาน", quantity=1,
              cost=0, useful_life=10, salvage_value=1, unit="หน่วย", status="ใช้งาน",
              fund_type="เงินงบประมาณ", acquire_method="วิธีเฉพาะเจาะจง")
    return templates.TemplateResponse("asset_new.html", {"request": request, "a": a,
        "categories": CATEGORIES, "statuses": ASSET_STATUSES,
        "fund_types": FUND_TYPES, "methods": METHODS, "category_life": CATEGORY_LIFE,
        "number_year": current_fiscal_year(), "number_series": series_options(db)})


@router.get("/assets", response_class=HTMLResponse)
def assets_page(request: Request, db: Session = Depends(get_db)):
    from app.models import AssetNumberSeries
    from app.services.asset_numbering import cost_groups
    from app.services.asset_catalog import series_options, catalog
    from app.thai_utils import thai_today
    assets = db.query(Asset).order_by(Asset.id.desc()).all()
    total_cost = sum(a.cost or 0 for a in assets)
    total_nbv = sum(net_book_value(a.cost, a.salvage_value, a.useful_life,
                                   a.acquired_date) for a in assets)
    return templates.TemplateResponse("assets.html", {
        "request": request, "assets": assets, "categories": CATEGORIES,
        "category_life": CATEGORY_LIFE, "total_cost": total_cost, "total_nbv": total_nbv,
        "asset_statuses": ASSET_STATUSES,
        "number_year": current_fiscal_year(),
        "number_series": series_options(db),
        "asset_catalog_source": catalog()['source_url'],
        "cost_groups": cost_groups(db),
        "today_label": thai_date(thai_today()),
    })


@router.get("/assets/audit", response_class=HTMLResponse)
def asset_audit_page(request: Request, db: Session = Depends(get_db)):
    school = get_school(db)
    live = db.query(Asset).filter(Asset.status != "จำหน่ายแล้ว").count()
    fy = current_fiscal_year()
    broken = db.query(Asset).filter(Asset.status.in_(["ชำรุด", "เสื่อมสภาพ"])).count()
    mats = db.query(MaterialItem).order_by(MaterialItem.name).all()
    mat_count = sum(1 for m in mats if material_balance(m))
    # วันที่รายงานผล: ระเบียบให้เริ่มตรวจวันเปิดทำการวันแรกของเดือนตุลาคม
    # -> เสนอวันที่ 1 ตุลาคมของปีงบนั้น (ถ้าวันนี้เลยไปแล้วใช้วันนี้)
    oct1 = datetime(fy - 543, 10, 1)
    result_default = datetime.now() if datetime.now() > oct1 else oct1
    import json as _json
    try:
        saved = _json.loads(school.audit_members or "{}") or {}
    except Exception:
        saved = {}
    return templates.TemplateResponse("asset_audit.html", {
        "request": request, "school": school,
        "saved_members": saved.get("members") or [], "saved_single": bool(saved.get("single")),
        "year": fy, "live_count": live, "broken_count": broken, "mat_count": mat_count,
        "today_input": be_date_input(datetime.now()),
        "result_input": be_date_input(result_default),
        "sug_memo": suggest_doc_no(db, "memo", fy),
        "sug_command": suggest_doc_no(db, "command", fy),
        "persons": db.query(Person).filter_by(active=True).order_by(Person.name).all(),
        "positions": POSITION_CHOICES,
    })


def _audit_members_from(form) -> list:
    members = []
    for i in range(1, 6):
        nm = (form.get(f"m{i}_name") or "").strip()
        if nm:
            members.append({"name": nm,
                            "position": (form.get(f"m{i}_pos") or "ครู").strip(),
                            "role": (form.get(f"m{i}_role") or "กรรมการ").strip()})
    return members


def _remember_audit_members(db, members, single) -> None:
    """จำกรรมการตรวจสอบพัสดุชุดล่าสุดไว้ (หน้านี้ไม่มีปุ่มบันทึก ออกเอกสาร = บันทึก) ปีหน้าเปิดมาไม่ต้องกรอกใหม่"""
    import json as _json
    school = get_school(db)
    school.audit_members = _json.dumps({"members": members, "single": bool(single)}, ensure_ascii=False)
    db.commit()


@router.post("/assets/audit")
async def asset_audit_generate(request: Request, db: Session = Depends(get_db)):
    from app.services.asset_audit_doc import render_audit_bundle
    form = await request.form()
    members = _audit_members_from(form)
    _remember_audit_members(db, members, form.get("single") == "1")
    year = _to_int(form.get("year"), current_fiscal_year())
    assets = db.query(Asset).filter(Asset.status != "จำหน่ายแล้ว").order_by(Asset.asset_code, Asset.id).all()
    # จำนวนครุภัณฑ์ชำรุด: ถ้าไม่กรอกมา ให้นับจากทะเบียน (สถานะ "ชำรุด")
    damaged = (form.get("damaged_count") or "").strip()
    if not damaged:
        n = sum(1 for a in assets if (a.status or "") in ("ชำรุด", "เสื่อมสภาพ"))
        damaged = str(n) if n else "-"
    memo_no = (form.get("memo_no") or "").strip()
    order_no = (form.get("order_no") or "").strip()
    result_memo_no = (form.get("result_memo_no") or "").strip()
    ctx = {
        "year": year,
        "date": parse_be_date(form.get("date") or ""),
        "result_date": parse_be_date(form.get("result_date") or ""),
        "memo_no": memo_no,
        "order_no": order_no,
        "result_memo_no": result_memo_no,
        "damaged_count": damaged,
        "recv_ok": (form.get("recv_ok") or "1") == "1",
        "recv_note": (form.get("recv_note") or "").strip(),
        "count_ok": (form.get("count_ok") or "1") == "1",
        "count_note": (form.get("count_note") or "").strip(),
        "members": members,
        "single": form.get("single") == "1",
        "all_clean": damaged in ("", "-", "0"),
        "sao_kind": (form.get("sao_kind") or "จังหวัด").strip(),
        "sao_region": (form.get("sao_region") or "").strip(),
        "sao_no": (form.get("sao_no") or "").strip(),
        "sao_date": parse_be_date(form.get("sao_date") or ""),
        "area_no": (form.get("area_no") or "").strip(),
        "area_date": parse_be_date(form.get("area_date") or ""),
        "phone": (form.get("phone") or "").strip(),
    }
    materials = db.query(MaterialItem).order_by(MaterialItem.name).all()
    path = render_audit_bundle(get_school(db), ctx, assets, materials)
    # ลงทะเบียนเลขหนังสือกลาง (กันเลขซ้ำกับงานอื่น เหมือนพัสดุ/ธุรการ)
    subj = f"ตรวจสอบพัสดุประจำปี ประจำปีงบประมาณ พ.ศ. {year}"
    commit_doc_no(db, "memo", year, memo_no, source="asset_audit", ref_id=year,
                  subject=f"ขออนุมัติแต่งตั้งคณะกรรมการ{subj}", date=ctx["date"])
    commit_doc_no(db, "command", year, order_no, source="asset_audit", ref_id=year,
                  subject=f"แต่งตั้งคณะกรรมการ{subj}", date=ctx["date"])
    commit_doc_no(db, "memo", year, result_memo_no, source="asset_audit", ref_id=year,
                  subject=f"รายงานผลการ{subj}", date=ctx["result_date"] or ctx["date"])
    db.commit()
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def _asset_from_form(asset: Asset, form) -> None:
    asset.asset_code = (form.get("asset_code") or "").strip()
    asset.name = (form.get("name") or "").strip()
    asset.category = form.get("category") or "ครุภัณฑ์สำนักงาน"
    asset.acquired_date = parse_be_date(form.get("acquired_date"))
    asset.cost = _to_float(form.get("cost"), 0.0)
    asset.useful_life = _to_int(form.get("useful_life"), {**LEGACY_CATEGORY_LIFE, **CATEGORY_LIFE}.get(asset.category, 10))
    asset.salvage_value = _to_float(form.get("salvage_value"), 1.0)
    asset.location = (form.get("location") or "").strip()
    asset.funding_source = (form.get("funding_source") or "").strip()
    asset.vendor_name = (form.get("vendor_name") or "").strip()
    asset.note = (form.get("note") or "").strip()
    asset.status = form.get("status") or "ใช้งาน"
    # ฟิลด์ตามแบบฟอร์มทะเบียนคุมทรัพย์สิน
    asset.brand_model = (form.get("brand_model") or "").strip()
    asset.vendor_address = (form.get("vendor_address") or "").strip()
    asset.fund_type = form.get("fund_type") or "เงินงบประมาณ"
    asset.acquire_method = form.get("acquire_method") or "วิธีเฉพาะเจาะจง"
    asset.doc_ref = (form.get("doc_ref") or "").strip()
    asset.quantity = _to_float(form.get("quantity"), 1) or 1
    asset.unit = (form.get("unit") or "หน่วย").strip() or "หน่วย"
    if "custodian" in form:
        asset.custodian = (form.get("custodian") or "").strip()


@router.get("/assets/number-preview")
def asset_number_preview(request: Request, db: Session = Depends(get_db)):
    from app.services.asset_numbering import next_number
    from app.services.asset_catalog import prepare
    from fastapi import HTTPException
    try:
        form = prepare(db, request.query_params)
        return {"code": next_number(db, form), "prefix": form.get('number_prefix', '')}
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc))


@router.get("/assets/catalog-search")
def asset_catalog_search(q: str = "", db: Session = Depends(get_db)):
    from app.services.asset_catalog import search
    return search(db, q)


@router.post("/assets")
async def asset_add(request: Request, db: Session = Depends(get_db)):
    from app.services.asset_numbering import lock_numbers, next_number, manual_number
    from app.services.asset_catalog import prepare
    from fastapi import HTTPException
    form = await request.form()
    try:
        lock_numbers(db)
        a = Asset()
        _asset_from_form(a, form)
        if not a.name:
            raise ValueError('กรุณากรอกชื่อครุภัณฑ์')
        if form.get('number_mode') == 'auto':
            if a.quantity != 1:
                raise ValueError('ออกเลขอัตโนมัติครั้งละ 1 ชิ้นหรือ 1 ชุด กรุณาแยกรายการสำหรับหลายชิ้น')
            number_form = prepare(db, form, reserve=True)
            a.asset_code = next_number(db, number_form, reserve=True)
        else:
            manual_number(db, a.asset_code)
        db.add(a)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, detail=str(exc))
    return RedirectResponse('/assets?saved=1', status_code=303)


# ---------------- นำเข้าทะเบียนครุภัณฑ์เดิมจาก Excel ----------------
@router.get("/assets/import", response_class=HTMLResponse)
def asset_import_page(request: Request, err: str = ""):
    return templates.TemplateResponse("asset_import.html", {"request": request, "res": None, "err": err})


@router.get("/assets/import/template.xlsx")
def asset_import_template():
    from app.services.asset_import import build_template
    return serve_generated(build_template(), _XLSX_MT)


@router.post("/assets/import")
async def asset_import_preview(request: Request, db: Session = Depends(get_db), file: UploadFile = File(...)):
    import json
    from urllib.parse import quote
    from app.services.asset_import import parse
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        return RedirectResponse("/assets/import?err=" + quote("ใช้ไฟล์ Excel (.xlsx) เท่านั้น"), status_code=303)
    try:
        content = await file.read()
        res = parse(content, db)
    except ValueError as e:
        return RedirectResponse("/assets/import?err=" + quote(str(e)), status_code=303)
    except Exception:  # noqa: BLE001  ไฟล์เสีย/ไม่ใช่ Excel จริง
        return RedirectResponse("/assets/import?err=" + quote("อ่านไฟล์ไม่ได้ ลองบันทึกเป็น .xlsx ใหม่"), status_code=303)
    payload = json.dumps([r for r in res["rows"] if not r["errors"]], ensure_ascii=False)
    return templates.TemplateResponse("asset_import.html", {"request": request, "res": res, "payload": payload,
                                                            "filename": file.filename, "file_size": len(content), "uploaded_at": datetime.now().strftime("%H:%M"), "err": "",
                                                            "category_life": CATEGORY_LIFE, "categories": CATEGORIES, "import_key": __import__("uuid").uuid4().hex})


@router.post("/assets/import/review")
async def asset_import_review(request: Request, db: Session = Depends(get_db)):
    from app.services.asset_import import review
    try:
        body = await request.json()
        return review(body.get("rows"), db, body.get("life_mode", "file"),
                      body.get("default_life", 10), body.get("cost_mode", "unit"))
    except (ValueError, TypeError, AttributeError) as exc:
        return JSONResponse({"detail": str(exc)}, status_code=400)


@router.post("/assets/import/confirm")
def asset_import_confirm(db: Session = Depends(get_db), payload: str = Form("[]"),
                         life_mode: str = Form("file"), default_life: str = Form("10"),
                         cost_mode: str = Form("unit"), import_key: str = Form("")):
    import json
    from urllib.parse import quote
    from app.services.asset_import import save, review
    from app.services.asset_numbering import lock_numbers
    try:
        lock_numbers(db)
        import hashlib, re
        from app.models import AssetImportBatch
        raw_rows = json.loads(payload or "[]")
        if import_key and not re.fullmatch(r"[a-f0-9]{32}", import_key):
            raise ValueError("รหัสการนำเข้าไม่ถูกต้อง กรุณาอัปโหลดใหม่")
        batch_key = import_key or hashlib.sha256(json.dumps([raw_rows, life_mode, default_life, cost_mode], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        if db.get(AssetImportBatch, batch_key):
            raise ValueError("นำเข้าชุดนี้แล้ว กรุณากลับไปดูทะเบียนครุภัณฑ์")
        result = review(raw_rows, db, life_mode, default_life, cost_mode)
        if not result["ok"]:
            message = next((e for r in result["rows"] for e in r["errors"]), "ไม่มีรายการที่พร้อมนำเข้า")
            raise ValueError(message)
        n = save(db, [r for r in result["rows"] if not r["errors"]])
        db.add(AssetImportBatch(key=batch_key, count=n))
        db.commit()
    except (ValueError, TypeError) as e:
        db.rollback()
        return RedirectResponse("/assets/import?err=" + quote(str(e) + " กรุณาตรวจข้อมูลแล้วลองใหม่"), status_code=303)
    return RedirectResponse(f"/assets?imported={n}", status_code=303)


@router.get("/assets/{asset_id:int}/split", response_class=HTMLResponse)
def asset_split_page(asset_id: int, request: Request, db: Session = Depends(get_db)):
    from app.services.asset_numbering import next_codes_like, expand_lot
    from app.models import AssetDisposal, AssetDisposalItem
    a = db.get(Asset, asset_id)
    if not a:
        return RedirectResponse("/assets", status_code=303)
    qty = int(a.quantity or 1)
    error = "" if 1 < qty <= 200 else "แยกได้เฉพาะรายการที่มีจำนวน 2 ถึง 200 ชิ้น"
    codes = []
    if not error:
        lot = expand_lot(a.asset_code)
        codes = lot if len(lot) == qty else [a.asset_code or ""] + next_codes_like(db, a.asset_code, qty - 1)
    pending = (db.query(AssetDisposalItem.asset_id).join(AssetDisposal)
               .filter(AssetDisposal.written_off_date.is_(None)).distinct().count())
    return templates.TemplateResponse("asset_split.html", {"request": request, "a": a,
        "qty": qty, "codes": codes, "error": error,
        "n_all": db.query(Asset).count(), "n_ok": db.query(Asset).filter(Asset.status == "ใช้งาน").count(),
        "n_pending": pending})


@router.post("/assets/{asset_id}/split")
def asset_split(asset_id: int, db: Session = Depends(get_db), cost_mode: str = Form("each"),
                split_cost: str = Form(None), copy_details: str = Form("yes")):
    """แยกครุภัณฑ์แถวที่มีจำนวนมากกว่า 1 ออกเป็นรายชิ้น (1 ชิ้น = 1 เลขครุภัณฑ์)

    cost_mode: each = ราคาทุนที่กรอกเป็นราคาต่อชิ้น · total = เป็นราคารวมทั้งหมด (หารเฉลี่ย)
    """
    from app.services.asset_numbering import lock_numbers, split_asset
    from fastapi import HTTPException
    a = db.get(Asset, asset_id)
    if not a:
        return RedirectResponse("/assets", status_code=303)
    try:
        lock_numbers(db)
        if split_cost is not None:
            import math
            price = float(split_cost)
            if not math.isfinite(price) or price < 0:
                raise ValueError("ราคาต้องเป็นตัวเลขตั้งแต่ศูนย์ขึ้นไป")
            a.cost = round(price, 2)
        added = split_asset(db, a, cost_mode="total" if cost_mode == "total" else "each",
                            copy_details=copy_details != "no")
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, detail=str(exc))
    return RedirectResponse(f"/assets?split={added + 1}", status_code=303)


@router.post("/assets/group-cost")
def asset_group_cost(db: Session = Depends(get_db), ids: str = Form(""),
                     cost_mode: str = Form("total"), value: str = Form("0")):
    """แก้ราคาทุนครุภัณฑ์ทั้งกลุ่มในครั้งเดียว (ใช้ตอนแยกรายชิ้นมาแล้วราคายังเป็นราคารวม)"""
    from app.services.asset_numbering import set_group_cost
    from fastapi import HTTPException
    try:
        n = set_group_cost(db, ids.split(","), "total" if cost_mode == "total" else "each",
                           _to_float(value, 0.0))
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, detail=str(exc))
    return RedirectResponse(f"/assets?grouped={n}", status_code=303)


@router.get("/assets/{asset_id:int}/edit", response_class=HTMLResponse)
def asset_edit_page(asset_id: int, request: Request, db: Session = Depends(get_db)):
    from app.services.asset_import import FUND_TYPES, METHODS
    a = db.get(Asset, asset_id)
    if not a:
        return RedirectResponse("/assets", status_code=303)
    return templates.TemplateResponse("asset_edit.html", {"request": request, "a": a,
        "categories": CATEGORIES, "statuses": ASSET_STATUSES,
        "fund_types": FUND_TYPES, "methods": METHODS})


@router.post("/assets/{asset_id}/update")
async def asset_update(asset_id: int, request: Request, db: Session = Depends(get_db)):
    from app.services.asset_numbering import lock_numbers, manual_number
    from fastapi import HTTPException
    form = await request.form()
    try:
        lock_numbers(db)
        a = db.get(Asset, asset_id)
        if a:
            old = a.asset_code
            manual_number(db, (form.get('asset_code') or '').strip(), old)
            old_loc, old_st = a.location or "", a.status or "ใช้งาน"
            _asset_from_form(a, form)
            _asset_log_changes(db, a, old_loc, old_st)
            db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, detail=str(exc))
    return RedirectResponse(f'/assets/{asset_id}?saved=1', status_code=303)


@router.post("/assets/bulk-delete")
async def asset_bulk_delete(request: Request, db: Session = Depends(get_db)):
    from app.services.asset_numbering import lock_numbers
    from app.models import AssetEvent
    form = await request.form()
    ids = {int(x) for x in form.getlist("ids") if str(x).isdigit()}
    n = 0
    if ids:
        lock_numbers(db)
        for a in db.query(Asset).filter(Asset.id.in_(ids)).all():
            db.query(AssetEvent).filter(AssetEvent.asset_id == a.id).delete()
            db.delete(a); n += 1
        db.commit()
    return RedirectResponse(f"/assets?deleted={n}", status_code=303)


@router.post("/assets/{asset_id}/delete")
def asset_delete(asset_id: int, db: Session = Depends(get_db)):
    from app.services.asset_numbering import lock_numbers
    lock_numbers(db)
    a = db.get(Asset, asset_id)
    if a:
        from app.models import AssetEvent
        db.query(AssetEvent).filter(AssetEvent.asset_id == a.id).delete()
        db.delete(a)
    db.commit()
    return RedirectResponse('/assets', status_code=303)


# ---- เอกสารเสริมของการตรวจสอบพัสดุประจำปี (กระดาษทำการ · บัญชีแยกสภาพ · หนังสือแจ้ง) ----
async def _audit_ctx(request, db):
    """ประกอบ ctx จากฟอร์มหน้าตรวจสอบพัสดุ (ใช้ร่วมกันทุกเส้นทางเอกสาร)"""
    form = await request.form()
    members = _audit_members_from(form)
    _remember_audit_members(db, members, form.get("single") == "1")
    year = _to_int(form.get("year"), current_fiscal_year())
    assets = (db.query(Asset).filter(Asset.status != "จำหน่ายแล้ว")
              .order_by(Asset.asset_code, Asset.id).all())
    damaged = (form.get("damaged_count") or "").strip()
    if not damaged:
        n = sum(1 for a in assets if (a.status or "") in ASSET_BAD_STATUSES)
        damaged = str(n) if n else "-"
    ctx = {
        "year": year,
        "date": parse_be_date(form.get("date") or ""),
        "result_date": parse_be_date(form.get("result_date") or ""),
        "memo_no": (form.get("memo_no") or "").strip(),
        "order_no": (form.get("order_no") or "").strip(),
        "result_memo_no": (form.get("result_memo_no") or "").strip(),
        "damaged_count": damaged,
        "members": members,
        "single": form.get("single") == "1",
        "all_clean": damaged in ("", "-", "0"),
        "sao_kind": (form.get("sao_kind") or "จังหวัด").strip(),
        "sao_region": (form.get("sao_region") or "").strip(),
        "sao_no": (form.get("sao_no") or "").strip(),
        "sao_date": parse_be_date(form.get("sao_date") or ""),
        "area_no": (form.get("area_no") or "").strip(),
        "area_date": parse_be_date(form.get("area_date") or ""),
        "phone": (form.get("phone") or "").strip(),
    }
    materials = db.query(MaterialItem).order_by(MaterialItem.name).all()
    return ctx, assets, materials


@router.post("/assets/audit/papers")
async def audit_papers(request: Request, db: Session = Depends(get_db)):
    """กระดาษทำการของผู้ตรวจสอบ 4 ชุด (ระบบเติมข้อมูลจากบัญชีวัสดุ/ทะเบียนคุมทรัพย์สินให้)"""
    from app.services.asset_audit_papers import render_papers_bundle
    ctx, assets, materials = await _audit_ctx(request, db)
    path = render_papers_bundle(get_school(db), ctx, assets, materials)
    return serve_generated(
        path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.post("/assets/audit/ledgers")
async def audit_ledgers(request: Request, db: Session = Depends(get_db)):
    """บัญชีพัสดุที่ต้องจำหน่าย แยก 4 ฉบับตามสภาพ (แบบฉบับปรับปรุง 2563)"""
    from app.services.asset_audit_papers import render_ledgers_bundle
    ctx, assets, _mats = await _audit_ctx(request, db)
    try:
        path = render_ledgers_bundle(get_school(db), ctx, assets)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return serve_generated(
        path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.post("/assets/audit/letters")
async def audit_letters(request: Request, db: Session = Depends(get_db)):
    """หนังสือแจ้งผลการตรวจสอบ 2 ฉบับ: เขตพื้นที่การศึกษา + สตง."""
    from app.services.asset_audit_papers import render_audit_letter, _new, _save
    ctx, _assets, _mats = await _audit_ctx(request, db)
    school = get_school(db)
    doc = _new()
    render_audit_letter(school, ctx, "area", doc)
    render_audit_letter(school, ctx, "sao", doc)
    path = _save(doc, f"หนังสือแจ้งผลการตรวจสอบพัสดุ_ปีงบ{ctx['year']}")
    return serve_generated(
        path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/assets/dispose", response_class=HTMLResponse)
def assets_dispose_page(request: Request, db: Session = Depends(get_db)):
    """หน้าเลือกครุภัณฑ์เพื่อขออนุมัติจำหน่าย (เลือกหลายรายการพร้อมกัน)"""
    active = (db.query(Asset).filter(Asset.status != "จำหน่ายแล้ว")
              .order_by(Asset.id.desc()).all())
    disposed = (db.query(Asset).filter(Asset.status == "จำหน่ายแล้ว")
                .order_by(Asset.id.desc()).all())
    sug = suggest_doc_no(db, "memo", current_fiscal_year())
    return templates.TemplateResponse("assets_dispose.html", {
        "request": request, "active": active, "disposed": disposed, "sug_no": sug,
    })


@router.post("/assets/dispose")
async def assets_dispose_submit(request: Request, db: Session = Depends(get_db)):
    """อัปเดตสถานะครุภัณฑ์ที่เลือกเป็น 'จำหน่ายแล้ว' + ออกเอกสารบันทึกข้อความขออนุมัติจำหน่าย"""
    from app.services.asset_dispose_doc import render_asset_disposal
    form = await request.form()
    ids = form.getlist("asset_ids")
    if not ids:
        return RedirectResponse("/assets/dispose?err=none", status_code=303)
    doc_no = (form.get("doc_no") or "").strip()
    doc_date = parse_be_date(form.get("doc_date")) or datetime.now()
    method = (form.get("method") or "").strip()
    reason = (form.get("reason") or "").strip()
    note = (form.get("note") or "").strip()
    value = _to_float(form.get("dispose_value"), 0.0)
    school = get_school(db)
    assets = (db.query(Asset).filter(Asset.id.in_([int(i) for i in ids]))
              .order_by(Asset.id).all())
    if not assets:
        return RedirectResponse("/assets/dispose?err=none", status_code=303)
    # แบ่งมูลค่าที่คาดว่าจะขายได้ ไปยังแต่ละรายการตามสัดส่วนราคาทุน (ถ้าระบุมูลค่ารวม)
    total_cost = sum(float(a.cost or 0) for a in assets) or 1.0
    for a in assets:
        # บันทึกเจตนาขอจำหน่ายไว้ แต่ "ห้าม" ตั้งเป็นจำหน่ายแล้วตรงนี้
        # ระเบียบฯ ข้อ 218 ให้ลงจ่ายออกจากทะเบียนหลังจำหน่ายเสร็จจริงเท่านั้น
        # ตอนนี้ ผอ. ยังไม่อนุมัติ ของยังอยู่ที่โรงเรียน ถ้าตัดออกตอนนี้ตรวจนับจะไม่ตรง
        a.dispose_method = method
        a.dispose_reason = reason
        a.dispose_doc_ref = doc_no
        a.dispose_value = round(value * (float(a.cost or 0) / total_cost), 2) if value else 0.0
    path = render_asset_disposal(assets, school, doc_no=doc_no, doc_date=doc_date,
                                 method=method, reason=reason, note=note)
    if doc_no:
        commit_doc_no(db, "memo", current_fiscal_year(), doc_no,
                      source="asset", subject="ขออนุมัติจำหน่ายครุภัณฑ์", date=doc_date)
    db.commit()
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# ===================== สำนวนจำหน่ายพัสดุ (ระเบียบฯ 2560 ข้อ 214-218) =====================
_DP_MEMBER_SETS = ("fact", "price", "sale", "destroy", "auction")

# ช่องวันที่ทั้งหมดของสำนวน (กรอกแบบ วว/ดด/ปปปป)
_DP_DATES = (
    "fact_memo_date", "fact_order_date", "fact_report_date", "fact_start", "fact_end",
    "req_memo_date", "order_date", "invite_date", "quote_open", "price_memo_date",
    "sale_memo_date", "sale_date", "auction_order_date", "notice_date", "view_date",
    "auction_date", "destroy_memo_date", "destroy_date", "wo_memo_date",
    "area_date", "sao_date", "mof_date", "written_off_date", "remit_date",
)
_DP_TEXTS = (
    "fact_memo_no", "fact_order_no", "fact_report_no", "fact_found", "fact_opinion",
    "req_memo_no", "order_no", "sale_mode", "invite_no", "invite_to", "quote_time",
    "price_memo_no", "sale_memo_no", "buyer_name", "buyer_address", "buyer_taxid",
    "bidders", "auction_order_no", "view_time", "auction_time", "auction_place",
    "auction_report_no", "destroy_memo_no", "destroy_way", "wo_memo_no", "wo_reason",
    "area_no", "sao_no", "sao_region", "sao_kind", "mof_no", "remit_no", "remit_to",
    "revenue_kind", "contact_phone", "note",
)


def _dp_stage(dp) -> str:
    """ขั้นของสำนวน คิดจากข้อมูลที่กรอกจริง (ไม่เชื่อ hidden field ที่อาจค้างจากหน้าเก่า)"""
    if dp.written_off_date:
        return "closed"
    if dp.sale_date or dp.auction_date or dp.destroy_date:
        return "sell"
    if dp.order_date or dp.req_memo_date:
        return "approve"
    return "fact"


def _dp_or_404(db, did):
    dp = db.get(AssetDisposal, did)
    if not dp:
        raise HTTPException(status_code=404, detail="ไม่พบสำนวนจำหน่ายพัสดุนี้")
    return dp


def _dp_deadline(dp):
    """เส้นตายตามระเบียบฯ: จำหน่ายให้เสร็จภายใน 60 วันนับถัดจากวันที่ ผอ. สั่งการ
    และรายงานตามข้อ 218 ภายใน 30 วันนับแต่วันลงจ่ายพัสดุ"""
    from app.services.asset_dispose_set import DISPOSE_DEADLINE_DAYS
    out = []
    today = datetime.now()
    if dp.order_date:
        due = dp.order_date + timedelta(days=DISPOSE_DEADLINE_DAYS)
        out.append({"what": f"ดำเนินการจำหน่ายให้เสร็จ (ภายใน {DISPOSE_DEADLINE_DAYS} วัน"
                            " นับถัดจากวันที่ ผอ. สั่งการ)",
                    "due": due, "left": (due - today).days})
    if dp.written_off_date:
        due = dp.written_off_date + timedelta(days=30)
        out.append({"what": "รายงาน สพท./สตง. ตามข้อ 218 (ภายใน 30 วันนับแต่วันลงจ่าย)",
                    "due": due, "left": (due - today).days})
    return out


@router.get("/assets/inspection", response_class=HTMLResponse)
def inspection_home(request: Request, db: Session = Depends(get_db)):
    """ภาพรวมตรวจสอบพัสดุทั้งปี: ตรวจสอบ > ชำรุด > จำหน่าย > ลงจ่าย/แจ้ง สตง. พร้อมสถานะ"""
    from app.services.asset_inspection import overview
    fy = _to_int(request.query_params.get("year"), current_fiscal_year())
    return templates.TemplateResponse("asset_inspection.html", {
        "request": request, "o": overview(db, fy), "fy": fy,
        "years": list(range(current_fiscal_year() + 1, current_fiscal_year() - 5, -1)),
    })


@router.get("/assets/inspection/damaged", response_class=HTMLResponse)
def inspection_damaged(request: Request, db: Session = Depends(get_db)):
    """พัสดุชำรุด/เสื่อมสภาพ/สูญไป/ไม่ใช้: รอเปิดสำนวน (เลือกแล้วเปิดสำนวนจำหน่ายได้เลย) และที่อยู่ในสำนวนแล้ว"""
    from app.services.asset_inspection import overview
    o = overview(db, current_fiscal_year())
    return templates.TemplateResponse("asset_inspection_damaged.html", {
        "request": request, "o": o, "year": current_fiscal_year(),
    })


@router.get("/assets/inspection/report", response_class=HTMLResponse)
def inspection_report(request: Request, db: Session = Depends(get_db)):
    """ลงจ่ายและรายงาน (ข้อ 218): สำนวนที่ลงจ่ายแล้ว ขาดหนังสือแจ้งอะไร ครบกำหนดเมื่อไร"""
    from app.services.asset_inspection import overview
    o = overview(db, current_fiscal_year())
    return templates.TemplateResponse("asset_inspection_report.html", {"request": request, "o": o})


@router.get("/assets/disposal", response_class=HTMLResponse)
def disposal_list(request: Request, db: Session = Depends(get_db)):
    rows = db.query(AssetDisposal).order_by(AssetDisposal.year.desc(),
                                            AssetDisposal.id.desc()).all()
    bad = (db.query(Asset).filter(Asset.status.in_(ASSET_BAD_STATUSES))
           .order_by(Asset.asset_code, Asset.id).all())
    return templates.TemplateResponse("asset_disposal.html", {
        "request": request, "rows": rows, "bad": bad, "year": current_fiscal_year(),
        "today_input": be_date_input(datetime.now()),
    })


@router.post("/assets/disposal")
async def disposal_new(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    ids = [int(x) for x in form.getlist("asset_ids") if str(x).isdigit()]
    if not ids:
        return RedirectResponse("/assets/disposal?err=none", status_code=303)
    year = _to_int(form.get("year"), current_fiscal_year())
    # กันครุภัณฑ์ชิ้นเดียวไปอยู่หลายสำนวนพร้อมกัน (จะจำหน่ายซ้ำ/ลงจ่ายซ้ำ)
    busy = {r[0] for r in db.query(AssetDisposalItem.asset_id)
            .join(AssetDisposal)
            .filter(AssetDisposal.written_off_date.is_(None)).all()}
    dup = [i for i in ids if i in busy]
    ids = [i for i in ids if i not in busy]
    if not ids:
        return RedirectResponse("/assets/disposal?err=busy", status_code=303)
    dp = AssetDisposal(year=year, stage="fact",
                       sao_region=(form.get("sao_region") or "").strip(),
                       contact_phone=(getattr(get_school(db), "phone", "") or "").strip())
    db.add(dp)
    db.flush()
    for aid in ids:
        a = db.get(Asset, aid)
        if a is None:
            continue
        # เดาวิธีจำหน่ายจากสถานะ: สูญไป -> จำหน่ายเป็นสูญ, อื่น ๆ -> ขาย (แก้ได้ในหน้าสำนวน)
        act = "จำหน่ายเป็นสูญ" if (a.status or "") == "สูญไป" else "ขาย"
        db.add(AssetDisposalItem(disposal_id=dp.id, asset_id=aid, action=act,
                                 price_mid=0.0))
    db.commit()
    tail = f"?skipped={len(dup)}" if dup else ""
    return RedirectResponse(f"/assets/disposal/{dp.id}{tail}", status_code=303)


@router.get("/assets/disposal/{did}", response_class=HTMLResponse)
def disposal_detail(did: int, request: Request, db: Session = Depends(get_db)):
    import json as _json
    from app.services.asset_dispose_set import (DOCS, BUNDLES, DISPOSE_ACTIONS,
                                                ACTION_CLAUSE, SELL_SPECIFIC_LIMIT,
                                                WRITE_OFF_LIMIT, _keys_for)
    dp = _dp_or_404(db, did)
    try:
        members = _json.loads(dp.members or "{}")
    except Exception:
        members = {}
    items = sorted((it for it in dp.items if it.asset is not None),
                   key=lambda it: ((it.asset.asset_code or "~"), it.id))
    total_cost = sum(float(it.asset.cost or 0) for it in items if it.asset)
    sell_cost = sum(float(it.asset.cost or 0) for it in items
                    if it.asset and (it.action or "") == "ขาย")
    wo_cost = sum(float(it.asset.cost or 0) for it in items
                  if it.asset and (it.action or "") == "จำหน่ายเป็นสูญ")
    fy = dp.year
    return templates.TemplateResponse("asset_disposal_detail.html", {
        "request": request, "dp": dp, "items": items, "members": members,
        "actions": DISPOSE_ACTIONS, "clauses": ACTION_CLAUSE,
        "docs": DOCS, "bundles": BUNDLES,
        "ready": {k: bool(_keys_for(dp, k)) for k in BUNDLES},
        "total_cost": total_cost, "sell_cost": sell_cost, "wo_cost": wo_cost,
        "sell_limit": SELL_SPECIFIC_LIMIT, "wo_limit": WRITE_OFF_LIMIT,
        "deadlines": _dp_deadline(dp),
        "persons": db.query(Person).filter_by(active=True).order_by(Person.name).all(),
        "positions": POSITION_CHOICES,
        "sug_memo": suggest_doc_no(db, "memo", fy),
        "sug_command": suggest_doc_no(db, "command", fy),
        "sug_out": suggest_doc_no(db, "outgoing", fy),
        "today_input": be_date_input(datetime.now()),
    })


@router.post("/assets/disposal/{did}")
async def disposal_save(did: int, request: Request, db: Session = Depends(get_db)):
    import json as _json
    dp = _dp_or_404(db, did)
    form = await request.form()
    for f in _DP_TEXTS:
        if f in form:
            setattr(dp, f, (form.get(f) or "").strip())
    for f in _DP_DATES:
        if f in form:
            setattr(dp, f, parse_be_date(form.get(f) or ""))
    dp.fact_days = _to_int(form.get("fact_days"), 7) or 7
    dp.sale_total = _to_float(form.get("sale_total"), 0.0)
    dp.fact_liable = form.get("fact_liable") == "1"
    dp.auction_fee = form.get("auction_fee") == "1"
    dp.wo_no_liable = form.get("wo_no_liable") == "1"
    # กรรมการแต่ละชุด
    mem = {}
    for key in _DP_MEMBER_SETS:
        rows = []
        for i in range(1, 6):
            nm = (form.get(f"{key}{i}_name") or "").strip()
            if nm:
                rows.append({"name": nm,
                             "position": (form.get(f"{key}{i}_pos") or "ครู").strip(),
                             "role": (form.get(f"{key}{i}_role") or "กรรมการ").strip()})
        mem[key] = rows
    dp.members = _json.dumps(mem, ensure_ascii=False)
    dp.stage = _dp_stage(dp)
    # รายการในสำนวน
    for it in dp.items:
        pre = f"it{it.id}_"
        if (pre + "action") in form:
            it.action = (form.get(pre + "action") or "ขาย").strip()
        if (pre + "cause") in form:
            it.cause = (form.get(pre + "cause") or "").strip()
        if (pre + "mid") in form:
            it.price_mid = _to_float(form.get(pre + "mid"), 0.0)
        if (pre + "sold") in form:
            it.sold_price = _to_float(form.get(pre + "sold"), 0.0)
        if (pre + "receipt") in form:
            it.receipt_no = (form.get(pre + "receipt") or "").strip()
    db.commit()
    return RedirectResponse(f"/assets/disposal/{did}?saved=1", status_code=303)


@router.post("/assets/disposal/{did}/delete")
def disposal_delete(did: int, db: Session = Depends(get_db)):
    dp = _dp_or_404(db, did)
    db.delete(dp)
    db.commit()
    return RedirectResponse("/assets/disposal?deleted=1", status_code=303)


@router.post("/assets/disposal/{did}/write-off")
def disposal_write_off(did: int, db: Session = Depends(get_db)):
    """ลงจ่ายพัสดุออกจากทะเบียน (ข้อ 218) - ทำหลังจำหน่ายเสร็จเท่านั้น
    ระเบียบให้ลงจ่ายทันทีเมื่อจำหน่ายเสร็จ แล้วรายงานภายใน 30 วันนับแต่วันลงจ่าย"""
    dp = _dp_or_404(db, did)
    when = datetime.now()
    dp.written_off_date = when
    dp.stage = "closed"
    rows = [it for it in dp.items if it.asset is not None]
    # ถ้ากรอกแต่ยอดขายรวม ไม่ได้ลงราคารายชิ้น ให้เฉลี่ยตามสัดส่วนราคาทุนของรายการที่ขาย
    if float(dp.sale_total or 0) > 0 and not any(float(it.sold_price or 0) for it in rows):
        sold = [it for it in rows if (it.action or "") == "ขาย"]
        base = sum(float(it.asset.cost or 0) for it in sold)
        if sold:
            for it in sold:
                share = (float(it.asset.cost or 0) / base) if base else (1 / len(sold))
                it.sold_price = round(float(dp.sale_total) * share, 2)
    n = 0
    for it in rows:
        a = it.asset
        if a.status == "จำหน่ายแล้ว":
            continue
        a.status = "จำหน่ายแล้ว"
        a.disposed_date = when
        a.dispose_method = it.action or "ขาย"
        a.dispose_reason = (it.cause or "").strip() or a.dispose_reason
        a.dispose_value = float(it.sold_price or 0)
        a.dispose_doc_ref = dp.order_no or dp.req_memo_no or ""
        n += 1
    db.commit()
    return RedirectResponse(f"/assets/disposal/{did}?wo={n}", status_code=303)


@router.get("/assets/disposal/{did}/doc/{kind}.docx")
def disposal_doc(did: int, kind: str, db: Session = Depends(get_db)):
    from app.services.asset_dispose_set import DOCS
    dp = _dp_or_404(db, did)
    if kind not in DOCS:
        raise HTTPException(status_code=404, detail="ไม่รู้จักเอกสารนี้")
    path = DOCS[kind][1](get_school(db), dp)
    return serve_generated(
        path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/assets/disposal/{did}/bundle/{stage}.docx")
def disposal_bundle(did: int, stage: str, db: Session = Depends(get_db)):
    from app.services.asset_dispose_set import render_bundle, render_full_set
    dp = _dp_or_404(db, did)
    try:
        path = (render_full_set(get_school(db), dp) if stage == "all"
                else render_bundle(get_school(db), dp, stage))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return serve_generated(
        path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/assets/{asset_id}/schedule")
def asset_schedule(asset_id: int):
    # หน้าเดิมย้ายไปรวมในแท็บค่าเสื่อมของหน้ารายละเอียดแล้ว
    return RedirectResponse(f"/assets/{asset_id}?tab=dep", status_code=303)


def _asset_log_changes(db, a, old_loc, old_st, when=None, note=""):
    """บันทึกประวัติเมื่อสถานที่หรือสถานะเปลี่ยน"""
    from app.models import AssetEvent
    when = when or datetime.now()
    if (a.location or "") != (old_loc or ""):
        db.add(AssetEvent(asset_id=a.id, date=when, kind="move",
                          detail=f"{old_loc or '-'} → {a.location or '-'}" + (f" ({note})" if note else "")))
    if (a.status or "ใช้งาน") != (old_st or "ใช้งาน"):
        db.add(AssetEvent(asset_id=a.id, date=when, kind="status",
                          detail=f"{old_st or 'ใช้งาน'} → {a.status or 'ใช้งาน'}" + (f" ({note})" if note else "")))


ASSET_CHECK_STATUSES = ["ใช้งาน", "ชำรุด", "เสื่อมสภาพ", "สูญไป", "ไม่ใช้"]


@router.get("/assets/{asset_id:int}", response_class=HTMLResponse)
def asset_detail(asset_id: int, request: Request, db: Session = Depends(get_db)):
    from app.models import AssetEvent
    a = db.get(Asset, asset_id)
    if not a:
        return RedirectResponse("/assets", status_code=303)
    tab = request.query_params.get("tab") or "info"
    if tab not in ("info", "dep", "hist"):
        tab = "info"
    sched = depreciation_schedule(a.cost, a.salvage_value, a.useful_life, a.acquired_date)
    events = (db.query(AssetEvent).filter(AssetEvent.asset_id == a.id)
              .order_by(AssetEvent.date, AssetEvent.id).all())
    proc = db.get(Procurement, a.procurement_id) if a.procurement_id else None
    locs = sorted({(x or "").strip() for (x,) in db.query(Asset.location).all() if (x or "").strip()})
    people = sorted({(x or "").strip() for (x,) in db.query(Asset.custodian).all() if (x or "").strip()}
                    | {(p.name or "").strip() for p in db.query(Person).all() if (p.name or "").strip()})
    return templates.TemplateResponse("asset_detail.html", {
        "request": request, "a": a, "tab": tab, "schedule": sched, "events": events, "proc": proc,
        "annual": annual_depreciation(a.cost, a.salvage_value, a.useful_life),
        "nbv_now": net_book_value(a.cost, a.salvage_value, a.useful_life, a.acquired_date),
        "locs": locs, "people": people, "statuses": ASSET_CHECK_STATUSES,
        "fy_now": current_fiscal_year(),
    })


@router.post("/assets/{asset_id:int}/move")
async def asset_move(asset_id: int, request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    a = db.get(Asset, asset_id)
    if not a:
        return RedirectResponse("/assets", status_code=303)
    when = parse_be_date(form.get("date")) or datetime.now()
    old_loc = a.location or ""
    a.location = (form.get("location") or "").strip()
    if "custodian" in form:
        a.custodian = (form.get("custodian") or "").strip()
    _asset_log_changes(db, a, old_loc, a.status, when, (form.get("note") or "").strip())
    db.commit()
    return RedirectResponse(f"/assets/{a.id}?saved=1", status_code=303)


@router.post("/assets/{asset_id:int}/status")
async def asset_status(asset_id: int, request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    a = db.get(Asset, asset_id)
    if not a:
        return RedirectResponse("/assets", status_code=303)
    st = form.get("status") or ""
    if st in ASSET_CHECK_STATUSES:
        old = a.status or "ใช้งาน"
        a.status = st
        _asset_log_changes(db, a, a.location, old, parse_be_date(form.get("date")) or datetime.now(),
                           (form.get("note") or "").strip())
        db.commit()
    return RedirectResponse(f"/assets/{a.id}?saved=1", status_code=303)


@router.get("/assets/check", response_class=HTMLResponse)
def asset_check_page(request: Request, db: Session = Depends(get_db)):
    """ตรวจสภาพรายชิ้น (ใช้ตอนตรวจสอบพัสดุประจำปี) ผลที่บันทึกจะอัปเดตสถานะในทะเบียน"""
    from app.models import AssetEvent
    from app.thai_utils import thai_today
    assets = (db.query(Asset).filter(Asset.status != "จำหน่ายแล้ว")
              .order_by(Asset.location, Asset.asset_code, Asset.id).all())
    last = {}
    for e in db.query(AssetEvent).filter(AssetEvent.kind == "check").order_by(AssetEvent.date).all():
        last[e.asset_id] = e.date
    return templates.TemplateResponse("asset_check.html", {
        "request": request, "assets": assets, "statuses": ASSET_CHECK_STATUSES, "last": last,
        "today": be_date_input(thai_today()),
    })


@router.post("/assets/check")
async def asset_check_save(request: Request, db: Session = Depends(get_db)):
    from app.models import AssetEvent
    form = await request.form()
    when = parse_be_date(form.get("date")) or datetime.now()
    changed = checked = 0
    for a in db.query(Asset).filter(Asset.status != "จำหน่ายแล้ว").all():
        st = form.get(f"s_{a.id}")
        if st not in ASSET_CHECK_STATUSES:
            continue
        checked += 1
        old = a.status or "ใช้งาน"
        if st != old:
            a.status = st
            changed += 1
        db.add(AssetEvent(asset_id=a.id, date=when, kind="check",
                          detail=f"สภาพ{st}" + (f" (เดิม{old})" if st != old else "")))
    db.commit()
    return RedirectResponse(f"/assets/check?checked={checked}&changed={changed}", status_code=303)


# ============================================================
# เฟส 3.2 - บัญชีวัสดุ (รับ-จ่าย-คงเหลือ)
# ============================================================
@router.get("/materials", response_class=HTMLResponse)
def materials_page(request: Request, db: Session = Depends(get_db)):
    items = db.query(MaterialItem).order_by(MaterialItem.name).all()
    # จัดกลุ่มตามหมวดให้ดูง่าย (วัสดุทั่วไปขึ้นก่อน แล้วหมวดอื่นเรียงตามชื่อ)
    buckets = {}
    for it in items:
        buckets.setdefault((it.category or "").strip() or "วัสดุทั่วไป", []).append(it)
    # ของที่หมดแล้ว (คงเหลือ 0) ไปอยู่ท้ายหมวด ที่ยังมีของขึ้นก่อน (sort คงลำดับชื่อเดิม)
    from app.templating import material_balance
    for rows in buckets.values():
        rows.sort(key=lambda it: float(material_balance(it) or 0) <= 0)
    groups = sorted(buckets.items(), key=lambda kv: (kv[0] != "วัสดุทั่วไป", kv[0]))
    return templates.TemplateResponse("materials.html", {
        "request": request, "items": items, "groups": groups,
        "categories": [g[0] for g in groups],
    })


@router.post("/materials")
def material_add(db: Session = Depends(get_db), name: str = Form(...),
                 unit: str = Form("หน่วย"), min_stock: str = Form("0"),
                 opening: str = Form("0"), category: str = Form(""), spec: str = Form(""),
                 code: str = Form(""), location: str = Form(""), max_stock: str = Form("0")):
    if name.strip():
        it = MaterialItem(name=name.strip(), unit=unit.strip() or "หน่วย",
                          category=category.strip(), min_stock=_to_float(min_stock, 0.0),
                          spec=spec.strip(), code=code.strip(), location=location.strip(),
                          max_stock=max(_to_float(max_stock, 0.0), 0))
        db.add(it); db.flush()
        op = _to_float(opening, 0.0)
        if op > 0:                       # มียอดเริ่มต้น -> ลงรับเป็น "ยอดยกมา"
            db.add(MaterialTxn(material_id=it.id, kind="in", qty=op,
                               date=datetime.now(), note="ยอดยกมา"))
        db.commit()
    return RedirectResponse("/materials", status_code=303)


@router.post("/materials/bulk")
async def materials_bulk_add(request: Request, db: Session = Depends(get_db)):
    """เพิ่มวัสดุหลายรายการพร้อมกัน (จากการสแกนรูป/กรอกในตาราง)"""
    form = await request.form()
    names = form.getlist("m_name")
    units, qtys, mins = form.getlist("m_unit"), form.getlist("m_qty"), form.getlist("m_min")
    n = 0
    for i, nm in enumerate(names):
        nm = (nm or "").strip()
        if not nm:
            continue
        it = MaterialItem(name=nm,
                          unit=(units[i].strip() if i < len(units) and units[i] else "") or "หน่วย",
                          min_stock=_to_float(mins[i] if i < len(mins) else "0", 0.0))
        db.add(it); db.flush()
        op = _to_float(qtys[i] if i < len(qtys) else "0", 0.0)
        if op > 0:
            db.add(MaterialTxn(material_id=it.id, kind="in", qty=op,
                               date=datetime.now(), note="ยอดยกมา"))
        n += 1
    db.commit()
    return RedirectResponse(f"/materials?added={n}", status_code=303)


@router.post("/materials/delete-many")
async def materials_delete_many(request: Request, db: Session = Depends(get_db)):
    """ลบวัสดุหลายรายการพร้อมกัน (ติ๊กเลือกในหน้าบัญชีวัสดุ) ลบประวัติรับ-จ่ายของรายการนั้นด้วย เหมือนลบทีละรายการ"""
    form = await request.form()
    ids = {_to_int(v, 0) for v in form.getlist("material_id")} - {0}
    n = 0
    for it in db.query(MaterialItem).filter(MaterialItem.id.in_(ids)).all() if ids else []:
        db.delete(it); n += 1
    db.commit()
    return RedirectResponse(f"/materials?deleted={n}", status_code=303)


@router.post("/materials/{item_id}/delete")
def material_delete(item_id: int, db: Session = Depends(get_db)):
    it = db.get(MaterialItem, item_id)
    if it:
        db.delete(it); db.commit()
    return RedirectResponse("/materials", status_code=303)


@router.get("/materials/{item_id}", response_class=HTMLResponse)
def material_ledger(item_id: int, request: Request, db: Session = Depends(get_db)):
    it = db.get(MaterialItem, item_id)
    if not it:
        return RedirectResponse("/materials", status_code=303)
    from app.services.material_card import ledger_rows
    rows, bal, last_price = ledger_rows(it)
    # ชื่อที่เคยใช้ในช่องรับจาก/จ่ายให้ + ผู้ขาย + บุคลากร ไว้เลือก
    people = sorted({n for (n,) in db.query(MaterialTxn.party).distinct() if n}
                    | {v.name for v in db.query(Vendor).all() if v.name}
                    | {p.name for p in db.query(Person).all() if p.name})
    return templates.TemplateResponse("material_ledger.html", {
        "request": request, "item": it, "rows": rows, "balance": bal,
        "last_price": last_price, "people": people,
        "projects": _material_projects(db),
    })


@router.post("/materials/{item_id}/update")
def material_update(item_id: int, db: Session = Depends(get_db), name: str = Form(""), unit: str = Form(""),
                    category: str = Form(""), spec: str = Form(""), code: str = Form(""), location: str = Form(""),
                    max_stock: str = Form("0"), min_stock: str = Form("0")):
    """แก้หัวบัญชีวัสดุ (ช่องตามแบบบัญชีวัสดุ)"""
    it = db.get(MaterialItem, item_id)
    if it and name.strip():
        it.name, it.unit = name.strip(), unit.strip() or "หน่วย"
        it.category, it.spec, it.code, it.location = category.strip(), spec.strip(), code.strip(), location.strip()
        it.max_stock, it.min_stock = max(_to_float(max_stock, 0.0), 0), max(_to_float(min_stock, 0.0), 0)
        db.commit()
    return RedirectResponse(f"/materials/{item_id}", status_code=303)


@router.get("/materials/{item_id}/card.docx")
def material_card_docx(item_id: int, db: Session = Depends(get_db)):
    from app.services.material_card import render_material_cards
    it = db.get(MaterialItem, item_id)
    if not it:
        return RedirectResponse("/materials", status_code=303)
    return serve_generated(render_material_cards(get_school(db), [it]), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/materials-cards.docx")
def material_cards_docx(db: Session = Depends(get_db), category: str = ""):
    """พิมพ์บัญชีวัสดุรวมเล่ม (ทุกรายการ หรือเฉพาะหมวด) รายการละแผ่น"""
    from app.services.material_card import render_material_cards
    items = db.query(MaterialItem).order_by(MaterialItem.category, MaterialItem.name).all()
    if category:
        items = [i for i in items if ((i.category or "").strip() or "วัสดุทั่วไป") == category]
    if not items:
        return RedirectResponse("/materials", status_code=303)
    return serve_generated(render_material_cards(get_school(db), items), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.post("/materials/{item_id}/txn")
def material_txn_add(item_id: int, db: Session = Depends(get_db),
                     kind: str = Form("in"), qty: str = Form("0"),
                     unit_price: str = Form("0"), date: str = Form(""),
                     ref: str = Form(""), note: str = Form(""), party: str = Form(""),
                     project_id: str = Form("")):
    it = db.get(MaterialItem, item_id)
    over = ""
    if it:
        db.add(MaterialTxn(
            material_id=it.id, kind=("out" if kind == "out" else "in"),
            qty=_to_float(qty, 0.0), unit_price=_to_float(unit_price, 0.0),
            date=parse_be_date(date) or datetime.now(),
            ref=ref.strip(), note=note.strip(), party=party.strip()[:200],
            project_id=(_to_int(project_id, None) if kind != "out" else None),
        ))
        db.commit()
        bal = material_balance(it)
        if kind != "out" and it.max_stock and bal > it.max_stock:
            over = f"?over={bal:g}"
    return RedirectResponse(f"/materials/{item_id}{over}", status_code=303)


@router.post("/materials/txn/{txn_id}/project")
def material_txn_project(txn_id: int, db: Session = Depends(get_db), project_id: str = Form("")):
    """จัดรายการรับเข้าเข้าโครงการ (หรือเอาออก) จากบัญชีวัสดุ ใช้กับวัสดุที่รับเข้าเอง"""
    t = db.get(MaterialTxn, txn_id)
    if t and t.kind == "in":
        pid = _to_int(project_id, None)
        t.project_id = pid if (pid is None or db.get(Project, pid)) else t.project_id
        db.commit()
    return RedirectResponse(f"/materials/{t.material_id}" if t else "/materials", status_code=303)


def _proc_project_id(db, proc):
    """โครงการของเรื่องจัดซื้อ: ผูกตรง หรือผ่านกิจกรรม หรือชื่อที่พิมพ์ไว้ตรงกับในแผน"""
    if proc.project_id:
        return proc.project_id
    from app.models import ProjectActivity
    if proc.activity_id:
        a = db.get(ProjectActivity, proc.activity_id)
        if a:
            return a.project_id
    name = (proc.project_name or "").strip()
    if name:
        p = db.query(Project).filter(Project.name == name).first()
        if p:
            return p.id
    return None


def _material_projects(db):
    """โครงการให้เลือกในบัญชีวัสดุ: ที่ยังใช้งาน + ที่เคยผูกไว้แล้ว เรียงปีใหม่ก่อน"""
    used = {p for (p,) in db.query(MaterialTxn.project_id).filter(MaterialTxn.project_id.isnot(None)).distinct()}
    q = db.query(Project).filter((Project.active.is_(True)) | (Project.id.in_(used or [0])))
    return q.order_by(Project.plan_year.desc(), Project.name).all()


@router.get("/requisitions/project-items")
def requisition_project_items(pid: int, db: Session = Depends(get_db)):
    """วัสดุที่ซื้อในโครงการนี้ (รวมตามวัสดุ) + คงเหลือในคลัง สำหรับเติมใบเบิก
    จำนวนตั้งต้น = ที่ซื้อ แต่ไม่เกินคงเหลือ ไม่ส่งรายการที่คงเหลือ 0"""
    bought = {}
    for t in db.query(MaterialTxn).filter(MaterialTxn.project_id == pid, MaterialTxn.kind == "in"):
        bought[t.material_id] = bought.get(t.material_id, 0) + (t.qty or 0)
    out = []
    for m in db.query(MaterialItem).filter(MaterialItem.id.in_(list(bought) or [0])).order_by(MaterialItem.name):
        bal = material_balance(m)
        if bal <= 0:
            continue
        b = bought[m.id]
        out.append({"id": m.id, "name": m.name, "unit": m.unit or "หน่วย", "bought": b,
                    "bal": bal, "qty": min(b, bal), "short": bal < b})
    p = db.get(Project, pid)
    return {"project": p.name if p else "", "items": out}


@router.post("/materials/txn/{txn_id}/delete")
def material_txn_delete(txn_id: int, db: Session = Depends(get_db)):
    t = db.get(MaterialTxn, txn_id)
    mid = t.material_id if t else None
    if t:
        db.delete(t); db.commit()
    return RedirectResponse(f"/materials/{mid}" if mid else "/materials", status_code=303)


# ============================================================
# เฟส 3.3 - ใบเบิกวัสดุ
# ============================================================
def _acad_year_for_req(db) -> int:
    """ปีการศึกษาปัจจุบันของโรงเรียน (ใช้หาครูประจำชั้นของใบเบิกที่ไม่ได้ระบุปี)"""
    from app.thai_utils import current_academic_year
    sc = get_school(db)
    return getattr(sc, "academic_year", None) or current_academic_year()


@router.get("/requisitions", response_class=HTMLResponse)
def requisitions_page(request: Request, db: Session = Depends(get_db)):
    reqs = db.query(Requisition).order_by(Requisition.id.desc()).all()
    return templates.TemplateResponse("requisitions.html", {
        "request": request, "reqs": reqs,
    })


def _next_req_no(db, d=None) -> str:
    """เลขใบเบิกถัดไป รันต่อจากเลขมากสุดของปีงบเดียวกัน รูปแบบ ลำดับ/ปีงบ"""
    import re
    fy = current_fiscal_year(d) if d else current_fiscal_year()
    n = 0
    for (no,) in db.query(Requisition.req_no).filter(Requisition.req_no.like(f"%/{fy}")):
        m = re.match(r"\s*(\d+)\s*/", no or "")
        if m:
            n = max(n, int(m.group(1)))
    return f"{n + 1}/{fy}"


@router.get("/requisitions/new", response_class=HTMLResponse)
def requisition_new(request: Request, db: Session = Depends(get_db)):
    requested_ids = {int(x) for x in request.query_params.getlist('material_id') if x.isascii() and x.isdigit() and len(x) < 16}
    selected_ids = [x.id for x in db.query(MaterialItem).filter(MaterialItem.id.in_(requested_ids)).order_by(MaterialItem.name).all()] if requested_ids else []
    return templates.TemplateResponse("requisition_form.html", {
        "request": request, "selected_ids": selected_ids, "items": db.query(MaterialItem).order_by(MaterialItem.name).all(),
        "persons": db.query(Person).order_by(Person.name).all(),
        "departments": db.query(Department).order_by(Department.name).all(),
        "today_thai": be_date_input(datetime.now()), "sug_no": _next_req_no(db),
        "req_projects": _req_projects(db),
    })


def _req_projects(db):
    """โครงการที่มีวัสดุซื้อเข้าคลังแล้ว (ให้เลือกดึงรายการตอนเบิก)"""
    ids = {p for (p,) in db.query(MaterialTxn.project_id).filter(
        MaterialTxn.project_id.isnot(None), MaterialTxn.kind == "in").distinct()}
    if not ids:
        return []
    return db.query(Project).filter(Project.id.in_(ids)).order_by(Project.plan_year.desc(), Project.name).all()


@router.post("/requisitions/new")
async def requisition_create(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    req = Requisition(
        req_no=(form.get("req_no") or "").strip(),
        date=parse_be_date(form.get("date")) or datetime.now(),
        requester=(form.get("requester") or "").strip(),
        department=(form.get("department") or "").strip(),
        purpose=(form.get("purpose") or "").strip(),
    )
    if not req.req_no:
        req.req_no = _next_req_no(db, req.date)
    names = form.getlist("item_name")
    qtys = form.getlist("item_qty")
    units = form.getlist("item_unit")
    mids = form.getlist("item_mid")
    for i, nm in enumerate(names):
        nm = (nm or "").strip()
        if not nm:
            continue
        req.items.append(RequisitionItem(
            name=nm, qty=_to_float(qtys[i] if i < len(qtys) else 0, 0.0),
            unit=(units[i] if i < len(units) else "") or "หน่วย",
            material_id=_to_int(mids[i], None) if i < len(mids) and mids[i] else None,
        ))
    if req.items:
        db.add(req); db.commit(); db.refresh(req)
        return RedirectResponse(f"/requisitions/{req.id}", status_code=303)
    return RedirectResponse("/requisitions/new", status_code=303)


@router.get("/requisitions/{req_id}", response_class=HTMLResponse)
def requisition_detail(req_id: int, request: Request, db: Session = Depends(get_db)):
    req = db.get(Requisition, req_id)
    if not req:
        return RedirectResponse("/requisitions", status_code=303)
    # ตรวจยอดคงเหลือพอจ่ายไหม (เฉพาะรายการที่ผูกกับวัสดุในระบบ)
    stock = {}
    for it in req.items:
        if it.material_id:
            m = db.get(MaterialItem, it.material_id)
            stock[it.id] = material_balance(m) if m else None
    return templates.TemplateResponse("requisition_detail.html", {
        "request": request, "req": req, "school": get_school(db), "stock": stock,
        "items": db.query(MaterialItem).order_by(MaterialItem.name).all(),
    })


def _edit_note(note, was, now):
    """หมายเหตุ "แก้จาก X" เก็บจำนวนที่จ่ายครั้งแรกไว้ แก้กี่รอบก็อ้างตัวเลขแรก กลับไปเท่าเดิม = ลบหมายเหตุ"""
    import re
    note = note or ""
    m = re.search(r"แก้จาก (\S+)", note)
    orig = _to_float(m.group(1), was) if m else was
    base = re.sub(r"\s*แก้จาก \S+", "", note).strip()
    if abs(orig - now) < 1e-9:
        return base
    return (base + " " if base else "") + f"แก้จาก {orig:g}"


@router.post("/requisitions/{req_id}/items")
async def requisition_items_update(req_id: int, request: Request, db: Session = Depends(get_db)):
    """แก้รายการในใบเบิก (จำนวน/ลบ/เพิ่ม) ถ้าจ่ายแล้ว ปรับบัญชีวัสดุตามส่วนต่าง
    แก้ตัวเลขในรายการจ่ายเดิมของใบเบิกนี้ตรง ๆ (บัญชีวัสดุตรงกับใบเบิกฉบับสุดท้าย) + หมายเหตุ "แก้จาก X"
    เพิ่มจำนวนแต่คงเหลือไม่พอ = ไม่บันทึกอะไรเลย"""
    from app.services.material_card import last_in_price
    req = db.get(Requisition, req_id)
    if not req:
        return RedirectResponse("/requisitions", status_code=303)
    form = await request.form()
    ids, names, qtys = form.getlist("item_id"), form.getlist("item_name"), form.getlist("item_qty")
    units, mids = form.getlist("item_unit"), form.getlist("item_mid")
    old = {it.id: it for it in req.items}
    keep = set()
    for i, nm in enumerate(names):
        q = max(_to_float(qtys[i] if i < len(qtys) else 0, 0.0), 0.0)
        iid = _to_int(ids[i], None) if i < len(ids) and ids[i] else None
        if iid in old:
            it = old[iid]; keep.add(iid)
            it.qty = q
            if i < len(units) and units[i].strip():
                it.unit = units[i].strip()
            continue
        nm = (nm or "").strip()
        if not nm:
            continue
        req.items.append(RequisitionItem(
            name=nm, qty=q, unit=((units[i] if i < len(units) else "") or "หน่วย").strip(),
            material_id=_to_int(mids[i], None) if i < len(mids) and mids[i] else None))
    for iid, it in old.items():
        if iid not in keep:
            req.items.remove(it); db.delete(it)
    if not req.items:
        db.rollback()
        return RedirectResponse(f"/requisitions/{req_id}?err=empty", status_code=303)
    if req.status == "จ่ายแล้ว":
        need = {}
        for it in req.items:
            if it.material_id:
                need[it.material_id] = need.get(it.material_id, 0) + (it.qty or 0)
        txns = {}
        for t in db.query(MaterialTxn).filter(MaterialTxn.requisition_id == req.id, MaterialTxn.kind == "out"):
            txns.setdefault(t.material_id, []).append(t)
        short = []
        for mid in set(need) | set(txns):
            was = sum(t.qty or 0 for t in txns.get(mid, []))
            now = need.get(mid, 0)
            m = db.get(MaterialItem, mid)
            if now > was and m and material_balance(m) < now - was:
                short.append(f"{m.name} (ขาด {now - was - material_balance(m):g})")
                continue
            ts = sorted(txns.get(mid, []), key=lambda t: t.id)
            if now <= 0:
                for t in ts:
                    db.delete(t)
            elif ts:
                first = ts[0]
                first.note = _edit_note(first.note, was, now)
                first.qty = now
                for t in ts[1:]:
                    db.delete(t)
            else:
                db.add(MaterialTxn(material_id=mid, kind="out", qty=now, date=req.date or datetime.now(),
                                   ref=f"ใบเบิก {req.req_no or req.id}", requisition_id=req.id,
                                   party=req.requester or "", unit_price=last_in_price(m) if m else 0,
                                   note="เพิ่มภายหลัง"))
        if short:
            db.rollback()
            from urllib.parse import quote
            return RedirectResponse(f"/requisitions/{req_id}?short=" + quote(", ".join(short)), status_code=303)
    db.commit()
    return RedirectResponse(f"/requisitions/{req_id}?edited=1", status_code=303)


@router.post("/requisitions/{req_id}/issue")
def requisition_issue(req_id: int, db: Session = Depends(get_db)):
    """ยืนยันจ่ายวัสดุ: สร้างรายการจ่ายออกในบัญชีวัสดุ + เปลี่ยนสถานะ"""
    req = db.get(Requisition, req_id)
    if req and req.status != "จ่ายแล้ว":
        for it in req.items:
            if it.material_id:
                from app.services.material_card import last_in_price
                db.add(MaterialTxn(
                    material_id=it.material_id, kind="out", qty=it.qty or 0,
                    date=req.date or datetime.now(),
                    ref=f"ใบเบิก {req.req_no or req.id}", requisition_id=req.id,
                    party=req.requester or "",
                    unit_price=last_in_price(db.get(MaterialItem, it.material_id)),
                ))
        req.status = "จ่ายแล้ว"
        db.commit()
    return RedirectResponse(f"/requisitions/{req_id}?issued=1", status_code=303)


@router.post("/requisitions/{req_id}/delete")
def requisition_delete(req_id: int, db: Session = Depends(get_db)):
    req = db.get(Requisition, req_id)
    if req:
        # ลบรายการจ่ายออกที่ผูกกับใบเบิกนี้ด้วย (คืนสต๊อก)
        db.query(MaterialTxn).filter(MaterialTxn.requisition_id == req_id).delete()
        db.delete(req); db.commit()
    return RedirectResponse("/requisitions", status_code=303)


@router.get("/requisitions/{req_id}/print")
def requisition_print(req_id: int, db: Session = Depends(get_db)):
    from app.services.req_doc import render_requisition
    req = db.get(Requisition, req_id)
    if not req:
        return RedirectResponse("/requisitions", status_code=303)
    # ใบเบิกหนังสือเรียนรายห้อง -> แนบใบรับให้นักเรียนลงลายมือชื่อท้ายใบเบิก
    receipt = None
    if (req.for_level or "").strip():
        from app.models import Student, AcadClass, Person
        lv, rm = (req.for_level or "").strip(), (req.for_room or "").strip()
        students = (db.query(Student)
                    .filter(Student.level == lv, Student.room == rm)
                    .order_by(Student.student_no, Student.name).all())
        advisor = ""
        k = (db.query(AcadClass)
             .filter_by(year=req.year or _acad_year_for_req(db), level=lv, room=rm).first())
        if k:
            names = [db.get(Person, pid).name for pid in (k.homeroom_id, k.co_homeroom_id)
                     if pid and db.get(Person, pid)]
            advisor = " และ".join(n for n in names if n)
        books = []
        for it in req.items:
            price = 0.0
            if it.material_id:
                mi = db.get(MaterialItem, it.material_id)
                ins = [t.unit_price for t in (mi.txns if mi else []) 
                       if t.kind == "in" and (t.unit_price or 0) > 0]
                price = ins[-1] if ins else 0.0
            books.append({"name": it.name, "qty": it.qty or 0,
                          "unit": it.unit or "เล่ม", "price": price})
        receipt = {"year": req.year or "", "level": lv, "room": rm, "advisor": advisor,
                   "students": students, "books": books}
    path = render_requisition(req, get_school(db), receipt=receipt)
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# ============================================================
# เฟส 3.4 - นำเข้าครุภัณฑ์/วัสดุ จากเรื่องจัดซื้อ (อัตโนมัติ)
# ============================================================
@router.get("/procurement/{proc_id}/to-register", response_class=HTMLResponse)
def to_register_page(proc_id: int, request: Request, db: Session = Depends(get_db)):
    proc = db.get(Procurement, proc_id)
    if not proc:
        return RedirectResponse("/procurement", status_code=303)
    # เดาประเภทให้: ราคา/หน่วย ≥ เกณฑ์ครุภัณฑ์ (10,000) -> ครุภัณฑ์, ไม่งั้น -> วัสดุ
    ASSET_THRESHOLD = 10000
    from app.services.register_import import import_history
    done, suspected = import_history(db, proc)
    rows = []
    for it in proc.items:
        guess = "asset" if (it.unit_price or 0) >= ASSET_THRESHOLD else "material"
        rows.append({"it": it, "guess": guess, "imported": it.id in done, "suspected": it.id in suspected})
    return templates.TemplateResponse("to_register.html", {
        "request": request, "p": proc, "rows": rows,
        "categories": CATEGORIES, "asset_threshold": ASSET_THRESHOLD, "has_imported": bool(done), "has_suspected": bool(suspected),
    })


@router.post("/procurement/{proc_id}/to-register")
async def to_register_save(proc_id: int, request: Request, db: Session = Depends(get_db)):
    from sqlalchemy import update
    from app.services.register_import import import_history, reserve_import
    form = await request.form()
    # Acquire a write lock before reading history so concurrent imports cannot duplicate stock.
    db.execute(update(Procurement).where(Procurement.id == proc_id).values(id=proc_id))
    proc = db.get(Procurement, proc_id)
    if not proc:
        return RedirectResponse("/procurement", status_code=303)
    done, suspected = import_history(db, proc)
    if any(it.id in suspected and form.get(f'dest_{i}') in ('asset', 'material') for i, it in enumerate(proc.items)) and form.get('confirm_legacy') != '1':
        db.rollback()
        return RedirectResponse(f'/procurement/{proc_id}/to-register?warning=legacy', status_code=303)
    vendor_name = proc.vendor.name if proc.vendor else ""
    n_asset = n_material = skipped = 0
    for idx, it in enumerate(proc.items):
        dest = form.get(f"dest_{idx}")        # asset / material / skip
        if dest not in ('asset', 'material'):
            continue
        if not reserve_import(db, proc.id, it.id, dest):
            skipped += 1
            continue
        if dest == "asset":
            qty = int(it.quantity or 1)
            category = form.get(f"cat_{idx}") or "ครุภัณฑ์สำนักงาน"
            life = CATEGORY_LIFE.get(category, 10)
            # ครุภัณฑ์ 1 ชิ้น = 1 ระเบียน (แยกตามจำนวน)
            for _ in range(max(qty, 1)):
                db.add(Asset(
                    name=it.name, category=category, cost=it.unit_price or 0,
                    useful_life=life, salvage_value=1.0,
                    acquired_date=proc.order_date or proc.request_date,
                    funding_source=proc.budget_source or "", vendor_name=vendor_name,
                    procurement_id=proc.id,
                ))
                n_asset += 1
        elif dest == "material":
            # หาวัสดุชื่อเดียวกัน ถ้าไม่มีสร้างใหม่ แล้วบันทึกรับเข้า
            m = db.query(MaterialItem).filter(MaterialItem.name == it.name, MaterialItem.unit == (it.unit or "หน่วย")).first()
            if not m:
                m = MaterialItem(name=it.name, unit=it.unit or "หน่วย")
                db.add(m); db.flush()
            db.add(MaterialTxn(
                material_id=m.id, kind="in", qty=it.quantity or 0,
                unit_price=it.unit_price or 0,
                date=proc.inspect_date or proc.order_date or proc.request_date or datetime.now(),
                ref=proc.inspect_memo_no or proc.order_no or proc.memo_no or f"เรื่องจัดซื้อ {proc.id}",
                party=(proc.vendor.name if proc.vendor else ""),
                project_id=_proc_project_id(db, proc),
            ))
            n_material += 1
    db.commit()
    return RedirectResponse(
        f"/procurement/{proc_id}/to-register?imported_assets={n_asset}&imported_materials={n_material}&skipped={skipped}", status_code=303)


@router.post("/settings/officers")
def officer_add(db: Session = Depends(get_db), role: str = Form(""), name: str = Form("")):
    from app.models import StaffOfficer
    from fastapi import HTTPException
    from sqlalchemy.exc import IntegrityError
    name = " ".join(name.split())
    if role not in staff.ROLES or not name or len(name) > 200:
        raise HTTPException(400, "กรุณาระบุชื่อเจ้าหน้าที่ให้ถูกต้อง")
    if not db.query(StaffOfficer).filter_by(role=role, name=name).first():
        db.add(StaffOfficer(role=role, name=name))
        try: db.commit()
        except IntegrityError:
            db.rollback()
            if not db.query(StaffOfficer).filter_by(role=role, name=name).first(): raise
    return JSONResponse({"name": name, "role": role})


@router.post("/settings/officers/delete")
def officer_delete(db: Session = Depends(get_db), role: str = Form(""), name: str = Form("")):
    """เอาชื่อออกจากตัวเลือก เรื่องเก่าที่ใช้ชื่อนี้ยังเหมือนเดิม เพราะเก็บชื่อไว้กับเรื่องแล้ว"""
    from app.models import StaffOfficer
    from fastapi import HTTPException
    if role not in staff.ROLES:
        raise HTTPException(400, "ตำแหน่งไม่ถูกต้อง")
    if (getattr(get_school(db), role, "") or "").strip() == name.strip():
        raise HTTPException(400, "คนนี้เป็นคนเริ่มต้นอยู่ เลือกคนอื่นแล้วบันทึกก่อนจึงลบได้")
    db.query(StaffOfficer).filter_by(role=role, name=name.strip()).delete()
    db.commit()
    return JSONResponse({"name": name.strip(), "role": role})


@router.get('/home/approvals',response_class=HTMLResponse)
def home_approvals(request:Request,db:Session=Depends(get_db),status:str='pending'):
    from app.services.home_dashboard import build
    home=build(db,request.session)
    names={'pending':'รอ ผอ. อนุมัติ','approved':'อนุมัติแล้วใน 7 วันที่ผ่านมา','returned':'ส่งกลับให้แก้','stale':'ต้องส่งอนุมัติใหม่'}
    return templates.TemplateResponse('home_items.html',dict(request=request,title=names.get(status,'รายการอนุมัติ'),items=home['approval'].get(status,[]),updates=[]))

# ชื่อโฟลเดอร์ของ URL ที่ไม่มีหน้าของตัวเอง: ปุ่มย้อนกลับ/ลิงก์หน้าหลักของส่วนเคยพามาที่นี่แล้วขึ้น 404
@router.get("/account")
def account_root():
    return RedirectResponse("/account/profile", status_code=303)


@router.get("/me")
@router.get("/home")
def personal_root():
    return RedirectResponse("/", status_code=303)


@router.get('/home/letters',response_class=HTMLResponse)
def home_letters(request:Request,db:Session=Depends(get_db),group:str=''):
    from app.services.home_dashboard import build
    home=build(db,request.session)
    if home['teacher']:return RedirectResponse('/me/letters',303)
    if 'admin' not in home['allowed']:raise HTTPException(403,'ไม่มีสิทธิ์ติดตามหนังสือรับ')
    groups=home.get('letter_groups',{})
    rows=groups.get(group,[]) if group else {r.id:r for values in groups.values() for r in values}.values()
    items=[dict(title=r.subject,href=f'/admin/incoming/{r.id}',note=f'รับทราบแล้ว {sum(bool(c.ack_at) for c in r.recipients)}/{len(r.recipients)} คน') for r in rows]
    return templates.TemplateResponse('home_items.html',dict(request=request,title='ติดตามหนังสือรับ',items=items,updates=[]))

@router.get('/system-updates',response_class=HTMLResponse)
def system_updates(request:Request):
    from app.services.home_dashboard import UPDATES
    return templates.TemplateResponse('home_items.html',dict(request=request,title='อัปเดตระบบ',items=[],updates=UPDATES))
