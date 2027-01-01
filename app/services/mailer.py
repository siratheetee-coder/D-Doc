# -*- coding: utf-8 -*-
"""
mailer.py - ส่งอีเมล (ยืนยันอีเมล ฯลฯ) ผ่าน SMTP ที่ตั้งค่าใน seller_local.py
ถ้าไม่ได้ตั้งค่า SMTP -> ระบบข้ามการยืนยันอีเมล (auto-verify) เพื่อให้ใช้งาน local ได้
"""


def smtp_configured() -> bool:
    from app.seller_config import SELLER
    return bool((SELLER.get("smtp_host") or "").strip() and (SELLER.get("smtp_user") or "").strip())


def _sandbox_request() -> bool:
    """คำขอนี้มาจากระบบตัวอย่าง -> ไม่ส่งอีเมลจริง (อีเมลในข้อมูลสมมติอาจเป็นของคนจริง)"""
    try:
        from app.tenancy import current_school_id
        from app.services.sandbox import is_sandbox
        return is_sandbox(current_school_id.get())
    except Exception:
        return False


def send_email(to: str, subject: str, html: str, attachments=None) -> bool:
    """ส่งอีเมล HTML ผ่าน SMTP (คืน True ถ้าสำเร็จ) - ต้องตั้ง smtp_* ใน seller_local.py
    attachments = list ของไฟล์แนบ - แต่ละตัวเป็นได้ทั้ง:
      · path (str) ของไฟล์บนดิสก์ (เช่น PDF ใบเสนอราคา/ใบเสร็จ)
      · tuple (filename, data_bytes) หรือ (filename, data_bytes, content_type) สำหรับไฟล์ในหน่วยความจำ"""
    from app.seller_config import SELLER
    import smtplib
    import ssl
    import mimetypes
    import os
    from email.message import EmailMessage

    host = (SELLER.get("smtp_host") or "").strip()
    user = (SELLER.get("smtp_user") or "").strip()
    pw = SELLER.get("smtp_pass") or ""
    frm = (SELLER.get("smtp_from") or user).strip()
    try:
        port = int(SELLER.get("smtp_port") or 587)
    except (TypeError, ValueError):
        port = 587
    if not (host and user) or _sandbox_request():
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = frm
    msg["To"] = to
    msg.set_content("กรุณาเปิดด้วยอีเมลที่รองรับ HTML")
    msg.add_alternative(html, subtype="html")
    for p in (attachments or []):
        try:
            if isinstance(p, (tuple, list)):     # ไฟล์ในหน่วยความจำ (filename, data[, ctype])
                fname = p[0] or "attachment"
                data = p[1]
                ctype = (p[2] if len(p) > 2 and p[2] else
                         mimetypes.guess_type(fname)[0] or "application/octet-stream")
            else:                                # path ไฟล์บนดิสก์
                with open(p, "rb") as f:
                    data = f.read()
                fname = os.path.basename(p)
                ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
            maintype, subtype = ctype.split("/", 1)
            msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=fname)
        except Exception as e:   # noqa: BLE001
            print("[mailer] แนบไฟล์ไม่สำเร็จ:", p, e)
    try:
        with smtplib.SMTP(host, port, timeout=20) as s:
            s.starttls(context=ssl.create_default_context())
            s.login(user, pw)
            s.send_message(msg)
        return True
    except Exception as e:   # noqa: BLE001
        print("[mailer] ส่งอีเมลไม่สำเร็จ:", e)
        return False


