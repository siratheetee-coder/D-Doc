"""หน้า "ใช้งานยากตรงไหน" (คอนโซลเจ้าของระบบ) รวมทุกโรงเรียน ไม่รวมระบบตัวอย่าง

ใช้ข้อมูลชุดย่อยที่เก็บทุกโรงเรียน: เวลาใช้งานจริง ฟอร์มที่ทำไม่จบ จำนวนครั้งที่ค้นหาไม่พบ
(ข้อมูลเชิงลึกกว่านี้อยู่ที่หน้าข้อมูลวิจัย เฉพาะโรงเรียนนำร่อง)
"""
from datetime import date


def collect_all(acc_db, start: date, end: date) -> dict:
    from app.accounts import UsageDay, Tenant
    from app.services.research import _jl, _friction
    tenants = {t.id: t for t in acc_db.query(Tenant).filter(Tenant.plan != "sandbox")}
    ev, per = {}, {}
    q = acc_db.query(UsageDay).filter(UsageDay.day >= start.isoformat(), UsageDay.day <= end.isoformat())
    for r in q:
        t = tenants.get(r.tenant_id)
        if t is None:
            continue
        s = per.setdefault(r.tenant_id, {"tenant": t, "active": 0, "days": set(), "users": set(),
                                         "abandon": 0, "starts": 0, "nosearch": 0, "last": r.day})
        s["active"] += r.active_sec or 0
        s["days"].add(r.day)
        s["users"].add(r.uid)
        s["last"] = max(s["last"], r.day)
        for typ, box in _jl(r.events).items():
            if typ not in ("fstart", "fsubmit", "fabandon", "nosearch") or not isinstance(box, dict):
                continue
            tgt = ev.setdefault(typ, {})
            for k, v in box.items():
                # คำค้นของโรงเรียนนำร่องเก็บเป็นข้อความ หน้านี้นับรวมเป็นจำนวนครั้งเท่านั้น
                kk = "*" if typ == "nosearch" else k
                tgt[kk] = tgt.get(kk, 0) + int(v or 0)
                if typ == "fabandon":
                    s["abandon"] += int(v or 0)
                elif typ == "fstart":
                    s["starts"] += int(v or 0)
                elif typ == "nosearch":
                    s["nosearch"] += int(v or 0)
    fr = _friction(ev)
    schools = []
    for tid, t in tenants.items():
        s = per.get(tid)
        schools.append({"tenant": t, "hours": round((s["active"] if s else 0) / 3600, 1),
                        "days": len(s["days"]) if s else 0, "users": len(s["users"]) if s else 0,
                        "abandon": s["abandon"] if s else 0, "starts": s["starts"] if s else 0,
                        "nosearch": s["nosearch"] if s else 0, "last": s["last"] if s else None,
                        "pilot": bool(getattr(t, "research_pilot", False))})
    schools.sort(key=lambda x: (x["hours"], x["days"], x["tenant"].name or ""))
    return {"forms": fr["forms"], "abandon": fr["abandon"], "starts": fr["starts"],
            "nosearch": sum(ev.get("nosearch", {}).values()), "schools": schools,
            "hours": round(sum(x["hours"] for x in schools), 1),
            "active_schools": sum(1 for x in schools if x["days"])}
