"""รอบ 2: แก้ไขข้อมูลทะเบียนหนังสือรับ/ส่ง ไม่แตะการเวียน + เก็บประวัติการแก้"""
from datetime import datetime

from tests.test_subsidy import env  # noqa: F401
from app.models import IncomingLetter, LetterRecipient, OutgoingLetter, Person


def _db():
    import app.tenancy as tn
    return tn.session_for(next(iter(tn._engines)))


def test_edit_incoming_keeps_routing_and_logs_history(env):
    with _db() as db:
        p = db.query(Person).first()
        r = IncomingLetter(fiscal_year=2570, calendar_year=2569, recv_no=50, recv_date=datetime(2026, 11, 2, 9, 30),
                           subject="เรื่องพิมพ์ผิด", from_org="สพป.", route_status="sent",
                           director_order="ทราบ", director_name="ผอ.")
        db.add(r); db.flush()
        db.add(LetterRecipient(letter_id=r.id, person_id=p.id, name=p.name, ack_at=datetime(2026, 11, 3)))
        db.commit(); rid = r.id
    assert env.get(f"/admin/incoming/{rid}/edit").status_code == 200
    res = env.post(f"/admin/incoming/{rid}/edit", data={"subject": "เรื่องที่ถูกต้อง", "from_org": "สพป. เขต 1",
                                                        "recv_date": "02/11/2569", "letter_no": "ศธ 1/2"},
                   follow_redirects=False)
    assert res.status_code == 303 and f"/admin/incoming/{rid}?msg=" in res.headers["location"]
    with _db() as db:
        r = db.get(IncomingLetter, rid)
        assert r.subject == "เรื่องที่ถูกต้อง" and r.from_org == "สพป. เขต 1"
        assert r.route_status == "sent" and r.director_order == "ทราบ" and r.recv_no == 50
        assert r.recv_date.hour == 9                               # เวลารับเดิมไม่หาย
        assert len(r.recipients) == 1 and r.recipients[0].ack_at is not None
        assert "เรื่องพิมพ์ผิด" in (r.edit_log or "")
    page = env.get(f"/admin/incoming/{rid}/edit").text
    assert "เรื่องพิมพ์ผิด" in page and "ประวัติการแก้ไข" in page


def test_edit_incoming_rejects_other_year(env):
    with _db() as db:
        r = IncomingLetter(fiscal_year=2570, calendar_year=2569, recv_no=51, recv_date=datetime(2026, 11, 2), subject="x")
        db.add(r); db.commit(); rid = r.id
    res = env.post(f"/admin/incoming/{rid}/edit", data={"subject": "x", "recv_date": "02/01/2570"}, follow_redirects=False)
    assert "err=" in res.headers["location"]
    with _db() as db:
        assert db.get(IncomingLetter, rid).recv_date.year == 2026


def test_edit_outgoing(env):
    with _db() as db:
        o = OutgoingLetter(fiscal_year=2570, send_seq=9, send_no="ศธ 04/9", date=datetime(2026, 11, 5), subject="ก", to_org="ข")
        db.add(o); db.commit(); oid = o.id
    res = env.post(f"/admin/outgoing/{oid}/edit", data={"subject": "เรื่องใหม่", "to_org": "หน่วยงานใหม่", "date": "06/11/2569"},
                   follow_redirects=False)
    assert res.status_code == 303
    with _db() as db:
        o = db.get(OutgoingLetter, oid)
        assert o.subject == "เรื่องใหม่" and o.send_no == "ศธ 04/9" and o.date.day == 6
