# -*- coding: utf-8 -*-
"""
usage.py - สรุปการใช้งานรายวันของแต่ละบัญชี (สำหรับคอนโซลเจ้าของระบบ)

ตั้งใจเก็บแค่ "สรุปรายวัน" ไม่ใช่ log ทุกการเปิดหน้า เพราะ
  - log รายคลิกคือข้อมูลส่วนบุคคลเต็ม ๆ และโตเร็วมาก
  - สิ่งที่ต้องตอบจริง ๆ คือ "วันนี้ใครใช้ ใช้งานไหน ออกเอกสารกี่ฉบับ" เท่านั้น
เหตุการณ์สำคัญรายครั้ง (ล็อกอินผิด/รีเซ็ตรหัส/กู้คืนข้อมูล) ยังอยู่ที่ AuditLog เหมือนเดิม

เก็บอะไร (ต่อ 1 บัญชี 1 วัน)
  - จำนวนครั้งที่เรียกใช้ระบบ · จำนวนเอกสารที่ออก
  - งานที่ใช้ + จำนวนครั้งของแต่ละงาน (พัสดุ/การเงิน/วิชาการ ...)
  - เวลาเข้าใช้ครั้งแรกและครั้งสุดท้ายของวัน
ไม่เก็บ: URL ที่เปิด · ข้อมูลที่กรอก · IP (IP อยู่ใน AuditLog เฉพาะเหตุการณ์สำคัญ)

เก็บย้อนหลัง RETENTION_DAYS วัน เกินกว่านั้นลบทิ้งอัตโนมัติตอน flush
"""
import json
import threading
import time
from datetime import date, datetime, timedelta

from sqlalchemy import func

RETENTION_DAYS = 90        # อายุข้อมูลสรุปการใช้งาน
PILOT_RETENTION_DAYS = 400  # โรงเรียนนำร่องวิจัย (Tenant.research_pilot) เก็บนานกว่า ให้ครอบคลุมทั้งโครงการ
_FLUSH_SECONDS = 30        # เขียนลงฐานข้อมูลทุก ๆ กี่วินาที (ระหว่างนั้นพักไว้ในหน่วยความจำ)
_FLUSH_MAX_KEYS = 200      # หรือเมื่อค้างเกินกี่รายการ

_DOC_TYPES = ("wordprocessingml", "spreadsheetml", "application/pdf",
              "presentationml", "application/zip")

_lock = threading.Lock()
_buf: dict = {}            # (tenant_id, uid, day) -> ข้อมูลสะสม
_last_flush = time.time()
_last_purge = ""           # วันที่ล้างข้อมูลเก่าครั้งล่าสุด (ลบวันละครั้งพอ)


def _is_doc(content_type: str) -> bool:
    ct = (content_type or "").lower()
    return any(t in ct for t in _DOC_TYPES)


def record(tenant_id, acc, module, method: str, content_type: str = "", path: str = "", pilot: bool = False) -> None:
    """นับการใช้งาน 1 ครั้ง (เรียกจาก middleware หลังตอบกลับแล้ว)"""
    if not tenant_id or not acc:
        return
    uid = acc.get("uid")
    if not uid:
        return
    key = (int(tenant_id), int(uid), date.today().isoformat())
    now = datetime.now()
    with _lock:
        row = _buf.get(key)
        if row is None:
            row = _buf[key] = {
                "username": acc.get("username") or "",
                "display_name": acc.get("display_name") or "",
                "hits": 0, "writes": 0, "docs": 0, "modules": {},
                "first_at": now, "last_at": now, "hours": {}, "active_sec": 0, "pages": {},
            }
        row["hits"] += 1
        h = str(now.hour)
        row["hours"][h] = row["hours"].get(h, 0) + 1
        row["last_at"] = now
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            row["writes"] += 1
        if _is_doc(content_type):
            row["docs"] += 1
            m = _PROC_DOC.match(path or "") if pilot else None
            if m:   # งานวิจัย: เวลาที่ออกเอกสารแรกของเรื่องจัดซื้อ (ไว้คิดเวลาจากสร้างเรื่องถึงได้เอกสาร)
                pd = row.setdefault("events", {}).setdefault("pdoc", {})
                pd.setdefault(m.group(1), now.strftime("%Y-%m-%dT%H:%M"))
        if module:
            row["modules"][module] = row["modules"].get(module, 0) + 1
        need = len(_buf) >= _FLUSH_MAX_KEYS or (time.time() - _last_flush) >= _FLUSH_SECONDS
    if need:
        flush()


