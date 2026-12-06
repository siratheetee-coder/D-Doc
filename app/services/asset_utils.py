# -*- coding: utf-8 -*-
"""
asset_utils.py
--------------
คำนวณค่าเสื่อมราคาครุภัณฑ์แบบ "เส้นตรง" (straight-line) ตามแนวทางกรมบัญชีกลาง
- ค่าเสื่อมต่อปี = ราคาทุน / อายุการใช้งาน (ไม่กำหนดราคาซาก แต่ปีสุดท้ายคงเหลือไว้ 1 บาท
  ตามคู่มือการบัญชีภาครัฐ กรมบัญชีกลาง ว 43 ลว. 29 ม.ค. 2562 บทที่ 5)
- คิดค่าเสื่อมเป็นรายวัน เริ่มนับจากวันที่ได้มา
- มูลค่าสุทธิทางบัญชี (NBV) = ราคาทุน - ค่าเสื่อมสะสม (ไม่ต่ำกว่ามูลค่าซาก)

หมายเหตุ: ปีงบประมาณไทยเริ่ม 1 ต.ค. สิ้นสุด 30 ก.ย.
"""
from datetime import date, datetime

# อายุการใช้งานมาตรฐาน (ปี) ตามหนังสือ สพฐ. ที่ ศธ 04002/ว1139 ลว. 17 มี.ค. 2566
# (ซักซ้อมความเข้าใจการกำหนดอายุการใช้งานและอัตราค่าเสื่อมราคาสินทรัพย์ถาวร) - ผู้ใช้แก้ได้เองรายตัว
# รายการย่อยที่อายุต่างกัน แยกเป็นคนละหมวด (เช่น การเกษตร: เครื่องมือ 3 ปี / เครื่องจักรกล 5 ปี)
CATEGORY_LIFE = {
    # อาคารและสิ่งก่อสร้าง
    "อาคารถาวร": 25,
    "อาคารชั่วคราว/โรงเรือน": 10,
    "สิ่งก่อสร้าง (คอนกรีตเสริมเหล็ก/คอนกรีตล้วน)": 15,
    "สิ่งก่อสร้าง (อื่น ๆ)": 5,
    # ครุภัณฑ์
    "ครุภัณฑ์สำนักงาน": 8,
    "ครุภัณฑ์ยานพาหนะและขนส่ง": 5,
    "ครุภัณฑ์ไฟฟ้าและวิทยุ": 5,
    "ครุภัณฑ์ไฟฟ้าและวิทยุ (เครื่องกำเนิดไฟฟ้า)": 20,
    "ครุภัณฑ์โฆษณาและเผยแพร่": 5,
    "ครุภัณฑ์การเกษตร (เครื่องมือและอุปกรณ์)": 3,
    "ครุภัณฑ์การเกษตร (เครื่องจักรกล)": 5,
    "ครุภัณฑ์โรงงาน (เครื่องมือและอุปกรณ์)": 3,
    "ครุภัณฑ์โรงงาน (เครื่องจักรกล)": 5,
    "ครุภัณฑ์ก่อสร้าง (เครื่องมือและอุปกรณ์)": 3,
    "ครุภัณฑ์ก่อสร้าง (เครื่องจักรกล)": 5,
    "ครุภัณฑ์สำรวจ": 8,
    "ครุภัณฑ์วิทยาศาสตร์และการแพทย์": 5,
    "ครุภัณฑ์คอมพิวเตอร์": 3,
    "ครุภัณฑ์การศึกษา": 2,
    "ครุภัณฑ์งานบ้านงานครัว": 5,
    "ครุภัณฑ์กีฬา": 2,
    "ครุภัณฑ์ดนตรีและนาฏศิลป์": 3,
    "ครุภัณฑ์อาวุธ": 10,
    "ครุภัณฑ์สนาม": 2,
    "สินทรัพย์ไม่มีตัวตน": 3,
    "ครุภัณฑ์อื่น": 5,
}
# ชื่อหมวดเดิมที่ทะเบียนเก่ายังใช้อยู่ (ไม่ขึ้นในตัวเลือกใหม่ แต่ยังรับได้)
LEGACY_CATEGORY_LIFE = {
    "ครุภัณฑ์งานบ้านงานครัว (เครื่องมือและอุปกรณ์)": 5,
    "ครุภัณฑ์งานบ้านงานครัว (เครื่องจักรกล)": 5,
    "ครุภัณฑ์โรงงาน": 5,
}
CATEGORIES = list(CATEGORY_LIFE.keys())


def _as_date(d):
    if isinstance(d, datetime):
        return d.date()
    return d


