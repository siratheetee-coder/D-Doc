from datetime import datetime, timedelta
from fastapi.testclient import TestClient
from tests.test_maintenance_notice import env


def _notice(ac):
    from app.services.notice_media import PROMO
    with ac.acc_session() as db:
        db.add(ac.MaintenanceNotice(**PROMO, active=True, start_at=datetime.now()-timedelta(minutes=1),
                                   end_at=datetime.now()+timedelta(days=30)))
        db.commit()


def test_unassigned_teacher_sees_popup_without_access_to_setup_request(env):
    owner, ac = env
    from app.main import app
    with ac.acc_session() as db:
        tid = db.query(ac.Account).filter_by(username='demo').one().tenant_id
        db.add(ac.Account(tenant_id=tid, username='notice-teacher', display_name='ครูทั่วไป',
            password_hash=ac.hash_password('Test!2569'), active=True, is_owner=False))
        db.commit()
    _notice(ac)
    teacher = TestClient(app, raise_server_exceptions=False)
    teacher.post('/login', data={'username':'notice-teacher', 'password':'Test!2569'})
    page = teacher.get('/')
    assert 'data-popup="1"' in page.text and 'data-auto-open="1"' in page.text
    assert 'data-nf-read-only' in page.text and 'ไอดีหลักของโรงเรียนเป็นผู้ส่งคำขอ' in page.text
    assert teacher.post('/setup-service', data={'nonce':'teacher'}).status_code == 403


def test_student_template_has_read_only_announcement(env):
    user, ac = env
    from app.templating import templates
    from starlette.requests import Request
    _notice(ac)
    with ac.acc_session() as db:
        owner = db.query(ac.Account).filter_by(username='demo').one()
        student = ac.Account(tenant_id=owner.tenant_id, username='notice-student', display_name='นักเรียน',
            password_hash=ac.hash_password('Test!2569'), active=True, student_id=999)
        db.add(student); db.commit()
        uid, tid = student.id, student.tenant_id
    request = Request({'type':'http', 'path':'/student', 'scheme':'http', 'server':('testserver',80),
        'query_string':b'', 'headers':[], 'session':{'uid':uid,'tid':tid,'student_id':999}})
    response = templates.TemplateResponse('student_home.html', {'request':request, 'school':None,
        'name':'นักเรียน', 'off':True, 'tab':'home', 'acad':False})
    html = response.body.decode()
    assert 'data-popup="1"' in html and 'data-auto-open="1"' in html
    assert 'data-nf-read-only' in html and 'data-nf-cta href="/checkout"' not in html


def test_publication_dry_run_and_idempotent_commit(env):
    _, ac = env
    from tools.publish_setup_notice import publish
    from app.thai_utils import thai_now
    now = thai_now().replace(tzinfo=None)
    with ac.acc_session() as db:
        assert publish(db, now)['status'] == 'ready'
        assert db.query(ac.MaintenanceNotice).count() == 0
        first = publish(db, now, execute=True)
        second = publish(db, now, execute=True)
        assert first['status'] == 'published' and second['status'] == 'already_published'
        assert first['notice_id'] == second['notice_id'] and db.query(ac.MaintenanceNotice).count() == 1
        assert not first['email']


def test_publication_does_not_hide_an_existing_announcement(env):
    _, ac = env
    from tools.publish_setup_notice import publish
    from app.thai_utils import thai_now
    now = thai_now().replace(tzinfo=None)
    with ac.acc_session() as db:
        row = ac.MaintenanceNotice(title='ประกาศระบบเดิม', active=True, start_at=now-timedelta(days=1),
                                   end_at=now+timedelta(days=1), display_mode='inline')
        db.add(row);db.commit()
        assert publish(db, now, execute=True)['status'] == 'blocked_by_existing_notice'
        assert row.active and db.query(ac.MaintenanceNotice).count() == 1
