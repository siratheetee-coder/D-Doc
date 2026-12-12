# -*- coding: utf-8 -*-
"""ใบเสนอราคา/ใบเสร็จรวมหลายโรงเรียนในใบเดียว (ผู้ซื้อรายเดียว เช่น มูลนิธิหรือเขตพื้นที่ซื้อให้หลายโรงเรียน)

- เก็บแต่ละใบเป็นไฟล์ JSON ใน data/sale-groups/<id>.json (ไม่ปนกับคำขอจากเว็บ จะได้ไม่กวนยอดสถิติ)
- เลขที่เอกสารใช้ลำดับเดียวกับใบปกติ (QT/RC) ผ่าน issue_sale_doc โดยใช้ lead_id ติดลบ = -id กลุ่ม
  เลขจึงไม่ซ้ำกับใบที่ออกจากคำขอ และออกซ้ำได้เลขเดิม
"""
import json
import os
from datetime import datetime

from app.accounts import get_data_dir, issue_sale_doc


def _dir():
    d = get_data_dir() / "sale-groups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_all() -> list:
    out = []
    for f in _dir().glob("*.json"):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return sorted(out, key=lambda g: g.get("id", 0), reverse=True)


def load(gid: int) -> dict | None:
    f = _dir() / f"{int(gid)}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save(buyer: dict, items: list) -> int:
    gid = max([g.get("id", 0) for g in list_all()] + [0]) + 1
    data = {"id": gid, "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "school_name": buyer.get("name", "").strip(), "address": buyer.get("address", "").strip(),
            "tax_id": buyer.get("tax_id", "").strip(), "contact_name": buyer.get("contact", "").strip(),
            "phone": buyer.get("phone", "").strip(), "items": items,
            "amount": sum(float(i.get("amount") or 0) for i in items)}
    f = _dir() / f"{gid}.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)
    return gid


def doc_no(kind: str, gid: int) -> str:
    return issue_sale_doc(kind, -int(gid), datetime.now().year + 543)["doc_no"]
