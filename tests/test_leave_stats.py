"""ลาครึ่งวัน + สถิติการลาครึ่งปี (ลาป่วย+ลากิจ นับครั้งและวัน)"""
from datetime import date, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.models import Base, LeaveRecord, Person, School
from app.services.leave_stats import half_period, leave_stats


@pytest.mark.parametrize("d,a,b", [
    (date(2026, 10, 1), date(2026, 10, 1), date(2027, 3, 31)),
    (date(2027, 3, 31), date(2026, 10, 1), date(2027, 3, 31)),
    (date(2027, 4, 1), date(2027, 4, 1), date(2027, 9, 30)),
    (date(2027, 9, 30), date(2027, 4, 1), date(2027, 9, 30)),
])
def test_half_period(d, a, b):
    assert half_period(d) == (a, b)


@pytest.fixture
def db():
    e = create_engine("sqlite://")
    Base.metadata.create_all(e)
    s = sessionmaker(bind=e)()
    s.add(School(name="ส", leave_times_limit=6)); s.add(Person(id=1, name="ครู"))
    s.commit()
    yield s
    s.close()


def _rec(db, t, d, days):
    db.add(LeaveRecord(person_id=1, year=2570, leave_type=t, start_date=d, end_date=d, days=days))


def test_half_day_counts_one_time_each(db):
    _rec(db, "sick", datetime(2026, 11, 3), 0.5)
    _rec(db, "sick", datetime(2026, 11, 17), 0.5)
    _rec(db, "vacation", datetime(2026, 11, 20), 3)          # ลาพักผ่อนไม่นับ
    _rec(db, "personal", datetime(2026, 9, 30), 1)           # คนละรอบ
    db.commit()
    s = leave_stats(db, 1, on=date(2026, 12, 1))
    assert (s["times"], s["days"], s["level"]) == (2, 1.0, "ok")


def test_warn_levels(db):
    for i in range(6):
        _rec(db, "personal", datetime(2027, 5, 1 + i), 1)
    db.commit()
    assert leave_stats(db, 1, on=date(2027, 6, 1))["level"] == "near"
    s = leave_stats(db, 1, on=date(2027, 6, 1), extra=0.5)    # ใบที่ 7 กำลังพิจารณา
    assert s["times"] == 7 and s["times_level"] == "over" and s["with_current"]
    assert leave_stats(db, 1, on=date(2027, 6, 1), times_limit=10)["level"] == "ok"


def test_pending_requests_counted(db):
    from app.models import LeaveRequest
    db.add(LeaveRequest(id=5, person_id=1, leave_type="ลาป่วย", start_date=date(2026, 11, 3),
                        end_date=date(2026, 11, 3), days=0.5, half_day="am", status="pending"))
    db.add(LeaveRequest(id=6, person_id=1, leave_type="ลาป่วย", start_date=date(2026, 11, 4),
                        end_date=date(2026, 11, 4), days=1, status="rejected"))
    db.commit()
    s = leave_stats(db, 1, on=date(2026, 12, 1))
    assert (s["times"], s["days"], s["pending"]) == (1, 0.5, 1)
    assert leave_stats(db, 1, on=date(2026, 12, 1), extra=0.5, exclude_req=5)["times"] == 1
