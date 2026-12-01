"""โรงเรียนนำร่องวิจัย TDRI: เก็บสรุปการใช้งาน 400 วัน (ที่อื่น 90 วัน) + หน้าข้อมูลวิจัย + ส่งออก Excel"""
from datetime import date, datetime, timedelta

from tests.test_subsidy import env  # noqa: F401  (fixture)


def _boss():
    from fastapi.testclient import TestClient
    from app.accounts import acc_session, Account, hash_password
    from app.main import app
    db = acc_session()
    try:
        if not db.query(Account).filter_by(username="boss_rs").first():
            db.add(Account(username="boss_rs", password_hash=hash_password("Boss2569xyz"), role="superadmin"))
            db.commit()
    finally:
        db.close()
    c = TestClient(app)
    c.post("/login", data={"username": "boss_rs", "password": "Boss2569xyz"})
    return c


def test_pilot_keeps_400_days_others_90(env):
    import app.usage as usage
    from app.accounts import acc_session, Tenant, UsageDay
    db = acc_session()
    try:
        a = Tenant(name="นำร่องทดสอบ", slug="pilot-rs", research_pilot=True)
        b = Tenant(name="ทั่วไปทดสอบ", slug="plain-rs")
        db.add_all([a, b]); db.flush()
        old = (date.today() - timedelta(days=200)).isoformat()
        older = (date.today() - timedelta(days=420)).isoformat()
        for tid, d in ((a.id, old), (b.id, old), (a.id, older)):
            db.add(UsageDay(tenant_id=tid, uid=1, day=d, hits=5, writes=1, docs=1, modules="{}"))
        db.commit()
        usage.purge_old(db); db.commit()
        left = {(r.tenant_id, r.day) for r in db.query(UsageDay).filter(UsageDay.tenant_id.in_([a.id, b.id]))}
        assert left == {(a.id, old)}
    finally:
        db.close()


def test_research_page_and_export(env):
    import json
    from app.accounts import acc_session, Tenant, UsageDay
    c = _boss()
    db = acc_session()
    try:
        t = Tenant(name="โรงเรียนนำร่องหน้า", slug="pilot-page")
        db.add(t); db.commit(); tid = t.id
        day = date(2026, 12, 1)
        db.add(UsageDay(tenant_id=tid, uid=7, day=day.isoformat(), hits=40, writes=9, docs=3,
                        modules=json.dumps({"procurement": 20, "finance": 15, "lunch": 5}),
                        first_at=datetime(2026, 12, 1, 9, 0), last_at=datetime(2026, 12, 1, 10, 30)))
        db.commit()
    finally:
        db.close()
    assert c.post(f"/admin-console/tenant/{tid}/pilot", data={"on": "1", "back": "/admin-console/research"},
                  follow_redirects=False).headers["location"].startswith("/admin-console/research")
    html = c.get("/admin-console/research?start=01/11/2569&end=31/12/2569").text
    assert "ข้อมูลการใช้งานของโรงเรียนนำร่อง" in html and "โรงเรียนนำร่องหน้า" in html and "ธ.ค. 2569" in html
    x = c.get("/admin-console/research.xlsx?start=01/11/2569&end=31/12/2569")
    assert x.status_code == 200 and x.content[:2] == b"PK"
    from io import BytesIO
    from openpyxl import load_workbook
    ws = load_workbook(BytesIO(x.content))["สรุปทั้งช่วง"]
    row = [r for r in ws.iter_rows(min_row=2, values_only=True) if r[0] and str(r[0]).startswith("S")]
    assert row and "โรงเรียนนำร่องหน้า" not in str(row) and row[0][3] == 1.5 and row[0][6] == 20
    main = c.get("/admin-console").text
    assert "นำร่องวิจัย" in main and "จัดการ ▾" in main
