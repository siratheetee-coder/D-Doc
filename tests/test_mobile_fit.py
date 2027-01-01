"""กันช่องกรอกถูกบีบบนมือถือ"""
import re
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"


def test_textbook_columns_can_collapse_on_phones():
    """คอลัมน์ที่เขียนใน style="" ชนะ @media ทำให้ฟอร์มกรรมการเหลือกว้าง 0 บนมือถือ ต้องกำหนดผ่านคลาสเท่านั้น"""
    html = (APP / "templates" / "textbook_purchase.html").read_text(encoding="utf-8")
    assert not re.search(r'class="tbx-cols[^"]*"\s+style="[^"]*grid-template-columns', html)
    collapsed = re.search(r"([^{}]*)\{grid-template-columns:minmax\(0,1fr\)\}", html).group(1)
    for cls in re.findall(r'class="tbx-cols (w\d+)"', html):
        assert f".tbx-cols.{cls}" in collapsed


def test_every_page_loads_the_phone_width_rules():
    assert "/static/mobile-fit.css" in (APP / "templates" / "base.html").read_text(encoding="utf-8")
