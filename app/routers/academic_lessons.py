"""Subject lessons, separate from the existing homeroom daily attendance routes."""
from urllib.parse import urlencode
from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from itsdangerous import URLSafeTimedSerializer, BadSignature

from app.database import get_db
from app.accounts import get_secret_key
from app.models import AcadClass, AcadSubject, AcadLesson, AcadLessonMark, AcadAttendance
from app.templating import templates
from app.services import academic_lessons as svc
from app.routers.pages import get_school

router = APIRouter()


def access(request, db, cid, sid):
    from app.routers.academic import _scope, _att_ok
    c, subject = db.get(AcadClass, cid), db.get(AcadSubject, sid)
    if not c or not subject or (c.year, c.level) != (subject.year, subject.level):
        raise HTTPException(404, "ไม่พบห้องหรือรายวิชาในปีการศึกษานี้")
    if not _att_ok(_scope(request, db), cid, "subject", sid):
        raise HTTPException(403, "ไม่มีสิทธิ์แก้ไขเวลาเรียนวิชานี้")
    return c, subject


def _remove_lessons(db, cid, sid, term, ids, force):
    """ลบคาบตาม id (ต้องเป็นของห้อง/วิชา/ภาคเรียนนี้) คาบที่เช็คชื่อแล้วต้องยืนยัน (force) ผลเช็คชื่อหายไปด้วย"""
    if not isinstance(ids, list) or len(ids) > 2000 or any(not isinstance(x, int) for x in ids):
        raise ValueError('รายการคาบที่จะลบไม่ถูกต้อง')
    if not ids:
        return 0
    rows = db.query(AcadLesson).filter(AcadLesson.id.in_(ids)).all()
    if len(rows) != len(set(ids)) or any((r.class_id, r.subject_id, r.term) != (cid, sid, term) for r in rows):
        raise HTTPException(404, 'ไม่พบคาบบางคาบ กรุณาโหลดหน้าล่าสุด')
    marked = db.query(AcadLessonMark).filter(AcadLessonMark.lesson_id.in_(ids))
    if marked.first() and not force:
        raise ValueError('มีคาบที่เช็คชื่อแล้วอยู่ในรายการที่จะลบ กดยืนยันอีกครั้ง ผลเช็คชื่อของคาบเหล่านั้นจะถูกลบไปด้วย')
    marked.delete(synchronize_session=False)
    for r in rows:
        db.delete(r)
    return len(rows)


def back(cid, sid, term, **extra):
    return RedirectResponse("/academic/lessons?" + urlencode(dict(cid=cid, sid=sid, term=term, **extra)), 303)


def signer():
    return URLSafeTimedSerializer(get_secret_key(), salt="academic-lesson-preview-v1")


def legacy_page(request, db, c, subject):
    from app.services.academic import parse_marks, TH_MONTHS
    from app.routers.academic import _class_label
    students = sorted(c.students, key=lambda s: (s.seq or 999, s.name))
    rows = db.query(AcadAttendance).filter(AcadAttendance.subject_id == subject.id,
        AcadAttendance.acad_student_id.in_([s.id for s in students])).all()
    values = {(r.acad_student_id, r.month): r for r in rows}
    return templates.TemplateResponse("academic_lessons_legacy.html", dict(
        request=request, school=get_school(db), c=c, subj=subject, students=students,
        months=TH_MONTHS, values=values, parse_marks=parse_marks, class_label=_class_label))


