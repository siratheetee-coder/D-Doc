# -*- coding: utf-8 -*-
"""
academic.py - งานวิชาการ
เฟส 1: ห้องเรียน/ครูประจำชั้น + รายวิชา + ผลการเรียน + ปพ.5 / ปพ.6 (สมุดพก)

ความสัมพันธ์กับทะเบียนกลาง: ดึงรายชื่อจาก Student แล้วเก็บ "สำเนารายปี" (AcadStudent)
เหมือนงานภาวะโภชนาการ - ผลการเรียนของปีเก่าจึงไม่ขยับเมื่อนักเรียนเลื่อนชั้น
ครูทั้งหมดมาจากทะเบียนบุคลากรกลาง (Person) ไม่มีการสร้างทะเบียนครูซ้ำ
"""
from datetime import datetime
import json
from fastapi import APIRouter, Request, Depends, Form, File, UploadFile, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (Student, Person, AcadClass, AcadStudent, AcadSubject,
                        AcadTeaching, AcadScore, AcadEval,
                        AcadAssignment, AcadAssignmentScore, AcadIndicatorResult,
                        AcadCharEval, AcadReadEval, AcadAttendance, AcadClassMonth,
                        AcadCalendar, AcadHoliday, AcadYearSetting,
                        AcadActivity, AcadActivityResult, AcadOnet,
                        AcadPeriod, AcadTimetable, AcadTimetablePlan, AcadTimetableUndo)
from app.thai_utils import (SCHOOL_LEVELS, GRADUATED, current_academic_year, current_term,
                            is_secondary, level_rank)
from app.templating import templates
from app.routers.pages import get_school, _to_int, _to_float, serve_generated
from app.services.academic import (grade_of, subject_preset, term_choices, term_label,
                                   GRADE_CHOICES, QUALITY_LEVELS, PASS_FAIL, SUBJECT_KINDS,
                                   CHAR_ITEMS, CHAR_FIELDS, READ_DOMAINS, TH_MONTHS,
                                   TH_MONTH_FULL, quality_of_avg, char_avg, read_avg,
                                   effective_eval, MARK_STATES, MARK_CHARS, MARK_BLANK,
                                   TH_WEEKDAYS, month_weekdays, default_open_days,
                                   parse_days_csv, parse_marks, build_marks, count_marks,
                                   seed_fixed_holidays, holiday_map, in_term, auto_open_days,
                                   LUNAR_HOLIDAY_NAMES, activity_preset, activities_for,
                                   activity_summary, ONET_SUBJECTS, is_exit_level, onet_for,
                                   TERM_MONTHS, class_open_days)
from app.thai_utils import parse_be_date, be_date_input
from app.services.curriculum import indicators_for, has_indicators, selected_indicators

router = APIRouter()

_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _years(db, cur: int) -> list:
    """ปีการศึกษาที่มีข้อมูล + ปีปัจจุบัน (เรียงใหม่->เก่า)"""
    ys = {r[0] for r in db.query(AcadClass.year).distinct() if r[0]}
    ys |= {r[0] for r in db.query(AcadSubject.year).distinct() if r[0]}
    ys.add(cur)
    return sorted(ys, reverse=True)


def _class_label(c) -> str:
    return f"{c.level}/{c.room}" if (c.room or "").strip() else (c.level or "")


def _acad_year(db) -> int:
    """ปีการศึกษาปัจจุบันของโรงเรียน (ครูแอดมินกด 'ขึ้นปีใหม่' ที่หน้าหลัก) ·
    ยังไม่ตั้ง = คำนวณตามปฏิทิน (รอยต่อ พ.ค.)"""
    s = get_school(db)
    return (getattr(s, "academic_year", None) or None) or current_academic_year()


def _sorted_classes(rows) -> list:
    return sorted(rows, key=lambda c: (level_rank(c.level), c.room or ""))


# ลำดับเดือนตามปีการศึกษา (พ.ค. มาก่อน ม.ค.) - ใช้เรียงตารางวันหยุด
TH_MONTH_ORDER = {m: i for i, (m, _) in enumerate(TH_MONTHS)}


# ---------------- สิทธิ์ครู (row-level: เห็น/แก้ได้เฉพาะวิชา-ห้องตัวเอง) ----------------
class _Scope:
    """ขอบเขตสิทธิ์งานวิชาการของผู้ใช้ปัจจุบัน
    - is_teacher=False -> เจ้าหน้าที่/เจ้าของ: เห็น/แก้ได้ทุกอย่าง (ทุก can_* คืน True)
    - is_teacher=True  -> ครู (บัญชีผูกกับ Person): จำกัดตามที่สอน/ประจำชั้น
        teach_pairs = {(class_id, subject_id)} วิชา×ห้องที่สอน
        homeroom_ids = ห้องที่เป็นครูประจำชั้น/คู่ชั้น
        class_ids    = ห้องที่แตะได้ (สอน + ประจำชั้น)"""
    def __init__(self, pid, db):
        self.pid = pid
        self.is_teacher = pid is not None
        if not self.is_teacher:
            self.teach_pairs = self.subject_ids = None
            self.teach_class_ids = self.homeroom_ids = self.class_ids = None
            return
        teach = db.query(AcadTeaching).filter_by(teacher_id=pid).all()
        self.teach_pairs = {(t.class_id, t.subject_id) for t in teach}
        self.subject_ids = {t.subject_id for t in teach}
        self.teach_class_ids = {t.class_id for t in teach}
        self.homeroom_ids = {c.id for c in db.query(AcadClass).filter(
            (AcadClass.homeroom_id == pid) | (AcadClass.co_homeroom_id == pid)).all()}
        self.class_ids = self.teach_class_ids | self.homeroom_ids

    def can_class(self, cid) -> bool:
        return (not self.is_teacher) or (cid in self.class_ids)

    def can_homeroom(self, cid) -> bool:
        return (not self.is_teacher) or (cid in self.homeroom_ids)

    def can_teach(self, cid, sid) -> bool:
        return (not self.is_teacher) or ((cid, sid) in self.teach_pairs)

    def can_subject(self, sid) -> bool:
        return (not self.is_teacher) or (sid in self.subject_ids)


def _scope(request, db) -> _Scope:
    sess = request.session
    if sess.get("owner"):
        return _Scope(None, db)
    pid = sess.get("person_id")
    return _Scope(int(pid) if pid else None, db)


def _deny():
    """ครูพยายามเข้าถึงของคนอื่น/ฟังก์ชันเจ้าหน้าที่ -> เด้งกลับหน้าหลัก"""
    return RedirectResponse("/academic", status_code=303)


def _resolve_teacher(db, name):
    """ชื่อครู (พิมพ์/เลือกจาก datalist) -> Person.id · ไม่พบ = None"""
    name = (name or "").strip()
    if not name:
        return None
    p = (db.query(Person).filter(Person.active == True, Person.name == name).first()
         or db.query(Person).filter(Person.name == name).first())
    return p.id if p else None


def _assign_subject_teacher(db, subj, teacher_id):
    """ตั้งครูผู้สอนของวิชานี้ให้ทุกห้องของชั้นเดียวกัน (เชื่อมกับหน้าห้องเรียน)
    ใช้ตอนตั้งครูจากหน้ารายวิชา - แก้รายห้องได้ละเอียดกว่าที่หน้าห้องเรียน"""
    classes = db.query(AcadClass).filter_by(year=subj.year, level=subj.level).all()
    for c in classes:
        row = db.query(AcadTeaching).filter_by(class_id=c.id, subject_id=subj.id).first()
        if row:
            row.teacher_id = teacher_id
        elif teacher_id:
            db.add(AcadTeaching(class_id=c.id, subject_id=subj.id, teacher_id=teacher_id))


def _subject_teacher_names(db, subjects):
    """map subject_id -> ชื่อครู (โชว์ในช่องรายวิชา) · ถ้าหลายห้องคนละครู = เว้นว่าง (ไปแก้รายห้อง)"""
    ids = [s.id for s in subjects]
    if not ids:
        return {}
    from collections import defaultdict
    names = defaultdict(set)
    q = (db.query(AcadTeaching.subject_id, Person.name)
         .join(Person, AcadTeaching.teacher_id == Person.id)
         .filter(AcadTeaching.subject_id.in_(ids)))
    for sid, nm in q.all():
        names[sid].add(nm)
    return {sid: (next(iter(ns)) if len(ns) == 1 else "") for sid, ns in names.items()}


def _current_month() -> int:
    """เดือนปัจจุบันสำหรับเช็กชื่อ - นอกเทอม (เม.ย.) ใช้เดือนแรกของภาคปัจจุบัน"""
    m = datetime.now().month
    if m in (TERM_MONTHS[1] | TERM_MONTHS[2]):
        return m
    return 5 if current_term() == 1 else 11


def _att_ok(sc, cid, mode, sid) -> bool:
    """สิทธิ์เช็กเวลาเรียน: โหมดรายวิชา = วิชาที่สอน · โหมดโดยรวม = ห้องที่ประจำชั้น"""
    if not sc.is_teacher:
        return True
    if mode == "subject":
        return sc.can_teach(cid, sid)
    return sc.can_homeroom(cid)


# ---------------- หน้าหลัก ----------------
def _teacher_todo(sc, db, y, term):
    """งานค้างของครู: แต่ละวิชา×ห้องที่สอน -> คะแนน/เช็กชื่อเดือนนี้/คุณลักษณะ/อ่านเขียน ทำแล้วยัง"""
    from app.models import (AcadScore, AcadCharEval, AcadReadEval, AcadAttendance)
    cm = _current_month()
    items = []
    for (cid, sid) in sc.teach_pairs:
        c, subj = db.get(AcadClass, cid), db.get(AcadSubject, sid)
        if not c or not subj:
            continue
        if subj.term in (1, 2) and subj.term != term:   # วิชาระบุภาคเรียน -> โชว์เฉพาะภาคนั้น (ทั้งปี=โชว์ทั้งคู่)
            continue
        sids = [s.id for s in c.students]
        sec = is_secondary(c.level)
        tt = (subj.term if (sec and subj.term in (1, 2)) else term)
        etf = 0 if sec else term
        def has(model, **kw):
            if not sids:
                return False
            q = db.query(model).filter(model.subject_id == sid,
                                       model.acad_student_id.in_(sids))
            for k, v in kw.items():
                q = q.filter(getattr(model, k) == v)
            return q.first() is not None
        grade = bool(sids) and db.query(AcadScore).filter(
            AcadScore.subject_id == sid, AcadScore.term == tt,
            AcadScore.acad_student_id.in_(sids), AcadScore.score.isnot(None)).first() is not None
        att = bool(sids) and db.query(AcadAttendance).filter(
            AcadAttendance.subject_id == sid, AcadAttendance.month == cm,
            AcadAttendance.acad_student_id.in_(sids)).first() is not None
        from app.services.academic_lessons import plan_for, snapshot
        if plan_for(db, cid, sid):
            state = snapshot(db, c, subj, tt)
            current_lessons = [r for r in state["lessons"] if r.date.month == cm]
            att = bool(sids and current_lessons) and all(
                (r.id, student_id) in state["marks"] for r in current_lessons for student_id in sids)
        items.append({
            "cid": cid, "sid": sid, "term": tt,
            "class": _class_label(c), "subject": (subj.code + " " if subj.code else "") + subj.name,
            "grade": grade, "att": att,
            "char": has(AcadCharEval, term=etf), "read": has(AcadReadEval, term=etf),
        })
    items.sort(key=lambda x: (x["class"], x["subject"]))
    homerooms = [(_class_label(c), c.id) for c in
                 db.query(AcadClass).filter(AcadClass.id.in_(sc.homeroom_ids or [])).all()]
    return {"items": items, "month": cm, "month_name": TH_MONTH_FULL.get(cm, ""),
            "homerooms": sorted(homerooms)}


@router.get("/academic", response_class=HTMLResponse)
def academic_home(request: Request, db: Session = Depends(get_db),
                  year: int | None = None, term: int | None = None):
    y = year or _acad_year(db)
    t = term if term in (1, 2) else current_term()
    sc = _scope(request, db)
    classes = db.query(AcadClass).filter_by(year=y).all()
    if sc.is_teacher:
        classes = [c for c in classes if c.id in sc.class_ids]
    n_students = sum(len(c.students) for c in classes)
    progress = [(_class_label(c), c, _class_progress(c, db, t)) for c in _sorted_classes(classes)]
    n_subjects = db.query(AcadSubject).filter_by(year=y).count()
    if sc.is_teacher:
        n_subjects = len(sc.subject_ids)
    todo = _teacher_todo(sc, db, y, t) if sc.is_teacher else None
    return templates.TemplateResponse("academic_home.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "n_classes": len(classes), "n_students": n_students,
        "n_subjects": n_subjects,
        "progress": progress, "is_exit_level": is_exit_level,
        "term": t, "term_label": term_label, "is_teacher": sc.is_teacher,
        "att_mode": ("subject" if (sc.is_teacher and sc.teach_pairs) else "overall"),
        "todo": todo,
        # ครูไม่ต้องตั้งค่าโรงเรียน จึงเห็นเฉพาะผู้ดูแล
        "setup": None if sc.is_teacher else _acad_setup(db, y, tenant_id=request.session.get("tid"),
                                                         is_owner=bool(request.session.get("owner"))),
    })


def _acad_setup(db, year, **kw):
    from app.services.academic_setup import setup_steps
    return setup_steps(db, year, **kw)


def _class_progress(c, db, term):
    """ความคืบหน้าการประเมินของห้อง 1 ห้อง (ภาคเรียน term) - นับวิชาที่กรอก/ประเมินแล้ว
    มัธยม: วิชาของภาคนั้น (subject.term) · ประถม: ทุกวิชา แต่ char/read/คะแนน กรองตามภาคที่กรอก"""
    from app.models import (AcadScore, AcadCharEval, AcadReadEval, AcadIndicatorResult,
                            AcadActivityResult, AcadAttendance, AcadOnet)
    from app.services.curriculum import selected_indicators
    sec = is_secondary(c.level)
    sids = [s.id for s in c.students]
    nst = len(sids)
    subs = db.query(AcadSubject).filter_by(year=c.year, level=c.level).all()
    subs = [x for x in subs if (x.term or 0) in (0, term)]     # เฉพาะวิชาภาคนี้ + ทั้งปี (แยกคนละภาค)
    sub_ids = [x.id for x in subs]
    nsub = len(subs)
    eval_tf = 0 if sec else term      # ตัวกรอง term ของ char/read (มัธยม=0 · ประถม=ภาคที่เลือก)

    def n_subj(model, cond=None, tf=None):
        if not (sub_ids and sids):
            return 0
        q = db.query(model.subject_id).filter(model.subject_id.in_(sub_ids),
                                              model.acad_student_id.in_(sids))
        if tf is not None:
            q = q.filter(model.term == tf)
        if cond is not None:
            q = q.filter(cond)
        return len({r[0] for r in q.distinct().all()})

    from sqlalchemy import or_
    # นับ "ทำแล้ว" จากข้อมูลจริง (มีค่าอย่างน้อย 1 ช่อง) ไม่ใช่แค่มีแถวในตาราง
    # กันเคสกดบันทึกช่องว่าง/ล้างค่าแล้วยังนับว่าทำแล้ว
    _read_fields = [f for f, _ in READ_DOMAINS]
    char_cond = or_(*[getattr(AcadCharEval, f).isnot(None) for f in CHAR_FIELDS])
    read_cond = or_(*[getattr(AcadReadEval, f).isnot(None) for f in _read_fields])
    grade = n_subj(AcadScore, AcadScore.score.isnot(None), tf=term)
    char = n_subj(AcadCharEval, char_cond, tf=eval_tf)
    read = n_subj(AcadReadEval, read_cond, tf=eval_tf)
    ind = n_subj(AcadIndicatorResult)          # ตัวชี้วัดผูกกับวิชา (ไม่มี term ของตัวเอง)
    ind_total = sum(1 for x in subs if selected_indicators(x))
    acts = activities_for(c.year, c.level, db)
    act_done = 0
    if acts and sids:
        act_done = len({r[0] for r in db.query(AcadActivityResult.acad_student_id)
                        .filter(AcadActivityResult.acad_student_id.in_(sids),
                                AcadActivityResult.result.isnot(None),
                                AcadActivityResult.result != "").distinct().all()})
    att = bool(sids) and db.query(AcadAttendance).filter(
        AcadAttendance.acad_student_id.in_(sids)).first() is not None
    if not att and sids:
        from app.models import AcadLessonMark
        att = db.query(AcadLessonMark).filter(AcadLessonMark.acad_student_id.in_(sids)).first() is not None
    onet = 0
    if is_exit_level(c.level) and sids:
        onet = db.query(AcadOnet).filter(
            AcadOnet.acad_student_id.in_(sids),
            or_(AcadOnet.score.isnot(None), AcadOnet.full_score.isnot(None))).count()
    return {
        "nst": nst, "nsub": nsub,
        "grade": grade, "char": char, "read": read,
        "ind": ind, "ind_total": ind_total,
        "act_done": act_done, "n_acts": len(acts),
        "att": att, "onet": onet, "exit": is_exit_level(c.level),
    }


# ---------------- บัญชีครู (owner สร้าง/ผูกกับ Person -> สิทธิ์เฉพาะวิชา/ห้องตัวเอง) ----------------
def _teacher_accounts_ctx(request, db, **extra):
    """context หน้าบัญชีครู - ใช้ร่วมกันทั้งหน้า GET และตอน POST สร้างเสร็จ (โชว์รหัสครั้งเดียว)"""
    from app.accounts import list_teacher_accounts, get_teacher_code
    tid = request.session.get("tid")
    persons = db.query(Person).filter_by(active=True).order_by(Person.name).all()
    accts = list_teacher_accounts(tid)
    linked = {a["person_id"]: a for a in accts}
    school_code, code_is_custom = get_teacher_code(tid)
    ctx = {
        "request": request, "school": get_school(db), "persons": persons,
        "linked": linked, "n_accts": len(accts), "msg": "", "err": "",
        "school_code": school_code, "code_is_custom": code_is_custom, "created": None,
        "keep": None,          # ค่าที่กรอกค้างไว้ตอนสร้างไม่สำเร็จ (จะได้ไม่ต้องพิมพ์ใหม่)
    }
    ctx.update(extra)
    return ctx


@router.get("/academic/teacher-accounts", response_class=HTMLResponse)
def teacher_accounts_page(request: Request, db: Session = Depends(get_db),
                          msg: str = "", err: str = ""):
    if not request.session.get("owner"):
        return RedirectResponse("/academic", status_code=303)
    # รวมเข้าหน้าจัดการผู้ใช้แล้ว (แท็บครู)
    return RedirectResponse("/users?tab=teacher", status_code=303)


@router.post("/academic/teacher-accounts/code")
def teacher_code_set(request: Request, code: str = Form("")):
    from urllib.parse import quote
    if not request.session.get("owner"):
        return RedirectResponse("/academic", status_code=303)
    from app.accounts import set_teacher_code
    r = set_teacher_code(request.session.get("tid"), code)
    from app.accounts import audit
    if not r.get("error"):
        audit("teacher.code", request=request, target=r.get("code", code))
    if r.get("error"):
        return RedirectResponse(f"/users?tab=code&err={quote(r['error'])}", status_code=303)
    return RedirectResponse(
        "/users?tab=code&msg=" + quote(f"ตั้งรหัสต่อท้ายไอดีครูเป็น .{r['code']} แล้ว"), status_code=303)


@router.post("/academic/teacher-accounts/add")
def teacher_account_add(request: Request, db: Session = Depends(get_db),
                        person_id: str = Form(""), username: str = Form(""),
                        password: str = Form("")):
    if not request.session.get("owner"):
        return RedirectResponse("/academic", status_code=303)
    from app.accounts import add_teacher_account
    tid = request.session.get("tid")
    p = db.get(Person, _to_int(person_id, 0))
    r = add_teacher_account(tid, _to_int(person_id, 0), username, password,
                            display_name=(p.name if p else ""))
    from app.accounts import audit
    if not r.get("error"):
        audit("teacher.add", request=request, target=r.get("username", username),
              detail=f"ผูกกับบุคลากร: {p.name if p else ''}")
    if r.get("error"):
        return RedirectResponse(f"/academic/teacher-accounts?err={r['error']}", status_code=303)
    # เรนเดอร์หน้าตรง ๆ (ไม่ redirect) เพื่อโชว์ ไอดี+รหัสผ่าน ครั้งเดียว ให้เจ้าหน้าที่ส่งครู
    # ไม่ส่งรหัสผ่านผ่าน URL/session - อยู่ในหน้านี้ครั้งเดียว รีเฟรชแล้วหาย
    created = {"username": r.get("username", username), "password": password,
              "name": (p.name if p else "")}
    return templates.TemplateResponse(
        "academic_teachers.html", _teacher_accounts_ctx(request, db, created=created))


# ---------------- ส่งแผนการสอน (ครูส่ง -> หัวหน้าฝ่ายวิชาการตรวจ + อีเมลแจ้ง) ----------------
def _send_notice(to, subject, html, attachments=None):
    """ส่งอีเมลแจ้ง (เงียบถ้าไม่ได้ตั้ง SMTP หรือส่งไม่ผ่าน) - ไม่ให้ล้มทั้ง request
    attachments = list ของ (filename, data_bytes) ไฟล์แนบในหน่วยความจำ (เช่น ใบลา/บันทึกที่เซ็นแล้ว)"""
    to = (to or "").strip()
    if not to:
        return False
    try:
        from app.services.mailer import send_email
        return send_email(to, subject, html, attachments=attachments)
    except Exception:
        return False


def _notify_directors(db, title, reason, link="/approvals"):
    """แจ้ง ผอ./รองผอ. ว่ามีเรื่องรอลงนาม - ทั้งกระดิ่งในระบบ และอีเมล (ถ้าตั้งไว้)"""
    from app.services.nav import create_notice
    try:
        from app.accounts import director_person_ids
        for pid in director_person_ids(db_bind_tenant(db)):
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
            _send_notice(to, f"[รอลงนาม] {title}",
                    f"<p>มีเรื่องรอการพิจารณาของท่าน</p>"
                    f"<p><b>{title}</b><br>{reason}</p>"
                    f"<p style='margin:16px 0;'><a href='{url}' style='background:#2563eb;color:#fff;"
                    f"text-decoration:none;padding:11px 24px;border-radius:9px;font-weight:700;"
                    f"display:inline-block;'>เปิดกล่องรออนุมัติ</a></p>"
                    f"<p style='color:#64748b;font-size:13px'>อีเมลนี้ส่งอัตโนมัติจากระบบ Easy Ekkasan</p>")
    except Exception:
        pass


# ==================== จัดคาบสอนแทน (ครูลา/ไปราชการ) ====================
_TH_DAYS = {1: "จันทร์", 2: "อังคาร", 3: "พุธ", 4: "พฤหัสบดี", 5: "ศุกร์", 6: "เสาร์", 7: "อาทิตย์"}


def _as_date(x):
    """parse_be_date คืน datetime - คอลัมน์ในตารางเป็น Date จึงต้องตัดเวลาออกก่อนใช้
    (ถ้าไม่ตัด ชื่อช่องในฟอร์มจะกลายเป็น 2569-05-18T00:00:00 และบันทึกไม่ลง)"""
    return x.date() if hasattr(x, "date") else x


def _teach_map(db):
    """(class_id, subject_id) -> teacher_id"""
    return {(t.class_id, t.subject_id): t.teacher_id for t in db.query(AcadTeaching).all()}


def _teacher_cells(db, person_id, year):
    """คาบที่ครูคนนี้สอน: {(day, period_id): AcadTimetable}"""
    tm = _teach_map(db)
    out = {}
    cls_ids = [c.id for c in db.query(AcadClass).filter_by(year=year).all()]
    if not cls_ids:
        return out
    for tt in db.query(AcadTimetable).filter(AcadTimetable.class_id.in_(cls_ids)).all():
        if tt.subject_id and tm.get((tt.class_id, tt.subject_id)) == person_id:
            out[(tt.day, tt.period_id)] = tt
    return out


def _busy_at(db, year, day, period_id, tm):
    """set person_id ที่สอนอยู่แล้วในคาบ (day, period) -> ไม่ว่าง"""
    busy = set()
    cls_ids = [c.id for c in db.query(AcadClass).filter_by(year=year).all()]
    if not cls_ids:
        return busy
    for tt in (db.query(AcadTimetable)
               .filter(AcadTimetable.class_id.in_(cls_ids),
                       AcadTimetable.day == day).all()):
        from app.services.timetable_sections import overlaps
        if not overlaps(db.get(AcadPeriod,period_id),db.get(AcadPeriod,tt.period_id)):continue
        pid = tm.get((tt.class_id, tt.subject_id))
        if pid:
            busy.add(pid)
    return busy


@router.get("/academic/substitute", response_class=HTMLResponse)
def substitute_home(request: Request, db: Session = Depends(get_db), msg: str = "", err: str = ""):
    """หน้าจัดคาบสอนแทน: รายชื่อครูที่ลา/ไปราชการ (อนุมัติแล้ว) + เลือกครูเอง"""
    from app.models import LeaveRequest, TravelRequest
    if _scope(request, db).is_teacher:
        return _deny()
    y = _acad_year(db)
    # ครูที่มีคาบสอน (สำหรับเลือกเอง)
    teachers = db.query(Person).filter(Person.active == True).order_by(Person.name).all()  # noqa: E712
    # การลา/ไปราชการที่อนุมัติแล้ว (ล่าสุดก่อน · รวมที่เพิ่งผ่านไปด้วย เผื่อยังไม่ได้จัดสอนแทน)
    leaves = (db.query(LeaveRequest).filter(LeaveRequest.status == "approved")
              .order_by(LeaveRequest.start_date.desc()).limit(60).all())
    travels = (db.query(TravelRequest).filter(TravelRequest.status == "approved")
               .order_by(TravelRequest.start_date.desc()).limit(60).all())
    return templates.TemplateResponse("academic_substitute.html", {
        "request": request, "school": get_school(db), "teachers": teachers,
        "leaves": leaves, "travels": travels, "year": y,
        "msg": msg, "err": err,
    })


@router.get("/academic/substitute/plan", response_class=HTMLResponse)
def substitute_plan(request: Request, db: Session = Depends(get_db),
                    person_id: int = 0, start: str = "", end: str = "",
                    source: str = "manual", source_id: int = 0):
    """แสดงตารางสอนของครูที่ไม่อยู่ ในช่วงวันที่ + เลือกครูว่างมาสอนแทนรายคาบ"""
    from app.models import SubstituteAssignment
    from datetime import timedelta
    if _scope(request, db).is_teacher:
        return _deny()
    y = _acad_year(db)
    person = db.get(Person, person_id)
    sd = _as_date(parse_be_date(start)); ed = _as_date(parse_be_date(end)) or sd
    if not person or not sd:
        return RedirectResponse("/academic/substitute?err=เลือกครูและวันที่ให้ครบ", status_code=303)
    if ed < sd:
        ed = sd
    cells = _teacher_cells(db, person_id, y)
    periods = {p.id: p for p in db.query(AcadPeriod).filter_by(year=y).all()}
    tm = _teach_map(db)
    persons = db.query(Person).filter(Person.active == True).order_by(Person.name).all()  # noqa: E712
    # assignment ที่บันทึกไว้แล้ว: {(date, period_id, class_id): sub_id}
    existing = {}
    for a in (db.query(SubstituteAssignment)
              .filter(SubstituteAssignment.absent_person_id == person_id).all()):
        existing[(a.date, a.period_id, a.class_id)] = a.substitute_person_id
    # สร้างรายการ: แต่ละวันในช่วง -> คาบที่ครูสอน -> ครูว่าง
    plan = []
    d = sd
    while d <= ed:
        day = d.isoweekday()   # 1=Mon..7
        day_cells = []
        for (cd, pid_), tt in sorted(cells.items(), key=lambda kv: (kv[0][0], periods.get(kv[0][1]).seq if periods.get(kv[0][1]) else 0)):
            if cd != day:
                continue
            per = periods.get(pid_)
            if per is None or per.is_break:
                continue
            busy = _busy_at(db, y, day, pid_, tm)
            avail = [p for p in persons if p.id != person_id and p.id not in busy]
            klass = db.get(AcadClass, tt.class_id)
            subj = db.get(AcadSubject, tt.subject_id) if tt.subject_id else None
            day_cells.append({
                "period": per, "klass": klass, "subject": subj,
                "avail": avail, "class_id": tt.class_id, "period_id": pid_,
                "cur": existing.get((d, pid_, tt.class_id)),
            })
        if day_cells:
            plan.append({"date": d, "day": day, "day_name": _TH_DAYS.get(day, ""), "cells": day_cells})
        d += timedelta(days=1)
    return templates.TemplateResponse("academic_substitute_plan.html", {
        "request": request, "school": get_school(db), "person": person,
        "plan": plan, "start": start, "end": end, "class_label": _class_label,
        "source": source, "source_id": source_id, "year": y,
    })


@router.post("/academic/substitute/save")
async def substitute_save(request: Request, db: Session = Depends(get_db),
                          person_id: int = Form(0), source: str = Form("manual"),
                          source_id: int = Form(0)):
    """บันทึกการจัดครูสอนแทน (upsert รายคาบ)"""
    from app.models import SubstituteAssignment
    if _scope(request, db).is_teacher:
        return _deny()
    y = _acad_year(db)
    form = await request.form()
    # key รูปแบบ sub_<isodate>_<period_id>_<class_id> = substitute_person_id
    for k, v in form.items():
        if not k.startswith("sub_"):
            continue
        try:
            _, ds, pid_, cid = k.split("_")
            from datetime import date as _date
            d = _date.fromisoformat(ds[:10])   # ตัดเวลาออก เผื่อคีย์เป็น ...T00:00:00
            pid_ = int(pid_); cid = int(cid)
        except Exception:
            continue
        sub_id = _to_int(v, 0) or None
        day = d.isoweekday()
        # หา subject ของคาบนั้น
        tt = (db.query(AcadTimetable)
              .filter_by(class_id=cid, day=day, period_id=pid_).first())
        subj_id = tt.subject_id if tt else None
        row = (db.query(SubstituteAssignment)
               .filter_by(absent_person_id=person_id, date=d, period_id=pid_, class_id=cid).first())
        if row:
            if sub_id:
                row.substitute_person_id = sub_id
            else:
                db.delete(row)
        elif sub_id:
            db.add(SubstituteAssignment(
                year=y, absent_person_id=person_id, date=d, day=day, period_id=pid_,
                class_id=cid, subject_id=subj_id, substitute_person_id=sub_id,
                source=source, source_id=source_id or None))
    db.commit()
    return RedirectResponse(
        f"/academic/substitute/plan?person_id={person_id}&start={_be(form.get('start',''))}"
        f"&end={_be(form.get('end',''))}&msg=บันทึกครูสอนแทนแล้ว", status_code=303)


@router.get("/academic/substitute/schedule.docx")
def substitute_schedule_docx(request: Request, db: Session = Depends(get_db),
                             person_id: int = 0, start: str = "", end: str = ""):
    """พิมพ์แบบการจัดตารางสอนแทน (รวมทุกครูในช่วงวันที่ หรือเฉพาะครูที่เลือก)"""
    from app.models import SubstituteAssignment
    if _scope(request, db).is_teacher:
        return _deny()
    q = db.query(SubstituteAssignment)
    if person_id:
        q = q.filter(SubstituteAssignment.absent_person_id == person_id)
    sd = _as_date(parse_be_date(start)); ed = _as_date(parse_be_date(end)) or sd
    if sd:
        q = q.filter(SubstituteAssignment.date >= sd)
    if ed:
        q = q.filter(SubstituteAssignment.date <= ed)
    assigns = q.all()
    s = get_school(db)
    term = _term_of_dates(sd, assigns)
    from app.services.substitute_doc import render_substitute_schedule
    from datetime import date as _date
    path = render_substitute_schedule(
        s, db, assigns, term=term, year=str(_acad_year(db)),
        director_name=(s.director_name or ""), director_position=(s.director_position or ""),
        print_date=_date.today())
    return serve_generated(path, _DOCX)


def _term_of_dates(sd, assigns):
    d = sd or (assigns[0].date if assigns and assigns[0].date else None)
    if not d:
        return ""
    return "1" if 5 <= d.month <= 10 else "2"


def _be(s):
    from urllib.parse import quote
    return quote(s or "")


def db_bind_tenant(db):
    """คืน tenant_id ของ session DB โรงเรียนปัจจุบัน (จาก context)"""
    from app.tenancy import current_school_id
    return current_school_id.get()


def _review_button(path, label="เปิดหน้าเพื่อพิจารณาอนุมัติ"):
    """ปุ่มลิงก์เข้าหน้าอนุมัติในอีเมล (ผ่าน /login?next= เผื่อยังไม่ล็อกอิน)"""
    from app.seller_config import SELLER
    from urllib.parse import quote
    base = (SELLER.get("base_url") or "").rstrip("/")
    link = (base + "/login?next=" + quote(path, safe="")) if base else path
    return (f'<p style="margin:20px 0;"><a href="{link}" style="background:#4f46e5;'
            f'color:#fff;text-decoration:none;padding:11px 24px;border-radius:9px;'
            f'font-weight:700;display:inline-block;">{label}</a></p>')