_ID_SEG = __import__("re").compile(r"^(\d+|[0-9a-f]{8,}|[0-9a-f-]{32,})$", __import__("re").I)
_MAX_PING_SEC = 120     # 1 ครั้งที่ส่งมา นับได้ไม่เกิน 2 นาที (สคริปต์ส่งทุก 1 นาที)
_MAX_PAGES = 150        # หน้าต่างกันต่อบัญชีต่อวัน กันข้อมูลบวม
_PROC_DOC = __import__("re").compile(r"^/procurement/(\d+)/")
# จุดติดขัด: fstart เริ่มกรอกฟอร์ม fsubmit กดบันทึก fabandon กรอกแล้วออกโดยไม่บันทึก
# invalid ช่องที่กรอกไม่ผ่าน (ชื่อช่องเท่านั้น) nosearch คำค้นที่ไม่พบ pdoc เวลาที่เรื่องจัดซื้อออกเอกสารแรก
EVENT_TYPES = ("fstart", "fsubmit", "fabandon", "invalid", "nosearch")
_MAX_EVENT_KEYS = 100


# หน้าหลักที่เก็บจุดคลิก (ตามที่ตกลงกับเจ้าของ: เฉพาะหน้าหลักประมาณ 10 หน้า)
HEAT_PAGES = ("/", "/procurement", "/procurement/new", "/procurement/{id}", "/finance", "/finance/cashbook",
              "/finance/disburse", "/finance/disburse/{id}", "/lunch", "/admin")
HEAT_COLS = 40          # ความกว้างหน้าแบ่ง 40 ช่อง (ช่องละ 2.5%)
HEAT_ROW_PX = 40        # ความสูงแถวละ 40 px
_MAX_HEAT_CELLS = 600


def record_clicks(tenant_id, acc, clicks) -> None:
    """จุดคลิกจากสคริปต์ในหน้าเว็บ เก็บเป็นช่องตาราง + ชื่อปุ่มที่คลิก ไม่เก็บข้อความที่ครูกรอก"""
    if not tenant_id or not acc or not acc.get("uid") or not isinstance(clicks, list):
        return
    key = (int(tenant_id), int(acc["uid"]), date.today().isoformat())
    now = datetime.now()
    with _lock:
        row = _buf.get(key)
        if row is None:
            row = _buf[key] = {
                "username": acc.get("username") or "", "display_name": acc.get("display_name") or "",
                "hits": 0, "writes": 0, "docs": 0, "modules": {},
                "first_at": now, "last_at": now, "hours": {}, "active_sec": 0, "pages": {},
            }
        box = row.setdefault("clicks", {})
        for c in clicks[:60]:
            if not isinstance(c, dict):
                continue
            pk = page_key(str(c.get("p") or ""))
            if pk not in HEAT_PAGES:
                continue
            try:
                x = max(0, min(HEAT_COLS - 1, int(c.get("x"))))
                y = max(0, min(500, int(c.get("y"))))
            except (TypeError, ValueError):
                continue
            pg = box.setdefault(pk, {"g": {}, "e": {}, "r": {}, "d": {}})
            cell = f"{x},{y}"
            if cell in pg["g"] or len(pg["g"]) < _MAX_HEAT_CELLS:
                pg["g"][cell] = pg["g"].get(cell, 0) + 1
            lab = str(c.get("l") or "")[:40].strip() or "?"
            for flag in ("e", "r", "d"):
                if flag == "e" or c.get(flag):
                    if lab in pg[flag] or len(pg[flag]) < _MAX_EVENT_KEYS:
                        pg[flag][lab] = pg[flag].get(lab, 0) + 1


def _merge_clicks(dst: dict, src: dict) -> dict:
    for pk, pg in (src or {}).items():
        d = dst.setdefault(pk, {"g": {}, "e": {}, "r": {}, "d": {}})
        for part in ("g", "e", "r", "d"):
            tgt = d.setdefault(part, {})
            lim = _MAX_HEAT_CELLS if part == "g" else _MAX_EVENT_KEYS
            for k, v in (pg.get(part) or {}).items():
                if k in tgt or len(tgt) < lim:
                    tgt[k] = tgt.get(k, 0) + int(v or 0)
    return dst


