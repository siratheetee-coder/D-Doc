from tests.test_subsidy import env


def test_asset_split_preview_does_not_reserve_numbers_and_confirm_preserves_total(env):
    import app.tenancy as tn
    from app.models import Asset, AssetNumberUsed
    with tn.session_for(next(iter(tn._engines))) as db:
        a = Asset(name="โต๊ะทดสอบ", asset_code="TEST-0001/2570", quantity=3,
                  cost=100, location="ห้องเดิม", custodian="ครูเดิม")
        db.add(a)
        db.commit()
        aid = a.id
        before = db.query(AssetNumberUsed).count()
        r = env.get(f"/assets/{aid}/split")
        assert r.status_code == 200 and "TEST-0002/2570" in r.text
        assert db.query(AssetNumberUsed).count() == before
    r = env.post(f"/assets/{aid}/split", data={"split_cost": "100", "cost_mode": "total", "copy_details": "no"}, follow_redirects=False)
    assert r.status_code == 303
    with tn.session_for(next(iter(tn._engines))) as db:
        rows = db.query(Asset).filter(Asset.asset_code.like("TEST-%")).all()
        assert len(rows) == 3 and all(x.quantity == 1 for x in rows)
        assert round(sum(x.cost for x in rows), 2) == 100
        assert all(not x.custodian for x in rows if x.id != aid)


def test_asset_import_revalidates_edits_defaults_and_current_duplicates(env):
    import app.tenancy as tn
    from app.models import Asset
    rows = [dict(name="ตู้ทดสอบนำเข้า", asset_code="IMP-1", cost=100, quantity=2,
                 useful_life=7, acquired_date="05/10/2569", file_total=150),
            dict(name="แถวที่ผิด", asset_code="IMP-2", cost="nan", quantity=-1)]
    r = env.post("/assets/import/review", json={"rows": rows})
    assert r.status_code == 200
    assert r.json()["ok"] == 1 and r.json()["bad"] == 1
    assert r.json()["rows"][0]["acquired_date"] == "2026-10-05"
    r = env.post("/assets/import/review", json={"rows": rows[:1], "life_mode": "uniform",
                                               "default_life": 5, "cost_mode": "total"})
    assert r.json()["total_cost"] == 150
    assert r.json()["rows"][0]["cost"] == 75 and r.json()["rows"][0]["useful_life"] == 5
    # Another user takes the first number after preview. Confirm imports only the remaining valid row.
    with tn.session_for(next(iter(tn._engines))) as db:
        db.add(Asset(name="แทรกระหว่างรอยืนยัน", asset_code="IMP-1"))
        db.commit()
    import json
    rows[1].update(cost=25, quantity=1)
    result = env.post("/assets/import/confirm", data={"payload": json.dumps(rows)}, follow_redirects=False)
    assert result.status_code == 303 and "imported=1" in result.headers["location"]
    with tn.session_for(next(iter(tn._engines))) as db:
        assert db.query(Asset).filter_by(asset_code="IMP-1").count() == 1
        assert db.query(Asset).filter_by(asset_code="IMP-2").one().cost == 25