@router.get("/academic/lesson-plans", response_class=HTMLResponse)
def lesson_plans_page(request: Request, db: Session = Depends(get_db), msg: str = "", err: str = "",
                      year: int | None = None, fterm: int = 0):
    from app.models import LessonPlan
    sc = _scope(request, db)
    pid = request.session.get("person_id")
    is_reviewer = not sc.is_teacher            # เจ้าหน้าที่/เจ้าของ = หัวหน้าฝ่ายตรวจแผน
    base = db.query(LessonPlan)
    if not is_reviewer:
        base = base.filter(LessonPlan.person_id == (pid or 0))
    else:
        # ร่างที่ครูยังไม่กดส่ง ผู้ตรวจไม่ต้องเห็น (ของผู้ตรวจที่สอนเองยังเห็น)
        base = base.filter((LessonPlan.status != "draft") | (LessonPlan.person_id == (pid or 0)))
    # ปีที่มีแผน (ให้เลือกกรอง) + ปีปัจจุบัน
    years = sorted({y for (y,) in base.with_entities(LessonPlan.year).distinct() if y}
                   | {_acad_year(db)}, reverse=True)
    y = year or _acad_year(db)
    q = base.filter(LessonPlan.year == y)
    if fterm in (1, 2):
        q = q.filter(LessonPlan.term == fterm)
    plans = q.order_by(LessonPlan.term, LessonPlan.submitted_at.desc()).all()
    return templates.TemplateResponse("academic_lesson_plans.html", {
        "request": request, "school": get_school(db), "plans": plans,
        "is_reviewer": is_reviewer, "my_pid": pid, "is_teacher": sc.is_teacher,
        "year": _acad_year(db), "term": current_term(),
        "sel_year": y, "years": years, "fterm": fterm,
        "term_label": term_label, "msg": msg, "err": err,
    })


@router.post("/academic/lesson-plans/{plan_id}/delete")
def lesson_plan_delete(request: Request, plan_id: int, db: Session = Depends(get_db)):
    """ลบ/ยกเลิกแผน - ครูลบของตัวเองได้ · หัวหน้าฝ่าย (ไม่ใช่ครู) ลบได้ทุกแผน"""
    from app.models import LessonPlan
    sc = _scope(request, db)
    p = db.get(LessonPlan, plan_id)
    if p and (not sc.is_teacher or p.person_id == request.session.get("person_id")):
        db.delete(p); db.commit()
        return RedirectResponse("/academic/lesson-plans?msg=ลบแผนแล้ว", status_code=303)
    return RedirectResponse("/academic/lesson-plans?err=ลบไม่ได้ (ไม่ใช่แผนของคุณ)", status_code=303)


# ไฟล์แผนรับเฉพาะ Word เพราะระบบต้องต่อ "หน้าบันทึกหลังการจัดการเรียนรู้" เข้าไปในไฟล์ให้
# PDF กับรูปต่อท้ายไม่ได้ถ้าไม่ลงเครื่องมือแปลงเอกสารบนเซิร์ฟเวอร์ · รับไว้ครึ่ง ๆ กลาง ๆ
# กลายเป็นว่าครูบางคนได้ไฟล์รวม บางคนไม่ได้ โดยไม่รู้ว่าเพราะอะไร
_PLAN_EXT = {"docx"}
# ไฟล์ที่ครูเคยส่งไว้ก่อนหน้านี้ยังเปิดได้ตามเดิม เงื่อนไขนี้ใช้ตอนอัปโหลดใหม่เท่านั้น
_PLAN_EXT_SIGNED = {"docx", "pdf"}      # ไฟล์ที่เซ็นแล้วนำกลับเข้าระบบ รับ PDF ด้วย
# ไฟล์แผนเก็บอยู่ในฐานข้อมูลของโรงเรียน และถูกสำรองขึ้นคลาวด์ทุกครั้งที่เปลี่ยน
# ไม่จำกัดขนาดคือพื้นที่กับค่าโอนบานปลายเร็วมาก (สแกนทั้งเล่มไฟล์ละสิบกว่าเมกะไบต์)
_PLAN_MAX = 10 * 1024 * 1024


def _build_units(db, plan, blobs, names, hours_list, units_text=""):
    """สร้างหน่วยการเรียนรู้จากไฟล์ที่แนบมา ไฟล์ละหนึ่งหน่วย

    ชื่อหน่วยมาจากช่องที่ขึ้นให้กรอกทีละไฟล์ (เรียงตามลำดับไฟล์)
    เว้นว่าง = ใช้ชื่อไฟล์ไปก่อน แล้วครูแก้ทีหลังได้ที่หน้าหน่วยการเรียนรู้
    units_text คือช่องพิมพ์รวมแบบเดิม ยังรับไว้เผื่อฟอร์มเก่า/เบราว์เซอร์ที่ไม่รันสคริปต์
    """
    import os
    from app.models import LessonUnit
    from app.services.lesson_plan_doc import parse_units
    names = list(names or [])
    hours_list = list(hours_list or [])
    legacy = parse_units(units_text or "")
    use_legacy = not any((n or "").strip() for n in names) and len(legacy) == len(blobs)
    for i, (data, fname) in enumerate(blobs):
        name = (names[i].strip() if i < len(names) and names[i] else "")
        hours = _to_float(hours_list[i]) if i < len(hours_list) and hours_list[i] else None
        if use_legacy:
            name, hours = name or legacy[i]["name"], hours or legacy[i]["hours"]
        db.add(LessonUnit(plan_id=plan.id, seq=i + 1,
                          name=name or os.path.splitext(fname)[0], hours=hours or None,
                          file_blob=data, file_name=fname))


def _serve_blob(data: bytes, name: str):
    """ส่งไฟล์ BLOB (ครูแนบ) - RFC5987 กันชื่อไฟล์ไทย 500"""
    import mimetypes
    from urllib.parse import quote
    from fastapi.responses import Response
    ctype = mimetypes.guess_type(name or "")[0] or "application/octet-stream"
    fn = quote(name or "attachment")
    return Response(content=data, media_type=ctype,
                    headers={"Content-Disposition": f"inline; filename*=UTF-8''{fn}"})


def _plan_or_deny(request, db, plan_id, *, owner_only=False):
    """คืน (แผน, is_director) ถ้าเข้าถึงได้ หรือคืน (None, response) ถ้าไม่ได้"""
    from app.models import LessonPlan
    p = db.get(LessonPlan, plan_id)
    if not p:
        return None, RedirectResponse("/academic/lesson-plans", status_code=303)
    sc = _scope(request, db)
    is_director = bool(request.session.get("director"))
    mine = p.person_id == request.session.get("person_id")
    if owner_only and not mine:
        return None, _deny()      # ผลการสอนเป็นของครูเจ้าของแผนเท่านั้น
    if sc.is_teacher and not is_director and not mine:
        return None, _deny()
    return p, is_director


@router.post("/academic/lesson-plans/submit")
async def lesson_plan_submit(request: Request, db: Session = Depends(get_db),
                             title: str = Form(""), note: str = Form(""), units: str = Form(""),
                             term: str = Form(""), file: list[UploadFile] = File(None),
                             unit_name: list[str] = Form([]), unit_hours: list[str] = Form([])):
    """ครูส่งชุดแผน: แนบไฟล์ได้หลายไฟล์ ไฟล์ละหนึ่งหน่วยการเรียนรู้

    ครูอัปโหลดเฉพาะตัวแผน ไม่ต้องทำหน้าบันทึกหลังสอนและช่องลายเซ็นมาเอง
    ระบบออกบันทึกเสนอ ผอ. หนึ่งใบต่อชุด และบันทึกหลังสอนหนึ่งใบต่อหน่วย
    """
    from app.models import LessonPlan
    from app.services.file_upload import detect_ext
    pid = request.session.get("person_id")
    if not pid:
        return RedirectResponse("/academic/lesson-plans?err=บัญชีนี้ไม่ได้ผูกกับครู ส่งแผนไม่ได้", status_code=303)
    ups = [f for f in (file or []) if f is not None and (f.filename or "").strip()]
    blobs = []
    for f in ups:
        data = await f.read()
        if not data:
            continue
        ext = detect_ext(data, f.filename or "")
        if ext not in _PLAN_EXT:
            return RedirectResponse(
                f"/academic/lesson-plans?err=ไฟล์ {f.filename} ไม่ใช่ไฟล์ Word (.docx) "
                "ระบบต้องต่อหน้าบันทึกหลังสอนเข้าไปในไฟล์ จึงรับเฉพาะ Word "
                "ถ้าเป็น .doc รุ่นเก่าหรือ PDF ให้เปิดใน Word แล้วบันทึกเป็น .docx ก่อน",
                status_code=303)
        if len(data) > _PLAN_MAX:
            return RedirectResponse(
                f"/academic/lesson-plans?err=ไฟล์ {f.filename} ใหญ่เกิน {_PLAN_MAX // (1024 * 1024)} MB "
                "(ส่งเป็นไฟล์ Word หรือ PDF ที่พิมพ์เอง อย่าสแกนจากกระดาษ)", status_code=303)
        blobs.append((data, (f.filename or f"lesson.{ext}").strip()[:120]))
    if not (title or "").strip() or not blobs:
        return RedirectResponse("/academic/lesson-plans?err=กรอกชื่อแผนและแนบไฟล์แผนให้ครบ", status_code=303)

    p = LessonPlan(person_id=pid, year=_acad_year(db),
                   term=_to_int(term, current_term()), title=title.strip(),
                   note=(note or "").strip(), units=(units or "").strip(),
                   file_blob=blobs[0][0], file_name=blobs[0][1], status="pending", mode="unit")
    db.add(p); db.flush()
    _build_units(db, p, blobs, unit_name, unit_hours, units)
    db.commit()
    teacher = db.get(Person, pid)
    s = get_school(db)
    _send_notice(s.academic_head_email,
                 f"[แผนการสอน] {teacher.name if teacher else ''} ส่งแผน: {p.title}",
                 f"<p>ครู <b>{teacher.name if teacher else ''}</b> ส่งแผนการสอนเข้าระบบ (แนบไฟล์)</p>"
                 f"<p>เรื่อง: {p.title}<br>ภาคเรียน: {p.term or '-'} ปีการศึกษา {p.year}</p>"
                 f"<p>จำนวนหน่วย: {len(blobs)}</p>"
                 f"<p>หมายเหตุ: {p.note or '-'}</p>"
                 + _review_button("/academic/lesson-plans", "เปิดหน้าเพื่อตรวจแผนการสอน"))
    return RedirectResponse("/academic/lesson-plans?msg=ส่งแผนการสอนแล้ว แจ้งหัวหน้าฝ่ายวิชาการทางอีเมลเรียบร้อย", status_code=303)


# ---------------- ชุดแผน 2 แบบ: สร้างร่าง -> เพิ่มหน่วย/แผน -> ส่งตรวจ ----------------
# เดิมครูต้องแนบทุกไฟล์และตั้งชื่อหน่วยให้เสร็จในฟอร์มเดียว ส่งแล้วเพิ่มอะไรไม่ได้ และ 1 ไฟล์ = 1 หน่วยเสมอ
# ทั้งที่หลายโรงเรียนทำแผนแยกไฟล์ละแผน เจ้าของจึงขอให้เลือกได้ 2 แบบ และเพิ่มได้เรื่อย ๆ ก่อนกดส่ง

def _set_url(plan_id, msg="", err=""):
    from urllib.parse import quote
    q = f"?msg={quote(msg)}" if msg else (f"?err={quote(err)}" if err else "")
    return RedirectResponse(f"/academic/lesson-plans/{plan_id}/units{q}", status_code=303)


async def _read_plan_upload(f):
    """อ่านไฟล์แผน 1 ไฟล์ คืน (data, ชื่อไฟล์, ข้อความผิดพลาด)"""
    from app.services.file_upload import detect_ext
    if f is None or not (f.filename or "").strip():
        return None, "", ""
    data = await f.read()
    if not data:
        return None, "", ""
    if detect_ext(data, f.filename or "") not in _PLAN_EXT:
        return None, "", (f"ไฟล์ {f.filename} ไม่ใช่ไฟล์ Word (.docx) ระบบต้องต่อหน้าบันทึกหลังสอนเข้าไปในไฟล์ "
                          "ถ้าเป็น .doc รุ่นเก่าหรือ PDF ให้เปิดใน Word แล้วบันทึกเป็น .docx ก่อน")
    if len(data) > _PLAN_MAX:
        return None, "", f"ไฟล์ {f.filename} ใหญ่เกิน {_PLAN_MAX // (1024 * 1024)} MB"
    return data, (f.filename or "lesson.docx").strip()[:120], ""


def _editable_set(request, db, plan_id):
    """ชุดแผนของครูคนนี้ที่ยังแก้ได้ คืน (plan, None) หรือ (None, response)"""
    from app.services import lesson_set
    p, res = _plan_or_deny(request, db, plan_id, owner_only=True)
    if p is None:
        return None, res
    if not lesson_set.can_edit(p):
        return None, _set_url(plan_id, err="ชุดแผนนี้ส่งตรวจแล้ว แก้ไม่ได้จนกว่าจะถูกส่งกลับให้แก้")
    return p, None


def _base_name(fname):
    import os
    return os.path.splitext(fname or "")[0].strip()


@router.post("/academic/lesson-plans/new")
def lesson_set_new(request: Request, db: Session = Depends(get_db), title: str = Form(""),
                   term: str = Form(""), mode: str = Form("plan")):
    """ขั้นที่ 1 สร้างชุดแผน (ร่าง) แล้วพาไปหน้าเพิ่มหน่วย/แผน"""
    from app.models import LessonPlan
    pid = request.session.get("person_id")
    if not pid:
        return RedirectResponse("/academic/lesson-plans?err=บัญชีนี้ไม่ได้ผูกกับครู ส่งแผนไม่ได้", status_code=303)
    if not (title or "").strip():
        return RedirectResponse("/academic/lesson-plans?err=กรอกวิชาและชั้นก่อน", status_code=303)
    p = LessonPlan(person_id=pid, year=_acad_year(db), term=_to_int(term, current_term()),
                   title=title.strip(), status="draft", mode=("unit" if mode == "unit" else "plan"),
                   submitted_at=None)
    db.add(p); db.commit()
    return _set_url(p.id, msg="สร้างชุดแผนแล้ว เพิ่มหน่วยและแนบไฟล์ได้เลย")


@router.post("/academic/lesson-plans/{plan_id}/set/add")
async def lesson_set_add(request: Request, plan_id: int, db: Session = Depends(get_db),
                         unit_no: str = Form(""), unit_name: str = Form(""), name: str = Form(""),
                         hours: str = Form(""), plan_count: str = Form(""),
                         file: list[UploadFile] = File(None)):
    """เพิ่มหน่วย (แบบทั้งหน่วย) หรือเพิ่มแผนเข้าหน่วย (แบบทีละแผน เลือกหลายไฟล์ได้)"""
    from app.models import LessonUnit
    from app.services import lesson_set
    p, res = _editable_set(request, db, plan_id)
    if p is None:
        return res
    blobs = []
    for f in (file or []):
        data, fname, e = await _read_plan_upload(f)
        if e:
            return _set_url(plan_id, err=e)
        if data:
            blobs.append((data, fname))
    rs = lesson_set.rows(p)
    if lesson_set.is_plan_mode(p):
        no = _to_int(unit_no, 0)
        if no <= 0:                       # หน่วยใหม่
            if not (unit_name or "").strip():
                return _set_url(plan_id, err="กรอกชื่อหน่วยก่อน")
            no = max([r.unit_no or 0 for r in rs] + [0]) + 1
            uname = unit_name.strip()
        else:
            uname = next(((r.unit_name or "") for r in rs if r.unit_no == no), "") or (unit_name or "").strip()
        if not blobs:
            return _set_url(plan_id, err="เลือกไฟล์แผนอย่างน้อย 1 ไฟล์")
        # ต่อท้ายหน่วยนี้ (seq ชั่วคราวมากกว่าแผนเดิมทั้งหมด แล้ว renumber เรียงให้ใหม่)
        last = max([r.seq or 0 for r in rs] + [0])
        for i, (data, fname) in enumerate(blobs, 1):
            db.add(LessonUnit(plan_id=p.id, unit_no=no, unit_name=uname, seq=last + i,
                              name=_base_name(fname), file_blob=data, file_name=fname))
        msg = f"เพิ่ม {len(blobs)} แผนในหน่วยที่ {no} แล้ว"
    else:
        if not (name or "").strip():
            return _set_url(plan_id, err="กรอกชื่อหน่วยก่อน")
        data, fname = (blobs[0] if blobs else (None, ""))
        db.add(LessonUnit(plan_id=p.id, seq=len(rs) + 1, name=name.strip(),
                          hours=_to_float(hours) or None, plan_count=_to_int(plan_count, 0) or None,
                          file_blob=data, file_name=fname))
        msg = f"เพิ่มหน่วยที่ {len(rs) + 1} แล้ว"
    db.flush()
    db.refresh(p)
    lesson_set.renumber(p)
    db.commit()
    return _set_url(plan_id, msg=msg)


@router.post("/academic/lesson-plans/{plan_id}/set/{row_id}/edit")
async def lesson_set_edit(request: Request, plan_id: int, row_id: int, db: Session = Depends(get_db),
                          name: str = Form(""), hours: str = Form(""), plan_count: str = Form(""),
                          file: UploadFile = File(None)):
    """แก้ชื่อ ชั่วโมง จำนวนแผน หรือเปลี่ยนไฟล์ ของแผน/หน่วยหนึ่งแถว"""
    from app.models import LessonUnit
    from app.services import lesson_set
    p, res = _editable_set(request, db, plan_id)
    if p is None:
        return res
    r = db.get(LessonUnit, row_id)
    if not r or r.plan_id != p.id:
        return _set_url(plan_id, err="ไม่พบรายการนี้")
    data, fname, e = await _read_plan_upload(file)
    if e:
        return _set_url(plan_id, err=e)
    if data:
        r.file_blob, r.file_name = data, fname
    if (name or "").strip():
        r.name = name.strip()
    r.hours = _to_float(hours) or None
    if not lesson_set.is_plan_mode(p):
        r.plan_count = _to_int(plan_count, 0) or None
    if (getattr(r, "fix_flag", "") or "") == "need":
        r.fix_flag = "done"          # แถวที่ผู้ตรวจติ๊กให้แก้ ครูแก้แล้ว
    db.commit()
    return _set_url(plan_id, msg="บันทึกแล้ว")


@router.post("/academic/lesson-plans/{plan_id}/set/unit/{unit_no}/rename")
def lesson_set_rename_unit(request: Request, plan_id: int, unit_no: int, db: Session = Depends(get_db),
                           unit_name: str = Form("")):
    """แบบทีละแผน: เปลี่ยนชื่อหน่วย (ทุกแผนในหน่วยเปลี่ยนตาม)"""
    from app.services import lesson_set
    p, res = _editable_set(request, db, plan_id)
    if p is None:
        return res
    if not (unit_name or "").strip():
        return _set_url(plan_id, err="ชื่อหน่วยว่างไม่ได้")
    for r in lesson_set.rows(p):
        if r.unit_no == unit_no:
            r.unit_name = unit_name.strip()
    db.commit()
    return _set_url(plan_id, msg=f"เปลี่ยนชื่อหน่วยที่ {unit_no} แล้ว")


@router.post("/academic/lesson-plans/{plan_id}/set/{row_id}/delete")
def lesson_set_delete(request: Request, plan_id: int, row_id: int, db: Session = Depends(get_db)):
    from app.models import LessonUnit
    from app.services import lesson_set
    p, res = _editable_set(request, db, plan_id)
    if p is None:
        return res
    r = db.get(LessonUnit, row_id)
    if not r or r.plan_id != p.id:
        return _set_url(plan_id, err="ไม่พบรายการนี้")
    db.delete(r); db.flush(); db.refresh(p)
    if lesson_set.is_plan_mode(p):
        # หน่วยที่ว่างลงไม่ต้องเก็บ เลขหน่วยถัดไปเลื่อนขึ้นมาแทน
        nos = sorted({x.unit_no or 0 for x in lesson_set.rows(p)})
        remap = {old: i for i, old in enumerate(nos, 1)}
        for x in lesson_set.rows(p):
            x.unit_no = remap.get(x.unit_no or 0, x.unit_no)
    lesson_set.renumber(p)
    db.commit()
    return _set_url(plan_id, msg="ลบแล้ว")


@router.post("/academic/lesson-plans/{plan_id}/send")
def lesson_set_send(request: Request, plan_id: int, db: Session = Depends(get_db), note: str = Form("")):
    """ส่งให้หัวหน้าฝ่ายวิชาการตรวจ (ส่งครั้งแรก หรือส่งอีกครั้งหลังแก้)"""
    from datetime import datetime as _dt
    from app.services import lesson_set
    p, res = _editable_set(request, db, plan_id)
    if p is None:
        return res
    why = lesson_set.ready_to_send(p)
    if why:
        return _set_url(plan_id, err=why)
    again = p.status == "revise"
    p.status, p.submitted_at = "pending", _dt.now()
    if (note or "").strip():
        p.note = note.strip()
    first = lesson_set.rows(p)[0]
    p.file_blob, p.file_name = first.file_blob, first.file_name    # หน้ารายการเดิมเปิดไฟล์แรกได้
    db.commit()
    teacher = p.teacher
    _done, n_all, word = lesson_set.progress(p)
    _send_notice(get_school(db).academic_head_email,
                 f"[แผนการสอน] {teacher.name if teacher else ''} {'ส่งแผนที่แก้แล้ว' if again else 'ส่งแผน'}: {p.title}",
                 f"<p>ครู <b>{teacher.name if teacher else ''}</b> ส่งแผนการสอนเข้าระบบ</p>"
                 f"<p>เรื่อง: {p.title}<br>ภาคเรียน: {p.term or '-'} ปีการศึกษา {p.year}</p>"
                 f"<p>{lesson_set.mode_label(p)} จำนวน {n_all} {word}</p>"
                 f"<p>หมายเหตุ: {p.note or '-'}</p>"
                 + _review_button(f"/academic/lesson-plans/{p.id}/units", "เปิดหน้าเพื่อตรวจแผนการสอน"))
    return _set_url(plan_id, msg="ส่งให้หัวหน้าฝ่ายวิชาการตรวจแล้ว")


@router.get("/academic/lesson-plans/{plan_id}/file")
def lesson_plan_file(request: Request, plan_id: int, db: Session = Depends(get_db)):
    """เปิด/ดาวน์โหลดไฟล์แผนที่ครูอัปโหลด (ครูเจ้าของ หรือผู้ตรวจ/ผอ.)

    ผอ. มีบัญชีผูกกับ Person เหมือนครู เช็กแค่ "เป็นครูและไม่ใช่เจ้าของ" จึงเด้ง ผอ. ออก
    ทั้งที่เป็นคนที่ต้องเปิดอ่านเพื่อพิจารณา · ใช้ตัวตรวจสิทธิ์ตัวเดียวกับหน้ารายละเอียด
    """
    p, res = _plan_or_deny(request, db, plan_id)
    if p is None:
        return res
    if not p.file_blob:
        return RedirectResponse("/academic/lesson-plans", status_code=303)
    return _serve_blob(p.file_blob, p.file_name or "lesson-plan")


@router.post("/academic/lesson-plans/{plan_id}/review")
def lesson_plan_review(request: Request, plan_id: int, db: Session = Depends(get_db),
                       status: str = Form(""), comment: str = Form(""), fix: list[str] = Form([])):
    """หัวหน้าฝ่ายวิชาการตรวจ: ผ่าน -> ส่งต่อ ผอ. (แปะลายเซ็นวิชาการ) / ให้แก้ -> ส่งกลับครู"""
    from app.models import LessonPlan
    if _scope(request, db).is_teacher:
        return _deny()
    from datetime import datetime as _dt
    p = db.get(LessonPlan, plan_id)
    if p:
        from app.services import lesson_set
        if status == "revise" and p.units_rows and not fix:
            return RedirectResponse(f"/academic/lesson-plans/{plan_id}?err=ติ๊กแผนที่ต้องแก้อย่างน้อย 1 แผน#review", status_code=303)
        p.comment = (comment or "").strip()
        p.reviewed_at = _dt.now()
        if status == "revise":
            p.status = "revise"
            names = lesson_set.mark_fix(p, fix)
            res = "ให้แก้ไข" + (f" ({', '.join(names)})" if names else "")
        else:
            lesson_set.clear_fix(p)
            p.status = "director"       # ผ่านวิชาการ -> รอ ผอ. อนุมัติ
            p.academic_by = request.session.get("person_id")   # ผู้ตรวจ (ไว้แปะลายเซ็น)
            res = "ผ่าน (ส่งต่อ ผอ.)"
        from app.services.nav import create_notice
        create_notice(db, p.person_id, f"ผลตรวจแผนการสอน: {res}",
                      reason=f"{p.title}" + (f": {p.comment}" if p.comment else ""),
                      link="/academic/lesson-plans",
                      level=("info" if p.status != "revise" else "warn"))
        # แจ้ง ผอ./รองผอ. เมื่อผ่านวิชาการ (กระดิ่ง)
        if p.status == "director":
            _notify_directors(db, "แผนการสอนรอลงนาม",
                              f"{(p.teacher.name if p.teacher else '')}: {p.title}",
                              "/approvals")
        db.commit()
        teacher = db.get(Person, p.person_id)
        if teacher and (teacher.email or "").strip():
            _send_notice(teacher.email, f"[ผลตรวจแผน] {p.title} - {res}",
                         f"<p>แผนการสอน <b>{p.title}</b> ได้รับการตรวจแล้ว: <b>{res}</b></p>"
                         f"<p>ความเห็นหัวหน้าฝ่ายวิชาการ: {p.comment or '-'}</p>")
    return RedirectResponse("/academic/lesson-plans?msg=บันทึกผลการตรวจแล้ว", status_code=303)


@router.get("/academic/lesson-plans/{plan_id}", response_class=HTMLResponse)
def lesson_plan_detail(request: Request, plan_id: int, db: Session = Depends(get_db),
                       msg: str = "", err: str = ""):
    """หน้ารายละเอียดแผน - ผอ. ดูไฟล์ + ผลวิชาการ แล้วลงนามอนุมัติ"""
    from app.models import LessonPlan
    p = db.get(LessonPlan, plan_id)
    if not p:
        return RedirectResponse("/academic/lesson-plans", status_code=303)
    sc = _scope(request, db)
    is_director = bool(request.session.get("director"))
    # ครูเจ้าของ/ผู้ตรวจ/ผอ. เท่านั้น (ผอ.ดูได้ทุกแผนเพื่อพิจารณา)
    if sc.is_teacher and not is_director and p.person_id != request.session.get("person_id"):
        return _deny()
    academic = db.get(Person, p.academic_by) if p.academic_by else None
    director = db.get(Person, p.director_by) if p.director_by else None
    return templates.TemplateResponse("lesson_plan_detail.html", {
        "request": request, "school": get_school(db), "p": p,
        "teacher": p.teacher, "academic": academic, "director": director,
        "is_director": is_director, "is_reviewer": not sc.is_teacher,
        "mine": p.person_id == request.session.get("person_id"),
        "term_label": term_label, "msg": msg, "err": err,
    })


@router.post("/academic/lesson-plans/{plan_id}/approve")
def lesson_plan_approve(request: Request, plan_id: int, db: Session = Depends(get_db),
                        decision: str = Form(""), comment: str = Form(""), fix: list[str] = Form([])):
    """ผอ./รองผอ. ลงนามอนุมัติ (หรือส่งกลับให้แก้)"""
    from app.models import LessonPlan
    if not request.session.get("director"):
        return _deny()
    from datetime import datetime as _dt
    p = db.get(LessonPlan, plan_id)
    if not p or p.status != "director":
        return RedirectResponse("/approvals?err=รายการนี้ไม่รอ ผอ. อนุมัติแล้ว", status_code=303)
    from app.services import lesson_set
    if decision == "revise" and p.units_rows and not fix:
        return RedirectResponse(f"/academic/lesson-plans/{plan_id}?err=ติ๊กแผนที่ต้องแก้อย่างน้อย 1 แผน#review", status_code=303)
    p.director_comment = (comment or "").strip()
    p.director_at = _dt.now()
    if decision == "revise":
        p.status = "revise"
        names = lesson_set.mark_fix(p, fix)
        res = "ส่งกลับให้แก้ไข" + (f" ({', '.join(names)})" if names else "")
    else:
        lesson_set.clear_fix(p)
        p.status = "approved"
        p.director_by = request.session.get("person_id")   # ผอ. ที่ลงนาม (ไว้แปะลายเซ็น)
        res = "อนุมัติแล้ว (ลงนาม)"
    from app.services.nav import create_notice
    create_notice(db, p.person_id, f"แผนการสอน: {res}",
                  reason=f"{p.title}" + (f": {p.director_comment}" if p.director_comment else ""),
                  link="/academic/lesson-plans",
                  level=("info" if p.status == "approved" else "warn"))
    db.commit()
    teacher = db.get(Person, p.person_id)
    if teacher and (teacher.email or "").strip():
        _send_notice(teacher.email, f"[แผนการสอน] {p.title} - {res}",
                     f"<p>แผนการสอน <b>{p.title}</b>: <b>{res}</b></p>"
                     f"<p>ความเห็น ผอ.: {p.director_comment or '-'}</p>")
    return RedirectResponse(f"/academic/lesson-plans/{plan_id}?msg=บันทึกผลการพิจารณาแล้ว", status_code=303)


@router.get("/academic/lesson-plans/{plan_id}/memo")
def lesson_plan_memo(request: Request, plan_id: int, db: Session = Depends(get_db)):
    """บันทึกข้อความขออนุมัติใช้แผนการจัดการเรียนรู้ (ลายเซ็นผู้ลงนามแปะอัตโนมัติ)

    ไฟล์แผนของครูเป็นรูปแบบของแต่ละโรงเรียน ระบบแตะไม่ได้ ลายเซ็นจึงอยู่บนบันทึกนำหน้าแผนแทน
    """
    from app.models import LessonPlan
    from app.services.lesson_plan_doc import render_plan_memo
    p = db.get(LessonPlan, plan_id)
    if not p:
        return RedirectResponse("/academic/lesson-plans", status_code=303)
    sc = _scope(request, db)
    is_director = bool(request.session.get("director"))
    if sc.is_teacher and not is_director and p.person_id != request.session.get("person_id"):
        return _deny()
    academic = db.get(Person, p.academic_by) if p.academic_by else None
    director = db.get(Person, p.director_by) if p.director_by else None
    return serve_generated(render_plan_memo(p, get_school(db), academic=academic, director=director),
                           _DOCX)


@router.get("/academic/lesson-plans/{plan_id}/units", response_class=HTMLResponse)
def lesson_plan_units(request: Request, plan_id: int, db: Session = Depends(get_db),
                      msg: str = "", err: str = ""):
    """หน้าชุดแผน: เพิ่มหน่วย/แผนก่อนส่ง และบันทึกผลหลังสอนหลัง ผอ. อนุมัติ"""
    from app.services import lesson_set
    p, res = _plan_or_deny(request, db, plan_id)
    if p is None:
        return res
    if lesson_set.ensure_notes(db, p):
        db.commit()
    mine = p.person_id == request.session.get("person_id")
    return templates.TemplateResponse("lesson_plan_units.html", {
        "request": request, "school": get_school(db), "p": p, "teacher": p.teacher,
        "units": p.units_rows, "is_director": res, "mine": mine,
        "can_record": mine and p.status == "approved",
        "can_edit": mine and lesson_set.can_edit(p), "ls": lesson_set,
        "groups": lesson_set.groups(p), "ranges": lesson_set.unit_ranges(p),
        "progress": lesson_set.progress(p), "send_block": lesson_set.ready_to_send(p),
        "slots": lesson_set.slots(p), "slot_progress": lesson_set.slot_progress(p),
        "is_reviewer": not _scope(request, db).is_teacher,
        "msg": msg, "err": err,
    })


@router.post("/academic/lesson-plans/{plan_id}/units/{unit_id}/save")
def lesson_unit_save(request: Request, plan_id: int, unit_id: int, db: Session = Depends(get_db),
                     name: str = Form(""), hours: str = Form(""), taught_at: str = Form(""),
                     k_text: str = Form(""), p_text: str = Form(""), a_text: str = Form(""),
                     problem: str = Form(""), suggestion: str = Form("")):
    """ครูบันทึกผลการจัดการเรียนรู้ของหน่วยหนึ่ง"""
    from datetime import datetime as _dt
    from app.models import LessonUnit
    p, res = _plan_or_deny(request, db, plan_id, owner_only=True)
    if p is None:
        return res
    if p.status != "approved":
        return RedirectResponse(
            f"/academic/lesson-plans/{plan_id}/units?err=บันทึกผลหลังสอนได้เมื่อ ผอ. อนุมัติแผนแล้ว",
            status_code=303)
    u = db.get(LessonUnit, unit_id)
    if not u or u.plan_id != p.id:
        return RedirectResponse(f"/academic/lesson-plans/{plan_id}/units?err=ไม่พบหน่วยนี้",
                                status_code=303)
    u.name = (name or "").strip()
    u.hours = _to_float(hours) or None
    u.taught_at = parse_be_date(taught_at) if (taught_at or "").strip() else None
    u.k_text = (k_text or "").strip()
    u.p_text = (p_text or "").strip()
    u.a_text = (a_text or "").strip()
    u.problem = (problem or "").strip()
    u.suggestion = (suggestion or "").strip()
    u.result_at = _dt.now()
    db.commit()
    return RedirectResponse(f"/academic/lesson-plans/{plan_id}/units?msg=บันทึกหลังสอน{'แผน' if (p.mode or '') == 'plan' else 'หน่วย'}ที่ {u.seq} แล้ว",
                            status_code=303)


