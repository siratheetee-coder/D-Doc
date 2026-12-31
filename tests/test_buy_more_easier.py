# -*- coding: utf-8 -*-
"""ซื้องานเพิ่ม: ปุ่มบนการ์ดบอกราคาจริง ติ๊กงานที่กดมาให้ และเติมข้อมูลใบเสร็จครั้งก่อน
+ ปุ่มกลับไปที่เรื่องหลังนำเข้าทะเบียน และปุ่มบันทึกร่างที่ไม่ลอยทับปุ่มอื่น"""
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import accounts as ac, models as M
from app.main import app
from app.routers.sales import _join_address, _split_address
from app.tenancy import session_for

ROOT = Path(__file__).resolve().parents[1]
ADDR = _join_address("99/1", "5", "ในเมือง", "เมือง", "ขอนแก่น", "40000")


@pytest.fixture
def school():
    """โรงเรียนทดสอบเป็นสมาชิก 2 งาน เหลือ 180 วัน คืนค่าเดิมหลังจบ"""
    keep = ("plan", "modules", "expiry_date")
    with ac.acc_session() as db:
        t = db.get(ac.Tenant, 1)
        old = {k: getattr(t, k) for k in keep}
        t.plan, t.modules, t.expiry_date = "member", "procurement,finance", date.today() + timedelta(days=180)
        db.commit()
    c = TestClient(app)
    c.post("/login", data={"username": "tester", "password": "Tesla8812x"})
    yield c
    with ac.acc_session() as db:
        t = db.get(ac.Tenant, 1)
        for k, v in old.items():
            setattr(t, k, v)
        db.query(ac.Lead).filter(ac.Lead.tenant_id == 1).delete()
        db.commit()


def _order(**kw):
    ac.add_lead(**{**dict(kind="order", tenant_id=1, login_user="tester", school_name="โรงเรียนทดสอบ",
                          contact_name="ผู้ติดต่อเดิม", phone="0800000000", address=ADDR), **kw})


def test_card_price_and_link_match_checkout(school):
    from app.templating import buy_offer, buy_url
    offer = buy_offer(1)
    assert offer["addon"] and offer["until"]
    page = school.get("/")
    assert buy_url("admin") in page.text.replace("&amp;", "&")
    assert f'{offer["price"]["admin"]:,} บาท' in page.text
    co = school.get(buy_url("admin"))
    assert co.context["selected_mods"] == ["admin"]
    assert co.context["amount"] == offer["price"]["admin"]


def test_offer_is_yearly_price_when_not_member(school):
    from app.seller_config import pricing_context
    from app.templating import buy_offer
    with ac.acc_session() as db:
        db.get(ac.Tenant, 1).expiry_date = date.today() - timedelta(days=1)
        db.commit()
    offer = buy_offer(1)
    assert not offer["addon"] and offer["price"]["admin"] == pricing_context()["prices"]["p_admin"]


@pytest.mark.parametrize("parts", [
    ("99/1", "5", "ในเมือง", "เมือง", "ขอนแก่น", "40000"),
    ("12", "", "บางรัก", "บางรัก", "กรุงเทพมหานคร", "10500"),
])
def test_address_round_trip(parts):
    assert tuple(_split_address(_join_address(*parts)).values()) == parts


def test_unreadable_address_is_left_blank():
    assert _split_address("99 ถนนมิตรภาพ ขอนแก่น") == {}


def test_last_receipt_details_are_filled_in(school):
    assert not school.get("/checkout").context["saved_ok"]
    _order()
    ctx = school.get("/checkout").context
    assert ctx["saved_ok"] and ctx["form"]["contact_name"] == "ผู้ติดต่อเดิม" and ctx["form"]["addr_zip"] == "40000"


def test_old_free_text_address_still_asks(school):
    _order(address="ที่อยู่แบบเก่า")
    ctx = school.get("/checkout").context
    assert not ctx["saved_ok"] and ctx["form"]["contact_name"] == "ผู้ติดต่อเดิม"


def test_contact_not_shown_to_other_people(school):
    """เบอร์โทรผู้สั่งซื้อ: ไอดีย่อยเห็นเฉพาะที่ตัวเองสั่ง โรงเรียนอื่นไม่เห็นเลย"""
    _order()
    with ac.acc_session() as db:
        a = ac.Account(tenant_id=1, username="sub-buyer", password_hash="x", is_owner=False)
        db.add(a); db.commit(); uid = a.id
    try:
        assert ac.last_order_contact(1, uid) is None
        assert ac.last_order_contact(2, 2) is None
        _order(login_user="sub-buyer", contact_name="ครูผู้สั่ง")
        assert ac.last_order_contact(1, uid)["contact_name"] == "ครูผู้สั่ง"
    finally:
        with ac.acc_session() as db:
            db.query(ac.Account).filter_by(id=uid).delete(); db.commit()


def test_register_page_leads_back_to_the_purchase(school):
    with session_for(1) as s:
        p = M.Procurement(subject="ทดสอบกลับไปที่เรื่อง", proc_type="ซื้อ", memo_no="901/2570", fiscal_year=2570,
                          request_date=datetime.now())
        p.items = [M.ProcurementItem(name="กระดาษทดสอบกลับ", quantity=1, unit="รีม", unit_price=100)]
        s.add(p); s.commit(); pid = p.id
    url = f"/procurement/{pid}/to-register"
    back = f'href="/procurement/{pid}"'
    page = school.get(url).text
    assert "กลับไปที่เรื่อง" in page and back in page and 'type="submit"' in page.split(f'action="{url}"')[1].split("</form>")[0]
    done = school.post(url, data={"dest_0": "material"}).text
    form = done.split(f'action="{url}"')[1].split("</form>")[0]
    assert "นำเข้าแล้ว: วัสดุ 1 รายการ" in done and 'type="submit"' not in form and "กลับไปที่เรื่อง" in form


def test_scanned_items_replace_the_blank_row():
    src = (ROOT / "app/templates/procurement_form.html").read_text(encoding="utf-8")
    body = src.split("function _uploadItems")[1].split("function ocrItems")[0]
    assert body.index("_dropBlankItems()") < body.index("_addItemRow(")
    req = (ROOT / "app/templates/requisition_form.html").read_text(encoding="utf-8")
    body = req.split("function reqScan")[1].split("document.querySelectorAll")[0]
    assert body.index("emptyRows()") < body.index("addRow(it.name")


def test_draft_button_never_floats():
    """ปุ่มบันทึกร่างต้องอยู่ในแถบบันทึกหรือในเนื้อหน้า ห้ามลอยเอง (เคยบังปุ่มอื่น 2 รอบ)"""
    js = (ROOT / "app/static/form-draft.js").read_text(encoding="utf-8")
    css = (ROOT / "app/static/floating-save.css").read_text(encoding="utf-8")
    assert "position:fixed" not in js.replace(" ", "")
    rules = [r for r in css.split("}") if ".ddraft-pill" in r]
    assert rules and not any("position:" in r for r in rules)
