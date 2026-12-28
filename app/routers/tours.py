"""ทัวร์สอนใช้งาน: เก็บความคืบหน้ารายบัญชี + หน้าศูนย์สอนใช้งาน (/tours)

ตัวเล่นทัวร์อยู่ที่ static/tour.js ตัวทัวร์อยู่ที่ static/tours.js
"""
import json
from datetime import datetime

from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import TourProgress
from app.modules import MODULE_KEYS
from app.templating import templates

router = APIRouter()

# รายการทัวร์ที่แสดงในศูนย์สอนใช้งาน (ตัวขั้นอยู่ใน static/tours.js ใช้ id เดียวกัน)
TOURS = [
    {"id": "school_setup", "title": "ตั้งค่าเริ่มต้นโรงเรียน", "desc": "ชื่อโรงเรียน ผู้บริหาร เจ้าหน้าที่", "mins": 5, "start": "/settings", "mod": None},
    {"id": "proc_receive", "title": "ตรวจรับ ลงบัญชีวัสดุ แล้วทำใบเบิก", "desc": "", "mins": 6, "start": "/procurement", "mod": "procurement"},
    {"id": "fin_setup", "title": "ตั้งค่าทะเบียนคุมเงิน: สร้างบัญชีและหมวดย่อย", "desc": "", "mins": 6, "start": "/finance/accounts", "mod": "finance"},
    {"id": "fin_receive", "title": "รับเงินเข้าทะเบียนคุมเงิน และยกยอดปีใหม่", "desc": "", "mins": 5, "start": "/finance/accounts", "mod": "finance"},
    {"id": "fin_disburse", "title": "บันทึกขอเบิกจ่ายและหักภาษี", "desc": "", "mins": 6, "start": "/finance/disburse", "mod": "finance"},
    {"id": "leave_mobile", "title": "ครูส่งใบลาจากมือถือ", "desc": "", "mins": 3, "start": "/me/leave", "mod": None},
    # อาหารกลางวัน: หนึ่งทัวร์ต่อหนึ่งรูปแบบ (lunch_<operate_mode>) ผู้ใช้เลือกรูปแบบก่อนเริ่ม
    {"id": "lunch_hire", "title": "อาหารกลางวัน: จ้างเหมาทำอาหารส่ง", "desc": "ร้านหรือผู้รับจ้างทำอาหารสำเร็จมาส่ง", "mins": 8, "start": "/lunch", "mod": "lunch"},
    {"id": "lunch_person", "title": "อาหารกลางวัน: จ้างแม่ครัว โรงเรียนซื้อวัตถุดิบ", "desc": "จ้างคนทำ และยืมเงินซื้อวัตถุดิบ", "mins": 10, "start": "/lunch", "mod": "lunch"},
    {"id": "lunch_ingredient", "title": "อาหารกลางวัน: ซื้อวัตถุดิบมาทำเอง", "desc": "ไม่จ้างคน ยืมเงินซื้อวัตถุดิบ", "mins": 8, "start": "/lunch", "mod": "lunch"},
    {"id": "lunch_self", "title": "อาหารกลางวัน: โรงเรียนดำเนินการเอง", "desc": "ไม่ออกเอกสารจัดซื้อจัดจ้าง จัดเมนูและลงรับจ่าย", "mins": 4, "start": "/lunch", "mod": "lunch"},
    {"id": "proc_first", "title": "ทำเรื่องซื้อวัสดุครั้งแรก", "desc": "ตั้งแต่สร้างเรื่อง จนถึงพิมพ์เอกสารทั้งชุด", "mins": 8, "start": "/procurement", "mod": "procurement"},
]


def _uid(request: Request) -> int:
    s = request.session
    if s.get("student_id") or s.get("sandbox_ro"):
        return 0
    return int(s.get("uid") or 0)


SEEN = "seen:"     # แถวใน tour_progress ที่จำว่าบัญชีนี้เคยเห็นป้ายสอนใช้งานของงานนั้นแล้ว เช่น seen:lunch


