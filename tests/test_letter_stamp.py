"""ตรารับ + เกษียณ ประทับลงไฟล์หนังสือรับ (ไฟล์ต้นฉบับไม่ถูกแก้)"""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as N

import fitz

from app.services.letter_stamp import stamp_letter


def _letter(**kw):
    base = dict(recv_no=12, recv_date=datetime(2026, 11, 27, 9, 30), subject="ทดสอบ",
                route_note="เรียน ผอ. เพื่อโปรดทราบ", route_by="ธุรการ ทดสอบ", route_sig="", route_at=None,
                director_order="ทราบ แจ้งครูทุกคน", director_name="ผอ. ทดสอบ", director_sig="", director_at=None)
    base.update(kw)
    return N(**base)


def _pdf(tmp_path, fill=False):
    doc = fitz.open()
    pg = doc.new_page()
    pg.insert_text((72, 80), "Letter body")
    if fill:
        for y in range(100, 820, 14):
            pg.insert_text((72, y), "line")
    p = tmp_path / "a.pdf"
    doc.save(str(p))
    return p


def _text(data):
    return "".join(pg.get_text() for pg in fitz.open(stream=data, filetype="pdf"))


def test_stamp_on_first_page(tmp_path):
    src = _pdf(tmp_path)
    before = src.read_bytes()
    out = fitz.open(stream=stamp_letter(src, _letter(), "โรงเรียนทดสอบ"), filetype="pdf")
    assert len(out) == 1
    t = out[0].get_text()
    assert "เลขรับ 12" in t and "ครูทุกคน" in t  # วรรณยุกต์บางตัวถอดเป็น PUA
    assert src.read_bytes() == before


def test_full_page_adds_endorse_sheet(tmp_path):
    out = fitz.open(stream=stamp_letter(_pdf(tmp_path, fill=True), _letter()), filetype="pdf")
    assert len(out) == 2 and "เกษียณ" in out[1].get_text()


def test_image_letter_becomes_pdf(tmp_path):
    pix = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 200, 280), 0)
    pix.clear_with(255)
    p = tmp_path / "a.png"
    pix.save(str(p))
    assert "ครูทุกคน" in _text(stamp_letter(p, _letter(route_note="")))
