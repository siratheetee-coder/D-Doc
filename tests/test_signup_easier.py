# -*- coding: utf-8 -*-
"""สมัคร/เข้าสู่ระบบให้ง่ายขึ้น: ไม่สนตัวพิมพ์ของอีเมล · เกณฑ์รหัสผ่านบอกครบ · กรอกผิดแล้วแก้ส่งใหม่ได้ทันที
รัน: .venv\\Scripts\\python.exe -m pytest tests/test_signup_easier.py
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.test_subsidy import env  # noqa: F401  (fixture)

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "pw-rules.js"
PW = "Tesla8812x"


@pytest.fixture()
def client(env, monkeypatch):
    import app.services.mailer as mailer
    import app.services.signup_guard as sg
    monkeypatch.setattr(sg, "email_problem", lambda email: None)
    monkeypatch.setattr(mailer, "send_verify_email", lambda to, link: True)
    monkeypatch.setattr(mailer, "send_order_notice", lambda *a, **k: True)
    from fastapi.testclient import TestClient
    from app.main import app
    return TestClient(app)


def _add(username, pw=PW, active=True):
    import app.accounts as ac
    db = ac.acc_session()
    try:
        a = ac.Account(tenant_id=1, username=username, password_hash=ac.hash_password(pw),
                       role="user", verified=True, active=active)
        db.add(a)
        db.commit()
        return a.id
    finally:
        db.close()


def _signup(c, email="somchai@school.ac.th", pw=PW, school="โรงเรียนทดสอบสมัคร"):
    return c.post("/register", data={"email": email, "password": pw, "school_name": school,
                                     "accept_policy": "1", "heard_from": "LINE"})


# ---------- ชื่อผู้ใช้ไม่สนตัวพิมพ์ ----------
def test_login_ignores_username_case_but_not_password_case(client):
    uid = _add("somchai@school.ac.th")
    r = client.post("/login", data={"username": " Somchai@School.ac.th ", "password": PW}, follow_redirects=False)
    assert r.status_code == 303
    from app.accounts import authenticate
    assert authenticate("SOMCHAI@SCHOOL.AC.TH", PW)["uid"] == uid
    assert authenticate("somchai@school.ac.th", PW.lower()) is None


def test_old_mixed_case_account_still_works(client):
    from app.accounts import authenticate, create_reset_token
    uid = _add("Kru.Dang@school.ac.th")
    assert authenticate("Kru.Dang@school.ac.th", PW)["uid"] == uid
    assert authenticate("kru.dang@school.ac.th", PW)["uid"] == uid
    assert create_reset_token("KRU.DANG@school.ac.th")


def test_accounts_differing_only_by_case_are_never_guessed(client):
    from app.accounts import authenticate
    a, b = _add("Finance"), _add("finance")
    assert authenticate("Finance", PW)["uid"] == a
    assert authenticate("finance", PW)["uid"] == b
    assert authenticate("FINANCE", PW) is None


def test_suspended_account_stays_out(client):
    from app.accounts import authenticate
    _add("closed@school.ac.th", active=False)
    assert authenticate("Closed@school.ac.th", PW) is None


def test_cannot_create_name_differing_only_by_case(client):
    from app.accounts import add_tenant_user, register_account, username_available
    _add("Boss@school.ac.th")
    assert not username_available("boss@school.ac.th")
    assert "ถูกใช้แล้ว" in add_tenant_user(1, "BOSS@school.ac.th", PW)["error"]
    assert register_account("boss@school.ac.th", PW, "โรงเรียน ก").get("exists")


# ---------- หน้าสมัคร ----------
def test_bad_password_can_be_fixed_and_resent_at_once(client):
    r = _signup(client, pw="short1")
    assert r.status_code == 400 and "อย่างน้อย 8" in r.text
    r = _signup(client)
    assert r.status_code == 200 and "ถี่เกินไป" not in r.text
    # สมัครจริงแล้วส่งซ้ำ -> ยังจำกัดเหมือนเดิม
    assert _signup(client).status_code == 429


def test_password_may_contain_email_name(client):
    r = _signup(client, pw="Somchai2569")
    assert r.status_code == 200 and "error" not in (r.context or {})
    from app.accounts import account_by_email
    assert account_by_email("Somchai@school.ac.th")


def test_existing_email_shows_login_link(client):
    _add("somchai@school.ac.th")
    r = _signup(client, email="Somchai@school.ac.th")
    assert "มีบัญชีอยู่แล้ว" in r.text
    assert re.search(r'มีบัญชีอยู่แล้ว[^<]*<a href="/login', r.text)


def test_pages_show_the_rules(client):
    html = client.get("/register").text
    for word in ("ยาวอย่างน้อย 8 ตัว", "มีตัวอักษร", "มีตัวเลข", "/static/pw-rules.js", 'autocapitalize="none"'):
        assert word in html
    assert 'autocapitalize="none"' in client.get("/login").text
    _add("somchai@school.ac.th")
    from app.accounts import create_reset_token
    assert 'data-for="pw1"' in client.get("/reset?token=" + create_reset_token("somchai@school.ac.th")).text
    client.post("/login", data={"username": "somchai@school.ac.th", "password": PW})
    assert 'data-for="pw1"' in client.get("/account/password").text


# ---------- หน้าเว็บกับเซิร์ฟเวอร์ใช้เกณฑ์เดียวกัน ----------
def test_common_list_is_the_same_on_both_sides():
    from app.accounts import _PW_COMMON
    block = re.search(r"var COMMON = \[(.*?)\]", JS.read_text(encoding="utf-8"), re.S).group(1)
    assert set(re.findall(r"'([^']+)'", block)) == _PW_COMMON


def test_example_password_is_refused():
    from app.accounts import password_problem
    example = re.search(r"ตัวอย่าง: <b>(\w+)</b>",
                        (ROOT / "app/templates/_pw_rules.html").read_text(encoding="utf-8")).group(1)
    assert password_problem(example)


@pytest.mark.skipif(not shutil.which("node"), reason="ไม่มี node")
def test_browser_and_server_agree():
    from app.accounts import password_problem
    samples = ["", "short1", "Tesla8812x", "tesla8812", "Somchai2569", "ครูสมชาย2569", "ครูสมชายใจดี", "๑๒๓๔ครูสมชาย",
               "12345678", "teacher2569", "PASSWORD1", "Admin1234", "aaaaaaa1", "a1a1a1a1", " Tesla8812", "Tesla8812 ",
               "Tesla 8812", "!!!!8812", "Mango4827", "mango4828", "abcdefgh", "😀😀😀a1b2", "é8812345"]
    script = ("global.window={};global.document={readyState:'complete',querySelectorAll:()=>[]};"
              + JS.read_text(encoding="utf-8")
              + ";const s=" + json.dumps(samples)
              + ";console.log(JSON.stringify({ok:s.map(p=>!window.PwRules.problem(p)),"
                "rnd:Array.from({length:200},()=>window.PwRules.random())}))")
    out = json.loads(subprocess.run(["node", "-"], input=script, capture_output=True, text=True,
                                    encoding="utf-8", check=True).stdout)
    assert dict(zip(samples, out["ok"])) == {p: password_problem(p) is None for p in samples}
    assert not [p for p in out["rnd"] if password_problem(p)]