@router.post("/academic/lesson-plans/{plan_id}/notes/{note_id}/save")
def lesson_note_save(request: Request, plan_id: int, note_id: int, db: Session = Depends(get_db),
                     name: str = Form(""), taught_at: str = Form(""),
                     k_text: str = Form(""), p_text: str = Form(""), a_text: str = Form(""),
                     problem: str = Form(""), suggestion: str = Form("")):
    """แบบทั้งหน่วย: บันทึกหลังสอนของแผนหนึ่งในหน่วย (1 ช่องต่อ 1 แผน)"""
    from datetime import datetime as _dt
    from app.models import LessonNote
    p, res = _plan_or_deny(request, db, plan_id, owner_only=True)
    if p is None:
        return res
    if p.status != "approved":
        return _set_url(plan_id, err="บันทึกหลังสอนได้เมื่อ ผอ. อนุมัติแผนแล้ว")
    n = db.get(LessonNote, note_id)
    if not n or not n.unit or n.unit.plan_id != p.id:
        return _set_url(plan_id, err="ไม่พบช่องบันทึกนี้")
    n.name = (name or "").strip()
    n.taught_at = parse_be_date(taught_at) if (taught_at or "").strip() else None
    n.k_text, n.p_text, n.a_text = (k_text or "").strip(), (p_text or "").strip(), (a_text or "").strip()
    n.problem, n.suggestion = (problem or "").strip(), (suggestion or "").strip()
    n.result_at = _dt.now()
    db.commit()
    from app.services.lesson_set import slots
    label = next((x["label"] for x in slots(p) if x["kind"] == "note" and x["obj"].id == n.id), "แผนนี้")
    return _set_url(plan_id, msg=f"บันทึกหลังสอน{label}แล้ว")


@router.get("/academic/lesson-plans/{plan_id}/units/{unit_id}/file")
def lesson_unit_file(request: Request, plan_id: int, unit_id: int, db: Session = Depends(get_db)):
    """เปิดไฟล์แผนของหน่วยนั้น"""
    from app.models import LessonUnit
    p, res = _plan_or_deny(request, db, plan_id)
    if p is None:
        return res
    u = db.get(LessonUnit, unit_id)
    if not u or u.plan_id != p.id or not u.file_blob:
        return RedirectResponse(f"/academic/lesson-plans/{plan_id}/units", status_code=303)
    return _serve_blob(u.file_blob, u.file_name or "lesson")


@router.get("/academic/lesson-plans/{plan_id}/units/{unit_id}/full")
def lesson_unit_full(request: Request, plan_id: int, unit_id: int, db: Session = Depends(get_db)):
    """ไฟล์แผนของหน่วยนั้น + บันทึกหลังสอน ต่อท้ายเป็นไฟล์เดียว (เฉพาะไฟล์ Word)"""
    from app.models import LessonUnit
    from app.services.lesson_after_doc import merge_with_plan
    p, res = _plan_or_deny(request, db, plan_id)
    if p is None:
        return res
    u = db.get(LessonUnit, unit_id)
    if not u or u.plan_id != p.id:
        return RedirectResponse(f"/academic/lesson-plans/{plan_id}/units", status_code=303)
    from app.services import lesson_set
    if lesson_set.ensure_notes(db, p):
        db.commit()
    director = db.get(Person, p.director_by) if p.director_by else None
    path = merge_with_plan(p, get_school(db), u, director=director)
    if not path:
        return RedirectResponse(
            f"/academic/lesson-plans/{plan_id}/units?err=รวมไฟล์ได้เฉพาะแผนที่เป็นไฟล์ Word "
            "ไฟล์ PDF หรือรูป ให้โหลดบันทึกหลังสอนไปพิมพ์แนบท้ายแทน", status_code=303)
    return serve_generated(path, _DOCX)


@router.get("/academic/lesson-plans/{plan_id}/after")
def lesson_plan_after(request: Request, plan_id: int, db: Session = Depends(get_db),
                      unit: int = 0, note: int = 0):
    """บันทึกหลังการจัดการเรียนรู้ ทุกหน่วยในไฟล์เดียว (หรือเฉพาะหน่วยที่ระบุ)"""
    from app.services.lesson_after_doc import render_after_notes
    p, res = _plan_or_deny(request, db, plan_id)
    if p is None:
        return res
    from app.services import lesson_set
    if lesson_set.ensure_notes(db, p):
        db.commit()
    picked = [x for x in lesson_set.slots(p)
              if (not unit or x["row"].id == unit) and (not note or (x["kind"] == "note" and x["obj"].id == note))]
    director = db.get(Person, p.director_by) if p.director_by else None
    return serve_generated(render_after_notes(p, get_school(db), slots=picked, director=director),
                           _DOCX)


@router.post("/academic/lesson-plans/{plan_id}/reupload")
async def lesson_plan_reupload(request: Request, plan_id: int, db: Session = Depends(get_db),
                              file: UploadFile = File(None)):
    """หัวหน้าวิชาการ/ผอ. อัปโหลดไฟล์แผนที่ 'เซ็นแล้ว' ทับของเดิม (ไม่เปลี่ยนสถานะ)
    ใช้เมื่อดาวน์โหลดไฟล์ไปเซ็นในโปรแกรมของตัวเองแล้วนำกลับเข้าระบบ"""
    from app.models import LessonPlan
    from app.services.file_upload import detect_ext
    # อนุญาตเฉพาะผู้ตรวจ (ไม่ใช่ครู) หรือ ผอ. เท่านั้น
    if _scope(request, db).is_teacher and not request.session.get("director"):
        return _deny()
    p = db.get(LessonPlan, plan_id)
    if not p:
        return RedirectResponse("/academic/lesson-plans", status_code=303)
    data = await file.read() if file is not None else b""
    if not data:
        return RedirectResponse(f"/academic/lesson-plans/{plan_id}?err=ยังไม่ได้แนบไฟล์", status_code=303)
    ext = detect_ext(data, file.filename or "")
    if ext not in _PLAN_EXT_SIGNED:
        return RedirectResponse(f"/academic/lesson-plans/{plan_id}?err=ไฟล์ที่เซ็นแล้วต้องเป็น Word หรือ PDF",
                                status_code=303)
    if len(data) > _PLAN_MAX:
        return RedirectResponse(
            f"/academic/lesson-plans/{plan_id}?err=ไฟล์ใหญ่เกิน {_PLAN_MAX // (1024 * 1024)} MB",
            status_code=303)
    p.file_blob = data
    p.file_name = (file.filename or f"lesson.{ext}").strip()[:120]
    db.commit()
    return RedirectResponse(f"/academic/lesson-plans/{plan_id}?msg=อัปโหลดไฟล์ที่เซ็นแล้วเรียบร้อย",
                            status_code=303)


# ---------------- ส่งใบลา (ครูส่ง -> หัวหน้าฝ่ายบุคคลอนุมัติ + อีเมลแจ้ง) ----------------
@router.get("/me/leave", response_class=HTMLResponse)
def my_leave_page(request: Request, db: Session = Depends(get_db), msg: str = "", err: str = "", edit: int = 0):
    from app.models import LeaveRequest
    pid = request.session.get("person_id")
    plans = (db.query(LeaveRequest).filter(LeaveRequest.person_id == (pid or 0))
             .order_by(LeaveRequest.submitted_at.desc()).all())
    from app.services.leave_stats import leave_stats, HALF_LABEL
    stats = leave_stats(db, pid) if pid else None
    me = db.get(Person, pid) if pid else None
    last_wg = next((x.work_group for x in plans if (x.work_group or "").strip()), "")
    ed_lv = next((x for x in plans if x.id == edit and x.status == "returned"), None)
    prefill = {}
    if ed_lv:          # ส่งกลับให้แก้: เติมข้อมูลเดิมลงฟอร์ม
        prefill = {"edit_id": ed_lv.id, "leave_type": ed_lv.leave_type, "half_day": ed_lv.half_day or "",
                   "start_date": be_date_input(ed_lv.start_date),
                   "end_date": be_date_input(ed_lv.end_date) if ed_lv.end_date != ed_lv.start_date else "",
                   "work_group": ed_lv.work_group or "", "reason": ed_lv.reason or "", "contact": ed_lv.contact or ""}
    return templates.TemplateResponse("academic_my_leave.html", {
        "request": request, "school": get_school(db), "leaves": plans, "stats": stats,
        "half_label": HALF_LABEL, "me": me, "last_wg": last_wg, "prefill": prefill, "edit_req": ed_lv,
        "my_pid": pid, "be_date": be_date_input, "msg": msg, "err": err,
    })


async def _read_upload(f):
    """อ่านไฟล์แนบ (จำกัด ~8MB) - คืน (bytes, ชื่อไฟล์) หรือ (None, '')"""
    if not f or not getattr(f, "filename", ""):
        return None, ""
    data = await f.read()
    if not data or len(data) > 8 * 1024 * 1024:
        return None, ""
    return data, f.filename


@router.get("/me/leave/count")
def my_leave_count(start: str = "", end: str = "", leave_type: str = "", half_day: str = ""):
    """นับวันลาแบบเดียวกับตอนบันทึก (ฟอร์มเรียกระหว่างพิมพ์)"""
    from fastapi.responses import JSONResponse
    from app.services.leave_stats import count_leave_days
    sd, ed = parse_be_date(start), parse_be_date(end)
    r = count_leave_days(sd, ed or sd, leave_type, half_day if half_day in ("am", "pm") else "")
    return JSONResponse({"days": r["days"], "calendar": r["calendar"], "workday_rule": r["workday_rule"],
                         "skipped": [be_date_input(d)[:5] + " " + (lb if len(lb) <= 14 else "วันหยุดราชการ") for d, lb in r["skipped"]]})


@router.get("/me/leave/draft-preview")
def my_leave_draft_preview(request: Request, db: Session = Depends(get_db), doc: str = "",
                           leave_type: str = "ลากิจส่วนตัว", start_date: str = "", end_date: str = "",
                           half_day: str = "", reason: str = "", contact: str = "", work_group: str = ""):
    """ดูตัวอย่างใบลาจากข้อมูลในฟอร์ม (ยังไม่บันทึก)"""
    from types import SimpleNamespace
    from fastapi.responses import JSONResponse
    from app.services.leave_stats import count_leave_days
    pid = request.session.get("person_id")
    sd = parse_be_date(start_date)
    if not pid or not sd:
        return JSONResponse({"ok": False, "msg": "กรอกวันที่เริ่มลาก่อน", "docs": [{"key": "form", "label": "ใบลา", "file": None}]})
    ed = parse_be_date(end_date) or sd
    hd = half_day if half_day in ("am", "pm") else ""
    lv = SimpleNamespace(id=0, person_id=pid, leave_type=leave_type, start_date=sd, end_date=ed,
                         days=count_leave_days(sd, ed, leave_type, hd)["days"], half_day=hd,
                         reason=reason, contact=contact, work_group=work_group, status="draft",
                         personnel_by=None, personnel_at=None, decided_at=None, director_by=None,
                         created_at=datetime.now(), submitted_at=datetime.now(), year=None)
    return _doc_preview_json(lambda: _leave_docx(db, lv), "ใบลา", None, doc)


@router.post("/me/leave/submit")
async def my_leave_submit(request: Request, db: Session = Depends(get_db),
                          leave_type: str = Form("ลากิจ"), start_date: str = Form(""),
                          end_date: str = Form(""), reason: str = Form(""), contact: str = Form(""),
                          work_group: str = Form(""), half_day: str = Form(""),
                          edit_id: str = Form(""), attachment: UploadFile = File(None)):
    from app.models import LeaveRequest
    pid = request.session.get("person_id")
    if not pid:
        return RedirectResponse("/me/leave?err=บัญชีนี้ไม่ได้ผูกกับบุคลากร ส่งใบลาไม่ได้", status_code=303)
    sd, ed = parse_be_date(start_date), parse_be_date(end_date)
    if not sd:
        return RedirectResponse("/me/leave?err=กรอกวันที่เริ่มลา", status_code=303)
    ed = ed or sd
    half_day = half_day if half_day in ("am", "pm") else ""
    if half_day and ed != sd:
        return RedirectResponse("/me/leave?err=ลาครึ่งวันได้เฉพาะวันเดียว (วันเริ่มกับวันสิ้นสุดต้องเป็นวันเดียวกัน)", status_code=303)
    if ed < sd:
        return RedirectResponse("/me/leave?err=วันที่สิ้นสุดต้องไม่ก่อนวันที่เริ่มลา", status_code=303)
    from app.services.leave_stats import count_leave_days
    days = count_leave_days(sd, ed, leave_type, half_day)["days"]
    if not days:
        return RedirectResponse("/me/leave?err=ช่วงวันที่เลือกไม่มีวันทำการ (เป็นวันหยุดทั้งหมด)", status_code=303)
    from app.services.leave_stats import HALF_LABEL
    half_txt = f" ({HALF_LABEL[half_day]})" if half_day else ""
    fdata, fname = await _read_upload(attachment)
    vals = dict(leave_type=(leave_type or "ลากิจ").strip(), start_date=sd, end_date=ed, days=days,
                half_day=half_day, reason=(reason or "").strip(), contact=(contact or "").strip(),
                work_group=(work_group or "").strip())
    old = db.get(LeaveRequest, _to_int(edit_id, 0)) if edit_id else None
    if old and old.person_id == pid and old.status == "returned":   # แก้แล้วส่งใหม่ที่คำขอเดิม
        lv = old
        for k, v in vals.items():
            setattr(lv, k, v)
        lv.status = "pending"
        lv.personnel_at = None; lv.personnel_by = None; lv.personnel_comment = ""
        if fdata:
            lv.attachment, lv.attachment_name = fdata, fname
    else:
        lv = LeaveRequest(person_id=pid, attachment=fdata, attachment_name=fname, **vals)
        db.add(lv)
    db.commit()
    person = db.get(Person, pid)
    s = get_school(db)
    _atts = [(fname, fdata)] if fdata else None    # แนบใบลาที่เซ็นแล้ว (ถ้าครูแนบมา)
    _send_notice(s.hr_head_email,
                 f"[ใบลา] {person.name if person else ''} ขอ{lv.leave_type} {days:g} วัน{half_txt}",
                 f"<p><b>{person.name if person else ''}</b> ยื่นใบลาในระบบ</p>"
                 f"<p>ประเภท: {lv.leave_type}<br>ตั้งแต่ {be_date_input(sd)} ถึง {be_date_input(ed)} "
                 f"รวม {days:g} วัน{half_txt}</p><p>เหตุผล: {lv.reason or '-'}</p>"
                 f"<p>ติดต่อระหว่างลา: {lv.contact or '-'}</p>"
                 + ("<p>📎 แนบไฟล์ใบลาที่เซ็นแล้วมาด้วย</p>" if fdata else "")
                 + _review_button("/hr/leave-requests"),
                 attachments=_atts)
    return RedirectResponse("/me/leave?msg=ส่งใบลาแล้ว แจ้งหัวหน้าฝ่ายบุคคลทางอีเมลเรียบร้อย", status_code=303)


# ---------------- ขอไปราชการ/อบรม (ครูส่ง -> หัวหน้าฝ่ายบุคคลอนุมัติ + อีเมล) ----------------
@router.get("/me/travel", response_class=HTMLResponse)
def my_travel_page(request: Request, db: Session = Depends(get_db), msg: str = "", err: str = "", edit: int = 0):
    from app.models import TravelRequest
    pid = request.session.get("person_id")
    trips = (db.query(TravelRequest).filter(TravelRequest.person_id == (pid or 0))
             .order_by(TravelRequest.submitted_at.desc()).all())
    teachers = (db.query(Person).filter(Person.active == True, Person.id != (pid or 0))  # noqa: E712
                .order_by(Person.name).all())
    from app.services.travel_cost import ITEMS, CAR_RATE, prefill_fields
    ed_tr = next((x for x in trips if x.id == edit and x.status == "returned"), None)
    prefill = {}
    if ed_tr:
        prefill = {"edit_id": ed_tr.id, "purpose_type": ed_tr.purpose_type or "", "purpose_other": ed_tr.purpose_other or "",
                   "subject": ed_tr.subject or "", "place": ed_tr.place or "",
                   "start_date": be_date_input(ed_tr.start_date),
                   "end_date": be_date_input(ed_tr.end_date) if ed_tr.end_date != ed_tr.start_date else "",
                   "reimburse": ed_tr.reimburse or "", "doc_ref": ed_tr.doc_ref or "",
                   "doc_date": be_date_input(ed_tr.doc_date) if ed_tr.doc_date else "",
                   "substitute_person_id": str(ed_tr.substitute_person_id or "")}
        prefill.update(prefill_fields(ed_tr))
    return templates.TemplateResponse("academic_my_travel.html", {
        "prefill": prefill, "edit_req": ed_tr,
        "request": request, "school": get_school(db), "trips": trips,
        "me": db.get(Person, pid) if pid else None, "cost_items": ITEMS, "car_rate": CAR_RATE,
        "teachers": teachers, "my_pid": pid, "msg": msg, "err": err,
    })


@router.post("/me/travel/submit")
async def my_travel_submit(request: Request, db: Session = Depends(get_db),
                           subject: str = Form(""), place: str = Form(""),
                           start_date: str = Form(""), end_date: str = Form(""),
                           purpose_type: str = Form(""), purpose_other: str = Form(""),
                           doc_ref: str = Form(""), doc_date: str = Form(""),
                           reimburse: str = Form(""), cost_types: list[str] = Form(default=[]),
                           car_plate: str = Form(""), cost_other: str = Form(""),
                           budget: str = Form(""), budget_words: str = Form(""),
                           substitute_person_id: str = Form(""), edit_id: str = Form(""),
                           travel_form: UploadFile = File(None),
                           doc_attachment: UploadFile = File(None)):
    from app.models import TravelRequest
    pid = request.session.get("person_id")
    if not pid:
        return RedirectResponse("/me/travel?err=บัญชีนี้ไม่ได้ผูกกับบุคลากร", status_code=303)
    sd, ed = parse_be_date(start_date), parse_be_date(end_date)
    if not (subject or "").strip() or not sd:
        return RedirectResponse("/me/travel?err=กรอกเรื่องและวันที่เริ่มให้ครบ", status_code=303)
    ed = ed or sd
    if ed < sd:
        return RedirectResponse("/me/travel?err=วันที่สิ้นสุดต้องไม่ก่อนวันที่เริ่ม", status_code=303)
    days = (ed - sd).days + 1
    # ขอเบิกหรือไม่: ครูต้องเลือกเองทุกครั้ง (ระบบไม่เดาจากไฟล์ที่แนบ)
    if reimburse not in ("yes", "no"):
        return RedirectResponse("/me/travel?err=เลือกว่าไม่ขอเบิก หรือขอเบิกค่าใช้จ่าย", status_code=303)
    cost = {}
    if reimburse == "yes":
        from app.services.travel_cost import parse_form, legacy_fields
        parsed = parse_form(await request.form())
        if not parsed["items"]:
            return RedirectResponse("/me/travel?err=เลือกรายการค่าใช้จ่ายที่ขอเบิกอย่างน้อย 1 รายการ", status_code=303)
        if parsed["err"]:
            return RedirectResponse("/me/travel?err=" + parsed["err"], status_code=303)
        cost = legacy_fields(parsed)
    tf_data, tf_name = await _read_upload(travel_form)    # ใบไปราชการที่กรอกแล้ว
    fdata, fname = await _read_upload(doc_attachment)      # เอกสารประกอบ (หนังสือเชิญ/คำสั่ง)
    vals = dict(
        subject=subject.strip(), place=(place or "").strip(),
        start_date=sd, end_date=ed, days=days,
        purpose_type=(purpose_type or "").strip(), purpose_other=(purpose_other or "").strip(),
        doc_ref=(doc_ref or "").strip(), doc_date=parse_be_date(doc_date),
        reimburse=reimburse, cost_types=cost.get("cost_types", ""),
        car_plate=cost.get("car_plate", ""), cost_other=cost.get("cost_other", ""),
        budget=cost.get("budget", 0.0), budget_words=cost.get("budget_words", ""),
        cost_detail=cost.get("cost_detail", ""),
        substitute_person_id=_to_int(substitute_person_id, 0) or None)
    old = db.get(TravelRequest, _to_int(edit_id, 0)) if edit_id else None
    if old and old.person_id == pid and old.status == "returned":   # แก้แล้วส่งใหม่ที่คำขอเดิม
        tr = old
        for k, v in vals.items():
            setattr(tr, k, v)
        tr.status = "pending"
        tr.personnel_at = None; tr.personnel_by = None; tr.personnel_comment = ""
        if tf_data:
            tr.attachment, tr.attachment_name = tf_data, tf_name
        if fdata:
            tr.doc_attachment, tr.doc_attachment_name = fdata, fname
    else:
        tr = TravelRequest(person_id=pid, attachment=tf_data, attachment_name=tf_name,
                           doc_attachment=fdata, doc_attachment_name=fname, **vals)
        db.add(tr)
    db.commit()
    person = db.get(Person, pid)
    s = get_school(db)
    _atts = [a for a in [(tf_name, tf_data), (fname, fdata)] if a[1]] or None
    sub = db.get(Person, tr.substitute_person_id) if tr.substitute_person_id else None
    _send_notice(s.hr_head_email,
                 f"[ขอไปราชการ] {person.name if person else ''}: {tr.subject}",
                 f"<p><b>{person.name if person else ''}</b> ขอไปราชการ/อบรมในระบบ</p>"
                 f"<p>เพื่อ: {tr.purpose_type or '-'}<br>เรื่อง: {tr.subject}<br>สถานที่: {tr.place or '-'}<br>"
                 f"ระหว่าง {be_date_input(sd)} ถึง {be_date_input(ed)} รวม {days} วัน</p>"
                 f"<p>งบประมาณ: {tr.budget:,.0f} บาท {('('+tr.budget_words+')') if tr.budget_words else ''}</p>"
                 f"<p>ครูสอนแทน: {sub.name if sub else '-'}</p>"
                 + ("<p>📎 แนบใบไปราชการมาด้วย</p>" if tf_data else "")
                 + ("<p>📎 แนบเอกสารประกอบมาด้วย</p>" if fdata else "")
                 + _review_button("/hr/travel-requests"),
                 attachments=_atts)
    return RedirectResponse("/me/travel?msg=ส่งคำขอไปราชการแล้ว แจ้งหัวหน้าฝ่ายบุคคลทางอีเมลเรียบร้อย", status_code=303)


@router.post("/me/leave/{lid}/delete")
def my_leave_delete(lid: int, request: Request, db: Session = Depends(get_db)):
    """ครูลบคำขอลาของตัวเอง (ลบ record ในทะเบียนวันลาที่ผูกไว้ด้วย)"""
    from app.models import LeaveRequest, LeaveRecord
    lv = db.get(LeaveRequest, lid)
    if lv and lv.person_id == request.session.get("person_id") and lv.status not in ("pending", "rejected", "returned"):
        # ส่งต่อ ผอ. หรืออนุมัติแล้ว ลบเองไม่ได้ (กันวันลาในทะเบียนหาย) ให้แจ้งงานบุคคล
        return RedirectResponse("/me/leave?err=ใบลานี้ผ่านการตรวจแล้ว ลบเองไม่ได้ แจ้งงานบุคคลหากต้องการยกเลิก", status_code=303)
    if lv and lv.person_id == request.session.get("person_id"):
        if lv.record_id:
            rec = db.get(LeaveRecord, lv.record_id)
            if rec:
                db.delete(rec)
        db.delete(lv); db.commit()
        return RedirectResponse("/me/leave?msg=ลบคำขอลาแล้ว", status_code=303)
    return RedirectResponse("/me/leave?err=ลบไม่ได้ (ไม่ใช่คำขอของคุณ)", status_code=303)


@router.post("/me/travel/{tid}/delete")
def my_travel_delete(tid: int, request: Request, db: Session = Depends(get_db)):
    """ครูลบคำขอไปราชการของตัวเอง"""
    from app.models import TravelRequest, TravelRecord
    tr = db.get(TravelRequest, tid)
    if tr and tr.person_id == request.session.get("person_id") and tr.status not in ("pending", "rejected", "returned"):
        return RedirectResponse("/me/travel?err=คำขอนี้ผ่านการตรวจแล้ว ลบเองไม่ได้ แจ้งงานบุคคลหากต้องการยกเลิก", status_code=303)
    if tr and tr.person_id == request.session.get("person_id"):
        if tr.record_id:
            rec = db.get(TravelRecord, tr.record_id)
            if rec:
                db.delete(rec)
        db.delete(tr); db.commit()
        return RedirectResponse("/me/travel?msg=ลบคำขอไปราชการแล้ว", status_code=303)
    return RedirectResponse("/me/travel?err=ลบไม่ได้ (ไม่ใช่คำขอของคุณ)", status_code=303)


def _self_or_hr(request, owner_pid) -> bool:
    """เข้าถึงได้ = เจ้าของคำขอ (ครู) หรือ เจ้าของระบบ หรือ ผอ. หรือ มีสิทธิ์งานบุคคล"""
    s = request.session
    if s.get("person_id") and s.get("person_id") == owner_pid:
        return True
    if s.get("owner") or s.get("director"):        # ผอ.เปิดดูไฟล์ต้นฉบับได้เพื่อพิจารณา
        return True
    from app.modules import parse_modules
    return "hr" in parse_modules(s.get("mods") or "")


def _serve_attachment(data, name):
    from fastapi import Response
    from urllib.parse import quote
    import mimetypes
    ctype = mimetypes.guess_type(name or "")[0] or "application/octet-stream"
    fn = quote(name or "attachment")
    return Response(content=data, media_type=ctype,
                    headers={"Content-Disposition": f"inline; filename*=UTF-8''{fn}"})


@router.get("/me/leave/blank.docx")
def my_leave_blank():
    """ดาวน์โหลดแบบฟอร์มใบลาเปล่า (จุดไข่ปลาให้กรอกเอง) - ไฟล์ต้นฉบับ ไม่หักโควตา"""
    from pathlib import Path
    p = Path(__file__).resolve().parent.parent / "data" / "forms" / "leave_form.docx"
    return serve_generated(str(p), _DOCX, count=False, download_name="แบบฟอร์มใบลา.docx")


@router.get("/me/leave/{lid}/form.docx")
def my_leave_form_docx(lid: int, request: Request, db: Session = Depends(get_db)):
    from app.models import LeaveRequest
    lv = db.get(LeaveRequest, lid)
    if not lv or not _self_or_hr(request, lv.person_id):
        return RedirectResponse("/me/leave", status_code=303)
    return serve_generated(_leave_docx(db, lv), _DOCX)


def _leave_docx(db, lv):
    """สร้างใบลา Word ของคำขอลา คืน path"""
    from app.services.gov_forms import render_leave_official
    from types import SimpleNamespace
    school = get_school(db)
    # ผู้ตรวจสอบ = หัวหน้าบุคคลที่ส่งต่อ (personnel_by)
    checker = db.get(Person, lv.personnel_by) if lv.personnel_by else None
    # อนุมัติแล้ว -> ผอ. (director_by หรือชื่อ ผอ.จากตั้งค่า) + ติ๊กอนุญาต
    approver = None
    if lv.status == "approved":
        d = db.get(Person, lv.director_by) if lv.director_by else None
        approver = d or SimpleNamespace(name=(school.director_name or ""))
    from app.services.leave_stats import HALF_LABEL
    rec = lv
    if getattr(lv, "half_day", "") in HALF_LABEL:      # ใบลาครึ่งวัน: บอกช่วงเช้า/บ่ายต่อท้ายเหตุผล
        class _R:
            def __getattr__(self, k):
                return getattr(lv, k)
        rec = _R()
        rec.reason = ((lv.reason or "").strip() + f" ({HALF_LABEL[lv.half_day]})").strip()
    return render_leave_official(
        school, db.get(Person, lv.person_id), rec, db=db,
        checker=checker, checker_date=lv.personnel_at,
        approver=approver, approve_date=lv.decided_at,
        work_group=getattr(lv, "work_group", ""))


def _doc_preview_json(path_fn, label, file_url, doc):
    """ดูตัวอย่างเอกสาร 1 ฉบับ (รูปแบบเดียวกับ /approvals/.../preview ใช้กับ doc-preview.js)"""
    from fastapi.responses import JSONResponse
    from app.services import doc_preview as dp
    from app.tenancy import current_school_id
    if not doc:
        return JSONResponse({"docs": [{"key": "form", "label": label, "file": file_url}]})
    if not dp.available():
        return JSONResponse({"ok": False, "msg": "เซิร์ฟเวอร์ยังไม่พร้อมแสดงตัวอย่าง ดาวน์โหลดไปเปิดแทน"})
    try:
        m = dp.build(path_fn(), current_school_id.get())
    except (dp.PreviewBusy, dp.PreviewFailed) as e:
        return JSONResponse({"ok": False, "msg": str(e)})
    except Exception:
        return JSONResponse({"ok": False, "msg": "สร้างตัวอย่างไม่สำเร็จ ดาวน์โหลดไปเปิดแทน"})
    return JSONResponse({"ok": True, "total": m["total"], "cut": m["cut"],
                         "pages": [f"/approvals/preview/{m['key']}/{i}.png" for i in range(1, m["pages"] + 1)]})


@router.get("/me/leave/{lid}/preview")
def my_leave_preview(lid: int, request: Request, db: Session = Depends(get_db), doc: str = ""):
    from fastapi.responses import JSONResponse
    from app.models import LeaveRequest
    lv = db.get(LeaveRequest, lid)
    if not lv or not _self_or_hr(request, lv.person_id):
        return JSONResponse({"ok": False, "msg": "ไม่พบใบลานี้", "docs": []})
    return _doc_preview_json(lambda: _leave_docx(db, lv), "ใบลา", f"/me/leave/{lid}/form.docx", doc)


@router.get("/me/leave/{lid}/file")
def my_leave_file(lid: int, request: Request, db: Session = Depends(get_db)):
    from app.models import LeaveRequest
    lv = db.get(LeaveRequest, lid)
    if not lv or not lv.attachment or not _self_or_hr(request, lv.person_id):
        return RedirectResponse("/me/leave", status_code=303)
    return _serve_attachment(lv.attachment, lv.attachment_name)


@router.get("/me/travel/blank.docx")
def my_travel_blank():
    """ดาวน์โหลดแบบฟอร์มขอไปราชการเปล่า (จุดไข่ปลา) - ไฟล์ต้นฉบับ ไม่หักโควตา"""
    from pathlib import Path
    p = Path(__file__).resolve().parent.parent / "data" / "forms" / "travel_form.docx"
    return serve_generated(str(p), _DOCX, count=False, download_name="แบบฟอร์มขออนุญาตไปราชการ.docx")


@router.get("/me/travel/{tid}/form.docx")
def my_travel_form_docx(tid: int, request: Request, db: Session = Depends(get_db)):
    from app.models import TravelRequest
    tr = db.get(TravelRequest, tid)
    if not tr or not _self_or_hr(request, tr.person_id):
        return RedirectResponse("/me/travel", status_code=303)
    return serve_generated(_travel_docx(db, tr), _DOCX)


@router.get("/me/travel/baht-text")
def my_travel_baht_text(amount: float = 0):
    from fastapi.responses import JSONResponse
    from app.thai_utils import bahttext
    return JSONResponse({"text": bahttext(max(0.0, amount)) if amount else ""})


@router.get("/me/travel/draft-preview")
def my_travel_draft_preview(request: Request, db: Session = Depends(get_db), doc: str = ""):
    """ดูตัวอย่างบันทึกขอไปราชการจากข้อมูลในฟอร์ม (ยังไม่บันทึก)"""
    from types import SimpleNamespace
    from fastapi.responses import JSONResponse
    from app.services.travel_cost import parse_form, legacy_fields
    q = request.query_params
    pid = request.session.get("person_id")
    sd = parse_be_date(q.get("start_date", ""))
    if not pid or not sd:
        return JSONResponse({"ok": False, "msg": "กรอกเรื่องและวันที่เริ่มก่อน",
                             "docs": [{"key": "form", "label": "บันทึกขอไปราชการ", "file": None}]})
    ed = parse_be_date(q.get("end_date", "")) or sd
    reimb = q.get("reimburse", "")
    cost = legacy_fields(parse_form(q)) if reimb == "yes" else {}
    tr = SimpleNamespace(id=0, person_id=pid, subject=q.get("subject", ""), place=q.get("place", ""),
                         start_date=sd, end_date=ed, days=max(1, (ed - sd).days + 1),
                         purpose_type=q.get("purpose_type", ""), purpose_other=q.get("purpose_other", ""),
                         doc_ref=q.get("doc_ref", ""), doc_date=parse_be_date(q.get("doc_date", "")),
                         reimburse=reimb, cost_types=cost.get("cost_types", ""), car_plate=cost.get("car_plate", ""),
                         cost_other=cost.get("cost_other", ""), budget=cost.get("budget", 0),
                         budget_words=cost.get("budget_words", ""), cost_detail=cost.get("cost_detail", ""),
                         substitute_person_id=_to_int(q.get("substitute_person_id", ""), 0) or None,
                         status="draft", director_by=None, decided_at=None, personnel_by=None, personnel_at=None,
                         submitted_at=datetime.now(), created_at=datetime.now(), note="")
    return _doc_preview_json(lambda: _travel_docx(db, tr), "บันทึกขอไปราชการ", None, doc)


