"""
main.py
-------
จุดเริ่มต้นของโปรแกรม (ระบบคลาวด์หลายโรงเรียน)
- bootstrap ฐานข้อมูลกลาง (บัญชีผู้ใช้/โรงเรียน) + ย้ายข้อมูลเดิมเป็นโรงเรียนแรก
- middleware: บังคับล็อกอิน + เลือกฐานข้อมูลของโรงเรียน + ตรวจวันหมดอายุ/ระงับ

รันตอนพัฒนา:  uvicorn app.main:app --reload
รันบนคลาวด์:  uvicorn app.main:app --host 0.0.0.0 --port $PORT
"""
import os
import re
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse, PlainTextResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from urllib.parse import quote

from app.accounts import (bootstrap, get_secret_key, tenant_state, can_use_module,
                          tenant_status, get_account_access)
from app.modules import MODULE_LABELS, MODULE_PRICE_KEY, module_for_path
from app.seller_config import pricing_context
from app.tenancy import current_school_id, current_module
from app.templating import templates

from app.routers import (pages, admin, finance, lunch, auth, superadmin, account, textbooks,
                         sales, hr, academic, users, general, project_report, budget_request, savings)

# อายุการล็อกอิน (วินาที) · ค่าจริงต่อคนเก็บใน session["ttl"] ตอนล็อกอิน
SESSION_TTL_DEFAULT = 60 * 60 * 12          # ไม่ติ๊ก "จดจำฉันไว้" = 12 ชั่วโมง (เท่าเดิม)
SESSION_TTL_REMEMBER = 60 * 60 * 24 * 30    # ติ๊กแล้ว = 30 วัน

# ปิดหน้าเอกสาร API (/docs /redoc /openapi.json) ผู้ใช้โรงเรียนไม่ต้องเห็นโครงสร้างระบบ
app = FastAPI(title="Easy Ekkasan : ระบบจัดการเอกสารและพัสดุโรงเรียน", docs_url=None, redoc_url=None, openapi_url=None)

# เตรียมฐานข้อมูลกลาง + superadmin + ย้ายข้อมูลเดิม (ถ้ามี)
bootstrap()

# สร้างแม่แบบเอกสารพัสดุใหม่ทุกครั้งที่ start (ไม่ track git -> ต้องตรงกับโค้ดเสมอ)
# บังคับ rebuild (force) กันเคส mtime หลอก (แม่แบบเก่าค้าง เช่น วันที่ลอยล้นหน้า)
from app.services.build_templates import ensure_templates
ensure_templates(force=True)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# จำกัดขนาด body ของคำขอ (กัน DoS หน่วยความจำจากอัปโหลดไฟล์ใหญ่)
_MAX_REQUEST_BYTES = 30 * 1024 * 1024   # 30MB

# กัน decompression bomb: จำกัดจำนวนพิกเซลรูปที่ PIL ยอมเปิด (~64 ล้านพิกเซล)
try:
    from PIL import Image as _PILImage
    _PILImage.MAX_IMAGE_PIXELS = 64_000_000
except Exception:
    pass

# เส้นทางที่เข้าได้โดยไม่ต้องล็อกอิน
PUBLIC_PATHS = {"/login", "/login/2fa", "/logout", "/healthz", "/favicon.ico", "/landing", "/privacy",
                "/guide", "/robots.txt", "/sitemap.xml",
                "/quote", "/checkout", "/checkout/promptpay.png", "/sale-thanks",
                "/trial", "/register", "/register/resend", "/verify",
                "/forgot", "/reset", "/sandbox/start", "/email/stop",
                "/manifest.webmanifest", "/sw.js", "/app"}   # ไอคอนบนมือถือ (/app พาไป login เองถ้ายังไม่เข้าระบบ)

# ออกจากระบบตัวอย่างอัตโนมัติเมื่อไปหน้าสมัคร/ซื้อ/ล็อกอิน (ไม่ให้คำสั่งซื้อไปผูกกับโรงเรียนสมมติ)
_LEAVE_SANDBOX = {"/register", "/checkout", "/trial", "/login", "/quote", "/verify"}

