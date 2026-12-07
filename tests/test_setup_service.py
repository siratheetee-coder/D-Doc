import io
import json
import secrets
from datetime import datetime, timedelta
import pytest
from tests.test_maintenance_notice import env
from tests.test_floating_notice import _admin


@pytest.fixture
def service(env, monkeypatch):
    user, ac = env
    from app.services import mailer, setup_service as ss, sandbox, notifications
    sent = []
    monkeypatch.setattr(mailer, 'smtp_configured', lambda: True)
    monkeypatch.setattr(mailer, 'send_email', lambda *a, **kw: sent.append(a) or True)
    monkeypatch.setattr(sandbox, 'is_sandbox', lambda tid: False)
    monkeypatch.setattr(notifications, 'notification_email', lambda: 'team@example.test')
    with ac.acc_session() as db:
        owner = db.query(ac.Account).filter_by(username='demo').one()
        tid, uid = owner.tenant_id, owner.id
        tenant = db.get(ac.Tenant, tid)
        tenant.plan, tenant.modules, tenant.expiry_date = 'member', ','.join(ac.MODULE_KEYS), None
        db.commit()
    return user, ac, _admin(ac), sent, tid, uid


def create(service, **extra):
    user, ac, admin, sent, tid, uid = service
    data = {'nonce': secrets.token_hex(16), 'scopes': 'students', 'contact_id': str(uid),
        'contact_name': 'ครูผู้ประสานงาน', 'contact_email': 'school@example.test',
        'contact_phone': '0800000000', 'intent': 'send', **extra}
    response = user.post('/setup-service', data=data, follow_redirects=False)
    assert response.status_code == 303
    from app.setup_models import SetupRequest
    with ac.acc_session() as db:
        row = db.query(SetupRequest).order_by(SetupRequest.id.desc()).first()
        assert row, response.headers.get('location')
        return row.id, data


def act(client, ac, rid, action, **data):
    from app.setup_models import SetupRequest
    with ac.acc_session() as db:
        version = db.get(SetupRequest, rid).version
    return client.post(f'/setup-service/{rid}/action', data={
        'nonce': secrets.token_hex(16), 'version': str(version), 'action': action, **data},
        follow_redirects=False)


def staffact(admin, ac, rid, action, **data):
    from app.setup_models import SetupRequest
    with ac.acc_session() as db:
        version = db.get(SetupRequest, rid).version
    return admin.post(f'/admin-console/setup-requests/{rid}/action', data={
        'nonce': secrets.token_hex(16), 'version': str(version), 'action': action, **data},
        follow_redirects=False)


