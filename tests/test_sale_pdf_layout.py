import fitz
from app.services import sale_doc as S


def test_sale_pdf_table_not_over_header():
    """ตารางรายการเคยถูกวาดทับหัวกระดาษ (ตัวแปรจำนวนปีไปทับตำแหน่ง y) ดูจากสีพื้นหัวตาราง"""
    lead = {"school_name": "โรงเรียนทดสอบ", "address": "1 ม.1", "contact_name": "นายทดสอบ",
            "phone": "0800000000", "amount": 11990, "packages": "ครบทุกงาน", "years": 5}
    seller = {"name": "ผู้ขาย", "address": "ที่อยู่", "tax_id": "1", "phone": "0", "signer": "ผู้ขาย"}
    for fn in (S.render_quotation_pdf, S.render_receipt_pdf):
        pix = fitz.open(fn(lead, seller, "X-1", None))[0].get_pixmap(dpi=40)
        rows = [y for y in range(pix.height) if all(abs(a - b) <= 6 for a, b in zip(pix.pixel(pix.width // 2, y), S._HEADBG))]
        assert len(rows) >= 4 and sorted(rows)[len(rows) // 2] > pix.height * 0.25