@router.get("/me/travel/{tid}/preview")
def my_travel_preview(tid: int, request: Request, db: Session = Depends(get_db), doc: str = ""):
    from fastapi.responses import JSONResponse
    from app.models import TravelRequest
    tr = db.get(TravelRequest, tid)
    if not tr or not _self_or_hr(request, tr.person_id):
        return JSONResponse({"ok": False, "msg": "ไม่พบคำขอนี้", "docs": []})
    return _doc_preview_json(lambda: _travel_docx(db, tr), "แบบขออนุญาตไปราชการ", f"/me/travel/{tid}/form.docx", doc)


def _travel_docx(db, tr):
    from app.services.gov_forms import render_travel_official
    from types import SimpleNamespace
    approver = None
    if tr.status == "approved":
        d = db.get(Person, tr.director_by) if tr.director_by else None
        approver = d or SimpleNamespace(name=(get_school(db).director_name or ""))
    return render_travel_official(get_school(db), db.get(Person, tr.person_id), tr, db=db,
                                  approver=approver, approve_date=tr.decided_at)


@router.get("/me/travel/{tid}/file")
def my_travel_file(tid: int, request: Request, db: Session = Depends(get_db)):
    from app.models import TravelRequest
    tr = db.get(TravelRequest, tid)
    if not tr or not tr.attachment or not _self_or_hr(request, tr.person_id):
        return RedirectResponse("/me/travel", status_code=303)
    return _serve_attachment(tr.attachment, tr.attachment_name)


@router.get("/me/travel/{tid}/doc")
def my_travel_doc(tid: int, request: Request, db: Session = Depends(get_db)):
    from app.models import TravelRequest
    tr = db.get(TravelRequest, tid)
    if not tr or not tr.doc_attachment or not _self_or_hr(request, tr.person_id):
        return RedirectResponse("/me/travel", status_code=303)
    return _serve_attachment(tr.doc_attachment, tr.doc_attachment_name)


# ---------------- ห้องเรียน ----------------
@router.get("/academic/classes", response_class=HTMLResponse)
def classes_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    y = year or _acad_year(db)
    sc = _scope(request, db)
    rows = _sorted_classes(db.query(AcadClass).filter_by(year=y).all())
    if sc.is_teacher:
        rows = [c for c in rows if c.id in sc.class_ids]
    return templates.TemplateResponse("academic_classes.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "rows": rows, "levels": SCHOOL_LEVELS, "class_label": _class_label,
        "teachers": db.query(Person).filter_by(active=True).order_by(Person.name).all(),
        "is_teacher": sc.is_teacher,
        "homeroom_ids": (sc.homeroom_ids or set()),
    })


@router.post("/academic/classes/add")
def class_add(request: Request, db: Session = Depends(get_db), year: str = Form(""), level: str = Form(""),
              room: str = Form(""), homeroom_id: str = Form(""), co_homeroom_id: str = Form("")):
    if _scope(request, db).is_teacher:
        return _deny()
    y = _to_int(year, 0) or _acad_year(db)
    lv = (level or "").strip()
    rm = (room or "").strip()
    if lv and not db.query(AcadClass).filter_by(year=y, level=lv, room=rm).first():
        db.add(AcadClass(year=y, level=lv, room=rm,
                         homeroom_id=_to_int(homeroom_id, 0) or None,
                         co_homeroom_id=_to_int(co_homeroom_id, 0) or None))
        db.commit()
    return RedirectResponse(f"/academic/classes?year={y}", status_code=303)


@router.post("/academic/classes/{cid}/update")
def class_update(cid: int, request: Request, db: Session = Depends(get_db), level: str = Form(""),
                 room: str = Form(""), homeroom_id: str = Form(""),
                 co_homeroom_id: str = Form(""), note: str = Form("")):
    if _scope(request, db).is_teacher:
        return _deny()
    c = db.get(AcadClass, cid)
    if not c:
        return RedirectResponse("/academic/classes", status_code=303)
    c.level = (level or "").strip() or c.level
    c.room = (room or "").strip()
    c.homeroom_id = _to_int(homeroom_id, 0) or None
    c.co_homeroom_id = _to_int(co_homeroom_id, 0) or None
    c.note = (note or "").strip()
    db.commit()
    return RedirectResponse(f"/academic/classes?year={c.year}", status_code=303)


@router.post("/academic/classes/{cid}/delete")
def class_delete(cid: int, request: Request, db: Session = Depends(get_db)):
    if _scope(request, db).is_teacher:
        return _deny()
    c = db.get(AcadClass, cid)
    y = c.year if c else None
    if c:
        db.delete(c); db.commit()
    return RedirectResponse(f"/academic/classes?year={y or ''}", status_code=303)


@router.get("/academic/classes/{cid}", response_class=HTMLResponse)
def class_detail(request: Request, cid: int, db: Session = Depends(get_db)):
    c = db.get(AcadClass, cid)
    if not c:
        return RedirectResponse("/academic/classes", status_code=303)
    sc = _scope(request, db)
    if not sc.can_class(cid):
        return _deny()
    students = sorted(c.students, key=lambda s: (s.seq or 999, s.name))
    subjects = (db.query(AcadSubject).filter_by(year=c.year, level=c.level)
                .order_by(AcadSubject.seq, AcadSubject.code).all())
    if sc.is_teacher:                      # ครู: เห็น/พิมพ์ ปพ.5 เฉพาะวิชาที่ตัวเองสอนในห้องนี้
        subjects = [x for x in subjects if (cid, x.id) in sc.teach_pairs]
    teach = {t.subject_id: t for t in c.teachings}
    return templates.TemplateResponse("academic_class.html", {
        "request": request, "school": get_school(db), "c": c, "students": students,
        "subjects": subjects, "teach": teach, "class_label": _class_label(c),
        "teachers": db.query(Person).filter_by(active=True).order_by(Person.name).all(),
        "terms": term_choices(c.level), "term_label": term_label,
        "is_sec": is_secondary(c.level),
        "is_kinder": _is_kinder(c.level),
        "is_teacher": sc.is_teacher, "can_edit_roster": sc.can_homeroom(cid),
    })


@router.post("/academic/classes/{cid}/pull-roster")
def class_pull_roster(cid: int, request: Request, db: Session = Depends(get_db)):
    """ดึงนักเรียนจากทะเบียนกลางเข้าห้องนี้ (จับคู่ด้วยชั้น+ห้อง · ข้ามคนที่ดึงมาแล้ว)"""
    c = db.get(AcadClass, cid)
    if not c:
        return RedirectResponse("/academic/classes", status_code=303)
    if not _scope(request, db).can_homeroom(cid):
        return _deny()
    have_ids = {s.student_id for s in c.students if s.student_id}
    have_names = {(s.name or "").strip() for s in c.students}
    q = db.query(Student).filter(Student.level == c.level)
    if (c.room or "").strip():
        q = q.filter(Student.room == c.room)
    seq = max([s.seq or 0 for s in c.students], default=0)
    for st in q.order_by(Student.student_no, Student.name).all():
        if st.id in have_ids or (st.name or "").strip() in have_names:
            continue
        seq += 1
        db.add(AcadStudent(class_id=c.id, student_id=st.id, seq=seq,
                           student_no=st.student_no or "", name=st.name, sex=st.sex or ""))
    db.commit()
    return RedirectResponse(f"/academic/classes/{cid}", status_code=303)


@router.post("/academic/student/{aid}/update")
def acad_student_update(aid: int, request: Request, db: Session = Depends(get_db), seq: str = Form(""),
                        student_no: str = Form(""), name: str = Form(""), sex: str = Form("")):
    s = db.get(AcadStudent, aid)
    if s and not _scope(request, db).can_homeroom(s.class_id):
        return _deny()
    if s:
        s.seq = _to_int(seq, 0)
        s.student_no = (student_no or "").strip()
        s.name = (name or "").strip() or s.name
        s.sex = (sex or "").strip()
        db.commit()
    return RedirectResponse(f"/academic/classes/{s.class_id}" if s else "/academic/classes",
                            status_code=303)


@router.post("/academic/student/{aid}/delete")
def acad_student_delete(aid: int, request: Request, db: Session = Depends(get_db)):
    s = db.get(AcadStudent, aid)
    if s and not _scope(request, db).can_homeroom(s.class_id):
        return _deny()
    cid = s.class_id if s else None
    if s:
        db.delete(s); db.commit()
    return RedirectResponse(f"/academic/classes/{cid}" if cid else "/academic/classes",
                            status_code=303)


@router.post("/academic/classes/{cid}/teaching")
async def teaching_save(cid: int, request: Request, db: Session = Depends(get_db)):
    """กำหนดครูผู้สอนรายวิชาของห้องนี้ (วิชาเดียวกันคนละห้องคนละครูได้)"""
    if _scope(request, db).is_teacher:
        return _deny()
    form = await request.form()
    c = db.get(AcadClass, cid)
    if not c:
        return RedirectResponse("/academic/classes", status_code=303)
    cur = {t.subject_id: t for t in c.teachings}
    for key, val in form.items():
        if not key.startswith("teacher_"):
            continue
        sid = _to_int(key[8:], 0)
        if not sid:
            continue
        raw = (val or "").strip()
        if raw == "":
            tid = None                        # ล้างช่อง = เอาครูออก
        else:
            tid = _resolve_teacher(db, raw)
            if tid is None:
                continue                      # พิมพ์ชื่อไม่ตรงใคร = ไม่แตะ (กันลบพลาด)
        if sid in cur:
            if tid:
                cur[sid].teacher_id = tid
            else:
                db.delete(cur[sid])
        elif tid:
            db.add(AcadTeaching(class_id=cid, subject_id=sid, teacher_id=tid))
    db.commit()
    return RedirectResponse(f"/academic/classes/{cid}?saved=1", status_code=303)


# ---------------- จัดครูเข้าสอน (รายครู · ตารางติ๊กวิชา×ห้อง) ----------------
@router.get("/academic/assign-teachers", response_class=HTMLResponse)
def assign_teachers_page(request: Request, db: Session = Depends(get_db),
                         year: int | None = None, pid: str = "", saved: str = ""):
    """เลือกครู 1 คน แล้วติ๊กว่าสอนวิชาอะไรในห้องไหนบ้าง (เร็วกว่าการไล่ตั้งทีละห้อง)"""
    if _scope(request, db).is_teacher:
        return _deny()
    y = year or _acad_year(db)
    teachers = db.query(Person).filter_by(active=True).order_by(Person.name).all()
    tid = _to_int(pid, 0)
    teacher = db.get(Person, tid) if tid else None
    classes = _sorted_classes(db.query(AcadClass).filter_by(year=y).all())
    subjects = sorted(db.query(AcadSubject).filter_by(year=y).all(),
                      key=lambda s: (s.seq or 0, s.code or ""))
    # ครูปัจจุบันของแต่ละ (ห้อง, วิชา)
    cur = {}
    if classes:
        for t in (db.query(AcadTeaching)
                  .filter(AcadTeaching.class_id.in_([c.id for c in classes])).all()):
            cur[(t.class_id, t.subject_id)] = t.teacher
    # จัดกลุ่มตามระดับชั้น (เฉพาะชั้นที่มีทั้งห้องและวิชา)
    _torder = {1: 0, 2: 1, 0: 2}                 # เรียง ภาค1 -> ภาค2 -> ทั้งปี
    blocks = []
    for lv in sorted({c.level for c in classes}, key=level_rank):
        rooms = [c for c in classes if c.level == lv]
        subs = sorted([s for s in subjects if s.level == lv],
                      key=lambda s: (_torder.get(s.term or 0, 3), s.seq or 0, s.code or ""))
        if not subs:
            continue
        blocks.append({"level": lv, "rooms": rooms, "subs": subs})
    return templates.TemplateResponse("academic_assign_teachers.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "teachers": teachers, "teacher": teacher, "pid": tid, "blocks": blocks,
        "cur": cur, "class_label": _class_label, "saved": saved, "term_label": term_label,
    })


@router.post("/academic/assign-teachers/save")
async def assign_teachers_save(request: Request, db: Session = Depends(get_db)):
    if _scope(request, db).is_teacher:
        return _deny()
    form = await request.form()
    y = _to_int(form.get("year"), 0) or _acad_year(db)
    tid = _to_int(form.get("pid"), 0)
    if not tid:
        return RedirectResponse(f"/academic/assign-teachers?year={y}", status_code=303)
    classes = db.query(AcadClass).filter_by(year=y).all()
    cls_level = {c.id: c.level for c in classes}
    subs_by_level = {}
    for s in db.query(AcadSubject).filter_by(year=y).all():
        subs_by_level.setdefault(s.level, []).append(s.id)
    existing = {(t.class_id, t.subject_id): t for t in
                (db.query(AcadTeaching).filter(AcadTeaching.class_id.in_(list(cls_level))).all()
                 if cls_level else [])}
    for cid, lv in cls_level.items():
        for sid in subs_by_level.get(lv, []):
            ticked = form.get(f"cell_{cid}_{sid}") is not None
            row = existing.get((cid, sid))
            if ticked:
                if row:
                    row.teacher_id = tid          # ตั้ง/ย้ายมาเป็นครูคนนี้
                else:
                    db.add(AcadTeaching(class_id=cid, subject_id=sid, teacher_id=tid))
            elif row and row.teacher_id == tid:
                db.delete(row)                    # เอาครูคนนี้ออก (ไม่แตะครูคนอื่น)
    db.commit()
    return RedirectResponse(f"/academic/assign-teachers?year={y}&pid={tid}&saved=1", status_code=303)


# ---------------- รายวิชา ----------------
@router.get("/academic/subjects", response_class=HTMLResponse)
def subjects_page(request: Request, db: Session = Depends(get_db),
                  year: int | None = None, level: str = "", msg: str = ""):
    y = year or _acad_year(db)
    sc = _scope(request, db)
    q = db.query(AcadSubject).filter_by(year=y)
    if level:
        q = q.filter_by(level=level)
    rows = sorted(q.all(), key=lambda s: (level_rank(s.level), s.seq or 0, s.code or ""))
    if sc.is_teacher:
        rows = [s for s in rows if s.id in sc.subject_ids]
    # กิจกรรมพัฒนาผู้เรียน (การ์ดที่ 2) - แสดงเมื่อเลือกชั้นแล้วเท่านั้น
    activities = activities_for(y, level, db) if (level and not sc.is_teacher) else []
    teachers = (db.query(Person).filter_by(active=True).order_by(Person.name).all()
                if not sc.is_teacher else [])
    subj_teacher = _subject_teacher_names(db, rows) if not sc.is_teacher else {}
    # ชั้นอื่น (ปีเดียวกัน) ที่มีรายวิชาแล้ว - ใช้เป็นต้นทางปุ่มคัดลอก
    src_levels = []
    if level and not sc.is_teacher:
        src_levels = sorted({s.level for s in db.query(AcadSubject).filter_by(year=y).all()
                             if s.level and s.level != level}, key=level_rank)
    return templates.TemplateResponse("academic_subjects.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "rows": rows, "level": level, "levels": SCHOOL_LEVELS, "kinds": SUBJECT_KINDS,
        "term_label": term_label, "is_secondary": is_secondary, "activities": activities,
        "is_teacher": sc.is_teacher, "teachers": teachers, "subj_teacher": subj_teacher,
        "src_levels": src_levels, "msg": msg,
    })


@router.post("/academic/subjects/add")
def subject_add(request: Request, db: Session = Depends(get_db), year: str = Form(""), level: str = Form(""),
                code: str = Form(""), name: str = Form(""), learn_group: str = Form(""),
                kind: str = Form("พื้นฐาน"), hours: str = Form(""), credit: str = Form(""),
                term: str = Form("0"), mid_max: str = Form("70"), final_max: str = Form("30"),
                teacher_name: str = Form("")):
    if _scope(request, db).is_teacher:
        return _deny()
    y = _to_int(year, 0) or _acad_year(db)
    nm = (name or "").strip()
    if nm:
        n = db.query(AcadSubject).filter_by(year=y, level=(level or "").strip()).count()
        mm, fm = max(0, _to_int(mid_max, 70)), max(0, _to_int(final_max, 30))
        if (mm + fm) <= 0:            # กันสัดส่วน 0:0 (เกรดจะคิดจากค่าปริยายเงียบ ๆ)
            mm, fm = 70, 30
        subj = AcadSubject(year=y, level=(level or "").strip(), code=(code or "").strip(),
                           name=nm, learn_group=(learn_group or "").strip(),
                           kind=(kind or "พื้นฐาน").strip(), hours=_to_int(hours, 0),
                           credit=_to_float(credit, 0.0), term=_to_int(term, 0), seq=n + 1,
                           mid_max=mm, final_max=fm)
        db.add(subj)
        db.flush()
        tid = _resolve_teacher(db, teacher_name)   # ตั้งครูให้ทุกห้องของชั้นนี้ (เชื่อมกับห้องเรียน)
        if tid:
            _assign_subject_teacher(db, subj, tid)
        db.commit()
    return RedirectResponse(f"/academic/subjects?year={y}&level={level}", status_code=303)


@router.post("/academic/subjects/copy")
def subjects_copy(request: Request, db: Session = Depends(get_db),
                  year: str = Form(""), level: str = Form(""), src_level: str = Form("")):
    """คัดลอกรายวิชาจากชั้นอื่น (ปีเดียวกัน) มาที่ชั้นนี้ - ข้ามรหัสที่มีอยู่แล้ว กันซ้ำ"""
    if _scope(request, db).is_teacher:
        return _deny()
    y = _to_int(year, 0) or _acad_year(db)
    dst = (level or "").strip(); src = (src_level or "").strip()
    if dst and src and dst != src:
        have = {(s.code or "").strip() for s in
                db.query(AcadSubject).filter_by(year=y, level=dst).all() if (s.code or "").strip()}
        n = db.query(AcadSubject).filter_by(year=y, level=dst).count()
        added = 0
        for s in sorted(db.query(AcadSubject).filter_by(year=y, level=src).all(),
                        key=lambda x: (x.seq or 0, x.code or "")):
            code = (s.code or "").strip()
            if code and code in have:          # มีรหัสนี้แล้วในชั้นปลายทาง = ข้าม
                continue
            n += 1; added += 1
            db.add(AcadSubject(year=y, level=dst, code=code, name=s.name,
                               learn_group=s.learn_group, kind=s.kind, hours=s.hours,
                               credit=s.credit, term=s.term, seq=n,
                               mid_max=s.mid_max, final_max=s.final_max))
        db.commit()
        return RedirectResponse(
            f"/academic/subjects?year={y}&level={dst}&msg=คัดลอก {added} รายวิชาจาก {src} มาที่ {dst} แล้ว",
            status_code=303)
    return RedirectResponse(f"/academic/subjects?year={y}&level={dst}", status_code=303)


@router.post("/academic/subjects/{sid}/update")
def subject_update(sid: int, request: Request, db: Session = Depends(get_db), code: str = Form(""),
                   name: str = Form(""), learn_group: str = Form(""), kind: str = Form(""),
                   hours: str = Form(""), credit: str = Form(""), term: str = Form("0"),
                   mid_max: str = Form("70"), final_max: str = Form("30"),
                   teacher_name: str = Form(""), flt_level: str = Form("")):
    if _scope(request, db).is_teacher:
        return _deny()
    s = db.get(AcadSubject, sid)
    if s:
        s.code = (code or "").strip()
        s.name = (name or "").strip() or s.name
        s.learn_group = (learn_group or "").strip()
        s.kind = (kind or "").strip() or s.kind
        s.hours = _to_int(hours, 0)
        s.credit = _to_float(credit, 0.0)
        s.term = _to_int(term, 0)
        # กันสัดส่วน 0:0 (จะทำให้เกรดคิดจากค่าปริยายเงียบ ๆ จนครูงงว่าทำไมไม่ตรง)
        mm, fm = max(0, _to_int(mid_max, 70)), max(0, _to_int(final_max, 30))
        s.mid_max, s.final_max = (mm, fm) if (mm + fm) > 0 else (70, 30)
        # ครูผู้สอน: กรอกชื่อ = ตั้งให้ทุกห้องของชั้น · เว้นว่าง = ไม่แตะ (ล้างครูทำที่หน้าห้องเรียน)
        tid = _resolve_teacher(db, teacher_name)
        if tid:
            _assign_subject_teacher(db, s, tid)
        db.commit()
    # กลับหน้าเดิม: คงชั้นที่กรองอยู่ + เลื่อนไปแถวที่เพิ่งบันทึก (ไม่เด้งขึ้นบนสุด)
    lv = (flt_level or "").strip()
    return RedirectResponse(f"/academic/subjects?year={s.year if s else ''}&level={lv}#sub-{sid}",
                            status_code=303)


@router.post("/academic/subjects/{sid}/delete")
def subject_delete(sid: int, request: Request, db: Session = Depends(get_db),
                   flt_level: str = Form("")):
    if _scope(request, db).is_teacher:
        return _deny()
    s = db.get(AcadSubject, sid)
    y = s.year if s else ""
    if s:
        db.delete(s); db.commit()
    return RedirectResponse(f"/academic/subjects?year={y}&level={(flt_level or '').strip()}",
                            status_code=303)


