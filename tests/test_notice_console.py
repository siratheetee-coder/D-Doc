import re
from datetime import timedelta
import pytest
from tests.test_maintenance_notice import env
from tests.test_floating_notice import _admin, _form, _png


@pytest.fixture
def console(env, monkeypatch):
    user, ac = env
    sent = []
    monkeypatch.setattr('app.services.notice_mail.send_in_background', lambda *args: sent.append(args))
    return user, ac, _admin(ac), sent


def test_generic_editor_is_ready_without_the_setup_preset(console):
    _, ac, admin, _ = console
    page = admin.get('/admin-console/notice')
    assert page.status_code == 200
    title = re.search(r'<title>(.*?)</title>', page.text, re.S).group(1)
    assert '<script' not in title
    assert 'id="noticeEditorData"' in page.text and 'id="noticeStartMode"' in page.text
    assert 'ป๊อปอัปกลางจอ' in page.text and 'ทุกบัญชีในโรงเรียน' in page.text
    assert 'name="source_notice_id" value="0"' in page.text
    assert ac.active_notice() is None


def test_edit_retains_image_and_republishes_with_new_dismissal_key(console):
    _, ac, admin, sent = console
    admin.post('/admin-console/notice', data=_form(title='ประกาศอบรมออนไลน์', kind='info', publish='0'),
               files={'image':('poster.png', _png(), 'image/png')})
    with ac.acc_session() as db:
        row = db.query(ac.MaintenanceNotice).one()
        nid, picture = row.id, row.image_url
    page = admin.get(f'/admin-console/notice?edit={nid}')
    assert page.status_code == 200 and 'ประกาศอบรมออนไลน์' in page.text and picture in page.text
    result = admin.post('/admin-console/notice', data=_form(notice_id=nid, source_notice_id=nid,
        title='เปิดรับสมัครอบรม', kind='info', start_mode='now'), follow_redirects=False)
    assert result.status_code == 303 and 'err=' not in result.headers['location']
    first = ac.active_notice()
    assert first['image_url'] == picture and first['title'] == 'เปิดรับสมัครอบรม'
    admin.post('/admin-console/notice', data=_form(notice_id=nid, source_notice_id=nid,
        title='เปิดรับสมัครอบรมรอบใหม่', kind='info', start_mode='now'))
    assert ac.active_notice()['key'] != first['key']
    with ac.acc_session() as db:
        assert db.query(ac.MaintenanceNotice).count() == 1
    assert not sent


def test_copy_reuses_image_without_changing_original(console):
    _, ac, admin, _ = console
    admin.post('/admin-console/notice', data=_form(title='ต้นฉบับ', kind='info'),
               files={'image':('poster.png', _png(), 'image/png')})
    with ac.acc_session() as db:
        source = db.query(ac.MaintenanceNotice).one()
        nid, picture = source.id, source.image_url
    page = admin.get(f'/admin-console/notice?copy={nid}')
    assert page.status_code == 200 and 'name="notice_id" value="0"' in page.text
    admin.post('/admin-console/notice', data=_form(source_notice_id=nid, title='ประกาศครั้งถัดไป',
        kind='info', publish='0', start_mode='now'))
    with ac.acc_session() as db:
        rows = db.query(ac.MaintenanceNotice).order_by(ac.MaintenanceNotice.id).all()
        assert len(rows) == 2 and rows[0].title == 'ต้นฉบับ' and rows[0].active
        assert rows[1].image_url == picture and not rows[1].active


def test_saving_an_edit_as_draft_does_not_unpublish_the_live_notice(console):
    _, ac, admin, _ = console
    admin.post('/admin-console/notice', data=_form(kind='info', title='ประกาศที่กำลังแสดง', start_mode='now'))
    original = ac.active_notice()
    admin.post('/admin-console/notice', data=_form(notice_id=original['id'], title='ฉบับแก้ไขร่าง',
               kind='info', publish='0', start_mode='now'))
    assert ac.active_notice()['title'] == 'ประกาศที่กำลังแสดง'
    with ac.acc_session() as db:
        rows = db.query(ac.MaintenanceNotice).all()
        assert len(rows) == 2
        assert db.get(ac.MaintenanceNotice, original['id']).active
        assert db.query(ac.MaintenanceNotice).filter_by(title='ฉบับแก้ไขร่าง').one().active is False