# บัญชี ผอ./รองผอ. (director ที่ไม่ใช่ไอดีหลัก) = อ่านได้ทุกงาน แก้ไขไม่ได้
# ยกเว้นการกระทำที่เป็นหน้าที่ ผอ. โดยตรง: อนุมัติเอกสาร + งานนิเทศภายใน + เปลี่ยนรหัสตัวเอง
_DIRECTOR_WRITE_ALLOW = [
    re.compile(r"^/usage/ping$"),                           # นับเวลาใช้งานจริง (โรงเรียนนำร่องวิจัย)
    re.compile(r"^/academic/lesson-plans/\d+/approve$"),   # อนุมัติแผนการสอน
    re.compile(r"^/hr/leave-requests/\d+/approve$"),        # อนุมัติใบลา
    re.compile(r"^/hr/travel-requests/\d+/approve$"),       # อนุมัติไปราชการ
    re.compile(r"^/admin/incoming/\d+/endorse$"),            # สั่งการหนังสือรับ + เวียน
    re.compile(r"^/approvals/doc/\d+/decide$"),
    re.compile(r"^/approvals/docs/decide-many$"),             # อนุมัติหลายเรื่องพร้อมกัน              # อนุมัติเรื่องพัสดุ/การเงิน (services/approval.py)
    re.compile(r"^/admin/incoming/\d+/remind$"),             # เตือนผู้ที่ยังไม่รับทราบ
    re.compile(r"^/admin/incoming/\d+/tasks/\d+/review$"),   # ตรวจผลการดำเนินงาน
    re.compile(r"^/me/letters/\d+/report$"),                 # รายงานงานที่มอบหมายถึงตัวเอง
    re.compile(r"^/me/letters/\d+/ack$"),                    # รับทราบหนังสือเวียนถึงตัวเอง
    re.compile(r"^/me/email$"),
    re.compile(r"^/me/tour$"),                                 # ทัวร์สอนใช้งาน (เก็บความคืบหน้า)
    re.compile(r"^/account/signature(?:/delete)?$"),          # ลายเซ็นของตัวเอง (ไว้แปะตอนอนุมัติ)                               # ใส่อีเมลรับหนังสือเวียนของตัวเอง
    re.compile(r"^/(?:hr|academic)/classroom-visit/(save|\d+/delete)$"), # นิเทศ: เยี่ยมชั้นเรียน
    re.compile(r"^/(?:hr|academic)/supervision-form/(save|\d+/delete)$"),# นิเทศ: นิเทศการสอน
    re.compile(r"^/support(?:/chat/(?:send|read))?$"),        # ติดต่อเจ้าหน้าที่
    re.compile(r"^/ai/ask$"),                                  # ถาม AI
]


def _director_write_ok(path: str) -> bool:
    return path.startswith("/setup-service/") or any(rx.match(path) for rx in _DIRECTOR_WRITE_ALLOW)


def _mark_download(resp):
    """บอก loader.js ว่าไฟล์มาแล้ว (ดาวน์โหลดไม่เปลี่ยนหน้า หน้าโหลดจึงไม่รู้เองว่าเสร็จ) ค่าเป็นแค่เวลา ไม่ใช่ข้อมูลผู้ใช้"""
    if resp.headers.get("content-disposition", "").lower().startswith("attachment"):
        resp.set_cookie("ek_dl", str(time.time_ns()), max_age=120, samesite="lax")
    return resp