@router.post("/academic/subjects/preset")
def subjects_preset(request: Request, db: Session = Depends(get_db), year: str = Form(""), level: str = Form("")):
    """สร้างรายวิชาพื้นฐาน 8 กลุ่มสาระของชั้นนี้ในคลิกเดียว (ข้ามวิชาที่มีรหัสซ้ำแล้ว)"""
    if _scope(request, db).is_teacher:
        return _deny()
    y = _to_int(year, 0) or _acad_year(db)
    lv = (level or "").strip()
    have = {(s.code or "").strip() for s in db.query(AcadSubject).filter_by(year=y, level=lv).all()}
    n = db.query(AcadSubject).filter_by(year=y, level=lv).count()
    terms = term_choices(lv)
    preset = subject_preset(lv)
    if not preset:
        # อนุบาล/ชั้นนอกระบบ: ไม่มีรหัสวิชามาตรฐาน -> บอกครูว่าทำไมไม่มีอะไรเกิดขึ้น
        return RedirectResponse(f"/academic/subjects?year={y}&level={lv}&preset=none", status_code=303)
    added = 0
    for p in preset:
        if p["code"] in have:
            continue
        n += 1
        added += 1
        # มัธยมตัดสินรายภาค -> สร้างวิชาละ 2 ภาค · ประถมรายปี -> ภาคเดียว (term=0)
        for t in terms:
            db.add(AcadSubject(year=y, level=lv, code=p["code"], name=p["name"],
                               learn_group=p["learn_group"], kind=p["kind"],
                               hours=p["hours"] // len(terms), term=t, seq=n))
    db.commit()
    return RedirectResponse(f"/academic/subjects?year={y}&level={lv}&preset={added}", status_code=303)


# ---------------- กิจกรรมพัฒนาผู้เรียน (ตั้งค่า) ----------------
@router.post("/academic/activities/save")
async def activities_save(request: Request, db: Session = Depends(get_db),
                          year: str = Form(""), level: str = Form("")):
    """บันทึกทั้งชุด: แก้/ลบแถวเดิม (ปุ่มลบส่ง del_<id>) + เพิ่มแถวใหม่จากช่องท้าย"""
    if _scope(request, db).is_teacher:
        return _deny()
    form = await request.form()
    y = _to_int(year, 0) or _acad_year(db)
    lv = (level or "").strip()
    for a in db.query(AcadActivity).filter_by(year=y, level=lv).all():
        if form.get(f"del_{a.id}"):
            db.delete(a)
            continue
        a.code = (form.get(f"code_{a.id}", "") or "").strip()
        a.name = (form.get(f"name_{a.id}", "") or "").strip() or a.name
        a.hours = _to_int(form.get(f"hours_{a.id}", ""), None)
    nm = (form.get("new_name", "") or "").strip()
    if nm:
        n = db.query(AcadActivity).filter_by(year=y, level=lv).count()
        db.add(AcadActivity(year=y, level=lv, name=nm,
                            code=(form.get("new_code", "") or "").strip(),
                            hours=_to_int(form.get("new_hours", ""), None), seq=n + 1))
    db.commit()
    return RedirectResponse(f"/academic/subjects?year={y}&level={lv}&asaved=1", status_code=303)


@router.post("/academic/activities/preset")
def activities_preset(request: Request, db: Session = Depends(get_db), year: str = Form(""), level: str = Form("")):
    """สร้างกิจกรรมมาตรฐาน 4 อย่างในคลิกเดียว (ข้ามชื่อที่มีอยู่แล้ว)"""
    if _scope(request, db).is_teacher:
        return _deny()
    y = _to_int(year, 0) or _acad_year(db)
    lv = (level or "").strip()
    have = {(a.name or "").strip() for a in db.query(AcadActivity).filter_by(year=y, level=lv).all()}
    n = db.query(AcadActivity).filter_by(year=y, level=lv).count()
    added = 0
    for p in activity_preset(lv):
        if p["name"] in have:
            continue
        n += 1; added += 1
        db.add(AcadActivity(year=y, level=lv, code=p["code"], name=p["name"],
                            hours=p["hours"], seq=n))
    db.commit()
    return RedirectResponse(f"/academic/subjects?year={y}&level={lv}&apreset={added}", status_code=303)


# ---------------- กรอกผลการเรียน ----------------
def _keep_max(subj, assignments) -> float:
    """คะแนนเก็บเต็มที่ใช้จริง: ถ้ามีชิ้นงาน = ผลรวมคะแนนเต็มทุกชิ้น, ไม่งั้นใช้ mid_max ของวิชา"""
    if assignments:
        return round(sum((a.max_score or 0) for a in assignments), 2)
    return float(subj.mid_max if (subj.mid_max or 0) > 0 else 70)


def _recompute_score(row, subj, keep_max):
    """คำนวณคะแนนรวม + เกรด จาก score_mid/score_final ที่มีอยู่ในแถว (เกรดที่แก้มือคงไว้)"""
    fmax = subj.final_max if (subj.final_max or 0) > 0 else 30
    mid, fin = row.score_mid, row.score_final
    total = None
    if mid is not None or fin is not None:
        total = (mid or 0) + (fin or 0)
    row.score = total
    return total, (keep_max + fmax)


def _set_grade(row, manual: str, pct):
    """เกรดของแถวคะแนน: ครูเลือกเอง = ใช้ค่านั้น (ติดธง) · ไม่เลือก = คิดจากร้อยละทุกครั้ง"""
    manual = (manual or "").strip()
    row.grade_manual = bool(manual)
    row.grade = manual or grade_of(pct)


def _term_denoms(db, subj) -> dict:
    """คะแนนเต็มจริงของแต่ละภาค (ประถม) = เก็บเต็ม (ชิ้นงาน+กลางภาค หรือ mid_max) + ปลายภาค"""
    fmaxv = subj.final_max if (subj.final_max or 0) > 0 else 30
    out = {}
    for tno in (1, 2):
        km = _keep_max(subj, db.query(AcadAssignment)
                       .filter_by(subject_id=subj.id, term=tno).all())
        out[tno] = (km + fmaxv) or 100
    return out


def _annual_result(r1, r2, denoms):
    """เกรดรายปีประถมจากแถวภาค 1/2 -> (ร้อยละเฉลี่ย, เกรด) หรือ None ถ้ายังคิดไม่ได้
    - ภาคใดเป็น มส / ร (ครูเลือกเอง) -> ผลรายปีเป็นค่านั้น (มส มาก่อน ร) ไม่เอาคะแนนมาเฉลี่ยทับ
    - ครบ 2 ภาค -> เฉลี่ย "ร้อยละ" ของ 2 ภาค แล้วตัดเกรด (ไม่ปัดร้อยละก่อนเฉลี่ย)
    - ต้องมีผลครบทั้ง 2 ภาคก่อนเสมอ (ภาค 1 ได้ ร แต่ยังไม่มีภาค 2 = ยังสรุปรายปีไม่ได้)"""
    def has(r):
        return r is not None and (r.score is not None
                                  or (getattr(r, "grade_manual", False) and (r.grade or "").strip()))
    if not (has(r1) and has(r2)):
        return None
    specials = [(r.grade or "").strip() for r in (r1, r2)
                if r is not None and getattr(r, "grade_manual", False)]
    for g in ("มส", "ร"):
        if g in specials:
            return None, g
    def pct(r, tno):
        return (r.score * 100.0 / denoms[tno]) if (r is not None and r.score is not None) else None
    p1, p2 = pct(r1, 1), pct(r2, 2)
    if p1 is None or p2 is None:
        return None
    avg = round((p1 + p2) / 2.0, 2)
    return avg, grade_of(avg)


def _recalc_annual(db, subj):
    """ประถม: คิดเกรดรายปี (term=0 ที่ ปพ.5/ปพ.6 อ่าน) ใหม่ทั้งวิชา จากภาค 1/2"""
    denoms = _term_denoms(db, subj)
    by_stu = {}
    for x in (db.query(AcadScore).filter(AcadScore.subject_id == subj.id,
                                         AcadScore.term.in_([1, 2])).all()):
        by_stu.setdefault(x.acad_student_id, {})[x.term] = x
    ann = {x.acad_student_id: x for x in
           db.query(AcadScore).filter_by(subject_id=subj.id, term=0).all()}
    for aid_s, terms in by_stu.items():
        res = _annual_result(terms.get(1), terms.get(2), denoms)
        row = ann.get(aid_s)
        if res is not None:
            if not row:
                row = AcadScore(acad_student_id=aid_s, subject_id=subj.id, term=0)
                db.add(row); ann[aid_s] = row
            row.score, row.grade = res               # score เก็บเป็นร้อยละ (0-100)
            row.grade_manual = False
        elif row:                                    # ยังไม่ครบ 2 ภาค -> ล้างเกรดรายปีกันค้าง
            row.score = None; row.grade = ""
    db.commit()


def _recalc_term(db, subj, t):
    """คิดคะแนนเก็บ/รวม/เกรดของภาค t ใหม่ทั้งวิชา หลังแก้ชิ้นงาน (เพิ่ม/ลบ/เปลี่ยนคะแนนเต็ม)
    คนที่มีคะแนนรายชิ้น -> คะแนนเก็บ = ผลรวมชิ้นงานที่ยังอยู่ · ไม่มีรายชิ้นเลย (ข้อมูลโหมดเดิม
    ที่กรอกคะแนนเก็บเป็นก้อน) -> คงคะแนนเก็บเดิมไว้ · เกรดที่ครูเลือกเองคงไว้"""
    assignments = db.query(AcadAssignment).filter_by(subject_id=subj.id, term=t).all()
    keep_max = _keep_max(subj, assignments)
    aids = [a.id for a in assignments]
    sums = {}
    if aids:
        for r in (db.query(AcadAssignmentScore)
                  .filter(AcadAssignmentScore.assignment_id.in_(aids)).all()):
            if r.score is not None:
                sums[r.acad_student_id] = sums.get(r.acad_student_id, 0.0) + r.score
    for row in db.query(AcadScore).filter_by(subject_id=subj.id, term=t).all():
        if row.acad_student_id in sums:
            row.score_mid = round(sums[row.acad_student_id], 2)
        total, denom = _recompute_score(row, subj, keep_max)
        if not row.grade_manual:
            row.grade = grade_of(None if total is None else (total * 100.0 / denom if denom else None))
    db.commit()


@router.get("/academic/grades", response_class=HTMLResponse)
def grades_page(request: Request, db: Session = Depends(get_db), cid: int | None = None,
                sid: int | None = None, term: int | None = None, year: int | None = None):
    y = year or _acad_year(db)
    sc = _scope(request, db)
    classes = _sorted_classes(db.query(AcadClass).filter_by(year=y).all())
    if sc.is_teacher:
        classes = [c for c in classes if c.id in sc.teach_class_ids]
    c = db.get(AcadClass, cid) if cid else None
    if c and sc.is_teacher and c.id not in sc.teach_class_ids:
        return _deny()
    subjects, students, scores, subj = [], [], {}, None
    assignments, pieces, midterm, item_scores, keep_max = [], [], None, {}, 0
    sec, sel_term, annual = False, (term if term in (1, 2) else 1), {}
    if c:
        subjects = (db.query(AcadSubject).filter_by(year=c.year, level=c.level)
                    .order_by(AcadSubject.seq, AcadSubject.code).all())
        if sc.is_teacher:
            subjects = [x for x in subjects if (c.id, x.id) in sc.teach_pairs]
        subjects = [x for x in subjects if (x.term or 0) in (0, sel_term)]   # เฉพาะวิชาภาคนี้ + ทั้งปี
        subj = db.get(AcadSubject, sid) if sid else None
        # กันวิชาที่ค้างมาจากห้องก่อนหน้า (คนละระดับชั้น) -> ไม่แสดงวิชาที่ไม่ใช่ของห้องนี้
        if subj and subj.id not in {x.id for x in subjects}:
            subj = None
        if subj:
            # มัธยม: ตัดเกรดต่อเทอม (subject.term = 1/2) · ประถม: กรอก 2 เทอม เฉลี่ยเป็นเกรดรายปี
            sec = is_secondary(subj.level)
            sel_term = term if term in (1, 2) else 1
            t = (subj.term if subj.term in (1, 2) else 1) if sec else sel_term
            students = sorted(c.students, key=lambda s: (s.seq or 999, s.name))
            scores = {s.acad_student_id: s for s in
                      db.query(AcadScore).filter_by(subject_id=subj.id, term=t).all()}
            # ชิ้นงานเก็บคะแนน (ชิ้นงาน + สอบกลางภาค) ของวิชานี้
            assignments = (db.query(AcadAssignment)
                           .filter_by(subject_id=subj.id, term=t)
                           .order_by(AcadAssignment.seq, AcadAssignment.id).all())
            # สอบกลางภาคต้องมีเสมอ (สร้างอัตโนมัติถ้ายังไม่มี) - ไม่ต้องให้ครูติ๊กเพิ่มเอง
            midterm = next((a for a in assignments if a.is_midterm), None)
            if midterm is None:
                midterm = AcadAssignment(subject_id=subj.id, term=t, name="สอบกลางภาค",
                                         max_score=30, is_midterm=True, seq=999)
                db.add(midterm); db.commit()
                assignments.append(midterm)
            # ชิ้นงาน (ไม่ใช่สอบกลางภาค) เรียงตาม seq · คอลัมน์คะแนน = ชิ้นงาน + สอบกลางภาค
            pieces = [a for a in assignments if not a.is_midterm]
            assignments = pieces + [midterm]
            keep_max = round(sum((a.max_score or 0) for a in assignments), 2)
            aids = [a.id for a in assignments]
            for r in (db.query(AcadAssignmentScore)
                      .filter(AcadAssignmentScore.assignment_id.in_(aids)).all()):
                item_scores[(r.acad_student_id, r.assignment_id)] = r.score
            # ประถม: โหลดคะแนนทั้ง 2 ภาค เพื่อโชว์เฉลี่ยร้อยละ + เกรดรายปี (สด)
            # ใช้ _annual_result ตัวเดียวกับตอนบันทึก -> ตัวเลขบนจอตรงกับที่ออกเอกสารเสมอ
            if not sec:
                dnm = _term_denoms(db, subj)
                both = {(x.acad_student_id, x.term): x for x in
                        db.query(AcadScore).filter(AcadScore.subject_id == subj.id,
                                                   AcadScore.term.in_([1, 2])).all()}
                for s in students:
                    def pc(tno):
                        r = both.get((s.id, tno))
                        return (r.score * 100.0 / dnm[tno]) if (r and r.score is not None) else None
                    res = _annual_result(both.get((s.id, 1)), both.get((s.id, 2)), dnm)
                    annual[s.id] = {"t1": pc(1), "t2": pc(2),
                                    "avg": res[0] if res else None,
                                    "grade": res[1] if res else ""}
    return templates.TemplateResponse("academic_grades.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "classes": classes, "c": c, "subjects": subjects, "subj": subj,
        "students": students, "scores": scores, "class_label": _class_label,
        "term_label": term_label, "grades": GRADE_CHOICES, "is_sec": sec,
        "sel_term": sel_term, "annual": annual,
        "assignments": assignments, "pieces": pieces, "midterm": midterm,
        "item_scores": item_scores, "keep_max": keep_max,
    })


@router.post("/academic/assignments/save")
async def assignments_save(request: Request, db: Session = Depends(get_db),
                           cid: str = Form(""), sid: str = Form(""), mode: str = Form("")):
    """จัดการชิ้นงานเก็บคะแนนของรายวิชา · ชิ้นงานส่งเป็น array (aid/aname/amax)
    สอบกลางภาคมีเสมอ (mid_max) แก้ได้แต่ลบไม่ได้ · ชิ้นงานที่ไม่ถูกส่งมา = ถูกลบ"""
    if not _scope(request, db).can_teach(_to_int(cid, 0), _to_int(sid, 0)):
        return _deny()
    form = await request.form()
    subj = db.get(AcadSubject, _to_int(sid, 0))
    if not subj:
        return RedirectResponse("/academic/grades", status_code=303)
    sec = is_secondary(subj.level)
    sel_term = _to_int(form.get("term", ""), 0)
    sel_term = sel_term if sel_term in (1, 2) else 1
    t = (subj.term if subj.term in (1, 2) else 1) if sec else sel_term
    existing = {a.id: a for a in db.query(AcadAssignment).filter_by(subject_id=subj.id, term=t).all()}

    # ----- สอบกลางภาค: มีเสมอ (สร้างถ้ายังไม่มี) แก้คะแนนเต็มได้ -----
    midterm = next((a for a in existing.values() if a.is_midterm), None)
    if midterm is None:
        midterm = AcadAssignment(subject_id=subj.id, term=t, name="สอบกลางภาค",
                                 is_midterm=True, seq=999)
        db.add(midterm)
    midterm.name = "สอบกลางภาค"
    midterm.max_score = max(0.0, _to_float(form.get("mid_max", ""), 30.0) or 0.0)

    # ----- ชิ้นงาน (array คู่ขนาน) -----
    aids = form.getlist("aid")
    anames = form.getlist("aname")
    amaxs = form.getlist("amax")
    kept = set()
    for i, raw_id in enumerate(aids):
        name = (anames[i] if i < len(anames) else "").strip()
        mx = max(0.0, _to_float(amaxs[i] if i < len(amaxs) else "", 10.0) or 0.0)
        aid = _to_int(raw_id, 0)
        a = existing.get(aid) if aid else None
        if a and a.is_midterm:                        # กันแก้สอบกลางภาคผ่านช่องชิ้นงาน
            continue
        if not name:                                  # แถวว่าง = ข้าม (ถือว่าลบถ้าเป็นของเดิม)
            continue
        if a:
            a.name, a.max_score, a.seq = name, mx, i
            kept.add(a.id)
        else:
            db.add(AcadAssignment(subject_id=subj.id, term=t, name=name,
                                  max_score=mx, is_midterm=False, seq=i))
    # ลบชิ้นงานเดิมที่ไม่ได้ส่งกลับมา (ไม่แตะสอบกลางภาค)
    for a in existing.values():
        if (not a.is_midterm) and a.id not in kept:
            db.delete(a)
    db.commit()
    # คะแนนเต็ม/จำนวนชิ้นงานเปลี่ยน -> คะแนนเก็บ รวม เกรด (และเกรดรายปีประถม) ต้องคิดใหม่
    # ไม่งั้นค่าที่บันทึกไว้ค้างตามชิ้นงานชุดเก่าจนกว่าครูจะกดบันทึกคะแนนอีกรอบ
    _recalc_term(db, subj, t)
    if not sec:
        _recalc_annual(db, subj)
    tq = f"&term={sel_term}" if not sec else ""
    return RedirectResponse(f"/academic/grades?cid={cid}&sid={sid}{tq}&saved=1", status_code=303)


@router.post("/academic/grades/save")
async def grades_save(request: Request, db: Session = Depends(get_db),
                      cid: str = Form(""), sid: str = Form(""), mode: str = Form("")):
    """บันทึกคะแนนทั้งห้องในครั้งเดียว · เกรดคำนวณจากคะแนนรวม (กรอกเกรดเองทับได้)
    ถ้าวิชานี้มีชิ้นงาน คะแนนเก็บ = ผลรวมคะแนนรายชิ้น (กรอกช่องชิ้นงาน ไม่กรอกช่องเก็บรวม)"""
    if not _scope(request, db).can_teach(_to_int(cid, 0), _to_int(sid, 0)):
        return _deny()
    form = await request.form()
    subj = db.get(AcadSubject, _to_int(sid, 0))
    if not subj:
        return RedirectResponse("/academic/grades", status_code=303)
    sec = is_secondary(subj.level)
    sel_term = _to_int(form.get("term", ""), 0)
    sel_term = sel_term if sel_term in (1, 2) else 1
    t = (subj.term if subj.term in (1, 2) else 1) if sec else sel_term
    fmax = subj.final_max if (subj.final_max or 0) > 0 else 30
    assignments = (db.query(AcadAssignment).filter_by(subject_id=subj.id, term=t)
                   .order_by(AcadAssignment.seq, AcadAssignment.id).all())
    keep_max = _keep_max(subj, assignments)
    amax = {a.id: (a.max_score or 0) for a in assignments}
    cur = {s.acad_student_id: s for s in
           db.query(AcadScore).filter_by(subject_id=subj.id, term=t).all()}
    klass = db.get(AcadClass, _to_int(cid, 0))
    sids = ([s.id for s in klass.students] if klass else
            [_to_int(k[4:], 0) for k in form.keys() if k.startswith("fin_")])

    if assignments:
        # โหลด/อัปเดตคะแนนรายชิ้น แล้วรวมเป็นคะแนนเก็บ
        aids = list(amax.keys())
        item_rows = {(r.acad_student_id, r.assignment_id): r for r in
                     db.query(AcadAssignmentScore)
                     .filter(AcadAssignmentScore.assignment_id.in_(aids)).all()}
        for aid_s in sids:
            keep_sum, has_item = 0.0, False
            for a_id in aids:
                raw = form.get(f"item_{aid_s}_{a_id}", None)
                if raw is None:
                    continue
                v = _to_float(raw, None)
                if v is not None:
                    v = max(0.0, min(v, float(amax[a_id])))    # กันเกินเต็มของชิ้น
                    keep_sum += v
                    has_item = True
                r = item_rows.get((aid_s, a_id))
                if r is None:
                    r = AcadAssignmentScore(acad_student_id=aid_s, assignment_id=a_id)
                    db.add(r)
                r.score = v
            fin = _to_float(form.get(f"fin_{aid_s}", ""), None)
            if fin is not None:
                fin = max(0.0, min(fin, float(fmax)))
            manual = (form.get(f"grade_{aid_s}", "") or "").strip()
            mid = round(keep_sum, 2) if has_item else None
            row = cur.get(aid_s)
            if not row:
                row = AcadScore(acad_student_id=aid_s, subject_id=subj.id, term=t)
                db.add(row)
            row.score_mid, row.score_final = mid, fin
            total, denom = _recompute_score(row, subj, keep_max)
            pct = None if total is None else (total * 100.0 / denom if denom else None)
            _set_grade(row, manual, pct)
    else:
        # โหมดเดิม: กรอกคะแนนเก็บรวมเป็นก้อนเดียว
        mmax = subj.mid_max if (subj.mid_max or 0) > 0 else 70
        for aid_s in sids:
            if form.get(f"mid_{aid_s}", None) is None and form.get(f"fin_{aid_s}", None) is None:
                continue
            mid = _to_float(form.get(f"mid_{aid_s}", ""), None)
            fin = _to_float(form.get(f"fin_{aid_s}", ""), None)
            if mid is not None:
                mid = max(0.0, min(mid, float(mmax)))
            if fin is not None:
                fin = max(0.0, min(fin, float(fmax)))
            manual = (form.get(f"grade_{aid_s}", "") or "").strip()
            total = None
            if mid is not None or fin is not None:
                total = (mid or 0) + (fin or 0)
            row = cur.get(aid_s)
            if not row:
                row = AcadScore(acad_student_id=aid_s, subject_id=subj.id, term=t)
                db.add(row)
            row.score_mid, row.score_final, row.score = mid, fin, total
            pct = None if total is None else (total * 100.0 / (mmax + fmax))
            _set_grade(row, manual, pct)
    db.commit()

    # ประถม: คิดเกรด "รายปี" = เฉลี่ย "ร้อยละ" ของ 2 ภาค -> เก็บที่ term=0 (ที่ ปพ.5/ปพ.6 อ่าน)
    if not sec and subj:
        _recalc_annual(db, subj)
    tq = f"&term={sel_term}" if not sec else ""
    return RedirectResponse(f"/academic/grades?cid={cid}&sid={sid}{tq}&saved=1", status_code=303)


# ---------------- ประเมินตัวชี้วัดรายวิชา (หลักสูตรแกนกลาง 2551) ----------------
@router.get("/academic/indicators", response_class=HTMLResponse)
def indicators_page(request: Request, db: Session = Depends(get_db),
                    cid: int | None = None, sid: int | None = None, year: int | None = None):
    y = year or _acad_year(db)
    sc = _scope(request, db)
    classes = _sorted_classes(db.query(AcadClass).filter_by(year=y).all())
    if sc.is_teacher:
        classes = [x for x in classes if x.id in sc.teach_class_ids]
    c = db.get(AcadClass, cid) if cid else None
    if c and sc.is_teacher and c.id not in sc.teach_class_ids:
        return _deny()
    subjects, students, subj, inds, all_inds, picked, results = [], [], None, [], [], set(), {}
    if c:
        subjects = (db.query(AcadSubject).filter_by(year=c.year, level=c.level)
                    .order_by(AcadSubject.seq, AcadSubject.code).all())
        if sc.is_teacher:
            subjects = [x for x in subjects if (c.id, x.id) in sc.teach_pairs]
        subj = db.get(AcadSubject, sid) if sid else None
        if subj and subj.id not in {x.id for x in subjects}:
            subj = None
        if subj:
            students = sorted(c.students, key=lambda s: (s.seq or 999, s.name))
            all_inds = indicators_for(subj.learn_group, subj.level)   # ทั้งหมด (สำหรับกล่องเลือก)
            inds = selected_indicators(subj)                          # เฉพาะที่ครูเลือกใช้ (กรอกคะแนน)
            picked = {it["code"] for it in inds}
            if inds and students:
                sids = [s.id for s in students]
                for r in (db.query(AcadIndicatorResult)
                          .filter(AcadIndicatorResult.subject_id == subj.id,
                                  AcadIndicatorResult.acad_student_id.in_(sids)).all()):
                    results[(r.acad_student_id, r.code)] = (
                        r.score if r.score is not None else (3 if r.passed else None))
    return templates.TemplateResponse("academic_indicators.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "classes": classes, "c": c, "subjects": subjects, "subj": subj,
        "students": students, "class_label": _class_label, "term_label": term_label,
        "indicators": inds, "all_indicators": all_inds, "picked": picked, "results": results,
    })


@router.post("/academic/indicators/pick")
async def indicators_pick(request: Request, db: Session = Depends(get_db),
                          cid: str = Form(""), sid: str = Form(""), mode: str = Form("")):
    """บันทึกรายการตัวชี้วัดที่ครูเลือกใช้ (checkbox 'pick' = code) · เก็บ CSV คั่นด้วย |"""
    if not _scope(request, db).can_teach(_to_int(cid, 0), _to_int(sid, 0)):
        return _deny()
    form = await request.form()
    subj = db.get(AcadSubject, _to_int(sid, 0))
    if not subj:
        return RedirectResponse("/academic/indicators", status_code=303)
    valid = {it["code"] for it in indicators_for(subj.learn_group, subj.level)}
    chosen = [code for code in form.getlist("pick") if code in valid]
    subj.indicator_codes = "|".join(chosen)
    db.commit()
    return RedirectResponse(f"/academic/indicators?cid={cid}&sid={sid}&saved=1", status_code=303)


@router.post("/academic/indicators/save")
async def indicators_save(request: Request, db: Session = Depends(get_db),
                          cid: str = Form(""), sid: str = Form(""), mode: str = Form("")):
    """บันทึกผลประเมินตัวชี้วัดทั้งห้อง · คะแนน 0-3 ต่อข้อ ช่อง 'sc_<sid>_<idx>' · ผ่าน = score>=1"""
    if not _scope(request, db).can_teach(_to_int(cid, 0), _to_int(sid, 0)):
        return _deny()
    form = await request.form()
    subj = db.get(AcadSubject, _to_int(sid, 0))
    c = db.get(AcadClass, _to_int(cid, 0))
    if not subj or not c:
        return RedirectResponse("/academic/indicators", status_code=303)
    inds = selected_indicators(subj)          # กรอก/บันทึกเฉพาะตัวชี้วัดที่เลือกใช้
    codes = [it["code"] for it in inds]
    sids = [s.id for s in c.students]
    cur = {}
    if sids:
        for r in (db.query(AcadIndicatorResult)
                  .filter(AcadIndicatorResult.subject_id == subj.id,
                          AcadIndicatorResult.acad_student_id.in_(sids)).all()):
            cur[(r.acad_student_id, r.code)] = r
    for s in c.students:
        for i, code in enumerate(codes):
            raw = form.get(f"sc_{s.id}_{i}", "")
            sc = _to_int(raw, None)
            if sc is not None:
                sc = max(0, min(3, sc))
            row = cur.get((s.id, code))
            if not row:
                row = AcadIndicatorResult(acad_student_id=s.id, subject_id=subj.id, code=code)
                db.add(row)
            row.score = sc
            row.passed = (sc is not None and sc >= 1)
    db.commit()
    return RedirectResponse(f"/academic/indicators?cid={cid}&sid={sid}&saved=1", status_code=303)


def _is_kinder(level) -> bool:
    """ชั้นนี้เป็นระดับปฐมวัยไหม (อนุบาลใช้สมุดพกอนุบาล ไม่มี ปพ.5/ปพ.6)"""
    from app.services.kinder import is_kinder
    return is_kinder(level)


# ---------------- สมุดพกอนุบาล (ระดับปฐมวัย) ----------------
def _kinder_notes(db, aid: int):
    """แถว KinderNote ของเด็กคนนี้ (สร้างให้ถ้ายังไม่มี)"""
    from app.models import KinderNote
    n = db.query(KinderNote).filter_by(acad_student_id=aid).first()
    if not n:
        n = KinderNote(acad_student_id=aid)
        db.add(n)
        db.flush()
    return n


def _jload(text, default):
    try:
        v = json.loads(text or "")
        return v if isinstance(v, type(default)) else default
    except Exception:
        return default


@router.get("/academic/kinder", response_class=HTMLResponse)
def kinder_page(request: Request, db: Session = Depends(get_db),
                cid: int | None = None, year: int | None = None,
                term: int = 1, domain: str = "phys"):
    """กรอกผลประเมินพัฒนาการปฐมวัย - ตารางรวม นักเรียน x ตัวบ่งชี้ ทีละด้าน/ภาคเรียน"""
    from app.services import kinder as kd
    from app.models import KinderResult
    y = year or _acad_year(db)
    sc = _scope(request, db)
    classes = [x for x in _sorted_classes(db.query(AcadClass).filter_by(year=y).all())
               if kd.is_kinder(x.level)]
    if sc.is_teacher:
        classes = [x for x in classes if x.id in sc.teach_class_ids]
    c = db.get(AcadClass, cid) if cid else (classes[0] if classes else None)
    if c and not kd.is_kinder(c.level):
        c = None
    if c and not sc.can_class(c.id):
        return _deny()
    term = 2 if term == 2 else 1
    if domain not in {k for k, _, _ in kd.DOMAINS}:
        domain = "phys"
    students, items, results, done = [], [], {}, {}
    if c:
        students = sorted(c.students, key=lambda x: (x.seq or 999, x.name))
        items = kd.items_for(c.level, domain)
        sids = [x.id for x in students]
        if sids:
            for r in (db.query(KinderResult)
                      .filter(KinderResult.acad_student_id.in_(sids),
                              KinderResult.term == term).all()):
                results[(r.acad_student_id, r.code)] = r.value
                if r.value:
                    done[r.acad_student_id] = done.get(r.acad_student_id, 0) + 1
    total_items = sum(len(kd.items_for(c.level, k)) for k, _, _ in kd.DOMAINS) if c else 0
    # เวลาเรียนของห้องนี้ (โฮมรูม) - สมุดพกดึงจากตรงนี้ ถ้ายังไม่เช็กชื่อจะขึ้นตารางเปล่า
    att_months = 0
    if c and students:
        att_months = (db.query(AcadAttendance.month)
                      .filter(AcadAttendance.acad_student_id.in_([x.id for x in students]),
                              AcadAttendance.subject_id.is_(None))
                      .distinct().count())
    return templates.TemplateResponse("academic_kinder.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "classes": classes, "c": c, "students": students, "items": items,
        "results": results, "done": done, "total_items": total_items,
        "term": term, "domain": domain, "domains": kd.DOMAINS, "ratings": kd.RATINGS,
        "levels": kd.KINDER_LEVELS, "class_label": _class_label, "att_months": att_months,
        "can_edit": bool(c and sc.can_homeroom(c.id)),
    })


@router.post("/academic/kinder/save")
async def kinder_save(request: Request, db: Session = Depends(get_db)):
    """บันทึกผลทั้งตาราง (ช่อง k_<student_id>_<code> ค่า 1-3 หรือว่าง)"""
    from app.services import kinder as kd
    from app.models import KinderResult
    form = await request.form()
    cid, term = _to_int(form.get("cid"), 0), _to_int(form.get("term"), 1)
    domain = form.get("domain") or "phys"
    c = db.get(AcadClass, cid)
    if not c or not kd.is_kinder(c.level):
        return RedirectResponse("/academic/kinder", status_code=303)
    if not _scope(request, db).can_homeroom(cid):
        return _deny()
    term = 2 if term == 2 else 1
    codes = [kd.code_of(domain, n) for n, _, _ in kd.items_for(c.level, domain)]
    sids = [x.id for x in c.students]
    cur = {}
    if sids and codes:
        for r in (db.query(KinderResult)
                  .filter(KinderResult.acad_student_id.in_(sids),
                          KinderResult.term == term,
                          KinderResult.code.in_(codes)).all()):
            cur[(r.acad_student_id, r.code)] = r
    for s in c.students:
        for code in codes:
            v = _to_int(form.get(f"k_{s.id}_{code}", ""), None)
            v = v if v in (1, 2, 3) else None
            row = cur.get((s.id, code))
            if not row:
                if v is None:
                    continue                      # ไม่ต้องสร้างแถวเปล่า
                row = KinderResult(acad_student_id=s.id, term=term, code=code)
                db.add(row)
            row.value = v
    db.commit()
    return RedirectResponse(
        f"/academic/kinder?cid={cid}&term={term}&domain={domain}&saved=1", status_code=303)


@router.get("/academic/kinder/student/{aid}", response_class=HTMLResponse)
def kinder_student_page(aid: int, request: Request, db: Session = Depends(get_db)):
    """ส่วนบรรยายของเด็ก 1 คน: ความเห็นครู 2 ภาคเรียน · สรุปรายด้าน · ผลงานภาคภูมิใจ"""
    from app.services import kinder as kd
    from app.models import KinderResult
    s = db.get(AcadStudent, aid)
    if not s:
        return RedirectResponse("/academic/kinder", status_code=303)
    if not _scope(request, db).can_class(s.class_id):
        return _deny()
    n = _kinder_notes(db, aid)
    db.commit()
    vals = {}
    for r in db.query(KinderResult).filter_by(acad_student_id=aid).all():
        vals.setdefault(r.code.split(":")[0], []).append(r.value)
    auto = {k: kd.domain_average(vals.get(k, [])) for k, _, _ in kd.DOMAINS}
    return templates.TemplateResponse("academic_kinder_student.html", {
        "request": request, "school": get_school(db), "s": s, "c": s.klass,
        "class_label": _class_label, "domains": kd.DOMAINS, "quality": kd.QUALITY,
        "topics": kd.COMMENT_TOPICS, "auto": auto,
        "comments": _jload(n.comments, {}), "improve": _jload(n.improve, {}),
        "summary": _jload(n.summary, {}), "works": _jload(n.works, []),
        "can_edit": _scope(request, db).can_homeroom(s.class_id),
    })


@router.post("/academic/kinder/student/{aid}")
async def kinder_student_save(aid: int, request: Request, db: Session = Depends(get_db)):
    from app.services import kinder as kd
    s = db.get(AcadStudent, aid)
    if not s:
        return RedirectResponse("/academic/kinder", status_code=303)
    if not _scope(request, db).can_homeroom(s.class_id):
        return _deny()
    form = await request.form()
    n = _kinder_notes(db, aid)
    keys = [k for k, _, _ in kd.DOMAINS]
    n.comments = json.dumps({str(t): {k: (form.get(f"cm_{t}_{k}") or "").strip()
                                      for k in keys} for t in (1, 2)}, ensure_ascii=False)
    n.improve = json.dumps({str(t): (form.get(f"im_{t}") or "").strip() for t in (1, 2)},
                           ensure_ascii=False)
    n.summary = json.dumps({k: _to_int(form.get(f"sm_{k}"), 0) or 0 for k in keys},
                           ensure_ascii=False)
    works = []
    for i in range(len(form.getlist("w_work"))):
        row = {f: (form.getlist("w_" + f)[i] or "").strip()
               for f in ("date", "work", "award", "org")}
        if any(row.values()):
            works.append(row)
    n.works = json.dumps(works, ensure_ascii=False)
    db.commit()
    return RedirectResponse(f"/academic/kinder/student/{aid}?saved=1", status_code=303)


@router.get("/academic/kinder/student/{aid}/book.docx")
def kinder_book_docx(aid: int, request: Request, db: Session = Depends(get_db)):
    from app.services.kinder_book import render_kinder_book
    s = db.get(AcadStudent, aid)
    if not s:
        return RedirectResponse("/academic/kinder", status_code=303)
    if not _scope(request, db).can_homeroom(s.class_id):
        return _deny()
    return serve_generated(render_kinder_book(get_school(db), s, db), _DOCX)


@router.get("/academic/kinder/class/{cid}/teacher-book.docx")
def kinder_teacher_book_docx(cid: int, request: Request, db: Session = Depends(get_db)):
    """บัญชีเรียกชื่อและสมุดบันทึกพัฒนาการ (เล่มของครูประจำชั้น) ทั้งห้อง"""
    from app.services.kinder_teacher import render_kinder_teacher_book
    c = db.get(AcadClass, cid)
    if not c:
        return RedirectResponse("/academic/kinder", status_code=303)
    if not _scope(request, db).can_homeroom(cid):
        return _deny()
    return serve_generated(render_kinder_teacher_book(get_school(db), c, db), _DOCX)


@router.get("/academic/kinder/class/{cid}/book.docx")
def kinder_book_all_docx(cid: int, request: Request, db: Session = Depends(get_db)):
    from app.services.kinder_book import render_kinder_class
    c = db.get(AcadClass, cid)
    if not c:
        return RedirectResponse("/academic/kinder", status_code=303)
    if not _scope(request, db).can_homeroom(cid):
        return _deny()
    return serve_generated(render_kinder_class(get_school(db), c, db), _DOCX)


# ---------------- ประเมิน (ที่ ปพ.6 ต้องใช้) ----------------
@router.get("/academic/eval", response_class=HTMLResponse)
def eval_page(request: Request, db: Session = Depends(get_db),
              cid: int | None = None, year: int | None = None):
    y = year or _acad_year(db)
    sc = _scope(request, db)
    classes = _sorted_classes(db.query(AcadClass).filter_by(year=y).all())
    if sc.is_teacher:
        classes = [x for x in classes if x.id in sc.homeroom_ids]
    c = db.get(AcadClass, cid) if cid else None
    if c and not sc.can_homeroom(cid):
        return _deny()
    students = sorted(c.students, key=lambda s: (s.seq or 999, s.name)) if c else []
    eff = {s.id: effective_eval(s, db) for s in students}
    # จำนวนวิชาที่ประเมินคุณลักษณะ/อ่านคิดเขียนแล้ว (เทียบกับวิชาทั้งหมด) - รายคน
    # ผลรวมจะโชว์ต่อเมื่อประเมินครบทุกวิชา (กันโชว์ 'ดีเยี่ยม' ทั้งที่ประเมินวิชาเดียว)
    from app.models import AcadCharEval, AcadReadEval
    eval_subjects = (db.query(AcadSubject).filter_by(year=c.year, level=c.level).all() if c else [])
    n_eval_subj = len(eval_subjects)
    char_done = {s.id: 0 for s in students}
    read_done = {s.id: 0 for s in students}
    if eval_subjects and students:
        _subids = [x.id for x in eval_subjects]
        _sids = [s.id for s in students]
        for r in (db.query(AcadCharEval)
                  .filter(AcadCharEval.subject_id.in_(_subids),
                          AcadCharEval.acad_student_id.in_(_sids)).all()):
            char_done[r.acad_student_id] = char_done.get(r.acad_student_id, 0) + 1
        for r in (db.query(AcadReadEval)
                  .filter(AcadReadEval.subject_id.in_(_subids),
                          AcadReadEval.acad_student_id.in_(_sids)).all()):
            read_done[r.acad_student_id] = read_done.get(r.acad_student_id, 0) + 1
    # กิจกรรมพัฒนาผู้เรียนที่ตั้งไว้ + ผลรายคน + สรุปรวม
    activities = activities_for(c.year, c.level, db) if c else []
    act_res, act_sum = {}, {}
    if activities and students:
        sids = [s.id for s in students]
        for r in (db.query(AcadActivityResult)
                  .filter(AcadActivityResult.acad_student_id.in_(sids)).all()):
            act_res[(r.acad_student_id, r.activity_id)] = (r.result or "").strip()
        act_sum = {s.id: activity_summary(s, db) for s in students}
    # O-NET เฉพาะชั้นปลายทาง (ป.6/ม.3/ม.6)
    onet_exit = bool(c) and is_exit_level(c.level)
    onet = {s.id: onet_for(s, db) for s in students} if onet_exit else {}
    return templates.TemplateResponse("academic_eval.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "classes": classes, "c": c, "students": students, "class_label": _class_label,
        "quality": QUALITY_LEVELS, "passfail": PASS_FAIL, "eff": eff,
        "n_eval_subj": n_eval_subj, "char_done": char_done, "read_done": read_done,
        "activities": activities, "act_res": act_res, "act_sum": act_sum,
        "onet_exit": onet_exit, "onet_subjects": ONET_SUBJECTS, "onet": onet,
    })


@router.post("/academic/eval/save")
async def eval_save(request: Request, db: Session = Depends(get_db), cid: str = Form("")):
    if not _scope(request, db).can_homeroom(_to_int(cid, 0)):
        return _deny()
    form = await request.form()
    c = db.get(AcadClass, _to_int(cid, 0))
    if not c:
        return RedirectResponse("/academic/eval", status_code=303)
    # หน้านี้กรอกแค่กิจกรรมพัฒนาผู้เรียนแล้ว - คุณ/อ่าน มาจากประเมินรายวิชา (คำนวณ)
    # · ความเห็นครู/ผู้ปกครองเขียนมือในสมุดพก · เวลาเรียนอยู่หน้าเวลาเรียน
    # ผลกิจกรรมรายคน x รายกิจกรรม (upsert)
    acts = activities_for(c.year, c.level, db)
    if acts:
        sids = [s.id for s in c.students]
        cur_res = {}
        if sids:
            for r in (db.query(AcadActivityResult)
                      .filter(AcadActivityResult.acad_student_id.in_(sids)).all()):
                cur_res[(r.acad_student_id, r.activity_id)] = r
        for s in c.students:
            for a in acts:
                v = (form.get(f"act_{s.id}_{a.id}", "") or "").strip()
                row = cur_res.get((s.id, a.id))
                if row:
                    if v:
                        row.result = v
                    else:
                        db.delete(row)     # ล้างค่า -> ลบแถว (กันค้างเป็น "ทำแล้ว")
                elif v:
                    db.add(AcadActivityResult(acad_student_id=s.id, activity_id=a.id, result=v))
    # O-NET (เฉพาะชั้นปลายทาง) upsert ตาม นักเรียน x วิชา
    if is_exit_level(c.level):
        sids = [s.id for s in c.students]
        cur_onet = {}
        if sids:
            for r in db.query(AcadOnet).filter(AcadOnet.acad_student_id.in_(sids)).all():
                cur_onet[(r.acad_student_id, r.subject)] = r
        for s in c.students:
            for subj in ONET_SUBJECTS:
                full = (form.get(f"onet_{s.id}_{subj}_full", "") or "").strip()
                sc = (form.get(f"onet_{s.id}_{subj}_score", "") or "").strip()
                row = cur_onet.get((s.id, subj))
                if row:
                    if full or sc:
                        row.full_score = _to_float(full, None) if full else None
                        row.score = _to_float(sc, None) if sc else None
                    else:
                        db.delete(row)     # ล้างค่า -> ลบแถว
                elif full or sc:
                    db.add(AcadOnet(acad_student_id=s.id, subject=subj,
                                    full_score=_to_float(full, None) if full else None,
                                    score=_to_float(sc, None) if sc else None))
    db.commit()
    return RedirectResponse(f"/academic/eval?cid={c.id}&saved=1", status_code=303)


