# -*- coding: utf-8 -*-
"""
superadmin.py - คอนโซลผู้ดูแลระบบ (ผู้ขาย)
จัดการโรงเรียน: สร้าง/ต่ออายุ/ระงับ/เพิ่มผู้ใช้/รีเซ็ตรหัสผ่าน
(เข้าถึงได้เฉพาะ role superadmin - บังคับโดย middleware ใน main.py)
"""
import re
from pathlib import Path
from urllib.parse import quote
from datetime import date

from fastapi import APIRouter, Request, Form, Depends, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse

from datetime import datetime, timedelta

from app.accounts import (acc_session, Tenant, Account, hash_password, provision_tenant, username_taken,
                          list_leads, set_lead_status, get_lead, issue_sale_doc,
                          renew_lead, delete_lead, delete_leads, lead_counts)
from app.database import get_data_dir
from app.seller_config import SELLER
from app.services.seller_signature import seller_profile, save_signature
from app.templating import templates


def _disk_status():
    """สถานะพื้นที่ดิสก์ (โชว์เตือนในคอนโซล) - พังไม่ได้ ต้องไม่ทำให้หน้าคอนโซลล่ม"""
    try:
        from app.services.diskspace import disk_status
        return disk_status()
    except Exception:
        return {"ok": False, "level": "unknown"}


_DOCX_MT = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def require_superadmin(request: Request):
    """ป้องกันชั้นที่สอง (นอกเหนือจาก middleware): ทุก route ในคอนโซลต้องเป็น superadmin เท่านั้น"""
    if request.session.get("role") != "superadmin":
        raise HTTPException(status_code=403, detail="เฉพาะผู้ดูแลระบบเท่านั้น")


# dependencies ระดับ router -> บังคับกับทุก endpoint ใต้ /admin-console โดยอัตโนมัติ
router = APIRouter(dependencies=[Depends(require_superadmin)])


@router.get('/admin-console/notifications', response_class=HTMLResponse)
def notification_settings(request: Request):
    from app.services.notifications import notification_email
    from app.services.mailer import smtp_configured
    return templates.TemplateResponse('notification_settings.html', {
        'request': request, 'email': notification_email(), 'smtp_ok': smtp_configured(),
        'message': request.session.pop('notification_message', '')})


@router.post('/admin-console/notifications')
def notification_save(request: Request, email: str = Form('')):
    from app.services.notifications import save_notification_email
    from app.services.mailer import smtp_configured
    try:
        save_notification_email(email)
    except ValueError as exc:
        return templates.TemplateResponse('notification_settings.html', {
            'request': request, 'email': email, 'smtp_ok': smtp_configured(), 'error': str(exc)}, status_code=400)
    request.session['notification_message'] = 'บันทึกแล้ว คำขอใหม่จะแจ้งไปยังอีเมลนี้'
    return RedirectResponse('/admin-console/notifications', status_code=303)


@router.get('/admin-console/signature', response_class=HTMLResponse)
def signature_page(request: Request):
    return templates.TemplateResponse('seller_signature.html', {
        'request': request, 'seller': seller_profile(SELLER),
        'message': request.session.pop('signature_message', '')})


@router.post('/admin-console/signature')
async def signature_save(request: Request, signer: str = Form(''), image: UploadFile = File(None), remove: bool = Form(False)):
    try:
        if not signer.strip() or len(signer) > 150:
            raise ValueError('กรุณาระบุชื่อผู้ลงนามไม่เกิน 150 ตัวอักษร')
        data = await image.read(5 * 1024 * 1024 + 1) if image and image.filename else None
        save_signature(signer, data, remove)
    except ValueError as exc:
        return templates.TemplateResponse('seller_signature.html', {
            'request': request, 'seller': seller_profile(SELLER), 'error': str(exc)}, status_code=400)
    request.session['signature_message'] = 'บันทึกแล้ว เอกสารที่ออกครั้งถัดไปจะใช้ลายเซ็นนี้อัตโนมัติ'
    return RedirectResponse('/admin-console/signature', status_code=303)


@router.get('/admin-console/signature/image')
def signature_image():
    path = seller_profile(SELLER).get('signature_path')
    if not path:
        raise HTTPException(404)
    return FileResponse(path, media_type='image/png', headers={'Cache-Control': 'no-store'})