@app.middleware("http")
async def tenant_auth(request: Request, call_next):
    """บังคับล็อกอิน + ตั้งฐานข้อมูลของโรงเรียนที่ล็อกอิน + ตรวจหมดอายุ/ระงับ"""
    if request.method == "POST" and b"allow_dup=1" in request.scope.get("query_string", b""):
        from app.services.doc_number import ALLOW_DUP
        ALLOW_DUP.set(True)
    # ตัดพารามิเตอร์ query ที่ค่าว่าง (เช่น ?cid= จาก dropdown ที่เลือกตัวเลือกว่าง)
    # กัน error 422 ของพารามิเตอร์ชนิด int | None ที่ไม่รับสตริงว่าง -> ให้ถือว่า "ไม่ส่งค่า"
    qs = request.scope.get("query_string", b"")
    if qs:
        from urllib.parse import parse_qsl, urlencode
        pairs = parse_qsl(qs.decode("utf-8"), keep_blank_values=True)
        kept = [(k, v) for k, v in pairs if v != ""]
        if len(kept) != len(pairs):
            request.scope["query_string"] = urlencode(kept).encode("utf-8")

    # กันอัปโหลดใหญ่เกิน (DoS หน่วยความจำ): ปฏิเสธตั้งแต่ก่อนอ่าน body
    if request.method in ("POST", "PUT", "PATCH"):
        try:
            clen = int(request.headers.get("content-length") or 0)
        except ValueError:
            clen = 0
        if clen > _MAX_REQUEST_BYTES:
            return PlainTextResponse("ไฟล์ใหญ่เกินไป (จำกัด 30MB)", status_code=413)

    # กัน CSRF: ปฏิเสธ POST/แก้ไข ที่มาจากโดเมนอื่น (เทียบ Origin กับ Host) + คุกกี้ SameSite=Lax อีกชั้น
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        origin = request.headers.get("origin")
        if origin:
            oh = urlparse(origin).netloc
            if oh and oh != request.headers.get("host"):
                return PlainTextResponse("ปฏิเสธคำขอข้ามโดเมน (CSRF)", status_code=403)

    path = request.url.path
    if request.session.get("sandbox") and (path in _LEAVE_SANDBOX or path.startswith("/pay/")):
        request.session.clear()
    # /pay/<token> = ลิงก์ชำระเงินสาธารณะ (ลูกค้าไม่ต้องล็อกอิน) token เซ็นลายเซ็นกันปลอม
    # /knowledge = คลังความรู้ (บทความสาธารณะ ให้ Google เก็บได้)
    if (path.startswith("/static") or path.startswith("/pay/") or path in PUBLIC_PATHS
            or path == "/knowledge" or path.startswith("/knowledge/")):
        return await call_next(request)

    sess = request.session
    if not sess.get("uid"):
        # ผู้เยี่ยมชม (ยังไม่ล็อกอิน): หน้าแรก "/" แสดงหน้า landing ตรง ๆ (ไม่ redirect ให้ Google เก็บหน้าแรกได้)
        # ส่วนลิงก์งานภายในอื่น ๆ -> หน้า login (เพื่อกลับมาหน้าที่ต้องการหลังล็อกอิน)
        if path == "/" and request.method == "GET":
            from app.routers.auth import landing_page
            qp = request.query_params
            return landing_page(request, ref=qp.get("ref", ""), utm_source=qp.get("utm_source", ""))
        return RedirectResponse("/login", status_code=303)

    # อายุการล็อกอิน: นับจาก "ครั้งสุดท้ายที่ใช้งาน" (ไม่ติ๊กจดจำ = 12 ชม. · ติ๊ก = 30 วัน)
    # session เก่าที่ยังไม่มี exp ปล่อยผ่าน แล้วเริ่มนับด้วยค่าเริ่มต้นจากรอบนี้
    now = int(time.time())
    exp = sess.get("exp")
    if exp and now > int(exp):
        request.session.clear()
        nxt = f"?next={quote(path, safe='/')}" if path != "/" else ""
        return RedirectResponse(f"/login{'?ok=expired' if not nxt else nxt + '&ok=expired'}",
                                status_code=303)
    ttl = int(sess.get("ttl") or SESSION_TTL_DEFAULT)
    if not exp or now + ttl - int(exp) > 60:      # เขียนทุก 60 วิพอ ไม่ต้องทุก request
        sess["exp"] = now + ttl

    # ระบบตัวอย่าง: ปิดการบันทึกส่วนบัญชีผู้ใช้/รหัสผ่าน/กู้คืน/แชท (ดู app/services/sandbox.py)
    if sess.get("sandbox"):
        from app.services.sandbox import blocked as _sbx_blocked
        if _sbx_blocked(path, request.method):
            return templates.TemplateResponse("sandbox_blocked.html", {"request": request}, status_code=403)

    # บังคับเปลี่ยนรหัสผ่านครั้งแรก (ก่อนใช้งานอื่นใด)
    if sess.get("must_change") and not path.startswith("/account"):
        return RedirectResponse("/account/password", status_code=303)

    # บัญชีนักเรียน: หน้าบัญชีตัวเองใช้ได้แค่เปลี่ยนรหัสผ่าน
    if sess.get("student_id") and path.startswith("/account") and path != "/account/password":
        return RedirectResponse("/student", status_code=303)

    # หน้าบัญชีตัวเอง (เปลี่ยนรหัสผ่าน) ใช้ได้ทุกบทบาท ไม่ต้องผูกฐานข้อมูลโรงเรียน
    if path.startswith("/account"):
        return await call_next(request)

    # ผู้ดูแลระบบ (ผู้ขาย): ใช้เฉพาะหน้าคอนโซล ไม่มีฐานข้อมูลโรงเรียน
    if sess.get("role") == "superadmin":
        if not path.startswith("/admin-console") and not (request.method in ('GET','HEAD') and path.startswith('/notice-media/')):
            return RedirectResponse("/admin-console", status_code=303)
        token = current_school_id.set(None)
        try:
            return _mark_download(await call_next(request))
        finally:
            current_school_id.reset(token)

    # ผู้ใช้โรงเรียน (ไม่ใช่ superadmin) เข้าคอนโซลผู้ดูแลระบบไม่ได้
    # แสดงหน้าอธิบาย + ปุ่มออกจากระบบเพื่อเข้าด้วยบัญชีผู้ดูแล (เช่น กดลิงก์อนุมัติในอีเมลตอนล็อกอินเป็นบัญชีโรงเรียน)
    if path.startswith("/admin-console"):
        return templates.TemplateResponse("console_denied.html", {"request": request}, status_code=403)

    # อ่านสิทธิ์บัญชีสด ๆ จาก DB ทุก request (กัน session ค้าง: เปิด/ปิดสิทธิ์งาน หรือปิดบัญชี มีผลทันที)
    # หน้า /account (เปลี่ยนรหัส) ผ่านไปแล้วด้านบน จึงไม่ต้องกันบัญชีที่ถูกปิดออกจากหน้านั้น
    acc = get_account_access(sess.get("uid"))
    if not acc or not acc["active"]:
        was_sandbox = sess.get("sandbox")
        request.session.clear()
        if was_sandbox:                            # ระบบตัวอย่างครบ 24 ชม. ถูกลบไปแล้ว
            return RedirectResponse("/landing?sandbox=ended#try", status_code=303)
        return RedirectResponse("/login", status_code=303)
    # ใครกำลังใช้งานอยู่ -> โชว์ในคอนโซล (เขียน DB นาทีละครั้งต่อคน ไม่ใช่ทุกคลิก)
    # เปิดหน้าจริง = GET ที่ขอ HTML · แชท/ค้นหาสด/ดาวน์โหลดเบื้องหลังไม่ใช่ "หน้าที่กำลังทำงาน"
    is_page = (request.method == "GET" and "text/html" in (request.headers.get("accept") or "")
               and not path.startswith(("/support/chat", "/ai/")))
    # จดว่าใครออนไลน์ + หน้าที่เปิด หลังรู้ผลแล้ว (ด้านล่าง) จดหน้าเฉพาะที่เปิดได้จริง
    # ไม่งั้นบอทที่สแกนหาไฟล์ลับ (/.env /wp-login.php) จะไปโผล่ในคอนโซลเหมือนผู้ใช้กำลังเปิดหน้านั้น
    # sync ลง session ให้เทมเพลต (sidebar/hub) แสดงตรงกับสิทธิ์จริงโดยไม่ต้อง re-login
    if sess.get("owner") != acc["is_owner"]:
        sess["owner"] = acc["is_owner"]
    if sess.get("director") != acc.get("is_director", False):
        sess["director"] = acc.get("is_director", False)
    if sess.get("mods") != acc["modules"]:
        sess["mods"] = acc["modules"]
    if sess.get("welcomed") != acc["welcomed"]:
        sess["welcomed"] = acc["welcomed"]   # อ่านสด กันการ์ดต้อนรับเด้งซ้ำถ้า session ค้าง
    if sess.get("person_id") != acc.get("person_id"):
        sess["person_id"] = acc.get("person_id")   # บัญชีครู: ผูกกับ Person ในโรงเรียน (สิทธิ์ row-level)

    # ผู้ใช้โรงเรียน: ตรวจสถานะโรงเรียนก่อน
    tid = sess.get("tid")
    st = tenant_state(tid)
    if st and bool(sess.get("pilot")) != st.get("pilot", False):
        sess["pilot"] = st.get("pilot", False)   # โรงเรียนนำร่องวิจัย: หน้าเว็บโหลดสคริปต์นับเวลาใช้งานจริง
    if sess.get("sandbox") and (not st or st["expired"]):
        request.session.clear()                    # ระบบตัวอย่างครบ 24 ชม. ถูกลบไปแล้ว
        return RedirectResponse("/landing?sandbox=ended#try", status_code=303)
    if not st or not st["active"] or st["expired"]:
        reason = ("บัญชีถูกระงับการใช้งาน" if (st and not st["active"])
                  else "บัญชีหมดอายุการใช้งาน" if st else "ไม่พบข้อมูลโรงเรียน")
        return templates.TemplateResponse("account_blocked.html", {
            "request": request, "reason": reason,
            "school": st["name"] if st else "", "expiry": st["expiry_date"] if st else None,
        }, status_code=403)

    # บัญชีนักเรียน: ปิดทุกหน้าไว้ก่อน เปิดเฉพาะหน้าของนักเรียน (ดูข้อมูลตัวเองอย่างเดียว)
    # ข้อมูลที่แสดงดึงจาก student_id ในบัญชีเท่านั้น ไม่รับรหัสนักเรียนจาก URL
    if acc.get("student_id") or sess.get("student_id"):
        from app.services.student_portal import path_ok as _stu_ok
        from app.accounts import student_portal_allowed as _stu_allowed
        if sess.get("student_id") != acc.get("student_id"):
            sess["student_id"] = acc.get("student_id")
        if not acc.get("student_id") or not _stu_allowed(tid):
            request.session.clear()
            return RedirectResponse("/login?ok=student_off", status_code=303)
        if not _stu_ok(path, request.method):
            return RedirectResponse("/student", status_code=303)
        token = current_school_id.set(tid)
        try:
            return await call_next(request)
        finally:
            current_school_id.reset(token)

    # สิทธิ์รายงาน: เข้าได้ถ้า "ซื้อแล้ว" หรือ "โควตาทดลองยังเหลือ"
    # กั้นที่นี่จุดเดียวจึงครอบทุกเส้นทางของงานนั้นอัตโนมัติ (รวมเส้นทางที่เพิ่มในอนาคต)
    mod = module_for_path(path)
    if mod and not can_use_module(tid, mod):
        st = tenant_status(tid)
        return templates.TemplateResponse("module_locked.html", {
            "request": request, "module": mod, "module_label": MODULE_LABELS.get(mod, ""),
            "price": pricing_context()["prices"].get(MODULE_PRICE_KEY[mod]), "st": st,
        }, status_code=403)

    # ผอ./รองผอ. (ไม่ใช่ไอดีหลัก): เข้าดูได้ทุกงาน (อ่านอย่างเดียว) จึงข้ามการกันสิทธิ์รายบัญชี
    is_director_view = bool(acc.get("is_director")) and not acc["is_owner"]

    # สิทธิ์รายบัญชี: ไอดีหลัก (owner) เห็นทุกงาน · ไอดีย่อยเข้าได้เฉพาะงานที่ได้รับสิทธิ์
    # (โรงเรียน "ซื้อแล้ว" แต่บัญชีนี้อาจไม่ได้รับสิทธิ์งานนั้น -> กันที่นี่จุดเดียว ครอบทุก route)
    if mod and not acc["is_owner"] and not is_director_view:
        from app.modules import parse_modules
        if mod not in parse_modules(acc["modules"]):
            return templates.TemplateResponse("module_denied.html", {
                "request": request, "module_label": MODULE_LABELS.get(mod, ""),
            }, status_code=403)

    # หน้าส่วนกลาง (ผู้ขาย เลขหนังสือ โครงการ นักเรียน ตั้งค่า สำรองข้อมูล ฯลฯ) ไม่อยู่ในงานไหน
    # ด่านงานข้างบนจึงไม่ครอบ เดิมไอดีครูเปิดได้หมด (เจ้าของเจอ) กันที่นี่จุดเดียวทั้ง GET และ POST
    if not sess.get("role") == "superadmin":
        from app.services.access import denied as _shared_denied
        _why = _shared_denied(path, acc)
        if _why:
            return templates.TemplateResponse("module_denied.html", {
                "request": request, "module_label": "", "reason": _why,
            }, status_code=403)

    # ผอ. = อ่านอย่างเดียว: ปฏิเสธการแก้ไข (POST/PUT/PATCH/DELETE) ยกเว้นงานอนุมัติ/นิเทศ
    if is_director_view and request.method in ("POST", "PUT", "PATCH", "DELETE") \
            and not _director_write_ok(path):
        return templates.TemplateResponse("director_readonly.html", {
            "request": request, "school": st["name"] if st else "",
        }, status_code=403)

    token = current_school_id.set(tid)
    mtoken = current_module.set(mod)     # ให้ตอนออกเอกสารรู้ว่าอยู่งานไหน (หักโควตาเฉพาะงานที่ยังไม่ซื้อ)
    try:
        resp = _mark_download(await call_next(request))
        # ส่งฟอร์มที่ทำต่อจากร่างสำเร็จ (redirect) -> ลบร่างบนเซิร์ฟเวอร์ (?_draft=ID ที่ form-draft.js เติมให้)
        if request.method == "POST" and resp.status_code in (302, 303) and request.query_params.get("_draft"):
            try:
                from app.routers.drafts import drop_after_submit
                drop_after_submit(sess.get("uid"), request.query_params.get("_draft"))
            except Exception:
                pass
        try:
            from app.accounts import touch_last_seen
            touch_last_seen(sess.get("uid"), path, page=is_page and resp.status_code < 400)
        except Exception:
            pass
        # สรุปการใช้งานรายวัน (คอนโซลเจ้าของระบบ) - พักในหน่วยความจำ เขียนเป็นรอบ
        try:
            if not sess.get("sandbox") and path != "/usage/ping":   # ระบบตัวอย่างไม่นับ / ping เวลาไม่นับเป็นการเรียกหน้า
                from app.usage import record
                record(tid, acc, mod, request.method, resp.headers.get("content-type", ""),
                       path=path, pilot=bool(sess.get("pilot")))
        except Exception:
            pass
        return resp
    finally:
        current_module.reset(mtoken)
        current_school_id.reset(token)


