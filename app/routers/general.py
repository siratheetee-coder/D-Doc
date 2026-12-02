# -*- coding: utf-8 -*-
"""
general.py - งานบริหารทั่วไป
ฟังก์ชันแรก: บันทึกการเข้าแถว (คลิกชื่อนักเรียน -> ลงเวลามาทันที + สรุปสาย/มาทัน)
เข้าถึงได้ทุกบัญชีของโรงเรียน (ไม่อยู่ในระบบคิดเงินโมดูล -> path /general = mod None)
"""
from datetime import datetime, date as _date

from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Student, Arrival, ArrivalSetting
from app.templating import templates
from app.routers.pages import get_school
from app.services.org_names import head_title

router = APIRouter()


def _setting(db: Session) -> ArrivalSetting:
    """คืนแถวตั้งค่าช่วงเวลา (สร้างค่าเริ่มต้นถ้ายังไม่มี)"""
    s = db.query(ArrivalSetting).first()
    if not s:
        s = ArrivalSetting()
        db.add(s)
        db.commit()
    return s


def _behavior_sync(db, student_ids, day):
    """หักคะแนนความประพฤติอัตโนมัติจากการเข้าแถว (ถ้าโรงเรียนเปิดไว้) พังก็ไม่ให้บันทึกเข้าแถวพัง"""
    try:
        from app.routers.academic import _acad_year
        from app.services import behavior
        y = _acad_year(db)
        for sid in set(student_ids):
            behavior.sync_arrival(db, y, sid, day)
    except Exception as e:  # noqa: BLE001
        print("[behavior] sync failed:", repr(e))


def _today_iso() -> str:
    return _date.today().isoformat()


def _valid_date(s: str) -> str:
    """คืนวันที่เป็น ISO 'YYYY-MM-DD' · รับได้ทั้งไทย (วว/ดด/ปปปป) และ ISO · ว่าง/ผิด = วันนี้"""
    from app.thai_utils import parse_be_date
    dt = parse_be_date(s)
    return dt.date().isoformat() if dt else _today_iso()


def _be_input(iso: str) -> str:
    """ISO -> ค่าช่องกรอกแบบไทย 'วว/ดด/ปปปป' (พ.ศ.)"""
    from app.thai_utils import be_date_input
    try:
        return be_date_input(datetime.strptime(iso, "%Y-%m-%d"))
    except (ValueError, TypeError):
        return ""


def _norm_hm(s: str) -> str:
    """ปรับเวลาให้เป็น 24 ชม. 'HH:MM' (เติมศูนย์นำ) · คืน '' ถ้าไม่ถูกต้อง
    รับได้ทั้ง '8:00', '0800', '08:00'"""
    s = (s or "").strip()
    if not s:
        return ""
    if ":" in s:
        parts = s.split(":")
        try:
            h, m = int(parts[0]), int((parts[1] or "0")[:2])
        except ValueError:
            return ""
    else:
        digits = "".join(c for c in s if c.isdigit())
        if not digits:
            return ""
        if len(digits) <= 2:
            h, m = int(digits), 0
        else:
            h, m = int(digits[:-2]), int(digits[-2:])
    if 0 <= h <= 23 and 0 <= m <= 59:
        return f"{h:02d}:{m:02d}"
    return ""


def _status_for(time_hm: str, st: ArrivalSetting) -> str:
    """มาทัน ถ้าเวลามา <= ontime_end · หลังจากนั้น = สาย (เทียบสตริง HH:MM ได้ตรง)"""
    return "ontime" if (time_hm or "") <= (st.ontime_end or "08:00") else "late"


def _class_label(stu: Student) -> str:
    lvl = (stu.level or "").strip()
    room = (stu.room or "").strip()
    if lvl and room:
        return f"{lvl}/{room}"
    return lvl or "-"


def _student_rows(db: Session):
    """รายชื่อนักเรียนทั้งหมด (เรียงชั้น/ห้อง/ชื่อ) สำหรับช่องค้นหา"""
    from app.thai_utils import level_key
    studs = sorted(db.query(Student).all(),
                   key=lambda s: (level_key(s.level), int(s.room) if (s.room or "").isdigit() else 999, s.name or ""))
    return [{"id": s.id, "name": s.name, "no": s.student_no or "",
             "cls": _class_label(s)} for s in studs]


def _be(iso: str) -> str:
    """ISO date -> ข้อความไทย เช่น 4 กันยายน 2569"""
    from app.thai_utils import _THAI_MONTHS
    try:
        d = datetime.strptime(iso, "%Y-%m-%d")
        return f"{d.day} {_THAI_MONTHS[d.month]} {d.year + 543}"
    except (ValueError, TypeError):
        return iso


@router.get("/general", response_class=HTMLResponse)
def general_home(request: Request, db: Session = Depends(get_db)):
    from app.routers.academic import _acad_year, _class_label as acad_label
    from app.services.general_dash import summary
    day = _today_iso()
    y = _acad_year(db)
    dash = summary(db, _my_homerooms(request, db), day, y, acad_label)
    return templates.TemplateResponse("general_home.html", {
        "request": request, "school": get_school(db), "d": dash, "year": y,
        "day_be": _be(day), "is_teacher": _is_teacher(request),
    })


@router.get("/general/arrival", response_class=HTMLResponse)
def arrival_page_redirect(date: str = ""):
    """รวมเป็นหน้าเดียวแล้ว (บันทึกการเข้าแถว = เช็ครายห้อง) ลิงก์เก่าพาไปหน้าใหม่"""
    return RedirectResponse("/general/assembly" + (f"?date={date}" if date else ""), status_code=303)


def arrival_page_old(request: Request, db: Session = Depends(get_db),
                 date: str = "", msg: str = ""):
    day = _valid_date(date)
    st = _setting(db)
    recs = (db.query(Arrival).filter(Arrival.date == day)
            .order_by(Arrival.time).all())
    done_ids = {r.student_id for r in recs}
    rows = []
    for i, r in enumerate(recs, 1):
        s = r.student
        rows.append({"seq": i, "id": r.id, "sid": r.student_id,
                     "name": s.name if s else "-", "no": (s.student_no if s else "") or "",
                     "cls": _class_label(s) if s else "-",
                     "time": r.time, "status": r.status})
    n_late = sum(1 for r in recs if r.status == "late")
    n_absent = sum(1 for r in recs if r.status == "absent")
    n_skip = sum(1 for r in recs if r.status == "skip")
    return templates.TemplateResponse("general_arrival.html", {
        "request": request, "school": get_school(db), "day": day, "day_be": _be(day),
        "day_input": _be_input(day),
        "setting": st, "students": _student_rows(db), "done_ids": list(done_ids),
        "rows": rows, "n_total": len(recs), "n_late": n_late,
        "n_ontime": len(recs) - n_late - n_absent - n_skip, "n_absent": n_absent, "n_skip": n_skip, "msg": msg,
    })


@router.post("/general/arrival/record")
def arrival_record(request: Request, db: Session = Depends(get_db),
                   student_id: int = Form(...), date: str = Form(""),
                   time: str = Form("")):
    """ลงเวลามาของนักเรียน (คลิกชื่อ) - เวลา = ตอนกด (หรือกรอกเอง) · upsert 1 คน/วัน"""
    day = _valid_date(date)
    stu = db.get(Student, student_id)
    if not stu:
        return JSONResponse({"ok": False, "error": "ไม่พบนักเรียน"}, status_code=404)
    hm = _norm_hm(time) or datetime.now().strftime("%H:%M")
    st = _setting(db)
    status = _status_for(hm, st)
    rec = (db.query(Arrival)
           .filter(Arrival.student_id == student_id, Arrival.date == day).first())
    if rec:
        rec.time = hm
        rec.status = status
    else:
        rec = Arrival(student_id=student_id, date=day, time=hm, status=status)
        db.add(rec)
    db.flush()
    _behavior_sync(db, [student_id], day)
    db.commit()
    db.refresh(rec)
    return JSONResponse({
        "ok": True, "id": rec.id, "sid": student_id, "name": stu.name,
        "no": stu.student_no or "", "cls": _class_label(stu),
        "time": rec.time, "status": rec.status,
    })


@router.post("/general/arrival/{aid}/delete")
def arrival_delete(aid: int, request: Request, db: Session = Depends(get_db),
                   date: str = Form("")):
    rec = db.get(Arrival, aid)
    day = _valid_date(date or (rec.date if rec else ""))
    if rec:
        sid = rec.student_id
        db.delete(rec)
        db.flush()
        _behavior_sync(db, [sid], day)
        db.commit()
    return RedirectResponse(f"/general/arrival?date={day}", status_code=303)


