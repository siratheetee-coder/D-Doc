"""ร่างฟอร์มบนเซิร์ฟเวอร์ (กดบันทึกร่าง แล้วเปิดทำต่อได้จากทุกเครื่อง)

สคริปต์ static/form-draft.js เป็นผู้เรียกใช้ ร่างเป็นของบัญชีผู้ใช้คนเดียว คนอื่นในโรงเรียนไม่เห็น
"""
import json
from datetime import datetime, timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import FormDraft
from app.templating import templates

router = APIRouter()

KEEP_DAYS = 60
MAX_PER_USER = 50
MAX_BYTES = 400_000


def _uid(request: Request) -> int:
    s = request.session
    if s.get("student_id") or s.get("sandbox_ro"):
        return 0
    return int(s.get("uid") or 0)


def _clean_page(v) -> str:
    u = urlparse(str(v or ""))
    if u.scheme or u.netloc or not u.path.startswith("/") or u.path.startswith("//"):
        return ""
    q = "&".join(x for x in (u.query or "").split("&") if x and not x.startswith("draft="))
    return (u.path + ("?" + q if q else ""))[:400]


def _mine(db, request, did):
    uid = _uid(request)
    d = db.get(FormDraft, did) if uid else None
    return d if d and d.uid == uid else None


def _prune(db, uid):
    old = datetime.now() - timedelta(days=KEEP_DAYS)
    db.query(FormDraft).filter(FormDraft.uid == uid, FormDraft.updated_at < old).delete()


@router.post("/me/drafts/save")
async def draft_save(request: Request, db: Session = Depends(get_db)):
    uid = _uid(request)
    if not uid:
        return JSONResponse({"ok": False, "err": "ไม่มีสิทธิ์"}, status_code=403)
    raw = await request.body()
    if len(raw) > MAX_BYTES:
        return JSONResponse({"ok": False, "err": "ร่างใหญ่เกินไป"}, status_code=413)
    try:
        body = json.loads(raw or b"{}")
    except ValueError:
        return JSONResponse({"ok": False, "err": "ข้อมูลไม่ถูกต้อง"}, status_code=400)
    page = _clean_page(body.get("page"))
    data = body.get("d")
    if not page or not isinstance(data, dict):
        return JSONResponse({"ok": False, "err": "ข้อมูลไม่ถูกต้อง"}, status_code=400)
    clean = {}
    for k, v in list(data.items())[:600]:
        if isinstance(v, list):
            clean[str(k)[:80]] = [x if x is None or isinstance(x, (int, list)) else str(x)[:5000] for x in v[:400]]
    d = _mine(db, request, int(body.get("id") or 0))
    if d is None:
        _prune(db, uid)
        if db.query(FormDraft).filter(FormDraft.uid == uid).count() >= MAX_PER_USER:
            return JSONResponse({"ok": False, "err": f"มีร่างครบ {MAX_PER_USER} รายการแล้ว ลบร่างเก่าที่หน้า ร่างของฉัน ก่อน"},
                                status_code=409)
        d = FormDraft(uid=uid, page=page)
        db.add(d)
    d.page = page
    d.action = _clean_page(body.get("action"))
    d.title = (str(body.get("title") or "").strip() or "ร่างไม่มีชื่อ")[:120]
    d.data = json.dumps(clean, ensure_ascii=False)
    d.updated_at = datetime.now()
    db.commit()
    return {"ok": True, "id": d.id, "at": d.updated_at.strftime("%H:%M")}


@router.get("/me/drafts/list")
def draft_list(request: Request, page: str = "", db: Session = Depends(get_db)):
    uid = _uid(request)
    p = _clean_page(page)
    if not uid or not p:
        return {"items": []}
    rows = (db.query(FormDraft).filter(FormDraft.uid == uid, FormDraft.page == p)
            .order_by(FormDraft.updated_at.desc()).limit(10).all())
    return {"items": [{"id": r.id, "title": r.title, "at": r.updated_at.strftime("%d/%m %H:%M")} for r in rows]}


@router.get("/me/drafts/{did}.json")
def draft_get(did: int, request: Request, db: Session = Depends(get_db)):
    d = _mine(db, request, did)
    if not d:
        return JSONResponse({"ok": False}, status_code=404)
    return {"ok": True, "id": d.id, "page": d.page, "title": d.title, "d": json.loads(d.data or "{}")}


@router.post("/me/drafts/{did}/delete")
def draft_delete(did: int, request: Request, db: Session = Depends(get_db)):
    d = _mine(db, request, did)
    if d:
        db.delete(d)
        db.commit()
    if "application/json" in (request.headers.get("accept") or ""):
        return {"ok": True}
    return RedirectResponse("/me/drafts?msg=del", status_code=303)


@router.get("/me/drafts", response_class=HTMLResponse)
def draft_page(request: Request, db: Session = Depends(get_db), msg: str = ""):
    uid = _uid(request)
    rows = []
    if uid:
        _prune(db, uid)
        db.commit()
        rows = db.query(FormDraft).filter(FormDraft.uid == uid).order_by(FormDraft.updated_at.desc()).all()
    from app.services.search import PAGES
    names = sorted(((p[1], p[0]) for p in PAGES), key=lambda x: -len(x[0]))

    def where(page):
        path = page.split("?")[0]
        for pre, nm in names:
            if path == pre or (pre != "/" and path.startswith(pre + "/")):
                return nm
        return path
    items = [{"r": r, "where": where(r.page),
              "href": r.page + ("&" if "?" in r.page else "?") + f"draft={r.id}"} for r in rows]
    return templates.TemplateResponse("my_drafts.html", {"request": request, "items": items, "msg": msg,
                                                         "keep": KEEP_DAYS})


def drop_after_submit(uid, did) -> None:
    """เรียกจาก middleware หลังส่งฟอร์มสำเร็จ (ยังอยู่ในบริบทโรงเรียนของคำขอนั้น)"""
    from app.tenancy import current_school_id, session_for
    try:
        did, uid = int(did), int(uid or 0)
    except (TypeError, ValueError):
        return
    if not uid:
        return
    db = session_for(current_school_id.get())
    try:
        db.query(FormDraft).filter(FormDraft.id == did, FormDraft.uid == uid).delete()
        db.commit()
    finally:
        db.close()
