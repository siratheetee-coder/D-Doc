"""ทะเบียนคุมเงิน: วันเดียวกันรายการรับขึ้นก่อนจ่าย ถึงจะลงจ่ายไว้ก่อน"""
from datetime import datetime
from types import SimpleNamespace as T

from app.services.txn_order import txn_key


def test_receipt_before_payment_same_day_and_date_first():
    pay11 = T(id=1, kind="out", date=datetime(2026, 12, 11))
    pay9 = T(id=2, kind="out", date=datetime(2026, 12, 9))
    rec9 = T(id=3, kind="in", date=datetime(2026, 12, 9))
    pay9b = T(id=4, kind="out", date=datetime(2026, 12, 9))
    assert [t.id for t in sorted([pay11, pay9, rec9, pay9b], key=txn_key)] == [3, 2, 4, 1]


def test_undated_first_and_balance_never_dips():
    rows = sorted([T(id=1, kind="out", date=datetime(2026, 12, 9), amount=500),
                   T(id=2, kind="in", date=datetime(2026, 12, 9), amount=500)], key=txn_key)
    bal, low = 0, 0
    for t in rows:
        bal += t.amount if t.kind == "in" else -t.amount
        low = min(low, bal)
    assert low == 0 and bal == 0


def test_monthly_cashbook_new_page_each_month(tmp_path, monkeypatch):
    """สมุดเงินสดรายเดือน: เดือนใหม่ขึ้นหน้าใหม่ (มี page break ระหว่างเดือน)"""
    import app.services.ledger_book_doc as lb
    from docx import Document
    monkeypatch.setattr(lb, "get_data_dir", lambda: tmp_path)
    school = T(name="โรงเรียนทดสอบ", director_name="ผอ.", finance_officer_name="การเงิน", address="")
    row = dict(date="2 ต.ค. 69", desc="รับเงิน", ref="", amount=100.0, fund="เงินนอกงบประมาณ")
    pages = [("ประจำเดือน ตุลาคม 2569", {}, [row], []), ("ประจำเดือน พฤศจิกายน 2569", {}, [row], [])]
    doc = Document(lb.render_cash_book_monthly(school, 2570, "ทุกบัญชี", pages))
    xml = doc.element.xml
    assert xml.count('<w:pageBreakBefore') == 1          # เดือนที่ 2 ขึ้นหน้าใหม่ เดือนแรกไม่ต้อง
    assert "ประจำเดือน ตุลาคม 2569" in xml and "ประจำเดือน พฤศจิกายน 2569" in xml


def test_money_register_monthly_carries_balance_and_new_page(tmp_path, monkeypatch):
    """ทะเบียนคุมเงินรายเดือน: เดือนละหน้า ยอดยกมาเดือนถัดไป = ยอดยกไปเดือนก่อน"""
    import app.services.fin_registers as fr
    from docx import Document
    monkeypatch.setattr(fr, "get_data_dir", lambda: tmp_path, raising=False)
    import app.services.doc_page as dp
    if hasattr(dp, "get_data_dir"):
        monkeypatch.setattr(dp, "get_data_dir", lambda: tmp_path)
    school = T(name="โรงเรียนทดสอบ", director_name="ผอ. ทดสอบ", finance_officer_name="การเงิน", officer_name="",
               address="", director_title="")
    acc = T(id=1, name="เงินอุดหนุน", fund_type="เงินนอกงบประมาณ", deposit_type="bank", items=[], place="")
    tx = [T(id=1, kind="in", amount=1000, date=datetime(2026, 10, 9), ref="", note="รับ", category="", remark="", place="", item_id=None),
          T(id=2, kind="out", amount=300, date=datetime(2026, 11, 3), ref="", note="จ่าย", category="", remark="", place="", item_id=None)]
    monkeypatch.setattr("app.services.money_place.opening_by_place", lambda a, fy: {"bank": 500.0, "cash": 0.0, "agency": 0.0})
    monkeypatch.setattr("app.services.money_place.account_place", lambda a: "bank")
    monkeypatch.setattr("app.services.money_place.txn_place", lambda x: "bank")
    path = fr.render_money_register_monthly(school, acc, tx, 500, 2570)
    doc = Document(path)
    xml = doc.element.xml
    assert "ประจำเดือน ตุลาคม 2569" in xml and "ประจำเดือน พฤศจิกายน 2569" in xml
    assert xml.count('w:type="nextPage"') + xml.count('<w:sectPr') >= 2      # เดือนที่ 2 อยู่ section ใหม่ (ขึ้นหน้าใหม่)
    assert "1,500.00" in xml and "ยอดยกมาจากเดือนก่อน" in xml                # 500 + 1,000 ยกไปพฤศจิกายน


def test_money_register_monthly_has_month_and_ytd_totals(tmp_path, monkeypatch):
    """ทะเบียนคุมรายเดือน: แถวรวมเดือนนี้ + รวมตั้งแต่ต้นปี (สะสมจาก ต.ค.)"""
    import app.services.fin_registers as fr
    from docx import Document
    monkeypatch.setattr(fr, "get_data_dir", lambda: tmp_path, raising=False)
    import app.services.doc_page as dp
    if hasattr(dp, "get_data_dir"):
        monkeypatch.setattr(dp, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr("app.services.money_place.opening_by_place", lambda a, fy: {"bank": 500.0, "cash": 0.0, "agency": 0.0})
    monkeypatch.setattr("app.services.money_place.account_place", lambda a: "bank")
    monkeypatch.setattr("app.services.money_place.txn_place", lambda x: "bank")
    school = T(name="ร.ร.", director_name="ผอ.", finance_officer_name="ก", officer_name="", address="", director_title="")
    acc = T(id=1, name="อาหารกลางวัน", fund_type="เงินนอกงบประมาณ", deposit_type="bank", items=[], place="")
    mk = lambda i, k, a, d: T(id=i, kind=k, amount=a, date=d, ref="", note="x", category="", remark="", place="", item_id=None)
    tx = [mk(1, "in", 1000, datetime(2026, 10, 9)), mk(2, "in", 700, datetime(2026, 11, 3)), mk(3, "out", 200, datetime(2026, 11, 5))]
    doc = Document(fr.render_money_register_monthly(school, acc, tx, 500, 2570))
    rows = [[c.text for c in r.cells] for t in doc.tables for r in t.rows]
    ytd = [r for r in rows if r[0] == "รวมตั้งแต่ต้นปี"]
    month = [r for r in rows if r[0] == "รวมเดือนนี้"]
    assert len(ytd) == 2 and len(month) == 2
    assert "700.00" in month[1] and "1,700.00" in ytd[1] and "200.00" in ytd[1]   # พ.ย.: เดือนนี้ 700, สะสม 1,700
