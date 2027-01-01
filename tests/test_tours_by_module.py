# -*- coding: utf-8 -*-
"""ป้ายสอนใช้งานแยกตามงาน: เห็นเฉพาะงานที่ทำได้ ขึ้นเองครั้งเดียวต่อบัญชี และทัวร์อาหารกลางวันเริ่มที่ขั้นที่ยังไม่ทำ"""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.accounts as ac
from app.main import app
from app.models import LunchHireRound, LunchProgram, TourProgress
from app.routers.lunch import OPERATE_MODES, _current_academic_year
from app.routers.tours import TOURS
from app.tenancy import session_for

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"
PW = "Tesla8812x"


@pytest.fixture
def clean():
    def wipe():
        with session_for(1) as s:
            for p in s.query(LunchProgram).filter(LunchProgram.note == "tourtest"):
                s.delete(p)
            s.query(TourProgress).delete()
            s.commit()
    wipe()
    yield
    wipe()


@pytest.fixture
def sub(clean):
    """ไอดีย่อยที่กำหนดสิทธิ์งานได้"""
    made = []

    def make(name, **kw):
        db = ac.acc_session()
        try:
            owner = db.query(ac.Account).filter_by(username="tester").first()
            a = ac.Account(tenant_id=1, username=name, password_hash=owner.password_hash, display_name=name,
                           role=owner.role, is_owner=False, welcomed=True, **kw)
            db.add(a)
            db.commit()
            made.append(a.id)
        finally:
            db.close()
        return login(name)
    yield make
    db = ac.acc_session()
    try:
        db.query(ac.Account).filter(ac.Account.id.in_(made)).delete(synchronize_session=False)
        db.commit()
    finally:
        db.close()


def login(user):
    c = TestClient(app)
    r = c.post("/login", data={"username": user, "password": PW}, follow_redirects=False)
    assert r.status_code == 303, r.text[:200]
    return c


def test_owner_sees_every_tour(clean):
    # ยกเว้นทัวร์ที่ต้องผูกกับรายชื่อครู (ส่งแผนการสอน) บัญชีที่ไม่ได้ผูกส่งแผนไม่ได้
    assert set(login("tester").get("/me/tour").json()["allow"]) == {t["id"] for t in TOURS if t.get("who") != "person" and t["mod"] != "director"}


def test_sub_account_sees_only_its_own_modules(sub):
    j = sub("tourlunch", modules="lunch").get("/me/tour?mod=finance").json()
    mods = {t["mod"] for t in TOURS if t["id"] in j["allow"]}
    assert mods == {"lunch", "general", None}          # บริหารทั่วไปใช้ฟรีทุกงาน
    assert "school_setup" not in j["allow"]          # หน้าตั้งค่าเป็นของไอดีหลัก
    assert "leave_mobile" in j["allow"]


def test_view_only_director_is_not_offered_tasks(sub):
    c = sub("tourboss", is_director=True, modules="")
    j = c.get("/me/tour?mod=lunch").json()
    assert set(j["allow"]) == DIR_ALL | {"acad_visit"} and "lunch" not in j
    # ผอ. ดูอย่างเดียว ส่งใบลาและขอไปราชการในระบบไม่ได้ จึงไม่ชวน
    assert c.post("/me/leave", data={}).status_code == 403 and c.post("/me/travel", data={}).status_code == 403


def test_seen_is_remembered_per_account_and_module(clean):
    c = login("tester")
    assert c.get("/me/tour").json()["seen"] == []
    for _ in range(2):
        assert c.post("/me/tour", json={"seen": "lunch"}).json()["ok"]
    j = login("tester").get("/me/tour").json()        # เครื่องอื่นของบัญชีเดียวกัน
    assert j["seen"] == ["lunch"] and j["tours"] == {}
    assert c.post("/me/tour", json={"seen": "nope"}).status_code == 400


