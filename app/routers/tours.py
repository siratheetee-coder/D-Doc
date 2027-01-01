"""ทัวร์สอนใช้งาน: เก็บความคืบหน้ารายบัญชี + หน้าศูนย์สอนใช้งาน (/tours)

ตัวเล่นทัวร์อยู่ที่ static/tour.js ตัวทัวร์อยู่ที่ static/tours.js
"""
import json
from datetime import datetime

from fastapi import APIRouter, Request, Depends
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import TourProgress
from app.modules import MODULE_KEYS
from app.templating import templates

router = APIRouter()

# รายการทัวร์ที่แสดงในศูนย์สอนใช้งาน (ตัวขั้นอยู่ใน static/tours.js ใช้ id เดียวกัน)
TOURS = [
    {"id": "school_setup", "title": "ตั้งค่าเริ่มต้นโรงเรียน", "desc": "ชื่อโรงเรียน ผู้บริหาร เจ้าหน้าที่", "mins": 5, "start": "/settings", "mod": None},
    # พัสดุและการเงิน (static/tours-procurement.js, tours-finance.js)
    {"id": "proc_first", "title": "ทำเรื่องซื้อหรือจ้าง", "desc": "กรอกครั้งเดียว ได้เอกสารทั้งชุด", "mins": 8, "start": "/procurement", "mod": "procurement"},
    {"id": "proc_receive", "title": "ตรวจรับของ และนำเข้าทะเบียน", "desc": "ของมาส่งแล้ว ลงวันที่ตรวจรับ เข้าบัญชีวัสดุหรือครุภัณฑ์", "mins": 4, "start": "/procurement", "mod": "procurement"},
    {"id": "proc_issue", "title": "เบิกวัสดุให้ครู", "desc": "ทำใบเบิก ตัดยอดคงเหลือ แล้วพิมพ์", "mins": 3, "start": "/requisitions", "mod": "procurement"},
    {"id": "proc_asset", "title": "เพิ่มครุภัณฑ์เข้าทะเบียน", "desc": "ของเดิมที่มีอยู่ หรือของที่ได้รับบริจาค", "mins": 5, "start": "/assets", "mod": "procurement"},
    {"id": "proc_audit", "title": "ตรวจสอบพัสดุประจำปี", "desc": "ทำทุกเดือนตุลาคม บันทึกสภาพ แล้วออกเอกสารทั้งชุด", "mins": 5, "start": "/assets/check", "mod": "procurement"},
    {"id": "proc_dispose", "title": "จำหน่ายพัสดุชำรุด", "desc": "สอบข้อเท็จจริง ขออนุมัติ ขายหรือทำลาย แล้วตัดออกจากทะเบียน", "mins": 6, "start": "/assets/disposal", "mod": "procurement"},
    {"id": "proc_egp", "title": "กรอก e-GP แบบไม่ต้องพิมพ์", "desc": "คัดลอกจากเรื่องจัดซื้อไปวางทีละช่อง", "mins": 4, "start": "/procurement", "mod": "procurement"},
    {"id": "fin_setup", "title": "ตั้งบัญชีเงินและหมวดย่อย", "desc": "ทำครั้งแรกครั้งเดียว ก่อนลงรับและจ่าย", "mins": 6, "start": "/finance/accounts", "mod": "finance"},
    {"id": "fin_receive", "title": "ลงรับเงิน", "desc": "เงินอุดหนุน รายได้ เงินบริจาคที่เข้าบัญชี", "mins": 4, "start": "/finance/accounts", "mod": "finance"},
    {"id": "fin_disburse", "title": "ขอเบิกและจ่ายเงิน", "desc": "ทำบันทึกขอเบิก หักภาษี แล้วลงจ่ายจริง", "mins": 7, "start": "/finance/disburse", "mod": "finance"},
    {"id": "fin_tax", "title": "ภาษีหัก ณ ที่จ่าย", "desc": "ออกหนังสือรับรองให้ร้าน และนำส่งทุกเดือน", "mins": 4, "start": "/finance/withholding", "mod": "finance"},
    {"id": "fin_loan", "title": "เงินยืมและส่งใช้", "desc": "ทำสัญญา จ่ายเงิน แล้วรับใบสำคัญคืน", "mins": 6, "start": "/finance/loans", "mod": "finance"},
    {"id": "fin_daily", "title": "รายงานเงินคงเหลือประจำวัน", "desc": "ทำทุกวันที่มีการรับหรือจ่ายเงิน", "mins": 2, "start": "/finance/cash-report", "mod": "finance"},
    {"id": "fin_bank", "title": "กระทบยอดธนาคาร", "desc": "ทำทุกสิ้นเดือน แล้วพิมพ์ชุดส่งเขต", "mins": 4, "start": "/finance/bank-recon", "mod": "finance"},
    {"id": "fin_revenue", "title": "นำส่งเงินรายได้แผ่นดิน", "desc": "ดอกเบี้ย เงินเหลือจ่าย ค่าขายของชำรุด", "mins": 4, "start": "/finance/revenue", "mod": "finance"},
    {"id": "fin_ebudget", "title": "รายงาน e-Budget", "desc": "ระบบคำนวณให้ แล้วคัดลอกไปวางในเว็บ", "mins": 5, "start": "/finance/ebudget", "mod": "finance"},
    {"id": "leave_mobile", "title": "ครูส่งใบลาจากมือถือ", "desc": "", "mins": 3, "start": "/me/leave", "mod": None},
    # อาหารกลางวัน: หนึ่งทัวร์ต่อหนึ่งรูปแบบ (lunch_<operate_mode>) ผู้ใช้เลือกรูปแบบก่อนเริ่ม
    {"id": "lunch_hire", "title": "อาหารกลางวัน: จ้างเหมาทำอาหารส่ง", "desc": "ร้านหรือผู้รับจ้างทำอาหารสำเร็จมาส่ง", "mins": 8, "start": "/lunch", "mod": "lunch"},
    {"id": "lunch_person", "title": "อาหารกลางวัน: จ้างแม่ครัว โรงเรียนซื้อวัตถุดิบ", "desc": "จ้างคนทำ และยืมเงินซื้อวัตถุดิบ", "mins": 10, "start": "/lunch", "mod": "lunch"},
    {"id": "lunch_ingredient", "title": "อาหารกลางวัน: ซื้อวัตถุดิบมาทำเอง", "desc": "ไม่จ้างคน ยืมเงินซื้อวัตถุดิบ", "mins": 8, "start": "/lunch", "mod": "lunch"},
    {"id": "lunch_self", "title": "อาหารกลางวัน: โรงเรียนดำเนินการเอง", "desc": "ไม่ออกเอกสารจัดซื้อจัดจ้าง จัดเมนูและลงรับจ่าย", "mins": 4, "start": "/lunch", "mod": "lunch"},
    # งานวิชาการ: who = staff ฝ่ายวิชาการ (ไม่ใช่ครู) · person ต้องผูกกับรายชื่อบุคลากร (คนส่งแผน) · ไม่ใส่ = ทำได้ทั้งคู่
    {"id": "acad_setup", "title": "วิชาการ: เริ่มปีการศึกษา", "desc": "ปฏิทิน ห้องเรียน รายวิชา ครูผู้สอน และบัญชีครู", "mins": 10, "start": "/academic", "mod": "academic", "who": "staff"},
    {"id": "acad_timetable", "title": "วิชาการ: จัดตารางเรียน", "desc": "ตั้งคาบเรียน แล้วให้ระบบจัดให้อัตโนมัติ", "mins": 6, "start": "/academic/timetable", "mod": "academic", "who": "staff"},
    {"id": "acad_day", "title": "วิชาการ: เช็กชื่อประจำวันของห้อง", "desc": "ครูประจำชั้น", "mins": 3, "start": "/academic/attendance", "mod": "academic"},
    {"id": "acad_lesson", "title": "วิชาการ: เช็กชื่อรายคาบของวิชา", "desc": "ครูผู้สอน", "mins": 5, "start": "/academic/attendance", "mod": "academic"},
    {"id": "acad_grade", "title": "วิชาการ: กรอกคะแนน ปพ.5", "desc": "ชิ้นงาน คะแนนสอบ คุณลักษณะ และการอ่านคิดเขียน", "mins": 6, "start": "/academic/grades", "mod": "academic"},
    {"id": "acad_pp6", "title": "วิชาการ: ประเมินและพิมพ์ ปพ.6", "desc": "ครูประจำชั้น", "mins": 3, "start": "/academic/eval", "mod": "academic"},
    {"id": "acad_plan", "title": "วิชาการ: ส่งแผนการสอน", "desc": "สร้างชุดแผน แนบไฟล์ แล้วส่งตรวจ", "mins": 4, "start": "/academic/lesson-plans", "mod": "academic", "who": "person"},
    {"id": "acad_check", "title": "วิชาการ: ตรวจแผนการสอนที่ครูส่ง", "desc": "ตรวจแล้วส่งต่อ ผอ. หรือให้ครูแก้", "mins": 3, "start": "/academic/lesson-plans", "mod": "academic", "who": "staff"},
    {"id": "acad_sub", "title": "วิชาการ: จัดครูสอนแทน", "desc": "เลือกครูที่ว่างมาแทนรายคาบ", "mins": 3, "start": "/academic/substitute", "mod": "academic", "who": "staff"},
    {"id": "acad_ids", "title": "วิชาการ: สร้างไอดีให้นักเรียน", "desc": "พิมพ์บัตรล็อกอิน และเลือกวิชาที่ให้เห็นคะแนน", "mins": 3, "start": "/academic/student-accounts", "mod": "academic"},
    {"id": "acad_pp7", "title": "วิชาการ: ออกใบรับรอง ปพ.7", "desc": "ใช้สมัครเรียนต่อ ขอทุน หรือย้ายโรงเรียน", "mins": 4, "start": "/academic/pp7", "mod": "academic"},
    {"id": "acad_kinder", "title": "วิชาการ: ประเมินพัฒนาการอนุบาล", "desc": "กรอกผลทั้งห้อง แล้วพิมพ์สมุดพก", "mins": 6, "start": "/academic/kinder", "mod": "academic"},
    # boss = ผอ. ที่ดูอย่างเดียวก็บันทึกได้ (ตรงกับ _DIRECTOR_WRITE_ALLOW ใน main.py)
    {"id": "acad_visit", "title": "วิชาการ: นิเทศการสอนและพิมพ์แบบบันทึก", "desc": "ให้คะแนน 25 ข้อ", "mins": 5, "start": "/academic/supervision", "mod": "academic", "who": "staff", "boss": True},
    {"id": "adm_in", "title": "ธุรการ: รับหนังสือและส่งเวียน", "desc": "ลงรับ เสนอ ผอ. แล้วเวียนให้ครู", "mins": 5, "start": "/admin/incoming", "mod": "admin"},
    {"id": "adm_follow", "title": "ธุรการ: ติดตามการรับทราบและงาน", "desc": "ใครยังไม่อ่าน ใครยังไม่ส่งงาน", "mins": 3, "start": "/admin/incoming-tracking", "mod": "admin"},
    {"id": "adm_out", "title": "ธุรการ: ออกหนังสือราชการ", "desc": "ระบบออกเลขและไฟล์ Word", "mins": 4, "start": "/admin/letters", "mod": "admin"},
    {"id": "adm_memo", "title": "ธุรการ: ออกบันทึกข้อความ", "desc": "เสนอเรื่องภายในโรงเรียน", "mins": 3, "start": "/admin/memos", "mod": "admin"},
    {"id": "adm_order", "title": "ธุรการ: ออกคำสั่งโรงเรียน", "desc": "พร้อมเลขคำสั่ง", "mins": 3, "start": "/admin/orders", "mod": "admin"},
    {"id": "adm_cert", "title": "ธุรการ: ทำเกียรติบัตร", "desc": "ใส่ชื่อครั้งเดียว ได้ PDF ครบทุกคน", "mins": 4, "start": "/admin/certificates", "mod": "admin"},
    {"id": "hr_staff", "title": "บุคคล: เพิ่มบุคลากรและออกหนังสือรับรอง", "desc": "กรอกครั้งเดียว ใช้ได้ทุกงาน", "mins": 4, "start": "/hr/staff", "mod": "hr"},
    {"id": "hr_leave", "title": "บุคคล: ตรวจใบลาที่ครูส่ง", "desc": "ตรวจแล้วส่งต่อ ผอ. หรือส่งกลับให้แก้", "mins": 3, "start": "/hr/leave-requests", "mod": "hr"},
    {"id": "hr_travel", "title": "บุคคล: ตรวจคำขอไปราชการ", "desc": "ตรวจแล้วส่งต่อ ผอ.", "mins": 3, "start": "/hr/travel-requests", "mod": "hr"},
    {"id": "hr_leave_reg", "title": "บุคคล: ตั้งสิทธิ์วันลาและบันทึกการลาแทน", "desc": "ใช้กับครูที่ส่งใบลาเป็นกระดาษ", "mins": 3, "start": "/hr/leave", "mod": "hr"},
    {"id": "hr_travel_reg", "title": "บุคคล: บันทึกไปราชการแทนครู", "desc": "ลงทะเบียนและออกบันทึกขออนุญาต", "mins": 3, "start": "/hr/travel", "mod": "hr"},
    {"id": "hr_work", "title": "บุคคล: ดูภาระงานและเพิ่มหน้าที่", "desc": "ใครงานเยอะ ใครยังรับเพิ่มได้", "mins": 3, "start": "/hr/workload", "mod": "hr"},
    # บริหารทั่วไปใช้ฟรีทุกโรงเรียน สิทธิ์ดูจากหน้าเริ่ม (services/access.py) ไม่ใช่งานที่ซื้อ
    {"id": "gen_line", "title": "บริหารทั่วไป: เช็กเข้าแถวประจำวัน", "desc": "กดมาทั้งหมด แล้วแก้เฉพาะคนที่ไม่มา", "mins": 2, "start": "/general/assembly", "mod": "general"},
    {"id": "gen_stat", "title": "บริหารทั่วไป: ดูสถิติเข้าแถวและคนที่ต้องติดตาม", "desc": "ห้องไหนยังไม่เช็ก ใครขาดหรือสายบ่อย", "mins": 2, "start": "/general/arrival/stats", "mod": "general", "who": "staff"},
    {"id": "gen_rule", "title": "บริหารทั่วไป: ตั้งกติกาคะแนนความประพฤติ", "desc": "คะแนนเต็ม เกณฑ์เตือน และรายการหักคะแนน", "mins": 3, "start": "/general/behavior/settings", "mod": "general", "who": "staff"},
    {"id": "gen_score", "title": "บริหารทั่วไป: หักหรือเพิ่มคะแนนความประพฤติ", "desc": "ดูประวัติและออกหนังสือเชิญผู้ปกครอง", "mins": 3, "start": "/general/behavior", "mod": "general"},
    {"id": "gen_save", "title": "บริหารทั่วไป: รับฝากและถอนเงินออมนักเรียน", "desc": "กรอกทั้งห้องในหน้าเดียว", "mins": 3, "start": "/general/savings", "mod": "general"},
    {"id": "gen_month", "title": "บริหารทั่วไป: สรุปเงินออมและปิดยอดรายเดือน", "desc": "กันการแก้รายการย้อนหลัง", "mins": 2, "start": "/general/savings", "mod": "general", "who": "staff"},
    {"id": "gen_trip", "title": "บริหารทั่วไป: พานักเรียนไปทัศนศึกษา", "desc": "กรอกครั้งเดียว ได้เอกสารขออนุญาตครบชุด", "mins": 8, "start": "/general/trips", "mod": "general", "who": "staff"},
    # ผอ./รองผอ.: need = โรงเรียนต้องมีงานนั้นจึงมีเรื่องส่งมาให้อนุมัติ
    {"id": "dir_sign", "title": "ผอ.: ใส่ลายเซ็น", "desc": "ทำครั้งเดียว ระบบแปะลงเอกสารที่อนุมัติให้", "mins": 1, "start": "/account/profile", "mod": "director"},
    {"id": "dir_docs", "title": "ผอ.: อนุมัติเอกสารทีละเรื่อง", "desc": "พัสดุ การเงิน ธุรการ โครงการ อาหารกลางวัน", "mins": 3, "start": "/approvals", "mod": "director"},
    {"id": "dir_many", "title": "ผอ.: อนุมัติหลายเรื่องพร้อมกัน", "desc": "ติ๊กเรื่องที่ตรวจแล้ว กดครั้งเดียว", "mins": 1, "start": "/approvals", "mod": "director"},
    {"id": "dir_letter", "title": "ผอ.: สั่งการหนังสือรับ", "desc": "อ่านหนังสือ สั่งการ แล้วเวียนถึงครู", "mins": 3, "start": "/approvals", "mod": "director", "need": "admin"},
    {"id": "dir_leave", "title": "ผอ.: อนุมัติใบลา", "desc": "ดูสถิติวันลาก่อนลงนาม", "mins": 2, "start": "/approvals", "mod": "director", "need": "hr"},
    {"id": "dir_travel", "title": "ผอ.: อนุมัติไปราชการ", "desc": "ดูเรื่อง วันที่ และค่าใช้จ่ายก่อนลงนาม", "mins": 2, "start": "/approvals", "mod": "director", "need": "hr"},
    {"id": "dir_plan", "title": "ผอ.: ลงนามแผนการสอน", "desc": "เปิดไฟล์แผน แล้วอนุมัติหรือส่งกลับ", "mins": 2, "start": "/approvals", "mod": "director", "need": "academic"},
    {"id": "travel_mine", "title": "ครูขอไปราชการ", "desc": "กรอกเรื่อง ค่าใช้จ่าย แล้วส่งให้บุคคลและ ผอ.", "mins": 4, "start": "/me/travel", "mod": None, "who": "person"},
    {"id": "letter_mine", "title": "รับทราบหนังสือและส่งรายงาน", "desc": "ครูอ่านหนังสือเวียนและส่งงานที่ได้รับมอบหมาย", "mins": 2, "start": "/me/letters", "mod": None, "who": "person"},
]