def _fiscal_year_end(d: date) -> date:
    """สิ้นปีงบประมาณที่ครอบคลุมวันที่ d (30 ก.ย.)"""
    if d.month >= 10:          # ต.ค.-ธ.ค. -> ปีงบสิ้นสุด ก.ย. ปีถัดไป
        return date(d.year + 1, 9, 30)
    return date(d.year, 9, 30)


def annual_depreciation(cost, salvage, life_years) -> float:
    """ค่าเสื่อมราคาต่อปี (เต็มปี)"""
    if not life_years or life_years <= 0:
        return 0.0
    return round(float(cost or 0) / life_years, 2)


def accumulated_depreciation(cost, salvage, life_years, acquired, as_of=None) -> float:
    """ค่าเสื่อมสะสม ณ วันที่ as_of (คิดรายวันเส้นตรง ไม่เกินมูลค่าที่เสื่อมได้)"""
    acquired = _as_date(acquired)
    if acquired is None:
        return 0.0
    as_of = _as_date(as_of) or date.today()
    depreciable = max(float(cost or 0) - float(salvage or 0), 0)
    if not life_years or life_years <= 0 or depreciable <= 0 or as_of <= acquired:
        return 0.0
    annual = float(cost or 0) / life_years
    days = (as_of - acquired).days
    dep = annual * days / 365.0
    return round(min(dep, depreciable), 2)


def net_book_value(cost, salvage, life_years, acquired, as_of=None) -> float:
    """มูลค่าสุทธิทางบัญชี = ราคาทุน - ค่าเสื่อมสะสม (ไม่ต่ำกว่ามูลค่าซาก)"""
    acc = accumulated_depreciation(cost, salvage, life_years, acquired, as_of)
    nbv = float(cost or 0) - acc
    return round(max(nbv, float(salvage or 0)), 2)


def depreciation_schedule(cost, salvage, life_years, acquired) -> list:
    """ตารางค่าเสื่อมรายปีงบประมาณ จนกว่าจะถึงมูลค่าซาก
    คืน [{'fy': 2569, 'dep': .., 'acc': .., 'nbv': ..}, ...] (fy = พ.ศ.)"""
    acquired = _as_date(acquired)
    cost = float(cost or 0)
    salvage = float(salvage or 0)
    depreciable = max(cost - salvage, 0)
    if acquired is None or not life_years or life_years <= 0 or depreciable <= 0:
        return []
    annual = cost / life_years
    rows = []
    acc = 0.0
    seg_start = acquired
    fy_end = _fiscal_year_end(acquired)
    guard = 0
    while acc < depreciable - 0.005 and guard < life_years + 4:
        guard += 1
        days = (fy_end - seg_start).days + 1
        dep = annual * days / 365.0
        if acc + dep > depreciable:
            dep = depreciable - acc
        acc += dep
        rows.append({
            "fy": fy_end.year + 543,          # ปีงบประมาณ = พ.ศ. ของปีที่สิ้นสุด (ก.ย.)
            "dep": round(dep, 2),
            "acc": round(acc, 2),
            "nbv": round(cost - acc, 2),
        })
        seg_start = date(fy_end.year, 10, 1)
        fy_end = date(fy_end.year + 1, 9, 30)
    return rows


# สถานะครุภัณฑ์ - ล้อตามช่องในแบบบัญชีพัสดุชำรุด (ข้อ 215) เพื่อให้ติ๊กช่องให้อัตโนมัติได้
# "ใช้งาน" คือค่าปกติเดิมของระบบ (เท่ากับช่อง "ใช้อยู่" ในแบบฟอร์ม)
ASSET_STATUSES = ["ใช้งาน", "ชำรุด", "เสื่อมสภาพ", "สูญไป", "ไม่ใช้", "จำหน่ายแล้ว"]

# สถานะ -> ช่องที่ต้องติ๊กในบัญชีพัสดุชำรุด
ASSET_STATUS_COL = {"ชำรุด": "ชำรุด", "เสื่อมสภาพ": "เสื่อม", "สูญไป": "สูญไป",
                    "ไม่ใช้": "ไม่ใช้", "จำหน่ายแล้ว": "จำหน่าย", "ใช้งาน": "ใช้อยู่"}

# สถานะที่ต้องขึ้นในบัญชีพัสดุชำรุด/ไม่จำเป็นต้องใช้
ASSET_BAD_STATUSES = ["ชำรุด", "เสื่อมสภาพ", "สูญไป", "ไม่ใช้"]