def test_full_lifecycle_notifications_files_and_customer_confirmation(service):
    user, ac, admin, sent, tid, uid = service
    from app.setup_models import SetupRequest, SetupMail, SetupNotification, SetupFile
    assert user.get('/setup-service/new').status_code == 200
    rid, data = create(service)
    # Repeated submission remains the same request and email.
    user.post('/setup-service', data=data)
    with ac.acc_session() as db:
        assert db.query(SetupRequest).count() == 1
        assert db.query(SetupMail).count() == 1
    assert len(sent) == 1 and sent[0][0] == 'team@example.test'
    assert admin.get('/admin-console/setup-requests').status_code == 200
    assert staffact(admin, ac, rid, 'accept').headers['location'].endswith('saved=1')
    assert 'school@example.test' in [m[0] for m in sent]
    assert staffact(admin, ac, rid, 'needs_info', body='ขอรายชื่อนักเรียนเพิ่มเติม', need_scopes='students').headers['location'].endswith('saved=1')
    assert 'ขอรายชื่อนักเรียนเพิ่มเติม' in user.get('/').text
    with ac.acc_session() as db:
        version = db.get(SetupRequest, rid).version
    response = user.post(f'/setup-service/{rid}/action', data={'nonce': 'file-reply',
        'version': str(version), 'action': 'message', 'body': 'แนบรายชื่อแล้ว'},
        files={'file_students': ('นักเรียน.csv', 'ชื่อ,นามสกุล\nทดสอบ,ระบบ'.encode('utf-8'), 'text/csv')}, follow_redirects=False)
    assert 'saved=1' in response.headers['location']
    with ac.acc_session() as db:
        version = db.get(SetupRequest, rid).version
    response = admin.post(f'/admin-console/setup-requests/{rid}/action', data={
        'nonce': 'ready-file', 'version': str(version), 'action': 'review', 'state_students': 'ready'},
        files={'file_students': ('พร้อมนำเข้า.csv', b'name\ntest', 'text/csv')}, follow_redirects=False)
    assert 'saved=1' in response.headers['location']
    assert 'ข้อมูลพร้อมให้ตรวจสอบแล้ว' in user.get(f'/setup-service/{rid}').text
    assert 'error=' in staffact(admin, ac, rid, 'complete', body='เสร็จ', import_confirmed='yes').headers['location']
    assert 'saved=1' in act(user, ac, rid, 'approve', review_confirmed='yes').headers['location']
    assert 'saved=1' in staffact(admin, ac, rid, 'complete', body='นำเข้านักเรียนครบแล้ว', import_confirmed='yes').headers['location']
    with ac.acc_session() as db:
        assert db.get(SetupRequest, rid).status == 'completed'
        files = db.query(SetupFile).filter_by(request_id=rid).all()
        assert len(files) == 2
        fid = files[0].id
        assert all(m.status == 'sent' for m in db.query(SetupMail).all())
    assert user.get(f'/setup-service/files/{fid}').status_code == 200
    assert admin.get(f'/admin-console/setup-requests/files/{fid}').status_code == 200
    assert user.get(f'/setup-service/{rid}').status_code == 200


def test_failures_are_visible_and_retry_does_not_repeat_success(service, monkeypatch):
    user, ac, admin, sent, tid, uid = service
    from app.services import mailer, setup_service as ss
    from app.setup_models import SetupMail
    rid, _ = create(service)
    monkeypatch.setattr(mailer, 'send_email', lambda *a, **kw: False)
    staffact(admin, ac, rid, 'accept')
    with ac.acc_session() as db:
        mail = db.query(SetupMail).filter_by(recipient='school@example.test').one()
        assert mail.status == 'failed'
        mid = mail.id
    page = admin.get(f'/admin-console/setup-requests/{rid}')
    assert 'ส่งไม่สำเร็จ' in page.text and 'ลองส่งใหม่' in page.text
    monkeypatch.setattr(mailer, 'send_email', lambda *a, **kw: sent.append(a) or True)
    admin.post(f'/admin-console/setup-requests/{rid}/retry-mail', data={'mail_id': mid})
    before = len(sent)
    admin.post(f'/admin-console/setup-requests/{rid}/retry-mail', data={'mail_id': mid})
    ss.dispatch_mail()
    assert len(sent) == before
    with ac.acc_session() as db:
        assert db.get(SetupMail, mid).status == 'sent'


def test_server_guards_eligibility_tenant_contact_and_files(service):
    user, ac, admin, sent, tid, uid = service
    from app.setup_models import SetupRequest, SetupFile
    from fastapi.testclient import TestClient
    from app.main import app
    rid, _ = create(service)
    with ac.acc_session() as db:
        tenant = ac.Tenant(name='อีกโรงเรียน', slug='setup-other', active=True, plan='member')
        db.add(tenant)
        db.flush()
        other = ac.Account(tenant_id=tenant.id, username='setup-other', display_name='อีกคน',
            password_hash=ac.hash_password('Test!2569'), active=True, is_owner=True)
        unassigned = ac.Account(tenant_id=tid, username='unassigned', display_name='คนอื่นในโรงเรียน',
            password_hash=ac.hash_password('Test!2569'), active=True)
        coordinator = ac.Account(tenant_id=tid, username='coordinator', display_name='ผู้ประสานงาน',
            password_hash=ac.hash_password('Test!2569'), active=True)
        db.add_all([other, unassigned, coordinator])
        db.flush()
        db.get(SetupRequest, rid).contact_id = coordinator.id
        db.commit()
    for name in ['setup-other', 'unassigned', 'coordinator']:
        client = TestClient(app, raise_server_exceptions=False)
        client.post('/login', data={'username': name, 'password': 'Test!2569'})
        assert client.get(f'/setup-service/{rid}').status_code == (200 if name=='coordinator' else 404)
    assert user.get('/admin-console/setup-requests').status_code == 403
    with ac.acc_session() as db:
        version = db.get(SetupRequest, rid).version
    response = user.post(f'/setup-service/{rid}/action', data={'nonce':'bad-file', 'version':str(version), 'action':'message'},
        files={'file_students': ('data.db', b'not allowed')}, follow_redirects=False)
    assert 'error=' in response.headers['location']
    with ac.acc_session() as db:
        assert db.query(SetupFile).count() == 0
        assert db.get(SetupRequest, rid).version == version
        tenant = db.get(ac.Tenant, tid)
        tenant.modules = 'finance'
        tenant.plan = 'trial'
        db.commit()
    assert user.post('/setup-service', data={'nonce':'no-eligibility'}).status_code == 403