def _uid(request: Request) -> int:
    s = request.session
    if s.get("student_id") or s.get("sandbox_ro"):
        return 0
    return int(s.get("uid") or 0)


SEEN = "seen:"     # แถวใน tour_progress ที่จำว่าบัญชีนี้เคยเห็นป้ายสอนใช้งานของงานนั้นแล้ว เช่น seen:lunch


def allowed_ids(request: Request) -> list:
    """ทัวร์ที่บัญชีนี้ทำตามได้จริง (ด่านเดียวกับ tenant_auth ใน main.py) ไม่ชวนทำงานที่เปิดหน้าไม่ได้"""
    from app.accounts import can_use_module, get_account_access
    from app.modules import parse_modules
    from app.services.access import OWNER_ONLY, denied
    tid = request.session.get("tid")
    acc = get_account_access(_uid(request))
    if not tid or not acc:
        return []
    owner = bool(acc.get("is_owner"))
    viewer = bool(acc.get("is_director")) and not owner       # ผอ. ดูอย่างเดียว บันทึกไม่ได้
    mine = parse_modules(acc.get("modules"))
    person = bool(request.session.get("person_id"))
    who = {"staff": owner or not person, "person": person}
    out = []
    for t in TOURS:
        if t["mod"] == "director":
            ok = bool(acc.get("is_director")) and (not t.get("need") or can_use_module(tid, t["need"]))
        elif t["mod"] == "general":
            ok = not viewer and not denied(t["start"], acc)
        elif t["mod"]:
            ok = (t.get("boss") if viewer else owner or t["mod"] in mine) and can_use_module(tid, t["mod"])
        else:
            ok = not (viewer and t["start"].startswith((*OWNER_ONLY, "/me/leave", "/me/travel"))) and not denied(t["start"], acc)
        if ok and ((viewer and t.get("boss")) or who.get(t.get("who"), True)):
            out.append(t["id"])
    return out