# SessionMiddleware เพิ่มทีหลัง -> เป็นชั้นนอกสุด (request.session พร้อมใช้ใน tenant_auth)
# บนคลาวด์ที่เป็น HTTPS ตั้ง env DDOC_HTTPS=1 เพื่อบังคับคุกกี้ Secure
# อายุคุกกี้ = เพดานยาวสุด (30 วัน) ส่วนอายุจริงบังคับที่ session["exp"] ในมิดเดิลแวร์ด้านบน
# เพราะ SessionMiddleware ตั้ง max_age ได้ค่าเดียวทั้งระบบ แยกรายคน (จดจำฉันไว้) ไม่ได้
app.add_middleware(
    SessionMiddleware, secret_key=get_secret_key(),
    session_cookie="ddoc_session", same_site="lax",
    https_only=(os.environ.get("DDOC_HTTPS") == "1"),
    max_age=SESSION_TTL_REMEMBER,
)


@app.post("/usage/ping")
async def usage_ping(request: Request):
    """สคริปต์ active-time.js ส่งเวลาที่ใช้งานจริงมาทุก 1 นาที (เฉพาะโรงเรียนนำร่องวิจัย)
    รับแค่ path ของหน้า (ตัดเลขรหัสออก) กับจำนวนวินาที ไม่รับข้อมูลที่กรอก"""
    from fastapi.responses import Response as _R
    sess = request.session
    from app.services.ux_flag import on as _ux_on
    pilot = bool(sess.get("pilot"))
    if sess.get("sandbox") or sess.get("student_id") or not sess.get("tid") or not sess.get("uid") \
            or not (pilot or _ux_on()):
        return _R(status_code=204)
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        return _R(status_code=204)
    if isinstance(body, dict):
        from app.usage import record_active, record_events
        acc = {"uid": sess.get("uid"), "username": sess.get("username") or "",
               "display_name": sess.get("display_name") or ""}
        record_active(sess.get("tid"), acc, str(body.get("p") or "/"), body.get("s"),
                      view=bool(body.get("v")), pilot=pilot)
        if body.get("e"):
            record_events(sess.get("tid"), acc, body.get("e"), pilot=pilot)
        if body.get("c") and pilot:
            from app.usage import record_clicks
            record_clicks(sess.get("tid"), acc, body.get("c"))
    return _R(status_code=204)


