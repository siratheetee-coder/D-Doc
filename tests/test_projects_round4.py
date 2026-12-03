"""
รอบ 4 โครงการ/แผนงบ: หน้าหลักมีการ์ดสรุป + เมนูจัดการแผน, หน้าจัดการปีย้ายหลายโครงการ, นำเข้า Excel ตรวจก่อน
"""
from tests.test_subsidy import env  # noqa: F401
from app.models import Project

MARK = "ทดสอบรอบสี่_"


def _db():
    import app.tenancy as tn
    return tn.session_for(next(iter(tn._engines)))


def test_projects_page_and_move_year(env):
    c = env
    db = _db()
    try:
        a = Project(name=MARK + "ก", budget=1000, plan_year=2590, active=True)
        b = Project(name=MARK + "ข", budget=500, plan_year=2590, active=True)
        db.add_all([a, b]); db.commit()
        r = c.get("/projects?year=2590")
        assert r.status_code == 200 and "จัดการแผน" in r.text and "จ่ายแล้ว" in r.text and "addDlg" in r.text
        y = c.get("/projects/years?year=2590")
        assert y.status_code == 200 and MARK + "ก" in y.text
        r = c.post("/projects/move-year", data={"pid": [str(a.id)], "plan_year": "2591", "from_year": "2590"},
                   follow_redirects=False)
        assert r.status_code == 303 and "moved=1" in r.headers["location"]
        db.expire_all()
        assert db.get(Project, a.id).plan_year == 2591 and db.get(Project, b.id).plan_year == 2590
        imp = c.get("/projects/import")
        assert imp.status_code == 200
    finally:
        for x in db.query(Project).filter(Project.name.like(MARK + "%")).all():
            db.delete(x)
        db.commit(); db.close()
