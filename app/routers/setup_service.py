import csv
import io
import json
import secrets
from datetime import datetime
from pathlib import Path
from fastapi import APIRouter, Request, HTTPException, BackgroundTasks
from fastapi.responses import RedirectResponse, FileResponse, Response
from sqlalchemy.exc import IntegrityError
from app import accounts as ac
from app.setup_models import SetupRequest, SetupEvent, SetupFile, SetupNotification, SetupMail
from app.services import setup_service as ss
from app.templating import templates

router = APIRouter()
SCHOOL = '/setup-service'
CONSOLE = '/admin-console/setup-requests'


def _row(db, rid, user):
    row = db.get(SetupRequest, rid)
    if not row or not ss.allowed(row, user):
        raise HTTPException(404, 'ไม่พบคำขอนี้')
    return row


def _staff(user):
    if user.role != 'superadmin':
        raise HTTPException(403, 'สำหรับทีมงานเท่านั้น')


def _render(request, user, db, **ctx):
    from app.seller_config import SELLER
    staff = user.role == 'superadmin'
    return templates.TemplateResponse('setup_service.html' if staff else 'support.html', {
        'request': request, 'title': 'บริการตั้งค่าข้อมูลเริ่มต้น' if staff else 'ติดต่อเจ้าหน้าที่', 'user': user,
        'staff': staff, 'setup_panel': not staff, 'facebook': SELLER.get('facebook', ''),
        'sent': request.query_params.get('sent'), 'rated': request.query_params.get('rated'),
        'scopes': ss.SCOPES, 'icons': ss.ICONS,
        'states': ss.STATES, 'items': ss.ITEMS, 'mail_states': ss.MAIL_STATES,
        'nonce': secrets.token_hex(16), 'error': request.query_params.get('error', ''),
        'success': request.query_params.get('saved') == '1', 'values': {}, **ctx})


@router.get(SCHOOL)
def landing(request: Request):
    user = ss.actor(request)
    target = ss.offer(request.session)
    return RedirectResponse(target['href'] if target else '/support#setup-service', 303)


@router.get(SCHOOL + '/new')
def new(request: Request):
    ss.actor(request)
    return RedirectResponse(ss.school_url('new'), 303)


def _new_panel(request: Request):
    user = ss.actor(request)
    with ac.acc_session() as db:
        if not user.is_owner or not ss.eligible(db.get(ac.Tenant, user.tenant_id)):
            return RedirectResponse(ss.school_url(), 303)
        # One active onboarding request avoids accidental duplicate service work.
        row = db.query(SetupRequest).filter_by(tenant_id=user.tenant_id).filter(
            SetupRequest.status != 'completed').order_by(SetupRequest.id.desc()).first()
        if row:
            return RedirectResponse(ss.school_url(row.id), 303)
        contacts = db.query(ac.Account).filter_by(tenant_id=user.tenant_id, active=True).filter(
            ac.Account.student_id.is_(None)).all()
        return _render(request, user, db, view='new', contacts=contacts, row=None,
                       selected=[], item_states={}, files=[], events=[], mails=[])


def support_panel(request: Request, selector: str):
    """Render the service section inside the existing support page, without a new tab."""
    user = ss.actor(request)
    if selector == 'new':
        return _new_panel(request)
    if selector == 'eligibility':
        # ลิงก์จากแบนเนอร์/ประกาศชี้มาหน้านี้เสมอ ถ้าโรงเรียนมีสิทธิ์แล้วหรือมีคำขออยู่ ให้ไปหน้าที่ใช่เลย
        o = ss.offer(request.session)
        if o and o.get('state') in ('request', 'eligible'):
            return RedirectResponse(o['href'], 303)
        with ac.acc_session() as db:
            return _render(request, user, db, view='eligibility')
    if selector.isdecimal() and len(selector) < 12:
        return _detail_panel(request, int(selector))
    raise HTTPException(404, 'ไม่พบคำขอนี้')