def lunch_state(db: Session) -> dict:
    """แต่ละรูปแบบทำถึงไหนแล้วในปีการศึกษานี้ ทัวร์จะได้เริ่มที่ขั้นที่ยังไม่ทำ ไม่สร้างโครงการซ้ำ

    {mode: {at: project|round|plan, pid, rid}} · at=project ยังไม่มีโครงการ · round ยังไม่มีรอบที่เปิดอยู่
    """
    from app.models import LunchProgram
    from app.routers.lunch import OPERATE_MODES, _current_academic_year
    out = {m: {"at": "project"} for m in OPERATE_MODES}
    progs = (db.query(LunchProgram).filter(LunchProgram.year >= _current_academic_year(),
             (LunchProgram.pool == 0) | LunchProgram.pool.is_(None)).order_by(LunchProgram.id).all())
    for p in progs:                                            # โครงการล่าสุดของรูปแบบนั้นชนะ
        m = p.operate_mode or "hire"
        if m not in out:
            continue
        rnd = max((r for r in p.rounds if (r.status or "") != "จ่ายแล้ว"), key=lambda r: r.id, default=None)
        out[m] = {"at": "plan", "pid": p.id, "rid": rnd.id} if rnd else {"at": "round", "pid": p.id}
    return out


def my_modules(request: Request) -> list:
    """งานที่บัญชีนี้เข้าได้จริง ตัวเล่นใช้ตัดสินว่าจะแสดงลิงก์ไปหน้าของงานอื่นไหม"""
    from app.accounts import can_use_module, get_account_access
    from app.modules import parse_modules
    tid, acc = request.session.get("tid"), get_account_access(_uid(request))
    if not tid or not acc:
        return []
    mine = MODULE_KEYS if acc.get("is_owner") else parse_modules(acc.get("modules"))
    return [m for m in mine if can_use_module(tid, m)]


