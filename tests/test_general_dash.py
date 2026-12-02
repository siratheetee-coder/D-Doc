"""หน้าภาพรวมงานบริหารทั่วไป: เปิดได้ เมนูข้างครบ 6 เมนู"""
from tests.test_subsidy import env  # noqa: F401  (fixture)


def test_general_overview_page(env):
    r = env.get("/general")
    assert r.status_code == 200
    for t in ("ภาพรวมงานบริหารทั่วไป", "เช็กเข้าแถวแล้ว", "นักเรียนที่ต้องติดตาม", "รับฝากวันนี้",
              "ทัศนศึกษาที่ต้องทำต่อ", "งานที่ต้องจัดการ", "สรุปเข้าแถววันนี้"):
        assert t in r.text
    for href in ('href="/general/arrival/stats"', 'href="/general/behavior"', 'href="/general/trips"'):
        assert href in r.text


def test_avatar_kind():
    from app.templating import templates
    t = templates.env.from_string('{% from "_avatar.html" import stu_kind %}'
                                  '{{ stu_kind("M","") }} {{ stu_kind("","เด็กหญิงมาลี") }} {{ stu_kind("","สมมุติ") }}')
    assert t.render().split() == ["boy", "girl", "kid"]


def test_assembly_and_stats_pages(env):
    r = env.get("/general/assembly")
    assert r.status_code == 200
    s = env.get("/general/arrival/stats")
    assert s.status_code == 200
    for t in ("อัตรามาเข้าแถว", "สรุปรายห้อง", "นักเรียนที่ควรติดตาม", "แนวโน้มรายวัน"):
        assert t in s.text
