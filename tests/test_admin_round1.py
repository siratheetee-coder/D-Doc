"""ธุรการรอบ 1: เลขรับซ้ำต้องไม่ทำให้ข้อมูลที่กรอกหาย + ยอดหน้าหลักนับตามปีทะเบียน"""
from datetime import datetime

from tests.test_subsidy import env  # noqa: F401  (fixture: โรงเรียนตัวอย่าง)
from app.models import IncomingLetter, OfficeMemo
from app.services import incoming_register as receipt_register


def _db():
    import app.tenancy as tn
    return tn.session_for(next(iter(tn._engines)))


def test_duplicate_recv_no_keeps_typed_data_and_file(env):
    cy = receipt_register.current_year()
    today = datetime.now().strftime("%d/%m/") + str(datetime.now().year + 543)
    ok = env.post("/admin/incoming", data={"calendar_year": cy, "recv_no": "901", "recv_date": today,
                                           "subject": "เรื่องแรก", "from_org": "สพป.ทดสอบ"}, follow_redirects=False)
    assert ok.status_code == 303
    r = env.post("/admin/incoming", data={"calendar_year": cy, "recv_no": "901", "recv_date": today,
                                          "subject": "เรื่องที่สองไม่ควรหาย", "from_org": "หน่วยงานทดสอบ",
                                          "letter_no": "ศธ 0400/77", "action_note": "แจ้งครูทุกคน",
                                          "pending_file": "0123456789abcdef0123456789abcdef.pdf"}, follow_redirects=False)
    assert r.status_code == 400
    html = r.text
    for kept in ("เรื่องที่สองไม่ควรหาย", "หน่วยงานทดสอบ", "ศธ 0400/77", "แจ้งครูทุกคน", "0123456789abcdef0123456789abcdef.pdf"):
        assert kept in html, kept
    assert 'aria-invalid="true"' in html and "มีในปีทะเบียน" in html
    with _db() as db:
        assert db.query(IncomingLetter).filter_by(subject="เรื่องที่สองไม่ควรหาย").count() == 0


def test_dashboard_counts_use_register_year(env):
    cy = receipt_register.current_year()
    with _db() as db:
        # บันทึกเลขปีปฏิทินนี้ แต่ฟิลด์ปีงบเป็นปีถัดไป (เช่น ออกเดือน ต.ค.-ธ.ค.)
        db.add(OfficeMemo(fiscal_year=cy + 1, memo_no=f"7/{cy}", subject="บันทึกทดสอบปีทะเบียน",
                          date=datetime(cy - 543, 11, 1)))
        db.commit()
        n = sum(1 for r in db.query(OfficeMemo).all() if (r.memo_no or "").endswith(f"/{cy}"))
    html = env.get("/admin").text
    assert f"ปีทะเบียน {cy}" in html
    assert f'ปีทะเบียน {cy}</small></div><div class="num">{n}<' in html
