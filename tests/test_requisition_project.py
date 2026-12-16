"""เบิกวัสดุ: เลือกโครงการแล้วดึงวัสดุที่ซื้อในโครงการ จำนวน = ที่ซื้อ แต่ไม่เกินคงเหลือ
และจัดรายการรับเข้าเองเข้าโครงการได้จากบัญชีวัสดุ"""
from app.models import MaterialItem, MaterialTxn, Project
from tests.test_budget_request import _db
from tests.test_subsidy import env  # noqa: F401


def test_project_items_and_assign(env):
    c = env
    tid, db = _db()
    try:
        pj = Project(name="โครงการทดสอบเบิก", active=True); db.add(pj)
        a = MaterialItem(name="ปากกาทดสอบ", unit="ด้าม"); b = MaterialItem(name="ยางลบทดสอบ", unit="ก้อน")
        z = MaterialItem(name="หมดคลังทดสอบ", unit="อัน")
        db.add_all([a, b, z]); db.flush()
        db.add_all([MaterialTxn(material_id=a.id, kind="in", qty=10, project_id=pj.id),
                    MaterialTxn(material_id=a.id, kind="out", qty=7),
                    MaterialTxn(material_id=z.id, kind="in", qty=2, project_id=pj.id),
                    MaterialTxn(material_id=z.id, kind="out", qty=2)])
        tb = MaterialTxn(material_id=b.id, kind="in", qty=5); db.add(tb); db.commit()

        d = c.get(f"/requisitions/project-items?pid={pj.id}").json()
        got = {i["name"]: i for i in d["items"]}
        assert got["ปากกาทดสอบ"]["qty"] == 3 and got["ปากกาทดสอบ"]["short"]
        assert "หมดคลังทดสอบ" not in got and "ยางลบทดสอบ" not in got

        c.post(f"/materials/txn/{tb.id}/project", data={"project_id": str(pj.id)})
        d = c.get(f"/requisitions/project-items?pid={pj.id}").json()
        assert {i["name"]: i["qty"] for i in d["items"]}["ยางลบทดสอบ"] == 5
        assert "โครงการทดสอบเบิก" in c.get("/requisitions/new").text
    finally:
        db.close()