def send_bulk(messages, on_progress=None, inline=None) -> tuple:
    """ส่งอีเมลหลายฉบับด้วยการเชื่อมต่อ SMTP ครั้งเดียว · คืน (สำเร็จ, ไม่สำเร็จ)

    ทำไมต้องมี: send_email เปิดการเชื่อมต่อ+TLS+ล็อกอินใหม่ทุกฉบับ ฉบับละ 1-3 วินาที
    ส่ง 56 โรงเรียนจึงกินเวลาเป็นนาที จนเว็บเซิร์ฟเวอร์ตัดเป็น 504
    เปิดครั้งเดียวแล้วส่งรวดเดียวเหลือหลักวินาที

    inline = (cid, data, subtype) รูปที่ฝังในทุกฉบับ HTML อ้างด้วย src="cid:<cid>"
    messages = [(to, subject, html), ...] · on_progress(ส่งแล้ว, ทั้งหมด) เรียกทุกฉบับ
    """
    from app.seller_config import SELLER
    import smtplib
    import ssl
    from email.message import EmailMessage

    host = (SELLER.get("smtp_host") or "").strip()
    user = (SELLER.get("smtp_user") or "").strip()
    pw = SELLER.get("smtp_pass") or ""
    frm = (SELLER.get("smtp_from") or user).strip()
    try:
        port = int(SELLER.get("smtp_port") or 587)
    except (TypeError, ValueError):
        port = 587
    messages = list(messages)
    total = len(messages)
    if not (host and user) or not total or _sandbox_request():
        return 0, total

    def build(to, subject, html):
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = frm
        msg["To"] = to
        msg.set_content("กรุณาเปิดด้วยอีเมลที่รองรับ HTML")
        msg.add_alternative(html, subtype="html")
        if inline:
            cid, data, subtype = inline
            msg.get_payload()[1].add_related(data, maintype="image", subtype=subtype, cid=f"<{cid}>",
                                             filename=f"{cid}.{subtype}", disposition="inline")
        return msg

    sent = failed = 0
    conn = None
    for to, subject, html in messages:
        for attempt in (1, 2):      # เชื่อมต่อหลุดกลางทาง -> ต่อใหม่แล้วลองฉบับนี้อีกครั้ง
            try:
                if conn is None:
                    conn = smtplib.SMTP(host, port, timeout=30)
                    conn.starttls(context=ssl.create_default_context())
                    conn.login(user, pw)
                conn.send_message(build(to, subject, html))
                sent += 1
                break
            except Exception as e:   # noqa: BLE001
                try:
                    if conn:
                        conn.quit()
                except Exception:
                    pass
                conn = None
                if attempt == 2:
                    print("[mailer] ส่งไม่สำเร็จ:", to, e)
                    failed += 1
        if on_progress:
            try:
                on_progress(sent, total)
            except Exception:
                pass
    try:
        if conn:
            conn.quit()
    except Exception:
        pass
    return sent, failed


def send_verify_email(to: str, link: str) -> bool:
    from app.seller_config import SELLER
    brand = SELLER.get("name") or "Easy Ekkasan"
    html = f"""
    <div style="font-family:'Prompt','Sarabun','Leelawadee UI','Segoe UI',Tahoma,sans-serif; max-width:520px; margin:0 auto;">
      <h2 style="color:#2563eb;">ยืนยันอีเมลเพื่อเริ่มใช้งาน Easy Ekkasan</h2>
      <p>ขอบคุณที่ลงทะเบียน กรุณากดปุ่มด้านล่างเพื่อยืนยันอีเมลและเปิดใช้งานบัญชี (ทดลองใช้ฟรี)</p>
      <p style="text-align:center; margin:26px 0;">
        <a href="{link}" style="background:#2563eb; color:#fff; text-decoration:none;
           padding:12px 28px; border-radius:10px; font-weight:700;">ยืนยันอีเมล</a>
      </p>
      <p style="color:#64748b; font-size:13px;">ถ้ากดปุ่มไม่ได้ คัดลอกลิงก์นี้ไปเปิด:<br>{link}</p>
      <p style="color:#94a3b8; font-size:12px;">อีเมลนี้ส่งจากระบบ {brand} - หากคุณไม่ได้ลงทะเบียน โปรดละเว้น</p>
    </div>"""
    return send_email(to, "ยืนยันอีเมล - Easy Ekkasan", html)


