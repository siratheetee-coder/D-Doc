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