def test_lunch_tour_continues_from_what_is_done(clean):
    c = login("tester")
    state = lambda: c.get("/me/tour?mod=lunch").json()["lunch"]
    assert state()["person"] == {"at": "project"}
    with session_for(1) as s:
        old = LunchProgram(year=_current_academic_year() - 1, operate_mode="person", note="tourtest")
        p = LunchProgram(year=_current_academic_year(), operate_mode="person", note="tourtest")
        s.add_all([old, p]); s.commit(); pid = p.id
    assert state()["person"] == {"at": "round", "pid": pid}      # ปีเก่าไม่นับ
    with session_for(1) as s:
        r = LunchHireRound(program_id=pid, seq=1); s.add(r); s.commit(); rid = r.id
    assert state()["person"] == {"at": "plan", "pid": pid, "rid": rid}
    assert state()["ingredient"] == {"at": "project"}            # รูปแบบอื่นไม่ปนกัน
    with session_for(1) as s:
        s.get(LunchHireRound, rid).status = "จ่ายแล้ว"; s.commit()
    assert state()["person"] == {"at": "round", "pid": pid}      # ปิดรอบแล้ว พาสร้างรอบใหม่


def test_every_lunch_mode_has_its_own_tour():
    js = (STATIC / "tours-lunch.js").read_text(encoding="utf-8")
    ids = set(re.findall(r"T\.(lunch_\w+) = ", js))
    assert ids == {"lunch_" + m for m in OPERATE_MODES} == {t["id"] for t in TOURS if t["mod"] == "lunch"}


def test_page_tells_the_player_which_module_it_is_in(clean):
    c = login("tester")
    assert 'data-mod="lunch"' in c.get("/lunch").text
    assert 'data-mod=""' in c.get("/tours").text


ACAD_STAFF = {"acad_setup", "acad_timetable", "acad_check", "acad_sub", "acad_visit"}
ACAD_ALL = {t["id"] for t in TOURS if t["mod"] == "academic"}


def test_academic_tours_by_role(sub):
    staff = sub("touracad", modules="academic").get("/me/tour?mod=academic").json()
    assert ACAD_ALL & set(staff["allow"]) == ACAD_ALL - {"acad_plan"}
    assert staff["academic"] is not None and staff["mods"] == ["academic"]
    # ครู: ไม่เห็นงานของฝ่ายวิชาการ และไม่ได้สถานะการตั้งค่าของโรงเรียน
    teacher = sub("tourkru", modules="academic", person_id=1).get("/me/tour?mod=academic").json()
    assert ACAD_ALL & set(teacher["allow"]) == ACAD_ALL - ACAD_STAFF
    assert "academic" not in teacher
    # ผอ. ดูได้อย่างเดียว ยกเว้นบันทึกนิเทศที่ระบบให้ ผอ. กรอกได้
    c = sub("tourboss", modules="academic", is_director=True)
    assert ACAD_ALL & set(c.get("/me/tour?mod=academic").json()["allow"]) == {"acad_visit"}
    r = c.post("/academic/supervision-form/save", data={"person_id": 1, "score_1": 5}, follow_redirects=False)
    assert r.status_code == 303 and "supervision-form?edit=" in r.headers["location"]


def test_academic_state_points_at_first_undone_step(monkeypatch):
    from datetime import datetime

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.models import AcadClass, AcadStudent, AcadSubject, AcadTeaching, AcadYearSetting, Base, Person
    from app.routers.academic import _acad_year
    from app.routers.tours import acad_state
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    y = _acad_year(s)

    def at(owner=False):
        s.flush()
        s.expire_all()
        return acad_state(s, 1, owner)
    assert at() == {"at": "calendar"}
    d = datetime(y - 543, 5, 16)
    s.add(AcadYearSetting(year=y, t1_start=d, t1_end=d, t2_start=d, t2_end=d))
    assert at() == {"at": "classes"}
    p, k, baby = Person(name="ครู"), AcadClass(year=y, level="ป.6"), AcadClass(year=y, level="อ.2")
    s.add_all([p, k, baby])
    s.flush()
    s.add(AcadStudent(class_id=baby.id, name="ข"))
    assert at() == {"at": "roster", "cid": k.id}
    s.add(AcadStudent(class_id=k.id, name="ก"))
    assert at() == {"at": "subjects", "lv": "ป.6"}      # อนุบาลไม่ต้องมีรายวิชา
    sb = AcadSubject(year=y, level="ป.6", name="ไทย")
    s.add(sb)
    assert at() == {"at": "assign"}
    s.add(AcadTeaching(class_id=k.id, subject_id=sb.id, teacher_id=p.id))
    monkeypatch.setattr(ac, "list_teacher_accounts", lambda tid: [])
    assert at() == {} and at(owner=True) == {"at": "accounts"}


