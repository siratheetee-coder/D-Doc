# -*- coding: utf-8 -*-
"""50 ทวิ ที่โรงเรียนออกให้ผู้ขาย: เห็นเฉพาะคำสั่งซื้อของตัวเอง ยอดตั้งแต่ 10,000 และแนบไฟล์กลับได้"""
import io
from datetime import datetime

from PIL import Image

from tests.test_launch_smoke import client  # noqa: F401


def _add(tid, amount, **kw):
    from app.accounts import Lead, acc_session
    with acc_session() as a:
        l = Lead(kind="order", school_name="ทดสอบ", packages="ครบทุกงาน", amount=amount,
                 tenant_id=tid, created_at=datetime(2026, 12, 10), **kw)
        a.add(l); a.commit()
        return l.id


def test_wht_page_and_upload(client):  # noqa: F811
    mine = _add(1, 12000)
    small = _add(1, 3190)
    other = _add(99, 15000)
    r = client.get("/membership/wht")
    assert r.status_code == 200
    assert "11,880.00" in r.text and f"คำสั่งซื้อ #{mine}" in r.text
    assert f"คำสั่งซื้อ #{other}" not in r.text
    assert client.get(f"/membership/wht/{mine}/form.docx").status_code == 200
    assert client.get(f"/membership/wht/{small}/form.docx").status_code == 404
    assert client.get(f"/membership/wht/{other}/form.docx").status_code == 404
    buf = io.BytesIO(); Image.new("RGB", (60, 60), "white").save(buf, "PNG")
    r = client.post(f"/membership/wht/{mine}/upload", files={"file": ("a.png", buf.getvalue(), "image/png")})
    assert r.status_code == 200
    from app.accounts import get_lead
    assert get_lead(mine)["wht_file"].startswith("wht_")


def test_quote_wht_lines():
    from app.services.sale_doc import wht_lines
    assert wht_lines(9999, True) == []
    assert "120.00" in wht_lines(12000, False)[0] and "11,880.00" in wht_lines(12000, False)[0]