@router.post("/general/arrival/settings")
def arrival_settings(request: Request, db: Session = Depends(get_db),
                     ontime_start: str = Form("07:00"), ontime_end: str = Form("08:00"),
                     late_end: str = Form("09:00"), date: str = Form("")):
    st = _setting(db)
    st.ontime_start = _norm_hm(ontime_start) or "07:00"
    st.ontime_end = _norm_hm(ontime_end) or "08:00"
    st.late_end = _norm_hm(late_end) or "09:00"
    db.commit()
    day = _valid_date(date)
    return RedirectResponse(f"/general/arrival?date={day}&msg=" +
                            "บันทึกช่วงเวลาแล้ว", status_code=303)


@router.get("/general/arrival/print", response_class=HTMLResponse)
def arrival_print(request: Request, db: Session = Depends(get_db), date: str = ""):
    day = _valid_date(date)
    recs = (db.query(Arrival).filter(Arrival.date == day)
            .order_by(Arrival.time).all())
    rows = []
    for i, r in enumerate(recs, 1):
        s = r.student
        rows.append({"seq": i, "name": s.name if s else "-",
                     "no": (s.student_no if s else "") or "", "cls": _class_label(s) if s else "-",
                     "time": r.time, "status": r.status})
    n_late = sum(1 for r in recs if r.status == "late")
    return templates.TemplateResponse("general_arrival_print.html", {
        "request": request, "school": get_school(db), "day_be": _be(day),
        "rows": rows, "n_total": len(recs), "n_late": n_late,
        "n_ontime": sum(1 for r in recs if r.status == "ontime"),
        "n_absent": sum(1 for r in recs if r.status == "absent"), "n_skip": sum(1 for r in recs if r.status == "skip"),
    })


@router.get("/general/arrival/stats", response_class=HTMLResponse)
def arrival_stats(request: Request, db: Session = Depends(get_db),
                  date_from: str = "", date_to: str = "", room: str = ""):
    """สถิติการมาเรียน: สรุปรายห้อง + รายชื่อนักเรียนมาสาย + กราฟ (ช่วงวันที่/กรองตามห้องได้)"""
    from collections import defaultdict
    today = _date.today()
    df = _valid_date(date_from) if date_from else today.replace(day=1).isoformat()
    dt = _valid_date(date_to) if date_to else today.isoformat()
    if df > dt:
        df, dt = dt, df
    all_recs = (db.query(Arrival)
            .filter(Arrival.date >= df, Arrival.date <= dt).all())
    n_absent = sum(1 for r in all_recs if r.status == "absent")
    n_skip = sum(1 for r in all_recs if r.status == "skip")
    recs = [r for r in all_recs if r.status in PRESENT]   # สถิติมาทัน/สาย นับเฉพาะคนที่มา
    studs = {s.id: s for s in db.query(Student).all()}

    def rlabel(sid):
        s = studs.get(sid)
        return _class_label(s) if s else "-"

    # รายชื่อห้องที่มีบันทึก (สำหรับ dropdown กรอง)
    rooms = sorted({rlabel(r.student_id) for r in recs})
    room = room if room in rooms else ""
    frecs = [r for r in recs if (not room or rlabel(r.student_id) == room)]

    # รายวัน (ในช่วง/ตามห้องที่กรอง)
    per_day = defaultdict(lambda: [0, 0, 0])   # date -> [มา (รวมสาย), สาย, ขาด+โดดแถว]
    for r in all_recs:
        if room and rlabel(r.student_id) != room:
            continue
        if r.status in PRESENT:
            per_day[r.date][0] += 1
            per_day[r.date][1] += (r.status == "late")
        else:
            per_day[r.date][2] += 1
    day_rows = [{"date": k, "be": _be(k), "total": v[0], "late": v[1], "absent": v[2]}
                for k, v in sorted(per_day.items())]
    day_max = max([d["total"] + d["absent"] for d in day_rows], default=0)

    # รายห้อง (ทุกห้องเสมอ เพื่อเทียบกัน)
    per_room = defaultdict(lambda: [0, 0])
    for r in recs:
        rl = rlabel(r.student_id)
        per_room[rl][0] += 1
        per_room[rl][1] += (r.status == "late")
    per_room_bad = defaultdict(lambda: [0, 0])     # ห้อง -> [ขาด, โดดแถว]
    for r in all_recs:
        if r.status == "absent":
            per_room_bad[rlabel(r.student_id)][0] += 1
        elif r.status == "skip":
            per_room_bad[rlabel(r.student_id)][1] += 1
    from app.routers.academic import _class_label as acad_label
    cls_by_label = {acad_label(c): c for c in _my_homerooms(request, db)}
    today_ids = {a.student_id for a in db.query(Arrival.student_id).filter(Arrival.date == today.isoformat())}
    room_rows = []
    for k in sorted(set(per_room) | set(per_room_bad)):
        v, b = per_room[k], per_room_bad[k]
        allr = v[0] + b[0] + b[1]
        c = cls_by_label.get(k)
        pending = (sum(1 for x in c.students if x.student_id and x.student_id not in today_ids) if c else None)
        room_rows.append({"room": k, "total": v[0], "late": v[1], "ontime": v[0] - v[1],
                          "absent": b[0], "skip": b[1], "all": allr,
                          "pct_in": round(v[0] / allr * 100) if allr else 0,
                          "pct": round(v[1] / v[0] * 100) if v[0] else 0,
                          "cid": c.id if c else 0, "pending": pending})
    rooms_pending = sum(1 for c in cls_by_label.values()
                        if any(x.student_id and x.student_id not in today_ids for x in c.students))
    room_late_max = max([r["late"] for r in room_rows], default=0)

    # รายชื่อนักเรียนที่มาสาย (ในช่วง/ตามห้องที่กรอง)
    per_stu = defaultdict(lambda: [0, 0])   # sid -> [total, late]
    for r in frecs:
        per_stu[r.student_id][0] += 1
        per_stu[r.student_id][1] += (r.status == "late")
    late_students = []
    for sid, (tot, lt) in per_stu.items():
        if lt > 0:
            s = studs.get(sid)
            late_students.append({
                "name": s.name if s else "-", "no": (s.student_no if s else "") or "",
                "room": rlabel(sid), "late": lt, "total": tot,
                "pct": round(lt / tot * 100) if tot else 0})
    late_students.sort(key=lambda x: (-x["late"], -x["pct"], x["name"]))
    # นักเรียนที่ควรติดตาม: สาย 3 ครั้งขึ้นไป หรือขาด/โดดแถว 2 ครั้งขึ้นไป ในช่วงที่เลือก
    bad = defaultdict(lambda: [0, 0])
    for r in all_recs:
        if room and rlabel(r.student_id) != room:
            continue
        if r.status == "late":
            bad[r.student_id][0] += 1
        elif r.status in ("absent", "skip"):
            bad[r.student_id][1] += 1
    follow = []
    for sid, (lt, ab) in bad.items():
        if lt >= 3 or ab >= 2:
            st_ = studs.get(sid)
            follow.append({"sid": sid, "name": st_.name if st_ else "-", "sex": (st_.sex if st_ else "") or "",
                           "room": rlabel(sid), "no": (st_.student_no if st_ else "") or "",
                           "late": lt, "absent": ab})
    follow.sort(key=lambda x: (-(x["absent"] * 2 + x["late"]), x["name"]))
    late_max = max([x["late"] for x in late_students], default=0)

    n_total = len(frecs)
    n_late = sum(1 for r in frecs if r.status == "late")
    return templates.TemplateResponse("general_arrival_stats.html", {
        "request": request, "school": get_school(db),
        "df": df, "dt": dt, "df_be": _be(df), "dt_be": _be(dt),
        "df_input": _be_input(df), "dt_input": _be_input(dt),
        "room": room, "rooms": rooms,
        "day_rows": day_rows, "day_max": day_max,
        "room_rows": room_rows, "room_late_max": room_late_max,
        "late_students": late_students, "late_max": late_max,
        "n_total": n_total, "n_late": n_late, "n_ontime": n_total - n_late,
        "pct_late": round(n_late / n_total * 100) if n_total else 0,
        "n_absent": n_absent, "n_skip": n_skip,
        "follow": follow[:12], "follow_n": len(follow), "rooms_pending": rooms_pending,
        "pct_in": round(len(recs) / len(all_recs) * 100) if all_recs else 0,
    })


# ---------------- ครูประจำชั้นเช็คชื่อเข้าแถว (ไม่ต้องพิมพ์ชื่อ/เวลา) ----------------
ASSEMBLY_STATUS = {"ontime": "มา", "late": "สาย", "absent": "ขาด", "skip": "โดดแถว"}
PRESENT = ("ontime", "late")