def test_academic_tour_script_matches_the_list():
    js = (STATIC / "tours-academic.js").read_text(encoding="utf-8")
    assert set(re.findall(r"add\('(acad_\w+)'", js)) == ACAD_ALL
    # จุดเริ่มที่ acad_state บอก ต้องมีในทัวร์ครบ
    assert set(re.findall(r"key: '(\w+)'", js)) == {"calendar", "classes", "roster", "subjects", "assign", "accounts"}


DIR_ALL = {t["id"] for t in TOURS if t["mod"] == "director"}


ADMIN_ALL = {t["id"] for t in TOURS if t["mod"] == "admin"}


def test_admin_tours_by_role(sub):
    clerk = sub("touradm", modules="admin").get("/me/tour?mod=admin").json()
    assert {t["id"] for t in TOURS if t["id"] in clerk["allow"] and t["mod"] not in (None, "general")} == ADMIN_ALL
    assert "letter_mine" not in clerk["allow"]           # ไม่ได้ผูกกับรายชื่อครู ไม่มีหนังสือเวียนถึงตัวเอง
    teacher = sub("tourkru", modules="", person_id=1).get("/me/tour").json()
    assert "letter_mine" in teacher["allow"] and not ADMIN_ALL & set(teacher["allow"])
    boss = sub("tourboss", modules="admin", is_director=True).get("/me/tour?mod=admin").json()
    assert not ADMIN_ALL & set(boss["allow"])


def test_admin_tour_script_matches_the_list():
    js = (STATIC / "tours-admin.js").read_text(encoding="utf-8")
    assert set(re.findall(r"(?:add|doc)\('(adm_\w+)'", js)) == ADMIN_ALL
    assert "T.letter_mine = " in js


def test_admin_page_loads_the_admin_tours(clean):
    html = login("tester").get("/admin").text
    assert 'data-mod="admin"' in html
    assert html.index("tours-admin.js") < html.index("/static/tour.js")


HR_ALL = {t["id"] for t in TOURS if t["mod"] == "hr"}


def test_hr_tours_by_role(sub):
    clerk = sub("tourhr", modules="hr").get("/me/tour?mod=hr").json()
    assert {t["id"] for t in TOURS if t["id"] in clerk["allow"] and t["mod"] not in (None, "general")} == HR_ALL
    assert "travel_mine" not in clerk["allow"]           # ไม่ได้ผูกกับรายชื่อครู ส่งคำขอของตัวเองไม่ได้
    teacher = sub("tourkru", modules="", person_id=1).get("/me/tour").json()
    assert "travel_mine" in teacher["allow"] and not HR_ALL & set(teacher["allow"])
    boss = sub("tourboss", modules="hr", is_director=True).get("/me/tour?mod=hr").json()
    assert not HR_ALL & set(boss["allow"])


def test_hr_tour_script_matches_the_list(clean):
    js = (STATIC / "tours-hr.js").read_text(encoding="utf-8")
    assert set(re.findall(r"(?:add|review)\('(hr_\w+)'", js)) == HR_ALL
    assert "T.travel_mine = " in js
    html = login("tester").get("/hr").text
    assert 'data-mod="hr"' in html
    assert html.index("tours-hr.js") < html.index("/static/tour.js")


GEN_ALL = {t["id"] for t in TOURS if t["mod"] == "general"}
GEN_TEACHER = {"gen_line", "gen_score", "gen_save"}


def test_general_tours_by_role(sub):
    """บริหารทั่วไปใช้ฟรี สิทธิ์จึงดูจากหน้าเริ่ม ไม่ใช่งานที่ซื้อ"""
    def got(client):
        return set(client.get("/me/tour?mod=general").json()["allow"]) & GEN_ALL
    assert got(login("tester")) == GEN_ALL
    assert got(sub("tourgen", modules="lunch")) == GEN_ALL
    assert got(sub("tourgacad", modules="academic")) == GEN_ALL - {"gen_stat", "gen_trip"}   # หน้าสถิติและทัศนศึกษาไม่เปิดให้ฝ่ายวิชาการอย่างเดียว
    assert got(sub("tourgkru", modules="academic", person_id=1)) == GEN_TEACHER
    assert not got(sub("tourgboss", modules="lunch", is_director=True))