def page(request, db, c, subject, term, *, preview=None, token="", error="", entered=None):
    from datetime import date
    from itertools import groupby
    from app.models import AcadPeriod
    from app.routers.academic import _class_label
    from app.thai_utils import parse_be_date, be_date_input
    state = svc.snapshot(db, c, subject, term)
    months=[f'{c.year-543+(m<5)}-{m:02}' for m in list(range(5,13))+list(range(1,5))]
    default=date.today().strftime('%Y-%m')
    if default not in months:default=months[0]
    month=(entered or {}).get('month') or request.query_params.get('month') or default
    if month not in months:month=default
    from app.services.timetable_sections import periods as school_periods
    periods=[p for p in school_periods(db,c.year,level=c.level) if not p.is_break]
    import re
    order={p.name or f'คาบ {p.seq}':p.seq for p in periods}
    def slot_order(row):
        number=re.search(r'\d+',row.slot)
        return (row.date,order.get(row.slot, int(number.group()) if number else 999),row.slot,row.id)
    grid=sorted((r for r in state['lessons'] if r.date.strftime('%Y-%m')==month),key=slot_order)
    day_groups=[(d,list(rows)) for d,rows in groupby(grid,key=lambda r:r.date)]
    slot_choices=[dict(name=p.name or f'คาบ {p.seq}',minutes=svc.period_minutes(p.time_label) or 50) for p in periods]
    if not slot_choices:slot_choices=[dict(name=f'คาบ {i}',minutes=50) for i in range(1,9)]
    sids = [s.id for s in c.students]
    legacy = bool(sids) and db.query(AcadAttendance).filter(
        AcadAttendance.subject_id == subject.id, AcadAttendance.acad_student_id.in_(sids)).first() is not None
    # สถานะวันจากหน้าตั้งค่าปฏิทินปีการศึกษา: ปฏิทินเลือกวันสอนรู้ว่าวันไหนหยุด
    # และหัวตารางเช็กชื่อเตือนคาบที่ตกวันหยุด/วันปิดเรียน (เดิมคำนวณ off_calendar ไว้แต่ไม่ได้แสดง)
    info = svc.day_info(db, c.year)
    flags = {}
    for r in state["lessons"]:
        d = info.get(r.date.isoformat(), {})
        if d.get("s") in ("hol", "closed", "off"):
            flags[r.id] = d.get("n") or {"closed": "ไม่ใช่วันเปิดเรียน", "off": "นอกภาคเรียน"}.get(d["s"], "")
    cc = state["checked_counts"]
    # 2 หน้าจอ: ตั้งค่าคาบสอน (ครั้งแรก/กดปุ่มตั้งค่า/ยังทำค้าง) กับ เช็คชื่อ (ปกติทุกวัน)
    entered = entered or {}
    setup = bool(request.query_params.get("setup") or not state["lessons"] or preview is not None
                 or entered.get("dates") or entered.get("start") or entered.get("setup"))
    # คาบเดิมของเทอมนี้ แยกตามวันในสัปดาห์ ไว้เติมให้ตอนกดแก้ตั้งค่า (ไม่ต้องเก็บแยก ดูจากคาบที่บันทึกแล้ว)
    # key แบบ JS getDay ("1"=จ. ... "5"=ศ.) เสาร์อาทิตย์รวมเป็น "60"
    pattern, slot_minutes = {}, {}
    for r in state["lessons"]:
        wd = (r.date.weekday() + 1) % 7
        key = "60" if wd in (6, 0) else str(wd)
        pattern.setdefault(key, set()).add(r.slot)
        slot_minutes[r.slot] = r.minutes
    for p in slot_choices:
        p["minutes"] = slot_minutes.pop(p["name"], p["minutes"])
    slot_choices += [dict(name=n, minutes=m) for n, m in slot_minutes.items()]
    # ---- แท็บ "เช็กชื่อ" ทีละคาบ: คาบปัจจุบัน + คาบก่อน/ถัดไป ----
    from datetime import datetime as _dt
    from app.thai_utils import thai_today, thai_date
    qp = request.query_params
    # เปลี่ยนเดือนในตารางย้อนหลัง / บันทึกตาราง ส่ง month มาโดยไม่มี tab = อยู่แท็บตารางต่อ
    tab = qp.get("tab") or ("history" if (qp.get("month") or (entered or {}).get("month")) and not qp.get("lesson") else "check")
    if tab not in ("check", "history", "sum"):
        tab = "check"
    ordered = sorted(state["lessons"], key=slot_order)
    times = {(p.name or f"คาบ {p.seq}"): (p.time_label or "") for p in periods}
    cur = None
    try:
        lid = int(request.query_params.get("lesson") or 0)
    except ValueError:
        lid = 0
    if lid:
        cur = next((r for r in ordered if r.id == lid), None)
    if cur is None and ordered:
        rng = {k: _slot_minutes(v) for k, v in times.items() if _slot_minutes(v)}
        today = thai_today()
        now = _dt.combine(today, _dt.now().time())
        past = [r for r in ordered if r.date <= today]
        cur = pick_lesson(past, rng, now) if past else ordered[0]
    idx = ordered.index(cur) if cur else -1
    prev_l = ordered[idx - 1] if idx > 0 else None
    next_l = ordered[idx + 1] if 0 <= idx < len(ordered) - 1 else None
    prev_same = next((r for r in reversed(ordered[:idx]) if r.id != (cur.id if cur else 0)), None) if cur else None
    day_lessons = [r for r in ordered if cur and r.date == cur.date]
    from app.models import AcadTimetable
    tt_pattern = {}
    for tt, per in (db.query(AcadTimetable, AcadPeriod).join(AcadPeriod, AcadPeriod.id == AcadTimetable.period_id)
                    .filter(AcadTimetable.class_id == c.id, AcadTimetable.subject_id == subject.id,
                            AcadPeriod.is_break == False).all()):
        tt_pattern.setdefault(str(tt.day), []).append((per.name or f"คาบ {per.seq}").strip())
    spans = svc.term_spans(db, c.year)
    span = next(((a_.isoformat() if a_ else None, b_.isoformat() if b_ else None) for t_, a_, b_ in spans if t_ == term), None)
    n_st = len(state["students"])
    full_n = sum(1 for r in ordered if n_st and state["checked_counts"].get(r.id) == n_st)
    return templates.TemplateResponse("academic_lessons.html", dict(
        tab=tab, cur=cur, setup_cfg={"tt": tt_pattern, "span": span, "periods": [
            {"name": p_["name"], "minutes": p_["minutes"], "time": times.get(p_["name"], "")} for p_ in slot_choices]}, prev_l=prev_l, next_l=next_l, prev_same=prev_same, day_lessons=day_lessons,
        slot_times=times, thai_date=thai_date, full_n=full_n,
        cur_marks={s_.id: state["marks"].get((cur.id, s_.id), "") for s_ in state["students"]} if cur else {},
        prev_marks={s_.id: state["marks"].get((prev_same.id, s_.id), "") for s_ in state["students"]} if prev_same else {},
        request=request, school=get_school(db), c=c, subj=subject, term=term,
        format_date=lambda value: be_date_input(parse_be_date(value)),
        class_label=_class_label, hours=svc.hours, hm=svc.hm, states=svc.MARKS, legacy=legacy,
        lesson_flags=flags, preview=preview, token=token, error=error,
        entered=entered, months=months,month=month,grid=grid,day_groups=day_groups, setup=setup,
        pattern={k: sorted(v) for k, v in pattern.items()},
        slot_choices=slot_choices, day_info=info, term_spans=bool(svc.term_spans(db, c.year)),
        calendar_events=[dict(id=r.id, date=r.date.isoformat(), slot=r.slot, minutes=r.minutes,
                              checked=cc.get(r.id, 0)) for r in state['lessons']], **state))


