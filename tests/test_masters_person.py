"""
หน้าบุคลากร/ฝ่ายแบบใหม่: รายชื่ออ่านอย่างเดียว + หน้ารายคน (ข้อมูล/ลายเซ็น/บัญชี) + ฝ่ายในแผงด้านข้าง
"""
from tests.test_subsidy import env  # noqa: F401
from app.models import Person, Department

MARK = "ทดสอบบุคลากร_"


def _db():
    import app.tenancy as tn
    return tn.session_for(next(iter(tn._engines)))


def test_person_detail_and_save(env):
    c = env
    db = _db()
    try:
        r = c.post("/masters/person", data={"name": MARK + "ก", "position": "ครู"}, follow_redirects=False)
        assert r.status_code == 303
        p = db.query(Person).filter_by(name=MARK + "ก").first()
        assert p
        lst = c.get("/masters")
        assert lst.status_code == 200 and f"/masters/person/{p.id}" in lst.text and "ยังไม่มีบัญชีเข้าระบบ" in lst.text
        page = c.get(f"/masters/person/{p.id}")
        assert page.status_code == 200 and "บัญชีเข้าระบบ" in page.text
        r = c.post(f"/masters/person/{p.id}/save", data={
            "name": MARK + "ก", "position": "ครูชำนาญการ", "person_type": "ครู",
            "phone": "0812345678", "email": "t@example.com", "birthdate": "01/02/2520",
            "active": "1"}, follow_redirects=False)
        assert r.status_code == 303 and f"/masters/person/{p.id}" in r.headers["location"]
        db.expire_all()
        p = db.get(Person, p.id)
        assert p.position == "ครูชำนาญการ" and p.phone == "0812345678" and p.active and p.birthdate
        c.post(f"/masters/person/{p.id}/save", data={"name": MARK + "ก"}, follow_redirects=False)
        db.expire_all()
        assert db.get(Person, p.id).active is False
        assert c.get("/masters/person/999999", follow_redirects=False).status_code == 303
    finally:
        for x in db.query(Person).filter(Person.name.like(MARK + "%")).all():
            db.delete(x)
        db.commit(); db.close()


def test_department_redirects_to_tab(env):
    c = env
    db = _db()
    try:
        r = c.post("/masters/department", data={"name": MARK + "ฝ่าย"}, follow_redirects=False)
        assert "tab=dept" in r.headers["location"]
        d = db.query(Department).filter_by(name=MARK + "ฝ่าย").first()
        r = c.post(f"/masters/department/{d.id}/update", data={"name": MARK + "ฝ่าย2"}, follow_redirects=False)
        assert "tab=dept" in r.headers["location"]
        r = c.post(f"/masters/department/{d.id}/delete", follow_redirects=False)
        assert "tab=dept" in r.headers["location"]
    finally:
        for x in db.query(Department).filter(Department.name.like(MARK + "%")).all():
            db.delete(x)
        db.commit(); db.close()