# ---------------- ประเมินละเอียดรายวิชา (คุณลักษณะฯ / อ่านคิดเขียน) ----------------
@router.get("/academic/assess", response_class=HTMLResponse)
def assess_page(request: Request, db: Session = Depends(get_db),
                cid: int | None = None, sid: int | None = None,
                kind: str = "char", year: int | None = None, term: int | None = None):
    y = year or _acad_year(db)
    kind = "read" if kind == "read" else "char"
    sc = _scope(request, db)
    classes = _sorted_classes(db.query(AcadClass).filter_by(year=y).all())
    if sc.is_teacher:
        classes = [x for x in classes if x.id in sc.teach_class_ids]
    c = db.get(AcadClass, cid) if cid else None
    if c and sc.is_teacher and c.id not in sc.teach_class_ids:
        return _deny()
    all_subjects, terms, has_terms, subjects = [], [], False, []
    if c:
        all_subjects = (db.query(AcadSubject).filter_by(year=c.year, level=c.level)
                        .order_by(AcadSubject.seq, AcadSubject.code).all())
        if sc.is_teacher:
            all_subjects = [x for x in all_subjects if (c.id, x.id) in sc.teach_pairs]
        terms = sorted({s.term or 0 for s in all_subjects})
        # แยกเลือกภาคเรียนก่อน เมื่อรายวิชามีทั้งภาค 1 และ 2 (มัธยม) - ประถม (ทั้งปี) ไม่ต้องเลือก
        has_terms = len([t for t in terms if t in (1, 2)]) > 1
        if has_terms:
            subjects = [s for s in all_subjects if (s.term or 0) in (0, term)] if term in (1, 2) else []
        else:
            subjects = all_subjects
    subj = db.get(AcadSubject, sid) if sid else None
    if subj and c and (subj.year != c.year or subj.level != c.level):
        subj = None                        # กันเลือกวิชาข้ามชั้น
    if subj and has_terms and (subj.term or 0) != term:
        subj = None                        # วิชาไม่ตรงภาคเรียนที่เลือก
    # ประถม: คุณลักษณะ/อ่านคิดเขียน ประเมินรายภาคเรียน (เลือกภาค 1/2) · มัธยม: ผูกกับวิชาที่แยกภาคอยู่แล้ว
    sec = is_secondary(c.level) if c else False
    prathom_term = (term if term in (1, 2) else 1) if (c and not sec) else None
    eval_term = prathom_term if (c and not sec) else 0
    students = sorted(c.students, key=lambda s: (s.seq or 999, s.name)) if c else []
    Model = AcadReadEval if kind == "read" else AcadCharEval
    fields = [f for f, _ in READ_DOMAINS] if kind == "read" else CHAR_FIELDS
    labels = [lb for _, lb in READ_DOMAINS] if kind == "read" else CHAR_ITEMS
    rows = {}
    if subj:
        rows = {r.acad_student_id: r for r in
                db.query(Model).filter_by(subject_id=subj.id, term=eval_term).all()}
    return templates.TemplateResponse("academic_assess.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "classes": classes, "c": c, "subjects": subjects, "subj": subj, "kind": kind,
        "students": students, "rows": rows, "fields": fields, "labels": labels,
        "terms": terms, "term": term, "has_terms": has_terms,
        "sec": sec, "prathom_term": prathom_term, "eval_term": eval_term,
        "class_label": _class_label, "term_label": term_label, "bh": _behavior_hint(db, students, y) if kind == "char" else {},
    })


def _behavior_hint(db, students, year):
    """คะแนนความประพฤติ (งานบริหารทั่วไป) ให้ครูเห็นประกอบการประเมินคุณลักษณะ แสดงอย่างเดียว ไม่คำนวณแทนครู"""
    try:
        from app.services import behavior
        st = behavior.setting(db)
        ids = [s.student_id for s in students if s.student_id]
        if not ids:
            return {}
        sc = behavior.scores(db, year, ids)
        return {s.id: (s.student_id, sc[s.student_id], behavior.level(sc[s.student_id], st))
                for s in students if s.student_id}
    except Exception:  # noqa: BLE001
        return {}


@router.post("/academic/assess/save")
async def assess_save(request: Request, db: Session = Depends(get_db),
                      cid: str = Form(""), sid: str = Form(""), kind: str = Form("char"),
                      eval_term: str = Form("0")):
    if not _scope(request, db).can_teach(_to_int(cid, 0), _to_int(sid, 0)):
        return _deny()
    form = await request.form()
    kind = "read" if kind == "read" else "char"
    c = db.get(AcadClass, _to_int(cid, 0))
    subj = db.get(AcadSubject, _to_int(sid, 0))
    if not c or not subj:
        return RedirectResponse("/academic/assess", status_code=303)
    et = _to_int(eval_term, 0)
    et = et if et in (1, 2) else 0
    Model = AcadReadEval if kind == "read" else AcadCharEval
    fields = [f for f, _ in READ_DOMAINS] if kind == "read" else CHAR_FIELDS
    cur = {r.acad_student_id: r for r in
           db.query(Model).filter_by(subject_id=subj.id, term=et).all()}
    for s in c.students:
        vals = {}
        for f in fields:
            v = _to_int(form.get(f"{f}_{s.id}", ""), None)
            if v is not None:
                v = max(0, min(3, v))      # คะแนน 0-3 เท่านั้น
            vals[f] = v
        has_any = any(v is not None for v in vals.values())
        r = cur.get(s.id)
        if not r:
            if not has_any:
                continue                    # ไม่กรอกอะไรเลย -> ไม่สร้างแถวว่าง (กันนับว่า "ทำแล้ว")
            r = Model(acad_student_id=s.id, subject_id=subj.id, term=et)
            db.add(r)
        elif not has_any:
            db.delete(r)                    # ล้างทุกช่อง -> ลบแถว
            continue
        for f in fields:
            setattr(r, f, vals[f])
    db.commit()
    tq = f"&term={et}" if et in (1, 2) else ""
    return RedirectResponse(f"/academic/assess?cid={c.id}&sid={subj.id}&kind={kind}{tq}&saved=1",
                            status_code=303)


# ---------------- ปฏิทินการศึกษา ----------------
@router.get("/settings/calendar", response_class=HTMLResponse)
@router.get("/academic/calendar", response_class=HTMLResponse)
def calendar_page(request: Request, db: Session = Depends(get_db), year: int | None = None, view: str = "events", month: int | None = None, event: int | None = None):
    from app.services import school_calendar as sc
    if not sc.may_read(request,db):raise HTTPException(403,"ไม่มีสิทธิ์เข้าถึงปฏิทินโรงเรียน")
    y = year or _acad_year(db)
    if not 2500<=y<=2800:raise HTTPException(400,"ปีการศึกษาไม่ถูกต้อง")
    saved = {r.month: parse_days_csv(r.days_csv)
             for r in db.query(AcadCalendar).filter_by(year=y).all()}
    hol = holiday_map(y, db)
    setting = db.query(AcadYearSetting).filter_by(year=y).first()
    months = []
    for mnum, mshort in sc.MONTHS:
        wd = month_weekdays(y, mnum)
        # เดือนที่ยังไม่เคยตั้ง -> ใช้ที่ระบบแนะนำ (จ.-ศ. ลบวันหยุด ลบวันนอกเทอม)
        open_days = saved[mnum] if mnum in saved else auto_open_days(y, mnum, db)
        months.append({
            "num": mnum, "short": mshort, "name": TH_MONTH_FULL.get(mnum,"เมษายน"),
            "days": [{"d": d, "wd": wd[d], "open": d in open_days,
                      "hol": hol.get((mnum, d), ""),
                      "off": not in_term(y, mnum, d, setting)} for d in sorted(wd)],
            # ช่องว่างนำหน้าให้วันที่ 1 ตกคอลัมน์วันที่ถูกต้อง (จันทร์=คอลัมน์แรก)
            "lead": TH_WEEKDAYS.index(wd[1]),
            "configured": mnum in saved,
        })
    holidays = sorted(db.query(AcadHoliday).filter_by(year=y).all(),
                      key=lambda r: (r.month is None, TH_MONTH_ORDER.get(r.month or 0, 99),
                                     r.day or 0))
    from app.services import school_events
    activity_calendar=school_events.context(db,request,y,month,event)
    return templates.TemplateResponse("academic_calendar.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "months": months, "any_set": bool(saved), "holidays": holidays,
        "setting": setting, "be_date": be_date_input, "month_list": sc.MONTHS,
        "lunar_names": LUNAR_HOLIDAY_NAMES, "calendar_base":"/settings/calendar",
        "activity_calendar":activity_calendar,"calendar_view":"days" if view=="days" else "events",
        "event_form":getattr(request.state,"school_event_form",None),"event_error":getattr(request.state,"school_event_error",""),
        "return_to":sc.safe_return(request.query_params.get("return_to")),"can_edit_calendar":sc.may_edit(request,db),
    })


@router.post("/settings/calendar/terms")
@router.post("/academic/calendar/terms")
def calendar_terms(request: Request, db: Session = Depends(get_db), year: str = Form(""),
                   t1_start: str = Form(""), t1_end: str = Form(""),
                   t2_start: str = Form(""), t2_end: str = Form(""), return_to: str = Form("")):
    from app.services import school_calendar as sc
    if not sc.may_edit(request,db):raise HTTPException(403,"ไม่มีสิทธิ์แก้ไขปฏิทินโรงเรียน")
    y = _to_int(year, 0) or _acad_year(db)
    if not 2500<=y<=2800:raise HTTPException(400,"ปีการศึกษาไม่ถูกต้อง")
    row = db.query(AcadYearSetting).filter_by(year=y).first()
    if not row:
        row = AcadYearSetting(year=y)
        db.add(row)
    row.t1_start = parse_be_date(t1_start)
    row.t1_end = parse_be_date(t1_end)
    row.t2_start = parse_be_date(t2_start)
    row.t2_end = parse_be_date(t2_end)
    sc.apply_exclusions(db,y,terms=True)
    db.commit()
    return sc.redirect(request,y,"saved=1",return_to)


@router.post("/settings/calendar/holidays")
@router.post("/academic/calendar/holidays")
async def calendar_holidays(request: Request, db: Session = Depends(get_db),
                            year: str = Form(""), return_to: str = Form("")):
    """บันทึกตารางวันหยุดทั้งชุด (แก้/ลบแถวเดิม + เพิ่มแถวใหม่จากช่องท้ายตาราง)"""
    from app.services import school_calendar as sc
    if not sc.may_edit(request,db):raise HTTPException(403,"ไม่มีสิทธิ์แก้ไขปฏิทินโรงเรียน")
    form = await request.form()
    y = _to_int(year, 0) or _acad_year(db)
    if not 2500<=y<=2800:raise HTTPException(400,"ปีการศึกษาไม่ถูกต้อง")
    previous_holidays=set(holiday_map(y,db))
    for r in db.query(AcadHoliday).filter_by(year=y).all():
        if form.get(f"del_{r.id}"):
            db.delete(r)
            continue
        r.month = _to_int(form.get(f"m_{r.id}", ""), None) or None
        r.day = _to_int(form.get(f"d_{r.id}", ""), None) or None
        r.name = (form.get(f"n_{r.id}", "") or "").strip()
    nm = (form.get("new_name", "") or "").strip()
    nmm = _to_int(form.get("new_month", ""), None)
    nmd = _to_int(form.get("new_day", ""), None)
    if nm and nmm and nmd:
        db.add(AcadHoliday(year=y, month=nmm, day=nmd, name=nm, kind="other"))
    db.flush();sc.apply_exclusions(db,y,previous_holidays)
    db.commit()
    return sc.redirect(request,y,"saved=1",return_to)


@router.post("/settings/calendar/seed-holidays")
@router.post("/academic/calendar/seed-holidays")
def calendar_seed_holidays(request: Request, db: Session = Depends(get_db), year: str = Form(""), return_to: str = Form("")):
    from app.services import school_calendar as sc
    if not sc.may_edit(request,db):raise HTTPException(403,"ไม่มีสิทธิ์แก้ไขปฏิทินโรงเรียน")
    y = _to_int(year, 0) or _acad_year(db)
    if not 2500<=y<=2800:raise HTTPException(400,"ปีการศึกษาไม่ถูกต้อง")
    previous_holidays=set(holiday_map(y,db))
    n = seed_fixed_holidays(y, db)
    sc.apply_exclusions(db,y,previous_holidays);db.commit()
    return sc.redirect(request,y,f"seeded={n}",return_to)


@router.post("/settings/calendar/autofill")
@router.post("/academic/calendar/autofill")
def calendar_autofill(request: Request, db: Session = Depends(get_db), year: str = Form(""), return_to: str = Form("")):
    """เติมวันเรียนทั้งปีจาก จ.-ศ. ลบวันหยุด ลบวันนอกภาคเรียน
    คำนวณฝั่งเซิร์ฟเวอร์เพราะต้องใช้ข้อมูลวันหยุด/ภาคเรียนจากฐานข้อมูล"""
    from app.services import school_calendar as sc
    if not sc.may_edit(request,db):raise HTTPException(403,"ไม่มีสิทธิ์แก้ไขปฏิทินโรงเรียน")
    y = _to_int(year, 0) or _acad_year(db)
    if not 2500<=y<=2800:raise HTTPException(400,"ปีการศึกษาไม่ถูกต้อง")
    cur = {r.month: r for r in db.query(AcadCalendar).filter_by(year=y).all()}
    for mnum, _short in sc.MONTHS:
        row = cur.get(mnum)
        if not row:
            row = AcadCalendar(year=y, month=mnum)
            db.add(row)
        row.days_csv = ",".join(str(d) for d in auto_open_days(y, mnum, db))
    db.commit()
    return sc.redirect(request,y,"filled=1",return_to)


@router.post("/settings/calendar/save")
@router.post("/academic/calendar/save")
async def calendar_save(request: Request, db: Session = Depends(get_db), year: str = Form(""), return_to: str = Form("")):
    from app.services import school_calendar as sc
    if not sc.may_edit(request,db):raise HTTPException(403,"ไม่มีสิทธิ์แก้ไขปฏิทินโรงเรียน")
    form = await request.form()
    y = _to_int(year, 0) or _acad_year(db)
    if not 2500<=y<=2800:raise HTTPException(400,"ปีการศึกษาไม่ถูกต้อง")
    cur = {r.month: r for r in db.query(AcadCalendar).filter_by(year=y).all()}
    for mnum, _short in sc.MONTHS:
        if f"m_{mnum}" not in form:continue
        row = cur.get(mnum)
        if not row:
            row = AcadCalendar(year=y, month=mnum)
            db.add(row)
        days = parse_days_csv(form.get(f"m_{mnum}", ""))
        row.days_csv = ",".join(str(d) for d in days)
    db.commit()
    return sc.redirect(request,y,"saved=1",return_to)


@router.post("/settings/calendar/save-all")
@router.post("/academic/calendar/save-all")
async def calendar_save_all(request: Request, db: Session = Depends(get_db), year: str = Form(""), return_to: str = Form("")):
    """ปุ่มบันทึกเดียวของหน้าตั้งค่าวันเรียน: ภาคเรียน + วันหยุด + วันเรียนรายวัน ในครั้งเดียว
    act=seed (ใส่วันหยุดราชการ) / act=autofill (กรอกปฏิทินทั้งปี) ทำหลังบันทึกที่แก้ไว้ ของที่พิมพ์ไว้จะไม่หาย"""
    from app.services import school_calendar as sc
    if not sc.may_edit(request,db):raise HTTPException(403,"ไม่มีสิทธิ์แก้ไขปฏิทินโรงเรียน")
    form = await request.form()
    y = _to_int(year, 0) or _acad_year(db)
    if not 2500<=y<=2800:raise HTTPException(400,"ปีการศึกษาไม่ถูกต้อง")
    previous_holidays=set(holiday_map(y,db))
    # 1) ภาคเรียน
    terms_changed=False
    if "t1_start" in form:
        row = db.query(AcadYearSetting).filter_by(year=y).first()
        if not row:
            row = AcadYearSetting(year=y); db.add(row)
        for col in ("t1_start","t1_end","t2_start","t2_end"):
            v = parse_be_date(form.get(col, "") or "")
            if getattr(row, col) != v:
                setattr(row, col, v); terms_changed=True
    # 2) วันหยุด (ลบ/แก้/เพิ่ม)
    for r in db.query(AcadHoliday).filter_by(year=y).all():
        if form.get(f"del_{r.id}"):
            db.delete(r); continue
        if f"n_{r.id}" not in form: continue
        r.month = _to_int(form.get(f"m_{r.id}", ""), None) or None
        r.day = _to_int(form.get(f"d_{r.id}", ""), None) or None
        r.name = (form.get(f"n_{r.id}", "") or "").strip()
    nm = (form.get("new_name", "") or "").strip()
    nmm = _to_int(form.get("new_month", ""), None)
    nmd = _to_int(form.get("new_day", ""), None)
    if nm and nmm and nmd:
        db.add(AcadHoliday(year=y, month=nmm, day=nmd, name=nm, kind="other"))
    # 3) วันเรียนรายวัน: บันทึกเฉพาะเมื่อมีการคลิกแก้ (เดือนที่ยังเป็นค่าแนะนำจะได้ไม่ถูกบันทึกโดยไม่ตั้งใจ)
    if form.get("days_dirty") == "1":
        cur = {r.month: r for r in db.query(AcadCalendar).filter_by(year=y).all()}
        for mnum, _short in sc.MONTHS:
            if f"m_{mnum}" not in form: continue
            row = cur.get(mnum)
            if not row:
                row = AcadCalendar(year=y, month=mnum); db.add(row)
            row.days_csv = ",".join(str(d) for d in parse_days_csv(form.get(f"m_{mnum}", "")))
    db.flush()
    sc.apply_exclusions(db, y, previous_holidays, terms=terms_changed)
    flag = "saved=1"
    act = form.get("act", "")
    if act == "seed":
        before=set(holiday_map(y,db)); n = seed_fixed_holidays(y, db); db.flush()
        sc.apply_exclusions(db, y, before); flag = f"seeded={n}"
    elif act == "autofill":
        cur = {r.month: r for r in db.query(AcadCalendar).filter_by(year=y).all()}
        for mnum, _short in sc.MONTHS:
            row = cur.get(mnum)
            if not row:
                row = AcadCalendar(year=y, month=mnum); db.add(row)
            row.days_csv = ",".join(str(d) for d in auto_open_days(y, mnum, db))
        flag = "filled=1"
    db.commit()
    return sc.redirect(request,y,flag,return_to)


# ---------------- เวลาเรียน (สรุปรายเดือน + เช็กชื่อรายวัน) ----------------
def _today_wd():
    """วันในสัปดาห์ของวันนี้ตามเวลาไทย (จันทร์=1) ใช้เลือกวันที่แสดงบนมือถือในหน้าตารางเรียน"""
    from app.thai_utils import thai_today
    return thai_today().isoweekday()


def _today_month():
    from app.thai_utils import thai_today
    return thai_today().month


def _month_nav(month):
    """(เดือนก่อน, เดือนถัดไป) ตามลำดับปีการศึกษา ไม่มี = None"""
    order = [m for m, _ in TH_MONTHS]
    i = order.index(month)
    prev = order[i - 1] if i > 0 else None
    nxt = order[i + 1] if i + 1 < len(order) else None
    return ((prev, TH_MONTH_FULL[prev]) if prev else None, (nxt, TH_MONTH_FULL[nxt]) if nxt else None)


def _mark_until(year_be, month):
    """ปุ่ม "ทุกคนมาทุกวัน" ใส่ได้ถึงวันไหน: เดือนนี้ = ถึงวันนี้ · เดือนที่ยังไม่ถึง = 0 · เดือนที่ผ่านแล้ว = ทั้งเดือน"""
    from app.thai_utils import thai_today
    ce = year_be - 543 + (1 if month <= 4 else 0)
    t = thai_today()
    if (ce, month) == (t.year, t.month):
        return t.day
    return 0 if (ce, month) > (t.year, t.month) else 31


def _att_home_data(db, sc, y) -> dict:
    """หน้าแรกเวลาเรียน: งานวันนี้ (ห้องที่ประจำชั้น + วิชาที่สอนวันนี้ตามตารางเรียน),
    นักเรียนที่เวลาเรียนน้อย (จากวันที่เช็กแล้ว), รายวิชาที่เช็กชื่อล่าสุด"""
    from app.thai_utils import thai_today, thai_date
    from app.models import AcadTimetable, AcadPeriod, AcadLesson, AcadLessonMark
    from app.services.academic import parse_marks
    today = thai_today()
    classes = db.query(AcadClass).filter_by(year=y).all()
    cmap = {c.id: c for c in classes}
    cname = lambda c: f"{c.level}/{c.room}" if c and c.room else (c.level if c else "")
    hr = [c for c in classes if (not sc.is_teacher) or c.id in (sc.homeroom_ids or set())]
    tasks = []
    studs_by = {}
    for c in classes:
        studs_by[c.id] = db.query(AcadStudent).filter_by(class_id=c.id).all()
    _cal = db.query(AcadCalendar).filter_by(year=y, month=today.month).first()
    is_open = (today.day in parse_days_csv(_cal.days_csv)) if (_cal and _cal.days_csv) else today.isoweekday() <= 5
    for c in hr[:6]:
        sts = studs_by.get(c.id, [])
        if not sts:
            continue
        rows = db.query(AcadAttendance).filter(AcadAttendance.acad_student_id.in_([s.id for s in sts]),
                                               AcadAttendance.subject_id.is_(None),
                                               AcadAttendance.month == today.month).all()
        done = sum(1 for r in rows if today.day in parse_marks(r.marks))
        tasks.append({"kind": "class", "name": cname(c), "sub": "เช็กชื่อประจำวัน", "done": done, "total": len(sts),
                      "closed": not is_open,
                      "url": f"/academic/attendance?mode=overall&cid={c.id}&tab=today"})
    # วิชาที่สอนวันนี้ตามตารางเรียน
    dow = today.isoweekday()
    pairs = sc.teach_pairs if sc.is_teacher else None
    q = (db.query(AcadTimetable, AcadPeriod).join(AcadPeriod, AcadPeriod.id == AcadTimetable.period_id)
         .filter(AcadTimetable.day == dow, AcadTimetable.subject_id.isnot(None),
                 AcadTimetable.class_id.in_(list(cmap) or [0])).order_by(AcadPeriod.seq))
    seen = set()
    for tt, per in q.all():
        key = (tt.class_id, tt.subject_id)
        if (pairs is not None and key not in pairs) or key in seen:
            continue
        seen.add(key)
        subj = db.get(AcadSubject, tt.subject_id)
        c = cmap.get(tt.class_id)
        les = db.query(AcadLesson).filter_by(class_id=tt.class_id, subject_id=tt.subject_id, date=today).first()
        n = db.query(AcadLessonMark).filter_by(lesson_id=les.id).count() if les else 0
        tasks.append({"kind": "subject", "name": f"{subj.name if subj else ''} {cname(c)}",
                      "sub": f"{per.name or ''} ({per.time_label or ''})".strip(), "done": n,
                      "total": len(studs_by.get(tt.class_id, [])),
                      "url": f"/academic/lessons?cid={tt.class_id}&sid={tt.subject_id}"})
        if len(tasks) >= 6:
            break
    # ติดตามนักเรียน: ร้อยละมาเรียนจากวันที่เช็กแล้ว (เช็กประจำวัน) ต่ำกว่า 80
    watch = []
    scope_cls = [c for c in classes if sc.can_class(c.id)]
    for c in scope_cls:
        sts = studs_by.get(c.id, [])
        if not sts:
            continue
        rows = db.query(AcadAttendance).filter(AcadAttendance.acad_student_id.in_([s.id for s in sts]),
                                               AcadAttendance.subject_id.is_(None)).all()
        agg = {}
        for r in rows:
            m = parse_marks(r.marks)
            a = agg.setdefault(r.acad_student_id, [0, 0])
            a[0] += sum(1 for v in m.values() if v == "/")
            a[1] += len(m)
        for st in sts:
            p_, n_ = agg.get(st.id, [0, 0])
            if n_ >= 5 and p_ * 100 / n_ < 80:
                _nm = st.name or ""
                for _pre in ("เด็กชาย", "เด็กหญิง", "ด.ช.", "ด.ญ.", "นาย", "นางสาว"):
                    if _nm.startswith(_pre):
                        _nm = _nm[len(_pre):]
                        break
                watch.append({"name": st.name, "cls": cname(c), "init": next((ch for ch in _nm.strip() if ch not in "เแโใไ"), ""), "pct": round(p_ * 100 / n_, 1),
                              "url": f"/academic/attendance?mode=overall&cid={c.id}"})
    watch.sort(key=lambda w: w["pct"])
    # รายวิชาที่เช็กชื่อล่าสุด
    recent = []
    lq = db.query(AcadLesson).filter(AcadLesson.class_id.in_(list(cmap) or [0])).order_by(AcadLesson.date.desc(), AcadLesson.id.desc())
    seen = set()
    for les in lq.limit(60):
        key = (les.class_id, les.subject_id)
        if key in seen or (pairs is not None and key not in pairs):
            continue
        seen.add(key)
        n = db.query(AcadLessonMark).filter_by(lesson_id=les.id).count()
        tot = len(studs_by.get(les.class_id, []))
        recent.append({"name": f"{les.subject.name if les.subject else ''} {cname(cmap.get(les.class_id))}",
                       "when": thai_date(les.date), "slot": les.slot, "done": n, "total": tot,
                       "url": f"/academic/lessons?cid={les.class_id}&sid={les.subject_id}"})
        if len(recent) >= 3:
            break
    return {"tasks": tasks, "watch": watch[:5], "watch_n": len(watch), "recent": recent,
            "today_label": thai_date(today)}


def _ay_date(y, month, day):
    """ปีการศึกษา (พ.ศ.) + เดือน + วัน -> date (พ.ค.-ธ.ค. ปีแรก, ม.ค.-เม.ย. ปีถัดไป)"""
    from datetime import date as _d
    return _d(y - 543 + (1 if month <= 4 else 0), month, day)


def _att_open_dates(y, cal):
    """วันเปิดเรียนทั้งปีการศึกษาตามปฏิทิน เรียงตามเวลา"""
    out = []
    for m, _ in TH_MONTHS:
        for dd in cal.get(m, []):
            try:
                out.append(_ay_date(y, m, dd))
            except ValueError:
                pass
    return sorted(out)


def _att_sum_data(y, students, rows, cal, term, month):
    """สรุปรายห้องจากการเช็กชื่อรายวัน: ความครบของการเช็ก + ร้อยละมาเรียนจากวันที่เช็กแล้ว
    วันที่ยังไม่เช็กไม่นับเป็นขาด"""
    from app.thai_utils import thai_today
    today = thai_today()
    if month in dict(TH_MONTHS):
        months = [month]
    elif term in (1, 2):
        months = list(TERM_MONTHS[term])
    else:
        months = [m for m, _ in TH_MONTHS]
    mk = {}
    for a in rows:
        if a.month in months:
            mk[(a.acad_student_id, a.month)] = parse_marks(a.marks)
    days = []
    for m in months:
        for dd in cal.get(m, []):
            try:
                dt = _ay_date(y, m, dd)
            except ValueError:
                continue
            if dt <= today:
                days.append((m, dd))
    full = sum(1 for (m, dd) in days if students and all(dd in mk.get((s.id, m), {}) for s in students))
    per, tot_p, tot_n = [], 0, 0
    for s in students:
        c = {"/": 0, "ป": 0, "ล": 0, "ข": 0}
        for (m, dd) in days:
            v = mk.get((s.id, m), {}).get(dd)
            if v in c:
                c[v] += 1
        n = sum(c.values())
        tot_p += c["/"]
        tot_n += n
        per.append({"s": s, "p": c["/"], "sick": c["ป"], "leave": c["ล"], "abs": c["ข"],
                    "none": len(days) - n, "n": n, "pct": (c["/"] * 100 / n) if n else None})
    return {"sum_days": len(days), "sum_full": full,
            "sum_cpct": (full * 100 / len(days)) if days else None,
            "sum_apct": (tot_p * 100 / tot_n) if tot_n else None,
            "sum_avg_n": round(tot_n / len(students)) if students else 0,
            "sum_rows": per, "sum_term": term if term in (1, 2) else 0,
            "sum_month": month if month in dict(TH_MONTHS) else 0}


def _att_today_page(request, db, school, c, y, students, rows, cal, d, classes, years):
    from datetime import date as _d
    from app.thai_utils import thai_today, thai_date
    today = thai_today()
    opens = _att_open_dates(y, cal)
    try:
        cur = _d.fromisoformat(d) if d else None
    except ValueError:
        cur = None
    if cur is None:
        past = [x for x in opens if x <= today]
        cur = past[-1] if past else (opens[0] if opens else today)
    is_open = cur in opens
    prev_d = next((x for x in reversed(opens) if x < cur), None)
    next_d = next((x for x in opens if x > cur and x <= today), None)
    marks = {}
    for a in rows:
        if a.month == cur.month:
            v = parse_marks(a.marks).get(cur.day)
            if v:
                marks[a.acad_student_id] = v
    return templates.TemplateResponse("academic_attendance_today.html", {
        "request": request, "school": school, "year": y, "years": years, "c": c, "classes": classes,
        "class_label": _class_label, "students": students, "marks": marks,
        "cur": cur, "cur_label": thai_date(cur), "is_open": is_open, "future": cur > today,
        "prev_d": prev_d, "next_d": next_d, "has_cal": bool(cal), "tab": "today",
        "states": MARK_STATES,
    })


@router.post("/academic/attendance/today-save")
async def attendance_today_save(request: Request, db: Session = Depends(get_db),
                                cid: str = Form(""), d: str = Form("")):
    """บันทึกเช็กชื่อประจำวันของห้อง 1 วัน: แก้เฉพาะวันนั้น วันอื่นในเดือนคงเดิม"""
    from datetime import date as _d
    from app.thai_utils import thai_today
    if not _att_ok(_scope(request, db), _to_int(cid, 0), "overall", 0):
        return _deny()
    c = db.get(AcadClass, _to_int(cid, 0))
    try:
        day = _d.fromisoformat(d)
    except ValueError:
        day = None
    if not c or day is None:
        return RedirectResponse("/academic/attendance", status_code=303)
    cal = db.query(AcadCalendar).filter_by(year=c.year, month=day.month).first()
    open_days = parse_days_csv(cal.days_csv if cal else "")
    if day.day not in open_days or day > thai_today():
        raise HTTPException(400, "วันนี้ไม่ใช่วันเปิดเรียนตามปฏิทิน หรือยังไม่ถึงวัน จึงเช็กชื่อไม่ได้")
    form = await request.form()
    sids = [s.id for s in c.students]
    cur = {a.acad_student_id: a for a in db.query(AcadAttendance)
           .filter(AcadAttendance.acad_student_id.in_(sids or [0]),
                   AcadAttendance.month == day.month, AcadAttendance.subject_id.is_(None)).all()}
    for s in c.students:
        ch = (form.get(f"s_{s.id}", "") or "").strip()
        row = cur.get(s.id)
        if not row:
            if ch not in MARK_CHARS:
                continue
            row = AcadAttendance(acad_student_id=s.id, month=day.month, subject_id=None)
            db.add(row)
        mk = parse_marks(row.marks)
        if ch in MARK_CHARS:
            mk[day.day] = ch
        else:
            mk.pop(day.day, None)
        row.marks = build_marks(mk)
        row.present = count_marks(row.marks)["/"]
    cm = db.query(AcadClassMonth).filter_by(class_id=c.id, month=day.month).first()
    if not cm:
        cm = AcadClassMonth(class_id=c.id, month=day.month)
        db.add(cm)
    if not cm.days_open_manual:
        cm.days_open = len(open_days) or None
    db.commit()
    return RedirectResponse(f"/academic/attendance?mode=overall&cid={c.id}&tab=today&d={day.isoformat()}&saved=1",
                            status_code=303)