def _location(prefix, rid, **params):
    if prefix == SCHOOL:
        return ss.school_url(rid, **params)
    from urllib.parse import urlencode
    return f'{prefix}/{rid}' + ('?' + urlencode(params) if params else '')


async def _uploads(form):
    found, total = [], 0
    for key, value in form.multi_items():
        if not key.startswith('file_') or not getattr(value, 'filename', ''):
            continue
        category = key[5:]
        if category not in ss.SCOPES:
            raise ValueError('กรุณาเลือกประเภทข้อมูลของไฟล์')
        data = await value.read(ss.MAX_FILE + 1)
        total += len(data)
        if total > 50 * 1024 * 1024 or len(found) >= 15:
            raise ValueError('แนบได้ไม่เกิน 15 ไฟล์ รวมไม่เกิน 50 MB ต่อครั้ง')
        name, stored = ss.validate_file(value.filename, data)
        found.append((category, name, stored, data))
    return found


def _write_files(db, row, event, uploads, prepared, paths):
    selected = json.loads(row.scopes)
    for category, name, stored, data in uploads:
        if category not in selected:
            raise ValueError('ไฟล์ต้องตรงกับข้อมูลที่ขอให้ช่วยตั้งค่า')
        entry = SetupFile(request_id=row.id, event_id=event.id, category=category,
                          prepared=prepared, name=name, stored_name=stored, size=len(data))
        path = ss.file_path(row, entry)
        path.parent.mkdir(parents=True, exist_ok=True)
        paths.append(path)
        path.write_bytes(data)
        db.add(entry)


def _event(db, row, user, action, body, nonce):
    event = SetupEvent(request_id=row.id, actor_id=user.id, actor_name=user.display_name or user.username,
        staff=user.role == 'superadmin', action=action, body=body, nonce=nonce)
    db.add(event)
    db.flush()
    return event


