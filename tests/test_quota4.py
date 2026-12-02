"""โควตาบัญชีเจ้าหน้าที่ 4 (ครบ 4 ฝ่าย) + ปรับโรงเรียนเดิมครั้งเดียว + ช่องแก้รายโรงเรียนในคอนโซล"""
from tests.test_subsidy import env  # noqa: F401  (fixture)
from tests.test_research_pilot import _boss


def test_default_and_console_edit(env):
    from app.accounts import acc_session, Tenant, tenant_max_users
    db = acc_session()
    try:
        t = Tenant(name="ทดสอบโควตา", slug="q4-test")
        db.add(t); db.commit(); tid = t.id
    finally:
        db.close()
    assert tenant_max_users(tid) == 4
    c = _boss()
    r = c.post(f"/admin-console/tenant/{tid}/max-users", data={"max_users": "6"}, follow_redirects=False)
    assert r.status_code == 303
    assert tenant_max_users(tid) == 6


def test_one_time_bump(env, tmp_path, monkeypatch):
    import app.accounts as ac
    from app.accounts import acc_session, Tenant
    db = acc_session()
    try:
        db.add_all([Tenant(name="a", slug="q4a", max_users=3), Tenant(name="b", slug="q4b", max_users=8),
                    Tenant(name="c", slug="q4c", max_users=1, plan="sandbox")])
        db.commit()
    finally:
        db.close()
    (ac.get_data_dir() / "quota4.done").unlink(missing_ok=True)
    monkeypatch.setattr(ac, "_engine", None)
    monkeypatch.setattr(ac, "_Session", None)
    db = acc_session()
    try:
        got = {t.slug: t.max_users for t in db.query(Tenant).filter(Tenant.slug.in_(["q4a", "q4b", "q4c"]))}
    finally:
        db.close()
    assert got == {"q4a": 4, "q4b": 8, "q4c": 1}
    assert (ac.get_data_dir() / "quota4.done").exists()
