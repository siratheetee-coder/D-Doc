# -*- coding: utf-8 -*-
import io
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(monkeypatch, tmp_path):
    import app.main as m
    import app.routers.auth as auth
    from app import accounts
    monkeypatch.setattr(accounts, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(auth, "authenticate", lambda u, p: {
        "uid": 1, "username": "root", "role": "superadmin", "tenant_id": None,
        "display_name": "ผู้ดูแล", "must_change": False, "is_owner": True,
        "modules": "", "welcomed": True, "verified": True,
    })
    c = TestClient(m.app)
    c.post("/login", data={"username": "a", "password": "b"})
    return c


def _png():
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (1600, 200), "red").save(b, "PNG"); return b.getvalue()


def test_banner_add_reorder_toggle_delete(client):
    from app.services.home_banners import load
    assert client.get("/admin-console/banners").status_code == 200
    for n in ("a", "b"):
        r = client.post("/admin-console/banners", data={"action": "add", "href": "/finance", "alt": n},
                        files={"image": ("x.png", _png(), "image/png")}, follow_redirects=False)
        assert r.status_code == 303 and "msg=" in r.headers["location"]
    assert [b["alt"] for b in load()] == ["a", "b"]
    assert load()[0]["img"].startswith("/notice-media/")
    client.post("/admin-console/banners", data={"action": "down", "idx": 0})
    assert [b["alt"] for b in load()] == ["b", "a"]
    client.post("/admin-console/banners", data={"action": "toggle", "idx": 0})
    assert load()[0]["on"] is False
    r = client.post("/admin-console/banners", data={"action": "update", "idx": 1, "href": "https://evil.com"}, follow_redirects=False)
    assert "err=" in r.headers["location"]
    client.post("/admin-console/banners", data={"action": "delete", "idx": 0})
    assert [b["alt"] for b in load()] == ["a"]