@router.post(SCHOOL)
async def create(request: Request, background_tasks: BackgroundTasks):
    user = ss.actor(request)
    form = await request.form()
    paths = []
    try:
        with ac.acc_session() as db:
            if not user.is_owner or not ss.eligible(db.get(ac.Tenant, user.tenant_id)):
                raise HTTPException(403, 'บริการนี้สำหรับโรงเรียนที่ซื้อครบทุกงาน')
            nonce = str(form.get('nonce', ''))[:80]
            if not nonce:
                raise ValueError('กรุณาเปิดแบบฟอร์มอีกครั้ง')
            existing = db.query(SetupRequest).filter_by(tenant_id=user.tenant_id, nonce=nonce).first()
            if not existing:
                existing = db.query(SetupRequest).filter_by(tenant_id=user.tenant_id).filter(SetupRequest.status != 'completed').first()
            if existing:
                return RedirectResponse(ss.school_url(existing.id), 303)
            selected = list(dict.fromkeys(form.getlist('scopes')))
            if not selected or any(x not in ss.SCOPES for x in selected):
                raise ValueError('เลือกข้อมูลที่ต้องการให้ช่วยอย่างน้อย 1 ประเภท')
            contact = db.get(ac.Account, int(form.get('contact_id', user.id)))
            if not contact or contact.tenant_id != user.tenant_id or not contact.active or contact.student_id:
                raise ValueError('ผู้ประสานงานต้องเป็นบัญชีของโรงเรียนนี้')
            email = str(form.get('contact_email', '')).strip()
            name = str(form.get('contact_name', '')).strip()[:120]
            phone = str(form.get('contact_phone', '')).strip()[:40]
            draft = form.get('intent') == 'draft'
            if not name or (not draft and (not phone or not ss.email_valid(email))):
                raise ValueError('ระบุชื่อ เบอร์โทร และอีเมลผู้ประสานงานให้ครบ')
            if email and not ss.email_valid(email):
                raise ValueError('กรุณาตรวจสอบรูปแบบอีเมล')
            uploads = await _uploads(form)
            row = SetupRequest(tenant_id=user.tenant_id, creator_id=user.id, contact_id=contact.id,
                contact_name=name, contact_phone=phone, contact_email=email, scopes=json.dumps(selected),
                status='draft' if draft else 'pending', note=str(form.get('note', ''))[:3000], nonce=nonce)
            db.add(row)
            db.flush()
            ev = _event(db, row, user, 'create', 'บันทึกร่างคำขอ' if draft else 'ส่งคำขอรับบริการตั้งค่าข้อมูล', nonce)
            _write_files(db, row, ev, uploads, False, paths)
            if not draft:
                ss.notify(db, row, ev, to_staff=True)
            db.commit()
            rid = row.id
    except (ValueError, TypeError, IntegrityError, OSError) as e:
        for p in paths:
            p.unlink(missing_ok=True)
        if isinstance(e, IntegrityError):
            with ac.acc_session() as db:
                existing = db.query(SetupRequest).filter_by(tenant_id=user.tenant_id, nonce=str(form.get('nonce', ''))[:80]).first()
                if not existing:
                    existing = db.query(SetupRequest).filter_by(tenant_id=user.tenant_id).filter(SetupRequest.status != 'completed').first()
                if existing:
                    return RedirectResponse(ss.school_url(existing.id), 303)
        message = ('จัดเก็บไฟล์ไม่สำเร็จ กรุณาลองใหม่' if isinstance(e, OSError) else
                   'มีการบันทึกพร้อมกัน กรุณาตรวจคำขอเดิม' if isinstance(e, IntegrityError) else str(e))
        with ac.acc_session() as db:
            contacts = db.query(ac.Account).filter_by(tenant_id=user.tenant_id, active=True).filter(ac.Account.student_id.is_(None)).all()
            return _render(request, user, db, view='new', row=None, contacts=contacts,
                selected=[x for x in form.getlist('scopes') if x in ss.SCOPES], values=dict(form),
                error=message + ' ข้อมูลที่พิมพ์ยังอยู่ กรุณาเลือกไฟล์แนบอีกครั้ง',
                item_states={}, files=[], events=[], mails=[])
    background_tasks.add_task(ss.dispatch_mail)
    return RedirectResponse(ss.school_url(rid, saved=1), 303)


@router.get(CONSOLE)
def queue(request: Request, q: str = '', status: str = ''):
    user = ss.actor(request)
    _staff(user)
    from app.services.notifications import notification_email
    with ac.acc_session() as db:
        rows = db.query(SetupRequest, ac.Tenant).join(ac.Tenant, SetupRequest.tenant_id == ac.Tenant.id).filter(SetupRequest.status != 'draft')
        if q:
            rows = rows.filter(ac.Tenant.name.contains(q[:150], autoescape=True))
        if status in ss.STATES:
            rows = rows.filter(SetupRequest.status == status)
        result = rows.order_by(SetupRequest.updated_at.desc()).all()
        all_rows = db.query(SetupRequest).filter(SetupRequest.status != 'draft').all()
        counts = {s: sum(x.status == s for x in all_rows) for s in ss.STATES}
        names = {a.id: a.display_name or a.username for a in db.query(ac.Account).filter_by(role='superadmin').all()}
        return _render(request, user, db, view='queue', rows=result, counts=counts, names=names,
                       q=q, status=status, notify_email=notification_email(), json_load=json.loads)


@router.get(SCHOOL + '/{rid:int}')
@router.get(CONSOLE + '/{rid:int}')
def detail(request: Request, rid: int):
    user = ss.actor(request)
    if not request.url.path.startswith(CONSOLE):
        with ac.acc_session() as db:
            _row(db, rid, user)
        return RedirectResponse(ss.school_url(rid), 303)
    return _detail_panel(request, rid)


