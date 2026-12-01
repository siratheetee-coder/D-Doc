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
    assert row and "โรงเรียนนำร่องหน้า" not in str(row) and row[0][3] == 1.5 and row[0][8] == 20
    main = c.get("/admin-console").text
    assert "นำร่องวิจัย" in main and "จัดการ ▾" in main


def test_active_time_ping_and_week(env):
    import app.usage as usage
    from app.accounts import acc_session, Tenant, UsageDay
    from app.services.research import collect
    assert usage.page_key("/procurement/12/docs?x=1") == "/procurement/{id}/docs"
    db = acc_session()
    try:
        t = Tenant(name="นำร่องเวลา", slug="pilot-time", research_pilot=True)
        db.add(t); db.commit(); tid = t.id
    finally:
        db.close()
    acc = {"uid": 91, "username": "u91"}
    usage.record(tid, acc, "procurement", "GET")
    usage.record_active(tid, acc, "/procurement/5", 50, view=True)
    usage.record_active(tid, acc, "/procurement/7", 999)      # เกิน 120 วิ ตัดเหลือ 120
    usage.flush()
    db = acc_session()
    try:
        r = db.query(UsageDay).filter_by(tenant_id=tid, uid=91).one()
        assert r.active_sec == 170 and '"/procurement/{id}": [170, 1]' in r.pages
        res = collect(db, date.today(), date.today(), with_work=False)
        assert res["week_peak"] >= 1 and res["pages"][0]["page"] == "/procurement/{id}"
        s = [x for x in res["schools"] if x["tenant"].id == tid][0]
        assert s["total"]["active_hours"] == round(170 / 3600, 1)
    finally:
        db.close()


def test_ping_ignored_for_non_pilot(env):
    c = _boss()
    assert c.post("/usage/ping", json={"p": "/", "s": 30}, follow_redirects=False).status_code in (204, 303, 401)


def test_friction_events(env):
    import app.usage as usage
    from app.accounts import acc_session, Tenant
    from app.services.research import collect
    db = acc_session()
    try:
        t = Tenant(name="นำร่องติดขัด", slug="pilot-fr", research_pilot=True)
        db.add(t); db.commit(); tid = t.id
    finally:
        db.close()
    acc = {"uid": 92}
    usage.record_events(tid, acc, [
        {"t": "fstart", "k": "/procurement/new|/procurement/new"},
        {"t": "fstart", "k": "/procurement/new|/procurement/new"},
        {"t": "fsubmit", "k": "/procurement/new|/procurement/new"},
        {"t": "fabandon", "k": "/procurement/new|/procurement/new|ขั้น 3"},
        {"t": "invalid", "k": "/procurement/new|/procurement/new|title"},
        {"t": "nosearch", "k": "ใบส่งของ"},
        {"t": "hack", "k": "x"},
    ])
    usage.record(tid, acc, "procurement", "GET", "application/pdf", path="/procurement/3/doc/x", pilot=True)
    usage.flush()
    db = acc_session()
    try:
        fr = collect(db, date.today(), date.today(), with_work=False)["friction"]
        f = fr["forms"][0]
        assert (f["starts"], f["saved"], f["abandon"], f["rate"]) == (2, 1, 1, 50) and f["steps"] == [("ขั้น 3", 1)]
        assert fr["invalid"][0]["field"] == "title" and fr["nosearch"][0]["q"] == "ใบส่งของ"
    finally:
        db.close()


def test_click_heatmap(env):
    import app.usage as usage
    from app.accounts import acc_session, Tenant
    from app.services.research import collect
    db = acc_session()
    try:
        t = Tenant(name="นำร่องคลิก", slug="pilot-ck", research_pilot=True)
        db.add(t); db.commit(); tid = t.id
    finally:
        db.close()
    acc = {"uid": 93}
    usage.record_clicks(tid, acc, [
        {"p": "/procurement/new", "x": 12, "y": 5, "l": "ปุ่ม ถัดไป"},
        {"p": "/procurement/new", "x": 12, "y": 5, "l": "ปุ่ม ถัดไป", "r": 1},
        {"p": "/procurement/new", "x": 30, "y": 9, "l": "ข้อความหรือพื้นที่ว่าง", "d": 1},
        {"p": "/settings", "x": 1, "y": 1, "l": "ไม่ใช่หน้าหลัก"},
    ])
    usage.flush()
    db = acc_session()
    try:
        hm = collect(db, date.today(), date.today(), with_work=False)["heat"]
        pg = [p for p in hm["pages"] if p["page"] == "/procurement/new"][0]
        assert pg["total"] == 3 and pg["top"][0] == ("ปุ่ม ถัดไป", 2)
        assert pg["rage"] == [("ปุ่ม ถัดไป", 1)] and pg["dead"][0][0] == "ข้อความหรือพื้นที่ว่าง"
        assert not any(p["page"] == "/settings" for p in hm["pages"])
    finally:
        db.close()


def test_ux_all_schools_lite(env):
    import app.usage as usage
    from app.accounts import acc_session, Tenant, UsageDay
    from app.services import ux_flag
    db = acc_session()
    try:
        t = Tenant(name="โรงเรียนทั่วไปยูเอ็กซ์", slug="plain-ux")
        db.add(t); db.commit(); tid = t.id
    finally:
        db.close()
    acc = {"uid": 94}
    usage.record_active(tid, acc, "/finance", 40, view=True, pilot=False)
    usage.record_events(tid, acc, [{"t": "fstart", "k": "/finance|/finance"}, {"t": "fabandon", "k": "/finance|/finance"},
                                   {"t": "nosearch", "k": "ชื่อนักเรียน"}, {"t": "invalid", "k": "/finance|/finance|x"}],
                        pilot=False)
    usage.flush()
    db = acc_session()
    try:
        r = db.query(UsageDay).filter_by(tenant_id=tid, uid=94).one()
        assert r.active_sec == 40 and r.pages in (None, "{}")
        assert "ชื่อนักเรียน" not in (r.events or "") and "invalid" not in (r.events or "")
    finally:
        db.close()
    c = _boss()
    assert ux_flag.on() is False
    assert c.post("/admin-console/ux/switch", data={"on": "1"}, follow_redirects=False).status_code == 303
    assert ux_flag.on() is True
    html = c.get("/admin-console/ux?days=7").text
    assert "ใช้งานยากตรงไหน" in html and "โรงเรียนทั่วไปยูเอ็กซ์" in html and "กำลังเก็บทุกโรงเรียน" in html
    c.post("/admin-console/ux/switch", data={"on": "0"})
    assert ux_flag.on() is False
