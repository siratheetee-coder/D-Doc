"""ข้อมูลการใช้งานสำหรับโครงการวิจัย TDRI (TOR ข้อ 3.3)

ใช้เฉพาะโรงเรียนที่ติดเครื่องหมาย Tenant.research_pilot
สรุปเป็นรายโรงเรียนรายเดือน ไม่มีชื่อครู (ครูนับเป็นจำนวนบัญชีเท่านั้น)

แหล่งข้อมูล
  - usage_day ใน accounts.db: วันที่ใช้ บัญชีที่เข้าใช้ ครั้งที่บันทึก เอกสารที่ออก งานที่ใช้ เวลาที่อยู่ในระบบ
  - ฐานข้อมูลโรงเรียน: ปริมาณงานจริง (เรื่องจัดซื้อจ้าง รายการรับจ่ายเงิน รอบอาหารกลางวัน)
"""
import json
from datetime import date, datetime, timedelta

FOCUS = (("procurement", "พัสดุ"), ("finance", "การเงิน"), ("lunch", "อาหารกลางวัน"))
TH_MONTH = ["", "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]
# เวลาในระบบต่อวัน: ช่วงตั้งแต่เข้าครั้งแรกถึงครั้งสุดท้ายของวัน ตัดไม่เกิน 8 ชม. (ลืมเปิดค้างไว้)
_MAX_MIN_PER_DAY = 480


def month_label(ym: str) -> str:
    y, m = ym.split("-")
    return f"{TH_MONTH[int(m)]} {int(y) + 543}"


def months_between(start: date, end: date) -> list:
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def pilots(acc_db):
    from app.accounts import Tenant
    return acc_db.query(Tenant).filter(Tenant.research_pilot.is_(True)).order_by(Tenant.name).all()


def _blank():
    return {"days": set(), "users": set(), "hits": 0, "writes": 0, "docs": 0, "minutes": 0,
            "mods": {k: 0 for k, _ in FOCUS}, "procs": 0, "procs_paid": 0, "txns": 0, "lunch": 0}


def _work(tid, months):
    """ปริมาณงานจริงจากฐานข้อมูลโรงเรียน แยกเดือน (เปิดผ่าน session_for เท่านั้น ห้ามเปิดไฟล์ .db เอง)"""
    from app.tenancy import session_for
    from app.models import Procurement, FinanceTxn, LunchHireRound
    out = {ym: {"procs": 0, "procs_paid": 0, "txns": 0, "lunch": 0} for ym in months}
    try:
        db = session_for(tid)
    except Exception:  # noqa: BLE001
        return out
    try:
        def ym(d):
            return f"{d.year:04d}-{d.month:02d}" if d else None
        for created, status in db.query(Procurement.created_at, Procurement.status):
            k = ym(created)
            if k in out:
                out[k]["procs"] += 1
                if status == "เบิกจ่ายแล้ว":
                    out[k]["procs_paid"] += 1
        for (d,) in db.query(FinanceTxn.date):
            k = ym(d)
            if k in out:
                out[k]["txns"] += 1
        for (d,) in db.query(LunchHireRound.start_date):
            k = ym(d)
            if k in out:
                out[k]["lunch"] += 1
    except Exception:  # noqa: BLE001
        pass
    finally:
        db.close()
    return out


def collect(acc_db, start: date, end: date, with_work: bool = True) -> dict:
    """คืน {months, schools:[{tenant, code, rows:{ym: ...}, total}], totals:{ym: ...}, grand}"""
    from app.accounts import UsageDay
    months = months_between(start, end)
    ts = pilots(acc_db)
    ids = [t.id for t in ts]
    data = {t.id: {ym: _blank() for ym in months} for t in ts}
    if ids:
        q = (acc_db.query(UsageDay).filter(UsageDay.tenant_id.in_(ids),
                                           UsageDay.day >= start.isoformat(), UsageDay.day <= end.isoformat()))
        for r in q:
            ym = r.day[:7]
            b = data.get(r.tenant_id, {}).get(ym)
            if b is None:
                continue
            b["days"].add(r.day)
            b["users"].add(r.uid)
            b["hits"] += r.hits or 0
            b["writes"] += r.writes or 0
            b["docs"] += r.docs or 0
            if r.first_at and r.last_at:
                b["minutes"] += min(_MAX_MIN_PER_DAY, max(1, int((r.last_at - r.first_at).total_seconds() // 60)))
            try:
                mods = json.loads(r.modules or "{}")
            except Exception:  # noqa: BLE001
                mods = {}
            for k, _ in FOCUS:
                b["mods"][k] += mods.get(k, 0)
    if with_work:
        for t in ts:
            w = _work(t.id, months)
            for ym in months:
                data[t.id][ym].update(w[ym])

    def fin(b):
        return {"days": len(b["days"]), "users": len(b["users"]), "hits": b["hits"], "writes": b["writes"],
                "docs": b["docs"], "hours": round(b["minutes"] / 60, 1), "mods": b["mods"], "procs": b["procs"],
                "procs_paid": b["procs_paid"], "txns": b["txns"], "lunch": b["lunch"]}

    def add(a, b):
        for k in ("days", "users", "hits", "writes", "docs", "hours", "procs", "procs_paid", "txns", "lunch"):
            a[k] = round(a.get(k, 0) + b[k], 1)
        a.setdefault("mods", {k: 0 for k, _ in FOCUS})
        for k, _ in FOCUS:
            a["mods"][k] += b["mods"][k]
        return a

    schools, totals = [], {ym: {} for ym in months}
    for n, t in enumerate(ts, start=1):
        rows = {ym: fin(data[t.id][ym]) for ym in months}
        total = {}
        for ym in months:
            add(total, rows[ym])
            add(totals[ym], rows[ym])
        # ครูที่เข้าใช้ทั้งช่วง นับไม่ซ้ำ (ไม่ใช่ผลรวมรายเดือน)
        total["users"] = len(set().union(*[data[t.id][ym]["users"] for ym in months])) if months else 0
        schools.append({"tenant": t, "code": f"S{n:02d}", "rows": rows, "total": total,
                        "used": any(total.get(k, 0) > 0 for k in ("days", "procs", "txns", "lunch"))})
    grand = {}
    for ym in months:
        if totals[ym]:
            add(grand, totals[ym])
    for ym in months:
        if not totals[ym]:
            totals[ym] = fin(_blank())
    if not grand:
        grand = fin(_blank())
    return {"months": months, "schools": schools, "totals": totals, "grand": grand}


def default_range(today=None):
    """ช่วงโครงการ พ.ย. 2569 ถึง 14 พ.ค. 2570 (ค.ศ. 2026-11-01 ถึง 2027-05-14) ไม่เกินวันนี้"""
    today = today or date.today()
    return date(2026, 11, 1), min(today, date(2027, 5, 14))


def export_xlsx(res: dict, start: date, end: date, anonymous: bool = True) -> str:
    """ไฟล์ Excel ส่งสถาบัน: ชีตสรุปรายโรงเรียน + ชีตรายโรงเรียนรายเดือน + คำอธิบาย"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from app.database import get_data_dir
    wb = Workbook()
    head = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="6D28D9")

    def sheet(ws, cols, rows):
        ws.append(cols)
        for c in ws[ws.max_row]:
            c.font, c.fill, c.alignment = head, fill, Alignment(wrap_text=True, vertical="center")
        for r in rows:
            ws.append(r)
        for i, _ in enumerate(cols, start=1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = 16
        ws.column_dimensions["A"].width = 28

    name = (lambda s: s["code"]) if anonymous else (lambda s: s["tenant"].name)
    cols = ["โรงเรียน", "วันที่ใช้งาน", "ครูที่เข้าใช้ (คน)", "ชั่วโมงในระบบ (ประมาณ)", "ครั้งที่บันทึกหรือแก้ข้อมูล",
            "เอกสารที่ออก (ฉบับ)", "ใช้งานพัสดุ (ครั้ง)", "ใช้งานการเงิน (ครั้ง)", "ใช้งานอาหารกลางวัน (ครั้ง)",
            "เรื่องจัดซื้อจัดจ้าง", "เรื่องที่เบิกจ่ายแล้ว", "รายการรับจ่ายเงิน", "รอบอาหารกลางวัน"]

    def vals(v):
        return [v["days"], v["users"], v["hours"], v["writes"], v["docs"], v["mods"]["procurement"],
                v["mods"]["finance"], v["mods"]["lunch"], v["procs"], v["procs_paid"], v["txns"], v["lunch"]]

    ws = wb.active
    ws.title = "สรุปทั้งช่วง"
    sheet(ws, cols, [[name(s)] + vals(s["total"]) for s in res["schools"]])
    ws2 = wb.create_sheet("รายเดือน")
    sheet(ws2, ["เดือน"] + cols, [[month_label(ym), name(s)] + vals(s["rows"][ym])
                                  for ym in res["months"] for s in res["schools"]])
    ws3 = wb.create_sheet("คำอธิบาย")
    for line in [
        f"ช่วงข้อมูล {start.isoformat()} ถึง {end.isoformat()} ส่งออกเมื่อ {datetime.now():%Y-%m-%d %H:%M}",
        "ข้อมูลเป็นยอดสรุปรายวันของระบบ ไม่มีเนื้อหาที่ครูกรอกและไม่มีชื่อครู",
        "ชั่วโมงในระบบ = ช่วงเวลาตั้งแต่เข้าใช้ครั้งแรกถึงครั้งสุดท้ายของแต่ละวันต่อบัญชี ตัดไม่เกิน 8 ชั่วโมงต่อวัน จึงเป็นค่าประมาณ",
        "ใช้งานพัสดุ การเงิน อาหารกลางวัน = จำนวนครั้งที่เรียกใช้หน้าของงานนั้น",
        "เรื่องจัดซื้อจัดจ้าง นับตามวันที่สร้างเรื่อง รายการรับจ่ายเงินนับตามวันที่รายการ รอบอาหารกลางวันนับตามวันเริ่มรอบ",
        "รหัสโรงเรียน S01 S02 ... ใช้แทนชื่อจริง" if anonymous else "ไฟล์นี้มีชื่อโรงเรียนจริง",
    ]:
        ws3.append([line])
    ws3.column_dimensions["A"].width = 120
    out = get_data_dir() / "documents"
    out.mkdir(exist_ok=True)
    path = out / f"research_usage_{start.isoformat()}_{end.isoformat()}.xlsx"
    wb.save(str(path))
    return str(path)