def _slot_minutes(label):
    """'08:30-09:20' -> (510, 560) นาทีนับจากเที่ยงคืน · อ่านไม่ได้ = None"""
    import re
    m = re.match(r"\s*(\d{1,2})[:.](\d{2})\s*-\s*(\d{1,2})[:.](\d{2})", label or "")
    if not m:
        return None
    a, b, c, d = map(int, m.groups())
    return a * 60 + b, c * 60 + d


def pick_lesson(lessons, period_times, now):
    """คาบที่ใกล้เวลาตอนนี้ที่สุด: กำลังสอนอยู่ > คาบถัดไปของวันนี้ > คาบล่าสุดของวันนี้
    > คาบถัดไปในวันข้างหน้า > คาบล่าสุดที่ผ่านมา"""
    if not lessons:
        return None
    today, mins = now.date(), now.hour * 60 + now.minute
    todays = [l for l in lessons if l.date == today]
    if todays:
        def rng(l):
            return period_times.get((l.slot or "").strip()) or _slot_minutes(l.slot)
        timed = [(rng(l), l) for l in todays]
        for r, l in timed:
            if r and r[0] <= mins < r[1]:
                return l
        later = sorted(((r[0], l) for r, l in timed if r and r[0] >= mins), key=lambda x: x[0])
        if later:
            return later[0][1]
        earlier = sorted(((r[1], l) for r, l in timed if r and r[1] <= mins), key=lambda x: -x[0])
        if earlier:
            return earlier[0][1]
        return todays[0]
    future = sorted((l for l in lessons if l.date > today), key=lambda l: l.date)
    if future:
        return future[0]
    return max(lessons, key=lambda l: l.date)