def send_reset_email(to: str, link: str) -> bool:
    from app.seller_config import SELLER
    brand = SELLER.get("name") or "Easy Ekkasan"
    html = f"""
    <div style="font-family:'Prompt','Sarabun','Leelawadee UI','Segoe UI',Tahoma,sans-serif; max-width:520px; margin:0 auto;">
      <h2 style="color:#2563eb;">รีเซ็ตรหัสผ่าน Easy Ekkasan</h2>
      <p>เราได้รับคำขอรีเซ็ตรหัสผ่านสำหรับบัญชีนี้ กดปุ่มด้านล่างเพื่อตั้งรหัสผ่านใหม่ (ลิงก์มีอายุ 1 ชั่วโมง)</p>
      <p style="text-align:center; margin:26px 0;">
        <a href="{link}" style="background:#2563eb; color:#fff; text-decoration:none;
           padding:12px 28px; border-radius:10px; font-weight:700;">ตั้งรหัสผ่านใหม่</a>
      </p>
      <p style="color:#64748b; font-size:13px;">ถ้ากดปุ่มไม่ได้ คัดลอกลิงก์นี้ไปเปิด:<br>{link}</p>
      <p style="color:#94a3b8; font-size:12px;">หากคุณไม่ได้ขอรีเซ็ตรหัสผ่าน โปรดละเว้นอีเมลนี้ รหัสผ่านเดิมยังใช้งานได้ตามปกติ - {brand}</p>
    </div>"""
    return send_email(to, "รีเซ็ตรหัสผ่าน - Easy Ekkasan", html)


def send_order_notice(kind: str, *, school: str, contact: str = "", email: str = "",
                      phone: str = "", packages: str = "", amount: float = 0.0,
                      ref="", note: str = "", has_slip: bool = False) -> bool:
    """แจ้งผู้ขายทันทีเมื่อมีคำสั่งซื้อ/ขอใบเสนอราคาใหม่ (ส่งเข้าอีเมลผู้ขายใน seller_local)
    ไม่ตั้งอีเมลผู้ขาย -> ข้าม (คืน False) โดยไม่ทำให้ flow ซื้อล้ม"""
    from app.seller_config import SELLER
    # แจ้งเตือนไปที่ notify_email ก่อน (ถ้าตั้งไว้) แยกจาก email ที่โชว์บนเอกสารให้ลูกค้า
    from app.services.notifications import notification_email
    from html import escape
    to = notification_email()
    if not to:
        return False
    from urllib.parse import quote
    base = (SELLER.get("base_url") or "").rstrip("/")
    kind = kind if kind in ('order', 'quote', 'trial') else 'order'
    target = "/admin-console/leads?kind=" + kind
    if str(ref).isdigit():
        target += '#lead-' + str(ref)
    # ผ่าน /login?next= เพื่อพาเข้าคอนโซล leads อัตโนมัติ (ถ้ายังไม่ล็อกอิน/ล็อกอินผิดบัญชี ก็ให้ล็อกอินแล้วเด้งต่อ)
    link = (base + "/login?next=" + quote(target, safe="")) if base else target
    label = {"order": "คำสั่งซื้อ (แจ้งชำระเงิน)", "quote": "ขอใบเสนอราคา",
             "trial": "ทดลองใช้"}.get(kind, kind)
    rows = [("ประเภท", label), ("เลขรายการ", str(ref))]
    tr = "".join(
        f'<tr><td style="padding:4px 10px;color:#64748b;white-space:nowrap;vertical-align:top;">{k}</td>'
        f'<td style="padding:4px 10px;font-weight:600;">{escape(str(v or "-"))}</td></tr>'
        for k, v in rows)
    html = f"""
    <div style="font-family:'Prompt','Sarabun','Leelawadee UI','Segoe UI',Tahoma,sans-serif; max-width:560px; margin:0 auto;">
      <h2 style="color:#2563eb;">มี{label}ใหม่</h2>
      <table style="border-collapse:collapse; font-size:15px; width:100%;">{tr}</table>
      <p style="text-align:center; margin:24px 0;">
        <a href="{link}" style="background:#2563eb; color:#fff; text-decoration:none;
           padding:11px 26px; border-radius:10px; font-weight:700;">เปิดดูรายการในคอนโซล</a>
      </p>
      <p style="color:#94a3b8; font-size:12px;">อ้างอิงคำขอ #{escape(str(ref))} · เข้าสู่ระบบด้วยบัญชีแอดมินเพื่อดูรายละเอียด</p>
    </div>"""
    return send_email(to, f"[Easy Ekkasan] {label}ใหม่ #{ref}", html)
