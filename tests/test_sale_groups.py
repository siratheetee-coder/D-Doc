from app.services import sale_groups, sale_doc


def test_group_doc_multi_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(sale_groups, "get_data_dir", lambda: tmp_path)
    items = [{"desc": f"ครบทุกงาน โรงเรียน {i}", "qty": "1 ปี", "amount": 3190} for i in range(4)]
    gid = sale_groups.save({"name": "มูลนิธิทดสอบ", "address": "กทม"}, items)
    g = sale_groups.load(gid)
    assert g["amount"] == 12760 and len(sale_doc._rows(g)) == 4
    seller = {"name": "ผู้ขาย", "signer": "ผู้ขาย"}
    from docx import Document
    d = Document(sale_doc.render_receipt(g, seller, "RC-X", None))
    text = "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)
    assert "โรงเรียน 3" in text and "12,760.00" in text
    assert sale_doc.render_receipt_pdf(g, seller, "RC-X", None)


def test_bundle_price_default_nonzero():
    from app.routers.superadmin import _bundle_price
    assert _bundle_price(1) > 0 and _bundle_price(5) > _bundle_price(1)
