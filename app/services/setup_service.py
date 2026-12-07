"""Onboarding eligibility, private attachments and transactional notifications."""
import io
import json
import re
import secrets
import zipfile
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from sqlalchemy import or_
from app import accounts as ac
from app.setup_models import SetupRequest, SetupEvent, SetupFile, SetupNotification, SetupMail
from app.modules import MODULE_KEYS, parse_modules

SCOPES = {'students': 'ข้อมูลนักเรียน', 'staff': 'ข้อมูลครูและบุคลากร',
          'assets': 'ทะเบียนครุภัณฑ์', 'balances': 'ยอดเงินตั้งต้น', 'timetable': 'ตารางเรียน'}
ICONS = {'students': 'academic.png', 'staff': 'mod_hr.png', 'assets': 'as_head.png',
         'balances': 'f_bank.png', 'timetable': 'calendar.png'}
STATES = {'draft': 'ร่างคำขอ', 'pending': 'รอทีมงานรับเรื่อง', 'working': 'กำลังดำเนินการ',
          'needs_info': 'รอข้อมูลเพิ่มเติม', 'review': 'รอโรงเรียนตรวจสอบ',
          'approved': 'โรงเรียนยืนยันแล้ว รอทีมงานนำเข้า', 'completed': 'ดำเนินการเสร็จแล้ว'}
ITEMS = {'waiting': 'รอดำเนินการ', 'working': 'กำลังเตรียมข้อมูล', 'needs_info': 'ต้องการข้อมูลเพิ่ม',
         'ready': 'พร้อมตรวจสอบ', 'done': 'นำเข้าแล้ว'}
MAIL_STATES = {'queued': 'รอส่ง', 'sending': 'กำลังส่ง', 'sent': 'ส่งสำเร็จ',
               'failed': 'ส่งไม่สำเร็จ จะลองใหม่', 'unconfigured': 'ยังไม่ได้ตั้งค่าอีเมล',
               'sandbox': 'ระบบตัวอย่าง ไม่ส่งอีเมลจริง'}
MAX_FILE = 15 * 1024 * 1024


def school_url(selector='eligibility', **params):
    from urllib.parse import urlencode
    return '/support?' + urlencode({'setup': selector, **params}) + '#setup-service'


def eligible(tenant):
    from app.thai_utils import thai_today
    return bool(tenant and tenant.active and tenant.plan == 'member'
                and (not tenant.expiry_date or tenant.expiry_date >= thai_today())
                and set(MODULE_KEYS).issubset(parse_modules(tenant.modules or '')))


def actor(request):
    from fastapi import HTTPException
    uid = request.session.get('uid')
    with ac.acc_session() as db:
        user = db.get(ac.Account, uid) if uid else None
        if not user or not user.active or user.student_id:
            raise HTTPException(403, 'ไม่มีสิทธิ์เปิดคำขอนี้')
        db.expunge(user)
        return user


def allowed(row, user):
    return user.role == 'superadmin' or (row.tenant_id == user.tenant_id and
            (user.is_owner or user.id in (row.creator_id, row.contact_id)))


def offer(session):
    if not session or not session.get('tid'):
        return None
    with ac.acc_session() as db:
        user = db.get(ac.Account, session.get('uid'))
        if not user or user.student_id:
            return None
        rows = db.query(SetupRequest).filter_by(tenant_id=user.tenant_id)
        if not user.is_owner:
            rows = rows.filter(SetupRequest.contact_id == user.id)
        row = rows.order_by(SetupRequest.id.desc()).first()
        if row:
            return {'href': school_url(row.id), 'label': 'ติดตามคำขอ', 'state': 'request'}
        if not user.is_owner:
            return None
        ok = eligible(db.get(ac.Tenant, user.tenant_id))
        return {'href': school_url('new') if ok else '/checkout',
                'label': 'รับบริการฟรี' if ok else 'ดูแพ็กเกจ', 'state': 'eligible' if ok else 'package'}


def alerts(session):
    if not session or not session.get('uid'):
        return []
    with ac.acc_session() as db:
        user = db.get(ac.Account, session['uid'])
        if not user or not user.active:
            return []
        rows = db.query(SetupNotification, SetupRequest).join(SetupRequest,
            SetupNotification.request_id == SetupRequest.id).filter(
            SetupNotification.account_id == user.id, SetupNotification.read_at.is_(None)
        ).order_by(SetupNotification.id.desc()).limit(15).all()
        prefix = '/admin-console/setup-requests' if user.role == 'superadmin' else '/setup-service'
        return [{'href': f'{prefix}/{r.id}' if user.role == 'superadmin' else school_url(r.id), 'title': n.title, 'reason': f'คำขอ #{r.id}',
                 'tag': 'ตั้งค่าข้อมูล', 'level': 'info'} for n, r in rows if allowed(r, user)]


