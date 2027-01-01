# -*- coding: utf-8 -*-
"""อีเมลประกาศ: รูปติดไปทุกประเภท · คำอวยพรไม่มีกล่องวันเวลา · ส่งทดสอบไม่ถึงโรงเรียน"""
import io
from datetime import datetime

import pytest

from app.accounts import MaintenanceNotice, NOTICE_KINDS


@pytest.fixture()
def smtp(monkeypatch, tmp_path):
    import smtplib
    import app.accounts as ac
    from app.seller_config import SELLER
    monkeypatch.setattr(ac, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(ac, "_engine", None)
    monkeypatch.setattr(ac, "_Session", None)
    for k, v in dict(smtp_host="h", smtp_user="u@x.co", smtp_pass="p").items():
        monkeypatch.setitem(SELLER, k, v)
    out = []

    class Fake:
        def __init__(self, *a, **k): pass
        def starttls(self, **k): pass
        def login(self, *a): pass
        def quit(self): pass
        def send_message(self, m): out.append(m)
    monkeypatch.setattr(smtplib, "SMTP", Fake)
    return out


def _notice(kind, image=""):
    d = datetime(2027, 1, 1, 8)
    return MaintenanceNotice(kind=kind, title="สวัสดีปีใหม่ 2570", start_at=d, end_at=d.replace(day=2),
                             items="- ขอให้มีความสุข\n- ขอบคุณครับ", note="", image_url=image)


def _picture():
    from PIL import Image
    from app.services.notice_media import save_image
    buf = io.BytesIO()
    Image.new("RGBA", (400, 300), (255, 0, 0, 120)).save(buf, "PNG")
    return save_image(buf.getvalue())


@pytest.mark.parametrize("kind", list(NOTICE_KINDS))
def test_every_kind_embeds_picture(smtp, kind):
    from app.services.notice_mail import send_maintenance_mail
    n = _notice(kind, _picture())
    assert send_maintenance_mail(n, [{"email": "a@x.co", "school": "ก"}, {"email": "b@x.co", "school": "ข"}]) == (2, 0)
    for m in smtp:
        html = m.get_body(("html",)).get_content()
        pic = [p for p in m.walk() if p.get_content_type() == "image/jpeg"]
        assert 'src="cid:notice"' in html and len(pic) == 1
        assert pic[0]["Content-ID"] == "<notice>" and pic[0].get_content_disposition() == "inline"
        assert pic[0].get_content()[:2] == b"\xff\xd8"
    assert [m["To"] for m in smtp] == ["a@x.co", "b@x.co"]


def test_no_or_missing_picture_still_sends(smtp):
    from app.services.notice_mail import send_maintenance_mail
    for url in ("", "/notice-media/" + "0" * 32 + ".webp", "/static/../../etc/passwd"):
        assert send_maintenance_mail(_notice("info", url), [{"email": "a@x.co"}]) == (1, 0)
    assert all("cid:" not in m.get_body(("html",)).get_content() for m in smtp)


def test_greeting_has_no_date_box():
    from app.services.notice_mail import build_html
    html = build_html(_notice("greet"), "ก")
    assert "2570</h2>" in html and "1 มกราคม" not in html and "<li" not in html and "ขอให้มีความสุข" in html
    assert "1 มกราคม" in build_html(_notice("info"), "ก")


def test_test_mail_goes_to_admin_only(smtp, monkeypatch):
    from urllib.parse import unquote
    import app.accounts as ac
    from app.routers.superadmin import notice_test_email
    import app.services.notifications as nt
    monkeypatch.setattr(nt, "notification_email", lambda: "me@x.co")
    db = ac.acc_session()
    n = _notice("greet")
    n.active = False
    db.add(n)
    db.commit()
    nid = n.id
    assert "ส่งทดสอบไปที่" in unquote(notice_test_email(nid).headers["location"])
    assert [m["To"] for m in smtp] == ["me@x.co"]
    db.expire_all()
    assert db.get(MaintenanceNotice, nid).emailed_at is None
    db.close()
