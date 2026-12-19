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
    {"id": "proc_first", "title": "ทำเรื่องซื้อวัสดุครั้งแรก", "desc": "ตั้งแต่สร้างเรื่อง จนถึงพิมพ์เอกสารทั้งชุด", "mins": 8, "start": "/procurement", "mod": "procurement"},
]


def _uid(request: Request) -> int:
    s = request.session
    if s.get("student_id") or s.get("sandbox_ro"):
        return 0
    return int(s.get("uid") or 0)


@router.get("/me/tour")
def tour_get(request: Request, db: Session = Depends(get_db)):
    uid = _uid(request)
    if not uid:
        return JSONResponse({"ok": False})
    rows = db.query(TourProgress).filter(TourProgress.uid == uid).all()
    return {"ok": True, "tours": {r.tour: {"step": r.step or 0, "done": bool(r.done)} for r in rows}}


@router.post("/me/tour")
async def tour_save(request: Request, db: Session = Depends(get_db)):
    uid = _uid(request)
    if not uid:
        return JSONResponse({"ok": False}, status_code=403)
    try:
        body = json.loads(await request.body() or b"{}")
    except ValueError:
        body = {}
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
    prog = {}
    if uid:
        prog = {r.tour: r for r in db.query(TourProgress).filter(TourProgress.uid == uid).all()}
    return templates.TemplateResponse("tours.html", {"request": request, "tours": TOURS, "prog": prog})
