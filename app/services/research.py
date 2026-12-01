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
TH_DOW = ["จันทร์", "อังคาร", "พุธ", "พฤหัสบดี", "ศุกร์", "เสาร์", "อาทิตย์"]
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
    return {"days": set(), "users": set(), "hits": 0, "writes": 0, "docs": 0, "minutes": 0, "active": 0,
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
    week = [[0] * 24 for _ in range(7)]      # วันจันทร์-อาทิตย์ x ชั่วโมง = จำนวนครั้งที่ใช้
    pages = {}                               # หน้า -> [วินาที, ครั้งที่เปิด, โรงเรียน]
    ev = {}                                  # ชนิด -> คีย์ -> จำนวน (รวมทุกโรงเรียน)
    pdoc = {t.id: {} for t in ts}            # โรงเรียน -> เรื่องจัดซื้อ -> เวลาออกเอกสารแรก
    clicks = {}                              # หน้า -> {g, e, r, d} รวมทุกโรงเรียน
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
            b["active"] += getattr(r, "active_sec", 0) or 0
            dow = date.fromisoformat(r.day).weekday()
            for h, n in _jl(getattr(r, "hours", None)).items():
                if str(h).isdigit() and 0 <= int(h) < 24:
                    week[dow][int(h)] += int(n or 0)
            for pk, v in _jl(getattr(r, "pages", None)).items():
                try:
                    s, n = int(v[0]), int(v[1])
                except Exception:  # noqa: BLE001
                    continue
                pg = pages.setdefault(pk, [0, 0, set()])
                pg[0] += s
                pg[1] += n
                pg[2].add(r.tenant_id)
            c = _jl(getattr(r, "clicks", None))
            if c:
                from app.usage import _merge_clicks
                _merge_clicks(clicks, c)
            for typ, box in _jl(getattr(r, "events", None)).items():
                if not isinstance(box, dict):
                    continue
                if typ == "pdoc":
                    mine = pdoc.setdefault(r.tenant_id, {})
                    for k, v in box.items():
                        mine[k] = min(mine.get(k) or v, v)
                    continue
                tgt = ev.setdefault(typ, {})
                for k, v in box.items():
                    tgt[k] = tgt.get(k, 0) + int(v or 0)
    if with_work:
        for t in ts:
            w = _work(t.id, months)
            for ym in months:
                data[t.id][ym].update(w[ym])

    def fin(b):
        return {"days": len(b["days"]), "users": len(b["users"]), "hits": b["hits"], "writes": b["writes"],
                "docs": b["docs"], "hours": round(b["minutes"] / 60, 1), "active_hours": round(b["active"] / 3600, 1),
                "mods": b["mods"], "procs": b["procs"],
                "procs_paid": b["procs_paid"], "txns": b["txns"], "lunch": b["lunch"]}

    def add(a, b):
        for k in ("days", "users", "hits", "writes", "docs", "hours", "active_hours", "procs", "procs_paid", "txns", "lunch"):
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
        total["doc_hours"] = _median(_lead_hours(t.id, pdoc.get(t.id) or {}, start, end))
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
    page_rows = sorted(({"page": k, "label": page_label(k), "minutes": round(v[0] / 60, 1), "views": v[1],
                         "avg_sec": round(v[0] / v[1]) if v[1] else 0, "schools": len(v[2])}
                        for k, v in pages.items() if v[0] or v[1]), key=lambda x: -x["minutes"])
    peak = max((max(r) for r in week), default=0)
    all_lead = []
    for t in ts:
        all_lead += _lead_hours(t.id, pdoc.get(t.id) or {}, start, end)
    return {"months": months, "schools": schools, "totals": totals, "grand": grand,
            "week": week, "week_peak": peak, "week_top": _week_top(week), "pages": page_rows,
            "friction": _friction(ev), "doc_hours": _median(all_lead), "doc_n": len(all_lead),
            "heat": _heat(clicks)}


def _heat(clicks):
    """จุดคลิกต่อหน้า: ตารางช่อง (วาดในหน้าเว็บ) + ปุ่มที่คลิกบ่อย + คลิกรัว + คลิกที่กดไม่ได้"""
    from app.usage import HEAT_PAGES, HEAT_COLS, HEAT_ROW_PX
    out = []
    for pk in HEAT_PAGES:
        pg = clicks.get(pk)
        if not pg:
            continue
        cells = []
        for k, v in (pg.get("g") or {}).items():
            try:
                x, y = (int(n) for n in k.split(","))
            except ValueError:
                continue
            cells.append([x, y, v])

        def top(part, n=12):
            return sorted((pg.get(part) or {}).items(), key=lambda kv: -kv[1])[:n]
        out.append({"page": pk, "label": page_label(pk), "cells": cells,
                    "total": sum(c[2] for c in cells), "rows": max((c[1] for c in cells), default=0) + 1,
                    "top": top("e"), "rage": top("r", 8), "dead": top("d", 8)})
    return {"pages": out, "cols": HEAT_COLS, "row_px": HEAT_ROW_PX}


def _median(xs):
    xs = sorted(xs)
    if not xs:
        return None
    m = len(xs) // 2
    return round(xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2, 1)


_lead_cache = {}


def _lead_hours(tid, firsts, start, end):
    """ชั่วโมงจากสร้างเรื่องจัดซื้อถึงออกเอกสารแรก (เฉพาะเรื่องที่สร้างในช่วงที่เลือก)"""
    if not firsts:
        return []
    ck = (tid, start, end, tuple(sorted(firsts.items())))
    if ck in _lead_cache:
        return _lead_cache[ck]
    from app.tenancy import session_for
    from app.models import Procurement
    out = []
    try:
        db = session_for(tid)
    except Exception:  # noqa: BLE001
        return out
    try:
        ids = [int(k) for k in firsts if str(k).isdigit()]
        for pid, created in db.query(Procurement.id, Procurement.created_at).filter(Procurement.id.in_(ids)):
            if not created or not (start <= created.date() <= end):
                continue
            try:
                got = datetime.strptime(firsts[str(pid)], "%Y-%m-%dT%H:%M")
            except Exception:  # noqa: BLE001
                continue
            out.append(max(0.0, (got - created).total_seconds() / 3600))
    except Exception:  # noqa: BLE001
        pass
    finally:
        db.close()
    if len(_lead_cache) > 200:
        _lead_cache.clear()
    _lead_cache[ck] = out
    return out


def _friction(ev):
    """สรุปจุดติดขัด: ฟอร์มที่เริ่มกรอกแล้วไม่บันทึก ขั้นที่ออก ช่องที่กรอกไม่ผ่าน คำค้นที่ไม่พบ"""
    starts, subs, aband, steps = {}, {}, {}, {}
    for k, v in ev.get("fstart", {}).items():
        starts[k] = starts.get(k, 0) + v
    for k, v in ev.get("fsubmit", {}).items():
        subs[k] = subs.get(k, 0) + v
    for k, v in ev.get("fabandon", {}).items():
        parts = k.split("|")
        base = "|".join(parts[:2])
        aband[base] = aband.get(base, 0) + v
        if len(parts) > 2:
            steps.setdefault(base, {})[parts[2]] = steps.get(base, {}).get(parts[2], 0) + v
    forms = []
    for base in set(starts) | set(aband):
        s, a = starts.get(base, 0), aband.get(base, 0)
        page, _, action = base.partition("|")
        forms.append({"page": page, "action": action, "label": page_label(page), "starts": s,
                      "saved": subs.get(base, 0), "abandon": a,
                      "rate": round(a * 100 / s) if s else 0,
                      "steps": sorted((steps.get(base) or {}).items())})
    forms.sort(key=lambda x: (-x["abandon"], -x["starts"]))
    inv = sorted(({"form": k.rsplit("|", 1)[0].split("|")[0], "field": k.rsplit("|", 1)[-1], "n": v}
                  for k, v in ev.get("invalid", {}).items()), key=lambda x: -x["n"])
    ns = sorted(({"q": k, "n": v} for k, v in ev.get("nosearch", {}).items()), key=lambda x: -x["n"])
    return {"forms": forms, "invalid": inv, "nosearch": ns,
            "abandon": sum(aband.values()), "starts": sum(starts.values())}


def _jl(text):
    try:
        v = json.loads(text or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _week_top(week, n=3):
    """ช่วงที่ใช้มากที่สุด n ช่วง (วัน + ช่วง 2 ชั่วโมง)"""
    cells = []
    for d in range(7):
        for h in range(0, 24, 2):
            v = week[d][h] + week[d][h + 1]
            if v:
                cells.append((v, d, h))
    cells.sort(reverse=True)
    return [{"label": f"วัน{TH_DOW[d]} {h:02d}.00 ถึง {h + 2:02d}.00 น.", "hits": v} for v, d, h in cells[:n]]


def page_label(key: str) -> str:
    """ชื่อหน้าภาษาไทยแบบคร่าวๆ จากส่วนแรกของ path (ยังแสดง path ไว้ข้างๆ เสมอ)"""
    from app.modules import MODULE_LABELS
    first = (key.strip("/").split("/") or [""])[0]
    names = {"": "หน้าหลัก", "procurement": "พัสดุ", "finance": "การเงิน", "lunch": "อาหารกลางวัน",
             "admin": "ธุรการ", "hr": "บุคคล", "academic": "วิชาการ", "general": "บริหารทั่วไป",
             "projects": "โครงการ", "vendors": "ผู้ขาย", "settings": "ตั้งค่า", "me": "ของฉัน"}
    return names.get(first) or MODULE_LABELS.get(first, first)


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
    cols = ["โรงเรียน", "วันที่ใช้งาน", "ครูที่เข้าใช้ (คน)", "ชั่วโมงในระบบ (ประมาณ)", "ชั่วโมงที่ใช้งานจริง",
            "ครั้งที่บันทึกหรือแก้ข้อมูล", "ชั่วโมงจากสร้างเรื่องถึงเอกสารแรก (มัธยฐาน)",
            "เอกสารที่ออก (ฉบับ)", "ใช้งานพัสดุ (ครั้ง)", "ใช้งานการเงิน (ครั้ง)", "ใช้งานอาหารกลางวัน (ครั้ง)",
            "เรื่องจัดซื้อจัดจ้าง", "เรื่องที่เบิกจ่ายแล้ว", "รายการรับจ่ายเงิน", "รอบอาหารกลางวัน"]

    def vals(v):
        return [v["days"], v["users"], v["hours"], v.get("active_hours", 0), v["writes"], v.get("doc_hours"), v["docs"], v["mods"]["procurement"],
                v["mods"]["finance"], v["mods"]["lunch"], v["procs"], v["procs_paid"], v["txns"], v["lunch"]]

    ws = wb.active
    ws.title = "สรุปทั้งช่วง"
    sheet(ws, cols, [[name(s)] + vals(s["total"]) for s in res["schools"]])
    ws2 = wb.create_sheet("รายเดือน")
    sheet(ws2, ["เดือน"] + cols, [[month_label(ym), name(s)] + vals(s["rows"][ym])
                                  for ym in res["months"] for s in res["schools"]])
    ws4 = wb.create_sheet("ช่วงเวลาที่ใช้")
    sheet(ws4, ["วัน"] + [f"{h:02d}.00" for h in range(24)],
          [[TH_DOW[d]] + res.get("week", [[0] * 24] * 7)[d] for d in range(7)])
    for i in range(2, 26):
        ws4.column_dimensions[ws4.cell(1, i).column_letter].width = 7
    ws5 = wb.create_sheet("เวลาต่อหน้า")
    sheet(ws5, ["หน้า", "งาน", "นาทีที่ใช้รวม", "ครั้งที่เปิด", "เฉลี่ยต่อครั้ง (วินาที)", "จำนวนโรงเรียน"],
          [[p["page"], p["label"], p["minutes"], p["views"], p["avg_sec"], p["schools"]] for p in res.get("pages", [])])
    ws5.column_dimensions["A"].width = 45
    fr = res.get("friction") or {"forms": [], "invalid": [], "nosearch": []}
    ws6 = wb.create_sheet("ฟอร์มที่ทำไม่จบ")
    sheet(ws6, ["หน้า", "งาน", "บันทึกไปที่", "เริ่มกรอก (ครั้ง)", "กดบันทึก (ครั้ง)", "ออกโดยไม่บันทึก (ครั้ง)",
                "อัตราทำไม่จบ (%)", "ออกที่ขั้น"],
          [[f["page"], f["label"], f["action"], f["starts"], f["saved"], f["abandon"], f["rate"],
            " ".join(f"{k} = {v}" for k, v in f["steps"])] for f in fr["forms"]])
    ws7 = wb.create_sheet("ช่องที่กรอกไม่ผ่าน")
    sheet(ws7, ["หน้า", "ชื่อช่อง", "จำนวนครั้ง"], [[x["form"], x["field"], x["n"]] for x in fr["invalid"]])
    ws8 = wb.create_sheet("คำค้นที่ไม่พบ")
    sheet(ws8, ["คำค้น", "จำนวนครั้ง"], [[x["q"], x["n"]] for x in fr["nosearch"]])
    ws9 = wb.create_sheet("จุดคลิก")
    hrows = []
    for hp in (res.get("heat") or {}).get("pages", []):
        rage, dead = dict(hp["rage"]), dict(hp["dead"])
        for lab, n in hp["top"]:
            hrows.append([hp["page"], hp["label"], lab, n, rage.get(lab, 0), dead.get(lab, 0)])
        for lab, n in hp["rage"] + hp["dead"]:
            if lab not in dict(hp["top"]):
                hrows.append([hp["page"], hp["label"], lab, 0, rage.get(lab, 0), dead.get(lab, 0)])
    sheet(ws9, ["หน้า", "งาน", "ปุ่มหรือจุดที่คลิก", "คลิก (ครั้ง)", "คลิกรัว (ครั้ง)", "คลิกแล้วไม่มีอะไรเกิดขึ้น (ครั้ง)"], hrows)
    ws9.column_dimensions["C"].width = 36
    ws3 = wb.create_sheet("คำอธิบาย")
    for line in [
        f"ช่วงข้อมูล {start.isoformat()} ถึง {end.isoformat()} ส่งออกเมื่อ {datetime.now():%Y-%m-%d %H:%M}",
        "ข้อมูลเป็นยอดสรุปรายวันของระบบ ไม่มีเนื้อหาที่ครูกรอกและไม่มีชื่อครู",
        "ชั่วโมงในระบบ = ช่วงเวลาตั้งแต่เข้าใช้ครั้งแรกถึงครั้งสุดท้ายของแต่ละวันต่อบัญชี ตัดไม่เกิน 8 ชั่วโมงต่อวัน จึงเป็นค่าประมาณ",
        "ใช้งานพัสดุ การเงิน อาหารกลางวัน = จำนวนครั้งที่เรียกใช้หน้าของงานนั้น",
        "ชั่วโมงที่ใช้งานจริง = นับเฉพาะเวลาที่หน้าเว็บเปิดอยู่ด้านหน้าจอ และมีการขยับเมาส์ พิมพ์ แตะ หรือเลื่อนหน้าภายใน 60 วินาที (เริ่มเก็บ 1 ธ.ค. 2569)",
        "ช่วงเวลาที่ใช้ = จำนวนครั้งที่เรียกใช้ระบบ แยกวันในสัปดาห์และชั่วโมง",
        "เวลาต่อหน้า = เลขรหัสเรื่องในที่อยู่หน้าถูกแทนด้วย {id} หน้าเดียวกันของคนละเรื่องจึงรวมเป็นแถวเดียว",
        "ฟอร์มที่ทำไม่จบ = เริ่มพิมพ์ในฟอร์มแล้วออกจากหน้าโดยไม่กดบันทึก ฟอร์มสร้างเรื่องจัดซื้อบอกขั้นที่ออกด้วย (ขั้น 1 ถึง 5)",
        "ช่องที่กรอกไม่ผ่าน = ช่องที่ระบบเตือนว่ายังไม่กรอกหรือรูปแบบไม่ถูก เก็บแค่ชื่อช่อง ไม่เก็บค่าที่กรอก",
        "คำค้นที่ไม่พบ = คำที่พิมพ์ในช่องค้นหาด้านบนแล้วไม่พบผล นับเมื่อหยุดพิมพ์ 1.5 วินาที",
        "จุดคลิก = เก็บเฉพาะ 10 หน้าหลักบนจอคอมพิวเตอร์ (กว้าง 1024 px ขึ้นไป) ชื่อปุ่มคือข้อความบนปุ่ม ลิงก์ในตารางรายการเรียกรวมว่า ลิงก์ในตาราง เพื่อไม่เก็บชื่อคนหรือชื่อเรื่อง",
        "คลิกรัว = คลิกจุดเดิม 3 ครั้งขึ้นไปภายใน 1 วินาที (มักเกิดเมื่อหงุดหงิดหรือระบบตอบช้า) คลิกแล้วไม่มีอะไรเกิดขึ้น = คลิกบนข้อความหรือรูปที่ไม่ใช่ปุ่ม (ผู้ใช้คิดว่ากดได้)",
        "ชั่วโมงจากสร้างเรื่องถึงเอกสารแรก = ค่ามัธยฐานของเรื่องจัดซื้อที่สร้างในช่วงนี้ นับถึงการดาวน์โหลดเอกสารฉบับแรกของเรื่อง",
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
