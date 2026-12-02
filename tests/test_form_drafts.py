"""ร่างฟอร์มบนเซิร์ฟเวอร์: บันทึก ทำต่อ รายการ ลบ และลบเองหลังส่งฟอร์มสำเร็จ"""
from tests.test_subsidy import env  # noqa: F401  (fixture)


def _save(c, **kw):
    body = {"page": "/procurement/new?case=normal", "title": "ซื้อกระดาษ", "d": {"subject": ["ซื้อกระดาษ"]}}
    body.update(kw)
    return c.post("/me/drafts/save", json=body).json()


def test_save_open_list_delete(env):
    c = env
    r = _save(c)
    assert r["ok"] and r["id"]
    g = c.get(f"/me/drafts/{r['id']}.json").json()
    assert g["d"]["subject"] == ["ซื้อกระดาษ"] and g["title"] == "ซื้อกระดาษ"
    # บันทึกซ้ำด้วย id เดิม = แก้ร่างเดิม ไม่สร้างใหม่
    r2 = _save(c, id=r["id"], d={"subject": ["ซื้อกระดาษ A4"], "item_name": ["a", None]})
    assert r2["id"] == r["id"]
    assert c.get(f"/me/drafts/{r['id']}.json").json()["d"]["item_name"] == ["a", None]
    items = c.get("/me/drafts/list", params={"page": "/procurement/new?case=normal"}).json()["items"]
    assert [x["id"] for x in items] == [r["id"]]
    page = c.get("/me/drafts")
    assert page.status_code == 200 and "ซื้อกระดาษ" in page.text and f"draft={r['id']}" in page.text
    c.post(f"/me/drafts/{r['id']}/delete", follow_redirects=False)
    assert c.get(f"/me/drafts/{r['id']}.json").status_code == 404


def test_rejects_offsite_page(env):
    r = env.post("/me/drafts/save", json={"page": "https://evil.example/x", "d": {"a": ["1"]}})
    assert r.status_code == 400


def test_other_user_cannot_read(env):
    r = _save(env)
    from fastapi.testclient import TestClient
    from app.main import app
    anon = TestClient(app, raise_server_exceptions=False)
    assert anon.get(f"/me/drafts/{r['id']}.json", follow_redirects=False).status_code in (302, 303, 401, 403, 404)


def test_deleted_after_successful_submit(env):
    c = env
    r = _save(c, page="/projects")
    res = c.post(f"/projects?_draft={r['id']}", data={"name": "โครงการทดสอบร่าง"}, follow_redirects=False)
    assert res.status_code == 303
    assert c.get(f"/me/drafts/{r['id']}.json").status_code == 404