@router.get("/academic/attendance", response_class=HTMLResponse)
def attendance_page(request: Request, db: Session = Depends(get_db),
                    cid: int | None = None, year: int | None = None,
                    month: int | None = None, sid: int | None = None,
                    mode: str | None = None, legacy: int = 0, term: int = 0,
                    tab: str = "", d: str = ""):
    y = year or _acad_year(db)
    school = get_school(db)
    sc = _scope(request, db)
    # หน้าเลือกโหมด (2 การ์ด): เช็กโดยรวม (รายห้อง/โฮมรูม) หรือ เช็กแยกรายวิชา
    if mode not in ("overall", "subject"):
        return templates.TemplateResponse("academic_attendance_home.html", {
            "request": request, "school": school, "year": y,
            "is_teacher": sc.is_teacher,
            "has_homeroom": (not sc.is_teacher) or bool(sc.homeroom_ids),
            "has_subject": (not sc.is_teacher) or bool(sc.teach_pairs),
            **_att_home_data(db, sc, y),
        })
    by_subj = (mode == "subject")
    # ครู: เข้าตรงวิชา/ห้องเดียวที่ตัวเองมี (ตามที่เจ้าของสั่ง 'กดเข้ามาก็เจอวิชาตัวเองเลย')
    if sc.is_teacher and cid is None:
        cm = _current_month()
        if by_subj and len(sc.teach_pairs) == 1:
            # สอนวิชาเดียว -> เข้าหน้าเช็กชื่อรายวันเดือนปัจจุบันเลย (พร้อมติ๊กมา)
            (acid, asid) = next(iter(sc.teach_pairs))
            return RedirectResponse(
                f"/academic/attendance?mode=subject&cid={acid}&sid={asid}&month={cm}",
                status_code=303)
        if (not by_subj) and len(sc.homeroom_ids) == 1:
            return RedirectResponse(
                f"/academic/attendance?mode=overall&cid={next(iter(sc.homeroom_ids))}&tab=today",
                status_code=303)
    classes = _sorted_classes(db.query(AcadClass).filter_by(year=y).all())
    if sc.is_teacher:
        allowed = sc.teach_class_ids if by_subj else sc.homeroom_ids
        classes = [x for x in classes if x.id in allowed]
    c = db.get(AcadClass, cid) if cid else None
    if c and sc.is_teacher:
        allowed = sc.teach_class_ids if by_subj else sc.homeroom_ids
        if c.id not in allowed:
            return _deny()
    students = sorted(c.students, key=lambda s: (s.seq or 999, s.name)) if c else []
    cal = {r.month: parse_days_csv(r.days_csv)
           for r in db.query(AcadCalendar).filter_by(year=y).all()}
    # โหมดแยกรายวิชา: เลือกวิชาก่อน เช็กเวลาของวิชานั้น (subject_id) · โหมดโดยรวม: รายห้อง (subject_id NULL)
    subjects = (db.query(AcadSubject).filter_by(year=c.year, level=c.level)
                .order_by(AcadSubject.seq, AcadSubject.code).all()) if (c and by_subj) else []
    if sc.is_teacher and c and by_subj:
        subjects = [x for x in subjects if (c.id, x.id) in sc.teach_pairs]
    # เลือกภาคเรียน: วิชารายเทอมขึ้นเฉพาะเทอมนั้น วิชาทั้งปีขึ้นทั้งสองเทอม (เจ้าของแจ้งว่าวิชาสองเทอมปนกัน)
    term = term if term in (1, 2) else current_term()
    if by_subj:
        subjects = [x for x in subjects if x.term not in (1, 2) or x.term == term]
    subj = db.get(AcadSubject, sid) if (by_subj and sid) else None
    if subj and sc.is_teacher and not sc.can_teach(c.id if c else 0, subj.id):
        subj = None
    if by_subj and c and subj:
        from app.routers.academic_lessons import access, legacy_page
        access(request, db, c.id, subj.id)
        if legacy:
            return legacy_page(request, db, c, subj)
        if subj.term in (1, 2):
            term = subj.term
        elif month:
            term = 1 if month in TERM_MONTHS[1] else 2
        return RedirectResponse(f"/academic/lessons?cid={c.id}&sid={subj.id}&term={term}", 303)
    home_pick = not by_subj
    att_sid = subj.id if (by_subj and subj) else None
    picked = (not by_subj) or (subj is not None)
    subj_cond = (AcadAttendance.subject_id == att_sid) if att_sid else AcadAttendance.subject_id.is_(None)
    rows = []
    if c and students and picked:
        rows = (db.query(AcadAttendance)
                .filter(AcadAttendance.acad_student_id.in_([s.id for s in students]), subj_cond).all())

    # ---- รายห้อง: แท็บ "เช็กชื่อวันนี้" เปิดมาเจอก่อน (ไม่ระบุเดือน/แท็บ) ----
    if (c and not by_subj and month not in dict(TH_MONTHS)
            and (tab == "today" or (not tab and not request.query_params.get("show")))):
        return _att_today_page(request, db, school, c, y, students, rows, cal, d,
                               classes, _years(db, y))

    # ---- โหมดเช็กชื่อรายวัน ----
    if c and month in dict(TH_MONTHS) and picked:
        open_days = cal.get(month, [])
        wd = month_weekdays(y, month)
        marks = {a.acad_student_id: parse_marks(a.marks)
                 for a in rows if a.month == month}
        return templates.TemplateResponse("academic_attendance_day.html", {
            "request": request, "school": school, "year": y, "c": c,
            "students": students, "class_label": _class_label, "month": month,
            "month_name": TH_MONTH_FULL[month], "open_days": open_days,
            "weekdays": wd, "marks": marks, "states": MARK_STATES, "blank": MARK_BLANK,
            "by_subj": by_subj, "subj": subj, "home_pick": home_pick, "mode": mode,
            "until_day": _mark_until(y, month),
            # ปุ่มเดือนก่อน/ถัดไป ตามลำดับปีการศึกษา (พ.ค. -> เม.ย.)
            "mnav": _month_nav(month),
            "classes": classes, "years": _years(db, y),
        })

    # ---- โหมดสรุปรายเดือน ----
    opens, att, marked, sofar = {}, {}, set(), {}
    if c:
        # ปฏิทินการศึกษาเป็นตัวตั้ง ห้องที่ไม่ได้แก้เองเดินตามปฏิทินเสมอ
        opens = class_open_days(db, c.id, y)
        manual_months = {m.month for m in db.query(AcadClassMonth)
                         .filter_by(class_id=c.id) if m.days_open_manual}
        for a in rows:
            att[(a.acad_student_id, a.month)] = a.present
            mk = parse_marks(a.marks)
            if mk:
                marked.add((a.acad_student_id, a.month))
                # "มาแล้วกี่ % ของวันที่เช็กแล้ว" นับเฉพาะวันที่เช็กชื่อไปแล้ว ไม่รวมวันที่ยังไม่ถึง
                sofar[(a.acad_student_id, a.month)] = (sum(1 for v in mk.values() if v == "/"), len(mk))
    sumd = {}
    if c and not by_subj:
        st = request.query_params.get("st")
        sumd = _att_sum_data(y, students, rows, cal,
                             _to_int(st, current_term()) if st is not None else current_term(),
                             _to_int(request.query_params.get("sm"), 0))
    return templates.TemplateResponse("academic_attendance.html", {
        **sumd, "tab": "sum", "cur_month": _today_month(),
        "request": request, "school": school, "year": y, "years": _years(db, y),
        # ปุ่มสลับโหมด: ครูเห็นเฉพาะโหมดที่ตัวเองใช้ได้ (ไม่มีห้องประจำชั้น = ไม่มีโหมดรายห้อง)
        "can_overall": (not sc.is_teacher) or bool(sc.homeroom_ids),
        "can_subject": (not sc.is_teacher) or bool(sc.teach_pairs),
        "classes": classes, "c": c, "students": students, "class_label": _class_label,
        "months": TH_MONTHS, "opens": opens, "att": att, "marked": marked, "sofar": sofar,
        "cal_days": {m: len(d) for m, d in cal.items()}, "has_cal": bool(cal),
        "manual_months": manual_months if c else set(),
        "by_subj": by_subj, "subjects": subjects, "subj": subj, "term": term,
        "picked": picked, "home_pick": home_pick, "mode": mode,
        "mterm": {m: (1 if m in TERM_MONTHS[1] else 2) for m, _ in TH_MONTHS},
        "cur_term": current_term(),
        "today_month": _today_month(),
    })


@router.post("/academic/attendance/mode")
def attendance_mode(request: Request, db: Session = Depends(get_db),
                    by_subject: str = Form(""), cid: str = Form("")):
    """สลับโหมดเช็กเวลาเรียน รายห้อง <-> รายวิชา (ตั้งค่าทั้งโรงเรียน) จากหน้าเวลาเรียน"""
    if _scope(request, db).is_teacher:
        return _deny()
    s = get_school(db)
    s.attendance_by_subject = bool(by_subject)
    db.commit()
    q = f"?cid={cid}" if _to_int(cid, 0) else ""
    return RedirectResponse(f"/academic/attendance{q}", status_code=303)


@router.post("/academic/attendance/day-save")
async def attendance_day_save(request: Request, db: Session = Depends(get_db),
                              cid: str = Form(""), month: str = Form(""), sid: str = Form(""), mode: str = Form("")):
    """บันทึกเช็กชื่อรายวันของเดือนเดียว - เขียน marks + present ให้ตรงกัน"""
    if not _att_ok(_scope(request, db), _to_int(cid, 0), mode, _to_int(sid, 0)):
        return _deny()
    if mode == 'subject':
        raise HTTPException(409, 'เวลาเรียนรายวิชาเปลี่ยนเป็นรายคาบแล้ว กรุณาเปิดหน้าเวลาเรียนใหม่ ข้อมูลรายวันเดิมยังอยู่ครบ')
    form = await request.form()
    c = db.get(AcadClass, _to_int(cid, 0))
    m = _to_int(month, 0)
    if not c or m not in dict(TH_MONTHS):
        return RedirectResponse("/academic/attendance", status_code=303)
    by_subj = (mode == "subject")
    att_sid = (_to_int(sid, 0) or None) if by_subj else None
    subj_cond = (AcadAttendance.subject_id == att_sid) if att_sid else AcadAttendance.subject_id.is_(None)
    cal = db.query(AcadCalendar).filter_by(year=c.year, month=m).first()
    open_days = parse_days_csv(cal.days_csv if cal else "")
    cur = {}
    sids = [s.id for s in c.students]
    if sids:
        cur = {a.acad_student_id: a for a in db.query(AcadAttendance)
               .filter(AcadAttendance.acad_student_id.in_(sids),
                       AcadAttendance.month == m, subj_cond).all()}
    for s in c.students:
        row = cur.get(s.id)
        if not row:
            row = AcadAttendance(acad_student_id=s.id, month=m, subject_id=att_sid)
            db.add(row)
        day_map = {}
        for d in open_days:                      # เก็บเฉพาะวันเปิดเรียนตามปฏิทิน
            ch = (form.get(f"d_{s.id}_{d}", "") or "").strip()
            if ch in MARK_CHARS:
                day_map[d] = ch
        row.marks = build_marks(day_map)
        row.present = count_marks(row.marks)["/"]
    # วันเปิดเรียนของห้องเดือนนี้ = จำนวนวันในปฏิทิน (ให้สรุป/เอกสารใช้ตัวเลขเดียวกัน)
    cm = db.query(AcadClassMonth).filter_by(class_id=c.id, month=m).first()
    if not cm:
        cm = AcadClassMonth(class_id=c.id, month=m)
        db.add(cm)
    cm.days_open = len(open_days) or None
    db.commit()
    sq = f"&mode={mode}" + (f"&sid={_to_int(sid, 0)}" if by_subj else "")
    return RedirectResponse(f"/academic/attendance?cid={c.id}&month={m}{sq}&saved=1",
                            status_code=303)


@router.post("/academic/attendance/save")
async def attendance_save(request: Request, db: Session = Depends(get_db),
                          cid: str = Form(""), sid: str = Form(""), mode: str = Form("")):
    if not _att_ok(_scope(request, db), _to_int(cid, 0), mode, _to_int(sid, 0)):
        return _deny()
    if mode == 'subject':
        raise HTTPException(409, 'เวลาเรียนรายวิชาเปลี่ยนเป็นรายคาบแล้ว กรุณาเปิดหน้าเวลาเรียนใหม่ ข้อมูลรายวันเดิมยังอยู่ครบ')
    form = await request.form()
    c = db.get(AcadClass, _to_int(cid, 0))
    if not c:
        return RedirectResponse("/academic/attendance", status_code=303)
    by_subj = (mode == "subject")
    att_sid = (_to_int(sid, 0) or None) if by_subj else None
    subj_cond = (AcadAttendance.subject_id == att_sid) if att_sid else AcadAttendance.subject_id.is_(None)
    # วันเปิดเรียนรายเดือนของห้อง
    curm = {m.month: m for m in db.query(AcadClassMonth).filter_by(class_id=c.id).all()}
    cal_n = {m: len(d) for m, d in
             {r.month: parse_days_csv(r.days_csv)
              for r in db.query(AcadCalendar).filter_by(year=c.year).all()}.items()}
    for mnum, _ in TH_MONTHS:
        row = curm.get(mnum)
        if not row:
            row = AcadClassMonth(class_id=c.id, month=mnum)
            db.add(row)
        typed = _to_int(form.get(f"open_{mnum}", ""), None)
        # ตรงกับปฏิทิน = ปล่อยให้เดินตามปฏิทินต่อไป · ต่างจากปฏิทิน = ครูตั้งเอง
        row.days_open_manual = bool(typed is not None and cal_n.get(mnum) is not None
                                    and typed != cal_n[mnum])
        row.days_open = typed
    # รายคน: รายเดือน + ยอดรวม + ป่วย/ลา/ขาด
    sids = [s.id for s in c.students]
    cura = {}
    if sids:
        for a in (db.query(AcadAttendance)
                  .filter(AcadAttendance.acad_student_id.in_(sids), subj_cond).all()):
            cura[(a.acad_student_id, a.month)] = a
    cure = {e.acad_student_id: e for e in db.query(AcadEval).join(AcadStudent)
            .filter(AcadStudent.class_id == c.id).all()}
    db.flush()
    open_total = sum(class_open_days(db, c.id, c.year).values())
    for s in c.students:
        monthly = []
        for mnum, _ in TH_MONTHS:
            row = cura.get((s.id, mnum))
            if not row:
                row = AcadAttendance(acad_student_id=s.id, month=mnum, subject_id=att_sid)
                db.add(row)
            # เดือนที่เช็กชื่อรายวันไว้แล้ว ยอดมาจากการนับ marks - หน้าสรุปไม่ส่งช่องนั้นมา
            # (ถ้าเผลอทับ ตัวเลขบนหน้าจอจะไม่ตรงกับที่เอกสารใช้จริง)
            if row.id and (row.marks or "").strip(MARK_BLANK):
                if row.present is not None:
                    monthly.append(row.present)
                continue
            row.present = _to_int(form.get(f"p_{s.id}_{mnum}", ""), None)
            if row.present is not None:
                monthly.append(row.present)
        e = cure.get(s.id)
        if not e:
            e = AcadEval(acad_student_id=s.id)
            db.add(e)
        # วันเปิดเรียนรายคน: ปกติเดินตามยอดของห้อง (แก้ปฏิทินแล้วต้องขยับตาม)
        # ติดธง manual เฉพาะตอนครูพิมพ์เอง ซึ่งหน้าเว็บส่ง dmanual_<id> มาด้วย
        e.days_open_manual = bool(form.get(f"dmanual_{s.id}"))
        typed = _to_int(form.get(f"dopen_{s.id}", ""), None)
        e.days_open = (typed if e.days_open_manual and typed is not None
                       else (open_total or None))
        e.days_sick = _to_int(form.get(f"sick_{s.id}", ""), None)
        e.days_leave = _to_int(form.get(f"leave_{s.id}", ""), None)
        e.days_absent = _to_int(form.get(f"abs_{s.id}", ""), None)
        # มา(รวม) คิดฝั่งเซิร์ฟเวอร์ด้วย เผื่อ JS ไม่ทำงาน จะได้ไม่บันทึกเลขเก่าค้างไว้
        # ลำดับ: ผลรวมรายเดือน > วันเปิดเรียน ลบ ป่วย/ลา/ขาด > ค่าที่ส่งมา
        miss = sum(v for v in (e.days_sick, e.days_leave, e.days_absent) if v is not None)
        if monthly:
            e.days_present = sum(monthly)
        elif e.days_open:
            e.days_present = max(0, e.days_open - miss)
        else:
            e.days_present = _to_int(form.get(f"dpres_{s.id}", ""), None)
    db.commit()
    sq = f"&mode={mode}" + (f"&sid={_to_int(sid, 0)}" if by_subj else "")
    return RedirectResponse(f"/academic/attendance?cid={c.id}{sq}&saved=1" + ("" if by_subj else "&tab=sum&show=months"), status_code=303)


@router.post("/academic/attendance/fill-year")
async def attendance_fill_year(request: Request, db: Session = Depends(get_db),
                               cid: str = Form(""), sid: str = Form(""), mode: str = Form("")):
    """ทุกคนมาเรียนทุกวันทั้งปี: เขียนเครื่องหมาย "มา" รายวันให้ครบทุกวันเปิดเรียน
    (เดือนที่มีปฏิทิน) + เติมยอดรายเดือน/รายปีให้ครบ · ป่วย/ลา/ขาด = 0
    เดือนที่ยังไม่มีปฏิทินแต่ครูพิมพ์จำนวนวันเปิดเรียนไว้ ใช้จำนวนนั้นเป็นยอด "มา" """
    if not _att_ok(_scope(request, db), _to_int(cid, 0), mode, _to_int(sid, 0)):
        return _deny()
    if mode == 'subject':
        raise HTTPException(409, 'เวลาเรียนรายวิชาเปลี่ยนเป็นรายคาบแล้ว กรุณาเปิดหน้าเวลาเรียนใหม่ ข้อมูลรายวันเดิมยังอยู่ครบ')
    form = await request.form()
    c = db.get(AcadClass, _to_int(cid, 0))
    if not c:
        return RedirectResponse("/academic/attendance", status_code=303)
    by_subj = (mode == "subject")
    att_sid = (_to_int(sid, 0) or None) if by_subj else None
    subj_cond = (AcadAttendance.subject_id == att_sid) if att_sid else AcadAttendance.subject_id.is_(None)
    cal = {r.month: parse_days_csv(r.days_csv)
           for r in db.query(AcadCalendar).filter_by(year=c.year).all()}
    # จำนวนวันเปิดเรียนต่อเดือน: ใช้ปฏิทินก่อน ไม่มีก็ใช้ค่าที่ครูพิมพ์ในฟอร์ม
    # เติมได้ถึงวันนี้เท่านั้น (เดือนที่ยังไม่ถึงไม่แตะ) และไม่ทับวันที่เช็กไว้แล้ว เช่น ขาด/ลา
    nday, fill_days = {}, {}
    for mnum, _ in TH_MONTHS:
        days = cal.get(mnum) or []
        until = _mark_until(c.year, mnum)
        if days:
            nday[mnum] = len(days)
            fill_days[mnum] = [d for d in days if d <= until]
        elif not until:
            continue
        else:
            typed = _to_int(form.get(f"open_{mnum}", ""), None)
            if typed:
                nday[mnum] = typed
    # วันเปิดเรียนรายเดือนของห้อง
    curm = {m.month: m for m in db.query(AcadClassMonth).filter_by(class_id=c.id).all()}
    for mnum, n in nday.items():
        row = curm.get(mnum)
        if not row:
            row = AcadClassMonth(class_id=c.id, month=mnum)
            db.add(row)
        row.days_open = n
    # รายคน
    sids = [s.id for s in c.students]
    cura = {}
    if sids:
        for a in (db.query(AcadAttendance)
                  .filter(AcadAttendance.acad_student_id.in_(sids), subj_cond).all()):
            cura[(a.acad_student_id, a.month)] = a
    cure = {e.acad_student_id: e for e in db.query(AcadEval).join(AcadStudent)
            .filter(AcadStudent.class_id == c.id).all()}
    total = sum(nday.values())
    for s in c.students:
        tally = {"/": 0, "ป": 0, "ล": 0, "ข": 0}
        for mnum, n in nday.items():
            row = cura.get((s.id, mnum))
            if not row:
                row = AcadAttendance(acad_student_id=s.id, month=mnum, subject_id=att_sid)
                db.add(row)
            if mnum in fill_days:                    # เดือนมีปฏิทิน -> เติม "มา" เฉพาะวันที่ยังว่าง
                mk = parse_marks(row.marks)
                for d in fill_days[mnum]:
                    mk.setdefault(d, "/")
                row.marks = build_marks(mk)
                cnt = count_marks(row.marks)
                row.present = cnt["/"]
            else:
                cnt = {"/": n, "ป": 0, "ล": 0, "ข": 0}
                row.present = n
            for k in tally: tally[k] += cnt.get(k, 0)
        e = cure.get(s.id)
        if not e:
            e = AcadEval(acad_student_id=s.id)
            db.add(e)
        e.days_open = total or None
        e.days_present = tally["/"] or None
        e.days_sick, e.days_leave, e.days_absent = tally["ป"], tally["ล"], tally["ข"]
    db.commit()
    sq = f"&mode={mode}" + (f"&sid={_to_int(sid, 0)}" if by_subj else "")
    return RedirectResponse(f"/academic/attendance?cid={c.id}{sq}&saved=1" + ("" if by_subj else "&tab=sum&show=months"), status_code=303)


# ---------------- ตารางเรียน (ตั้งคาบ + กรอกเอง + ดูรายห้อง/รายครู + พิมพ์) ----------------
TT_DAYS = [(1, "จันทร์"), (2, "อังคาร"), (3, "พุธ"), (4, "พฤหัสบดี"), (5, "ศุกร์")]

_PERIOD_PRESET = [
    ("คาบ 1", "08:30-09:20", False), ("คาบ 2", "09:20-10:10", False),
    ("คาบ 3", "10:10-11:00", False), ("คาบ 4", "11:00-11:50", False),
    ("พักเที่ยง", "11:50-12:40", True),
    ("คาบ 5", "12:40-13:30", False), ("คาบ 6", "13:30-14:20", False),
    ("คาบ 7", "14:20-15:10", False), ("คาบ 8", "15:10-16:00", False),
]


def _tt_periods(db, year, section=None, level=None):
    from app.services.timetable_sections import periods
    return periods(db,year,section,level)


def _tt_teacher_name(db, class_id, subject_id):
    if not subject_id:
        return ""
    t = db.query(AcadTeaching).filter_by(class_id=class_id, subject_id=subject_id).first()
    return t.teacher.name if (t and t.teacher) else ""


def _tt_options(db, klass):
    """ตัวเลือกในช่องตาราง: วิชาของชั้นนี้ (s<id>) + กิจกรรม (n:ชื่อ) + โฮมรูม"""
    opts = []
    for s in (db.query(AcadSubject).filter_by(year=klass.year, level=klass.level)
              .order_by(AcadSubject.seq, AcadSubject.code).all()):
        opts.append((f"s{s.id}", f"{s.code + ' ' if s.code else ''}{s.name}"))
    for a in activities_for(klass.year, klass.level, db):
        opts.append((f"n:{a.name}", f"{a.name} (กิจกรรม)"))
    opts.append(("n:โฮมรูม", "โฮมรูม"))
    return opts


def _tt_cells(db, klass):
    """ตารางของห้องนี้ -> cells[day][period_id] = {sel, label, teacher}"""
    cells = {}
    for r in db.query(AcadTimetable).filter_by(class_id=klass.id).all():
        if r.blocked:
            sel, label, teacher = "x", "", ""
        elif r.subject_id:
            sel = f"s{r.subject_id}"
            label = (r.subject.name if r.subject else "")
            teacher = _tt_teacher_name(db, klass.id, r.subject_id)
        else:
            sel = f"n:{r.note}" if r.note else ""
            label = r.note or ""
            teacher = ""
        cells.setdefault(r.day, {})[r.period_id] = {"sel": sel, "label": label, "teacher": teacher,
                                                    "locked": bool(r.locked)}
    return cells


def _tt_subject_groups(db, klass):
    """วิชาของชั้นแสดงวิชาละครั้ง (มัธยมมีวิชาเดียวกัน 2 ภาค -> ตัดซ้ำด้วยรหัส/ชื่อ)
    คืน (subjects, group) group = {subject_id: id ของวิชาตัวแทน} ใช้นับคาบที่จัดแล้วรวมทั้ง 2 ภาค"""
    seen, subjects, group = {}, [], {}
    for s in (db.query(AcadSubject).filter_by(year=klass.year, level=klass.level)
              .order_by(AcadSubject.seq, AcadSubject.code).all()):
        key = (s.code or "").strip() or s.name
        if key not in seen:
            seen[key] = s.id
            subjects.append(s)
        group[s.id] = seen[key]
    return subjects, group