@router.get("/academic/lessons/next")
def lesson_next(request: Request, db: Session = Depends(get_db)):
    """ปุ่ม "เช็กชื่อคาบที่สอน" หน้าหลักครู: เปิดคาบที่ใกล้เวลาตอนนี้ที่สุดของครูคนนี้"""
    from datetime import datetime, timedelta
    from app.models import AcadPeriod
    from app.routers.academic import _scope, _acad_year
    from app.thai_utils import thai_today
    sc = _scope(request, db)
    pairs = sc.teach_pairs if sc.is_teacher else None
    if not pairs:
        return RedirectResponse("/academic/attendance?mode=subject", status_code=303)
    today = thai_today()
    lo, hi = today - timedelta(days=45), today + timedelta(days=45)
    rows = [l for l in db.query(AcadLesson).filter(AcadLesson.date >= lo, AcadLesson.date <= hi,
                                                   AcadLesson.class_id.in_({c for c, _ in pairs})).all()
            if (l.class_id, l.subject_id) in pairs]
    if not rows:
        return RedirectResponse("/academic/attendance?mode=subject", status_code=303)
    periods = {}
    for p in db.query(AcadPeriod).filter_by(year=_acad_year(db)).all():
        r = _slot_minutes(p.time_label)
        if r and (p.name or "").strip():
            periods.setdefault(p.name.strip(), r)
    now = datetime.now()
    if now.date() != today:                # เซิร์ฟเวอร์คนละโซนเวลา ใช้วันที่ไทยเป็นหลัก
        now = datetime.combine(today, now.time())
    l = pick_lesson(rows, periods, now)
    q = urlencode({"cid": l.class_id, "sid": l.subject_id, "term": l.term or 1,
                   "month": l.date.strftime("%Y-%m"), "lesson": l.id})
    return RedirectResponse(f"/academic/lessons?{q}#lgDay", status_code=303)


@router.get("/academic/lessons")
def lesson_page(request: Request, cid: int, sid: int, term: int = 1, db: Session = Depends(get_db)):
    c, subject = access(request, db, cid, sid)
    term = subject.term if subject.term in (1, 2) else (2 if term == 2 else 1)
    return page(request, db, c, subject, term)