def _detail_panel(request: Request, rid: int):
    user = ss.actor(request)
    if request.url.path.startswith(CONSOLE):
        _staff(user)
    with ac.acc_session() as db:
        row = _row(db, rid, user)
        if user.role == 'superadmin' and row.status == 'draft':
            raise HTTPException(404)
        db.query(SetupNotification).filter_by(request_id=rid, account_id=user.id, read_at=None).update({'read_at': datetime.utcnow()})
        db.commit()
        staff_accounts = db.query(ac.Account).filter_by(role='superadmin', active=True).all()
        return _render(request, user, db, view='detail', row=row,
            school=db.get(ac.Tenant, row.tenant_id), selected=json.loads(row.scopes),
            item_states=json.loads(row.item_states), files=db.query(SetupFile).filter_by(request_id=rid).all(),
            events=db.query(SetupEvent).filter_by(request_id=rid).order_by(SetupEvent.id.desc()).all(),
            file_authors={e.id: e.staff for e in db.query(SetupEvent).filter_by(request_id=rid).all()},
            need_event=db.query(SetupEvent).filter_by(request_id=rid, action='needs_info').order_by(SetupEvent.id.desc()).first(),
            mails=db.query(SetupMail).filter_by(request_id=rid).order_by(SetupMail.id.desc()).limit(15).all(),
            staff_accounts=staff_accounts,
            assignee=db.get(ac.Account, row.assignee_id) if row.assignee_id else None)