def acad_state(db: Session, tid: int, owner: bool) -> dict:
    """ตั้งค่าปีการศึกษาถึงขั้นไหนแล้ว {at: calendar|classes|roster|subjects|assign|accounts, cid, lv}

    ครบแล้ว = {} ทัวร์เริ่มจากต้น · เกณฑ์เดียวกับรายการเริ่มต้นใน services/academic_setup.py
    """
    from app.accounts import list_teacher_accounts
    from app.models import AcadClass, AcadSubject, AcadTeaching, AcadYearSetting
    from app.routers.academic import _acad_year, _is_kinder, _sorted_classes
    y = _acad_year(db)
    s = db.query(AcadYearSetting).filter_by(year=y).first()
    if not (s and s.t1_start and s.t1_end and s.t2_start and s.t2_end):
        return {"at": "calendar"}
    classes = _sorted_classes(db.query(AcadClass).filter_by(year=y).all())
    if not classes:
        return {"at": "classes"}
    empty = next((c for c in classes if not c.students), None)
    if empty:
        return {"at": "roster", "cid": empty.id}
    graded = [c for c in classes if not _is_kinder(c.level)]      # อนุบาลไม่ใช้รายวิชา
    subjects = db.query(AcadSubject).filter_by(year=y).all()
    have = {x.level for x in subjects}
    level = next((c.level for c in graded if c.level not in have), None)
    if level:
        return {"at": "subjects", "lv": level}
    taught = {(t.class_id, t.subject_id) for t in db.query(AcadTeaching).filter(AcadTeaching.teacher_id.isnot(None))}
    if any((c.id, x.id) not in taught for c in graded for x in subjects if x.level == c.level):
        return {"at": "assign"}
    if owner and not list_teacher_accounts(tid):
        return {"at": "accounts"}
    return {}


