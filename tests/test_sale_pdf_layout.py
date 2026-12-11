import fitz
from app.services import sale_doc as S


def test_receipt_pdf_table_below_header():
    lead = {"school_name": "โรงเรียนทดสอบ", "address": "1 ม.1", "contact_name": "นายทดสอบ",
            "phone": "0800000000", "amount": 11990, "packages": "ครบทุกงาน", "years": 5}
    seller = {"name": "ผู้ขาย", "address": "ที่อยู่", "tax_id": "1", "phone": "0", "signer": "ผู้ขาย"}
    for fn in (S.render_quotation_pdf, S.render_receipt_pdf):
        page = fitz.open(fn(lead, seller, "X-1", None))[0]
        head = page.search_for("Easy Ekkasan")[0]
        table = page.search_for("ลำดับ")[0]
        assert table.y0 > head.y1 + 50   # ตารางต้องอยู่ใต้หัวกระดาษ ไม่ซ้อนกัน
