"""หน้าคำขอไปราชการของครูต้องเปิดได้ทุกสถานะ (เคย 500 ตอนสถานะ personnel)"""
from types import SimpleNamespace
from datetime import date

import pytest

from app.templating import templates


@pytest.mark.parametrize("status", ["pending", "personnel", "approved", "rejected", "แปลก"])
def test_my_travel_renders_every_status(status):
    tr = SimpleNamespace(id=1, status=status, subject="อบรม", place="", start_date=date(2026, 12, 1),
                         end_date=date(2026, 12, 1), days=1, budget=0, comment="", attachment_name="",
                         doc_attachment_name="", personnel_comment="", purpose_type="", reimburse="no")
    t = templates.env.get_template("academic_my_travel.html")
    src = t.environment.loader.get_source(t.environment, "academic_my_travel.html")[0]
    i = src.index("{% set st =")
    line = src[i:src.index("%}", i) + 2]
    out = templates.env.from_string(line + "{{ st[0] }}").render(tr=tr)
    assert out.strip()
