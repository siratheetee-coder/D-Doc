"""ไอดีนักเรียนในหน้าจัดการผู้ใช้: ใช้ทะเบียนกลาง ไม่ต้องมีงานวิชาการ"""
import re
from tests.test_subsidy import env  # noqa: F401
from tests.test_student_portal import _db, _login


def test_users_students_without_academic(env, monkeypatch):
    from app.models import Student
    from app import accounts as acc
    with _db() as s:
        a = Student(name="เด็กชายซี ทดสอบไอดี", student_no="91001", level="ม.2", room="3")
        g = Student(name="เด็กหญิงจบ ทดสอบไอดี", student_no="91002", level="จบการศึกษา")
        s.add_all([a, g]); s.commit(); aid = a.id
    try:
        r = env.get("/users/students")
        assert r.status_code == 200 and "เด็กชายซี ทดสอบไอดี" in r.text and "เด็กหญิงจบ" not in r.text
        r = env.post("/users/students/create", data={"sid": str(aid)})
        assert r.status_code == 200 and "ม.2/3" in r.text
        cards = dict(re.findall(r'class="v">([^<]+)</div>\s*<div class="k">รหัสผ่าน</div><div class="v">(\d{6})<', r.text))
        (un, pw), = cards.items()
        # ไอดีนักเรียนไม่นับเป็นเจ้าหน้าที่
        assert un not in env.get("/users").text
        env.post("/users/students/portal", data={"on": "1"})
        db = acc.acc_session(); u = db.query(acc.Account).filter_by(username=un).first()
        u.must_change_password = False; db.commit(); db.close()
        # โรงเรียนไม่มีงานวิชาการ: ล็อกอินได้ เห็นหน้าตัวเอง ไม่มีแท็บเวลาเรียน
        monkeypatch.setattr(acc, "tenant_modules", lambda tid: {"procurement", "finance"})
        c, r = _login(un, pw)
        assert r.status_code == 303
        page = c.get("/student").text
        assert "เด็กชายซี" in page and "ม.2/3" in page and 'href="/student/attendance"' not in page
        assert c.get("/student/grades", follow_redirects=False).headers["location"] == "/student"
        # ปิดบัญชีจากหน้าจัดการผู้ใช้
        env.post(f"/users/students/{aid}/active", data={"on": "0"})
        assert acc.student_accounts(next(iter([u.tenant_id for u in [acc.acc_session().query(acc.Account).filter_by(username=un).first()]])))[aid]["active"] is False
    finally:
        db = acc.acc_session()
        db.query(acc.Account).filter(acc.Account.student_id == aid).delete(); db.commit(); db.close()
        with _db() as s:
            for x in s.query(Student).filter(Student.name.like("%ทดสอบไอดี")).all():
                s.delete(x)
            s.commit()


def test_users_emails_page(env):
    from app.models import Person
    with _db() as s:
        p = Person(name="ครูทดสอบอีเมล ใหม่", active=True); s.add(p); s.commit(); pid = p.id
    try:
        assert "ครูทดสอบอีเมล ใหม่" in env.get("/users/emails").text
        r = env.post("/users/emails", data={f"email_{pid}": "kru.test@example.com"}, follow_redirects=False)
        assert r.status_code == 303
        r = env.post("/users/emails", data={f"email_{pid}": "ผิดรูปแบบ"}, follow_redirects=False)
        assert "err=" in r.headers["location"]
        with _db() as s:
            assert s.get(Person, pid).email == "kru.test@example.com"
    finally:
        with _db() as s:
            s.delete(s.get(Person, pid)); s.commit()