LITE_EVENTS = ("fstart", "fsubmit", "fabandon", "nosearch")


def record_events(tenant_id, acc, events, pilot: bool = True) -> None:
    """เหตุการณ์จุดติดขัดจากสคริปต์ในหน้าเว็บ (โรงเรียนนำร่องวิจัยเท่านั้น) ไม่รับค่าที่ครูกรอก"""
    if not tenant_id or not acc or not acc.get("uid") or not isinstance(events, list):
        return
    key = (int(tenant_id), int(acc["uid"]), date.today().isoformat())
    now = datetime.now()
    with _lock:
        row = _buf.get(key)
        if row is None:
            row = _buf[key] = {
                "username": acc.get("username") or "", "display_name": acc.get("display_name") or "",
                "hits": 0, "writes": 0, "docs": 0, "modules": {},
                "first_at": now, "last_at": now, "hours": {}, "active_sec": 0, "pages": {},
            }
        ev = row.setdefault("events", {})
        for e in events[:30]:
            if not isinstance(e, dict) or e.get("t") not in (EVENT_TYPES if pilot else LITE_EVENTS):
                continue
            k = str(e.get("k") or "")[:120].strip()
            if not pilot and e["t"] == "nosearch":
                k = "*"                  # โรงเรียนทั่วไป: นับจำนวนครั้ง ไม่เก็บคำค้น
            if e["t"] in ("fstart", "fsubmit", "fabandon", "invalid"):
                # คีย์ฟอร์ม = หน้า|ปลายทางฟอร์ม|ขั้น ตัดเลขรหัสเรื่องออกทุกส่วน
                k = "|".join(page_key(x) if x.startswith("/") else x[:40] for x in k.split("|"))
            else:
                k = k[:40]
            if not k:
                continue
            box = ev.setdefault(e["t"], {})
            if k in box or len(box) < _MAX_EVENT_KEYS:
                box[k] = box.get(k, 0) + 1


def page_key(path: str) -> str:
    """ตัดเลขรหัสเรื่องออกจาก path ให้หน้าเดียวกันรวมเป็นแถวเดียว เช่น /procurement/12/docs -> /procurement/{id}/docs"""
    path = (path or "/").split("?")[0].split("#")[0][:200]
    segs = [("{id}" if _ID_SEG.match(s) else s) for s in path.split("/")]
    return "/".join(segs) or "/"


def record_active(tenant_id, acc, path: str, seconds, view: bool = False, pilot: bool = True) -> None:
    """เวลาที่ใช้งานจริงจากสคริปต์ในหน้าเว็บ (เรียกเฉพาะโรงเรียนนำร่องวิจัย)"""
    if not tenant_id or not acc or not acc.get("uid"):
        return
    try:
        sec = max(0, min(_MAX_PING_SEC, int(seconds or 0)))
    except (TypeError, ValueError):
        return
    if not sec and not view:
        return
    key = (int(tenant_id), int(acc["uid"]), date.today().isoformat())
    now = datetime.now()
    pk = page_key(path)
    with _lock:
        row = _buf.get(key)
        if row is None:
            row = _buf[key] = {
                "username": acc.get("username") or "", "display_name": acc.get("display_name") or "",
                "hits": 0, "writes": 0, "docs": 0, "modules": {},
                "first_at": now, "last_at": now, "hours": {}, "active_sec": 0, "pages": {},
            }
        row["active_sec"] += sec
        if not pilot:
            return                       # โรงเรียนทั่วไป: ไม่เก็บเวลาต่อหน้า
        if pk in row["pages"] or len(row["pages"]) < _MAX_PAGES:
            pg = row["pages"].setdefault(pk, [0, 0])
            pg[0] += sec
            pg[1] += 1 if view else 0


