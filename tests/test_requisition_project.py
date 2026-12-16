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


def test_backfill_links_old_receipts(env):
    """ของเดิมที่ลงทะเบียนจากเรื่องจัดซื้อก่อนมีช่องโครงการ: เติมโครงการให้
    ทั้งเรื่องที่ผูกผ่านกิจกรรม และเรื่องที่พิมพ์ชื่อโครงการไว้"""
    from app.database import _backfill_material_project
    from app.models import Procurement, ProcurementItem, ProjectActivity
    tid, db = _db()
    try:
        pj = Project(name="โครงการย้อนหลังทดสอบ", active=True); db.add(pj); db.flush()
        act = ProjectActivity(project_id=pj.id, name="กิจกรรมทดสอบ"); db.add(act); db.flush()
        p1 = Procurement(fiscal_year=2569, proc_type="ซื้อ", subject="ซื้อทดสอบ 1", activity_id=act.id, inspect_memo_no="ตร 9/2569")
        p2 = Procurement(fiscal_year=2569, proc_type="ซื้อ", subject="ซื้อทดสอบ 2", project_name="โครงการย้อนหลังทดสอบ", memo_no="บท 5/2569")
        db.add_all([p1, p2]); db.flush()
        db.add_all([ProcurementItem(procurement_id=p1.id, name="สีย้อนหลังทดสอบ", quantity=3),
                    ProcurementItem(procurement_id=p2.id, name="พู่กันย้อนหลังทดสอบ", quantity=4)])
        m1 = MaterialItem(name="สีย้อนหลังทดสอบ"); m2 = MaterialItem(name="พู่กันย้อนหลังทดสอบ")
        m3 = MaterialItem(name="ของอื่นทดสอบ")
        db.add_all([m1, m2, m3]); db.flush()
        t1 = MaterialTxn(material_id=m1.id, kind="in", qty=3, ref="ตร 9/2569")
        t2 = MaterialTxn(material_id=m2.id, kind="in", qty=4, ref="บท 5/2569")
        t3 = MaterialTxn(material_id=m3.id, kind="in", qty=1, ref="ตร 9/2569")
        db.add_all([t1, t2, t3]); db.commit()
        _backfill_material_project(db.get_bind())
        db.expire_all()
        assert db.get(MaterialTxn, t1.id).project_id == pj.id
        assert db.get(MaterialTxn, t2.id).project_id == pj.id
        assert db.get(MaterialTxn, t3.id).project_id is None    # ชื่อไม่อยู่ในรายการของเรื่อง
    finally:
        db.close()