@router.post(SCHOOL + '/{rid:int}/action')
@router.post(CONSOLE + '/{rid:int}/action')
async def action(request: Request, rid: int, background_tasks: BackgroundTasks):
    user = ss.actor(request)
    staff = user.role == 'superadmin'
    if request.url.path.startswith(CONSOLE):
        _staff(user)
    prefix = CONSOLE if staff else SCHOOL
    form = await request.form()
    paths = []
    try:
        with ac.acc_session() as db:
            row = _row(db, rid, user)
            nonce = str(form.get('nonce', ''))[:80]
            if not nonce:
                raise ValueError('กรุณาโหลดหน้านี้ใหม่')
            if db.query(SetupEvent).filter_by(request_id=rid, nonce=nonce).first():
                return RedirectResponse(_location(prefix, rid), 303)
            version = int(form.get('version', 0))
            claimed = db.query(SetupRequest).filter_by(id=rid, version=version).update(
                {'version': version + 1, 'updated_at': datetime.utcnow()}, synchronize_session=False)
            if not claimed:
                raise ValueError('คำขอมีการอัปเดตแล้ว กรุณาโหลดใหม่ก่อนบันทึก')
            db.refresh(row)
            act = str(form.get('action', ''))
            body = str(form.get('body', '')).strip()[:4000]
            uploads = await _uploads(form)
            prepared = False
            if staff:
                if row.status in ('draft', 'completed'):
                    raise ValueError('คำขอนี้ยังไม่ส่งหรือปิดงานแล้ว')
                if act == 'accept':
                    if row.status != 'pending':
                        raise ValueError('รับงานนี้แล้ว')
                    row.status, row.assignee_id = 'working', user.id
                    body = 'ทีมงานรับเรื่องและเริ่มเตรียมข้อมูลแล้ว'
                elif act == 'assign':
                    assignee = db.get(ac.Account, int(form.get('assignee_id', 0)))
                    if not assignee or assignee.role != 'superadmin' or not assignee.active:
                        raise ValueError('เลือกผู้รับผิดชอบที่ใช้งานอยู่')
                    row.assignee_id = assignee.id
                    body = 'มอบหมายให้ ' + (assignee.display_name or assignee.username)
                elif act == 'needs_info':
                    if not body:
                        raise ValueError('บอกข้อมูลที่ต้องการเพิ่มเติมก่อนส่งแจ้งเตือน')
                    row.status = 'needs_info'
                    selected = json.loads(row.scopes)
                    chosen = form.getlist('need_scopes')
                    if not chosen or any(x not in selected for x in chosen):
                        raise ValueError('เลือกข้อมูลที่ต้องการเพิ่มเติม')
                    states = json.loads(row.item_states)
                    states.update({k: 'needs_info' for k in chosen})
                    row.item_states = json.dumps(states)
                elif act in ('prepare', 'review'):
                    if row.status not in ('working', 'needs_info', 'review'):
                        raise ValueError('รับเรื่องก่อนเตรียมข้อมูล')
                    prepared = True
                    states = json.loads(row.item_states)
                    for k in json.loads(row.scopes):
                        value = form.get('state_' + k, states.get(k, 'waiting'))
                        if value not in ('waiting', 'working', 'needs_info', 'ready'):
                            raise ValueError('สถานะข้อมูลไม่ถูกต้อง')
                        states[k] = value
                    row.item_states = json.dumps(states)
                    if act == 'review':
                        existing = {x.category for x in db.query(SetupFile).filter_by(request_id=rid, prepared=True)}
                        existing.update(x[0] for x in uploads)
                        if not all(states[k] == 'ready' and k in existing for k in json.loads(row.scopes)):
                            raise ValueError('เตรียมไฟล์สำหรับตรวจสอบและตั้งสถานะพร้อมให้ครบทุกประเภทก่อน')
                        row.status = 'review'
                        body = body or 'เตรียมข้อมูลครบแล้ว กรุณาดาวน์โหลดตรวจสอบและยืนยันก่อนทีมงานนำเข้า'
                    else:
                        row.status = 'working'
                        body = body or 'ทีมงานอัปเดตการเตรียมข้อมูล'
                elif act == 'complete':
                    if row.status != 'approved' or form.get('import_confirmed') != 'yes':
                        raise ValueError('ต้องได้รับการยืนยันจากโรงเรียนและยืนยันว่าทีมงานนำเข้าจริงแล้วก่อนปิดงาน')
                    if not body:
                        raise ValueError('ระบุสรุปผลการนำเข้าข้อมูล')
                    row.status = 'completed'
                    row.item_states = json.dumps({k: 'done' for k in json.loads(row.scopes)})
                elif act != 'message':
                    raise ValueError('ไม่พบคำสั่งนี้')
            else:
                if row.status == 'completed':
                    raise ValueError('ปิดงานแล้ว กรุณาติดต่อทีมงานหากต้องแก้ไขเพิ่มเติม')
                if act == 'submit':
                    if row.status != 'draft' or not user.is_owner:
                        raise ValueError('ไอดีหลักเป็นผู้ส่งร่างคำขอ')
                    if not ss.eligible(db.get(ac.Tenant, user.tenant_id)):
                        raise ValueError('กรุณาตรวจสิทธิ์แพ็กเกจก่อนส่งคำขอ')
                    email = str(form.get('contact_email', row.contact_email)).strip()
                    phone = str(form.get('contact_phone', row.contact_phone)).strip()[:40]
                    if not ss.email_valid(email) or not phone:
                        raise ValueError('กรอกอีเมลและเบอร์โทรผู้ประสานงานให้ครบ')
                    row.contact_email, row.contact_phone, row.status = email, phone, 'pending'
                    body = 'ส่งคำขอรับบริการตั้งค่าข้อมูล'
                elif act == 'approve':
                    if row.status != 'review' or form.get('review_confirmed') != 'yes':
                        raise ValueError('กรุณาตรวจไฟล์ข้อมูลและยืนยันก่อนอนุญาตให้นำเข้า')
                    row.status = 'approved'
                    body = 'โรงเรียนตรวจสอบข้อมูลและอนุญาตให้ทีมงานนำเข้าแล้ว'
                elif act == 'correction':
                    if row.status != 'review' or not body:
                        raise ValueError('ระบุข้อมูลที่ต้องการให้แก้ไข')
                    row.status = 'working'
                elif act == 'message':
                    if row.status == 'draft':
                        raise ValueError('ส่งร่างคำขอก่อนติดต่อทีมงาน')
                    if row.status == 'needs_info':
                        row.status = 'working'
                        states = json.loads(row.item_states)
                        row.item_states = json.dumps({k: ('working' if v == 'needs_info' else v) for k,v in states.items()})
                else:
                    raise ValueError('ไม่พบคำสั่งนี้')
            if act == 'message' and not body and not uploads:
                raise ValueError('พิมพ์ข้อความหรือแนบไฟล์ก่อนส่ง')
            ev = _event(db, row, user, act, body or 'แนบไฟล์ข้อมูลเพิ่มเติม', nonce)
            _write_files(db, row, ev, uploads, prepared, paths)
            if row.status != 'draft':
                ss.notify(db, row, ev, to_staff=not staff)
            db.commit()
    except (ValueError, TypeError, IntegrityError, OSError) as e:
        for p in paths:
            p.unlink(missing_ok=True)
        from urllib.parse import quote
        message = ('จัดเก็บไฟล์ไม่สำเร็จ กรุณาลองใหม่' if isinstance(e, OSError) else
                   'มีการบันทึกพร้อมกัน กรุณาโหลดคำขอใหม่' if isinstance(e, IntegrityError) else str(e))
        return RedirectResponse(_location(prefix, rid, error=message), 303)
    background_tasks.add_task(ss.dispatch_mail)
    return RedirectResponse(_location(prefix, rid, saved=1), 303)