def _jload(text):
    try:
        v = json.loads(text or "{}")
        return v if isinstance(v, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _old_rows(db, today=None):
    """เงื่อนไขแถวที่หมดอายุ: โรงเรียนทั่วไปเกิน 90 วัน โรงเรียนนำร่องวิจัยเกิน 400 วัน"""
    from sqlalchemy import and_, or_
    from app.accounts import UsageDay, Tenant
    today = today or date.today()
    cut = (today - timedelta(days=RETENTION_DAYS)).isoformat()
    cut_pilot = (today - timedelta(days=PILOT_RETENTION_DAYS)).isoformat()
    pilots = [t.id for t in db.query(Tenant.id).filter(Tenant.research_pilot.is_(True))]
    if not pilots:
        return UsageDay.day < cut
    return or_(and_(UsageDay.day < cut, UsageDay.tenant_id.notin_(pilots)),
               and_(UsageDay.day < cut_pilot, UsageDay.tenant_id.in_(pilots)))


def _fold_into_lifetime(db, cond) -> None:
    """รวมยอดของวันที่กำลังจะถูกลบเข้ายอดสะสม (ทำใน transaction เดียวกับการลบ จึงไม่นับซ้ำ)"""
    from app.accounts import UsageDay, UsageLifetime
    rows = (db.query(UsageDay.tenant_id, func.sum(UsageDay.hits), func.sum(UsageDay.writes),
                     func.sum(UsageDay.docs))
            .filter(cond).group_by(UsageDay.tenant_id).all())
    for tid, hits, writes, docs in rows:
        life = db.get(UsageLifetime, tid)
        if life is None:
            life = UsageLifetime(tenant_id=tid, hits=0, writes=0, docs=0)
            db.add(life)
        life.hits = (life.hits or 0) + (hits or 0)
        life.writes = (life.writes or 0) + (writes or 0)
        life.docs = (life.docs or 0) + (docs or 0)


def flush() -> int:
    """เขียนที่ค้างในหน่วยความจำลงฐานข้อมูล (รวมยอดกับของเดิมของวันนั้น)"""
    global _last_flush, _last_purge
    with _lock:
        pending, _buf_clear = dict(_buf), _buf.clear()
        _last_flush = time.time()
    if not pending:
        return 0
    from app.accounts import acc_session, UsageDay
    db = acc_session()
    try:
        for (tid, uid, day), row in pending.items():
            rec = (db.query(UsageDay)
                   .filter_by(tenant_id=tid, uid=uid, day=day).first())
            if rec is None:
                rec = UsageDay(tenant_id=tid, uid=uid, day=day,
                               first_at=row["first_at"], modules="{}")
                db.add(rec)
            rec.username = row["username"] or rec.username
            rec.display_name = row["display_name"] or rec.display_name
            rec.hits = (rec.hits or 0) + row["hits"]
            rec.writes = (rec.writes or 0) + row["writes"]
            rec.docs = (rec.docs or 0) + row["docs"]
            if row["last_at"] and (rec.last_at is None or row["last_at"] > rec.last_at):
                rec.last_at = row["last_at"]
            if row.get("hours"):
                hs = _jload(rec.hours)
                for k, v in row["hours"].items():
                    hs[k] = hs.get(k, 0) + v
                rec.hours = json.dumps(hs)
            if row.get("active_sec"):
                rec.active_sec = (rec.active_sec or 0) + row["active_sec"]
            if row.get("clicks"):
                rec.clicks = json.dumps(_merge_clicks(_jload(getattr(rec, "clicks", None)), row["clicks"]),
                                        ensure_ascii=False)
            if row.get("events"):
                ev = _jload(getattr(rec, "events", None))
                for t, box in row["events"].items():
                    cur = ev.setdefault(t, {})
                    for k, v in box.items():
                        if t == "pdoc":
                            cur[k] = min(cur.get(k) or v, v)
                        elif k in cur or len(cur) < _MAX_EVENT_KEYS:
                            cur[k] = cur.get(k, 0) + v
                rec.events = json.dumps(ev, ensure_ascii=False)
            if row.get("pages"):
                pg = _jload(rec.pages)
                for k, (s, n) in row["pages"].items():
                    old = pg.get(k) or [0, 0]
                    if k in pg or len(pg) < _MAX_PAGES:
                        pg[k] = [old[0] + s, old[1] + n]
                rec.pages = json.dumps(pg, ensure_ascii=False)
            try:
                mods = json.loads(rec.modules or "{}")
            except Exception:
                mods = {}
            for k, v in row["modules"].items():
                mods[k] = mods.get(k, 0) + v
            rec.modules = json.dumps(mods, ensure_ascii=False)
        db.commit()
    except Exception as e:  # noqa: BLE001
        # บันทึกไม่สำเร็จ (เช่น ฐานข้อมูลถูกล็อกชั่วคราว) -> คืนยอดกลับเข้าคิว รอบหน้าลองใหม่
        # ของเดิมทิ้งยอดไปเลยและไม่บอกใคร ประวัติการใช้งานจึงหายได้ทั้งวันโดยไม่รู้ตัว
        db.rollback()
        print("[usage] บันทึกการใช้งานไม่สำเร็จ จะลองใหม่:", repr(e))
        with _lock:
            for key, row in pending.items():
                cur = _buf.get(key)
                if cur is None:
                    _buf[key] = row
                    continue
                for k in ("hits", "writes", "docs", "active_sec"):
                    cur[k] = cur.get(k, 0) + row.get(k, 0)
                for h, v in row.get("hours", {}).items():
                    cur.setdefault("hours", {})[h] = cur.setdefault("hours", {}).get(h, 0) + v
                for pk, (s, n) in row.get("pages", {}).items():
                    pg = cur.setdefault("pages", {}).setdefault(pk, [0, 0])
                    pg[0] += s
                    pg[1] += n
                if row.get("clicks"):
                    _merge_clicks(cur.setdefault("clicks", {}), row["clicks"])
                for t, box in row.get("events", {}).items():
                    cb = cur.setdefault("events", {}).setdefault(t, {})
                    for k, v in box.items():
                        cb[k] = min(cb.get(k) or v, v) if t == "pdoc" else cb.get(k, 0) + v
                cur["first_at"] = min(cur["first_at"], row["first_at"])
                for m, v in row["modules"].items():
                    cur["modules"][m] = cur["modules"].get(m, 0) + v
        return 0
    finally:
        db.close()
    # ล้างข้อมูลเก่าวันละครั้ง แยกจากการบันทึกยอดวันนี้ (ล้างพลาดก็ไม่ทำให้ยอดวันนี้หาย)
    today = date.today().isoformat()
    if _last_purge != today:
        db = acc_session()
        try:
            purge_old(db)
            db.commit()
            _last_purge = today
        except Exception as e:  # noqa: BLE001
            db.rollback()
            print("[usage] ล้างข้อมูลการใช้งานเก่าไม่สำเร็จ:", repr(e))
        finally:
            db.close()
    return len(pending)


def purge_old(db, today=None) -> None:
    """ลบสรุปที่หมดอายุ (รวมเข้ายอดสะสมก่อน) ผู้เรียกต้อง commit เอง"""
    from app.accounts import UsageDay
    cond = _old_rows(db, today)
    _fold_into_lifetime(db, cond)
    db.query(UsageDay).filter(cond).delete(synchronize_session=False)


def days_with_data(db, limit: int = RETENTION_DAYS) -> list:
    """วันที่ที่มีข้อมูล (ใหม่ไปเก่า) ไว้ทำตัวเลือกวันในคอนโซล"""
    from app.accounts import UsageDay
    rows = (db.query(UsageDay.day).distinct()
            .order_by(UsageDay.day.desc()).limit(limit).all())
    return [r[0] for r in rows if r[0]]


# ---------------------------------------------------------------- สรุปหลายวัน
RANGES = [(1, "วันนี้"), (7, "7 วัน"), (30, "30 วัน"), (90, "90 วัน")]


def range_bounds(days: int, end_day: str = "") -> tuple:
    """ช่วงวันที่ (เริ่ม, สิ้นสุด) ย้อนหลัง days วันโดยนับวันสุดท้ายด้วย"""
    end = date.fromisoformat(end_day) if end_day else date.today()
    start = end - timedelta(days=max(1, days) - 1)
    return start.isoformat(), end.isoformat()


def _mods(text):
    try:
        return json.loads(text or "{}")
    except Exception:
        return {}


def _mod_label(key):
    """คีย์งาน -> ชื่อไทย (คีย์ที่ไม่รู้จักแสดงตามเดิม)"""
    from app.modules import MODULE_LABELS
    return MODULE_LABELS.get(key, key)


def summary_for_range(db, start: str, end: str) -> dict:
    """สรุปการใช้งานทั้งช่วง แยกรายโรงเรียน (มีรายบัญชีซ้อนอยู่ข้างใน)

    คืน  schools = รายโรงเรียนที่มีการใช้งาน (เรียงตามจำนวนครั้ง)
         daily   = ยอดรวมรายวันทุกวันในช่วง (ไว้วาดกราฟแท่ง วันที่ไม่มีข้อมูล = 0)
         idle    = โรงเรียนที่ไม่มีการใช้งานเลยในช่วงนี้ + ใช้ล่าสุดเมื่อไหร่
         totals  = ยอดรวมของทั้งช่วง
    """
    from app.accounts import UsageDay, Tenant
    rows = (db.query(UsageDay)
            .filter(UsageDay.day >= start, UsageDay.day <= end).all())
    tenants = {t.id: t for t in db.query(Tenant).filter(Tenant.plan != "sandbox")}   # ไม่นับระบบตัวอย่าง

    schools, daily = {}, {}
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    d = d0
    while d <= d1:
        daily[d.isoformat()] = {"day": d.isoformat(), "schools": set(), "users": 0,
                                "hits": 0, "writes": 0, "docs": 0}
        d += timedelta(days=1)

    for r in rows:
        t = tenants.get(r.tenant_id)
        sc = schools.get(r.tenant_id)
        if sc is None:
            sc = schools[r.tenant_id] = {
                "tenant_id": r.tenant_id,
                "tenant": (t.name if t else None) or f"โรงเรียน #{r.tenant_id}",
                "plan": (t.plan if t else ""), "expiry": (t.expiry_date if t else None),
                "active": (t.active if t else True),
                "users": {}, "days": set(), "hits": 0, "writes": 0, "docs": 0,
                "modules": {}, "last_at": None,
            }
        u = sc["users"].get(r.uid)
        if u is None:
            u = sc["users"][r.uid] = {"uid": r.uid, "username": r.username,
                                      "display_name": r.display_name, "days": set(),
                                      "hits": 0, "writes": 0, "docs": 0,
                                      "modules": {}, "last_at": None}
        for box in (sc, u):
            box["days"].add(r.day)
            box["hits"] += r.hits or 0
            box["writes"] += r.writes or 0
            box["docs"] += r.docs or 0
            if r.last_at and (box["last_at"] is None or r.last_at > box["last_at"]):
                box["last_at"] = r.last_at
            for k, v in _mods(r.modules).items():
                box["modules"][k] = box["modules"].get(k, 0) + v
        day = daily.get(r.day)
        if day:
            day["schools"].add(r.tenant_id)
            day["users"] += 1
            day["hits"] += r.hits or 0
            day["writes"] += r.writes or 0
            day["docs"] += r.docs or 0

    out_schools = []
    for sc in schools.values():
        users = sorted(sc["users"].values(), key=lambda x: -x["hits"])
        for u in users:
            u["days_active"] = len(u["days"])
            u["modules"] = [(_mod_label(k), v) for k, v in
                            sorted(u["modules"].items(), key=lambda kv: -kv[1])]
        sc["users"] = users
        sc["n_users"] = len(users)
        sc["days_active"] = len(sc["days"])
        sc["modules"] = [(_mod_label(k), v) for k, v in
                         sorted(sc["modules"].items(), key=lambda kv: -kv[1])]
        out_schools.append(sc)
    out_schools.sort(key=lambda x: (-x["hits"], x["tenant"]))

    # โรงเรียนที่ไม่ได้ใช้เลยในช่วงนี้ (เรียงจากที่เงียบนานสุด)
    last_seen = dict(db.query(UsageDay.tenant_id, func.max(UsageDay.day))
                     .group_by(UsageDay.tenant_id).all())
    idle = [{"tenant_id": t.id, "tenant": t.name or f"โรงเรียน #{t.id}",
             "plan": t.plan, "active": t.active, "last_day": last_seen.get(t.id)}
            for t in tenants.values() if t.id not in schools]
    idle.sort(key=lambda x: (x["last_day"] or ""))

    daily_rows = [dict(v, schools=len(v["schools"])) for v in
                  sorted(daily.values(), key=lambda x: x["day"])]
    return {
        "schools": out_schools, "idle": idle, "daily": daily_rows,
        "totals": {
            "schools": len(out_schools),
            "users": sum(s["n_users"] for s in out_schools),
            "hits": sum(s["hits"] for s in out_schools),
            "writes": sum(s["writes"] for s in out_schools),
            "docs": sum(s["docs"] for s in out_schools),
        },
    }
