"""
ขึ้นปีการศึกษาใหม่แบบ 3 ขั้น + ทะเบียนนักเรียนหน้าใหม่
- เลื่อนชั้นปกติ ซ้ำชั้น (keep) ย้ายออก (out) ชั้นปลายทางแก้เองได้ ชั้นสุดท้ายเป็นจบการศึกษา
- อัปเดต inline คืน ok=false เมื่อไม่มีนักเรียนคนนั้น (หน้าเว็บใช้ตัดสินว่าบันทึกไม่สำเร็จ)
"""
from tests.test_subsidy import env  # noqa: F401
from app.models import Student

MARK = "ทดสอบเลื่อน_"


def _db():
    import app.tenancy as tn
    return tn.session_for(next(iter(tn._engines)))


def _clean(db):
    for s in db.query(Student).filter(Student.name.like(MARK + "%")).all():
        db.delete(s)
    db.commit()


def test_promote_keep_out_and_target(env):
    c = env
    db = _db()
    try:
        _clean(db)
        # ล้างนักเรียนอื่นในชั้นที่ใช้ทดสอบ ไม่ให้ปนผล: ใช้ห้องเฉพาะ
        a = Student(name=MARK + "ก", level="ป.1", room="9")
        b = Student(name=MARK + "ข", level="ป.1", room="9")
        d = Student(name=MARK + "ค", level="ป.1", room="9")
        e = Student(name=MARK + "ง", level="ม.3", room="9")
        f = Student(name=MARK + "จ", level="ป.2", room="9")
        db.add_all([a, b, d, e, f]); db.commit()
        page = c.get("/students/promote")
        assert page.status_code == 200 and "ซ้ำชั้น" in page.text and MARK + "ก" in page.text
        r = c.post("/students/promote", data={
            f"x_{b.id}": "keep", f"x_{d.id}": "out",
            "t_ป.2|9": "ป.4",            # แก้ชั้นปลายทางของกลุ่ม ป.2/9 เอง
        }, follow_redirects=False)
        assert r.status_code == 303 and "kept=" in r.headers["location"]
        db.expire_all()
        assert db.get(Student, a.id).level == "ป.2"
        assert db.get(Student, b.id).level == "ป.1"
        assert db.get(Student, d.id).level == "ย้ายออก"
        assert db.get(Student, e.id).level == "จบการศึกษา"
        assert db.get(Student, f.id).level == "ป.4"
        # ย้ายออก/จบแล้ว ไม่ถูกเลื่อนซ้ำในรอบถัดไป
        assert all(MARK + "ค" not in s.name for g in __import__("app.routers.pages", fromlist=["x"])._promote_groups(db) for s in g["students"])
        lst = c.get("/students")
        assert lst.status_code == 200 and "ย้ายออก" in lst.text and 'id="dirtyBar"' in lst.text
    finally:
        _clean(db)


def test_inline_update_reports_missing(env):
    c = env
    r = c.post("/students/99999999/update", data={"name": "x"}, headers={"X-Requested-With": "fetch"})
    assert r.status_code == 200 and r.json() == {"ok": False}