def _slugify(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s or "school"


def _parse_date(s: str):
    s = (s or "").strip()
    try:
        return date.fromisoformat(s) if s else None
    except ValueError:
        return None


@router.get("/admin-console", response_class=HTMLResponse)
def console(request: Request, msg: str | None = None):
    db = acc_session()
    try:
        today = date.today()
        tenants = (db.query(Tenant).filter(Tenant.plan != "sandbox")    # ระบบตัวอย่างไม่ใช่โรงเรียนจริง
                   .order_by(Tenant.id.desc()).all())
        from sqlalchemy import func as _f
        from app.accounts import AiQuestion
        ai_month = {tid: (n, c) for tid, n, c in db.query(AiQuestion.tenant_id, _f.count(AiQuestion.id), _f.sum(AiQuestion.cost_thb))
                    .filter(AiQuestion.created_at >= datetime.combine(today.replace(day=1), datetime.min.time()))
                    .group_by(AiQuestion.tenant_id)}
        rows = []
        summ = {"total": 0, "active": 0, "trial": 0, "member": 0, "expired": 0, "expiring": 0,
                "pilot": sum(1 for t in tenants if getattr(t, "research_pilot", False))}
        for t in tenants:
            users = db.query(Account).filter_by(tenant_id=t.id).all()
            expired = bool(t.expiry_date and t.expiry_date < today)
            plan = t.plan or "member"
            days_left = (t.expiry_date - today).days if t.expiry_date else None
            docs_limit = t.docs_limit or 0
            docs_used = t.docs_used or 0
            rows.append({
                "t": t, "users": users, "expired": expired, "plan": plan,
                "idle": _retention_status(t),
                "n_2fa": sum(1 for u in users if getattr(u, "totp_enabled", False)),
                "days_left": days_left, "docs_used": docs_used, "docs_limit": docs_limit,
                "docs_left": max(0, docs_limit - docs_used),
                "unverified": sum(1 for u in users if not getattr(u, "verified", True)),
                "ai_n": ai_month.get(t.id, (0, 0))[0], "ai_thb": ai_month.get(t.id, (0, 0))[1] or 0,
                "group": " ".join(g for g, ok in (
                    ("member", plan != "trial"), ("trial", plan == "trial"),
                    ("expiring", (not expired) and days_left is not None and 0 <= days_left <= 30),
                    ("expired", expired), ("off", not t.active),
                    ("pilot", bool(getattr(t, "research_pilot", False)))) if ok),
            })
            summ["total"] += 1
            if t.active and not expired:
                summ["active"] += 1
            if plan == "trial":
                summ["trial"] += 1
            else:
                summ["member"] += 1
            if expired:
                summ["expired"] += 1
            elif days_left is not None and 0 <= days_left <= 30:
                summ["expiring"] += 1
        return templates.TemplateResponse("superadmin.html", {
            "request": request, "rows": rows, "today": today, "summ": summ,
            "msg": msg, "admin_name": request.session.get("name", "ผู้ดูแลระบบ"),
            "lead_counts": lead_counts(),
            "disk": _disk_status(),
            "online": _online_now(),
        })
    finally:
        db.close()


# ---------------- คำขอจากหน้าเว็บ (ขอใบเสนอราคา / สั่งซื้อ) ----------------
@router.get("/admin-console/leads", response_class=HTMLResponse)
def leads_page(request: Request, kind: str | None = None):
    k = kind if kind in ("quote", "order", "trial", "support", "review") else None
    msg = request.session.pop("lead_msg", None)   # ผลการอนุมัติ/ต่ออายุ/ลบ (แสดงครั้งเดียว)
    return templates.TemplateResponse("superadmin_leads.html", {
        "request": request, "leads": list_leads(k), "kind": k, "lead_msg": msg,
        "counts": lead_counts(),
        "admin_name": request.session.get("name", "ผู้ดูแลระบบ"),
    })


@router.post("/admin-console/leads/{lid}/delete")
def lead_delete(lid: int, request: Request, kind: str = Form("")):
    """ลบคำขอทิ้ง (ลบถาวร) - ใช้เคลียร์รายการที่ไม่ต้องเก็บแล้ว"""
    request.session["lead_msg"] = ({"ok": True, "text": f"ลบคำขอ #{lid} แล้ว"} if delete_lead(lid)
                                   else {"ok": False, "text": f"ไม่พบคำขอ #{lid}"})
    q = f"?kind={kind}" if kind in ("quote", "order", "trial", "support", "review") else ""
    return RedirectResponse(f"/admin-console/leads{q}", status_code=303)


@router.post("/admin-console/leads/delete-closed")
def leads_delete_closed(request: Request, kind: str = Form("")):
    """ล้างคำขอที่ปิดแล้วทั้งหมด (เฉพาะสถานะ 'ปิด' - ของที่ยังใหม่/ต่ออายุแล้วไม่ถูกลบ)"""
    n = delete_leads(status="ปิด")
    request.session["lead_msg"] = {"ok": True, "text": f"ลบคำขอที่ปิดแล้ว {n} รายการ"}
    q = f"?kind={kind}" if kind in ("quote", "order", "trial", "support", "review") else ""
    return RedirectResponse(f"/admin-console/leads{q}", status_code=303)


@router.post("/admin-console/leads/{lid}/approve")
def approve_lead(lid: int, request: Request, kind: str = Form("")):
    """(B) อนุมัติคำสั่งซื้อ -> ต่ออายุบัญชีเดิมของลูกค้า 1 ปี (อีเมลเดิม รหัสเดิม)"""
    res = renew_lead(lid)
    if res and res.get("error"):
        from urllib.parse import quote
        request.session["lead_msg"] = {"ok": False, "text": res["error"]}
    elif res:
        request.session["lead_msg"] = {"ok": True,
            "text": f"ต่ออายุบัญชี {res['username']} แล้ว ใช้งานได้ถึง {res['expiry']}"}
    q = f"?kind={kind}" if kind in ("quote", "order", "trial", "support", "review") else ""
    return RedirectResponse(f"/admin-console/leads{q}", status_code=303)


@router.post("/admin-console/leads/{lid}/status")
def lead_status(lid: int, status: str = Form(""), kind: str = Form("")):
    if status.strip():
        set_lead_status(lid, status.strip())
    q = f"?kind={kind}" if kind in ("quote", "order") else ""
    return RedirectResponse(f"/admin-console/leads{q}", status_code=303)


def _issue_doc(kind: str, lid: int, fmt: str = "docx"):
    """ออกใบเสนอราคา/ใบเสร็จจาก lead (Word หรือ PDF) -> คืน path (หรือ None ถ้าไม่พบ lead)"""
    from app.services import sale_doc
    lead = get_lead(lid)
    if not lead:
        return None
    be_year = datetime.now().year + 543
    info = issue_sale_doc(kind, lid, be_year)
    doc_date = lead.get("created_at") if kind == "receipt" else datetime.now()
    renderers = {
        ("quotation", "docx"): sale_doc.render_quotation, ("receipt", "docx"): sale_doc.render_receipt,
        ("quotation", "pdf"): sale_doc.render_quotation_pdf, ("receipt", "pdf"): sale_doc.render_receipt_pdf,
    }
    return renderers[(kind, fmt)](lead, seller_profile(SELLER), info["doc_no"], doc_date)


@router.get("/admin-console/leads/{lid}/quotation.docx")
def lead_quotation(lid: int):
    from app.routers.pages import serve_generated
    path = _issue_doc("quotation", lid, "docx")
    if not path:
        return RedirectResponse("/admin-console/leads", status_code=303)
    return serve_generated(path, _DOCX_MT)


@router.get("/admin-console/leads/{lid}/receipt.docx")
def lead_receipt(lid: int):
    from app.routers.pages import serve_generated
    path = _issue_doc("receipt", lid, "docx")
    if not path:
        return RedirectResponse("/admin-console/leads", status_code=303)
    return serve_generated(path, _DOCX_MT)


@router.get("/admin-console/leads/{lid}/quotation.pdf")
def lead_quotation_pdf(lid: int):
    from app.routers.pages import serve_generated
    path = _issue_doc("quotation", lid, "pdf")
    if not path:
        return RedirectResponse("/admin-console/leads", status_code=303)
    return serve_generated(path, "application/pdf", inline=True)


@router.get("/admin-console/leads/{lid}/receipt.pdf")
def lead_receipt_pdf(lid: int):
    from app.routers.pages import serve_generated
    path = _issue_doc("receipt", lid, "pdf")
    if not path:
        return RedirectResponse("/admin-console/leads", status_code=303)
    return serve_generated(path, "application/pdf", inline=True)


def _doc_email_draft(kind: str, lead: dict) -> tuple:
    """ร่างหัวข้อ + เนื้อความอีเมลส่งใบเสนอราคา/ใบเสร็จให้ลูกค้า (แก้ไขได้ก่อนส่ง)"""
    school = (lead.get("school_name") or "").strip()
    who = (lead.get("contact_name") or "").strip() or school or "ผู้ติดต่อ"
    packages = lead.get("packages") or "ครบทุกงาน"
    amount = f"{float(lead.get('amount') or 0):,.0f}"
    sname = seller_profile(SELLER).get("signer") or SELLER.get("name") or "Easy Ekkasan"
    phone = SELLER.get("phone") or ""
    email = SELLER.get("email") or ""
    sign = f"ขอแสดงความนับถือ\n{sname}\nEasy Ekkasan\nโทร {phone}  อีเมล {email}"
    if kind == "receipt":
        subject = f"ใบเสร็จรับเงิน ระบบ Easy Ekkasan - {school}"
        body = (f"เรียน {who}\n\n"
                "ขอบคุณที่ใช้บริการระบบจัดการเอกสารและพัสดุโรงเรียน Easy Ekkasan "
                "ทางเราได้รับชำระเงินเรียบร้อยแล้ว และขอส่งใบเสร็จรับเงินตามไฟล์แนบมาพร้อมนี้\n\n"
                f"รายการ: {packages}\nยอดชำระ: {amount} บาท\n\n"
                "บัญชีของท่านเปิดใช้งานเรียบร้อยแล้ว หากมีข้อสงสัยติดต่อกลับได้ตลอดครับ\n\n" + sign)
    else:
        subject = f"ใบเสนอราคา ระบบ Easy Ekkasan - {school}"
        body = (f"เรียน {who}\n\n"
                "ตามที่ท่านสนใจใช้บริการระบบจัดการเอกสารและพัสดุโรงเรียน Easy Ekkasan "
                "ทางเราขอส่งใบเสนอราคาตามไฟล์แนบมาพร้อมนี้\n\n"
                f"รายการ: {packages}\nยอดรวม: {amount} บาท (สิทธิ์ใช้งาน 1 ปี)\n\n"
                "หากต้องการสั่งซื้อ สามารถชำระผ่าน PromptPay แล้วแจ้งสลิปกลับมาได้เลย "
                "หรือสอบถามเพิ่มเติมได้ตลอดครับ\n\n" + sign)
    return subject, body


@router.get("/admin-console/leads/{lid}/email", response_class=HTMLResponse)
def lead_email_compose(lid: int, request: Request, kind: str = "quotation"):
    """หน้าเด้งร่างอีเมล (แก้ไขได้) ก่อนส่งใบเสนอราคา/ใบเสร็จให้ลูกค้า"""
    kind = "receipt" if kind == "receipt" else "quotation"
    lead = get_lead(lid)
    if not lead:
        return RedirectResponse("/admin-console/leads", status_code=303)
    subject, body = _doc_email_draft(kind, lead)
    doc_label = "ใบเสร็จรับเงิน" if kind == "receipt" else "ใบเสนอราคา"
    return templates.TemplateResponse("email_compose.html", {
        "request": request, "lid": lid, "kind": kind, "doc_label": doc_label,
        "to": lead.get("email") or "", "subject": subject, "body": body,
        "school": lead.get("school_name") or "", "smtp_ok": bool((SELLER.get("smtp_host") or "").strip()),
    })


@router.post("/admin-console/leads/{lid}/email")
def lead_email_send(lid: int, request: Request, kind: str = Form("quotation"),
                    to: str = Form(""), subject: str = Form(""), body: str = Form("")):
    """ส่งอีเมลจริง + แนบ PDF ใบเสนอราคา/ใบเสร็จ"""
    kind = "receipt" if kind == "receipt" else "quotation"
    to = (to or "").strip()
    if not to:
        request.session["lead_msg"] = {"ok": False, "text": "ไม่ได้ระบุอีเมลผู้รับ"}
        return RedirectResponse("/admin-console/leads", status_code=303)
    pdf_path = _issue_doc(kind, lid, "pdf")
    if not pdf_path:
        request.session["lead_msg"] = {"ok": False, "text": "ออกไฟล์เอกสารไม่สำเร็จ"}
        return RedirectResponse("/admin-console/leads", status_code=303)
    import html as _html
    html_body = "<div style='font-family:sans-serif;font-size:15px;white-space:pre-wrap;'>" \
        + _html.escape(body) + "</div>"
    # ใบเสนอราคา: แนบปุ่ม "ชำระเงิน" ไปหน้าเว็บชำระของใบนี้ (ลิงก์เฉพาะ ไม่ต้องล็อกอิน)
    if kind == "quotation":
        base = (SELLER.get("base_url") or "").rstrip("/")
        if base:
            from app.routers.sales import make_pay_token
            pay_url = f"{base}/pay/{make_pay_token(lid)}"
            html_body += (
                "<div style='margin-top:22px; text-align:center;'>"
                f"<a href='{pay_url}' style='background:#16b364; color:#fff; text-decoration:none;"
                " padding:13px 30px; border-radius:11px; font-weight:700; font-size:16px; display:inline-block;'>"
                "ชำระเงินออนไลน์</a>"
                "<div style='color:#94a3b8; font-size:12px; margin-top:8px;'>สแกน PromptPay + อัปโหลดสลิปได้ในลิงก์เดียว</div></div>")
    lead = get_lead(lid) or {}
    if kind == "receipt" and (lead.get("amount") or 0) >= 10000:
        base = (SELLER.get("base_url") or "").rstrip("/")
        html_body += (
            "<div style='margin-top:20px; padding:14px 16px; border-radius:12px; background:#eff6ff; color:#1e3a8a;"
            " font-family:sans-serif; font-size:14.5px; line-height:1.7;'>"
            "<b>หนังสือรับรองการหักภาษี ณ ที่จ่าย (50 ทวิ)</b><br>"
            "ค่าบริการตั้งแต่ 10,000 บาท โรงเรียนหักภาษี 1% ระบบกรอกแบบ 50 ทวิ ให้แล้ว "
            "ลงนามแล้วแนบส่งกลับได้ที่ "
            f"<a href='{base}/membership/wht'>หน้าหนังสือรับรองหักภาษี</a> (ป้ายสมาชิก มุมขวาบน)</div>")
    from app.services.mailer import send_email
    ok = send_email(to, subject or "เอกสารจาก Easy Ekkasan", html_body, attachments=[pdf_path])
    doc_label = "ใบเสร็จ" if kind == "receipt" else "ใบเสนอราคา"
    request.session["lead_msg"] = ({"ok": True, "text": f"ส่ง{doc_label}ไปที่ {to} แล้ว"}
                                   if ok else {"ok": False, "text": "ส่งอีเมลไม่สำเร็จ (ตรวจ SMTP)"})
    return RedirectResponse("/admin-console/leads", status_code=303)


_SLIP_NAME = re.compile(r"^slip_\d{14}_[0-9a-f]{8}\.(png|jpg|jpeg|webp|pdf)$")


@router.get("/admin-console/leads/slip/{name}")
def lead_slip(name: str):
    if not _SLIP_NAME.match(name):
        raise HTTPException(status_code=404)
    path = get_data_dir() / "leads" / name
    if not path.exists():
        raise HTTPException(status_code=404)
    mt = "application/pdf" if name.endswith(".pdf") else "image/*"
    return FileResponse(str(path), media_type=mt, content_disposition_type="inline")


@router.post("/admin-console/backup-now")
def backup_now():
    """สำรองข้อมูลทันที + ทดสอบการอัปขึ้น R2 (โชว์ผลบนหน้าคอนโซล)"""
    from app.services.backup import manual_backup
    msg = manual_backup()
    from urllib.parse import quote
    return RedirectResponse(f"/admin-console?msg={quote(msg)}", status_code=303)


@router.post("/admin-console/tenant")
def create_tenant(name: str = Form(...), admin_user: str = Form(...),
                  admin_pw: str = Form(...), expiry: str = Form(""),
                  max_users: str = Form("4")):
    slug = _slugify(name)
    # กันชื่อผู้ใช้ซ้ำ
    db = acc_session()
    try:
        exists = username_taken(db, admin_user)
        base_slug, n = slug, 1
        while db.query(Tenant).filter_by(slug=slug).first():
            n += 1; slug = f"{base_slug}-{n}"
    finally:
        db.close()
    if exists:
        return RedirectResponse("/admin-console?msg=ชื่อผู้ใช้นี้ถูกใช้แล้ว", status_code=303)
    try:
        mx = int(max_users)
    except ValueError:
        mx = 3
    provision_tenant(name, slug, admin_user, admin_pw,
                     expiry_date=_parse_date(expiry), max_users=mx)
    return RedirectResponse("/admin-console?msg=สร้างโรงเรียนเรียบร้อยแล้ว", status_code=303)


@router.post("/admin-console/tenant/{tid}/expiry")
def set_expiry(tid: int, expiry: str = Form("")):
    db = acc_session()
    try:
        t = db.get(Tenant, tid)
        if t:
            t.expiry_date = _parse_date(expiry)
            db.commit()
    finally:
        db.close()
    return RedirectResponse("/admin-console?msg=อัปเดตวันหมดอายุแล้ว", status_code=303)


@router.post("/admin-console/tenant/{tid}/max-users")
def set_max_users(tid: int, request: Request, max_users: str = Form("4")):
    try:
        mx = max(1, min(50, int(max_users)))
    except ValueError:
        return RedirectResponse("/admin-console?msg=จำนวนบัญชีไม่ถูกต้อง", status_code=303)
    db = acc_session()
    try:
        t = db.get(Tenant, tid)
        if t:
            t.max_users = mx
            db.commit()
            from app.accounts import audit
            audit("admin.max_users", request=request, tenant_id=None, target=f"#{tid} {t.name}",
                  detail=f"บัญชีเจ้าหน้าที่สูงสุด {mx}")
    finally:
        db.close()
    return RedirectResponse(f"/admin-console?msg=ตั้งบัญชีเจ้าหน้าที่สูงสุด {mx} บัญชีแล้ว", status_code=303)


@router.post("/admin-console/tenant/{tid}/toggle")
def toggle_active(tid: int):
    db = acc_session()
    try:
        t = db.get(Tenant, tid)
        if t:
            t.active = not t.active
            db.commit()
    finally:
        db.close()
    return RedirectResponse("/admin-console?msg=เปลี่ยนสถานะแล้ว", status_code=303)


@router.post("/admin-console/tenant/{tid}/adduser")
def add_user(tid: int, username: str = Form(...), password: str = Form(...)):
    db = acc_session()
    try:
        t = db.get(Tenant, tid)
        if not t:
            return RedirectResponse("/admin-console?msg=ไม่พบโรงเรียน", status_code=303)
        n = db.query(Account).filter_by(tenant_id=tid).count()
        if n >= (t.max_users or 4):
            return RedirectResponse(f"/admin-console?msg=เกินจำนวนผู้ใช้สูงสุด ({t.max_users})", status_code=303)
        if username_taken(db, username):
            return RedirectResponse("/admin-console?msg=ชื่อผู้ใช้นี้ถูกใช้แล้ว", status_code=303)
        db.add(Account(tenant_id=tid, username=username.strip(),
                       password_hash=hash_password(password), role="user",
                       display_name=t.name, must_change_password=True))
        db.commit()
    finally:
        db.close()
    return RedirectResponse("/admin-console?msg=เพิ่มผู้ใช้แล้ว", status_code=303)


@router.post("/admin-console/account/{aid}/reset")
def reset_password(aid: int, password: str = Form(...)):
    db = acc_session()
    try:
        a = db.get(Account, aid)
        if a:
            a.password_hash = hash_password(password)
            a.must_change_password = True   # ให้ผู้ใช้ตั้งรหัสของตัวเองหลังถูกรีเซ็ต
            db.commit()
    finally:
        db.close()
    return RedirectResponse("/admin-console?msg=รีเซ็ตรหัสผ่านแล้ว", status_code=303)


@router.post("/admin-console/account/{aid}/delete")
def delete_user(aid: int):
    db = acc_session()
    try:
        a = db.get(Account, aid)
        if a and a.role != "superadmin":
            db.delete(a); db.commit()
    finally:
        db.close()
    return RedirectResponse("/admin-console?msg=ลบผู้ใช้แล้ว", status_code=303)


@router.post("/admin-console/tenant/{tid}/2fa-reset")
def tenant_2fa_reset(tid: int, request: Request):
    """ปิดยืนยัน 2 ชั้นของทุกบัญชีในโรงเรียน - ใช้ตอนโรงเรียนล็อกตัวเองออกทั้งหมด
    (ไอดีหลักทำมือถือหายและรหัสสำรองหมด จึงไม่มีใครปลดให้ได้)"""
    from urllib.parse import quote
    from app.accounts import audit, totp_reset_tenant, acc_session
    db = acc_session()
    try:
        t = db.get(Tenant, tid)
        name = t.name if t else ""
    finally:
        db.close()
    n = totp_reset_tenant(tid)
    audit("2fa.reset", request=request, tenant_id=None, target=f"#{tid} {name}",
          detail=f"ผู้ดูแลระบบปลดล็อกให้ทั้งโรงเรียน {n} บัญชี")
    return RedirectResponse(
        f"/admin-console?msg={quote(f'ปลดล็อกยืนยัน 2 ชั้นของ {name} แล้ว {n} บัญชี')}",
        status_code=303)


def _online_now():
    """ผู้ใช้ที่กำลังใช้งาน - ดูก่อนรีสตาร์ทเซิร์ฟเวอร์ว่าจะกระทบใคร"""
    try:
        from app.accounts import online_accounts
        from app.modules import MODULE_LABELS, module_for_path
        now5 = online_accounts(5)
        for u in now5:
            p = u["path"] or ""
            mod = module_for_path(p) if p else None
            u["where"] = (MODULE_LABELS.get(mod) if mod else
                          "คอนโซล/ตั้งค่า" if p.startswith(("/settings", "/users", "/account"))
                          else "หน้าหลัก" if p in ("", "/") else p.split("/")[1] or "หน้าหลัก")
        return {"now": now5, "n30": len(online_accounts(30))}
    except Exception:
        return {"now": [], "n30": 0}


def _retention_status(t):
    """สถานะ "ไม่ใช้งานนาน/ใกล้ถูกลบ" ของโรงเรียน (ดู app/services/retention.py)"""
    try:
        from app.services.retention import tenant_status
        return tenant_status(t)
    except Exception:
        return None


@router.post("/admin-console/tenant/{tid}/delete")
def delete_tenant(tid: int, request: Request):
    """ลบโรงเรียนออกจากระบบทั้งหมด: บัญชีผู้ใช้ + ข้อมูลกลาง + ไฟล์ฐานข้อมูลของโรงเรียน
    (ลบถาวร ใช้เมื่อโรงเรียนเลิกใช้/สร้างผิด)"""
    from urllib.parse import quote
    from app.accounts import audit, purge_tenant, acc_session
    db = acc_session()
    try:
        t = db.get(Tenant, tid)
        name = t.name if t else ""
    finally:
        db.close()
    if not name:
        return RedirectResponse("/admin-console?msg=ไม่พบโรงเรียน", status_code=303)
    audit("admin.tenant_delete", request=request, tenant_id=None,
          target=f"#{tid} {name}", detail="ลบบัญชีผู้ใช้ + ฐานข้อมูลของโรงเรียนถาวร")
    purge_tenant(tid)
    return RedirectResponse(f"/admin-console?msg={quote('ลบโรงเรียน ' + name + ' ออกจากระบบแล้ว')}", status_code=303)


@router.post("/admin-console/tenant/{tid}/reset-data")
def reset_tenant(tid: int, request: Request, confirm_name: str = Form(""), keep_accounts: str = Form("")):
    """รีเซ็ตข้อมูลโรงเรียนเริ่มใหม่ เก็บบัญชีไอดีหลัก + แพ็กเกจ สำรองข้อมูลเดิมไว้ 30 วัน"""
    from urllib.parse import quote
    from app.accounts import audit, reset_tenant_data
    db = acc_session()
    try:
        t = db.get(Tenant, tid)
        name = t.name if t else ""
    finally:
        db.close()
    if not name:
        return RedirectResponse("/admin-console?msg=ไม่พบโรงเรียน", status_code=303)
    if (confirm_name or "").strip() != name.strip():
        return RedirectResponse(f"/admin-console?msg={quote('ชื่อโรงเรียนที่พิมพ์ไม่ตรง ยังไม่ได้รีเซ็ต')}", status_code=303)
    keep = keep_accounts == "1"
    r = reset_tenant_data(tid, keep_accounts=keep)
    if r.get("error"):
        return RedirectResponse(f"/admin-console?msg={quote(r['error'])}", status_code=303)
    audit("admin.tenant_reset", request=request, tenant_id=None, target=f"#{tid} {name}",
          detail=f"ล้างข้อมูลโรงเรียน{' (เก็บบัญชีผู้ใช้ทั้งหมด)' if keep else ''} ลบบัญชี {r['removed']} บัญชี สำรองที่ reset-backups/{r['backup']}")
    return RedirectResponse(f"/admin-console?msg={quote('รีเซ็ตข้อมูล ' + name + ' แล้ว ' + ('เก็บบัญชีผู้ใช้ไว้ทั้งหมด' if keep else 'ลบบัญชีครู ' + str(r['removed']) + ' บัญชี') + ' สำรองไว้ 30 วัน')}", status_code=303)


@router.post("/admin-console/tenant/{tid}/modules")
def set_tenant_modules(tid: int, mod: list[str] = Form([])):
    """กำหนดว่าโรงเรียนนี้ "ซื้อ" งานไหนไว้บ้าง (ปุ่มแก้มือของผู้ขาย)

    ถ้าตั้งครบทุกงาน -> ปลดโควตาทดลอง (ไม่ต้องใช้แล้ว)
    ถ้าตั้งไม่ครบ + ยังไม่มีโควตา -> ให้โควตาทดลองไว้ใช้กับงานที่เหลือ
    """
    from urllib.parse import quote
    from app.modules import MODULE_KEYS, modules_csv, parse_modules
    from app.accounts import TRIAL_DOC_LIMIT
    db = acc_session()
    try:
        t = db.get(Tenant, tid)
        if not t:
            return RedirectResponse("/admin-console?msg=ไม่พบโรงเรียน", status_code=303)
        mods = parse_modules(",".join(mod or []))
        t.modules = modules_csv(mods)
        if mods:
            t.plan = "member"
        if mods == set(MODULE_KEYS):
            t.docs_limit = 0                       # ซื้อครบ: ไม่ต้องใช้โควตาอีก
        elif not (t.docs_limit or 0):
            t.docs_limit = TRIAL_DOC_LIMIT         # ยังไม่ครบ: มีโควตาไว้ทดลองงานที่เหลือ
        db.commit()
        n = len(mods)
    finally:
        db.close()
    return RedirectResponse(f"/admin-console?msg={quote('ตั้งสิทธิ์เป็น %d งานแล้ว' % n)}", status_code=303)


@router.post("/admin-console/tenant/{tid}/ai")
def set_tenant_ai(tid: int, on: str = Form("0")):
    """เปิด/ปิดบริการเสริม "ถาม AI" ของโรงเรียน"""
    from urllib.parse import quote
    db = acc_session()
    try:
        t = db.get(Tenant, tid)
        if not t:
            return RedirectResponse("/admin-console?msg=ไม่พบโรงเรียน", status_code=303)
        t.ai_help = on == "1"
        db.commit()
        msg = f"{'เปิด' if t.ai_help else 'ปิด'}ถาม AI ของ {t.name} แล้ว"
    finally:
        db.close()
    return RedirectResponse(f"/admin-console?msg={quote(msg)}", status_code=303)


@router.post("/admin-console/tenant/{tid}/pilot")
def set_tenant_pilot(tid: int, on: str = Form("0"), back: str = Form("")):
    """ติด/เอาเครื่องหมายโรงเรียนนำร่องวิจัย (เก็บสรุปการใช้งาน 400 วัน + ขึ้นในหน้าข้อมูลวิจัย)"""
    from urllib.parse import quote
    db = acc_session()
    try:
        t = db.get(Tenant, tid)
        if not t:
            return RedirectResponse("/admin-console?msg=ไม่พบโรงเรียน", status_code=303)
        t.research_pilot = on == "1"
        db.commit()
        msg = f"{'ตั้ง' if t.research_pilot else 'เอาออกจาก'}โรงเรียนนำร่องวิจัย {t.name} แล้ว"
    finally:
        db.close()
    to = back if back in ("/admin-console/research",) else "/admin-console"
    return RedirectResponse(f"{to}?msg={quote(msg)}", status_code=303)


@router.get("/admin-console/ai", response_class=HTMLResponse)
def ai_questions(request: Request):
    """คำถามล่าสุดที่โรงเรียนถาม AI (ใช้ปรับคู่มือ + ดูค่าใช้จ่าย)"""
    from app.accounts import AiQuestion
    db = acc_session()
    try:
        names = {t.id: t.name for t in db.query(Tenant).all()}
        rows = db.query(AiQuestion).order_by(AiQuestion.id.desc()).limit(200).all()
        return templates.TemplateResponse("superadmin_ai.html", {
            "request": request, "rows": rows, "names": names,
            "total": round(sum(r.cost_thb or 0 for r in rows), 2)})
    finally:
        db.close()


@router.post("/admin-console/tenant/{tid}/renew")
def renew_tenant(tid: int, days: str = Form("365"), all_modules: str = Form("")):
    """ต่ออายุเป็นสมาชิก "ครบทุกงาน": ตั้ง plan=member, ให้สิทธิ์ครบ, ปลดโควตา, ต่อวันหมดอายุ
    (ถ้าต้องการขายเป็นรายงาน ใช้ปุ่มตั้งสิทธิ์รายงานแทน)"""
    from datetime import timedelta
    from urllib.parse import quote
    from app.modules import ALL_MODULES_CSV
    try:
        add = int(days)
    except ValueError:
        add = 365
    db = acc_session()
    try:
        t = db.get(Tenant, tid)
        if t:
            base = max(date.today(), t.expiry_date) if t.expiry_date else date.today()
            t.expiry_date = base + timedelta(days=add)
            t.plan = "member"
            # ต่ออายุไม่แตะงานที่ซื้อ เว้นแต่กด "ครบทุกงาน" หรือยังไม่เคยตั้งสิทธิ์เลย
            if all_modules == "1" or not (t.modules or "").strip():
                t.modules = ALL_MODULES_CSV
            if t.modules == ALL_MODULES_CSV:
                t.docs_limit = 0
            db.commit()
            exp = t.expiry_date.isoformat()
        else:
            return RedirectResponse("/admin-console?msg=ไม่พบโรงเรียน", status_code=303)
    finally:
        db.close()
    return RedirectResponse(f"/admin-console?msg={quote('ต่ออายุเป็นสมาชิกถึง ' + exp)}", status_code=303)


@router.post("/admin-console/tenant/{tid}/quota")
def add_quota(tid: int, amount: str = Form("50")):
    """เพิ่มโควตาเอกสารช่วงทดลองใช้ (บวกเข้ากับ docs_limit เดิม)"""
    from urllib.parse import quote
    try:
        add = int(amount)
    except ValueError:
        add = 50
    db = acc_session()
    try:
        t = db.get(Tenant, tid)
        if t:
            t.plan = "trial"
            t.docs_limit = (t.docs_limit or 0) + add
            db.commit()
    finally:
        db.close()
    return RedirectResponse(f"/admin-console?msg={quote('เพิ่มโควตาทดลองใช้ +' + str(add) + ' ฉบับ')}", status_code=303)


# ---------------- สรุปการใช้งานรายวัน (เจ้าของระบบเท่านั้น) ----------------
@router.get("/admin-console/marketing", response_class=HTMLResponse)
def marketing_page(request: Request, days: int = 90):
    """ลูกค้ามาจากช่องทางไหน หลุดที่ขั้นไหน (ดู app/services/marketing.py)"""
    from app.services.marketing import summary, RANGES
    from app.services.sandbox import active_count
    from app.services.public_stats import compute as live_compute, min_schools
    from app.services.signup_cleanup import spam_status
    days = days if days in [n for n, _ in RANGES] else 90
    base = (SELLER.get("base_url") or "").strip().rstrip("/") or str(request.base_url).rstrip("/")
    return templates.TemplateResponse("superadmin_marketing.html", {
        "request": request, "days": days, "ranges": RANGES, "s": summary(days),
        "sandbox_now": active_count(), "base": base,
        "live": live_compute(), "live_min": min_schools(), "spam": spam_status(),
        "admin_name": request.session.get("name", "ผู้ดูแลระบบ"),
    })


@router.get("/admin-console/finance-health", response_class=HTMLResponse)
def finance_health_all_page(request: Request):
    """ข้อมูลการเงินของทุกโรงเรียน: โรงเรียนไหนมีสิ่งที่ควรแก้ (ผลตรวจล่าสุดจาก cron ทุกคืน หรือกดตรวจเดี๋ยวนี้)"""
    from app.services.finance_health import load_all
    data = load_all()
    return templates.TemplateResponse("superadmin_finance_health.html", {
        "request": request, "d": data,
        "admin_name": request.session.get("name", "ผู้ดูแลระบบ"),
    })


@router.post("/admin-console/finance-health/run")
def finance_health_all_run():
    from app.services.finance_health import scan_all
    scan_all()
    return RedirectResponse("/admin-console/finance-health", status_code=303)


@router.get("/admin-console/jobs", response_class=HTMLResponse)
def jobs_page(request: Request, show: str = ""):
    """งานอัตโนมัติรายวัน: เปิด/ปิดทีละงาน + ดูผลก่อน (ไม่ทำจริง) + รันเลย"""
    from app.services import jobs
    return templates.TemplateResponse("superadmin_jobs.html", {
        "request": request, "jobs": jobs.JOBS, "st": jobs.load_state(), "show": show,
        "wal_missing": jobs.missing_wal(),
        "admin_name": request.session.get("name", "ผู้ดูแลระบบ"),
    })


@router.post("/admin-console/jobs/{key}")
def jobs_action(key: str, act: str = Form("")):
    from app.services import jobs
    if key not in jobs.JOBS:
        raise HTTPException(404)
    if act == "dry":
        jobs.run_job(key, dry_run=True)
        return RedirectResponse(f"/admin-console/jobs?show={key}-dry#{key}", status_code=303)
    if act == "run":
        jobs.run_job(key, dry_run=False)
        return RedirectResponse(f"/admin-console/jobs?show={key}-run#{key}", status_code=303)
    if act in ("on", "off"):
        jobs.set_enabled(key, act == "on")
    return RedirectResponse(f"/admin-console/jobs#{key}", status_code=303)


@router.get("/admin-console/usage", response_class=HTMLResponse)
def usage_page(request: Request, day: str | None = None, days: int = 7):
    """ใครใช้ระบบบ้าง ในช่วงที่เลือก (วันนี้ / 7 / 30 / 90 วัน หรือเจาะวันเดียว)

    เก็บเป็นยอดรวมรายวัน ไม่เก็บว่าเปิดหน้าไหนหรือกรอกอะไร (ดู app/usage.py)
    """
    from app.usage import (flush, days_with_data, summary_for_range,
                           range_bounds, RETENTION_DAYS, RANGES)
    flush()                       # เขียนที่ค้างในหน่วยความจำก่อน จะได้เห็นยอดล่าสุด
    db = acc_session()
    try:
        have = days_with_data(db)
        today = date.today().isoformat()
        if today not in have:
            have.insert(0, today)
        # เลือกวันเดียว = ช่วง 1 วันที่จบวันนั้น · ไม่เลือก = ย้อนหลัง N วันถึงวันนี้
        if day and day in have:
            span, end_day = 1, day
        else:
            span, end_day, day = (days if days in [n for n, _ in RANGES] else 7), today, None
        start, end = range_bounds(span, end_day)
        data = summary_for_range(db, start, end)
        peak = max([d["hits"] for d in data["daily"]] or [0])
        return templates.TemplateResponse("superadmin_usage.html", {
            "request": request, "days_list": have, "day": day, "span": span,
            "ranges": RANGES, "start": start, "end": end,
            "schools": data["schools"], "idle": data["idle"],
            "daily": data["daily"], "peak": peak, "t": data["totals"],
            "retention": RETENTION_DAYS,
            "admin_name": request.session.get("name", "ผู้ดูแลระบบ"),
        })
    finally:
        db.close()


# ---------------- ประกาศแจ้งปิดปรับปรุงระบบ (เจ้าของระบบเท่านั้น) ----------------
def _parse_dt(day: str, time_: str, default_h=21, default_m=0):
    """วว/ดด/ปปปป (พ.ศ.) + HH:MM -> datetime · คืน None ถ้ากรอกไม่ครบ"""
    from app.thai_utils import parse_be_date
    d = parse_be_date((day or "").strip())
    if not d:
        return None
    hh, mm = default_h, default_m
    t = (time_ or "").strip().replace(".", ":")
    if ":" in t:
        a, _, b = t.partition(":")
        if a.isdigit():
            hh = max(0, min(23, int(a)))
        if b.isdigit():
            mm = max(0, min(59, int(b)))
    return datetime(d.year, d.month, d.day, hh, mm)


@router.get("/admin-console/notice", response_class=HTMLResponse)
def notice_page(request: Request, msg: str = "", err: str = "", edit: int = 0, copy: int = 0):
    """เขียนประกาศถึงผู้ใช้ทุกโรงเรียน (ปิดปรับปรุง / ของใหม่ / ทั่วไป) + ส่งอีเมลแจ้งไอดีหลัก"""
    from app.accounts import MaintenanceNotice, owner_emails, NOTICE_KINDS, notice_kind
    from app.services.mailer import smtp_configured
    from app.services.notice_media import PROMO
    db = acc_session()
    try:
        rows = (db.query(MaintenanceNotice)
                .order_by(MaintenanceNotice.start_at.desc()).limit(20).all())
        targets, skipped = owner_emails(with_skipped=True)
        # การ์ดขึ้นเมื่อ active และยังไม่พ้นเวลาสิ้นสุด (ตรรกะเดียวกับ accounts.active_notice)
        from app.thai_utils import thai_now
        now = thai_now().replace(tzinfo=None)
        from app.accounts import active_notice
        current = active_notice()
        live = {n.id: ('off' if not n.active else 'done' if n.end_at < now
                       else 'scheduled' if (n.display_after and n.display_after > now) or (n.display_mode == 'popup' and n.start_at > now)
                       else 'on' if current and current['id'] == n.id else 'ready') for n in rows}
        source = db.get(MaintenanceNotice, edit or copy) if (edit or copy) else None
        if (edit or copy) and not source:
            raise HTTPException(404, 'ไม่พบประกาศนี้')
        values = {'kind': 'info', 'title': '', 'note': '', 'display_mode': 'popup',
                  'cta_label': '', 'cta_href': '', 'image_url': '', 'entries': [],
                  'start_mode': 'now'}
        start_default, end_default = now, (now + timedelta(days=30)).replace(hour=23, minute=59)
        if source:
            values.update({key: getattr(source, key) or '' for key in
                ('kind', 'title', 'note', 'display_mode', 'cta_label', 'cta_href', 'image_url')})
            values['entries'] = source.entries()
            if edit:
                start_default, end_default = source.start_at, source.end_at
                values['start_mode'] = 'schedule'
        today = now.date()
        # ส่งค้างเกินครึ่งชั่วโมง = เซิร์ฟเวอร์รีสตาร์ทกลางคัน เธรดหายไปแล้ว
        # ต้องไม่ขึ้นว่า "กำลังส่ง" ค้างไว้ตลอดกาล ให้บอกไปเลยว่าส่งค้าง กดส่งซ้ำได้
        stale = now - timedelta(minutes=30)
        busy = {n.id: bool(n.email_started_at and not n.emailed_at and n.email_started_at >= stale)
                for n in rows}
        stuck = {n.id: bool(n.email_started_at and not n.emailed_at and n.email_started_at < stale)
                 for n in rows}
        sending = any(busy.values())
        return templates.TemplateResponse("superadmin_notice.html", {
            "request": request, "rows": rows, "msg": msg, "err": err,
            "targets": targets, "skipped": skipped, "smtp_ok": smtp_configured(),
            "live": live, "today": today, "sending": sending,
            "busy": busy, "stuck": stuck,
            "kinds": NOTICE_KINDS, "kind_of": notice_kind,
            "promo_preset": PROMO,
            'values': values, 'edit_id': edit, 'source_id': source.id if source else 0,
            "preview_notice": {**PROMO, 'title': values['title'] or 'หัวข้อประกาศของคุณ',
                "image_url": values['image_url'], 'note': values['note'],
                'cta_label': values['cta_label'], 'cta_href': values['cta_href'],
                "lines": [e['text'] for e in values['entries']],
                "entries": values['entries'], "k": NOTICE_KINDS.get(values['kind'], NOTICE_KINDS['info'])},
            "pages": __import__("app.services.search", fromlist=["PAGES"]).PAGES,
            "today_digits": f"{today.day:02d}{today.month:02d}{today.year + 543}",
            "start_default": start_default, "end_default": end_default,
            "admin_name": request.session.get("name", "ผู้ดูแลระบบ"),
        })
    finally:
        db.close()


@router.post("/admin-console/notice")
async def notice_save(request: Request, kind: str = Form("maint"),
                title: str = Form("แจ้งปิดปรับปรุงระบบชั่วคราว"),
                start_day: str = Form(""), start_time: str = Form("21:00"),
                end_day: str = Form(""), end_time: str = Form("23:00"),
                items: str = Form(""), note: str = Form(""),
                send_mail: str = Form(""), display_mode: str = Form("inline"),
                image: UploadFile = File(None), cta_label: str = Form(""),
                cta_href: str = Form(""), publish: str = Form("1"),
                preset_image: str = Form(""), notice_id: int = Form(0), source_notice_id: int = Form(0),
                remove_image: str = Form(''), start_mode: str = Form('schedule')):
    """ประกาศ = ขึ้นการ์ดทันที · ติ๊กส่งอีเมลไว้ ระบบส่งให้เลยในขั้นตอนเดียว"""
    from app.accounts import MaintenanceNotice, owner_emails
    from app.services.mailer import smtp_configured
    from app.thai_utils import thai_now
    now = thai_now().replace(tzinfo=None)
    start = now if start_mode == 'now' else _parse_dt(start_day, start_time, 21, 0)
    fallback_day = f'{start.day:02d}/{start.month:02d}/{start.year+543}' if start else start_day
    end = _parse_dt(end_day or fallback_day, end_time, 23, 59)
    if not start or not end:
        bad = (start_day if not start else (end_day or start_day)).strip()
        which = "วันที่เริ่ม" if not start else "วันที่สิ้นสุด"
        return RedirectResponse("/admin-console/notice?err=" + quote(
            f"อ่าน{which}ไม่ออก" + (f' (ท่านกรอกว่า "{bad}")' if bad else " (ยังไม่ได้กรอก)")
            + " พิมพ์เป็นตัวเลขติดกัน เช่น 02102569 ระบบจะใส่ / ให้เอง"),
            status_code=303)
    if end <= start:
        return RedirectResponse("/admin-console/notice?err=" + quote("เวลาสิ้นสุดต้องหลังเวลาเริ่ม"),
                                status_code=303)
    from app.services.notice_media import IMAGE_MAX, save_image, safe_link, PROMO
    try:
        href = safe_link(cta_href)
        picture = save_image(await image.read(IMAGE_MAX + 1)) if image and image.filename else (PROMO["image_url"] if preset_image == "setup-gift" else "")
    except ValueError as exc:
        return RedirectResponse("/admin-console/notice?err=" + quote(str(exc)), status_code=303)
    live = publish != "0"
    mail_txt = ""
    db = acc_session()
    try:
        from app.accounts import NOTICE_KINDS, DEFAULT_KIND
        k = kind if kind in NOTICE_KINDS else DEFAULT_KIND
        source = db.get(MaintenanceNotice, notice_id or source_notice_id) if (notice_id or source_notice_id) else None
        if (notice_id or source_notice_id) and not source:
            raise HTTPException(404, 'ไม่พบประกาศต้นฉบับ')
        update_existing = bool(notice_id and (live or not source.active)) if source else False
        draft_from_live = bool(notice_id and source.active and not live) if source else False
        if update_existing and source.email_started_at and not source.emailed_at and source.email_started_at >= now-timedelta(minutes=30):
            return RedirectResponse('/admin-console/notice?err=' + quote('ประกาศนี้กำลังส่งอีเมล กรุณารอหรือคัดลอกเป็นประกาศใหม่'), 303)
        if not picture and source and remove_image != '1':
            picture = source.image_url or ''
        n = source if update_existing else MaintenanceNotice()
        for field, value in dict(kind=k, title=title.strip()[:200] or NOTICE_KINDS[k]['label'],
            start_at=start, end_at=end, items=items.strip(), note=note.strip(), active=live,
            display_after=start if start_mode == 'schedule' else None,
            display_mode=display_mode if display_mode in ('floating','popup') else 'inline',
            image_url=picture, cta_label=cta_label.strip()[:60], cta_href=href).items():
            setattr(n, field, value)
        if update_existing:
            n.created_at = datetime.now()
            n.emailed_at, n.email_started_at = None, None
            n.email_count, n.email_total = 0, 0
        else:
            db.add(n)
        db.commit()
        if send_mail and live:
            if not smtp_configured():
                mail_txt = " ส่งอีเมลไม่ได้ ยังไม่ได้ตั้งค่า SMTP"
            else:
                # ส่งเบื้องหลัง ไม่ให้หน้าเว็บค้างรอจนโดนตัด 504
                from app.services.notice_mail import send_in_background
                send_in_background(n.id)
                mail_txt = f" กำลังทยอยส่งอีเมลถึง {len(owner_emails())} โรงเรียนเบื้องหลัง"
    finally:
        db.close()
    return RedirectResponse(
        "/admin-console/notice?msg=" + quote(("ประกาศแล้ว เริ่มแสดงตามช่วงเวลาที่กำหนด" if live else "บันทึกร่างฉบับแก้ไขแล้ว ประกาศเดิมยังแสดงตามเดิม" if draft_from_live else "บันทึกร่างแล้ว ยังไม่แสดงให้ผู้ใช้") + mail_txt),
        status_code=303)


@router.post("/admin-console/notice/{nid}/toggle")
def notice_toggle(nid: int):
    from app.accounts import MaintenanceNotice
    db = acc_session()
    try:
        n = db.get(MaintenanceNotice, nid)
        if n:
            n.active = not n.active
            db.commit()
    finally:
        db.close()
    return RedirectResponse("/admin-console/notice", status_code=303)


@router.post("/admin-console/notice/{nid}/delete")
def notice_delete(nid: int):
    from app.accounts import MaintenanceNotice
    db = acc_session()
    try:
        n = db.get(MaintenanceNotice, nid)
        if n:
            db.delete(n)
            db.commit()
    finally:
        db.close()
    return RedirectResponse("/admin-console/notice", status_code=303)


@router.post("/admin-console/notice/{nid}/test-email")
def notice_test_email(nid: int):
    """ส่งฉบับทดสอบถึงอีเมลรับแจ้งเตือนของแอดมินคนเดียว ไม่นับเป็นการส่งจริง"""
    from app.accounts import MaintenanceNotice
    from app.services.notice_mail import send_maintenance_mail
    from app.services.notifications import notification_email
    to = notification_email()
    if not to:
        return RedirectResponse("/admin-console/notice?err=" + quote(
            "ยังไม่ได้ตั้งอีเมลรับแจ้งเตือน ตั้งที่หน้าการแจ้งเตือนก่อน"), status_code=303)
    db = acc_session()
    try:
        n = db.get(MaintenanceNotice, nid)
        sent = send_maintenance_mail(n, [{"email": to, "school": "โรงเรียนตัวอย่าง"}])[0] if n else 0
    finally:
        db.close()
    return RedirectResponse("/admin-console/notice?" + (
        "msg=" + quote(f"ส่งทดสอบไปที่ {to} แล้ว ยังไม่ได้ส่งถึงโรงเรียน") if sent
        else "err=" + quote("ส่งทดสอบไม่สำเร็จ ตรวจการตั้งค่า SMTP")), status_code=303)


@router.post("/admin-console/notice/{nid}/email")
def notice_email(nid: int):
    """ส่งอีเมลแจ้งไปที่ไอดีหลักของทุกโรงเรียน (กดซ้ำได้ ระบบนับครั้งล่าสุดให้)"""
    from app.accounts import MaintenanceNotice, owner_emails
    from app.services.notice_mail import send_in_background
    db = acc_session()
    try:
        n = db.get(MaintenanceNotice, nid)
        if not n:
            return RedirectResponse("/admin-console/notice", status_code=303)
        send_in_background(n.id)
        total = len(owner_emails())
    finally:
        db.close()
    return RedirectResponse("/admin-console/notice?msg=" + quote(
        f"กำลังทยอยส่งอีเมลถึง {total} โรงเรียนเบื้องหลัง · รีเฟรชหน้านี้เพื่อดูความคืบหน้า"),
        status_code=303)


# ---------------- ข้อมูลวิจัย TDRI (TOR ข้อ 3.3) เฉพาะโรงเรียนนำร่อง ----------------
def _research_range(start: str, end: str):
    from app.services.research import default_range
    from app.thai_utils import parse_be_date
    d0, d1 = default_range()
    s, e = parse_be_date(start or ""), parse_be_date(end or "")
    return (s.date() if s else d0), (e.date() if e else d1)


@router.get("/admin-console/ux", response_class=HTMLResponse)
def ux_page(request: Request, days: int = 30):
    """ใช้งานยากตรงไหน: ทุกโรงเรียน (ไม่รวมระบบตัวอย่าง) ฟอร์มที่ทำไม่จบ ค้นหาไม่พบ เวลาใช้งานจริงรายโรงเรียน"""
    from app.usage import flush, RETENTION_DAYS
    from app.services import ux_flag
    from app.services.ux_report import collect_all
    flush()
    from datetime import timedelta
    days = days if days in (7, 30, 90) else 30
    db = acc_session()
    try:
        res = collect_all(db, date.today() - timedelta(days=days - 1), date.today())
    finally:
        db.close()
    return templates.TemplateResponse("superadmin_ux.html", {
        "request": request, "res": res, "days": days, "on": ux_flag.on(), "retention": RETENTION_DAYS,
        "msg": request.query_params.get("msg", ""),
    })


@router.post("/admin-console/ux/switch")
def ux_switch(request: Request, on: str = Form("0")):
    from app.services import ux_flag
    ux_flag.set_on(on == "1")
    from app.accounts import audit
    audit("admin.ux_tracking", request=request, tenant_id=None, target="เปิด" if on == "1" else "ปิด")
    return RedirectResponse(f"/admin-console/ux?msg={'on' if on == '1' else 'off'}", status_code=303)


@router.get("/admin-console/research", response_class=HTMLResponse)
def research_page(request: Request, start: str = "", end: str = ""):
    from app.usage import flush, PILOT_RETENTION_DAYS
    from app.services.research import collect, month_label, TH_DOW
    from app.thai_utils import be_date_input
    flush()
    s, e = _research_range(start, end)
    db = acc_session()
    try:
        res = collect(db, s, e)
        others = db.query(Tenant).filter(Tenant.plan != "sandbox", Tenant.research_pilot.isnot(True)).order_by(Tenant.name).all()
        return templates.TemplateResponse("superadmin_research.html", {
            "request": request, "res": res, "start": s, "end": e, "month_label": month_label,
            "start_in": be_date_input(s), "end_in": be_date_input(e), "others": others,
            "retention": PILOT_RETENTION_DAYS, "dow": TH_DOW,
        })
    finally:
        db.close()


@router.get("/admin-console/research.xlsx")
def research_export(start: str = "", end: str = "", names: str = ""):
    from app.services.research import collect, export_xlsx
    from app.routers.pages import serve_generated
    s, e = _research_range(start, end)
    db = acc_session()
    try:
        path = export_xlsx(collect(db, s, e), s, e, anonymous=names != "1")
    finally:
        db.close()
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ---------------- แบนเนอร์หน้าภาพรวมโรงเรียน ----------------
@router.get("/admin-console/banners", response_class=HTMLResponse)
def banners_page(request: Request, msg: str = "", err: str = ""):
    from app.services.home_banners import load, has_saved
    items = load() if has_saved() else []
    return templates.TemplateResponse("superadmin_banners.html", {
        "request": request, "items": items, "msg": msg, "err": err,
        "pages": BANNER_EXTRA_PAGES + __import__("app.services.search", fromlist=["PAGES"]).PAGES,
    })


# หน้าที่ไม่อยู่ในเมนูค้นหา แต่แบนเนอร์มักลิงก์ไป
BANNER_EXTRA_PAGES = [
    ("ติดต่อเจ้าหน้าที่", "/support", None, ""),
    ("ติดต่อเจ้าหน้าที่ (เลือกช่องทาง)", "/support?contact=1#support-channels", None, ""),
    ("บริการตั้งค่าข้อมูลเริ่มต้น", "/support?setup=eligibility#setup-service", None, ""),
    ("แพ็กเกจและชำระเงิน", "/checkout", None, ""),
    ("คลังความรู้", "/knowledge", None, ""),
    ("อัปเดตระบบทั้งหมด", "/system-updates", None, ""),
]


@router.post("/admin-console/banners")
async def banners_save(request: Request, action: str = Form(""), idx: int = Form(-1),
                       href: str = Form(""), alt: str = Form(""),
                       image: UploadFile = File(None)):
    from app.services.home_banners import load, has_saved, save
    from app.services.notice_media import IMAGE_MAX, save_image, safe_link
    items = load() if has_saved() else []
    back = "/admin-console/banners"
    try:
        link = safe_link(href)
        if action == "add":
            if not (image and image.filename):
                raise ValueError("เลือกไฟล์ภาพก่อน")
            img = save_image(await image.read(IMAGE_MAX + 1), box=(2000, 400))
            items.append({"img": img, "href": link, "alt": alt.strip()[:120], "on": True})
            msg = "เพิ่มแบนเนอร์แล้ว"
        elif 0 <= idx < len(items):
            if action == "update":
                items[idx]["href"] = link
                items[idx]["alt"] = alt.strip()[:120]
                if image and image.filename:
                    items[idx]["img"] = save_image(await image.read(IMAGE_MAX + 1), box=(2000, 400))
                msg = "บันทึกแล้ว"
            elif action == "toggle":
                items[idx]["on"] = not items[idx].get("on", True)
                msg = "เปิดแสดงแล้ว" if items[idx]["on"] else "ซ่อนแล้ว"
            elif action in ("up", "down"):
                j = idx - 1 if action == "up" else idx + 1
                if 0 <= j < len(items):
                    items[idx], items[j] = items[j], items[idx]
                msg = "ย้ายลำดับแล้ว"
            elif action == "delete":
                items.pop(idx)
                msg = "ลบแบนเนอร์แล้ว"
            else:
                raise ValueError("ไม่รู้จักคำสั่ง")
        else:
            raise ValueError("ไม่พบแบนเนอร์นี้")
    except ValueError as exc:
        return RedirectResponse(back + "?err=" + quote(str(exc)), status_code=303)
    save(items)
    return RedirectResponse(back + "?msg=" + quote(msg), status_code=303)


# ---------- ใบเสนอราคา/ใบเสร็จรวมหลายโรงเรียน (ผู้ซื้อรายเดียว) ----------
def _bundle_price(years: int) -> float:
    from app.seller_config import price_for
    from app.modules import MODULE_KEYS
    return float(price_for(list(MODULE_KEYS), years)["total"])


@router.get("/admin-console/group-docs", response_class=HTMLResponse)
def group_docs_page(request: Request):
    from app.services import sale_groups
    prices = {y: _bundle_price(y) for y in (1, 3, 5)}
    return templates.TemplateResponse(request, "superadmin_group_docs.html", {
        "groups": sale_groups.list_all(), "prices": prices,
        "msg": request.session.pop("group_msg", None)})


@router.post("/admin-console/group-docs")
async def group_docs_create(request: Request):
    from app.services import sale_groups
    form = await request.form()
    try:
        years = int(form.get("years") or 1)
    except ValueError:
        years = 1
    years = years if years in (1, 3, 5) else 1
    raw_price = (form.get("price") or "").replace(",", "").strip()
    try:
        price = float(raw_price) if raw_price else _bundle_price(years)
    except ValueError:
        price = _bundle_price(years)
    names = [n.strip() for n in (form.get("schools") or "").splitlines() if n.strip()]
    buyer = {k: (form.get(k) or "") for k in ("name", "address", "tax_id", "contact", "phone")}
    if not buyer["name"].strip() or not names or price <= 0:
        request.session["group_msg"] = {"ok": False, "text": "กรอกชื่อผู้ซื้อ รายชื่อโรงเรียน และราคาให้ครบ"}
        return RedirectResponse("/admin-console/group-docs", status_code=303)
    term = f"สมาชิก {years} ปี" if years == 1 else f"ระยะเวลา {years} ปี ชำระครั้งเดียว"
    items = [{"desc": f"ค่าบริการระบบ Easy Ekkasan ครบทุกงาน ({term}) {n}", "qty": f"{years} ปี",
              "amount": price} for n in names]
    gid = sale_groups.save(buyer, items)
    request.session["group_msg"] = {"ok": True, "text": f"สร้างใบรวม {len(names)} โรงเรียนแล้ว"}
    return RedirectResponse(f"/admin-console/group-docs#g{gid}", status_code=303)


@router.get("/admin-console/group-docs/{gid}/{kind}.{fmt}")
def group_doc_file(gid: int, kind: str, fmt: str):
    from app.services import sale_groups, sale_doc
    from app.routers.pages import serve_generated
    g = sale_groups.load(gid)
    if not g or kind not in ("quotation", "receipt") or fmt not in ("docx", "pdf"):
        return RedirectResponse("/admin-console/group-docs", status_code=303)
    no = sale_groups.doc_no(kind, gid)
    fn = {("quotation", "docx"): sale_doc.render_quotation, ("receipt", "docx"): sale_doc.render_receipt,
          ("quotation", "pdf"): sale_doc.render_quotation_pdf, ("receipt", "pdf"): sale_doc.render_receipt_pdf}[(kind, fmt)]
    path = fn(g, seller_profile(SELLER), no, datetime.now())
    if fmt == "pdf":
        return serve_generated(path, "application/pdf", inline=True)
    return serve_generated(path, _DOCX_MT)
