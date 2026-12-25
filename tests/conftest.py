# -*- coding: utf-8 -*-
"""ตั้งค่ากลางของชุดทดสอบ

ระบบจำกัดจำนวนครั้งล็อกอินผิดต่อ IP ไว้ 5 นาที และเก็บไว้ในฐานข้อมูลจริง
เทสต์หลายไฟล์ล็อกอินจาก IP เดียวกัน (testclient) พอมีไฟล์ไหนทดสอบรหัสผ่านผิด
ไฟล์ถัด ๆ ไปในช่วง 5 นาทีจะโดน 429 Too Many Requests แล้วตกไปทั้งแถว
เป็นสาเหตุที่ผลเทสต์ไม่นิ่ง เดี๋ยวผ่านเดี๋ยวไม่ผ่าน · ล้างตัวนับก่อนทุกเทสต์
"""
import os

import pytest

os.environ.setdefault("DDOC_JOBS", "0")   # ไม่เปิดตัวจับเวลางานอัตโนมัติระหว่างเทสต์


def _isolated_school():
    """ข้อมูลของชุดทดสอบ: โฟลเดอร์ชั่วคราว + โรงเรียนหมายเลข 1 ที่สร้างใหม่ทุกครั้ง

    เดิมเทสต์หลายไฟล์ใช้โฟลเดอร์ data/ ของเครื่องที่รัน เครื่องที่ไม่มีโรงเรียนหมายเลข 1
    (เช่นเครื่องของ GitHub) จึงได้ 403 ทั้งแถว และเทสต์อาจเขียนทับข้อมูลในเครื่องผู้พัฒนา
    ต้องทำก่อน import ส่วนอื่นของแอป เพราะหลายไฟล์ใช้ from app.database import get_data_dir
    """
    import atexit
    import shutil
    import tempfile
    from pathlib import Path

    import app.database as dbm
    tmp = Path(tempfile.mkdtemp(prefix="ddoc-test-"))
    atexit.register(shutil.rmtree, tmp, ignore_errors=True)
    dbm.get_data_dir = lambda: tmp

    import app.accounts as ac
    ac.bootstrap()          # ผู้ดูแลระบบ = uid 1 · ไอดีหลักของโรงเรียน = uid 2 (เหมือนเครื่องจริง)
    tid = ac.provision_tenant("โรงเรียนทดสอบ", "test-school", "tester", "Tesla8812x", must_change=False)
    assert tid == 1
    from app.models import School
    from app.tenancy import session_for
    db = session_for(tid)
    try:
        sc = db.query(School).first() or School()
        sc.name = "โรงเรียนทดสอบ"
        db.add(sc)
        db.commit()
    finally:
        db.close()


_isolated_school()


def _clear_login_throttle():
    try:
        import app.accounts as ac
        db = ac.acc_session()
        try:
            db.query(ac.LoginFail).delete()
            db.commit()
        finally:
            db.close()
    except Exception:
        pass        # ยังไม่มีฐานข้อมูลบัญชีก็ไม่ต้องทำอะไร


@pytest.fixture(autouse=True)
def _restore_login_hooks():
    """เทสต์หลายไฟล์แทนที่ฟังก์ชันล็อกอิน/สิทธิ์แบบถาวร (ไม่ผ่าน monkeypatch)
    คืนของเดิมหลังทุกเทสต์ ไม่งั้นผลของไฟล์หนึ่งขึ้นกับว่าไฟล์ไหนรันก่อน"""
    import app.main as m
    import app.routers.auth as auth
    saved = [(o, n, getattr(o, n)) for o, n in (
        (auth, "authenticate"), (m, "can_use_module"), (m, "get_account_access"), (m, "tenant_state"))]
    yield
    for o, n, v in saved:
        setattr(o, n, v)


@pytest.fixture(autouse=True)
def _no_form_guard(monkeypatch):
    """ด่านกันบอท (โทเคนเวลา + ช่องล่อ) ต้องเปิดหน้าก่อนส่งฟอร์ม · เทสต์ส่วนใหญ่ยิงฟอร์มตรง
    จึงปิดไว้ · เทสต์ของด่านเอง (test_form_guard.py) เปิดกลับเอง"""
    import app.services.form_guard as fg
    monkeypatch.setattr(fg, "ENABLED", False)


@pytest.fixture(autouse=True)
def _no_error_alert(monkeypatch):
    """เทสต์ที่ตั้งใจให้ขึ้น 500 ไม่ต้องเขียน error-log/ส่งอีเมล · test_error_alert.py เปิดกลับเอง"""
    monkeypatch.setenv("DDOC_ERROR_ALERT", "0")


@pytest.fixture(autouse=True)
def _no_login_throttle():
    _clear_login_throttle()
    yield
    _clear_login_throttle()


@pytest.fixture(autouse=True)
def _capture_dirs(monkeypatch, tmp_path_factory):
    """บางเทสต์เขียนหน้า HTML ไว้แคปภาพที่โฟลเดอร์จาก env *_CAPTURE
    ถ้าไม่ได้ตั้งไว้ (รันเทสต์ปกติ) ให้ชี้ไปโฟลเดอร์ชั่วคราว ไม่ให้ตกเพราะ KeyError"""
    import os
    names = ("ACADEMIC_HOME_CAPTURE", "FINANCE_DASH_CAPTURE", "DM_UI_CAPTURE", "SHARED_REPORT_CAPTURE",
             "LEDGER_CAPTURE", "LUNCH_FLOW_CAPTURE", "LUNCH_PICKER_CAPTURE", "PAY_DATE_CAPTURE",
             "CLAIM_CAPTURE", "PROJECT_DATES_CAPTURE", "QUICK_DATE_CAPTURE", "SCHOOL_EVENTS_CAPTURE")
    missing = [n for n in names if not os.environ.get(n)]
    if missing:
        d = tmp_path_factory.mktemp("capture")
        for n in missing:
            monkeypatch.setenv(n, str(d))
