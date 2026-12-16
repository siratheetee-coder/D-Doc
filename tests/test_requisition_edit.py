"""แก้รายการใบเบิก: ใบที่จ่ายแล้ว ปรับบัญชีวัสดุตามส่วนต่าง (แก้ตัวเลขรายการจ่ายเดิม + หมายเหตุ แก้จาก X)"""
from app.models import MaterialItem, MaterialTxn, Requisition, RequisitionItem
from app.services.material_card import ledger_rows
from tests.test_budget_request import _db
from tests.test_subsidy import env  # noqa: F401


def _bal(db, mid):
    db.expire_all()
    return ledger_rows(db.get(MaterialItem, mid))[1]


def test_edit_paid_requisition(env):
    c = env
    tid, db = _db()
    try:
        m = MaterialItem(name="กระดาษแก้ใบเบิก", unit="รีม"); n = MaterialItem(name="ปากกาแก้ใบเบิก", unit="ด้าม")
        db.add_all([m, n]); db.flush()
        db.add_all([MaterialTxn(material_id=m.id, kind="in", qty=12), MaterialTxn(material_id=n.id, kind="in", qty=4)])
        r = Requisition(req_no="99/2569", requester="ครูทดสอบ")
        r.items.append(RequisitionItem(material_id=m.id, name=m.name, unit="รีม", qty=10))
        db.add(r); db.commit()
        c.post(f"/requisitions/{r.id}/issue")
        assert _bal(db, m.id) == 2
        iid = r.items[0].id

        # 10 -> 5 คืนคลัง 5 แก้ตัวเลขในรายการเดิม
        c.post(f"/requisitions/{r.id}/items", data={"item_id": [str(iid)], "item_name": [m.name],
                                                     "item_qty": ["5"], "item_unit": ["รีม"], "item_mid": [str(m.id)]})
        assert _bal(db, m.id) == 7
        outs = db.query(MaterialTxn).filter_by(requisition_id=r.id, kind="out").all()
        assert len(outs) == 1 and outs[0].qty == 5 and outs[0].note == "แก้จาก 10"

        # เพิ่มเกินคงเหลือ (5 -> 13 ต้องการเพิ่ม 8 แต่เหลือ 7) ไม่บันทึกอะไร
        resp = c.post(f"/requisitions/{r.id}/items", data={"item_id": [str(iid)], "item_name": [m.name],
                                                            "item_qty": ["13"], "item_unit": ["รีม"], "item_mid": [str(m.id)]},
                      follow_redirects=False)
        assert "short=" in resp.headers["location"] and _bal(db, m.id) == 7

        # เพิ่มวัสดุใหม่ 3 ด้าม ตัดคลังเพิ่ม และกลับเป็น 10 หมายเหตุหาย
        c.post(f"/requisitions/{r.id}/items", data={"item_id": [str(iid), ""], "item_name": [m.name, n.name],
                                                     "item_qty": ["10", "3"], "item_unit": ["รีม", "ด้าม"],
                                                     "item_mid": [str(m.id), str(n.id)]})
        assert _bal(db, m.id) == 2 and _bal(db, n.id) == 1
        assert db.query(MaterialTxn).filter_by(requisition_id=r.id, material_id=m.id).one().note == ""

        # ลบแถวปากกา คืนคลังทั้งหมด
        c.post(f"/requisitions/{r.id}/items", data={"item_id": [str(iid)], "item_name": [m.name],
                                                     "item_qty": ["10"], "item_unit": ["รีม"], "item_mid": [str(m.id)]})
        assert _bal(db, n.id) == 4
    finally:
        db.close()
