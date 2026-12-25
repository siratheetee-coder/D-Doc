# -*- coding: utf-8 -*-
"""
templating.py
-------------
ตัว Jinja2Templates กลางตัวเดียวที่ทุก router ใช้ร่วมกัน (พัสดุ/ธุรการ/การเงิน)
พร้อมลงทะเบียน global helper ให้เรียกในเทมเพลตได้ทุกหน้า

แยกออกมาเพื่อเลี่ยง circular import (router หลายตัว import templates ตัวเดียวกันได้)
"""
from pathlib import Path
from app.accounts import TRIAL_DAYS

from fastapi.templating import Jinja2Templates

from app.thai_utils import thai_date, thai_date_short, bahttext, be_date_input
from app.services.asset_utils import (
    accumulated_depreciation, net_book_value, annual_depreciation, material_balance,
    account_balance, account_balance_year, opening_for,
)
from app.services.nav import nav_alerts, nav_holidays, my_notices
from app.services.budget import project_budget, project_spent, project_remaining, project_money_summary
from app.modules import MODULE_KEYS, MODULE_LABELS, MODULE_PRICE_KEY, module_for_path
from app.seller_config import pricing_context
from app.services.form_guard import fields as _form_guard_fields
from app.services.ebudget import slot_choices as _eb_slot_choices, slot_of as _eb_slot_of


def _finance_carry_warn(fy):
    """เตือนในทุกหน้าการเงิน: ยอดยกมาปีงบนี้ไม่ตรงยอดสิ้นปีก่อน (ดู finance_openings.carry_status)"""
    try:
        from app.tenancy import current_school_id, session_for
        from app.services.finance_openings import carry_status
        sid = current_school_id.get()
        if sid is None or not fy:
            return []
        db = session_for(sid)
        try:
            return carry_status(db, int(fy))
        finally:
            db.close()
    except Exception:
        return []


def account_status(tenant_id=None):
    """สถานะแพ็กเกจของโรงเรียน (ส่ง tenant_id จาก request.session - เชื่อถือได้ตอนเรนเดอร์)
    ถ้าไม่ส่ง จะลองอ่านจาก contextvar (อาจว่างตอน render lazy) หรือคืน None"""
    try:
        from app.accounts import tenant_status
        if tenant_id is None:
            from app.tenancy import current_school_id
            tenant_id = current_school_id.get()
        return tenant_status(tenant_id)
    except Exception:
        return None

def my_modules(tenant_id=None) -> set:
    """งานที่โรงเรียนนี้ "ซื้อแล้ว" (ไม่ใช่งานที่เข้าได้ - งานที่ยังไม่ซื้ออาจเข้าได้ด้วยโควตาทดลอง)"""
    try:
        from app.accounts import tenant_modules
        if tenant_id is None:
            from app.tenancy import current_school_id
            tenant_id = current_school_id.get()
        return tenant_modules(tenant_id)
    except Exception:
        return set()


def can_use(tenant_id, module) -> bool:
    """เข้าใช้งานนี้ได้ไหม = ซื้อแล้ว หรือ โควตาทดลองยังเหลือ (ตรรกะเดียวกับ middleware)"""
    try:
        from app.accounts import can_use_module
        return can_use_module(tenant_id, module)
    except Exception:
        return True


def buy_url(module) -> str:
    """ลิงก์หน้าซื้อที่ติ๊กงานนี้ให้แล้ว (ใช้ชื่องานใน packages จึงพกผ่านหน้าสมัคร/ล็อกอินได้)"""
    from urllib.parse import urlencode
    return "/checkout?" + urlencode({"packages": MODULE_LABELS.get(module, "")})


def buy_offer(tenant_id) -> dict:
    """ราคาที่โรงเรียนนี้ต้องจ่ายจริงต่องาน (ตรงกับหน้าซื้อ)
    addon = เป็นสมาชิกอยู่ จ่ายเฉพาะวันที่เหลือถึง until, ไม่ใช่ addon = ราคาต่อปี"""
    from app.accounts import tenant_billing
    from app.modules import parse_modules
    from app.seller_config import price_addon
    px = pricing_context()["prices"]
    bill = tenant_billing(tenant_id) or {}
    owned, days = parse_modules(bill.get("modules") or ""), bill.get("days_left") or 0
    if bill.get("plan") == "member" and days > 0 and owned and owned != set(MODULE_KEYS):
        return {"addon": True, "until": thai_date_short(bill["expiry_date"]),
                "price": price_addon(set(MODULE_KEYS), days)["per"]}
    return {"addon": False, "until": "", "price": {k: px[MODULE_PRICE_KEY[k]] for k in MODULE_KEYS}}


_NAME_TITLES = ("เด็กชาย", "เด็กหญิง", "ด.ช.", "ด.ญ.", "นางสาว", "น.ส.", "นาย", "นาง")


def strip_title(name) -> str:
    """ตัดคำนำหน้าชื่อออก (เด็กชาย/เด็กหญิง/นาย/นางสาว/นาง/ด.ช./ด.ญ./น.ส.) - ใช้ย่อชื่อบนจอแคบ"""
    s = (name or "").strip()
    for t in _NAME_TITLES:
        if s.startswith(t):
            return s[len(t):].lstrip(". ").strip() or s
    return s


TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
templates.env.filters["notitle"] = strip_title

# โมดูลที่ "สร้างเสร็จแล้ว" ในระบบ (คนละเรื่องกับ "โรงเรียนนี้ซื้อหรือยัง" -> my_modules)
MODULES_LIVE = {"procurement": True, "admin": True, "finance": True, "lunch": True, "hr": True,
                "academic": True}

# global helper ใช้ได้ทุกเทมเพลต
templates.env.globals.update(
    trial_days=TRIAL_DAYS,
    form_guard=_form_guard_fields,
    finance_carry_warn=_finance_carry_warn,
    eb_slot_choices=_eb_slot_choices, eb_slot_of=_eb_slot_of,     # ช่อง e-Budget ของบัญชี/หมวด       # ฟอร์มสาธารณะ: โทเคนเวลา + ช่องล่อกันบอท
    thai_date=thai_date, thai_date_short=thai_date_short, bahttext=bahttext, be_date=be_date_input,
    nav_alerts=nav_alerts, nav_holidays=nav_holidays, my_notices=my_notices,
    maint_notice=lambda: __import__("app.accounts", fromlist=["x"]).active_notice(),
    doc_label=lambda kind, proc_type="ซื้อ": __import__(
        "app.services.render", fromlist=["x"]).doc_label(kind, proc_type),
    eb_label=lambda code: __import__("app.services.ebudget_cat",
                                     fromlist=["x"]).LABELS.get(code, code or "-"),
    accum_dep=accumulated_depreciation, nbv=net_book_value,
    annual_dep=annual_depreciation, mat_balance=material_balance,
    acct_balance=account_balance, acct_balance_year=account_balance_year,
    acct_opening=opening_for,
    proj_money=project_money_summary, proj_budget=project_budget, proj_spent=project_spent, proj_remaining=project_remaining,
    modules_live=MODULES_LIVE, account_status=account_status,
    my_modules=my_modules, can_use=can_use, buy_url=buy_url, buy_offer=buy_offer,
    module_labels=MODULE_LABELS, module_keys=MODULE_KEYS,
    module_price_key=MODULE_PRICE_KEY, module_for_path=module_for_path,
    # ตั้งชื่อ price_list ไม่ใช่ prices เพราะหลายหน้า (landing/checkout/guide) ส่ง key ชื่อ
    # "prices" (dict) เข้ามาเองผ่าน pricing_context() ซึ่งจะทับ global ตัวนี้จนเรียกใช้ไม่ได้
    price_list=lambda: pricing_context()["prices"],
)


def _thaidate(dt):
    from app.thai_utils import thai_date
    return thai_date(dt) if dt else ""


templates.env.filters["thaidate"] = _thaidate

from app.services.staff import context as case_staff_context
templates.env.globals["case_staff_context"] = case_staff_context
templates.env.globals["doc_preview_on"] = lambda: __import__("app.services.doc_preview", fromlist=["x"]).available()
from app.services.up_url import up_url  # noqa: E402
templates.env.globals["up_url"] = up_url


def denied_prefixes(session) -> list:
    """ต้นทาง URL ของงานที่บัญชีนี้เปิดไม่ได้ (ให้ base.html ซ่อน/ปิดลิงก์ไปงานนั้น)

    เจ้าของ: ครูกดลิงก์ในหน้าคู่มือ/ข้อมูลพื้นฐานแล้วเจอหน้า "ไม่มีสิทธิ์" ควรซ่อนไปเลย
    ไอดีหลักและ ผอ. เปิดได้ทุกงานที่โรงเรียนซื้อ จึงซ่อนเฉพาะงานที่โรงเรียนไม่ได้ใช้
    """
    from app.modules import MODULE_PREFIXES, parse_modules
    if not session or not session.get("tid") or session.get("role") == "superadmin":
        return []
    tid = session.get("tid")
    everything = session.get("owner") or session.get("director")
    mine = set(parse_modules(session.get("mods") or ""))
    out = []
    for key, pres in MODULE_PREFIXES.items():
        if not can_use(tid, key) or (not everything and key not in mine):
            out += [x for x in pres if not x.endswith(".")]
    return out


templates.env.globals["denied_prefixes"] = denied_prefixes


def _thai_digits_on() -> bool:
    """โรงเรียนที่ล็อกอินเลือกใช้เลขไทย (ใช้กับหน้าพิมพ์ HTML ไฟล์ Word แปลงใน serve_generated)"""
    try:
        from app.tenancy import current_school_id, session_for
        from app import models as m
        sid = current_school_id.get()
        if not sid:
            return False
        with session_for(sid) as s:
            sc = s.query(m.School).first()
            return bool(sc and getattr(sc, "thai_digits", False))
    except Exception:
        return False


templates.env.globals["thai_digits_on"] = _thai_digits_on

templates.env.globals["ux_on"] = lambda: __import__("app.services.ux_flag", fromlist=["x"]).on()

from app.services.setup_service import offer as setup_offer, alerts as setup_alerts
templates.env.globals.update(setup_offer=setup_offer, setup_alerts=setup_alerts)