def test_draft_validation_and_stale_update(service):
    user, ac, admin, sent, tid, uid = service
    from app.setup_models import SetupRequest, SetupMail
    rid, _ = create(service, intent='draft', contact_email='', contact_phone='')
    assert not sent
    assert 'error=' in act(user, ac, rid, 'submit').headers['location']
    assert 'saved=1' in act(user, ac, rid, 'submit', contact_email='school@example.test', contact_phone='0800000000').headers['location']
    staffact(admin, ac, rid, 'accept')
    with ac.acc_session() as db:
        stale = db.get(SetupRequest, rid).version - 1
    response = user.post(f'/setup-service/{rid}/action', data={'nonce':'stale', 'version':str(stale), 'action':'message','body':'ทดสอบ'}, follow_redirects=False)
    assert 'error=' in response.headers['location']
    assert 'error=' in staffact(admin, ac, rid, 'review', state_students='ready').headers['location']
    assert user.get('/setup-service/template/students').status_code == 200


def test_outbox_unconfigured_recovery_and_double_worker_claim(service, monkeypatch):
    user, ac, admin, sent, tid, uid = service
    from app.services import mailer, setup_service as ss
    from app.setup_models import SetupMail
    monkeypatch.setattr(mailer, 'smtp_configured', lambda: False)
    rid, _ = create(service)
    with ac.acc_session() as db:
        mail = db.query(SetupMail).one()
        assert mail.status == 'unconfigured'
        mid = mail.id
    monkeypatch.setattr(mailer, 'smtp_configured', lambda: True)
    ss.dispatch_mail()
    ss.dispatch_mail()
    assert len(sent) == 1
    with ac.acc_session() as db:
        assert db.get(SetupMail, mid).status == 'sent'


def test_invalid_submission_preserves_fields_and_safe_private_file_acl(service):
    user, ac, admin, sent, tid, uid = service
    from app.setup_models import SetupRequest, SetupFile
    response = user.post('/setup-service', data={'nonce':'invalid-email', 'scopes':'students',
        'contact_id':str(uid), 'contact_name':'เก็บชื่อที่กรอกไว้', 'contact_email':'invalid',
        'contact_phone':'0800000000', 'note':'เก็บข้อความไว้', 'intent':'send'})
    assert 'เก็บชื่อที่กรอกไว้' in response.text and 'เก็บข้อความไว้' in response.text
    assert 'checked' in response.text and not sent
    rid, _ = create(service)
    with ac.acc_session() as db:
        version = db.get(SetupRequest, rid).version
    user.post(f'/setup-service/{rid}/action', data={'nonce':'private-file','version':str(version),
        'action':'message','body':'แนบข้อมูลส่วนตัว'}, files={'file_students':('private.csv',b'name\ntest')})
    with ac.acc_session() as db:
        fid = db.query(SetupFile).one().id
        db.add(ac.Account(tenant_id=tid, username='file-stranger', display_name='ไม่มีสิทธิ์',
            password_hash=ac.hash_password('Test!2569'), active=True))
        db.commit()
    from app.main import app
    from fastapi.testclient import TestClient
    stranger = TestClient(app, raise_server_exceptions=False)
    stranger.post('/login', data={'username':'file-stranger','password':'Test!2569'})
    assert stranger.get(f'/setup-service/files/{fid}').status_code == 404
    assert user.get(f'/setup-service/files/{fid}').headers['cache-control'] == 'private, no-store'


