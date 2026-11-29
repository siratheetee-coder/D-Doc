"""สถิติการลาในรอบครึ่งปี (ลาป่วย + ลากิจ) นับจากทะเบียนวันลา

รอบ: 1 ต.ค. ถึง 31 มี.ค. และ 1 เม.ย. ถึง 30 ก.ย.
นับ 1 รายการลา = 1 ครั้ง (ลาครึ่งวันก็นับ 1 ครั้ง) วันลารวมครึ่งวันเป็น 0.5
เกณฑ์วัน 23 วันทำการต่อครึ่งปี เกณฑ์ครั้งโรงเรียนตั้งเอง (ค่าเริ่ม 6)
"""
from __future__ import annotations

from datetime import date, datetime

DAY_LIMIT = 23
COUNT_TYPES = ("sick", "personal")
_TH_M = ["", "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]

HALF_LABEL = {"am": "ครึ่งวันเช้า", "pm": "ครึ่งวันบ่าย"}


def half_period(d: date | datetime | None) -> tuple[date, date]:
    d = d or date.today()
    if isinstance(d, datetime):
        d = d.date()
    if d.month >= 10:
        return date(d.year, 10, 1), date(d.year + 1, 3, 31)
    if d.month <= 3:
        return date(d.year - 1, 10, 1), date(d.year, 3, 31)
    return date(d.year, 4, 1), date(d.year, 9, 30)


def _label(a: date, b: date) -> str:
    return f"{a.day} {_TH_M[a.month]} {a.year + 543} ถึง {b.day} {_TH_M[b.month]} {b.year + 543}"


def fmt_days(v) -> str:
    return f"{(v or 0):g}"


def leave_stats(db, person_id, on=None, times_limit=None, extra=None, exclude_req=None) -> dict:
    """extra = (days) ของใบลาที่กำลังพิจารณาซึ่งยังไม่ลงทะเบียน นับรวมให้เห็นผลหลังอนุมัติ"""
    from app.models import LeaveRecord, School
    a, b = half_period(on)
    if times_limit is None:
        s = db.query(School).first()
        times_limit = (getattr(s, "leave_times_limit", None) or 6) if s else 6
    rows = (db.query(LeaveRecord).filter(LeaveRecord.person_id == person_id,
                                         LeaveRecord.leave_type.in_(COUNT_TYPES),
                                         LeaveRecord.start_date >= datetime(a.year, a.month, a.day),
                                         LeaveRecord.start_date < datetime(b.year, b.month, b.day, 23, 59, 59))
            .all())
    # ใบลาที่ยังรอพิจารณา (ยังไม่ลงทะเบียน) นับรวมด้วย ให้ครูเห็นผลก่อนอนุมัติ
    from app.models import LeaveRequest
    _key = {"ลาป่วย": "sick", "ลากิจ": "personal", "ลากิจส่วนตัว": "personal"}
    pend = [q for q in db.query(LeaveRequest).filter(
                LeaveRequest.person_id == person_id, LeaveRequest.status.in_(("pending", "personnel")),
                LeaveRequest.record_id.is_(None), LeaveRequest.start_date >= a, LeaveRequest.start_date <= b).all()
            if q.id != exclude_req and _key.get((q.leave_type or "").strip()) in COUNT_TYPES]
    times = len(rows) + len(pend)
    days = sum((r.days or 0) for r in rows) + sum((q.days or 0) for q in pend)
    sick = sum(1 for r in rows if r.leave_type == "sick")
    if extra is not None:
        times += 1
        days += extra or 0

    def lvl(v, lim):
        return "over" if v > lim else ("near" if v >= lim - 1 else "ok")
    lt, ld = lvl(times, times_limit), lvl(days, DAY_LIMIT)
    level = "over" if "over" in (lt, ld) else ("near" if "near" in (lt, ld) else "ok")
    return {"label": _label(a, b), "times": times, "days": days, "days_txt": fmt_days(days),
            "sick": sick, "personal": len(rows) - sick, "times_limit": times_limit,
            "day_limit": DAY_LIMIT, "level": level, "times_level": lt, "days_level": ld,
            "with_current": extra is not None, "pending": len(pend),
            "rec_times": len(rows), "rec_days_txt": fmt_days(sum((r.days or 0) for r in rows))}


# ---------- นับจำนวนวันลา (ใช้ทั้งฝั่งครูและเจ้าหน้าที่) ----------
# ลาป่วย ลากิจ ลาพักผ่อน นับเฉพาะวันทำการ (ไม่นับเสาร์ อาทิตย์ วันหยุดราชการ)
# ลาประเภทอื่น (คลอดบุตร อุปสมบท ฯลฯ) นับวันต่อเนื่องตามปฏิทิน
WORKDAY_TYPES = ("ลาป่วย", "ลากิจ", "ลากิจส่วนตัว", "ลาพักผ่อน")


def count_leave_days(sd, ed, leave_type="", half_day="") -> dict:
    """คืน {days, calendar, skipped:[(วันที่, เหตุ)], workday_rule}"""
    from datetime import timedelta
    from app.services.thai_holidays import check_date
    if not sd:
        return {"days": 0, "calendar": 0, "skipped": [], "workday_rule": False}
    ed = ed if ed and ed >= sd else sd
    if half_day in ("am", "pm"):
        return {"days": 0.5, "calendar": 1, "skipped": [], "workday_rule": True}
    cal = (ed - sd).days + 1
    rule = (leave_type or "").strip() in WORKDAY_TYPES
    if not rule or cal > 400:
        return {"days": cal, "calendar": cal, "skipped": [], "workday_rule": False}
    skipped, n, d = [], 0, sd
    while d <= ed:
        c = check_date(d)
        if c:
            skipped.append((d, c["label"]))
        else:
            n += 1
        d += timedelta(days=1)
    return {"days": n, "calendar": cal, "skipped": skipped, "workday_rule": True}