@router.post("/academic/lessons/{action}")
async def lesson_action(action: str, request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    try:
        cid, sid = int(form.get("cid", 0)), int(form.get("sid", 0))
    except ValueError:
        raise HTTPException(400, "กรุณาเลือกห้องและรายวิชา")
    c, subject = access(request, db, cid, sid)
    term = subject.term if subject.term in (1, 2) else 1
    try:
        term = svc.check_term(subject, form.get("term", ""))
        if action == "targets":
            if subject.term in (1, 2):
                raise ValueError("วิชารายเทอมใช้จำนวนชั่วโมงจากหน้ารายวิชา")
            first, second = svc.target_minutes(form.get("term1", "")), svc.target_minutes(form.get("term2", ""))
            plan = svc.plan_for(db, cid, sid, create=True)
            plan.term1_minutes, plan.term2_minutes = first, second
        elif action == "batch-add" and form.get("pairs"):
            # หน้าตั้งค่าแบบใหม่: ส่งวันที่+คาบมาเป็นคู่ ๆ ตรงตัว (เลือกคาบรายวันได้)
            import json
            raw=json.loads(form.get('pairs','[]') or '[]');remove_ids=json.loads(form.get('remove_ids','[]') or '[]')
            if not isinstance(raw,list) or len(raw)>1000:raise ValueError('เพิ่มได้ไม่เกิน 1,000 คาบต่อครั้ง')
            if not raw and not remove_ids:raise ValueError('ยังไม่ได้เลือกวันและคาบ')
            pairs=[]
            for it in raw:
                if not isinstance(it,dict):raise ValueError('คาบไม่ถูกต้อง')
                name=str(it.get('name','')).strip()
                if not name or len(name)>80:raise ValueError('กรอกชื่อคาบไม่เกิน 80 ตัวอักษร')
                day=svc.check_in_term(db,c,term,svc.check_date(c,str(it.get('date',''))))
                pairs.append((day,name,svc.check_minutes(str(it.get('minutes','')))))
            removed=_remove_lessons(db,cid,sid,term,remove_ids,form.get('force')=='1')
            db.flush()
            added=sum(svc.add_lesson(db,c,subject,term,d_,n_,m_,'timetable' if form.get('source')=='tt' else 'manual') for d_,n_,m_ in pairs)
            db.commit()
            extra={'month':min(p_[0] for p_ in pairs).strftime('%Y-%m')} if pairs else {}
            if not svc.lessons_for(db,cid,sid,term):extra['setup']=1
            return back(cid,sid,term,imported=added,removed=removed,**extra)
        elif action == "batch-add":
            import json
            dates=json.loads(form.get('dates','[]'));slots=json.loads(form.get('slots','[]'))
            # บันทึกตั้งค่าใหม่ = เพิ่มคาบที่ขาด + ลบคาบเดิมที่ไม่ตรงกับที่ตั้ง (หน้าเว็บส่ง id มาและถามยืนยันแล้ว)
            remove_ids=json.loads(form.get('remove_ids','[]') or '[]')
            if not isinstance(dates,list) or not isinstance(slots,list) or len(dates)*max(len(slots),1)>1000:
                raise ValueError('เลือกวันและคาบที่จะเพิ่ม ไม่เกิน 1,000 คาบต่อครั้ง')
            if not (dates and slots) and not remove_ids:
                raise ValueError('เลือกวันและคาบที่จะเพิ่ม')
            days=sorted({svc.check_in_term(db,c,term,svc.check_date(c,d)) for d in dates})
            # คาบผูกกับวันในสัปดาห์ (wd 0=อาทิตย์ ... 6=เสาร์ แบบ JS) เช่น จันทร์คาบ 1 พุธคาบ 3
            # เดิมทุกวันที่เลือกได้ทุกคาบที่ติ๊ก จันทร์ พุธ ศุกร์ เลยได้คาบ 1 2 3 ทุกวัน (เจ้าของแจ้ง)
            # คาบที่ไม่ส่ง wd มา (ฟอร์มเก่าที่ยังเปิดค้าง) ใช้กับทุกวันแบบเดิม
            choices=[]
            for slot in slots:
                if not isinstance(slot,dict):raise ValueError('คาบไม่ถูกต้อง')
                name=str(slot.get('name','')).strip()
                if not name or len(name)>80:raise ValueError('กรอกชื่อคาบไม่เกิน 80 ตัวอักษร')
                wd=slot.get('wd')
                if wd is not None and (not isinstance(wd,list) or any(not isinstance(x,int) or not 0<=x<=6 for x in wd)):
                    raise ValueError('วันของคาบไม่ถูกต้อง')
                choices.append((name,svc.check_minutes(str(slot.get('minutes',''))),None if wd is None else set(wd)))
            pairs=[(day,name,minutes) for day in days for name,minutes,wd in choices
                   if wd is None or (day.weekday()+1)%7 in wd]
            if not pairs and not remove_ids:raise ValueError('วันที่เลือกไม่มีคาบของวันนั้น ติ๊กคาบให้ตรงกับวันในสัปดาห์ก่อน')
            removed=_remove_lessons(db,cid,sid,term,remove_ids,form.get('force')=='1')
            db.flush()
            added=0
            for day,name,minutes in pairs:added+=svc.add_lesson(db,c,subject,term,day,name,minutes)
            db.commit()
            extra={'month':days[0].strftime('%Y-%m')} if days else {}
            if not svc.lessons_for(db,cid,sid,term):extra['setup']=1          # ลบหมดแล้ว อยู่หน้าตั้งค่าต่อ
            return back(cid,sid,term,imported=added,removed=removed,**extra)
        elif action == "remove-all":
            import json
            ids=[r.id for r in svc.lessons_for(db,cid,sid,term)]
            n=_remove_lessons(db,cid,sid,term,ids,form.get('force')=='1')
            db.commit()
            return back(cid,sid,term,removed=n,setup=1)
        elif action == "grid-marks":
            import json
            changes=json.loads(form.get('changes','[]'))
            if not isinstance(changes,list) or len(changes)>20000:raise ValueError('ข้อมูลเช็กชื่อไม่ถูกต้อง')
            student_ids={s.id for s in c.students}
            allowed={r.id for r in svc.lessons_for(db,cid,sid,term)}
            pending=[];seen=set()
            for item in changes:
                if not isinstance(item,dict):raise ValueError('ข้อมูลเช็กชื่อไม่ถูกต้อง')
                lid,student_id=int(str(item.get('lesson_id',0))),int(str(item.get('student_id',0)))
                mark=str(item.get('mark',''));old=str(item.get('old',''))
                if lid not in allowed or student_id not in student_ids:raise HTTPException(403,'คาบหรือนักเรียนไม่อยู่ในรายวิชาที่เลือก')
                if (lid,student_id) in seen or (mark and mark not in svc.MARKS):raise ValueError('สถานะเช็กชื่อไม่ถูกต้อง')
                seen.add((lid,student_id))
                row=db.query(AcadLessonMark).filter_by(lesson_id=lid,acad_student_id=student_id).first()
                if (row.mark if row else '')!=old:raise ValueError('มีผู้แก้ไขข้อมูลบางช่องแล้ว กรุณาโหลดหน้าล่าสุดก่อนบันทึก')
                pending.append((row,lid,student_id,mark))
            for row,lid,student_id,mark in pending:
                if not mark:
                    if row:db.delete(row)
                elif row:row.mark=mark
                else:db.add(AcadLessonMark(lesson_id=lid,acad_student_id=student_id,mark=mark))
        elif action == "add":
            day = svc.check_in_term(db, c, term, svc.check_date(c, form.get("date", "")))
            minutes = svc.check_minutes(form.get("minutes", ""))
            if not svc.add_lesson(db, c, subject, term, day, form.get("slot", ""), minutes):
                raise ValueError("วันและคาบนี้มีอยู่แล้ว ระบบไม่เพิ่มซ้ำ")
        elif action == "preview":
            fallback = svc.check_minutes(form["fallback"]) if form.get("fallback") else None
            rows = svc.import_preview(db, c, subject, term, form.get("start", ""), form.get("end", ""), fallback)
            payload = dict(cid=cid, sid=sid, term=term, tid=request.session.get("tid"),
                           uid=request.session.get("uid"), rows=rows)
            return page(request, db, c, subject, term, preview=rows, token=signer().dumps(payload), entered=dict(form))
        elif action == "import":
            try:
                data = signer().loads(form.get("token", ""), max_age=1800)
            except BadSignature:
                raise ValueError("ตัวอย่างหมดอายุ กรุณากดดึงวันสอนเพื่อดูตัวอย่างใหม่")
            if any(data.get(k) != v for k, v in dict(cid=cid, sid=sid, term=term,
                    tid=request.session.get("tid"), uid=request.session.get("uid")).items()):
                raise HTTPException(403, "ตัวอย่างไม่ตรงกับผู้ใช้หรือรายวิชา")
            added = 0
            for row in data["rows"]:
                added += svc.add_lesson(db, c, subject, term, svc.check_date(c, row["date"]),
                                        row["slot"], svc.check_minutes(row["minutes"]), "timetable")
            db.commit()
            return back(cid, sid, term, imported=added)
        elif action in ("marks", "remove"):
            try:
                lesson = db.get(AcadLesson, int(form.get("lesson_id", 0)))
            except ValueError:
                lesson = None
            if not lesson or (lesson.class_id, lesson.subject_id, lesson.term) != (cid, sid, term):
                raise HTTPException(404, "ไม่พบคาบนี้")
            if action == "remove":
                marked = db.query(AcadLessonMark).filter_by(lesson_id=lesson.id)
                if marked.first():
                    # เดิมลบไม่ได้เลยถ้าเช็กชื่อแล้ว ผู้ใช้ลบวันที่เลือกผิดไม่ได้ (เจ้าของแจ้ง)
                    # ตอนนี้ลบได้เมื่อยืนยัน (หน้าเว็บถามก่อนว่าผลเช็กชื่อกี่คนจะหายไปด้วย)
                    if form.get("force") != "1":
                        raise ValueError("คาบนี้มีผลเช็คชื่อแล้ว กดลบอีกครั้งแล้วยืนยัน ผลเช็คชื่อของคาบนี้จะถูกลบไปด้วย")
                    marked.delete(synchronize_session=False)
                db.delete(lesson)
            else:
                # Validate the whole submission before changing any student's mark.
                values = {s.id: str(form.get(f"mark_{s.id}", "")) for s in c.students}
                if any(v and v not in svc.MARKS for v in values.values()):
                    raise ValueError("สถานะเช็คชื่อไม่ถูกต้อง")
                existing = {m.acad_student_id: m for m in db.query(AcadLessonMark).filter_by(lesson_id=lesson.id)}
                for student_id, mark in values.items():
                    row = existing.get(student_id)
                    if not mark:
                        if row:
                            db.delete(row)
                    elif row:
                        row.mark = mark
                    else:
                        db.add(AcadLessonMark(lesson_id=lesson.id, acad_student_id=student_id, mark=mark))
        else:
            raise HTTPException(404)
        db.commit()
        return back(cid, sid, term, saved=1, **({"lesson": lesson.id} if action == "marks" else {}), **({'month':form['month']} if form.get('month') else {}),
                    **({'setup': 1} if form.get('setup') else {}))
    except (ValueError, IntegrityError) as exc:
        db.rollback()
        error = str(exc) if isinstance(exc, ValueError) else "มีการบันทึกคาบนี้แล้ว กรุณาตรวจรายการล่าสุดเพื่อไม่ให้ซ้ำ"
        return page(request, db, c, subject, term, error=error, entered=dict(form))


@router.get("/academic/lessons/report.docx")
def lesson_report(request: Request, cid: int, sid: int, term: int = 1, db: Session = Depends(get_db)):
    from app.services.acad_doc import render_lesson_attendance
    from app.routers.pages import serve_generated
    c, subject = access(request, db, cid, sid)
    try:
        term = svc.check_term(subject, term)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return serve_generated(render_lesson_attendance(get_school(db), c, subject, db, term=term),
                           "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/academic/lessons/legacy.docx")
def legacy_report(request: Request, cid: int, sid: int, term: int = 1, db: Session = Depends(get_db)):
    from app.services.acad_doc import render_attendance_term
    from app.routers.pages import serve_generated
    c, subject = access(request, db, cid, sid)
    if term not in (1, 2):
        raise HTTPException(400, "กรุณาเลือกภาคเรียน")
    return serve_generated(render_attendance_term(get_school(db), c, db, term, subject=subject),
                           "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