@app.on_event("shutdown")
def _flush_usage_on_shutdown():
    """เขียนสรุปการใช้งานที่ยังค้างในหน่วยความจำก่อนปิดโปรเซส (กันข้อมูลรอบสุดท้ายหาย)"""
    try:
        from app.usage import flush
        flush()
    except Exception:
        pass


# ===================== หน้าแจ้งข้อผิดพลาดแบบอ่านรู้เรื่อง =====================
# ค่าเริ่มต้นของ FastAPI คือ {"detail":"Not Found"} ซึ่งผู้ใช้อ่านไม่เข้าใจ
# เปลี่ยนเป็นหน้าเว็บภาษาไทยเมื่อเป็นการเปิดหน้าจากเบราว์เซอร์ · ส่วน fetch/JS
# ยังได้ JSON เหมือนเดิม (ดูที่ Accept: เบราว์เซอร์ส่ง text/html มาด้วยเสมอ)
_ERR_TEXT = {
    400: ("ข้อมูลที่ส่งมาไม่ครบหรือไม่ถูกต้อง", "กลับไปตรวจข้อมูลที่กรอกอีกครั้ง แล้วลองใหม่"),
    403: ("ไม่มีสิทธิ์เข้าหน้านี้", "บัญชีของท่านยังไม่ได้รับสิทธิ์ในงานนี้ ติดต่อไอดีหลักของโรงเรียนให้เปิดสิทธิ์"),
    404: ("ไม่พบหน้าที่เรียก", "หน้านี้อาจถูกย้าย ลบไปแล้ว หรือพิมพ์ที่อยู่ผิด กลับหน้าแรกแล้วเข้าจากเมนูอีกครั้ง"),
    413: ("ไฟล์ใหญ่เกินกำหนด", "ย่อไฟล์ให้เล็กลงแล้วอัปโหลดอีกครั้ง"),
    429: ("ใช้งานถี่เกินไป", "พักสักครู่แล้วลองใหม่อีกครั้ง"),
    500: ("ระบบขัดข้องชั่วคราว", "ข้อมูลที่บันทึกไว้ยังอยู่ครบ ลองใหม่อีกครั้ง ถ้ายังไม่ได้โปรดแจ้งปัญหาให้ทีมงานตรวจสอบ"),
}