def _is_teacher(request) -> bool:
    ss = request.session
    return bool(ss.get("person_id")) and not ss.get("owner") and not ss.get("director")


def _my_homerooms(request, db):
    """ห้องที่บัญชีนี้เช็คได้: ไอดีครู = ห้องที่เป็นครูประจำชั้น/คู่ชั้น  เจ้าหน้าที่/ไอดีหลัก/ผอ. = ทุกห้องของปีการศึกษา"""
    from app.models import AcadClass
    from app.routers.academic import _acad_year
    from app.thai_utils import level_key
    if not _is_teacher(request):
        cls = db.query(AcadClass).filter(AcadClass.year == _acad_year(db)).all()
        return sorted(cls, key=lambda c: (level_key(c.level or ""), int(c.room) if (c.room or "").isdigit() else 999))
    pid = int(request.session.get("person_id"))
    return (db.query(AcadClass).filter((AcadClass.homeroom_id == pid) | (AcadClass.co_homeroom_id == pid))
            .order_by(AcadClass.id).all())


def _class_students(c):
    studs = sorted(c.students, key=lambda s: (s.seq or 9999, s.name or ""))
    return [s for s in studs if s.student_id], sum(1 for s in studs if not s.student_id)


@router.get("/general/assembly", response_class=HTMLResponse)
def assembly_page(request: Request, db: Session = Depends(get_db), date: str = "", cid: int = 0, msg: str = ""):
    from app.routers.academic import _class_label as acad_label
    day = _valid_date(date)
    classes = _my_homerooms(request, db)
    c = next((x for x in classes if x.id == cid), classes[0] if classes else None)
    rows, missing = [], 0
    if c:
        studs = sorted(c.students, key=lambda s: (s.seq or 9999, s.name or ""))
        ids = [s.student_id for s in studs if s.student_id]
        recs = {r.student_id: r for r in db.query(Arrival).filter(Arrival.date == day, Arrival.student_id.in_(ids)).all()} if ids else {}
        for i, s in enumerate(studs, 1):
            if not s.student_id:
                missing += 1
                continue
            r = recs.get(s.student_id)
            rows.append({"sid": s.student_id, "no": s.seq or i, "name": s.name, "sex": s.sex or "",
                         "status": r.status if r else ""})
    return templates.TemplateResponse("general_assembly.html", {
        "request": request, "school": get_school(db), "day": day, "day_be": _be(day), "day_input": _be_input(day), "today_iso": _today_iso(),
        "classes": [(x.id, acad_label(x)) for x in classes], "c": c, "c_label": acad_label(c) if c else "",
        "rows": rows, "missing": missing, "states": ASSEMBLY_STATUS, "msg": msg,
        "is_teacher": _is_teacher(request), "month": day[:7],
    })


def _pick_class(request, db, cid):
    classes = _my_homerooms(request, db)
    return next((x for x in classes if x.id == cid), classes[0] if classes else None)


@router.get("/general/assembly/print", response_class=HTMLResponse)
def assembly_print_day(request: Request, db: Session = Depends(get_db), cid: int = 0, date: str = ""):
    """รายงานการเข้าแถวรายวันของห้อง (ครูพิมพ์ได้เฉพาะห้องตัวเอง)"""
    from app.routers.academic import _class_label as acad_label
    day = _valid_date(date)
    c = _pick_class(request, db, cid)
    if not c:
        return RedirectResponse("/general/assembly", status_code=303)
    studs, _ = _class_students(c)
    recs = {r.student_id: r for r in db.query(Arrival).filter(
        Arrival.date == day, Arrival.student_id.in_([s.student_id for s in studs])).all()}
    rows = [{"no": s.seq or i, "name": s.name, "status": recs[s.student_id].status if s.student_id in recs else ""}
            for i, s in enumerate(studs, 1)]
    cnt = {k: sum(1 for r in rows if r["status"] == k) for k in ASSEMBLY_STATUS}
    teacher = c.homeroom.name if getattr(c, "homeroom", None) else ""
    return templates.TemplateResponse("general_assembly_print.html", {
        "request": request, "school": get_school(db), "mode": "day", "c_label": acad_label(c),
        "day_be": _be(day), "rows": rows, "cnt": cnt, "none": sum(1 for r in rows if not r["status"]),
        "states": ASSEMBLY_STATUS, "teacher": teacher,
    })


@router.get("/general/assembly/month", response_class=HTMLResponse)
def assembly_print_month(request: Request, db: Session = Depends(get_db), cid: int = 0, month: str = ""):
    """รายงานการเข้าแถวรายเดือน: นักเรียน x วันที่ + รวมรายคน"""
    import calendar
    from app.routers.academic import _class_label as acad_label
    from app.thai_utils import _THAI_MONTHS
    try:
        y, m = (int(x) for x in (month or _today_iso()[:7]).split("-"))
    except ValueError:
        y, m = (int(x) for x in _today_iso()[:7].split("-"))
    c = _pick_class(request, db, cid)
    if not c:
        return RedirectResponse("/general/assembly", status_code=303)
    studs, _ = _class_students(c)
    pre = f"{y:04d}-{m:02d}-"
    recs = db.query(Arrival).filter(Arrival.date.like(pre + "%"),
                                    Arrival.student_id.in_([s.student_id for s in studs])).all()
    mark = {(r.student_id, int(r.date[8:10])): r.status for r in recs}
    days = sorted({d for (_, d) in mark}) or []
    ndays = calendar.monthrange(y, m)[1]
    sym = {"ontime": "/", "late": "ส", "absent": "ข", "skip": "ด"}
    rows = []
    for i, s in enumerate(studs, 1):
        cells = [sym.get(mark.get((s.student_id, d), ""), "") for d in days]
        tot = {k: sum(1 for d in days if mark.get((s.student_id, d)) == k) for k in sym}
        rows.append({"no": s.seq or i, "name": s.name, "cells": cells, "tot": tot})
    teacher = c.homeroom.name if getattr(c, "homeroom", None) else ""
    return templates.TemplateResponse("general_assembly_print.html", {
        "request": request, "school": get_school(db), "mode": "month", "c_label": acad_label(c),
        "month_be": f"{_THAI_MONTHS[m]} {y + 543}", "days": days, "ndays": ndays, "rows": rows, "teacher": teacher,
    })


@router.post("/general/assembly")
def assembly_save(request: Request, db: Session = Depends(get_db), date: str = Form(""), cid: int = Form(0),
                  marks: str = Form("{}")):
    import json
    day = _valid_date(date)
    c = next((x for x in _my_homerooms(request, db) if x.id == cid), None)
    if not c:
        return RedirectResponse("/general/assembly", status_code=303)
    allowed = {s.student_id for s in c.students if s.student_id}
    try:
        data = json.loads(marks or "{}")
    except ValueError:
        data = {}
    now = datetime.now().strftime("%H:%M")
    n = 0
    touched = []
    for k, v in (data.items() if isinstance(data, dict) else []):
        try:
            sid = int(k)
        except (TypeError, ValueError):
            continue
        if sid not in allowed or (v and v not in ASSEMBLY_STATUS):
            continue
        rec = db.query(Arrival).filter(Arrival.student_id == sid, Arrival.date == day).first()
        if not v:
            if rec:
                db.delete(rec); n += 1; touched.append(sid)
            continue
        if rec:
            rec.status = v
        else:
            db.add(Arrival(student_id=sid, date=day, time=now if day == _today_iso() else "", status=v))
        n += 1
        touched.append(sid)
    db.flush()
    _behavior_sync(db, touched, day)
    db.commit()
    return RedirectResponse(f"/general/assembly?cid={c.id}&date={day}&msg=บันทึกแล้ว {n} คน", status_code=303)


# ============================================================
# ทัศนศึกษา (พานักเรียนไปนอกสถานศึกษา) - ระเบียบ ศธ. พ.ศ. 2562
# ============================================================
def _trip_or_404(db, tid):
    from fastapi import HTTPException
    from app.models import FieldTrip
    t = db.get(FieldTrip, tid)
    if not t:
        raise HTTPException(404)
    return t


def _sched_rows(t, school):
    from app.services.fieldtrip_doc import schedule_rows
    return schedule_rows(t)


def _project_label(p) -> str:
    return f"{p.name} ({p.plan_year})" if p.plan_year else p.name


def _project_from_text(db, text: str):
    """ช่องโครงการแบบพิมพ์ค้นหา: ตรงกับ 'ชื่อ (ปี)' หรือชื่อโครงการ (ถ้าชื่อซ้ำหลายปี เอาปีล่าสุด)"""
    from app.models import Project
    text = (text or "").strip()
    if not text:
        return None
    rows = db.query(Project).filter(Project.active == True).order_by(Project.plan_year.desc()).all()  # noqa: E712
    for p in rows:
        if _project_label(p) == text:
            return p.id
    for p in rows:
        if p.name == text:
            return p.id
    return None


