# -*- coding: utf-8 -*-
"""หน้าโหลดของระบบ: มีในหน้าหลัก ๆ และปิดเองได้เมื่อเป็นการดาวน์โหลดไฟล์"""
import pytest
from fastapi.responses import Response
from fastapi.testclient import TestClient

from app.main import _mark_download, app


@pytest.fixture
def c():
    c = TestClient(app)
    c.post("/login", data={"username": "tester", "password": "Tesla8812x"})
    return c


def test_loader_on_main_pages(c):
    assert "/static/loader.js" in TestClient(app).get("/login").text
    for path in ("/", "/procurement", "/procurement/new"):
        page = c.get(path).text
        assert page.count("/static/loader.js") == 1, path
        # ตัวสำรองต้องมาก่อนไฟล์จริง ไม่งั้นปุ่ม AI พังเมื่อ loader.js โหลดไม่ได้
        assert page.index("window.EkLoader=") < page.index("/static/loader.js")


def test_only_downloads_are_marked(c):
    r = _mark_download(Response(b"x", headers={"Content-Disposition": "attachment; filename=a.docx"}))
    assert "ek_dl=" in r.headers["set-cookie"]
    assert "set-cookie" not in _mark_download(Response(b"x", headers={"Content-Disposition": "inline"})).headers
    assert "ek_dl=" not in c.get("/").headers.get("set-cookie", "")


def test_ai_reading_waits_with_loader(c):
    assert "EkLoader.wait(fetch(url" in c.get("/procurement/new?case=normal").text