def _wants_html(request: Request) -> bool:
    return "text/html" in (request.headers.get("accept") or "")


def _error_page(request: Request, status: int, detail: str = ""):
    head, body = _ERR_TEXT.get(status, ("เกิดข้อผิดพลาด", "ลองใหม่อีกครั้ง หรือแจ้งปัญหาให้ทีมงานตรวจสอบ"))
    # ข้อความจาก HTTPException ของเราเองเป็นภาษาไทยอยู่แล้ว ใช้แทนคำอธิบายกลาง
    if detail and detail not in ("Not Found", "Forbidden", "Internal Server Error", "Method Not Allowed"):
        body = detail
    try:
        return templates.TemplateResponse("error.html", {
            "request": request, "head": head, "body": body, "code": status}, status_code=status)
    except Exception:       # เรนเดอร์ base.html ไม่ได้ (เช่น ยังไม่มี session) -> หน้าเปล่าแบบง่าย
        from fastapi.responses import HTMLResponse
        return HTMLResponse(
            f'<!doctype html><html lang="th"><meta charset="utf-8">'
            f'<title>{head}</title><body style="font-family:sans-serif; padding:40px; text-align:center;">'
            f'<h2>{head}</h2><p>{body}</p><p><a href="/">กลับหน้าแรก</a></p></body></html>',
            status_code=status)


