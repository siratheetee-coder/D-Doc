"""
รอบ 5: นำเข้า Excel นักเรียนมีหน้าตรวจ (พร้อม/ซ้ำ/ต้องแก้) ก่อนบันทึก
"""
import io
import json
from openpyxl import Workbook
from tests.test_subsidy import env  # noqa: F401
from app.models import Student

MARK = "ทดสอบนำเข้า_"


def _db():
    import app.tenancy as tn
    return tn.session_for(next(iter(tn._engines)))


def _xlsx(rows):
    wb = Workbook(); ws = wb.active
    ws.append(["ชื่อ-นามสกุล", "เพศ (ช/ญ)", "วันเกิด (วว/ดด/ปปปป)", "ระดับชั้น", "ห้อง", "เลขประจำตัว"])
    for r in rows:
        ws.append(r)
    b = io.BytesIO(); wb.save(b); return b.getvalue()


def test_import_review_and_confirm(env):
    c = env
    db = _db()
    try:
        old = Student(name=MARK + "เดิม", level="ป.1", room="1", student_no="T90001")
        db.add(old); db.commit()
        data = _xlsx([
            [MARK + "ใหม่", "ช", "01/02/2562", "ป.1", "1", "T90002"],
            [MARK + "เดิม", "ญ", "", "ป.2", "1", "T90001"],      # ซ้ำเลขประจำตัว
            ["", "x", "99/99/9999", "ป.9", "", ""],                 # ผิด
        ])
        r = c.post("/students/import", files={"file": ("s.xlsx", data,
                   "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
        assert r.status_code == 200 and "ตรวจก่อนนำเข้า" in r.text and MARK + "ใหม่" in r.text
        assert db.query(Student).filter(Student.name == MARK + "ใหม่").count() == 0   # ยังไม่บันทึก
        payload = json.dumps([
            {"name": MARK + "ใหม่", "sex": "ช", "birthdate": "01/02/2562", "level": "ป.1", "room": "1", "student_no": "T90002"},
            {"name": MARK + "เดิม", "sex": "ญ", "birthdate": "", "level": "ป.2", "room": "1", "student_no": "T90001", "dup": "update"},
            {"name": "", "sex": "x", "birthdate": "99/99/9999", "level": "ป.9", "room": "", "student_no": ""},
        ], ensure_ascii=False)
        r = c.post("/students/import/confirm", data={"payload": payload, "dup_mode": "skip"}, follow_redirects=False)
        assert r.status_code == 303 and "added=1" in r.headers["location"] and "updated=1" in r.headers["location"] \
            and "skipped=1" in r.headers["location"]
        db.expire_all()
        assert db.get(Student, old.id).level == "ป.2"
        assert db.query(Student).filter(Student.name == MARK + "ใหม่").count() == 1
        # ส่งซ้ำแบบข้าม -> ไม่สร้างซ้ำ ไม่อัปเดต
        r = c.post("/students/import/confirm", data={"payload": payload.replace('"update"', '""'), "dup_mode": "skip"}, follow_redirects=False)
        assert "added=0" in r.headers["location"] and "updated=0" in r.headers["location"]
    finally:
        for x in db.query(Student).filter(Student.name.like(MARK + "%")).all():
            db.delete(x)
        db.commit(); db.close()