def _tt_plan(db, klass, subjects):
    """จำนวนคาบ/คาบคู่ที่ตั้งไว้ {sid: (คาบ, ชุดคาบคู่)} ยังไม่เคยตั้ง ใช้ชั่วโมง/ปี ÷ 40"""
    saved = {p.subject_id: (p.periods or 0, p.doubles or 0)
             for p in db.query(AcadTimetablePlan).filter_by(class_id=klass.id).all()}
    out = {}
    for s in subjects:
        dft = (s.hours // 40) if s.hours else 0
        out[s.id] = saved.get(s.id, (dft if dft > 0 else 1, 0))
    return out


def _tt_apply_form(db, c, form):
    """บันทึกช่องตาราง + ล็อกคาบ + จำนวนคาบที่ตั้งไว้ จากฟอร์มหน้าตารางเรียน (ใช้ทั้งปุ่มบันทึกและจัดอัตโนมัติ)"""
    periods = _tt_periods(db, c.year, level=c.level)
    cur = {(r.day, r.period_id): r for r in
           db.query(AcadTimetable).filter_by(class_id=c.id).all()}
    for d, _ in TT_DAYS:
        for p in periods:
            if p.is_break:
                continue
            key = f"cell_{d}_{p.id}"
            if key not in form:            # ฟอร์มที่ไม่มีช่องนี้ (เช่น เรียก API ตรง) ไม่แตะของเดิม
                continue
            val = (form.get(key, "") or "").strip()
            row = cur.get((d, p.id))
            if not val:
                if row:
                    db.delete(row)
                continue
            if not row:
                row = AcadTimetable(class_id=c.id, day=d, period_id=p.id)
                db.add(row)
            row.blocked = val == "x"
            if val == "x":                 # เว้นว่าง: ไม่ลงวิชา
                row.subject_id = None
                row.note = ""
            elif val.startswith("s"):
                row.subject_id = _to_int(val[1:], 0) or None
                row.note = ""
            elif val.startswith("n:"):
                row.subject_id = None
                row.note = val[2:]
            row.locked = form.get(f"lock_{d}_{p.id}") == "1"
    subjects, group = _tt_subject_groups(db, c)
    # ครูผู้สอนจากแผงตั้งค่า (t_<sid>) ตั้งให้วิชาเดียวกันทุกภาคที่ครูเดิมเป็นคนเดียวกัน (หรือยังไม่มีครู)
    teach = {t.subject_id: t for t in db.query(AcadTeaching).filter_by(class_id=c.id).all()}
    for s in subjects:
        key = f"t_{s.id}"
        if key not in form:
            continue
        new_tid = _to_int(form.get(key, ""), 0) or None
        old_tid = teach[s.id].teacher_id if s.id in teach else None
        if new_tid == old_tid:
            continue
        for sid in [x for x, g in group.items() if g == s.id]:
            row = teach.get(sid)
            if sid != s.id and row and row.teacher_id not in (None, old_tid):
                continue                    # ภาคอื่นที่ตั้งครูคนละคนไว้ ไม่แตะ
            if new_tid is None:
                if row:
                    db.delete(row)
            elif row:
                row.teacher_id = new_tid
            else:
                db.add(AcadTeaching(class_id=c.id, subject_id=sid, teacher_id=new_tid))
    plans = {p.subject_id: p for p in db.query(AcadTimetablePlan).filter_by(class_id=c.id).all()}
    for s in subjects:
        if f"n_{s.id}" not in form:
            continue
        n = max(0, min(20, _to_int(form.get(f"n_{s.id}", ""), 0)))
        k = max(0, min(n // 2, _to_int(form.get(f"d_{s.id}", ""), 0)))
        pl = plans.get(s.id)
        if not pl:
            pl = AcadTimetablePlan(class_id=c.id, subject_id=s.id)
            db.add(pl)
        pl.periods, pl.doubles = n, k
    db.flush()


def _period_gaps(periods, minutes=20):
    """ช่วงเวลาที่คาบติดกันเว้นห่างผิดปกติ (เช่น คาบ 2 จบ 10:10 แต่คาบถัดไปเริ่ม 11:50)
    คืน [(คาบก่อน, คาบถัดไป, นาทีที่ว่าง)] ไว้เตือนว่าอาจลืมใส่คาบ"""
    from app.services import timetable_sections as _ts
    out, prev = [], None
    for p in sorted(periods, key=lambda x: (x.seq or 0, x.id)):
        cur = _ts.interval(p.time_label)
        if cur and prev and prev[1] and cur[0] - prev[1][1] >= minutes:
            out.append((prev[0], p, cur[0] - prev[1][1]))
        prev = (p, cur) if cur else (p, None)
    return out


@router.get("/academic/timetable", response_class=HTMLResponse)
def timetable_page(request: Request, db: Session = Depends(get_db),
                   cid: int | None = None, year: int | None = None):
    y = year or _acad_year(db)
    sc = _scope(request, db)
    from app.services import timetable_sections as ts
    classes = _sorted_classes(db.query(AcadClass).filter_by(year=y).all())
    if sc.is_teacher:
        classes = [c for c in classes if c.id in sc.class_ids]
    c = db.get(AcadClass, cid) if cid else None
    if c and sc.is_teacher and c.id not in sc.class_ids:
        return _deny()
    if c:y=c.year
    split=ts.separated(db,y)
    selected_section=getattr(request.state,'period_section',None) or request.query_params.get('section')
    section=ts.section_for(db,y,c.level) if c else ('secondary' if split and selected_section=='secondary' else 'primary')
    periods=_tt_periods(db,y,section)
    classes=[x for x in _sorted_classes(db.query(AcadClass).filter_by(year=y).all()) if ts.section_for(db,y,x.level)==section and (not sc.is_teacher or x.id in sc.class_ids)]
    options = _tt_options(db, c) if c else []
    cells = _tt_cells(db, c) if c else {}
    subjects, subj_group = _tt_subject_groups(db, c) if c else ([], {})
    plan = _tt_plan(db, c, subjects) if c else {}
    has_undo = bool(c and db.get(AcadTimetableUndo, c.id))
    # ข้อมูลกันคาบซ้อน (เตือนสด ๆ ตอนกรอก): ครูของแต่ละวิชาในห้องนี้ + คาบที่ครูถูกจองในห้องอื่น
    subj_teacher, busy = {}, {}
    if c:
        for tt in db.query(AcadTeaching).filter_by(class_id=c.id).all():
            if tt.teacher_id and tt.teacher:
                subj_teacher[str(tt.subject_id)] = {"tid": str(tt.teacher_id), "name": tt.teacher.name}
        others = [x for x in db.query(AcadClass).filter_by(year=y).all() if x.id != c.id]
        oids = {x.id for x in others}
        labels = {x.id: _class_label(x) for x in others}
        tmap = {(t.class_id, t.subject_id): t.teacher_id for t in
                db.query(AcadTeaching).filter(AcadTeaching.class_id.in_(oids)).all() if t.teacher_id}
        if oids:
            for r in db.query(AcadTimetable).filter(AcadTimetable.class_id.in_(oids)).all():
                tid = tmap.get((r.class_id, r.subject_id))
                if not tid:
                    continue
                lbl = labels.get(r.class_id, "")
                if r.subject:
                    lbl += f" ({r.subject.name})"
                other_period=db.get(AcadPeriod,r.period_id)
                for p in periods:
                    if ts.overlaps(p,other_period):
                        key=f'{r.day}_{p.id}'
                        previous=busy.setdefault(str(tid),{}).get(key,'')
                        busy[str(tid)][key]=(previous+' / ' if previous else '')+lbl
    return templates.TemplateResponse("academic_timetable.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "days": TT_DAYS, "periods": periods, "classes": classes, "c": c,
        "options": options, "cells": cells, "class_label": _class_label,
        "can_edit": (not sc.is_teacher), "is_teacher": sc.is_teacher,
        "subj_teacher": subj_teacher, "busy": busy, "subjects": subjects,
        "subj_group": {str(k): str(v) for k, v in subj_group.items()},
        "subj_color": {str(s.id): i for i, s in enumerate(subjects)},
        "plan": plan, "has_undo": has_undo,
        "teachers": (db.query(Person).filter_by(active=True).order_by(Person.name).all() if c and not sc.is_teacher else []),
        "separated":split,"section":section,
        "period_error":getattr(request.state,'period_error',''),
        "period_entered":getattr(request.state,'period_entered',{}),
        "term_label": term_label,
        "period_gaps": _period_gaps(periods),
        "today_wd": _today_wd(),
        "opt_names": ({f"s{x.id}": x.name for x in db.query(AcadSubject).filter_by(year=c.year, level=c.level).all()} if c else {}),
    })


@router.post('/academic/timetable/separate')
def timetable_separate(request: Request, year: int = Form(...), db: Session = Depends(get_db)):
    if _scope(request,db).is_teacher:return _deny()
    from app.services.timetable_sections import enable
    enable(db,year);db.commit()
    return RedirectResponse(f'/academic/timetable?year={year}&section=secondary',303)


@router.post("/academic/timetable/periods/preset")
def timetable_periods_preset(request: Request, db: Session = Depends(get_db), year: str = Form(""), section: str = Form("primary")):
    if _scope(request, db).is_teacher:
        return _deny()
    y = _to_int(year, 0) or _acad_year(db)
    from app.services.timetable_sections import separated
    section='secondary' if section=='secondary' and separated(db,y) else 'primary'
    if not _tt_periods(db, y, section):
        for i, (name, tlabel, brk) in enumerate(_PERIOD_PRESET):
            db.add(AcadPeriod(year=y, school_section=section, seq=i + 1, name=name, time_label=tlabel, is_break=brk))
        db.commit()
    return RedirectResponse(f"/academic/timetable?year={y}&section={section}", status_code=303)


@router.post("/academic/timetable/periods/save")
async def timetable_periods_save(request: Request, db: Session = Depends(get_db), year: str = Form(""), section: str = Form("primary")):
    if _scope(request, db).is_teacher:
        return _deny()
    form = await request.form()
    y = _to_int(year, 0) or _acad_year(db)
    from app.services.timetable_sections import separated
    section='secondary' if section=='secondary' and separated(db,y) else 'primary'
    from app.services.timetable_sections import interval
    from urllib.parse import urlencode
    from app.models import SubstituteAssignment
    proposed=[]
    error=''
    for p in _tt_periods(db,y,section):
        deleting=bool(form.get(f'del_{p.id}'))
        becoming_break=bool(form.get(f'break_{p.id}')) and not p.is_break
        if (deleting or becoming_break) and (db.query(AcadTimetable).filter_by(period_id=p.id).first() or db.query(SubstituteAssignment).filter_by(period_id=p.id).first()):
            error=f'คาบนี้มีตารางเรียนหรือสอนแทนใช้อยู่: {p.name} ({p.time_label}) กรุณาย้ายวิชาในคาบนี้ไปคาบอื่นและบันทึกตารางของห้องที่เกี่ยวข้องก่อน แล้วจึงเปลี่ยนเป็นพักหรือลบคาบ'
        if not deleting:proposed.append(form.get(f'time_{p.id}','').strip())
    if form.get('new_name','').strip():proposed.append(form.get('new_time','').strip())
    ranges=[interval(t) for t in proposed]
    if any(t and not interval(t) for t in proposed) or (separated(db,y) and any(r is None for r in ranges)):
        error='กรอกเวลาเริ่ม–สิ้นสุดให้ครบ เช่น 08:30-09:20 เพื่อใช้ตรวจครูสอนซ้อน'
    if any(a and b and max(a[0],b[0])<min(a[1],b[1]) for i,a in enumerate(ranges) for b in ranges[i+1:]):
        error='เวลาเรียนหรือเวลาพักในระดับเดียวกันซ้อนกัน กรุณาตรวจเวลาแต่ละคาบ'
    if error:
        request.state.period_error=error
        request.state.period_entered=dict(form)
        request.state.period_section=section
        return timetable_page(request,db,cid=_to_int(form.get('period_cid'),0) or None,year=y)
    for p in _tt_periods(db, y, section):
        if form.get(f"del_{p.id}"):
            db.delete(p)
            continue
        p.name = (form.get(f"name_{p.id}", "") or "").strip() or p.name
        p.time_label = (form.get(f"time_{p.id}", "") or "").strip()
        p.is_break = bool(form.get(f"break_{p.id}"))
        p.seq = _to_int(form.get(f"seq_{p.id}", ""), p.seq)
    nm = (form.get("new_name", "") or "").strip()
    if nm:
        n = len(_tt_periods(db, y, section))
        db.add(AcadPeriod(year=y, school_section=section, seq=n + 1, name=nm,
                          time_label=(form.get("new_time", "") or "").strip(),
                          is_break=bool(form.get("new_break"))))
    db.commit()
    cid=_to_int(form.get('period_cid'),0)
    return RedirectResponse(f"/academic/timetable?year={y}&section={section}&psaved=1"+(f'&cid={cid}' if cid else '')+'#period-editor', status_code=303)


@router.post("/academic/timetable/save")
async def timetable_save(request: Request, db: Session = Depends(get_db), cid: str = Form("")):
    if _scope(request, db).is_teacher:
        return _deny()
    form = await request.form()
    c = db.get(AcadClass, _to_int(cid, 0))
    if not c:
        return RedirectResponse("/academic/timetable", status_code=303)
    _tt_apply_form(db, c, form)
    db.commit()
    return RedirectResponse(f"/academic/timetable?cid={c.id}&saved=1", status_code=303)


def _auto_schedule(db, klass, counts, clear, doubles=None, opts=None):
    """จัดตารางอัตโนมัติ (greedy): เติมวิชาตามจำนวนคาบ/สัปดาห์ ลงช่องว่าง
    - ไม่ทับช่องที่กรอกมือไว้ (ถ้าไม่ติ๊กล้าง) · หลบครูซ้อนกับห้องอื่น + ในห้องเดียวกัน
    - doubles {sid: จำนวนชุด} = คาบคู่ จัดก่อน: 2 คาบติดกันวันเดียวกัน ไม่คร่อมคาบพัก ครูว่างทั้งคู่
      ชุดที่หาที่ลงไม่ได้ แตกเป็นคาบเดี่ยว 2 คาบแทน (นับใน split)
    - opts: spread (กระจายให้วันที่ยังมีคาบน้อยก่อน), same_day (เลี่ยงวิชาเดียวกันวันเดียวกัน),
      use_doubles (ใช้คาบคู่), keep_locked (ล้างตารางแต่เก็บช่องที่ล็อกไว้) ไม่ส่ง = เปิดทุกข้อ
    - counts = คาบที่ต้องการทั้งหมดต่อวิชา ระบบหักคาบที่มีอยู่แล้วในตาราง (ที่ไม่ถูกล้าง) ให้เอง
    - กระจายไม่ให้วิชาเดียวซ้ำวันเดียวกันถ้าเลี่ยงได้ · คืน (จัดได้, จัดไม่ได้, คาบคู่ที่ต้องแยก)"""
    from collections import Counter
    o = {"spread": True, "same_day": True, "use_doubles": True, "keep_locked": True, **(opts or {})}
    doubles = (doubles or {}) if o["use_doubles"] else {}
    full = _tt_periods(db, klass.year, level=klass.level)        # รวมคาบพัก ใช้ดูว่าคาบติดกันจริงไหม
    periods = [p for p in full if not p.is_break]
    order = {p.id: i for i, p in enumerate(full)}
    pairs = [(full[i].id, full[i + 1].id) for i in range(len(full) - 1)
             if not full[i].is_break and not full[i + 1].is_break]
    from app.services.timetable_sections import overlaps
    all_periods={p.id:p for p in _tt_periods(db,klass.year)}
    all_slots = [(d, p.id) for d, _ in TT_DAYS for p in periods]
    existing = {(r.day, r.period_id): r for r in
                db.query(AcadTimetable).filter_by(class_id=klass.id).all()}
    if clear:
        for k, r in list(existing.items()):
            # เก็บช่องล็อก เว้นว่าง และกิจกรรม/โฮมรูม (ไม่มีวิชา) ไว้ ล้างเฉพาะวิชา
            if not ((o["keep_locked"] and r.locked) or r.blocked or not r.subject_id):
                db.delete(r)
                del existing[k]
    free = [s for s in all_slots if s not in existing]
    # คาบที่มีอยู่แล้วในตาราง นับรวมกับที่ต้องการ (นับรวมวิชาเดียวกันต่างภาค)
    _, group = _tt_subject_groups(db, klass)
    have = Counter(group.get(r.subject_id, r.subject_id) for r in existing.values() if r.subject_id)
    counts = {sid: max(0, n - have.get(sid, 0)) for sid, n in counts.items()}
    day_load = Counter(d for (d, _) in existing)
    subj_day = set()
    # ครูของวิชาในห้องนี้
    my_teacher = {t.subject_id: t.teacher_id for t in
                  db.query(AcadTeaching).filter_by(class_id=klass.id).all() if t.teacher_id}
    # ครูที่ถูกจอง (ห้องอื่นปีเดียวกัน + ช่องที่กรอกมือไว้ในห้องนี้)
    others = [x for x in db.query(AcadClass).filter_by(year=klass.year).all() if x.id != klass.id]
    oids = {x.id for x in others}
    busy = set()
    if oids:
        tmap = {(t.class_id, t.subject_id): t.teacher_id for t in
                db.query(AcadTeaching).filter(AcadTeaching.class_id.in_(oids)).all() if t.teacher_id}
        for r in db.query(AcadTimetable).filter(AcadTimetable.class_id.in_(oids)).all():
            tid = tmap.get((r.class_id, r.subject_id))
            if tid:
                busy.add((tid, r.day, r.period_id))
    for (d, pid), r in existing.items():
        tid = my_teacher.get(r.subject_id)
        if tid:
            busy.add((tid, d, pid))

    def teacher_free(tid, d, pid):
        return tid is None or not any(t == tid and day == d and overlaps(all_periods.get(p), all_periods.get(pid))
                                      for t, day, p in busy)

    def put(sid, tid, d, pid):
        db.add(AcadTimetable(class_id=klass.id, day=d, period_id=pid, subject_id=sid))
        free.remove((d, pid))
        if tid:
            busy.add((tid, d, pid))
        subj_day.add((sid, d))
        day_load[d] += 1

    def day_key(sid, d):
        return (o["same_day"] and (sid, d) in subj_day, day_load[d] if o["spread"] else 0)

    for (d, _), r in existing.items():
        if r.subject_id:
            subj_day.add((group.get(r.subject_id, r.subject_id), d))

    tload = Counter(t for (t, _, _) in busy)
    placed = unplaced = split = 0
    singles = dict(counts)
    # คาบคู่ก่อน (ต้องการช่องติดกัน หายากกว่า)
    dbl = []
    for sid, k in doubles.items():
        k = max(0, min(k, counts.get(sid, 0) // 2))
        dbl += [sid] * k
        singles[sid] = counts.get(sid, 0) - 2 * k
    dbl.sort(key=lambda sid: -tload.get(my_teacher.get(sid), 0))
    for sid in dbl:
        tid = my_teacher.get(sid)
        fs = set(free)
        cands = [(d, a, b) for d, _ in TT_DAYS for a, b in pairs
                 if (d, a) in fs and (d, b) in fs and teacher_free(tid, d, a) and teacher_free(tid, d, b)]
        if not cands:
            singles[sid] = singles.get(sid, 0) + 2
            split += 1
            continue
        cands.sort(key=lambda c: (*day_key(sid, c[0]), order[c[1]], c[0]))
        d, a, b = cands[0]
        put(sid, tid, d, a)
        put(sid, tid, d, b)
        placed += 2
    # คาบเดี่ยว: เรียงวิชาที่ครูงานแน่นก่อน (จัดยากก่อน)
    demands = []
    for sid, cnt in singles.items():
        demands += [sid] * max(0, cnt)
    demands.sort(key=lambda sid: -tload.get(my_teacher.get(sid), 0))
    for sid in demands:
        tid = my_teacher.get(sid)
        cands = [s for s in free if teacher_free(tid, s[0], s[1])]
        if not cands:
            unplaced += 1
            continue
        # เลี่ยงวันที่มีวิชานี้แล้ว -> เรียงคาบต้น ๆ ก่อน
        cands.sort(key=lambda s: (*day_key(sid, s[0]), order[s[1]], s[0]))
        put(sid, tid, *cands[0])
        placed += 1
    db.commit()
    return placed, unplaced, split


@router.post("/academic/timetable/auto")
async def timetable_auto(request: Request, db: Session = Depends(get_db), cid: str = Form("")):
    if _scope(request, db).is_teacher:
        return _deny()
    form = await request.form()
    c = db.get(AcadClass, _to_int(cid, 0))
    if not c:
        return RedirectResponse("/academic/timetable", status_code=303)
    import json
    _tt_apply_form(db, c, form)             # เก็บที่กรอก/ล็อกไว้ก่อน ไม่ให้หายตอนกดจัด
    # เก็บตารางก่อนจัดไว้กดย้อนกลับ
    snap = [{"day": r.day, "period_id": r.period_id, "subject_id": r.subject_id, "note": r.note or "",
             "locked": bool(r.locked), "blocked": bool(r.blocked)} for r in db.query(AcadTimetable).filter_by(class_id=c.id).all()]
    u = db.get(AcadTimetableUndo, c.id) or AcadTimetableUndo(class_id=c.id)
    u.data, u.created_at = json.dumps(snap, ensure_ascii=False), datetime.utcnow()
    db.add(u)
    counts, doubles = {}, {}
    subjects, _ = _tt_subject_groups(db, c)
    for s in subjects:
        n = _to_int(form.get(f"n_{s.id}", ""), 0)
        if n > 0:
            counts[s.id] = n
            k = _to_int(form.get(f"d_{s.id}", ""), 0)
            if k > 0:
                doubles[s.id] = min(k, n // 2)
    opts = {k: bool(form.get(f"opt_{k}")) for k in ("spread", "same_day", "use_doubles", "keep_locked")}
    placed, unplaced, split = _auto_schedule(db, c, counts, bool(form.get("clear")), doubles, opts)
    return RedirectResponse(
        f"/academic/timetable?cid={c.id}&auto={placed}&un={unplaced}&split={split}", status_code=303)


@router.post("/academic/timetable/undo")
def timetable_undo(request: Request, db: Session = Depends(get_db), cid: str = Form("")):
    """ย้อนตารางกลับเป็นก่อนกดจัดอัตโนมัติครั้งล่าสุด (ใช้ได้ครั้งเดียว)"""
    import json
    if _scope(request, db).is_teacher:
        return _deny()
    c = db.get(AcadClass, _to_int(cid, 0))
    u = db.get(AcadTimetableUndo, c.id) if c else None
    if not u:
        return RedirectResponse(f"/academic/timetable?cid={c.id if c else ''}", status_code=303)
    db.query(AcadTimetable).filter_by(class_id=c.id).delete()
    for x in json.loads(u.data or "[]"):
        db.add(AcadTimetable(class_id=c.id, day=x["day"], period_id=x["period_id"], subject_id=x.get("subject_id"),
                             note=x.get("note", ""), locked=bool(x.get("locked")), blocked=bool(x.get("blocked"))))
    db.delete(u)
    db.commit()
    return RedirectResponse(f"/academic/timetable?cid={c.id}&undone=1", status_code=303)


@router.get("/academic/timetable/teacher", response_class=HTMLResponse)
def timetable_teacher_page(request: Request, db: Session = Depends(get_db),
                           pid: int | None = None, year: int | None = None):
    y = year or _acad_year(db)
    sc = _scope(request, db)
    teachers = db.query(Person).filter_by(active=True).order_by(Person.name).all()
    if sc.is_teacher:                       # ครูดูได้แค่ตารางตัวเอง
        pid = sc.pid
    person = db.get(Person, pid) if pid else None
    periods = _tt_periods(db, y)
    class_ids = {x.id for x in db.query(AcadClass).filter_by(year=y).all()}
    from app.services.timetable_sections import separated as timetable_separated
    tgrid, clashes = {}, []
    clash_slots=set()
    if person:
        pairs = {(t.class_id, t.subject_id) for t in
                 db.query(AcadTeaching).filter_by(teacher_id=person.id).all()}
        for r in db.query(AcadTimetable).all():
            if r.class_id in class_ids and (r.class_id, r.subject_id) in pairs:
                c = db.get(AcadClass, r.class_id)
                slot = tgrid.setdefault(r.day, {}).setdefault(r.period_id, [])
                slot.append({"class": _class_label(c),
                             "subject": (r.subject.name if r.subject else "")})
        from app.services.timetable_sections import overlaps
        for d, byp in tgrid.items():
            for p_id, lst in byp.items():
                if len(lst) > 1 or any(other!=p_id and overlaps(db.get(AcadPeriod,p_id),db.get(AcadPeriod,other)) for other in byp):
                    clash_slots.add((d,p_id))
                    clashes.append({"day": dict(TT_DAYS).get(d, d), "n": len(lst)})
    # ประถม/มัธยมแยกโครงคาบ: รวมเป็นตารางเดียว คาบที่เวลาตรงกันอยู่คอลัมน์เดียวกัน เวลาต่างกันแยกคอลัมน์ เรียงตามเวลา
    from app.services.timetable_sections import merged_columns
    groups = [("", merged_columns(periods))]
    return templates.TemplateResponse("academic_timetable_teacher.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "days": TT_DAYS, "periods": periods, "groups": groups, "teachers": teachers, "person": person,
        "tgrid": tgrid, "clashes": clashes, "is_teacher": sc.is_teacher,
        "clash_slots":clash_slots, "separated":timetable_separated(db,y),
    })


@router.get("/academic/timetable/class.docx")
def timetable_class_docx(cid: int, request: Request, db: Session = Depends(get_db)):
    from app.services.acad_doc import render_timetable_class
    c = db.get(AcadClass, cid)
    if not c:
        return RedirectResponse("/academic/timetable", status_code=303)
    if not _scope(request, db).can_class(cid):
        return _deny()
    return serve_generated(render_timetable_class(get_school(db), c, db), _DOCX)


@router.get("/academic/timetable/teacher.docx")
def timetable_teacher_docx(pid: int, request: Request, db: Session = Depends(get_db),
                           year: int | None = None):
    from app.services.acad_doc import render_timetable_teacher
    sc = _scope(request, db)
    if sc.is_teacher and pid != sc.pid:
        return _deny()
    person = db.get(Person, pid)
    if not person:
        return RedirectResponse("/academic/timetable/teacher", status_code=303)
    y = year or _acad_year(db)
    return serve_generated(render_timetable_teacher(get_school(db), person, db, y), _DOCX)


# ---------------- เอกสาร ----------------
@router.get("/academic/classes/{cid}/pp5.docx")
def pp5_docx(cid: int, request: Request, sid: int = 0, db: Session = Depends(get_db)):
    from app.services.acad_doc import render_pp5
    c, subj = db.get(AcadClass, cid), db.get(AcadSubject, sid)
    if not c or not subj:
        return RedirectResponse("/academic/grades", status_code=303)
    if not _scope(request, db).can_teach(cid, sid):
        return _deny()
    return serve_generated(render_pp5(get_school(db), c, subj, db), _DOCX)


@router.get("/academic/classes/{cid}/pp5-book.docx")
def pp5_book_docx(cid: int, request: Request, term: int = 0, db: Session = Depends(get_db)):
    """ปพ.5 ทั้งเล่ม · มัธยมส่ง ?term=1/2 (เล่มรายภาค) · ประถมไม่ต้องส่ง"""
    from app.services.acad_doc import render_pp5_book
    c = db.get(AcadClass, cid)
    if not c:
        return RedirectResponse("/academic/classes", status_code=303)
    if not _scope(request, db).can_homeroom(cid):
        return _deny()
    return serve_generated(render_pp5_book(get_school(db), c, db, term=term), _DOCX)


@router.get("/academic/student/{aid}/pp6.docx")
def pp6_docx(aid: int, request: Request, db: Session = Depends(get_db)):
    from app.services.acad_doc import render_pp6
    s = db.get(AcadStudent, aid)
    if not s:
        return RedirectResponse("/academic/classes", status_code=303)
    if not _scope(request, db).can_homeroom(s.class_id):
        return _deny()
    return serve_generated(render_pp6(get_school(db), s, db), _DOCX)


@router.get("/academic/pp7", response_class=HTMLResponse)
def pp7_hub(request: Request, db: Session = Depends(get_db), year: int | None = None,
            cid: int | None = None, q: str = ""):
    """หน้ารวม ปพ.7 (ใบรับรองผลการศึกษา) เดิมต้องเข้าไปหาในหน้าห้องเรียนแต่ละห้องเท่านั้น
    เลือกห้อง หรือค้นชื่อนักเรียนข้ามห้อง แล้วกดออกใบรับรอง · ครูเห็นเฉพาะห้องที่เป็นครูประจำชั้น"""
    from app.models import AcadCertificate
    y = year or _acad_year(db)
    sc = _scope(request, db)
    classes = [k for k in _sorted_classes(db.query(AcadClass).filter_by(year=y).all()) if sc.can_homeroom(k.id)]
    allowed = {k.id for k in classes}
    q = (q or "").strip()
    c = db.get(AcadClass, cid) if cid and cid in allowed else None
    if not c and not q and len(classes) == 1:
        c = classes[0]
    if q:
        students = [st for k in classes for st in k.students if q in (st.name or "") or q == (st.student_no or "")]
    elif c:
        students = list(c.students)
    else:
        students = []
    students.sort(key=lambda st: (_class_label(st.klass), st.seq or 999, st.name))
    ids = [st.id for st in students]
    certs = {}
    if ids:
        for cert in (db.query(AcadCertificate).filter(AcadCertificate.acad_student_id.in_(ids))
                     .order_by(AcadCertificate.id.desc())):
            certs.setdefault(cert.acad_student_id, []).append(cert)
    recent = []
    if allowed:
        sub = db.query(AcadStudent.id).filter(AcadStudent.class_id.in_(allowed))
        recent = (db.query(AcadCertificate).filter(AcadCertificate.acad_student_id.in_(sub))
                  .order_by(AcadCertificate.id.desc()).limit(10).all())
    return templates.TemplateResponse("academic_pp7_hub.html", {
        "request": request, "school": get_school(db), "year": y, "years": _years(db, y),
        "classes": classes, "c": c, "q": q, "students": students, "certs": certs,
        "recent": [dict(id=r.id, number=r.number, at=r.created_at, aid=r.acad_student_id,
                        name=json.loads(r.payload).get("name", "")) for r in recent],
        "class_label": _class_label,
    })


@router.get('/academic/student/{aid}/pp7')
def pp7_page(aid:int,request:Request,start:int|None=None,end:int|None=None,term:int=0,db:Session=Depends(get_db)):
    from app.services.pp7 import history
    from app.services.subsidy import fingerprint
    from app.models import AcadCertificate
    s=db.get(AcadStudent,aid)
    if not s:raise HTTPException(404,'ไม่พบนักเรียน')
    scope=_scope(request,db)
    if not scope.can_homeroom(s.class_id):return _deny()
    start=start or s.klass.year;end=end or s.klass.year
    try:groups,warnings,records=history(db,s,start,end,term)
    except ValueError as e:raise HTTPException(400,str(e))
    if any(not scope.can_homeroom(r.class_id) for r in records):return _deny()
    central=db.get(Student,s.student_id) if s.student_id else None
    return templates.TemplateResponse('academic_pp7.html',dict(request=request,s=s,start=start,end=end,term=term,groups=groups,warnings=warnings,
        central=central,school=get_school(db),today=be_date_input(datetime.now()),source_token=fingerprint([groups,warnings]),
        certificates=db.query(AcadCertificate).filter_by(acad_student_id=aid).order_by(AcadCertificate.id.desc()).all()))


@router.post('/academic/student/{aid}/pp7')
async def pp7_issue(aid:int,request:Request,db:Session=Depends(get_db)):
    from app.services.pp7 import history
    from app.services.subsidy import fingerprint
    from app.models import AcadCertificate
    from app.thai_utils import thai_date
    from sqlalchemy.exc import IntegrityError
    s=db.get(AcadStudent,aid)
    if not s:raise HTTPException(404,'ไม่พบนักเรียน')
    scope=_scope(request,db)
    if not scope.can_homeroom(s.class_id):return _deny()
    f=await request.form()
    def pp7_warning(message):
        page=pp7_page(aid,request,locals_start,locals_end,locals_term,db)
        if not hasattr(page,'context'):return page
        page.context.update(form_values=dict(f),form_warning=message)
        return templates.TemplateResponse('academic_pp7.html',page.context)
    locals_start=s.klass.year;locals_end=s.klass.year;locals_term=0
    try:
        start,end=int(f.get('start')),int(f.get('end'))
        term=int(f.get('term',0))
        locals_start,locals_end,locals_term=start,end,term
        groups,warnings,records=history(db,s,start,end,term)
        if any(not scope.can_homeroom(r.class_id) for r in records):return _deny()
        if f.get('source_token')!=fingerprint([groups,warnings]):raise ValueError('ผลการเรียนเปลี่ยนแล้ว กรุณาเปิดหน้าตรวจข้อมูลใหม่ก่อนออกใบรับรอง')
        if not groups:raise ValueError('ยังไม่มีรายวิชาให้ออกใบรับรอง')
        if warnings and f.get('accept_incomplete')!='1':raise ValueError('ข้อมูลยังไม่ครบ กรุณาตรวจคำเตือนและยืนยันการออกเฉพาะข้อมูลที่มี')
        number=str(f.get('number','')).strip();registrar=str(f.get('registrar','')).strip()
        if not number or len(number)>80 or not registrar:raise ValueError('กรอกเลขที่ใบรับรองและนายทะเบียน')
        issued=parse_be_date(f.get('issued',''));days=int(f.get('valid_days',30))
        if not issued or not 1<=days<=365:raise ValueError('วันที่หรืออายุใบรับรองไม่ถูกต้อง')
        school=get_school(db)
        from app.services.pp7 import save_term_hours
        save_term_hours(db,groups,f)
        groups,warnings,records=history(db,s,start,end,term)
        payload=dict(number=number,school=school.name or '',name=s.name,student_no=s.student_no or '',
            start=start,end=end,term=term,groups=groups,warnings=warnings,class_ids=[r.class_id for r in records],issued=thai_date(issued),valid_days=days,
            status=f"เป็นนักเรียนชั้น {s.klass.level} ห้อง {s.klass.room or '-'} ปีการศึกษา {s.klass.year}",
            registrar=registrar,director=school.director_name or '',
            **{k:str(f.get(k,'')).strip()[:200] for k in ('id_card','birthdate','father','mother')})
        certificate=AcadCertificate(acad_student_id=aid,number=number,payload=json.dumps(payload,ensure_ascii=False))
        db.add(certificate);db.commit()
    except (ValueError,TypeError) as e:
        db.rollback();return pp7_warning(str(e))
    except IntegrityError:
        db.rollback();return pp7_warning('เลขที่ใบรับรองนี้มีแล้ว กรุณาใช้เลขใหม่ หรือดาวน์โหลดฉบับเดิมจากประวัติด้านล่าง')
    return RedirectResponse(f'/academic/student/{aid}/pp7?start={start}&end={end}&term={term}&issued=1',303)


@router.get('/academic/pp7/{certificate_id}.docx')
def pp7_download(certificate_id:int,request:Request,db:Session=Depends(get_db)):
    from app.models import AcadCertificate
    from app.services.pp7 import render
    from app.database import get_data_dir
    c=db.get(AcadCertificate,certificate_id)
    if not c:raise HTTPException(404,'ไม่พบใบรับรอง')
    s=db.get(AcadStudent,c.acad_student_id)
    if not s or not _scope(request,db).can_homeroom(s.class_id):return _deny()
    payload=json.loads(c.payload)
    if any(not _scope(request,db).can_homeroom(cid) for cid in payload.get('class_ids',[])):return _deny()
    out=get_data_dir()/'documents';out.mkdir(exist_ok=True)
    return serve_generated(render(payload,out/f'pp7_{c.id}.docx'),_DOCX)


@router.post('/academic/pp7/{certificate_id}/delete')
def pp7_delete(certificate_id:int,request:Request,db:Session=Depends(get_db)):
    from app.models import AcadCertificate
    from app.database import get_data_dir
    c=db.get(AcadCertificate,certificate_id)
    if not c:raise HTTPException(404,'ไม่พบใบรับรอง')
    s=db.get(AcadStudent,c.acad_student_id)
    scope=_scope(request,db)
    if not s or not scope.can_homeroom(s.class_id):return _deny()
    payload=json.loads(c.payload)
    if any(not scope.can_homeroom(cid) for cid in payload.get('class_ids',[])):return _deny()
    aid=s.id
    (get_data_dir()/'documents'/f'pp7_{c.id}.docx').unlink(missing_ok=True)
    db.delete(c);db.commit()
    return RedirectResponse(f'/academic/student/{aid}/pp7?deleted=1',303)


@router.get("/academic/classes/{cid}/pp6-all.docx")
def pp6_all_docx(cid: int, request: Request, db: Session = Depends(get_db)):
    from app.services.acad_doc import render_pp6_class
    c = db.get(AcadClass, cid)
    if not c:
        return RedirectResponse("/academic/classes", status_code=303)
    if not _scope(request, db).can_homeroom(cid):
        return _deny()
    return serve_generated(render_pp6_class(get_school(db), c, db), _DOCX)


@router.get("/academic/attendance/month.docx")
def attendance_month_docx(request: Request, cid: int, month: int,
                          db: Session = Depends(get_db), mode: str = "overall", sid: int = 0):
    """พิมพ์เวลาเรียนรายวันของเดือนนั้น (แนวนอน + สรุปรวมท้าย)"""
    from app.services.acad_doc import render_attendance_month
    c = db.get(AcadClass, cid)
    if not c or month not in dict(TH_MONTHS):
        return RedirectResponse("/academic/attendance", status_code=303)
    if not _att_ok(_scope(request, db), cid, mode, sid):
        return _deny()
    subject = db.get(AcadSubject, sid) if (mode == "subject" and sid) else None
    if subject:
        from app.routers.academic_lessons import access
        from app.services.academic_lessons import plan_for
        from app.services.acad_doc import render_lesson_attendance
        access(request, db, cid, sid)
        if plan_for(db, cid, sid):
            return serve_generated(render_lesson_attendance(get_school(db), c, subject, db, month=month), _DOCX)
    return serve_generated(
        render_attendance_month(get_school(db), c, db, month, subject=subject), _DOCX)


@router.get("/academic/attendance/term.docx")
def attendance_term_docx(request: Request, cid: int, term: int,
                         db: Session = Depends(get_db), mode: str = "overall", sid: int = 0):
    """พิมพ์เวลาเรียนทั้งภาคเรียน (รวมทุกเดือนของภาคนั้น คนละหน้า)"""
    from app.services.acad_doc import render_attendance_term
    c = db.get(AcadClass, cid)
    if not c or term not in (1, 2):
        return RedirectResponse("/academic/attendance", status_code=303)
    if not _att_ok(_scope(request, db), cid, mode, sid):
        return _deny()
    subject = db.get(AcadSubject, sid) if (mode == "subject" and sid) else None
    if subject:
        from app.routers.academic_lessons import access
        from app.services.academic_lessons import plan_for
        from app.services.acad_doc import render_lesson_attendance
        access(request, db, cid, sid)
        if plan_for(db, cid, sid):
            return serve_generated(render_lesson_attendance(get_school(db), c, subject, db, term=term), _DOCX)
    return serve_generated(
        render_attendance_term(get_school(db), c, db, term, subject=subject), _DOCX)


from app.routers.academic_lessons import router as lesson_router
router.include_router(lesson_router)


@router.post('/settings/calendar/events/save')
@router.post('/academic/calendar/events/save')
async def school_event_save(request: Request, db: Session = Depends(get_db)):
    from app.services import school_events as ev
    from app.models import SchoolEvent
    from sqlalchemy import update
    if not ev.editable(request,db):raise HTTPException(403,'ไม่มีสิทธิ์แก้ไขกิจกรรมโรงเรียน')
    form=await request.form();eid=_to_int(form.get('event_id'),0)
    row=db.get(SchoolEvent,eid) if eid else None
    if eid and not row:raise HTTPException(404,'ไม่พบกิจกรรม')
    try:
        data=ev.validate(form,db)
        if row:
            if row.year!=data['year']:raise ValueError('แก้กิจกรรมในปีการศึกษาเดิมเท่านั้น')
            version=_to_int(form.get('version'),0)
            changed=db.execute(update(SchoolEvent).where(SchoolEvent.id==eid,SchoolEvent.version==version).values(**data,version=version+1))
            if changed.rowcount!=1:raise ValueError('กิจกรรมนี้ถูกแก้ไขแล้ว กรุณาเปิดข้อมูลล่าสุดก่อนบันทึกอีกครั้ง')
        else:
            row=SchoolEvent(**data,created_by=request.session.get('uid'));db.add(row);db.flush();eid=row.id
        db.commit()
    except ValueError as exc:
        db.rollback()
        y=_to_int(form.get('year'),_acad_year(db))
        if not 2500<=y<=2800:y=_acad_year(db)
        request.state.school_event_form={**dict(form),'levels':form.getlist('levels'),'classes':form.getlist('classes')}
        request.state.school_event_error=str(exc)
        response=calendar_page(request,db,year=y,event=eid or None)
        response.status_code=400
        return response
    base='/academic/calendar' if request.url.path.startswith('/academic/') else '/settings/calendar'
    return RedirectResponse(f'{base}?year={data["year"]}&month={data["start_at"].month}&event={eid}&saved_event=1',303)


@router.post('/settings/calendar/events/{eid}/delete')
@router.post('/academic/calendar/events/{eid}/delete')
async def school_event_delete(eid: int,request: Request,db: Session = Depends(get_db)):
    from app.services import school_events as ev
    from app.models import SchoolEvent
    from sqlalchemy import delete
    if not ev.editable(request,db):raise HTTPException(403,'ไม่มีสิทธิ์ลบกิจกรรมโรงเรียน')
    row=db.get(SchoolEvent,eid)
    if not row:raise HTTPException(404,'ไม่พบกิจกรรม')
    form=await request.form();y=row.year;month=row.start_at.month
    result=db.execute(delete(SchoolEvent).where(SchoolEvent.id==eid,SchoolEvent.version==_to_int(form.get('version'),0)))
    if result.rowcount!=1:
        db.rollback();raise HTTPException(409,'กิจกรรมถูกแก้ไขแล้ว กรุณาเปิดหน้าล่าสุดก่อนลบ')
    db.commit()
    base='/academic/calendar' if request.url.path.startswith('/academic/') else '/settings/calendar'
    return RedirectResponse(f'{base}?year={y}&month={month}&deleted_event=1',303)