@app.exception_handler(StarletteHTTPException)
def _http_error(request: Request, exc: StarletteHTTPException):
    if not _wants_html(request):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code,
                            headers=getattr(exc, "headers", None))
    if exc.status_code in (301, 302, 303, 307, 308):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return _error_page(request, exc.status_code, str(exc.detail or ""))


@app.exception_handler(Exception)
def _unhandled_error(request: Request, exc: Exception):
    print("[error]", request.method, request.url.path, repr(exc))
    from app.services.error_alert import report
    report(request, exc)            # อีเมลแจ้งเจ้าของระบบ (จำกัดความถี่) + บันทึก data/error-log.jsonl
    if not _wants_html(request):
        return JSONResponse({"detail": "Internal Server Error"}, status_code=500)
    return _error_page(request, 500)


@app.api_route("/healthz", methods=["GET", "HEAD"])
def healthz():
    from app.services.diskspace import disk_status
    return {"ok": True, "disk": disk_status()}


_BACKUP_LOCK_FD = None      # ถือ file lock ไว้ตลอดอายุโปรเซสที่ได้สิทธิ์สำรองข้อมูล


def _start_auto_backup():
    """ตัวจับเวลาสำรองข้อมูลอัตโนมัติทุกวัน (รันในโปรเซสแอป - เหมาะกับ Render)
    เปิดด้วย env DDOC_AUTO_BACKUP=1 ; อัปขึ้นคลาวด์ถ้าตั้งค่า BACKUP_S3_* ไว้"""
    if os.environ.get("DDOC_AUTO_BACKUP") != "1":
        return
    import time
    from app.database import get_data_dir
    from app.services.backup import run_backup

    # รันหลาย worker: ต้องให้ "โปรเซสเดียว" ทำสำรองข้อมูล ไม่งั้นจะสำรองซ้อนกัน N ชุด
    # ใช้ file lock ที่ถือไว้ตลอดอายุโปรเซส (ตัวที่จับล็อกไม่ได้ = ข้ามไป)
    global _BACKUP_LOCK_FD
    try:
        import fcntl
        _BACKUP_LOCK_FD = os.open(str(get_data_dir() / ".backup.lock"),
                                  os.O_CREAT | os.O_RDWR, 0o644)
        try:
            fcntl.flock(_BACKUP_LOCK_FD, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(_BACKUP_LOCK_FD)
            _BACKUP_LOCK_FD = None
            return          # worker อื่นถือล็อกอยู่แล้ว
    except ImportError:
        pass                # Windows (dev) ไม่มี fcntl - รันโปรเซสเดียวอยู่แล้ว

    # ความถี่สำรอง (นาที) - ฟรีทีเออร์ควรตั้งถี่ เช่น 15 เพราะเครื่องอาจถูกล้างได้ตลอด
    try:
        interval = max(5, int(os.environ.get("DDOC_BACKUP_INTERVAL_MIN", "1440")))
    except ValueError:
        interval = 1440

    def loop():
        time.sleep(30)            # รอระบบพร้อมก่อน แล้วสำรองครั้งแรก
        while True:
            try:
                run_backup()
            except Exception as e:
                print("[auto-backup] ผิดพลาด:", e)
            try:
                from app.services.diskspace import check_and_alert
                check_and_alert()          # เตือนทางอีเมลถ้าดิสก์ใกล้เต็ม (วันละครั้ง)
            except Exception as e:
                print("[diskspace] ผิดพลาด:", e)
            time.sleep(interval * 60)

    threading.Thread(target=loop, daemon=True).start()
    print(f"[Easy Ekkasan] เปิดสำรองข้อมูลอัตโนมัติ (ทุก {interval} นาที)")


_start_auto_backup()


def _start_jobs():
    """งานอัตโนมัติรายวัน (แทน cron แยกโปรเซส) + ตัวเฝ้า -wal ดู app/services/jobs.py"""
    try:
        from app.services import jobs
        jobs.start()
    except Exception as e:  # noqa: BLE001
        try:
            print("[jobs] start failed:", repr(e))
        except Exception:  # noqa: BLE001
            pass


_start_jobs()


def _prune_audit_log():
    """ตัดบันทึกการใช้งานที่เก่าเกินกำหนดทิ้ง (ทำตอนสตาร์ท - ไม่ต้องตั้ง cron เพิ่ม)
    PDPA: log เป็นข้อมูลส่วนบุคคลด้วย จึงไม่ควรเก็บไว้นานเกินจำเป็น"""
    try:
        from app.accounts import audit_prune
        n = audit_prune()
        if n:
            print(f"[audit] ลบบันทึกเก่าทิ้ง {n} รายการ")
    except Exception:
        pass


_prune_audit_log()


def _cleanup_sandboxes():
    """ลบระบบตัวอย่างที่ครบ 24 ชม. ตอนเปิดเซิร์ฟเวอร์ (ปกติล้างตอนมีคนกดลองใหม่อยู่แล้ว)"""
    try:
        from app.services.sandbox import cleanup
        n = cleanup()
        if n:
            print(f"[sandbox] ลบระบบตัวอย่างที่หมดเวลา {n} ชุด")
    except Exception as e:
        print("[sandbox] ล้างไม่สำเร็จ:", e)


_cleanup_sandboxes()


app.include_router(auth.router)
app.include_router(account.router)
from app.routers import users_students as _users_students
app.include_router(_users_students.router)  # ต้องมาก่อน /users/{uid}
app.include_router(users.router)
app.include_router(superadmin.router)
from app.routers import articles_admin
app.include_router(articles_admin.router)
from app.routers import support_chat
app.include_router(support_chat.router)
from app.routers import ai_help
app.include_router(ai_help.router)
from app.routers import plan_budget
app.include_router(plan_budget.router)
from app.routers import approval_flow
app.include_router(approval_flow.router)
from app.routers import link_preview
app.include_router(link_preview.router)
app.include_router(pages.router)
app.include_router(project_report.router)
app.include_router(budget_request.router)
app.include_router(admin.router)
from app.routers import letter_tracking
app.include_router(letter_tracking.router)
from app.services import staff  # Register case-signature snapshot lifecycle
from app.services import proc_paid  # noqa: F401,E402  สถานะเรื่องจัดซื้อตามการจ่ายบันทึกขอเบิก
app.include_router(finance.router)
app.include_router(lunch.router)
from app.routers import lunch_menu_library
app.include_router(lunch_menu_library.router)
from app.routers import lunch_recipe as _lunch_recipe
app.include_router(_lunch_recipe.router)
from app.routers import student_portal as _student_portal
app.include_router(_student_portal.router)
from app.routers import lunch_tsl
app.include_router(lunch_tsl.router)
app.include_router(hr.router)
from app.routers import academic_supervision
app.include_router(academic_supervision.router)
app.include_router(academic.router)
app.include_router(textbooks.router)
app.include_router(general.router)
app.include_router(savings.router)
app.include_router(sales.router)
from app.routers import knowledge
app.include_router(knowledge.router)
from app.routers import system_notices
app.include_router(system_notices.router)
from app.routers import setup_service
app.include_router(setup_service.router)
from app.routers import drafts as _drafts
app.include_router(_drafts.router)
from app.routers import tours as _tours
app.include_router(_tours.router)
from app.routers import vendor_wht as _vendor_wht
app.include_router(_vendor_wht.router)
from app.routers import mobile_app as _mobile_app  # noqa: E402
app.include_router(_mobile_app.router)


def _open_browser():
    webbrowser.open("http://127.0.0.1:8000")


def run():
    """ใช้ตอนรันในเครื่อง (double-click) - เปิดเซิร์ฟเวอร์ + เบราว์เซอร์"""
    import uvicorn
    threading.Timer(1.5, _open_browser).start()
    uvicorn.run(app, host="127.0.0.1", port=8000)


if __name__ == "__main__":
    run()