def material_balance(item) -> float:
    """ยอดคงเหลือวัสดุ = ผลรวมรับเข้า - ผลรวมจ่ายออก"""
    bal = 0.0
    for t in item.txns:
        if t.kind == "in":
            bal += (t.qty or 0)
        else:
            bal -= (t.qty or 0)
    return bal


def account_balance(account) -> float:
    """ยอดคงเหลือสะสมทั้งหมด = ยอดยกมาตั้งต้น + ผลรวมรับ - ผลรวมจ่าย (ทุกปี)
    ใช้กรณีต้องการยอดรวมทั้งบัญชี (ไม่แยกปี)"""
    bal = float(account.opening_balance or 0)
    for t in account.txns:
        if t.kind == "in":
            bal += (t.amount or 0)
        else:
            bal -= (t.amount or 0)
    return round(bal, 2)


def opening_for(account, fy) -> float:
    """ยอดยกมาของบัญชีในปีงบ fy:
    ถ้ามีระเบียนยกยอดของปีนั้น ใช้ค่านั้น มิฉะนั้นใช้ยอดตั้งต้นของบัญชี"""
    for o in getattr(account, "openings", []) or []:
        if o.fiscal_year == fy:
            return float(o.amount or 0)
    return float(account.opening_balance or 0)


def account_balance_year(account, fy) -> float:
    """ยอดคงเหลือของบัญชี ณ สิ้นปีงบ fy = ยอดยกมาปีนั้น + (รับ - จ่าย) เฉพาะรายการปีนั้น"""
    bal = opening_for(account, fy)
    for t in account.txns:
        if t.fiscal_year != fy:
            continue
        bal += (t.amount or 0) if t.kind == "in" else -(t.amount or 0)
    return round(bal, 2)


def _before(t, as_of):
    """รายการนี้เกิดก่อนหรือเท่ากับวันที่ as_of หรือไม่ (ถ้าไม่กำหนด as_of = นับทั้งหมด)"""
    if not as_of or not t.date:
        return True
    d = as_of.date() if hasattr(as_of, "date") else as_of
    return t.date.date() <= d


def account_balance_asof(account, fy, as_of=None) -> float:
    """ยอดคงเหลือบัญชี ณ วันที่ as_of (ในปีงบ fy) - สำหรับรายงานเงินคงเหลือประจำวัน"""
    bal = opening_for(account, fy)
    for t in account.txns:
        if t.fiscal_year != fy or not _before(t, as_of):
            continue
        bal += (t.amount or 0) if t.kind == "in" else -(t.amount or 0)
    return round(bal, 2)


def item_remaining_asof(item, as_of=None) -> float:
    """คงเหลือของหมวด ณ วันที่ as_of = ยอดยกมา + (รับ - จ่าย) ที่ผูกกับหมวดถึงวันนั้น"""
    bal = float(item.opening_balance or 0)
    for t in item.account.txns:
        if t.item_id != item.id or t.fiscal_year != item.fiscal_year or not _before(t, as_of):
            continue
        bal += (t.amount or 0) if t.kind == "in" else -(t.amount or 0)
    return round(bal, 2)


def recon_sides(rec) -> dict:
    """สองฝั่งของงบกระทบยอดเงินฝากธนาคาร -> {'bank','book','diff','matched'}

    ฝั่งธนาคาร  = ยอดตาม statement + เงินฝากระหว่างทาง - รายการที่เงินยังไม่ออก
    ฝั่งโรงเรียน = ยอดตามสมุดบัญชี + ดอกเบี้ยที่ยังไม่ลงบัญชี - ค่าธรรมเนียมที่ยังไม่ลงบัญชี

    ดอกเบี้ยกับค่าธรรมเนียมเป็นสิ่งที่ธนาคารทำไปแล้ว statement มีอยู่ในยอดแล้ว
    จึงต้องไปปรับฝั่งโรงเรียน ของเดิมเอาไปบวกลบที่ฝั่ง statement ด้วย กลายเป็นนับซ้ำ
    ยอดที่ความจริงตรงกัน จึงถูกฟ้องว่าต่างกันเป็นสองเท่าของสองรายการนั้น
    """
    f = lambda v: float(v or 0)                                  # noqa: E731
    other = f(getattr(rec, "other", 0))
    side = (getattr(rec, "other_side", None) or "bank").strip()
    bank = (f(rec.stmt_balance) + f(rec.in_transit) - f(rec.outstanding)
            + (other if side != "book" else 0))
    book = (f(rec.book_balance) + f(rec.interest) - f(rec.bank_fee)
            + (other if side == "book" else 0))
    diff = round(bank - book, 2)
    return {"bank": round(bank, 2), "book": round(book, 2), "diff": diff,
            "matched": abs(diff) < 0.005}
