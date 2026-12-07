from datetime import datetime, timedelta
from tests.test_setup_service import service, create
from tests.test_maintenance_notice import env


def _published(ac):
    from app.services.notice_media import PROMO
    with ac.acc_session() as db:
        n = ac.MaintenanceNotice(**PROMO, active=True,
            start_at=datetime.now()-timedelta(minutes=1), end_at=datetime.now()+timedelta(days=1))
        db.add(n)
        db.commit()


def test_popup_eligibility_request_state_and_coordinator_permissions(service):
    user, ac, admin, sent, tid, uid = service
    _published(ac)
    page = user.get('/')
    assert 'data-popup="1"' in page.text and 'data-auto-open="1"' in page.text
    assert 'data-open-announcement' in page.text and 'รับบริการฟรี' in page.text
    assert 'setup-onboarding.png' in page.text
    with ac.acc_session() as db:
        db.get(ac.Tenant, tid).modules = 'finance'
        db.commit()
    page = user.get('/')
    assert 'data-nf-cta href="/checkout"' in page.text and 'ดูแพ็กเกจ' in page.text
    with ac.acc_session() as db:
        db.get(ac.Tenant, tid).modules = ','.join(ac.MODULE_KEYS)
        db.commit()
    rid, _ = create(service)
    page = user.get('/')
    assert f'data-nf-cta href="/support?setup={rid}#setup-service"' in page.text
    assert 'ติดตามคำขอ' in page.text
    assert 'data-auto-open="0"' in user.get('/support').text
    assert 'data-auto-open="0"' in user.get(f'/support?setup={rid}').text


def test_popup_respects_schedule_and_never_sends_mail_on_read(service):
    user, ac, admin, sent, tid, uid = service
    _published(ac)
    assert 'data-popup="1"' in user.get('/').text
    assert not sent
    with ac.acc_session() as db:
        n = db.query(ac.MaintenanceNotice).one()
        n.start_at = datetime.now()+timedelta(days=1)
        n.end_at = datetime.now()+timedelta(days=2)
        db.commit()
    assert 'data-popup="1"' not in user.get('/').text
    with ac.acc_session() as db:
        n = db.query(ac.MaintenanceNotice).one()
        n.start_at = datetime.now()-timedelta(days=2)
        n.end_at = datetime.now()-timedelta(days=1)
        db.commit()
    assert 'data-popup="1"' not in user.get('/').text
    assert not sent
