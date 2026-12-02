"""ตัวเลขหน้าภาพรวมงานบริหารทั่วไป: เข้าแถววันนี้ นักเรียนที่ต้องติดตาม เงินฝากวันนี้ ทัศนศึกษาที่ต้องทำต่อ

classes = ห้องที่บัญชีนี้ดูได้ (ครูเห็นเฉพาะห้องประจำชั้นตัวเอง เจ้าหน้าที่เห็นทุกห้อง)
"""
from datetime import datetime

from app.models import Arrival, BehaviorRecord, FieldTrip, SavingsTxn

TRIP_OPEN = ("draft", "requested", "approved", "done")   # ยังไม่รายงานผล = ยังต้องทำต่อ
TRIP_LABEL = {"draft": "ร่าง", "requested": "รออนุญาต", "approved": "เตรียมเดินทาง",
              "done": "รอรายงานผล", "reported": "เสร็จสิ้น"}


def summary(db, classes, day: str, year: int, label_of) -> dict:
    from app.services import behavior
    # ---------- เข้าแถว
    sid_cls, rooms = {}, []
    for c in classes:
        ids = [s.student_id for s in c.students if s.student_id]
        for i in ids:
            sid_cls[i] = c
        rooms.append({"c": c, "label": label_of(c), "ids": ids})
    all_ids = list(sid_cls)
    recs = (db.query(Arrival).filter(Arrival.date == day, Arrival.student_id.in_(all_ids)).all()
            if all_ids else [])
    by_sid = {r.student_id: r for r in recs}
    cnt = {"ontime": 0, "late": 0, "absent": 0, "skip": 0}
    for r in recs:
        if r.status in cnt:
            cnt[r.status] += 1
    for rm in rooms:
        rm["n"] = len(rm["ids"])
        rm["done"] = sum(1 for i in rm["ids"] if i in by_sid)
    with_kids = [r for r in rooms if r["n"]]
    rooms_done = sum(1 for r in with_kids if r["done"] >= r["n"])
    unchecked = [r for r in with_kids if r["done"] < r["n"]]
    cnt["none"] = len(all_ids) - len(recs)

    # ---------- ความประพฤติ: ต่ำกว่าเกณฑ์เชิญผู้ปกครอง
    st = behavior.setting(db)
    sc = behavior.scores(db, year, all_ids) if all_ids else {}
    follow = sorted(((sid, sc.get(sid, st.full)) for sid in all_ids
                     if sc.get(sid, st.full) < (st.warn_parent or 0)), key=lambda x: x[1])

    # ---------- ธนาคารโรงเรียน วันนี้ (ครูเห็นเฉพาะนักเรียนห้องตัวเอง)
    q = db.query(SavingsTxn).filter(SavingsTxn.date == day, SavingsTxn.void == False)  # noqa: E712
    if all_ids is not None:
        q = q.filter(SavingsTxn.student_id.in_(all_ids or [0]))
    dep = wd = 0.0
    dep_n = 0
    for t in q:
        if t.kind == "dep":
            dep += t.amount
            dep_n += 1
        else:
            wd += t.amount

    # ---------- ทัศนศึกษา
    trips = (db.query(FieldTrip).filter(FieldTrip.year == year, FieldTrip.status.in_(TRIP_OPEN))
             .order_by(FieldTrip.depart_at.is_(None), FieldTrip.depart_at).all())
    now = datetime.now()
    upcoming = next((t for t in trips if t.depart_at and t.depart_at >= now), None)

    # ---------- งานที่ต้องจัดการ (สั้นๆ ไม่เกิน 5 ข้อ)
    tasks = []
    for r in unchecked[:2]:
        tasks.append({"icon": "assembly", "text": f"{r['label']} ยังไม่เช็กเข้าแถว" if not r["done"]
                      else f"{r['label']} เช็กแล้ว {r['done']}/{r['n']} คน",
                      "btn": "เปิดรายชื่อ", "href": f"/general/assembly?cid={r['c'].id}&date={day}"})
    if len(unchecked) > 2:
        tasks.append({"icon": "assembly", "text": f"อีก {len(unchecked) - 2} ห้องยังเช็กไม่ครบ",
                      "btn": "ดูทุกห้อง", "href": f"/general/arrival/stats"})
    if follow:
        tasks.append({"icon": "star", "text": f"นักเรียนคะแนนถึงเกณฑ์ติดตาม {len(follow)} คน",
                      "btn": "ตรวจข้อมูล", "href": "/general/behavior"})
    for t in trips[:2]:
        tasks.append({"icon": "bus", "text": ((t.title if (t.title or '').startswith('ทัศนศึกษา') else ('ทัศนศึกษา ' + (t.title or '')).strip())
                               + f" ({TRIP_LABEL.get(t.status, t.status)})"),
                      "btn": "ทำต่อ", "href": f"/general/trips/{t.id}"})

    # ---------- กิจกรรมล่าสุด
    recent = []
    last_arr = (db.query(Arrival).filter(Arrival.student_id.in_(all_ids or [0]))
                .order_by(Arrival.created_at.desc()).first())
    if last_arr and last_arr.created_at:
        c = sid_cls.get(last_arr.student_id)
        recent.append({"at": last_arr.created_at, "icon": "assembly",
                       "text": f"บันทึกการเข้าแถว{(' ห้อง ' + label_of(c)) if c else ''}"})
    last_dep = (db.query(SavingsTxn).filter(SavingsTxn.student_id.in_(all_ids or [0]), SavingsTxn.void == False)  # noqa: E712
                .order_by(SavingsTxn.created_at.desc()).first())
    if last_dep and last_dep.created_at:
        recent.append({"at": last_dep.created_at, "icon": "bank",
                       "text": ("รับฝากเงิน" if last_dep.kind == "dep" else "ถอนเงิน") + " ธนาคารโรงเรียน"})
    last_bh = (db.query(BehaviorRecord).filter(BehaviorRecord.student_id.in_(all_ids or [0]))
               .order_by(BehaviorRecord.id.desc()).first())
    if last_bh and getattr(last_bh, "created_at", None):
        recent.append({"at": last_bh.created_at, "icon": "star",
                       "text": f"บันทึกคะแนนความประพฤติ ({last_bh.label or ('เพิ่ม' if last_bh.points > 0 else 'หัก')})"})
    recent.sort(key=lambda x: x["at"], reverse=True)

    return {"rooms_total": len(with_kids), "rooms_done": rooms_done, "cnt": cnt,
            "follow_n": len(follow), "dep": round(dep, 2), "wd": round(wd, 2), "dep_n": dep_n,
            "trips_n": len(trips), "upcoming": upcoming, "tasks": tasks[:5], "recent": recent[:4]}
