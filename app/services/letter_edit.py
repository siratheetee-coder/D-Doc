"""แก้ไขข้อมูลทะเบียนหนังสือรับ/ส่ง โดยไม่แตะการเวียน การรับทราบ และรายงานผล

- แก้ได้: เรื่อง ที่หนังสือ ลงวันที่ หน่วยงาน วันที่รับ (ปีเดิม) หมายเหตุ ไฟล์แนบ
- แก้ไม่ได้: เลขรับ / เลขที่ส่ง (ผูกกับทะเบียนเลขกลาง ใช้ทางแก้เลขเฉพาะ)
- ทุกครั้งที่แก้ เก็บประวัติ (ใคร เมื่อไร ช่องไหน ค่าเดิม ค่าใหม่) ใน edit_log (JSON)
"""
from __future__ import annotations

import json
from datetime import datetime

INCOMING_FIELDS = [("subject", "เรื่อง"), ("letter_no", "ที่หนังสือ"), ("letter_date", "ลงวันที่"),
                   ("from_org", "จาก (หน่วยงาน)"), ("to_person", "ถึง/มอบให้"), ("recv_date", "วันที่รับ"),
                   ("action_note", "การปฏิบัติ/หมายเหตุ"), ("file_path", "ไฟล์แนบ")]
OUTGOING_FIELDS = [("subject", "เรื่อง"), ("date", "ลงวันที่"), ("to_org", "ถึง (หน่วยงาน)"), ("file_path", "ไฟล์แนบ")]


def _show(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        from app.thai_utils import be_date_input
        return be_date_input(v)
    return str(v)


def apply(obj, new: dict, fields, who: str) -> list[str]:
    """ตั้งค่าใหม่ที่เปลี่ยนจริง + ต่อท้ายประวัติ คืนชื่อช่องที่เปลี่ยน"""
    changes, labels = {}, []
    for key, label in fields:
        if key not in new:
            continue
        old, val = getattr(obj, key, None), new[key]
        if _show(old) == _show(val):
            continue
        changes[key] = [_show(old) if key != "file_path" else ("มีไฟล์" if old else "ไม่มีไฟล์"),
                        _show(val) if key != "file_path" else "ไฟล์ใหม่"]
        setattr(obj, key, val)
        labels.append(label)
    if changes:
        log = history(obj)
        log.append({"at": datetime.now().strftime("%Y-%m-%d %H:%M"), "by": who or "", "changes": changes})
        obj.edit_log = json.dumps(log[-50:], ensure_ascii=False)
    return labels


def history(obj) -> list:
    try:
        return json.loads(getattr(obj, "edit_log", "") or "[]")
    except ValueError:
        return []


def history_rows(obj, fields) -> list[dict]:
    """ประวัติล่าสุดก่อน พร้อมชื่อช่องภาษาไทย"""
    names = dict(fields)
    out = []
    for h in reversed(history(obj)):
        out.append({"at": h.get("at", ""), "by": h.get("by", ""),
                    "items": [(names.get(k, k), v[0], v[1]) for k, v in h.get("changes", {}).items()]})
    return out
