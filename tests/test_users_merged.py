"""
รอบ 3: จัดการผู้ใช้ + บัญชีครูรวมหน้าเดียว
- /users มีแท็บครู/ตั้งค่าไอดีครู, หน้าบัญชีเก่าพาไปหน้าใหม่
- สร้างบัญชีครูหลายคน แสดงรหัสครั้งเดียว และรายงานคนที่สร้างไม่สำเร็จ
- หน้ารายบัญชี + action กลับมาที่หน้ารายบัญชี
"""
import time
from tests.test_subsidy import env  # noqa: F401
from app.models import Person

MARK = "ทดสอบบัญชี_"


def _db():
    import app.tenancy as tn
    return tn.session_for(next(iter(tn._engines)))


def test_users_merged_flow(env):
    c = env
    db = _db()
    try:
        r = c.get("/users")
        if r.status_code != 200 or "จัดการผู้ใช้" not in r.text:
            raise AssertionError(r.status_code)
        assert "ตั้งค่าไอดีครู" in r.text
        old = c.get("/academic/teacher-accounts", follow_redirects=False)
        assert old.status_code == 303 and "/users?tab=teacher" in old.headers["location"]
        a = Person(name=MARK + "ก"); b = Person(name=MARK + "ข")
        db.add_all([a, b]); db.commit()
        page = c.get(f"/users/teachers/new?pid={a.id}")
        assert page.status_code == 200 and MARK + "ก" in page.text
        u = "tq%d" % (int(time.time()) % 100000)
        r = c.post("/users/teachers/new", data={
            "pid": [str(a.id), str(b.id)],
            f"u_{a.id}": u, f"p_{a.id}": "Bakemo482",
            f"u_{b.id}": u + "x", f"p_{b.id}": "123"})            # รหัสสั้น -> ไม่สำเร็จ
        assert r.status_code == 200
        assert "Bakemo482" in r.text and "สร้างไม่สำเร็จ 1 คน" in r.text
        from app.accounts import list_teacher_accounts
        import app.tenancy as tn
        accts = [x for x in list_teacher_accounts(_tid(c)) if x["person_id"] == a.id]
        assert accts
        uid = accts[0]["id"]
        d = c.get(f"/users/{uid}")
        assert d.status_code == 200 and "พื้นที่อันตราย" in d.text
        r = c.post(f"/users/{uid}/toggle", follow_redirects=False)
        assert r.headers["location"].startswith(f"/users/{uid}")
        r = c.post(f"/users/{uid}/delete", follow_redirects=False)
        assert r.headers["location"].startswith("/users")
    finally:
        for x in db.query(Person).filter(Person.name.like(MARK + "%")).all():
            db.delete(x)
        db.commit(); db.close()


def _tid(c):
    from app.accounts import acc_session, Account
    s = acc_session()
    try:
        return s.query(Account).filter_by(is_owner=True).first().tenant_id
    finally:
        s.close()
