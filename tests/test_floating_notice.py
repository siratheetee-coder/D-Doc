import io
from datetime import timedelta

from tests.test_maintenance_notice import env


def _admin(ac):
    from fastapi.testclient import TestClient
    from app.main import app
    with ac.acc_session() as db:
        db.add(ac.Account(username="notice-admin", display_name="ทีมงาน",
                          password_hash=ac.hash_password("Test!2569"), role="superadmin", active=True))
        db.commit()
    client = TestClient(app, raise_server_exceptions=False)
    client.post("/login", data={"username": "notice-admin", "password": "Test!2569"})
    return client


def _form(**kwargs):
    from app.services.notice_media import PROMO
    from app.thai_utils import thai_today
    day = thai_today()
    def be(d):
        return f"{d.day:02d}/{d.month:02d}/{d.year+543}"
    return {**PROMO, "start_day": be(day), "start_time": "00:00",
            "end_day": be(day + timedelta(days=2)), "end_time": "23:59", **kwargs}


def _png():
    from PIL import Image
    out = io.BytesIO()
    Image.new("RGB", (240, 120), "#2563eb").save(out, "PNG")
    return out.getvalue()


def test_preset_and_draft_with_image_do_not_publish_or_email(env, monkeypatch):
    user, ac = env
    admin = _admin(ac)
    from app.services.notice_media import PROMO
    page = admin.get("/admin-console/notice")
    assert page.status_code == 200 and PROMO["title"] in page.text and PROMO["items"] in page.text
    assert "built-in method" not in page.text
    assert 'name="image"' in page.text and 'data-notice-preview' in page.text
    called = []
    monkeypatch.setattr("app.services.notice_mail.send_in_background", lambda *a: called.append(a))
    result = admin.post("/admin-console/notice", data=_form(publish="0", send_mail="1"),
                        files={"image": ("picture.png", _png(), "image/png")}, follow_redirects=False)
    assert result.status_code == 303
    assert not called and ac.active_notice() is None
    with ac.acc_session() as db:
        n = db.query(ac.MaintenanceNotice).one()
        assert not n.active and n.display_mode == "floating" and n.image_url.endswith(".webp")
        image = user.get(n.image_url)
        assert image.status_code == 200 and image.headers["content-type"].startswith("image/webp")
        assert image.headers["x-content-type-options"] == "nosniff"


def test_published_floating_notice_uses_uploaded_image_and_safe_cta(env):
    user, ac = env
    admin = _admin(ac)
    result = admin.post("/admin-console/notice", data=_form(),
                        files={"image": ("picture.png", _png(), "image/png")}, follow_redirects=False)
    assert result.status_code == 303
    n = ac.active_notice()
    assert n["display_mode"] == "floating" and n["cta_href"] == "/support?setup=new#setup-service"
    assert n["expires_ms"] > 0
    for path in ("/", "/assets", "/finance/accounts"):
        html = user.get(path).text
        assert "data-floating-notice" in html and n["image_url"] in html
        assert 'href="/support?setup=' in html and 'id="maintCard"' not in html
    with ac.acc_session() as db:
        db.query(ac.MaintenanceNotice).one().display_mode = "inline"
        db.commit()
    html = user.get("/").text
    assert 'id="maintCard"' in html and n["image_url"] in html and 'href="/support?setup=new#setup-service"' in html


def test_invalid_upload_and_external_link_are_rejected(env):
    _, ac = env
    admin = _admin(ac)
    result = admin.post("/admin-console/notice", data=_form(),
                        files={"image": ("fake.png", b"not an image", "image/png")}, follow_redirects=False)
    assert result.status_code == 303 and "err=" in result.headers["location"]
    result = admin.post("/admin-console/notice", data=_form(cta_href="//evil.example"), follow_redirects=False)
    assert result.status_code == 303 and "err=" in result.headers["location"]
    with ac.acc_session() as db:
        assert db.query(ac.MaintenanceNotice).count() == 0


def test_only_console_admin_can_upload_and_media_name_cannot_traverse(env):
    user, ac = env
    result = user.post("/admin-console/notice", data=_form(), follow_redirects=False)
    assert result.status_code in (302, 303, 403)
    assert user.get("/notice-media/not-a-media-file.webp").status_code == 404


def test_ready_to_use_preset_can_save_its_image_as_a_draft(env):
    _, ac = env
    admin = _admin(ac)
    result = admin.post("/admin-console/notice", data=_form(publish="0", preset_image="setup-gift"), follow_redirects=False)
    assert result.status_code == 303
    with ac.acc_session() as db:
        n = db.query(ac.MaintenanceNotice).one()
        assert n.image_url == "/static/images/announcements/setup-gift.webp" and not n.active