@router.get(CONSOLE + '/files/{fid:int}')
@router.get(SCHOOL + '/files/{fid:int}')
def download(request: Request, fid: int):
    user = ss.actor(request)
    with ac.acc_session() as db:
        attachment = db.get(SetupFile, fid)
        if not attachment:
            raise HTTPException(404)
        row = _row(db, attachment.request_id, user)
        path = ss.file_path(row, attachment)
        if not path.is_file():
            raise HTTPException(404, 'ไม่พบไฟล์นี้ กรุณาแจ้งทีมงาน')
        return FileResponse(path, filename=attachment.name, media_type='application/octet-stream',
            headers={'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff'})


@router.post(CONSOLE + '/{rid:int}/retry-mail')
async def retry_mail(request: Request, rid: int, background_tasks: BackgroundTasks):
    user = ss.actor(request)
    _staff(user)
    form = await request.form()
    with ac.acc_session() as db:
        _row(db, rid, user)
        mail = db.get(SetupMail, int(form.get('mail_id', 0)))
        if not mail or mail.request_id != rid:
            raise HTTPException(404)
        if mail.status in ('failed', 'unconfigured'):
            mail.status, mail.attempts = 'queued', 0
            db.commit()
    background_tasks.add_task(ss.dispatch_mail)
    return RedirectResponse(f'{CONSOLE}/{rid}', 303)


@router.get(SCHOOL + '/template/{category}')
def sample(request: Request, category: str):
    user = ss.actor(request)
    if category not in ss.SCOPES or not user.tenant_id:
        raise HTTPException(404)
    headers = {'students': ['รหัสนักเรียน', 'คำนำหน้า', 'ชื่อ', 'นามสกุล', 'ชั้น', 'ห้อง'],
        'staff': ['คำนำหน้า', 'ชื่อ', 'นามสกุล', 'ตำแหน่ง'],
        'assets': ['เลขครุภัณฑ์', 'ชื่อครุภัณฑ์', 'จำนวน', 'ราคาต่อหน่วย', 'วันที่ได้มา', 'สถานที่'],
        'balances': ['บัญชี', 'หมวดเงิน', 'ยอดคงเหลือ', 'วันที่ยอดตั้งต้น'],
        'timetable': ['ชั้น', 'ห้อง', 'วัน', 'คาบ', 'รายวิชา', 'ครูผู้สอน']}
    out = io.StringIO()
    csv.writer(out).writerow(headers[category])
    return Response(out.getvalue().encode('utf-8-sig'), media_type='text/csv',
        headers={'Content-Disposition': f'attachment; filename="setup-{category}.csv"'})
