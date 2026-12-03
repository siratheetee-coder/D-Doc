"""ไอดีนักเรียนในหน้าจัดการผู้ใช้ (ไอดีหลักเท่านั้น)
ใช้ทะเบียนนักเรียนกลาง ไม่ต้องมีงานวิชาการ ไอดีชุดเดียวกับหน้าไอดีนักเรียนของงานวิชาการ"""
from urllib.parse import quote

from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app import accounts as acc
from app.database import get_db
from app.models import Student
from app.routers.pages import get_school
from app.templating import templates
from app.thai_utils import SCHOOL_LEVELS

router = APIRouter()
_OUT = ("จบการศึกษา", "ย้ายออก")


def _owner(request: Request) -> bool:
    return bool(request.session.get("owner"))


def _cls(st) -> str:
    return (st.level or "") + ("/" + st.room if st.room else "")


def _sort_key(st):
    lv = st.level or ""
    return (SCHOOL_LEVELS.index(lv) if lv in SCHOOL_LEVELS else 99, st.room or "", st.student_no or "", st.name or "")


def _back(msg="", err=""):
    q = "&".join(k + "=" + quote(v) for k, v in (("msg", msg), ("err", err)) if v)
    return RedirectResponse("/users/students" + ("?" + q if q else ""), status_code=303)


def _cards(request, db, cards, sts):
    import base64
    from app.services import totp as _t
    base = str(request.base_url).rstrip("/") + "/login?u="
    for c in cards:
        st = sts.get(c["student_id"])
        c["cls"] = _cls(st) if st else ""
        png = _t.qr_png(base + quote(c["username"]))
        c["qr"] = ("data:image/png;base64," + base64.b64encode(png).decode()) if png else ""
    return templates.TemplateResponse("student_cards.html", {
        "request": request, "school": get_school(db), "klass": None, "label": lambda k: "",
        "cards": cards, "login_url": str(request.base_url).rstrip("/") + "/login"})


@router.get("/users/students", response_class=HTMLResponse)
def page(request: Request, db: Session = Depends(get_db), msg: str = "", err: str = ""):
    if not _owner(request):
        return RedirectResponse("/", status_code=303)
    tid = request.session.get("tid")
    school = get_school(db)
    sts = sorted([s for s in db.query(Student).all() if (s.level or "") not in _OUT], key=_sort_key)
    accs = acc.student_accounts(tid)
    levels = [lv for lv in SCHOOL_LEVELS if any(s.level == lv for s in sts)]
    return templates.TemplateResponse("users_students.html", {
        "request": request, "students": sts, "accs": accs, "levels": levels, "cls": _cls,
        "allowed": acc.student_portal_allowed(tid), "on": bool(getattr(school, "student_portal", False)),
        "acad": "academic" in acc.tenant_modules(tid), "msg": msg, "err": err,
        "n_has": sum(1 for s in sts if s.id in accs),
        "n_off": sum(1 for s in sts if s.id in accs and not accs[s.id]["active"]),
    })


@router.post("/users/students/portal")
def portal(request: Request, db: Session = Depends(get_db), on: str = Form("")):
    if not _owner(request) or not acc.student_portal_allowed(request.session.get("tid")):
        return _back()
    school = get_school(db)
    school.student_portal = on == "1"
    db.commit()
    return _back("เปิดให้นักเรียนเข้าดูแล้ว" if school.student_portal else "ปิดการเข้าดูของนักเรียนแล้ว")


@router.post("/users/students/create", response_class=HTMLResponse)
async def create(request: Request, db: Session = Depends(get_db)):
    tid = request.session.get("tid")
    if not _owner(request) or not acc.student_portal_allowed(tid):
        return _back()
    form = await request.form()
    ids = {int(x) for x in form.getlist("sid") if str(x).isdigit()}
    sts = {s.id: s for s in db.query(Student).filter(Student.id.in_(list(ids) or [0])).all()}
    cards = acc.create_student_accounts(tid, [
        {"student_id": s.id, "student_no": s.student_no, "name": s.name, "level": s.level}
        for s in sorted(sts.values(), key=_sort_key)])
    if not cards:
        return _back(err="ไม่มีนักเรียนที่ต้องสร้างไอดี (เลือกนักเรียนที่ยังไม่มีไอดี)")
    return _cards(request, db, cards, sts)


@router.post("/users/students/{sid}/reset", response_class=HTMLResponse)
def reset(sid: int, request: Request, db: Session = Depends(get_db)):
    tid = request.session.get("tid")
    st = db.get(Student, sid)
    if not _owner(request) or not st or not acc.student_portal_allowed(tid):
        return _back()
    card = acc.reset_student_password(tid, sid, st.level)
    if not card:
        return _back(err="นักเรียนคนนี้ยังไม่มีไอดี")
    return _cards(request, db, [card], {sid: st})


@router.post("/users/students/{sid}/active")
def active(sid: int, request: Request, on: str = Form("")):
    if not _owner(request):
        return _back()
    acc.set_student_active(request.session.get("tid"), sid, on == "1")
    return _back("เปิดบัญชีแล้ว" if on == "1" else "ปิดบัญชีแล้ว")


# ---------------- อีเมลครู/บุคลากร (ย้ายมาจากหน้าบัญชีครูและอีเมลของงานธุรการ) ----------------
def _email_ok(request: Request) -> bool:
    """ไอดีหลัก หรือเจ้าหน้าที่ที่มีสิทธิ์งานธุรการ (ใช้ตอนเวียนหนังสือ)"""
    s = request.session
    return bool(s.get("owner") or s.get("director") or "admin" in (s.get("mods") or "").split(","))


@router.get("/users/emails", response_class=HTMLResponse)
def emails_page(request: Request, db: Session = Depends(get_db), msg: str = "", err: str = ""):
    from app.accounts import list_teacher_accounts
    from app.models import Person
    if not _email_ok(request):
        return RedirectResponse("/", status_code=303)
    tid = request.session.get("tid")
    linked = {a["person_id"] for a in list_teacher_accounts(tid)} if tid else set()
    people = db.query(Person).filter(Person.active == True).order_by(Person.id).all()  # noqa: E712
    return templates.TemplateResponse("users_emails.html", {
        "request": request, "people": people, "linked": linked, "msg": msg, "err": err,
        "owner": bool(request.session.get("owner")),
        "n_email": sum(1 for p in people if (p.email or "").strip()),
    })


@router.post("/users/emails")
async def emails_save(request: Request, db: Session = Depends(get_db)):
    from app.models import Person
    from app.routers.admin import _clean_email
    if not _email_ok(request):
        return RedirectResponse("/", status_code=303)
    form = await request.form()
    n, bad = 0, []
    for key in form.keys():
        if not key.startswith("email_") or not key[6:].isdigit():
            continue
        p = db.get(Person, int(key[6:]))
        if not p:
            continue
        v = _clean_email(form.get(key))
        if v is None:
            bad.append(p.name)
        elif v != (p.email or "").strip():
            p.email = v
            n += 1
    db.commit()
    q = "msg=" + quote(f"บันทึกอีเมล {n} คน")
    if bad:
        q += "&err=" + quote("อีเมลไม่ถูกรูปแบบ: " + ", ".join(bad[:5]))
    return RedirectResponse("/users/emails?" + q, status_code=303)
