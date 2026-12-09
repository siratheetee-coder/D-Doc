from tests.test_subsidy import db, env
from datetime import datetime
import pytest
from app.models import AccountItem, FinanceAccount, FinanceTxn, FundBorrow
from app.services import fund_borrow as fb


def seed(db):
    a = FinanceAccount(name='เงินอุดหนุน'); b = FinanceAccount(name='เรียนฟรี 15 ปี'); db.add_all([a, b]); db.flush()
    act = AccountItem(account_id=a.id, fiscal_year=2570, name='กิจกรรมพัฒนาผู้เรียน')
    eq = AccountItem(account_id=a.id, fiscal_year=2570, name='ค่าอุปกรณ์การเรียน')
    db.add_all([act, eq]); db.commit()
    return a, b, act, eq


def _bal(db, aid, iid):
    q = db.query(FinanceTxn).filter_by(account_id=aid, item_id=iid)
    return round(sum(t.amount if t.kind == 'in' else -t.amount for t in q), 2)


def test_borrow_between_items_and_partial_return(db):
    a, _, act, eq = seed(db)
    b = fb.create(db, fiscal_year=2570, from_account_id=a.id, from_item_id=act.id, to_account_id=a.id,
                  to_item_id=eq.id, amount=5000, date=datetime(2026, 11, 1), memo_no='5/2569', purpose='อุปกรณ์การเรียน')
    db.commit()
    assert _bal(db, a.id, act.id) == -5000 and _bal(db, a.id, eq.id) == 5000
    assert all(t.no_count for t in db.query(FinanceTxn))          # ไม่นับเป็นรายรับ-รายจ่าย
    out = db.query(FinanceTxn).filter_by(kind='out').one()
    assert 'ยืมเงิน' in out.note and 'ค่าอุปกรณ์การเรียน' in out.note
    fb.add_return(db, b, amount=2000, date=datetime(2026, 12, 1)); db.commit()
    assert fb.remaining(b) == 3000 and _bal(db, a.id, act.id) == -3000
    with pytest.raises(ValueError):
        fb.add_return(db, b, amount=3000.5, date=None)
    fb.add_return(db, b, amount=3000, date=None); db.commit()
    assert fb.remaining(b) == 0 and _bal(db, a.id, act.id) == 0 and _bal(db, a.id, eq.id) == 0
    assert fb.outstanding(db) == []
    fb.delete_return(db, b.returns[-1]); db.commit(); db.refresh(b)
    assert fb.remaining(b) == 3000
    fb.delete(db, b); db.commit()
    assert db.query(FinanceTxn).count() == 0


def test_borrow_across_accounts_and_same_fund_rejected(db):
    a, b2, act, _ = seed(db)
    b = fb.create(db, fiscal_year=2570, from_account_id=a.id, from_item_id=act.id, to_account_id=b2.id,
                  to_item_id=None, amount=100, date=None); db.commit()
    assert _bal(db, b2.id, None) == 100
    with pytest.raises(ValueError):
        fb.create(db, fiscal_year=2570, from_account_id=a.id, from_item_id=act.id, to_account_id=a.id,
                  to_item_id=act.id, amount=1, date=None)
    with pytest.raises(ValueError):
        fb.create(db, fiscal_year=2570, from_account_id=a.id, from_item_id=None, to_account_id=b2.id,
                  to_item_id=None, amount=0, date=None)
    assert fb.render(db, __import__('app.routers.pages', fromlist=['get_school']).get_school(db), b).endswith('.docx')


def test_fund_borrow_routes(env):
    page = env.get('/finance/fund-borrow?year=2570')
    assert page.status_code == 200 and 'ยืมเงินระหว่างหมวด' in page.text


def test_fund_borrow_from_ledger_dialog(env):
    import app.tenancy as tn
    env.get('/finance/accounts')
    with tn.session_for(next(iter(tn._engines))) as s:
        x = FinanceAccount(name='บัญชีทดสอบยืม'); y = FinanceAccount(name='บัญชีทดสอบให้ยืม')
        s.add_all([x, y]); s.commit(); a1, a2 = y.id, x.id
    led = env.get(f'/finance/accounts/{a1}?year=2570')
    assert led.status_code == 200 and 'data-fb-open="new"' in led.text and 'id="fbDlg"' in led.text
    r = env.post('/finance/fund-borrow', data={'fiscal_year': '2570', 'from_account_id': str(a1), 'to_account_id': str(a2),
                                               'amount': '1500', 'date': '01/12/2569', 'back': f'/finance/accounts/{a1}'},
                 follow_redirects=False)
    loc = r.headers['location']
    assert loc.startswith(f'/finance/accounts/{a1}?year=2570') and '&fb=' in loc and 'fbmsg=' in loc
    led = env.get(f'/finance/accounts/{a1}?year=2570')
    assert 'fb-row-pill' in led.text and 'ค้างคืน 1 รายการ' in led.text
    # back ที่ไม่ใช่หน้าทะเบียนคุมเงิน กลับไปหน้ารวมตามเดิม
    bad = env.post('/finance/fund-borrow', data={'fiscal_year': '2570', 'from_account_id': str(a1), 'to_account_id': str(a1),
                                                 'amount': '1', 'back': 'https://evil.example'}, follow_redirects=False)
    assert bad.headers['location'].startswith('/finance/fund-borrow?')


def test_asset_bulk_delete(env):
    import app.tenancy as tn
    from app.models import Asset
    env.get('/assets')
    with tn.session_for(next(iter(tn._engines))) as s:
        ids = [a.id for a in s.query(Asset).limit(3)]
        total = s.query(Asset).count()
    page = env.get('/assets')
    assert 'id="ahBulk"' in page.text and 'ah-pick' in page.text
    r = env.post('/assets/bulk-delete', data={'ids': [str(i) for i in ids[:2]]}, follow_redirects=False)
    assert r.headers['location'] == '/assets?deleted=2'
    with tn.session_for(next(iter(tn._engines))) as s:
        assert s.query(Asset).count() == total - 2 and s.get(Asset, ids[2])


def test_borrow_remark_goes_to_both_ledgers(db):
    a, _, act, eq = seed(db)
    b = fb.create(db, fiscal_year=2570, from_account_id=a.id, from_item_id=act.id, to_account_id=a.id,
                  to_item_id=eq.id, amount=100, date=datetime(2026, 11, 1), note='รอโอนงวด 2')
    db.commit()
    assert [t.remark for t in db.query(FinanceTxn)] == ['รอโอนงวด 2', 'รอโอนงวด 2']
    fb.add_return(db, b, amount=100, date=None, note='คืนครบ'); db.commit()
    assert db.query(FinanceTxn).filter_by(remark='คืนครบ').count() == 2