def test_general_card_opens_once_and_pages_load_it(clean):
    c = login("tester")
    html = c.get("/general/assembly").text
    assert 'data-mod="general"' in html
    assert html.index("tours-general.js") < html.index("/static/tour.js")
    assert c.post("/me/tour", json={"seen": "general"}).json()["ok"]
    assert "general" in c.get("/me/tour").json()["seen"]
    js = (STATIC / "tours-general.js").read_text(encoding="utf-8")
    assert set(re.findall(r"add\('(gen_\w+)'", js)) == GEN_ALL


def test_director_tours_only_for_the_approver(sub):
    def got(client):
        return set(client.get("/me/tour?mod=director").json()["allow"]) & DIR_ALL
    assert not got(sub("tourkru", modules="academic", person_id=1))
    c = sub("tourboss", modules="", is_director=True)
    assert got(c) == DIR_ALL
    for path in ("/", "/approvals"):                       # หน้าหลักและกล่องรออนุมัติขึ้นการ์ดของ ผอ.
        html = c.get(path).text
        assert 'data-mod="director"' in html
        assert html.index("tours-director.js") < html.index("/static/tour.js")
    assert c.post("/me/tour", json={"seen": "director"}).json()["ok"]
    assert "tours-director.js" not in login("tester").get("/").text
    js = (STATIC / "tours-director.js").read_text(encoding="utf-8")
    assert set(re.findall(r"(?:add|review)\('(dir_\w+)'", js)) == DIR_ALL


def test_director_tour_is_hidden_when_the_school_lacks_the_module(sub, monkeypatch):
    c = sub("tourboss", modules="", is_director=True)
    monkeypatch.setattr(ac, "can_use_module", lambda tid, mod: mod == "hr")
    assert set(c.get("/me/tour").json()["allow"]) & DIR_ALL == {"dir_sign", "dir_docs", "dir_many", "dir_leave", "dir_travel"}


def test_kinder_homeroom_teacher_sees_own_room(sub):
    """ครูประจำชั้นอนุบาลที่ยังไม่ถูกจัดเป็นครูผู้สอน ต้องเห็นห้องของตัวเองในหน้าสมุดพก"""
    from app.tenancy import session_for
    from app.models import AcadClass, Person
    from app.routers.academic import _acad_year
    with session_for(1) as s:
        p = Person(name="ครูอนุบาลทดสอบ", active=True); s.add(p); s.flush()
        k = AcadClass(year=_acad_year(s), level="อ.2", room="9", homeroom_id=p.id); s.add(k); s.commit()
        pid, kid = p.id, k.id
    try:
        html = sub("tourkinder", modules="academic", person_id=pid).get("/academic/kinder").text
        assert f'<option value="{kid}" selected' in html
    finally:
        with session_for(1) as s:
            s.delete(s.get(AcadClass, kid)); s.delete(s.get(Person, pid)); s.commit()


@pytest.mark.parametrize("mod,prefix", [("procurement", "proc"), ("finance", "fin")])
def test_procurement_and_finance_tours(sub, mod, prefix):
    want = {t["id"] for t in TOURS if t["mod"] == mod}
    clerk = sub("tourpf", modules=mod).get(f"/me/tour?mod={mod}").json()
    assert want and want == {t["id"] for t in TOURS if t["id"] in clerk["allow"] and t["mod"] not in (None, "general")}
    boss = sub("tourboss", modules=mod, is_director=True).get(f"/me/tour?mod={mod}").json()
    assert not want & set(boss["allow"])
    js = (STATIC / f"tours-{mod}.js").read_text(encoding="utf-8")
    assert set(re.findall(rf"add\('({prefix}_\w+)'", js)) == want
    html = login("tester").get(f"/{mod}").text
    assert f'data-mod="{mod}"' in html
    assert html.index(f"tours-{mod}.js") < html.index("/static/tour.js")
    # ปุ่ม "ทำเรื่องอื่นก่อน" ต้องชี้ไปทัวร์ที่มีจริง
    every = "".join(p.read_text(encoding="utf-8") for p in STATIC.glob("tours*.js"))
    for target in re.findall(r"(?:tour|sub): '(\w+)'", js):
        assert re.search(rf"(?:add\('{target}'|\b{target}:|T\.{target} =)", every), target


def test_paying_is_not_blocked_by_the_number_checker():
    """ตัวตรวจเลขซ้ำเติมช่องซ่อน allow_dup หลังโหลดหน้า ต้องไม่นับเป็นการแก้ไขที่ยังไม่บันทึก"""
    assert "key!=='allow_dup'" in (STATIC / "disburse_payment.js").read_text(encoding="utf-8")
