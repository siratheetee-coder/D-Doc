# -*- coding: utf-8 -*-
"""รีเซ็ตข้อมูลโรงเรียน: ล้างข้อมูล + บัญชีครู เก็บไอดีหลัก/แพ็กเกจ สำรองไว้ก่อน"""
import json
import secrets
import shutil

from app import accounts as ac
from app import tenancy
from app.database import get_data_dir
from app.models import Person


def test_reset_keeps_owner_and_backs_up():
    tok = secrets.token_hex(4)
    tid = ac.provision_tenant(f"รีเซ็ต {tok}", f"r-{tok}", f"r_{tok}", "Passw0rd!x9", max_users=3)
    try:
        s = tenancy.session_for(tid)
        s.add(Person(name="ครูเดิม")); s.commit(); s.close()
        db = ac.acc_session()
        db.add(ac.Account(tenant_id=tid, username=f"t_{tok}", password_hash="x", role="user", is_owner=False))
        db.commit(); db.close()

        r = ac.reset_tenant_data(tid)
        assert r["ok"] and r["removed"] == 1

        s = tenancy.session_for(tid)
        assert s.query(Person).count() == 0
        s.close()
        db = ac.acc_session()
        us = db.query(ac.Account).filter_by(tenant_id=tid).all()
        assert len(us) == 1 and us[0].is_owner and db.get(ac.Tenant, tid)
        db.close()

        b = get_data_dir() / "reset-backups" / r["backup"]
        assert (b / "school.db").exists()
        acc = json.loads((b / "accounts.json").read_text(encoding="utf-8"))
        assert len(acc["accounts"]) == 2
        shutil.rmtree(b, ignore_errors=True)
    finally:
        ac.purge_tenant(tid)


def test_reset_keep_accounts():
    tok = secrets.token_hex(4)
    tid = ac.provision_tenant(f"รีเซ็ตเก็บ {tok}", f"k-{tok}", f"k_{tok}", "Passw0rd!x9", max_users=3)
    try:
        s = tenancy.session_for(tid)
        p = Person(name="ครูเดิม"); s.add(p); s.commit(); pid = p.id; s.close()
        db = ac.acc_session()
        db.add(ac.Account(tenant_id=tid, username=f"t_{tok}", password_hash="x", role="user", is_owner=False, person_id=pid))
        db.commit(); db.close()

        r = ac.reset_tenant_data(tid, keep_accounts=True)
        assert r["ok"] and r["removed"] == 0

        s = tenancy.session_for(tid)
        assert s.query(Person).count() == 0
        s.close()
        db = ac.acc_session()
        us = db.query(ac.Account).filter_by(tenant_id=tid).all()
        assert len(us) == 2 and all(u.person_id is None for u in us)
        db.close()
        shutil.rmtree(get_data_dir() / "reset-backups" / r["backup"], ignore_errors=True)
    finally:
        ac.purge_tenant(tid)