def test_tenant_purge_removes_service_records_and_attachments(service):
    user, ac, admin, sent, tid, uid = service
    from app.setup_models import SetupRequest, SetupEvent, SetupNotification, SetupMail, SetupFile
    from app.services.setup_service import file_path
    rid, _ = create(service)
    with ac.acc_session() as db:
        version = db.get(SetupRequest, rid).version
    user.post(f'/setup-service/{rid}/action', data={'nonce':'purge-file','version':str(version),
        'action':'message','body':'แนบข้อมูล'}, files={'file_students':('private.csv',b'name\ntest')})
    with ac.acc_session() as db:
        path = file_path(db.get(SetupRequest, rid), db.query(SetupFile).one())
        assert path.is_file()
    result = ac.purge_tenant(tid)
    assert 'error' not in result
    with ac.acc_session() as db:
        for model in [SetupRequest, SetupEvent, SetupNotification, SetupMail, SetupFile]:
            assert db.query(model).count() == 0
    assert not path.exists()


def test_service_is_inside_support_without_extra_sidebar_entry(service):
    user, ac, admin, sent, tid, uid = service
    from app.services.setup_service import school_url
    page = user.get('/support')
    assert page.status_code == 200
    assert 'data-support-choice="setup"' in page.text and 'data-support-choice="contact"' in page.text
    assert 'id="support-channels"' not in page.text
    channels = user.get('/support?contact=1')
    assert channels.status_code == 200 and 'id="support-channels"' in channels.text
    assert 'เปิดแชทติดต่อเจ้าหน้าที่' in channels.text and 'id="stars"' in channels.text
    sidebar = page.text.split('<aside class="sidebar"')[1].split('</aside>')[0]
    assert 'รับบริการตั้งค่าข้อมูลฟรี' not in sidebar
    page = user.get('/setup-service/new')
    assert page.status_code == 200 and page.url.path == '/support'
    assert page.url.params.get('setup') == 'new'
    assert 'class="ss-btn secondary ss-template-download"' in page.text
    assert 'data-no-draft' not in page.text
    assert '<form data-nodraft' in page.text
    assert 'href="/support?contact=1#support-channels"' in page.text
    assert 'id="support-channels"' not in page.text
    rid, data = create(service)
    page = user.get(f'/setup-service/{rid}')
    assert page.url.path == '/support' and page.url.params.get('setup') == str(rid)
    assert 'ข้อความและข้อมูลเพิ่มเติม' in page.text and 'href="/support?contact=1#support-channels"' in page.text
    assert f'href="/support?setup={rid}#setup-service"' in user.get('/support').text
    from app.setup_models import SetupMail
    staffact(admin, ac, rid, 'accept')
    with ac.acc_session() as db:
        mail = db.query(SetupMail).filter_by(recipient='school@example.test').one()
        assert mail.href == school_url(rid)
        from app.services.notice_media import PROMO
        db.add(ac.MaintenanceNotice(**PROMO, start_at=datetime.now()-timedelta(minutes=1),
            end_at=datetime.now()+timedelta(days=1), active=True))
        db.commit()
    page = user.get('/')
    assert 'data-floating-notice' in page.text
    assert f'data-nf-cta href="/support?setup={rid}#setup-service"' in page.text
    assert 'data-auto-open="0"' in user.get('/support').text


def test_support_choices_are_available_to_staff_without_service_access(service):
    user, ac, admin, sent, tid, uid = service
    with ac.acc_session() as db:
        db.get(ac.Account, uid).is_owner = False
        db.commit()
    page = user.get('/support')
    assert page.status_code == 200
    assert 'data-support-choice="setup"' in page.text and 'data-support-choice="contact"' in page.text
    assert 'href="/support?setup=eligibility#setup-service"' in page.text
    assert user.get('/support?contact=1').status_code == 200
    assert user.post('/setup-service', data={'nonce':'not-owner'}).status_code == 403