def allowed_ids(request: Request) -> list:
    """ทัวร์ที่บัญชีนี้ทำตามได้จริง (ด่านเดียวกับ tenant_auth ใน main.py) ไม่ชวนทำงานที่เปิดหน้าไม่ได้"""
    from app.accounts import can_use_module, get_account_access
    from app.modules import parse_modules
    from app.services.access import OWNER_ONLY, denied
    tid = request.session.get("tid")
    acc = get_account_access(_uid(request))
    if not tid or not acc:
        return []
    owner = bool(acc.get("is_owner"))
    viewer = bool(acc.get("is_director")) and not owner       # ผอ. ดูอย่างเดียว บันทึกไม่ได้
    mine = parse_modules(acc.get("modules"))
    out = []
    for t in TOURS:
        if t["mod"]:
            ok = not viewer and (owner or t["mod"] in mine) and can_use_module(tid, t["mod"])
        else:
            ok = not (viewer and t["start"].startswith(OWNER_ONLY)) and not denied(t["start"], acc)
        if ok:
            out.append(t["id"])
    return out


def lunch_state(db: Session) -> dict:
    """แต่ละรูปแบบทำถึงไหนแล้วในปีการศึกษานี้ ทัวร์จะได้เริ่มที่ขั้นที่ยังไม่ทำ ไม่สร้างโครงการซ้ำ

    {mode: {at: project|round|plan, pid, rid}} · at=project ยังไม่มีโครงการ · round ยังไม่มีรอบที่เปิดอยู่
    """
    from app.models import LunchProgram
    from app.routers.lunch import OPERATE_MODES, _current_academic_year
    out = {m: {"at": "project"} for m in OPERATE_MODES}
    progs = (db.query(LunchProgram).filter(LunchProgram.year >= _current_academic_year(),
             (LunchProgram.pool == 0) | LunchProgram.pool.is_(None)).order_by(LunchProgram.id).all())
    for p in progs:                                            # โครงการล่าสุดของรูปแบบนั้นชนะ
        m = p.operate_mode or "hire"
        if m not in out:
            continue
        rnd = max((r for r in p.rounds if (r.status or "") != "จ่ายแล้ว"), key=lambda r: r.id, default=None)
        out[m] = {"at": "plan", "pid": p.id, "rid": rnd.id} if rnd else {"at": "round", "pid": p.id}
    return out


@router.get("/me/tour")
def tour_get(request: Request, mod: str = "", db: Session = Depends(get_db)):
    uid = _uid(request)
    if not uid:
        return JSONResponse({"ok": False})
    rows = db.query(TourProgress).filter(TourProgress.uid == uid).all()
    allow = allowed_ids(request)
    out = {"ok": True, "allow": allow,
           "seen": [r.tour[len(SEEN):] for r in rows if r.tour.startswith(SEEN)],
           "tours": {r.tour: {"step": r.step or 0, "done": bool(r.done)} for r in rows if not r.tour.startswith(SEEN)}}
    if mod == "lunch" and "lunch_hire" in allow:
        out["lunch"] = lunch_state(db)
    return out


@router.post("/me/tour")
async def tour_save(request: Request, db: Session = Depends(get_db)):
    uid = _uid(request)
    if not uid:
        return JSONResponse({"ok": False}, status_code=403)
    try:
        body = json.loads(await request.body() or b"{}")
    except ValueError:
        body = {}
    seen = str(body.get("seen") or "")
    if seen:                                   # เห็นป้ายสอนใช้งานของงานนี้แล้ว ไม่ต้องขึ้นเองอีก ทุกเครื่องของบัญชีนี้
        if seen != "home" and seen not in MODULE_KEYS:
            return JSONResponse({"ok": False}, status_code=400)
        if not db.query(TourProgress).filter(TourProgress.uid == uid, TourProgress.tour == SEEN + seen).first():
            db.add(TourProgress(uid=uid, tour=SEEN + seen, done=True))
            db.commit()
        return {"ok": True}
    tid = str(body.get("tour") or "")[:40]
    if tid not in {t["id"] for t in TOURS}:
        return JSONResponse({"ok": False}, status_code=400)
    r = db.query(TourProgress).filter(TourProgress.uid == uid, TourProgress.tour == tid).first()
    if not r:
        r = TourProgress(uid=uid, tour=tid)
        db.add(r)
    try:
        r.step = max(0, min(int(body.get("step") or 0), 500))
    except (TypeError, ValueError):
        r.step = 0
    if body.get("done"):
        r.done = True
    r.updated_at = datetime.now()
    db.commit()
    return {"ok": True}


@router.get("/tours", response_class=HTMLResponse)
def tours_page(request: Request, db: Session = Depends(get_db)):
    uid = _uid(request)
    allow = allowed_ids(request) if uid else []
    prog = {}
    if uid:
        prog = {r.tour: r for r in db.query(TourProgress).filter(TourProgress.uid == uid).all()}
    return templates.TemplateResponse("tours.html", {"request": request, "tours": [t for t in TOURS if t["id"] in allow], "prog": prog})
