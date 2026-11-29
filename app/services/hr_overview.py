"""ข้อมูลหน้าภาพรวมงานบุคคล (/hr)

- ตัวเลขบนสุด: รอบุคคลตรวจ / รอ ผอ. / อนุมัติใน 7 วันที่ผ่านมา (รวมใบลาและไปราชการ)
- คำขอที่ต้องดำเนินการ (รอบุคคลตรวจ) แยกแท็บใบลา / ไปราชการ
- วันนี้ใครไม่อยู่โรงเรียน: จากทะเบียนวันลาและทะเบียนไปราชการ (เฉพาะที่อนุมัติ/ลงทะเบียนแล้ว)
- ความเคลื่อนไหวล่าสุด: จากเวลาที่บันทึกไว้ในคำขอ (ส่ง ตรวจ อนุมัติ)
"""
from __future__ import annotations

from datetime import datetime, timedelta


def _ago(t: datetime, now: datetime) -> str:
    s = int((now - t).total_seconds())
    if s < 60:
        return "เมื่อสักครู่"
    if s < 3600:
        return f"{s // 60} นาทีที่แล้ว"
    if s < 86400:
        return f"{s // 3600} ชั่วโมงที่แล้ว"
    d = s // 86400
    return "เมื่อวาน" if d == 1 else f"{d} วันที่แล้ว"


def _name(r):
    return r.person.name if getattr(r, "person", None) else "ไม่ระบุชื่อ"


def overview(db, persons) -> dict:
    from app.models import LeaveRecord, LeaveRequest, TravelRecord, TravelRequest
    from app.services.module_setup import person_checks
    now = datetime.now()
    today = now.date()
    week = now - timedelta(days=7)
    leaves = db.query(LeaveRequest).all()
    trips = db.query(TravelRequest).all()

    def cnt(rows, st):
        return sum(1 for r in rows if r.status == st)
    n_hr = cnt(leaves, "pending") + cnt(trips, "pending")
    n_dir = cnt(leaves, "personnel") + cnt(trips, "personnel")
    n_ok7 = sum(1 for r in leaves + trips if r.status == "approved" and r.decided_at and r.decided_at >= week)

    # คำขอรอบุคคลตรวจ (เก่าสุดก่อน)
    todo = []
    for r in leaves:
        if r.status == "pending":
            todo.append({"kind": "leave", "name": _name(r), "img": "calendar",
                         "detail": f"{r.leave_type or 'ลา'}  {_d(r.start_date, r.end_date)}  {(r.days or 0):g} วัน",
                         "href": f"/hr/leave-requests/{r.id}", "at": r.submitted_at or now})
    for r in trips:
        if r.status == "pending":
            todo.append({"kind": "travel", "name": _name(r), "img": "trip",
                         "detail": f"{r.subject or 'ไปราชการ'}  {_d(r.start_date, r.end_date)}"
                                   + ("  ขอเบิกค่าเดินทาง" if r.reimburse == "yes" else ""),
                         "href": f"/hr/travel-requests/{r.id}", "at": r.submitted_at or now})
    todo.sort(key=lambda x: x["at"])

    # วันนี้ใครไม่อยู่โรงเรียน
    t0, t1 = datetime(today.year, today.month, today.day), datetime(today.year, today.month, today.day, 23, 59, 59)
    away = []
    for r in db.query(LeaveRecord).filter(LeaveRecord.start_date <= t1).all():
        if (r.end_date or r.start_date) and (r.end_date or r.start_date) >= t0:
            away.append({"name": _name(r), "what": _LEAVE_TH.get(r.leave_type, r.leave_type or "ลา"), "dot": "#8b5cf6"})
    for r in db.query(TravelRecord).filter(TravelRecord.start_date <= t1).all():
        if (r.end_date or r.start_date) and (r.end_date or r.start_date) >= t0:
            away.append({"name": _name(r), "what": "ไปราชการ", "dot": "#f59e0b"})

    incomplete = sum(1 for p in persons if not all(c["ok"] for c in person_checks(p)))

    # ความเคลื่อนไหวล่าสุด
    ev = []
    for rows, kind in ((leaves, "ใบลา"), (trips, "คำขอไปราชการ")):
        for r in rows:
            n = _name(r)
            if r.submitted_at:
                ev.append((r.submitted_at, "send", f"{n} ส่ง{kind}"))
            if r.personnel_at:
                ev.append((r.personnel_at, "undo" if r.status == "returned" else "file",
                           f"ส่ง{kind}ของ {n} กลับให้แก้" if r.status == "returned" else f"ส่ง{kind}ของ {n} ให้ ผอ. พิจารณา"))
            if r.decided_at and r.status in ("approved", "rejected"):
                ev.append((r.decided_at, "check" if r.status == "approved" else "x",
                           f"ผอ. อนุมัติ{kind}ของ {n}" if r.status == "approved" else f"ไม่อนุมัติ{kind}ของ {n}"))
    ev.sort(key=lambda x: x[0], reverse=True)
    activity = [{"icon": ic, "text": tx, "ago": _ago(t, now)} for t, ic, tx in ev[:6]]

    return {"n_hr": n_hr, "n_dir": n_dir, "n_ok7": n_ok7, "todo": todo[:5], "n_todo": len(todo),
            "n_todo_leave": sum(1 for x in todo if x["kind"] == "leave"),
            "n_todo_travel": sum(1 for x in todo if x["kind"] == "travel"),
            "away": away, "today": today, "incomplete": incomplete, "activity": activity}


_LEAVE_TH = {"sick": "ลาป่วย", "personal": "ลากิจ", "vacation": "ลาพักผ่อน", "maternity": "ลาคลอดบุตร",
             "ordain": "ลาอุปสมบท"}


def _d(a, b) -> str:
    from app.thai_utils import thai_date_short
    if not a:
        return ""
    return thai_date_short(a) + (f" ถึง {thai_date_short(b)}" if b and b != a else "")
