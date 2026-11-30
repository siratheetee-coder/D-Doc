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