def test_uploaded_notice_image_is_available_to_console_and_teacher_accounts(console):
    user, ac, admin, _ = console
    from app.main import app
    from fastapi.testclient import TestClient
    admin.post('/admin-console/notice', data=_form(publish='0'), files={'image':('poster.png', _png(), 'image/png')})
    with ac.acc_session() as db:
        picture = db.query(ac.MaintenanceNotice).one().image_url
        owner = db.query(ac.Account).filter_by(username='demo').one()
        db.add(ac.Account(tenant_id=owner.tenant_id, username='image-teacher', display_name='ครู',
            password_hash=ac.hash_password('Test!2569'), active=True, person_id=999))
        db.commit()
    teacher = TestClient(app, raise_server_exceptions=False)
    teacher.post('/login', data={'username':'image-teacher','password':'Test!2569'})
    assert admin.get(picture).status_code == 200
    assert teacher.get(picture).status_code == 200
    from app.services.student_portal import path_ok
    assert path_ok(picture, 'GET') and not path_ok(picture, 'POST')
    assert not path_ok('/notice-media/../../accounts.db', 'GET')


def test_image_can_be_removed_and_console_routes_stay_private(console):
    user, ac, admin, _ = console
    admin.post('/admin-console/notice', data=_form(publish='0'),
               files={'image':('poster.png', _png(), 'image/png')})
    with ac.acc_session() as db:
        nid = db.query(ac.MaintenanceNotice).one().id
    admin.post('/admin-console/notice', data=_form(notice_id=nid, remove_image='1', publish='0'))
    with ac.acc_session() as db:
        assert db.get(ac.MaintenanceNotice, nid).image_url == ''
    assert user.get(f'/admin-console/notice?edit={nid}').status_code == 403
    assert admin.get('/admin-console/notice?copy=999999').status_code == 404


def test_publish_now_and_schedule_are_distinct_and_latest_is_visible(console):
    _, ac, admin, _ = console
    from app.thai_utils import thai_now
    now = thai_now().replace(tzinfo=None)
    admin.post('/admin-console/notice', data=_form(kind='info', title='ประกาศเดิม', start_mode='now',
        start_day='', start_time=''))
    admin.post('/admin-console/notice', data=_form(kind='info', title='ประกาศล่าสุด', start_mode='now'))
    assert ac.active_notice()['title'] == 'ประกาศล่าสุด'
    def be(value): return f'{value.day:02d}/{value.month:02d}/{value.year+543}'
    admin.post('/admin-console/notice', data=_form(kind='info', title='ประกาศวันพรุ่งนี้',
        start_day=be(now+timedelta(days=1)), end_day=be(now+timedelta(days=2)), start_mode='schedule'))
    assert ac.active_notice()['title'] == 'ประกาศล่าสุด'
    assert 'ตั้งเวลาไว้' in admin.get('/admin-console/notice').text
    with ac.acc_session() as db:
        db.add(ac.MaintenanceNotice(kind='maint', title='ปิดปรับปรุงสำคัญ', display_mode='inline', active=True,
            start_at=now+timedelta(hours=1), end_at=now+timedelta(days=1)))
        db.commit()
    assert ac.active_notice()['title'] == 'ปิดปรับปรุงสำคัญ'


def test_cannot_edit_the_contents_of_a_notice_while_email_is_sending(console):
    _, ac, admin, _ = console
    from app.thai_utils import thai_now
    now = thai_now().replace(tzinfo=None)
    with ac.acc_session() as db:
        row = ac.MaintenanceNotice(title='ต้นฉบับกำลังส่ง', active=True, start_at=now,
            end_at=now+timedelta(days=1), email_started_at=now)
        db.add(row);db.commit();nid=row.id
    result = admin.post('/admin-console/notice', data=_form(notice_id=nid, title='เปลี่ยนข้อความ'), follow_redirects=False)
    assert 'err=' in result.headers['location']
    with ac.acc_session() as db:
        assert db.get(ac.MaintenanceNotice, nid).title == 'ต้นฉบับกำลังส่ง'


@pytest.mark.parametrize('mode', ['popup','floating','inline'])
def test_explicit_schedule_does_not_show_early_for_any_display_mode(console, mode):
    _, ac, admin, _ = console
    from app.thai_utils import thai_now
    now = thai_now().replace(tzinfo=None)
    def be(value): return f'{value.day:02d}/{value.month:02d}/{value.year+543}'
    admin.post('/admin-console/notice', data=_form(kind='info', title='ประกาศตั้งเวลา', display_mode=mode,
        start_mode='schedule', start_day=be(now+timedelta(days=1)), end_day=be(now+timedelta(days=2))))
    assert ac.active_notice() is None
    with ac.acc_session() as db:
        row = db.query(ac.MaintenanceNotice).one()
        assert row.display_after == row.start_at
