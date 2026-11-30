"""ธุรการรอบ 6: นำเข้า Excel มีหน้าตรวจก่อนยืนยัน และหน้าสร้างหนังสือราชการมีตัวอย่างหนังสือ"""
from io import BytesIO

from openpyxl import Workbook

from app.services.admin_io import parse_admin_workbook, check_rows


def _book():
    wb = Workbook(); ws = wb.active; ws.title = "หนังสือรับ"
    ws.append(["คำอธิบาย"]); ws.append(["เลขรับ", "วันที่รับ", "ที่", "ลงวันที่", "จาก", "ถึง", "เรื่อง", "การปฏิบัติ"])
    ws.append([1, "05/01/2569", "ศธ 1/1", "", "สพป.", "ผอ.", "เรื่องหนึ่ง", ""])
    ws.append([1, "05/01/2569", "ศธ 1/2", "", "สพป.", "ผอ.", "เรื่องซ้ำในไฟล์", ""])
    ws.append([2, "45/99/2569", "", "", "", "", "วันที่ผิด", ""])
    out = wb.create_sheet("หนังสือส่ง"); out.append(["คำอธิบาย"]); out.append(["เลขที่ส่ง", "ลงวันที่", "ถึง", "เรื่อง"])
    out.append(["ศธ 9/5", "06/01/2569", "อำเภอ", "ขอความอนุเคราะห์"])
    b = BytesIO(); wb.save(b); return b.getvalue()


def test_parse_and_check_flags_issues():
    rows = parse_admin_workbook(_book())
    assert [r["sheet"] for r in rows] == ["in", "in", "in", "out"]
    class Q:
        def query(self, m): return []
    check_rows(rows, Q())
    assert rows[0]["issues"] == []
    assert "เลขซ้ำในไฟล์" in rows[1]["issues"]
    assert "วันที่ไม่ถูกต้อง" in rows[2]["issues"]
    assert rows[3]["issues"] == []


from tests.test_subsidy import env  # noqa: F401,E402


def _db():
    import app.tenancy as tn
    return tn.session_for(next(iter(tn._engines)))


def test_upload_shows_review_then_confirm_saves_picked_rows(env):
    from app.models import IncomingLetter, OutgoingLetter
    with _db() as db:
        n_in, n_out = db.query(IncomingLetter).count(), db.query(OutgoingLetter).count()
    r = env.post("/admin/import", files={"file": ("old.xlsx", _book(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")})
    assert r.status_code == 200 and "ตรวจข้อมูลก่อนนำเข้า" in r.text and "วันที่ไม่ถูกต้อง" in r.text
    with _db() as db:
        assert db.query(IncomingLetter).count() == n_in          # ยังไม่บันทึก
    base = {"n": "4", "fname": "old.xlsx"}
    def row(k, sheet, **f):
        d = {f"r{k}_sheet": sheet, f"r{k}_row": str(k + 3)}
        d.update({f"r{k}_{a}": b for a, b in f.items()}); return d
    form = dict(base)
    form.update(row(0, "in", use="1", recv_no="1", recv_date="05/01/2569", subject="เรื่องหนึ่ง"))
    form.update(row(1, "in", recv_no="1", recv_date="05/01/2569", subject="เรื่องซ้ำในไฟล์"))
    form.update(row(2, "in", use="1", recv_no="2", recv_date="45/99/2569", subject="วันที่ผิด"))
    form.update(row(3, "out", use="1", send_no="ศธ 9/5", date="06/01/2569", subject="ขอความอนุเคราะห์"))
    r = env.post("/admin/import/confirm", data=form, follow_redirects=False)
    assert r.status_code == 200 and "ยังมีวันที่ไม่ถูกต้อง 1 แถว" in r.text
    form["r2_recv_date"] = "07/01/2569"
    r = env.post("/admin/import/confirm", data=form, follow_redirects=False)
    assert r.status_code == 303 and "imported=" in r.headers["location"]
    with _db() as db:
        assert db.query(IncomingLetter).count() == n_in + 2 and db.query(OutgoingLetter).count() == n_out + 1


def test_letter_creator_has_preview_and_draft(env):
    r = env.get("/admin/letters")
    assert r.status_code == 200
    for t in ("ตัวอย่างหนังสือ", "AI ช่วยร่าง", "บันทึกร่าง", "ยืนยันออกเลขและบันทึก", "ย้อนกลับ"):
        assert t in r.text


def test_certificate_page_steps_and_template_bg(env):
    r = env.get("/admin/certificates")
    assert r.status_code == 200
    for t in ("พื้นหลัง", "จัดตำแหน่ง", "รายชื่อ", "ตรวจและส่งออก", "แม่แบบสำเร็จ", "ชื่อยาวสุด", "ย้อน"):
        assert t in r.text
    res = env.post("/admin/certificates/template", data={"style": "blue", "school": "โรงเรียนทดสอบ", "activity": "กีฬาสี"})
    d = res.json()
    assert d["url"].startswith("/admin/uploaded/") and d["file"].endswith(".png")
    pdf = env.post("/admin/certificates", data={"bg_image": d["file"], "names": "ด.ช.หนึ่ง\nด.ญ.สองชื่อยาวมาก", "name_font": "bold",
                                                "name_align": "left", "title": "ทดสอบ"})
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