def _person_by_name(db, name: str):
    from app.models import Person
    name = (name or "").strip()
    return db.query(Person).filter(Person.name == name).first() if name else None


def _dt(date_s: str, time_s: str = ""):
    from app.thai_utils import parse_be_date
    d = parse_be_date(date_s or "")
    if not d:
        return None
    hm = _norm_hm(time_s)
    if hm:
        h, m = hm.split(":")
        d = d.replace(hour=int(h), minute=int(m))
    return d


def _float(v, default=0.0):
    try:
        return float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return default


_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.get("/general/trips", response_class=HTMLResponse)
def trips_list(request: Request, db: Session = Depends(get_db)):
    from app.models import FieldTrip
    from app.services import fieldtrip as ft
    trips = db.query(FieldTrip).order_by(FieldTrip.id.desc()).all()
    rows = [{"t": t, "c": ft.counts(t), "total": ft.total_cost(t),
             "warn": sum(1 for lv, _ in ft.warnings(t) if lv in ("error", "warn"))} for t in trips]
    return templates.TemplateResponse("general_trips.html", {
        "request": request, "school": get_school(db), "rows": rows,
        "types": ft.TRIP_TYPES, "status": ft.STATUS})


@router.post("/general/trips/new")
def trip_new(db: Session = Depends(get_db)):
    from app.models import FieldTrip, FieldTripCost
    from app.thai_utils import current_academic_year
    school = get_school(db)
    t = FieldTrip(year=getattr(school, "academic_year", None) or current_academic_year(),
                  title="ทัศนศึกษา", responsible=school.name or "", request_date=datetime.now())
    # รายการที่พบบ่อย - อัตราเว้นว่างให้โรงเรียนกรอกเอง (ระบบไม่เดาอัตรา)
    from app.services.fieldtrip import COST_KINDS
    for i, kind in enumerate(("bus", "meal", "entry", "insurance")):
        k = COST_KINDS[kind]
        t.costs.append(FieldTripCost(seq=i, kind=kind, item="", basis=k["basis"], pay_method=k["pay"],
                                     rate=0, times=1))
    db.add(t)
    db.commit()
    return RedirectResponse(f"/general/trips/{t.id}", status_code=303)


_TRIP_SECS = ("sec-info", "sec-people", "sec-cost", "sec-docs", "sec-buy", "sec-report")


def _trip_warn_step(text: str) -> str:
    """ข้อเตือนตามระเบียบ -> ขั้นตอนที่ต้องไปแก้ (แสดงเฉพาะในขั้นนั้น)"""
    if "ผู้ปกครองไม่อนุญาต" in text or "เตรียมการ" in text:
        return "sec-docs"
    if any(k in text for k in ("ผู้ควบคุม", "ผู้ช่วย", "ครูสตรี", "ครูควบคุม", "ปฐมวัย", "ป.1-3")):
        return "sec-people"
    if text.startswith("ค่า") or any(k in text for k in ("ค่าใช้จ่าย", "งบ", "อัตรา", "ผู้ขาย", "ผู้รับจ้าง")):
        return "sec-cost"
    return "sec-info"


