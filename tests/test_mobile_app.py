# -*- coding: utf-8 -*-
"""ติดตั้งเป็นไอคอนบนมือถือ: manifest, ไอคอน, หน้าแรกตามบทบาท และหน้าไม่มีเน็ต"""
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import app
from app.routers import mobile_app

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"


def test_manifest_icons_exist_with_declared_size():
    c = TestClient(app)
    r = c.get("/manifest.webmanifest", follow_redirects=False)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/manifest+json")
    m = r.json()
    assert m["display"] == "standalone" and m["start_url"] == "/app"
    assert {i["purpose"] for i in m["icons"]} == {"any", "maskable"}
    for i in m["icons"]:
        got = c.get(i["src"])
        assert got.status_code == 200
        assert "%dx%d" % Image.open(io.BytesIO(got.content)).size == i["sizes"]


def test_service_worker_public_and_only_caches_offline_page():
    r = TestClient(app).get("/sw.js", follow_redirects=False)
    assert r.status_code == 200 and "javascript" in r.headers["content-type"]
    assert r.headers["cache-control"] == "no-cache"
    # ห้ามเก็บหน้าอื่นลงเครื่อง (ข้อมูลนักเรียน/บุคลากร)
    assert "cache.put" not in r.text and ".put(" not in r.text and "addAll" not in r.text
    assert r.text.count(".add(") == 1 and "/static/offline.html" in r.text
    page = (STATIC / "offline.html").read_text(encoding="utf-8")
    assert "ลองใหม่" in page
    assert "src=" not in page and "<link" not in page      # ต้องแสดงได้โดยไม่โหลดไฟล์อื่น


def test_app_start_asks_login_then_goes_home():
    c = TestClient(app)
    r = c.get("/app", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login?next=/app"
    r = c.post("/login", data={"username": "tester", "password": "Tesla8812x", "next": "/app"}, follow_redirects=False)
    assert r.headers["location"] == "/app"
    assert c.get("/app", follow_redirects=False).headers["location"] == "/"
    home = c.get("/").text
    assert 'rel="manifest"' in home and 'id="installAppBtn"' in home and "install-app.js" in home


@pytest.mark.parametrize("sess,dest", [
    ({"uid": 1, "role": "superadmin"}, "/admin-console"),
    ({"uid": 1, "director": True}, "/approvals"),
    ({"uid": 1, "director": True, "owner": True}, "/"),
    ({"uid": 1, "student_id": 3}, "/student"),
    ({"uid": 1, "person_id": 3}, "/"),
    ({"uid": 1, "director": True, "exp": 1}, "/login?next=/app"),
])
def test_app_start_by_role(sess, dest):
    class Req:
        session = sess
    assert mobile_app.app_start(Req()).headers["location"] == dest


@pytest.mark.parametrize("path", ["/", "/login", "/register", "/knowledge", "/guide"])
def test_public_pages_give_iphone_our_logo_and_short_name(path):
    """เพิ่มไปยังหน้าจอโฮมจากหน้าสาธารณะ ต้องได้โลโก้กับชื่อสั้น ไม่ใช่ตัวอักษร E กับชื่อหน้ายาว ๆ"""
    page = TestClient(app).get(path).text
    assert page.count('rel="apple-touch-icon"') == 1 and page.count('rel="manifest"') == 1
    assert 'name="apple-mobile-web-app-title" content="Ekkasan"' in page


def test_phone_sheets_do_not_use_vh():
    """บน iPhone 100vh สูงกว่าพื้นที่ที่เห็น หัวของแผ่นที่เลื่อนขึ้นจากด้านล่างจะหลุดพ้นจอ"""
    box = next(l for l in (STATIC / "tour.js").read_text(encoding="utf-8").splitlines() if "'.tc-box{width" in l)
    sheet = next(l for l in (STATIC / "install-app.css").read_text(encoding="utf-8").splitlines() if l.startswith(".ia-sheet{"))
    assert "vh" not in box and "vh" not in sheet
