"""ค่าใช้จ่ายที่ขอเบิกตอนขอไปราชการ แยกตามรายการ แต่ละรายการมีช่องกรอกของตัวเอง

เก็บรายละเอียดใน TravelRequest.cost_detail (JSON) และยังเขียน cost_types / car_plate /
cost_other / budget / budget_words แบบเดิม ให้ใบไปราชการ Word และหน้าการเงินใช้ต่อได้

รถส่วนตัวคิดเงินชดเชยจากระยะทางให้อัตโนมัติ (แก้ยอดเองได้)
อัตรา: รถยนต์กิโลเมตรละ 4 บาท รถจักรยานยนต์กิโลเมตรละ 2 บาท
(อัตราเงินชดเชยการใช้ยานพาหนะส่วนตัวเดินทางไปราชการ ตามที่กรมบัญชีกลางกำหนด)
"""
from __future__ import annotations

import json

CAR_RATE = {"car": 4.0, "moto": 2.0}
CAR_LABEL = {"car": "รถยนต์", "moto": "รถจักรยานยนต์"}

# key -> (ชื่อในใบไปราชการ (cost_types เดิม), ชื่อบนหน้าเว็บ)
ITEMS = [
    ("allow", "ค่าเบี้ยเลี้ยง", "ค่าเบี้ยเลี้ยง"),
    ("hotel", "ค่าที่พัก", "ค่าที่พัก"),
    ("fare", "ค่าพาหนะเดินทาง", "ค่าพาหนะ (รถโดยสาร รถรับจ้าง เครื่องบิน)"),
    ("car", "รถยนต์ส่วนตัว", "รถส่วนตัว"),
    ("fuel", "ค่าน้ำมัน", "ค่าน้ำมัน (ใช้รถราชการ)"),
    ("other", "", "อื่น ๆ"),
]
ITEM_LABEL = {k: web for k, _, web in ITEMS}


def _num(v) -> float:
    try:
        return max(0.0, round(float(str(v).replace(",", "").strip() or 0), 2))
    except ValueError:
        return 0.0


def parse_form(form) -> dict:
    """อ่านฟอร์ม (c_<key>=on, c_<key>_<field>) คืน {items:{key:{...,amount}}, total, err}"""
    items = {}
    for key, _, _ in ITEMS:
        if not form.get(f"c_{key}"):
            continue
        g = lambda f: (form.get(f"c_{key}_{f}") or "").strip()  # noqa: E731
        it = {"amount": _num(g("amount"))}
        if key == "allow":
            it["days"] = _num(g("days"))
        elif key == "hotel":
            it["nights"] = _num(g("nights"))
            it["mode"] = "จ่ายจริง" if g("mode") == "จ่ายจริง" else "เหมาจ่าย"
        elif key == "fare":
            it["vehicle"] = g("vehicle")
        elif key == "car":
            it["kind"] = "moto" if g("kind") == "moto" else "car"
            it["plate"] = g("plate")
            it["km"] = _num(g("km"))
            it["rate"] = CAR_RATE[it["kind"]]
            if not it["amount"] and it["km"]:
                it["amount"] = round(it["km"] * it["rate"], 2)
        elif key == "fuel":
            it["plate"] = g("plate")
        elif key == "other":
            it["what"] = g("what")
        items[key] = it
    total = round(sum(i["amount"] for i in items.values()), 2)
    err = ""
    if "car" in items and not items["car"]["plate"]:
        err = "กรอกทะเบียนรถส่วนตัว"
    elif "fuel" in items and not items["fuel"]["plate"]:
        err = "กรอกทะเบียนรถราชการ"
    elif "other" in items and not items["other"]["what"]:
        err = "ระบุค่าใช้จ่ายอื่น ๆ ว่าเป็นค่าอะไร"
    return {"items": items, "total": total, "err": err}


def legacy_fields(parsed) -> dict:
    """แปลงเป็นช่องแบบเดิมของ TravelRequest"""
    from app.thai_utils import bahttext
    it = parsed["items"]
    types = [doc for k, doc, _ in ITEMS if k in it and doc]
    other = []
    if "other" in it:
        other.append(it["other"]["what"])
    if "fuel" in it and it["fuel"]["plate"]:
        other.append("รถราชการทะเบียน " + it["fuel"]["plate"])
    car = it.get("car") or {}
    plate = car.get("plate", "")
    if car.get("kind") == "moto" and plate:
        plate = "(รถจักรยานยนต์) " + plate
    total = parsed["total"]
    return {"cost_types": ",".join(types), "car_plate": plate, "cost_other": " ".join(x for x in other if x),
            "budget": total, "budget_words": bahttext(total) if total else "",
            "cost_detail": json.dumps(it, ensure_ascii=False)}


def detail_lines(tr) -> list[str]:
    """รายการค่าใช้จ่ายแบบอ่านง่าย (หน้าตรวจคำขอ/การเงิน)"""
    try:
        it = json.loads(getattr(tr, "cost_detail", "") or "{}")
    except ValueError:
        it = {}
    out = []
    for key, _, label in ITEMS:
        x = it.get(key)
        if not x:
            continue
        extra = ""
        if key == "allow" and x.get("days"):
            extra = f" {x['days']:g} วัน"
        elif key == "hotel":
            extra = f" {x.get('nights', 0):g} คืน {x.get('mode', '')}"
        elif key == "fare" and x.get("vehicle"):
            extra = " " + x["vehicle"]
        elif key == "car":
            extra = f" {CAR_LABEL.get(x.get('kind'), '')} ทะเบียน {x.get('plate', '')} {x.get('km', 0):g} กม."
        elif key == "fuel":
            extra = " รถราชการทะเบียน " + x.get("plate", "")
        elif key == "other":
            label = "อื่น ๆ: " + x.get("what", "")
        out.append(f"{label}{extra}  {x.get('amount', 0):,.2f} บาท")
    return out


def prefill_fields(tr) -> dict:
    """ชื่อช่องในฟอร์ม -> ค่าเดิม (ใช้ตอนผู้ขอแก้คำขอที่ถูกส่งกลับ)"""
    try:
        it = json.loads(getattr(tr, "cost_detail", "") or "{}")
    except ValueError:
        it = {}
    out = {}
    for key, x in it.items():
        out[f"c_{key}"] = "1"
        for f, v in x.items():
            if f == "rate":
                continue
            out[f"c_{key}_{f}"] = ("%g" % v) if isinstance(v, (int, float)) else str(v)
    return out