@router.get("/general/trips/{tid}", response_class=HTMLResponse)
def trip_detail(tid: int, request: Request, db: Session = Depends(get_db), msg: str = ""):
    from app.models import Person, Student, Project
    from app.services import fieldtrip as ft
    from app.services.budget import project_budget, project_remaining
    from app.thai_utils import be_date_input
    t = _trip_or_404(db, tid)
    school = get_school(db)
    c = ft.counts(t)
    persons = db.query(Person).filter(Person.active == True).order_by(Person.id).all()  # noqa: E712
    from app.thai_utils import level_key
    students = sorted(db.query(Student).all(),
                      key=lambda s: (level_key(s.level), int(s.room) if (s.room or "").isdigit() else 999,
                                     s.student_no or "", s.name or ""))
    projects = (db.query(Project).filter(Project.active == True)  # noqa: E712
                .order_by(Project.plan_year.desc(), Project.name).all())
    proj = None
    if t.project:
        proj = {"budget": project_budget(t.project), "remaining": project_remaining(t.project)}
    groups = {}
    for s in students:
        groups.setdefault(f"{s.level}/{s.room}" if s.room else (s.level or "ไม่ระบุชั้น"), []).append(s)
    from app.services import approval
    ap_state = None
    if approval.enabled(db):
        ap_state = approval.state(db, "field_trip", t.id, t)
        # ผลจาก ผอ. ปรับสถานะให้เอง (ส่งแล้ว = รออนุญาต, อนุมัติแล้ว = เตรียมเดินทาง)
        code = ap_state.get("code")
        new = None
        if code == "pending" and t.status == "draft":
            new = "requested"
        elif code in ("signed", "approved") and t.status in ("draft", "requested"):
            new = "approved"
        if new:
            t.status = new
            db.commit()
            ap_state = approval.state(db, "field_trip", t.id, t)
    return templates.TemplateResponse("general_trip.html", {
        "request": request, "school": school, "t": t, "c": c, "msg": msg, "ap_state": ap_state,
        "total": ft.total_cost(t), "amounts": {x.id: ft.cost_amount(x, c) for x in t.costs},
        "warnings": [(lv, tx, _trip_warn_step(tx)) for lv, tx in ft.warnings(t)], "types": ft.TRIP_TYPES, "status": ft.STATUS,
        "checklist": ft.checklist_items(t), "done": ft.checklist_done(t),
        "basis": ft.COST_BASIS, "persons": persons, "groups": groups,
        "picked": {s.student_id for s in t.students}, "staff_ids": [s.person_id for s in t.staff],
        "projects": projects, "proj": proj, "approver": ft.approver_title(t, school),
        "d": be_date_input, "reg": ft.REG_NAME,
        "kinds": ft.COST_KINDS, "pays": ft.PAY_METHODS, "vendors": _vendors(db),
        "groups_buy": [dict(g, labels=list(dict.fromkeys(ft.cost_label(x) for x in g["costs"])),
                            mismatch=ft.proc_mismatch(t, g)) for g in ft.procure_groups(t)],
        "travel_total": round(sum(ft.cost_amount(x, c) for x in ft.travel_costs(t)), 2),
        "cash": ft.cash_costs(t), "cash_labels": [ft.cost_label(x) for x in ft.cash_costs(t)],
        "cash_total": round(sum(ft.cost_amount(x, c) for x in ft.cash_costs(t)), 2),
        "project_label": _project_label(t.project) if t.project else "",
        "schedule": _sched_rows(t, school),
        "person_pos": {p.name: p.position or "" for p in persons},
        "need_assist": -(-c["students"] // ft.MAX_PER_ASSISTANT) if c["students"] else 0,
        "cost_warn": {x.id: ft.cost_warnings(x) for x in t.costs},
        "steps": ft.steps(t), "next": ft.next_actions(t), "loan": _loan(db, t),
        "has_proc": _has_module("procurement"), "has_fin": _has_module("finance"),
        "allow_total": sum(ft.cost_amount(x, c) for x in t.costs if x.pay_method == "allowance")})


@router.post("/general/trips/{tid}/save")
async def trip_save(tid: int, request: Request, db: Session = Depends(get_db)):
    import json
    from app.models import Person, Student, FieldTripStaff, FieldTripStudent, FieldTripCost
    from app.services import fieldtrip as ft
    t = _trip_or_404(db, tid)
    f = await request.form()

    def g(k):
        return (f.get(k) or "").strip()

    for k in ("title", "purpose", "place", "province", "route", "vehicle", "lodging", "request_to",
              "result", "result_detail"):
        setattr(t, k, g(k))
    t.trip_type = g("trip_type") if g("trip_type") in ft.TRIP_TYPES else "day"
    t.depart_at = _dt(g("depart_date"), g("depart_time"))
    t.return_at = _dt(g("return_date"), g("return_time"))
    t.request_date = _dt(g("request_date"))
    t.report_date = _dt(g("report_date"))
    t.project_id = _project_from_text(db, g("project_text"))
    # ผู้ควบคุม: พิมพ์ชื่อเองหรือเลือกจากทะเบียน (ถ้าชื่อตรงกับทะเบียน ผูก Person ให้)
    t.controller_name, t.controller_pos = g("controller_name"), g("controller_pos")
    p = _person_by_name(db, t.controller_name)
    t.controller_id = p.id if p else None
    if p and not t.controller_pos:
        t.controller_pos = p.position or ""
    # กำหนดการ
    import json as _json
    sched = []
    for day, tm, act in zip(f.getlist("sch_day"), f.getlist("sch_time"), f.getlist("sch_act")):
        day, tm, act = (day or "").strip(), (tm or "").strip(), (act or "").strip()
        if tm or act or day:
            sched.append({"day": day, "time": tm, "act": act})
    t.schedule = _json.dumps(sched, ensure_ascii=False)
    if g("sch_default"):
        from app.services.fieldtrip_doc import default_schedule
        t.schedule = _json.dumps(default_schedule(t, get_school(db)), ensure_ascii=False)
    if t.result != "ไม่เรียบร้อย":
        t.result_detail = ""
    keys = {k for k, _, _ in ft.checklist_items(t)}
    t.checklist = json.dumps([k for k in f.getlist("check") if k in keys])

    # ผู้ช่วยผู้ควบคุม: รายชื่อพิมพ์เอง/เลือก (ไม่ซ้ำกันและไม่ซ้ำผู้ควบคุม)
    t.staff.clear()
    db.flush()
    seen = {t.controller_name}
    for i, (nm, pos) in enumerate(zip(f.getlist("staff_name"), f.getlist("staff_pos"))):
        nm, pos = (nm or "").strip(), (pos or "").strip()
        if not nm or nm in seen:
            continue
        seen.add(nm)
        p = _person_by_name(db, nm)
        t.staff.append(FieldTripStaff(person_id=p.id if p else None, name=nm,
                                      position=pos or ((p.position or "") if p else ""), seq=i))

    # นักเรียน: คงผลยินยอมเดิมของคนที่ยังอยู่ในรายชื่อ
    want_st = [int(x) for x in f.getlist("student") if str(x).isdigit()]
    old = {s.student_id: s.consent for s in t.students}
    t.students.clear()
    db.flush()
    from app.thai_utils import level_key
    picked = [s for s in (db.get(Student, sid) for sid in dict.fromkeys(want_st)) if s]
    picked.sort(key=lambda s: (level_key(s.level), int(s.room) if (s.room or "").isdigit() else 999,
                               s.student_no or "", s.name or ""))
    for i, s in enumerate(picked):
        if s:
            t.students.append(FieldTripStudent(student_id=s.id, name=s.name, sex=s.sex or "",
                                               level=s.level or "", room=s.room or "", seq=i,
                                               consent=old.get(s.id, "")))

    # ค่าใช้จ่าย (คงลิงก์เรื่องจัดจ้างที่สร้างไปแล้วของแถวเดิม)
    old_proc = {x.id: x.procurement_id for x in t.costs}
    t.costs.clear()
    db.flush()
    rows = zip(f.getlist("cost_id"), f.getlist("cost_kind"), f.getlist("cost_item"), f.getlist("cost_basis"),
               f.getlist("cost_rate"), f.getlist("cost_times"), f.getlist("cost_pay"), f.getlist("cost_vendor"))
    for i, (cid, kind, item, basis, rate, times, pay, vendor) in enumerate(rows):
        kind = kind if kind in ft.COST_KINDS else "other"
        item = (item or "").strip()
        if kind == "other" and not item:
            continue
        pay = pay if pay in ft.PAY_METHODS else ft.COST_KINDS[kind]["pay"]
        vid = int(vendor) if str(vendor).isdigit() and pay == "procure" else None
        pid = old_proc.get(int(cid)) if str(cid).isdigit() else None
        t.costs.append(FieldTripCost(seq=i, kind=kind, item=item,
                                     basis=basis if basis in ft.COST_BASIS else ft.COST_KINDS[kind]["basis"],
                                     rate=_float(rate), times=_float(times, 1.0), pay_method=pay,
                                     vendor_id=vid, procurement_id=pid if vid else None))
    db.commit()
    if g("sch_default"):
        return RedirectResponse(f"/general/trips/{tid}?msg=ใส่กำหนดการตัวอย่างแล้ว แก้ไขได้ตามจริง#sec-sched",
                                status_code=303)
    sec = g("_sec")
    return RedirectResponse(f"/general/trips/{tid}?msg=บันทึกแล้ว" + (f"#{sec}" if sec in _TRIP_SECS else ""),
                            status_code=303)


@router.post("/general/trips/{tid}/consent")
async def trip_consent(tid: int, request: Request, db: Session = Depends(get_db)):
    t = _trip_or_404(db, tid)
    f = await request.form()
    for s in t.students:
        v = f.get(f"c{s.id}", "")
        s.consent = v if v in ("yes", "no") else ""
    db.commit()
    return RedirectResponse(f"/general/trips/{tid}?msg=บันทึกผลการตอบรับแล้ว#consent", status_code=303)


@router.post("/general/trips/{tid}/drop-refused")
def trip_drop_refused(tid: int, db: Session = Depends(get_db)):
    t = _trip_or_404(db, tid)
    for s in [s for s in t.students if s.consent == "no"]:
        t.students.remove(s)
    db.commit()
    return RedirectResponse(f"/general/trips/{tid}?msg=นำนักเรียนที่ผู้ปกครองไม่อนุญาตออกแล้ว#consent",
                            status_code=303)


@router.post("/general/trips/{tid}/status")
def trip_status(tid: int, db: Session = Depends(get_db), status: str = Form("")):
    from app.services import fieldtrip as ft
    t = _trip_or_404(db, tid)
    if status in ft.STATUS:
        t.status = status
        db.commit()
    return RedirectResponse(f"/general/trips/{tid}", status_code=303)


@router.post("/general/trips/{tid}/delete")
def trip_delete(tid: int, db: Session = Depends(get_db)):
    t = _trip_or_404(db, tid)
    db.delete(t)
    db.commit()
    return RedirectResponse("/general/trips", status_code=303)


@router.get("/general/trips/{tid}/doc/{kind}.docx")
def trip_doc(tid: int, kind: str, db: Session = Depends(get_db)):
    from fastapi import HTTPException
    from app.routers.pages import serve_generated
    from app.services import fieldtrip_doc as fd
    t = _trip_or_404(db, tid)
    fn = {"request": fd.render_request_memo, "request_form": fd.render_request,
          "parents": fd.render_parent_letters, "report": fd.render_report_memo,
          "report_form": fd.render_report, "project": fd.render_project, "schedule": fd.render_schedule,
          "signin_students": lambda t, sc: fd.render_signin(t, sc, "students"),
          "signin_staff": lambda t, sc: fd.render_signin(t, sc, "staff"),
          "allowance": fd.render_allowance, "travel": fd.render_travel_claim}.get(kind)
    if not fn:
        raise HTTPException(404)
    return serve_generated(fn(t, get_school(db)), _DOCX, count=False)


@router.post("/general/trips/{tid}/order")
def trip_order(tid: int, db: Session = Depends(get_db)):
    """ออกคำสั่งแต่งตั้งผู้ควบคุม/ผู้ช่วยผู้ควบคุม -> เก็บเป็นคำสั่งโรงเรียน (เลขจากทะเบียนเลขกลาง)"""
    from app.models import SchoolOrder
    from app.services.doc_number import suggest_doc_no, commit_doc_no
    from app.services.fieldtrip_doc import order_body
    from app.thai_utils import current_fiscal_year
    t = _trip_or_404(db, tid)
    o = db.get(SchoolOrder, t.order_id) if t.order_id else None
    subject = f"แต่งตั้งผู้ควบคุมและผู้ช่วยผู้ควบคุมการพานักเรียนไปนอกสถานศึกษา ({t.title})"
    if not o:
        fy = current_fiscal_year()
        o = SchoolOrder(fiscal_year=fy, date=datetime.now(), subject=subject)
        db.add(o)
        db.flush()
        o.order_no = suggest_doc_no(db, "command", fy)
        commit_doc_no(db, "command", fy, o.order_no, source="admin", ref_id=o.id, subject=subject, date=o.date)
        t.order_id = o.id
    o.subject = subject
    o.body = order_body(t, get_school(db))
    db.commit()
    return RedirectResponse(f"/general/trips/{tid}?msg=ออกคำสั่งเลขที่ {o.order_no} แล้ว", status_code=303)


@router.get("/general/trips/{tid}/order.docx")
def trip_order_doc(tid: int, db: Session = Depends(get_db)):
    from fastapi import HTTPException
    from app.models import SchoolOrder
    from app.routers.pages import serve_generated
    from app.services.office_doc import render_order
    t = _trip_or_404(db, tid)
    o = db.get(SchoolOrder, t.order_id) if t.order_id else None
    if not o:
        raise HTTPException(404)
    from app.services.fieldtrip_doc import render_trip_order
    return serve_generated(render_trip_order(t, o, get_school(db)), _DOCX, count=False)


@router.post("/general/trips/{tid}/project-report")
def trip_project_report(tid: int, db: Session = Depends(get_db)):
    """สร้าง/เปิดรายงานโครงการ (ระบบรายงานผลโครงการเดิม) เติมข้อมูลจากการไปทัศนศึกษาให้"""
    import json
    from app.models import ProjectReport
    from app.services import fieldtrip as ft
    t = _trip_or_404(db, tid)
    if not t.project_id:
        return RedirectResponse(f"/general/trips/{tid}?msg=เลือกโครงการในแผนก่อน จึงจะทำรายงานโครงการได้",
                                status_code=303)
    rep = db.get(ProjectReport, t.report_id) if t.report_id else None
    if not rep:
        c = ft.counts(t)

        def lines(s):
            return [x.strip() for x in (s or "").splitlines() if x.strip()]

        qty = lines(t.targets) or [f"นักเรียน จำนวน {c['students']} คน ครูควบคุม จำนวน {c['staff']} คน"]
        rep = ProjectReport(
            project_id=t.project_id, title=t.title or "", date_start=t.depart_at, date_end=t.return_at,
            location=" จังหวัด".join(x for x in (t.place, t.province) if x),
            responsible=t.ctrl_name, responsible_pos=t.ctrl_pos,
            principles=t.principle or "",
            objectives=json.dumps(lines(t.objectives), ensure_ascii=False),
            target_qty=json.dumps(qty, ensure_ascii=False),
            steps_items=json.dumps([{"act": s, "period": "", "who": ""} for s in lines(t.steps)],
                                   ensure_ascii=False),
            budget_planned=ft.total_cost(t), budget_note="ทัศนศึกษา")
        db.add(rep)
        db.flush()
        t.report_id = rep.id
        db.commit()
    return RedirectResponse(f"/project-reports/{rep.id}", status_code=303)



# ---------------- เชื่อมงานพัสดุ / การเงิน ----------------
def _be_year() -> int:
    return datetime.now().year + 543


def _vendors(db):
    from app.models import Vendor
    return db.query(Vendor).order_by(Vendor.name).all()


def _loan(db, t):
    from app.models import MoneyLoan
    return db.get(MoneyLoan, t.loan_id) if t.loan_id else None


def _has_module(key: str) -> bool:
    """โรงเรียนนี้ใช้งานพัสดุ/การเงินได้ไหม (ทัศนศึกษาฟรี แต่ปุ่มสร้างเรื่องต้องใช้งานนั้น)"""
    try:
        from app.tenancy import current_school_id
        from app.accounts import can_use_module
        return bool(can_use_module(current_school_id.get(), key))
    except Exception:
        return True


_UNITS = {"bus": "คัน", "meal": "ชุด", "snack": "ชุด", "lodging": "คน/คืน", "insurance": "คน"}


@router.post("/general/trips/{tid}/vendor")
def trip_vendor_add(tid: int, db: Session = Depends(get_db), name: str = Form(""), owner_name: str = Form(""),
                    tax_id: str = Form(""), phone: str = Form(""), address: str = Form("")):
    """เพิ่มผู้ขาย/ผู้รับจ้างรายใหม่จากหน้าทัศนศึกษา (ทะเบียนผู้ขายเดียวกับงานพัสดุ)"""
    from app.models import Vendor
    _trip_or_404(db, tid)
    if name.strip():
        db.add(Vendor(name=name.strip(), owner_name=owner_name.strip(), tax_id=tax_id.strip(),
                      phone=phone.strip(), address=address.strip()))
        db.commit()
        return RedirectResponse(f"/general/trips/{tid}?msg=เพิ่มผู้ขายแล้ว เลือกได้ในตารางค่าใช้จ่าย#sec-cost",
                                status_code=303)
    return RedirectResponse(f"/general/trips/{tid}#sec-cost", status_code=303)


@router.post("/general/trips/{tid}/procure")
def trip_procure(tid: int, db: Session = Depends(get_db), vendor_id: int = Form(0), inspector_id: int = Form(0)):
    """สร้างเรื่องจัดซื้อ/จัดจ้างในงานพัสดุ 1 เรื่องต่อผู้ขาย จากรายการค่าใช้จ่ายของทัศนศึกษา (สถานะร่าง)"""
    from app.models import Procurement, ProcurementItem, Committee, CommitteeMember, Person
    from app.services import fieldtrip as ft
    from app.thai_utils import current_fiscal_year
    t = _trip_or_404(db, tid)
    back = f"/general/trips/{tid}"
    if not _has_module("procurement"):
        return RedirectResponse(back + "?msg=ต้องใช้งานพัสดุจึงจะสร้างเรื่องจัดซื้อจัดจ้างได้#sec-buy", status_code=303)
    grp = next((g for g in ft.procure_groups(t) if g["vendor_id"] == vendor_id), None)
    if not grp:
        return RedirectResponse(back + "?msg=ไม่พบรายการของผู้ขายนี้#sec-buy", status_code=303)
    if grp["proc"]:
        return RedirectResponse(f"/procurement/{grp['proc'].id}", status_code=303)
    insp = db.get(Person, inspector_id) if inspector_id else None
    if not insp:
        return RedirectResponse(back + "?msg=เลือกผู้ตรวจรับก่อนสร้างเรื่อง#sec-buy", status_code=303)
    c = ft.counts(t)
    ptype = grp["proc_type"]
    labels = [ft.cost_label(x) for x in grp["costs"]]
    subject = f"{ptype}{' '.join(dict.fromkeys(labels))} {t.title or 'ทัศนศึกษา'}".strip()
    when = t.depart_at or datetime.now()
    proc = Procurement(
        fiscal_year=current_fiscal_year(when), subject=subject, proc_type=ptype, proc_case="normal",
        project_id=t.project_id, project_name=t.project.name if t.project else "",
        purpose=(f"เพื่อใช้ในการพานักเรียนไปนอกสถานศึกษา {t.purpose or ''} ณ {t.place or ''} "
                 f"จำนวนนักเรียน {c['students']} คน ครู {c['staff']} คน").strip(),
        total_amount=grp["total"], vendor_id=vendor_id, status="ร่าง",
        request_date=datetime.now(), delivery_due_date=t.depart_at, inspection_mode="single",
        delivery_days=max(1, (when.date() - datetime.now().date()).days) if t.depart_at else 7)
    for x in grp["costs"]:
        heads = {"student": c["students"], "person": c["people"], "staff": c["staff"]}.get(x.basis, 1)
        qty = round(heads * (x.times or 1), 2)
        proc.items.append(ProcurementItem(name=ft.cost_label(x), quantity=qty,
                                          unit=_UNITS.get(x.kind, "รายการ"), unit_price=x.rate or 0))
    ins = Committee(kind="inspect", mode="single")
    ins.members.append(CommitteeMember(name=insp.name, position=insp.position or "ครู",
                                       role="ผู้ตรวจรับพัสดุ", seq=1))
    proc.committees.append(ins)
    db.add(proc)
    db.flush()
    for x in grp["costs"]:
        x.procurement_id = proc.id
    db.commit()
    return RedirectResponse(f"/procurement/{proc.id}", status_code=303)


@router.post("/general/trips/{tid}/loan")
def trip_loan(tid: int, db: Session = Depends(get_db), borrower_id: int = Form(0)):
    """สร้างสัญญายืมเงิน (แบบ 8500) สำหรับรายการที่จ่ายเป็นเงินสดระหว่างทาง"""
    import json
    from app.models import MoneyLoan, Person
    from app.services import fieldtrip as ft
    from app.thai_utils import current_fiscal_year
    t = _trip_or_404(db, tid)
    back = f"/general/trips/{tid}"
    if not _has_module("finance"):
        return RedirectResponse(back + "?msg=ต้องใช้งานการเงินจึงจะสร้างสัญญายืมเงินได้#sec-buy", status_code=303)
    if t.loan_id and db.get(MoneyLoan, t.loan_id):
        return RedirectResponse("/finance/loans", status_code=303)
    who = db.get(Person, borrower_id) if borrower_id else None
    if not who:
        return RedirectResponse(back + "?msg=เลือกผู้ยืมเงินก่อน#sec-buy", status_code=303)
    c = ft.counts(t)
    items = [{"name": ft.cost_label(x), "amount": ft.cost_amount(x, c)} for x in ft.cash_costs(t)]
    school = get_school(db)
    name = (school.name or "").strip()
    ln = MoneyLoan(fiscal_year=current_fiscal_year(t.depart_at or datetime.now()), date=datetime.now(),
                   borrower=who.name, position=who.position or "ครู",
                   submit_to=head_title(school),
                   fund_from=(t.project.name if t.project else ""),
                   project_id=t.project_id,
                   purpose=f"พานักเรียนไปนอกสถานศึกษา {t.title or ''} ณ {t.place or ''}".strip(),
                   items=json.dumps(items, ensure_ascii=False),
                   amount=round(sum(i["amount"] for i in items), 2), within_days=15,
                   note=f"ทัศนศึกษา #{t.id}")
    db.add(ln)
    db.flush()
    t.loan_id = ln.id
    db.commit()
    return RedirectResponse(back + "?msg=สร้างสัญญายืมเงินแล้ว ดาวน์โหลด/บันทึกส่งใช้ได้ที่งานการเงิน#sec-buy",
                            status_code=303)



@router.post("/general/trips/{tid}/procure-sync")
def trip_procure_sync(tid: int, db: Session = Depends(get_db), vendor_id: int = Form(0)):
    """อัปเดตเรื่องจัดจ้าง (ที่ยังเป็นร่าง) ให้ตรงกับทัศนศึกษา: รายการ ยอด วันส่งมอบ โครงการ
    เรื่องที่อนุมัติแล้วไม่แตะรายการ/ยอด (อาจเป็นราคาจริงตามใบเสนอราคา) แก้แค่วันและโครงการ"""
    from app.models import ProcurementItem
    from app.services import fieldtrip as ft
    t = _trip_or_404(db, tid)
    g = next((g for g in ft.procure_groups(t) if g["vendor_id"] == vendor_id and g["proc"]), None)
    if not g:
        return RedirectResponse(f"/general/trips/{tid}#sec-buy", status_code=303)
    proc = g["proc"]
    proc.delivery_due_date = t.depart_at or proc.delivery_due_date
    proc.project_id = t.project_id
    proc.project_name = t.project.name if t.project else ""
    if proc.status == "ร่าง":
        c = ft.counts(t)
        proc.items.clear()
        for x in g["costs"]:
            heads = {"student": c["students"], "person": c["people"], "staff": c["staff"]}.get(x.basis, 1)
            proc.items.append(ProcurementItem(name=ft.cost_label(x), quantity=round(heads * (x.times or 1), 2),
                                              unit=_UNITS.get(x.kind, "รายการ"), unit_price=x.rate or 0))
        proc.total_amount = g["total"]
    db.commit()
    return RedirectResponse(f"/general/trips/{tid}?msg=อัปเดตเรื่อง{g['proc_type']}กับ {g['vendor'].name} แล้ว#sec-buy",
                            status_code=303)



@router.post("/general/trips/{tid}/vendor.json")
async def trip_vendor_json(tid: int, request: Request, db: Session = Depends(get_db)):
    """เพิ่มผู้ขาย/ผู้รับจ้างจากช่องในแต่ละรายการค่าใช้จ่าย (ไม่รีโหลดหน้า ข้อมูลที่กรอกค้างไม่หาย)"""
    from app.models import Vendor
    _trip_or_404(db, tid)
    f = await request.form()
    name = (f.get("name") or "").strip()
    if not name:
        return JSONResponse({"error": "กรอกชื่อผู้ขาย/ผู้รับจ้าง"}, status_code=400)
    v = db.query(Vendor).filter(Vendor.name == name).first()
    if not v:
        v = Vendor(name=name, owner_name=(f.get("owner_name") or "").strip(), tax_id=(f.get("tax_id") or "").strip(),
                   phone=(f.get("phone") or "").strip(), address=(f.get("address") or "").strip())
        db.add(v)
        db.commit()
    return {"id": v.id, "name": v.name}


@router.post("/general/trips/{tid}/schedule-default")
def trip_schedule_default(tid: int, db: Session = Depends(get_db)):
    """ใส่กำหนดการตัวอย่าง (คำนวณจากเวลาไป-กลับ) ทับของเดิม"""
    import json
    from app.services.fieldtrip_doc import default_schedule
    t = _trip_or_404(db, tid)
    t.schedule = json.dumps(default_schedule(t, get_school(db)), ensure_ascii=False)
    db.commit()
    return RedirectResponse(f"/general/trips/{tid}?msg=ใส่กำหนดการตัวอย่างแล้ว แก้ไขได้ตามจริง#sec-sched", status_code=303)


# ============================================================
# คะแนนความประพฤตินักเรียน (ระเบียบ ศธ. ว่าด้วยการลงโทษนักเรียน 2548 ข้อ 9: โรงเรียนกำหนดเอง + บันทึกหลักฐาน)
# ครูทุกคนหัก/เพิ่มคะแนนได้ทุกห้อง (เช่น ครูเวร) ลบได้เฉพาะคนที่บันทึกหรือเจ้าหน้าที่ ตั้งกติกาได้เฉพาะเจ้าหน้าที่
# ============================================================
def _bh_staff(request) -> bool:
    return not _is_teacher(request)


def _bh_who(request):
    ss = request.session
    return (ss.get("name") or ss.get("username") or ""), (int(ss["person_id"]) if ss.get("person_id") else None)


def _bh_rows(db, c, year):
    from app.services import behavior
    studs, _ = _class_students(c)
    sc = behavior.scores(db, year, [s.student_id for s in studs])
    st = behavior.setting(db)
    return [{"sid": s.student_id, "seq": s.seq or "", "name": s.name, "sex": getattr(s, "sex", "") or "",
             "score": sc.get(s.student_id, st.full), "level": behavior.level(sc.get(s.student_id, st.full), st)} for s in studs]


def _letters_of(db, sid):
    from app.models import BehaviorLetter
    return db.query(BehaviorLetter).filter_by(student_id=sid).order_by(BehaviorLetter.id.desc()).all()


def _bh_back(url, msg):
    url = url if (url or "").startswith("/general/behavior") else "/general/behavior"
    return RedirectResponse(url + ("&" if "?" in url else "?") + "msg=" + msg, status_code=303)


@router.get("/general/behavior", response_class=HTMLResponse)
def behavior_page(request: Request, db: Session = Depends(get_db), cid: int = 0, msg: str = ""):
    from app.routers.academic import _acad_year, _class_label as acad_label
    from app.services import behavior
    from app.models import AcadClass, BehaviorRecord
    from app.thai_utils import level_key
    y = _acad_year(db)
    st = behavior.setting(db)
    mine = _my_homerooms(request, db)
    allc = sorted(db.query(AcadClass).filter(AcadClass.year == y).all(),
                  key=lambda c: (level_key(c.level or ""), int(c.room) if (c.room or "").isdigit() else 999))
    c = db.get(AcadClass, cid) if cid else (mine[0] if mine else (allc[0] if allc else None))
    if c and any(not s.student_id for s in c.students):
        # นักเรียนที่ครูเพิ่มตรงในห้องยังไม่ผูกทะเบียนกลาง ผูกให้ (คะแนนอ้าง Student.id ข้ามปีได้)
        from app.routers.student_portal import _link_registry
        _link_registry(db, c)
        db.refresh(c)
    rows = _bh_rows(db, c, y) if c else []
    recent = (db.query(BehaviorRecord).filter(BehaviorRecord.year == y)
              .order_by(BehaviorRecord.id.desc()).limit(8).all())
    names = {s.id: (s.name, _class_label(s)) for s in db.query(Student).filter(
        Student.id.in_([r.student_id for r in recent] or [0]))}
    return templates.TemplateResponse("general_behavior.html", {
        "request": request, "school": get_school(db), "year": y, "bst": st,
        "classes": allc, "mine_ids": [k.id for k in mine], "c": c, "class_label": acad_label,
        "rows": rows, "rules": behavior.rules(db), "students": _student_rows(db),
        "recent": recent, "names": names, "levels": behavior.LEVEL_LABEL,
        "is_staff": _bh_staff(request), "msg": msg, "today_input": _be_input(_today_iso()), "be": _be,
    })


@router.post("/general/behavior/add")
def behavior_add(request: Request, db: Session = Depends(get_db), student_ids: str = Form(""),
                 rule_id: int = Form(0), kind: str = Form("minus"), points: str = Form(""),
                 label: str = Form(""), date: str = Form(""), note: str = Form(""),
                 back: str = Form("")):
    from app.routers.academic import _acad_year
    from app.services import behavior
    from app.models import BehaviorRule
    y = _acad_year(db)
    rule = db.get(BehaviorRule, rule_id) if rule_id else None
    if rule:
        kind, pts, lab = rule.kind, rule.points, rule.name
    else:
        try:
            pts = abs(int(points or 0))
        except ValueError:
            pts = 0
        lab = (label or "").strip()
    if not pts or not lab:
        return _bh_back(back, "เลือกรายการ หรือกรอกชื่อรายการและคะแนนก่อน")
    signed = pts if kind == "plus" else -pts
    who, pid = _bh_who(request)
    ids = []
    for x in (student_ids or "").split(","):
        x = x.strip()
        if x.isdigit() and db.get(Student, int(x)):
            ids.append(int(x))
    ids = list(dict.fromkeys(ids))
    if not ids:
        return _bh_back(back, "ยังไม่ได้เลือกนักเรียน")
    for sid in ids:
        behavior.add(db, year=y, student_id=sid, points=signed, label=lab, day=_valid_date(date),
                     rule_id=rule.id if rule else None,
                     source="repair" if (kind == "plus" and "ซ่อม" in lab) else "manual",
                     note=note, by_name=who, by_pid=pid)
    db.commit()
    return _bh_back(back, f"บันทึกแล้ว {len(ids)} คน")


@router.get("/general/behavior/s/{sid}", response_class=HTMLResponse)
def behavior_student(sid: int, request: Request, db: Session = Depends(get_db), msg: str = ""):
    from fastapi import HTTPException
    from app.routers.academic import _acad_year
    from app.services import behavior
    stu = db.get(Student, sid)
    if not stu:
        raise HTTPException(404)
    y = _acad_year(db)
    st = behavior.setting(db)
    score = behavior.scores(db, y, [sid])[sid]
    _who, pid = _bh_who(request)
    staff = _bh_staff(request)
    return templates.TemplateResponse("general_behavior_student.html", {
        "request": request, "school": get_school(db), "year": y, "bst": st, "stu": stu,
        "cls": _class_label(stu), "score": score, "level": behavior.level(score, st),
        "levels": behavior.LEVEL_LABEL, "hist": behavior.history(db, y, sid), "rules": behavior.rules(db),
        "letters": _letters_of(db, sid),
        "be": _be, "staff": staff, "pid": pid, "msg": msg, "today_input": _be_input(_today_iso()),
    })


@router.post("/general/behavior/r/{rid}/delete")
def behavior_delete(rid: int, request: Request, db: Session = Depends(get_db)):
    from fastapi import HTTPException
    from app.models import BehaviorRecord
    r = db.get(BehaviorRecord, rid)
    if not r:
        raise HTTPException(404)
    _who, pid = _bh_who(request)
    if not (_bh_staff(request) or (pid and r.by_pid == pid)):
        raise HTTPException(403, "ลบได้เฉพาะคนที่บันทึก หรือเจ้าหน้าที่")
    sid = r.student_id
    db.delete(r)
    db.commit()
    return RedirectResponse(f"/general/behavior/s/{sid}?msg=ลบรายการแล้ว", status_code=303)


def _letter_ctx(request, db, stu, kind, saved=None):
    from app.routers.academic import _acad_year
    from app.services import behavior
    y = saved.year if saved else _acad_year(db)
    score = saved.score if (saved and saved.score is not None) else behavior.scores(db, y, [stu.id])[stu.id]
    hist = [r for r in behavior.history(db, y, stu.id) if r.points < 0
            and (not saved or r.date <= saved.date)][:12]
    school = get_school(db)
    return {
        "request": request, "school": school, "stu": stu, "cls": _class_label(stu), "score": score,
        "full": behavior.setting(db).full, "hist": hist, "kind": kind, "saved": saved,
        "cases_on": set((saved.cases or "").split(",")) if saved else set(),
        "facts": saved.facts if saved else "", "meet": saved.meet if saved else "",
        "be": _be, "today": _be(saved.date if saved else _today_iso()), "year": y, "head": head_title(school),
    }


@router.get("/general/behavior/s/{sid}/letter", response_class=HTMLResponse)
def behavior_letter(sid: int, request: Request, db: Session = Depends(get_db), kind: str = "parent"):
    """ร่างหนังสือเชิญผู้ปกครองพบ / บันทึกทัณฑ์บน (ข้อ 8: ทำเป็นหนังสือ ผู้ปกครองลงชื่อรับทราบ)"""
    from fastapi import HTTPException
    stu = db.get(Student, sid)
    if not stu:
        raise HTTPException(404)
    return templates.TemplateResponse("general_behavior_letter.html",
                                      _letter_ctx(request, db, stu, "probation" if kind == "probation" else "parent"))


@router.post("/general/behavior/s/{sid}/letter")
def behavior_letter_save(sid: int, request: Request, db: Session = Depends(get_db), kind: str = Form("parent"),
                         cases: str = Form(""), facts: str = Form(""), meet: str = Form("")):
    """เก็บหนังสือที่ออกไว้เป็นหลักฐาน (ข้อ 9) แล้วเปิดฉบับที่บันทึกเพื่อพิมพ์"""
    from fastapi import HTTPException
    from app.models import BehaviorLetter
    from app.routers.academic import _acad_year
    from app.services import behavior
    stu = db.get(Student, sid)
    if not stu:
        raise HTTPException(404)
    y = _acad_year(db)
    who, pid = _bh_who(request)
    ok_cases = ",".join(c for c in (cases or "").split(",") if c in ("1", "2", "3", "4"))
    lt = BehaviorLetter(student_id=sid, year=y, kind="probation" if kind == "probation" else "parent",
                        date=_today_iso(), cases=ok_cases, facts=(facts or "").strip()[:3000],
                        meet=(meet or "").strip()[:200], score=behavior.scores(db, y, [sid])[sid],
                        by_name=who[:120], by_pid=pid)
    db.add(lt)
    db.commit()
    return RedirectResponse(f"/general/behavior/l/{lt.id}?print=1", status_code=303)


@router.get("/general/behavior/l/{lid}", response_class=HTMLResponse)
def behavior_letter_view(lid: int, request: Request, db: Session = Depends(get_db)):
    from fastapi import HTTPException
    from app.models import BehaviorLetter
    lt = db.get(BehaviorLetter, lid)
    stu = db.get(Student, lt.student_id) if lt else None
    if not lt or not stu:
        raise HTTPException(404)
    return templates.TemplateResponse("general_behavior_letter.html", _letter_ctx(request, db, stu, lt.kind, lt))


@router.post("/general/behavior/l/{lid}/delete")
def behavior_letter_delete(lid: int, request: Request, db: Session = Depends(get_db)):
    from fastapi import HTTPException
    from app.models import BehaviorLetter
    lt = db.get(BehaviorLetter, lid)
    if not lt:
        raise HTTPException(404)
    _who, pid = _bh_who(request)
    if not (_bh_staff(request) or (pid and lt.by_pid == pid)):
        raise HTTPException(403, "ลบได้เฉพาะคนที่ออกหนังสือ หรือเจ้าหน้าที่")
    sid = lt.student_id
    db.delete(lt)
    db.commit()
    return RedirectResponse(f"/general/behavior/s/{sid}?msg=ลบหนังสือแล้ว", status_code=303)


@router.get("/general/behavior/settings", response_class=HTMLResponse)
def behavior_settings_page(request: Request, db: Session = Depends(get_db), msg: str = ""):
    from fastapi import HTTPException
    from app.services import behavior
    if not _bh_staff(request):
        raise HTTPException(403, "ตั้งกติกาคะแนนได้เฉพาะเจ้าหน้าที่ / ไอดีหลัก")
    return templates.TemplateResponse("general_behavior_settings.html", {
        "request": request, "school": get_school(db), "bst": behavior.setting(db),
        "rules": behavior.rules(db, active_only=False), "msg": msg,
    })


@router.post("/general/behavior/settings")
async def behavior_settings_save(request: Request, db: Session = Depends(get_db)):
    from fastapi import HTTPException
    from app.services import behavior
    from app.models import BehaviorRule
    if not _bh_staff(request):
        raise HTTPException(403)
    f = await request.form()

    def num(k, d, lo=0, hi=1000):
        try:
            return max(lo, min(hi, int(str(f.get(k, d)).strip() or d)))
        except ValueError:
            return d
    st = behavior.setting(db)
    st.full = num("full", 100, 1)
    st.warn_parent = num("warn_parent", 70)
    st.warn_probation = num("warn_probation", 50)
    st.auto_late = num("auto_late", 0, 0, 100)
    st.auto_skip = num("auto_skip", 0, 0, 100)
    for r in db.query(BehaviorRule).all():
        if f.get(f"del_{r.id}"):
            r.active = False            # ไม่ลบจริง ประวัติเดิมยังอ้างชื่อได้
            continue
        if f"n_{r.id}" in f:
            r.name = ((f.get(f"n_{r.id}") or "").strip()[:200]) or r.name
            r.points = num(f"p_{r.id}", r.points, 1, 100)
            r.active = True
    for kind in ("minus", "plus"):
        nm = (f.get(f"new_{kind}_name") or "").strip()
        if nm:
            db.add(BehaviorRule(kind=kind, name=nm[:200], points=num(f"new_{kind}_pts", 5, 1, 100), seq=999))
    db.commit()
    return RedirectResponse("/general/behavior/settings?msg=บันทึกแล้ว", status_code=303)
