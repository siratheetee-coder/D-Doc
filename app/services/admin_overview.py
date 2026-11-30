"""ข้อมูลหน้าหลักงานธุรการ (/admin): งานที่ต้องทำทันที แทนจำนวนเอกสารอย่างเดียว

- การ์ด: ยังไม่เวียน / รอ ผอ. สั่งการ / ยังมีผู้ไม่รับทราบ / รายงานรอตรวจ (+ เกินกำหนด)
- งานที่ต้องดำเนินการ: หนังสือที่ค้างขั้นของธุรการ (ยังไม่เวียน รอ ผอ. รายงานรอตรวจ)
- งานใกล้ครบกำหนด: งานที่มอบหมายและยังไม่เสร็จ ครบกำหนดใน 7 วัน
- กิจกรรมล่าสุด: หนังสือรับ ส่ง บันทึก คำสั่ง ที่ลงทะเบียนล่าสุด
นับเฉพาะปีทะเบียนปัจจุบัน (ปีปฏิทิน) ตรงกับหน้าทะเบียน
"""
from __future__ import annotations

from datetime import datetime, timedelta


def overview(db, cy: int) -> dict:
    from sqlalchemy.orm import selectinload
    from app.models import IncomingLetter, LetterRecipient, OfficeMemo, OutgoingLetter, SchoolOrder
    from app.services.letter_tracking import overdue
    now = datetime.now()
    letters = (db.query(IncomingLetter).options(selectinload(IncomingLetter.recipients).selectinload(LetterRecipient.task))
               .filter(IncomingLetter.calendar_year == cy).all())
    not_routed = [r for r in letters if not r.route_status]
    at_director = [r for r in letters if r.route_status == "director"]
    sent = [r for r in letters if r.route_status == "sent"]
    unacked = [r for r in sent if any(not x.ack_at for x in r.recipients)]
    tasks = [(r, x, x.task) for r in sent for x in r.recipients if x.task]
    review = [(r, x, t) for r, x, t in tasks if t.status == "submitted"]
    late = [(r, x, t) for r, x, t in tasks if overdue(t)]
    soon = sorted([(r, x, t) for r, x, t in tasks
                   if t.due_at and t.status not in ("done",) and now <= t.due_at <= now + timedelta(days=7)],
                  key=lambda v: v[2].due_at)

    todo = []
    for r in sorted(not_routed, key=lambda r: r.recv_date or now)[:3]:
        todo.append({"r": r, "label": "ยังไม่เวียน", "tone": "amber", "btn": "จัดส่งเวียน", "href": f"/admin/incoming/{r.id}"})
    for r in at_director[:2]:
        todo.append({"r": r, "label": "รอ ผอ.", "tone": "violet", "btn": "เปิดหนังสือ", "href": f"/admin/incoming/{r.id}"})
    seen = set()
    for r, x, t in review:
        if r.id in seen:
            continue
        seen.add(r.id)
        todo.append({"r": r, "label": "รอตรวจผล", "tone": "blue", "btn": "ตรวจรายงาน",
                     "href": f"/admin/incoming-tracking?year={cy}&status=review"})
        if len(seen) >= 2:
            break

    act = []
    for r in db.query(IncomingLetter).order_by(IncomingLetter.id.desc()).limit(4):
        act.append((getattr(r, "created_at", None) or r.recv_date, "in", f"รับหนังสือเข้า: {r.subject or '-'} (เลขรับ {r.recv_no})", f"/admin/incoming/{r.id}"))
    for r in db.query(OutgoingLetter).order_by(OutgoingLetter.id.desc()).limit(4):
        act.append((getattr(r, "created_at", None) or r.date, "out", f"ส่งหนังสือออก: {r.subject or '-'} (เลขที่ {r.send_no or '-'})", "/admin/outgoing"))
    for r in db.query(OfficeMemo).order_by(OfficeMemo.id.desc()).limit(2):
        act.append((getattr(r, "created_at", None) or r.date, "memo", f"บันทึกข้อความ: {r.subject or '-'}", "/admin/memos"))
    for r in db.query(SchoolOrder).order_by(SchoolOrder.id.desc()).limit(2):
        act.append((getattr(r, "created_at", None) or r.date, "order", f"คำสั่งโรงเรียน: {r.subject or '-'}", "/admin/orders"))
    act = sorted([a for a in act if a[0]], key=lambda a: a[0], reverse=True)[:5]

    return {"c_not_routed": len(not_routed), "c_director": len(at_director), "c_unacked": len(unacked),
            "c_review": len(review), "c_late": len(late), "todo": todo[:5],
            "soon": [{"name": x.name, "what": (t.instruction or r.subject or "")[:80], "due": t.due_at,
                      "href": f"/admin/incoming/{r.id}"} for r, x, t in soon[:4]],
            "activity": [{"at": a[0], "kind": a[1], "text": a[2], "href": a[3]} for a in act]}
