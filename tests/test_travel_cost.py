"""ค่าใช้จ่ายขอไปราชการแยกรายการ + นับวันลาแบบวันทำการ"""
from datetime import date

from app.services.leave_stats import count_leave_days
from app.services.travel_cost import legacy_fields, parse_form


def test_private_car_auto_amount_and_total():
    p = parse_form({"c_allow": "1", "c_allow_days": "2", "c_allow_amount": "480",
                    "c_car": "1", "c_car_plate": "กข 1234", "c_car_km": "200"})
    assert p["items"]["car"]["amount"] == 800 and p["total"] == 1280 and not p["err"]
    lf = legacy_fields(p)
    assert lf["cost_types"] == "ค่าเบี้ยเลี้ยง,รถยนต์ส่วนตัว" and lf["car_plate"] == "กข 1234"
    assert lf["budget"] == 1280 and lf["budget_words"]


def test_motorcycle_rate_and_required_plate():
    p = parse_form({"c_car": "1", "c_car_kind": "moto", "c_car_km": "100"})
    assert p["items"]["car"]["amount"] == 200 and p["err"]


def test_unchecked_items_ignored():
    p = parse_form({"c_hotel_amount": "900", "c_fuel": "1", "c_fuel_plate": "กค 99", "c_fuel_amount": "300"})
    assert list(p["items"]) == ["fuel"] and p["total"] == 300


def test_leave_days_workdays_vs_calendar():
    # 4 ถึง 8 ธ.ค. 2569 (2026): ศุกร์ เสาร์ อาทิตย์ จันทร์(ชดเชย 5 ธ.ค.) อังคาร
    r = count_leave_days(date(2026, 12, 4), date(2026, 12, 8), "ลากิจส่วนตัว")
    assert r["workday_rule"] and r["calendar"] == 5 and r["days"] < 5
    assert count_leave_days(date(2026, 12, 4), date(2026, 12, 8), "ลาคลอดบุตร")["days"] == 5
    assert count_leave_days(date(2026, 12, 4), None, "ลาป่วย", "am")["days"] == 0.5