def notify(db, row, event, to_staff=False):
    """Queue in the same transaction as the state change; email never blocks saving."""
    from app.services.notifications import notification_email
    from app.services.sandbox import is_sandbox
    if to_staff:
        users = db.query(ac.Account).filter_by(role='superadmin', active=True).all()
        email = notification_email()
        href = f'/admin-console/setup-requests/{row.id}'
    else:
        users = db.query(ac.Account).filter(ac.Account.tenant_id == row.tenant_id,
            ac.Account.active.is_(True), or_(ac.Account.is_owner.is_(True), ac.Account.id == row.contact_id)).all()
        email = row.contact_email
        href = school_url(row.id)
    title = f'คำขอตั้งค่าข้อมูล #{row.id}: {event.body[:100] or STATES[row.status]}'
    for user in users:
        db.add(SetupNotification(request_id=row.id, account_id=user.id, title=title))
    # Sandbox is persisted so a later background worker cannot accidentally send it.
    status = 'sandbox' if is_sandbox(row.tenant_id) else 'queued'
    if email:
        db.add(SetupMail(request_id=row.id, event_id=event.id, recipient=email,
                         title=title, href=href, status=status))


def dispatch_mail():
    from app.services import mailer
    from app.services.retention import _base_url
    now = datetime.utcnow()
    with ac.acc_session() as db:
        candidates = db.query(SetupMail.id, SetupMail.status, SetupMail.updated_at, SetupMail.attempts).filter(or_(
            SetupMail.status.in_(['queued', 'unconfigured']),
            (SetupMail.status == 'failed') & (SetupMail.attempts < 4) & (SetupMail.updated_at < now - timedelta(minutes=5)),
            (SetupMail.status == 'sending') & (SetupMail.updated_at < now - timedelta(minutes=10))
        )).order_by(SetupMail.id).limit(20).all()
    for mid, old_status, old_updated, old_attempts in candidates:
        with ac.acc_session() as db:
            claimed = db.query(SetupMail).filter_by(id=mid, status=old_status,
                updated_at=old_updated, attempts=old_attempts).update(
                {'status': 'sending', 'updated_at': now, 'attempts': SetupMail.attempts + 1}, synchronize_session=False)
            db.commit()
            if not claimed:
                continue
            mail = db.get(SetupMail, mid)
            event = db.get(SetupEvent, mail.event_id)
            if not event:
                continue
            href = escape(_base_url() + mail.href, quote=True)
            html = (f'<h2>{escape(mail.title)}</h2><p>{escape(event.body or "").replace(chr(10), "<br>")}</p>'
                    f'<p><a href="{href}">เปิดคำขอและตอบกลับ</a></p>'
                    '<p>เข้าสู่ระบบด้วยบัญชีผู้ประสานงานหรือไอดีหลักของโรงเรียน ไฟล์ข้อมูลเปิดได้ในระบบเท่านั้น</p>')
            try:
                configured = mailer.smtp_configured()
                sent = configured and mailer.send_email(mail.recipient, mail.title, html)
            except Exception:
                configured, sent = True, False
            mail.status = 'sent' if sent else ('failed' if configured else 'unconfigured')
            mail.updated_at = datetime.utcnow()
            if sent:
                mail.sent_at = mail.updated_at
            db.commit()


def validate_file(name, data):
    """Validate before writing; never accept databases, scripts or macro workbooks."""
    name = Path(name.replace('\\', '/')).name[:180]
    ext = Path(name).suffix.lower()
    if not data or len(data) > MAX_FILE:
        raise ValueError('แต่ละไฟล์ต้องมีข้อมูลและขนาดไม่เกิน 15 MB')
    if ext not in {'.xlsx', '.csv', '.pdf', '.png', '.jpg', '.jpeg', '.webp'}:
        raise ValueError('แนบได้เฉพาะ Excel .xlsx, CSV, PDF และรูปภาพ')
    if ext == '.xlsx':
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                infos = z.infolist()
                if len(infos) > 2000 or sum(x.file_size for x in infos) > 100 * 1024 * 1024:
                    raise ValueError('ไฟล์ Excel มีข้อมูลมากเกินไป')
                names = z.namelist()
                if 'xl/workbook.xml' not in names or any('vbaProject' in x for x in names):
                    raise ValueError('กรุณาใช้ไฟล์ Excel .xlsx ที่ไม่มีแมโคร')
        except zipfile.BadZipFile:
            raise ValueError('ไฟล์ Excel ไม่สมบูรณ์')
    elif ext == '.pdf' and not data.startswith(b'%PDF-'):
        raise ValueError('ไฟล์ PDF ไม่สมบูรณ์')
    elif ext in {'.png', '.jpg', '.jpeg', '.webp'}:
        from PIL import Image
        try:
            with Image.open(io.BytesIO(data)) as im:
                if im.width * im.height > 30_000_000:
                    raise ValueError()
                im.verify()
        except Exception:
            raise ValueError('ไฟล์รูปไม่สมบูรณ์หรือมีขนาดใหญ่เกินไป')
    return name, secrets.token_hex(16) + ext


def file_path(row, attachment):
    return ac.get_data_dir() / 'setup-service' / str(row.id) / attachment.stored_name


def email_valid(value):
    return bool(re.fullmatch(r'[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+', value or '')) and len(value) <= 254
