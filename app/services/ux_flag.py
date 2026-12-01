"""สวิตช์เก็บข้อมูล "ใช้งานยากตรงไหน" ของโรงเรียนทั่วไป (โรงเรียนนำร่องวิจัยเก็บเสมอ)

เก็บเป็นไฟล์เล็กใน data dir อ่านซ้ำทุก 30 วินาที ค่าเริ่มต้น = ปิด
(เปิดหลังจากประกาศนโยบายความเป็นส่วนตัวฉบับใหม่แล้ว)
"""
import json
import time

_cache = {"at": 0.0, "on": False}


def _path():
    from app.database import get_data_dir
    return get_data_dir() / "ux-tracking.json"


def on() -> bool:
    if time.time() - _cache["at"] < 30:
        return _cache["on"]
    try:
        v = bool(json.loads(_path().read_text(encoding="utf-8")).get("on"))
    except Exception:  # noqa: BLE001
        v = False
    _cache.update(at=time.time(), on=v)
    return v


def set_on(value: bool) -> None:
    _path().write_text(json.dumps({"on": bool(value)}), encoding="utf-8")
    _cache.update(at=time.time(), on=bool(value))