@router.get("/me/tour")
def tour_get(request: Request, mod: str = "", db: Session = Depends(get_db)):
    uid = _uid(request)
    if not uid:
        return JSONResponse({"ok": False})
    rows = db.query(TourProgress).filter(TourProgress.uid == uid).all()
    allow = allowed_ids(request)
    out = {"ok": True, "allow": allow, "mods": my_modules(request),
           "seen": [r.tour[len(SEEN):] for r in rows if r.tour.startswith(SEEN)],
           "tours": {r.tour: {"step": r.step or 0, "done": bool(r.done)} for r in rows if not r.tour.startswith(SEEN)}}
    if mod == "lunch" and "lunch_hire" in allow:
        out["lunch"] = lunch_state(db)
    if mod == "academic" and "acad_setup" in allow:
        out["academic"] = acad_state(db, request.session.get("tid"), bool(request.session.get("owner")))
    return out


@router.post("/me/tour")
async def tour_save(request: Request, db: Session = Depends(get_db)):
    uid = _uid(request)
    if not uid:
        return JSONResponse({"ok": False}, status_code=403)
    try:
        body = json.loads(await request.body() or b"{}")
    except ValueError:
        body = {}
    seen = str(body.get("seen") or "")
    if seen:                                   # เห็นป้ายสอนใช้งานของงานนี้แล้ว ไม่ต้องขึ้นเองอีก ทุกเครื่องของบัญชีนี้
        if seen not in ("home", "general", "director", *MODULE_KEYS):
            return JSONResponse({"ok": False}, status_code=400)
        if not db.query(TourProgress).filter(TourProgress.uid == uid, TourProgress.tour == SEEN + seen).first():
            db.add(TourProgress(uid=uid, tour=SEEN + seen, done=True))
            db.commit()
        return {"ok": True}
    tid = str(body.get("tour") or "")[:40]
    if tid not in {t["id"] for t in TOURS}:
        return JSONResponse({"ok": False}, status_code=400)
    r = db.query(TourProgress).filter(TourProgress.uid == uid, TourProgress.tour == tid).first()
    if not r:
        r = TourProgress(uid=uid, tour=tid)
        db.add(r)
    try:
        r.step = max(0, min(int(body.get("step") or 0), 500))
    except (TypeError, ValueError):
        r.step = 0
    if body.get("done"):
        r.done = True
    r.updated_at = datetime.now()
    db.commit()
    return {"ok": True}


@router.get("/tours", response_class=HTMLResponse)
def tours_page(request: Request, db: Session = Depends(get_db)):
    uid = _uid(request)
    allow = allowed_ids(request) if uid else []
    prog = {}
    if uid:
        prog = {r.tour: r for r in db.query(TourProgress).filter(TourProgress.uid == uid).all()}
    return templates.TemplateResponse("tours.html", {"request": request, "tours": [t for t in TOURS if t["id"] in allow], "prog": prog})
