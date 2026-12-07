"""Publish the approved in-app setup announcement on the application server.

Dry-run by default. Run with the deployed app's Python and --publish to write.
Never sends email or edits school data. Uses the normal shared ORM session.
"""
import argparse
import json
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def publish(db, now, days=30, execute=False):
    from app.accounts import Account, MaintenanceNotice
    from app.services.notice_media import PROMO
    from sqlalchemy import or_
    if not 1 <= days <= 365:
        raise ValueError('ระบุระยะเวลา 1 ถึง 365 วัน')
    current = (db.query(MaintenanceNotice).filter(MaintenanceNotice.active.is_(True),
        MaintenanceNotice.end_at >= now).filter(or_(MaintenanceNotice.display_mode.is_(None),
        MaintenanceNotice.display_mode != 'popup', MaintenanceNotice.start_at <= now))
        .order_by(MaintenanceNotice.start_at).first())
    same = bool(current and current.title == PROMO['title'] and current.items == PROMO['items']
                and current.display_mode == 'popup' and current.image_url == PROMO['image_url'])
    accounts = db.query(Account).filter(Account.active.is_(True), Account.tenant_id.isnot(None)).count()
    result = {'title': PROMO['title'], 'display_mode': 'popup', 'audience': 'all_school_accounts',
        'active_accounts': accounts, 'email': False, 'executed': False,
        'start_at': now.isoformat(), 'end_at': (now+timedelta(days=days)).isoformat()}
    if same:
        return {**result, 'status': 'already_published', 'notice_id': current.id,
                'start_at': current.start_at.isoformat(), 'end_at': current.end_at.isoformat()}
    if current:
        return {**result, 'status': 'blocked_by_existing_notice', 'current_notice_id': current.id,
                'reason': 'มีประกาศอื่นกำลังแสดงอยู่ ไม่เปลี่ยนหรือปิดประกาศเดิมโดยอัตโนมัติ'}
    if not execute:
        return {**result, 'status': 'ready'}
    row = MaintenanceNotice(**PROMO, active=True, start_at=now, end_at=now+timedelta(days=days))
    db.add(row)
    db.commit()
    return {**result, 'status': 'published', 'notice_id': row.id, 'executed': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--publish', action='store_true')
    parser.add_argument('--days', type=int, default=30)
    args = parser.parse_args()
    # Fail closed if run from an undeployed checkout; never create a replacement database.
    if not (ROOT/'data'/'accounts.db').is_file():
        parser.error('ไม่พบฐานข้อมูลบัญชีของแอป ให้รันบนเซิร์ฟเวอร์ในโฟลเดอร์ที่ใช้งานจริง')
    from app.accounts import acc_session
    from app.thai_utils import thai_now
    with acc_session() as db:
        result = publish(db, thai_now().replace(tzinfo=None), args.days, args.publish)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result['status'] == 'blocked_by_existing_notice' else 0


if __name__ == '__main__':
    raise SystemExit(main())
