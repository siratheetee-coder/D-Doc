"""
models.py
---------
นิยาม "ตาราง" ในฐานข้อมูล (แต่ละคลาส = 1 ตาราง)

เฟส 2 เพิ่ม:
- Person      : รายชื่อครู/บุคลากร (มาสเตอร์ลิสต์ ใช้เลือกเป็นกรรมการ/ผู้ลงนาม)
- Department  : ฝ่าย/งานที่ขอจัดซื้อ (มาสเตอร์ลิสต์)
- Project     : ชื่อโครงการ (มาสเตอร์ลิสต์)
- Committee + CommitteeMember : คณะกรรมการ/ผู้ตรวจรับในแต่ละเรื่อง
- ฟิลด์เพิ่มใน Procurement (ราคากลาง, กำหนดส่งมอบ, ค่าปรับ, เลขเอกสารหลายชนิด ฯลฯ)
"""
from datetime import datetime

from sqlalchemy import (
    Column, Integer, String, Float, Text, DateTime, Date, ForeignKey, UniqueConstraint, Boolean,
    LargeBinary
)
from sqlalchemy.orm import relationship, backref

from app.database import Base


class School(Base):
    """ข้อมูลโรงเรียน (ตั้งค่าครั้งเดียว ใช้เติมหัวกระดาษเอกสาร)"""
    __tablename__ = "school"

    id = Column(Integer, primary_key=True)
    name = Column(String, default="")              # ชื่อโรงเรียน
    academic_year = Column(Integer, nullable=True) # ปีการศึกษาปัจจุบันที่โรงเรียนตั้งเอง (ครูแอดมินกดขึ้นปีใหม่) · ว่าง=คำนวณตามปฏิทิน
    address = Column(Text, default="")             # ที่อยู่ (บรรทัดเดียวสำหรับส่วนราชการ)
    district = Column(String, default="")          # อำเภอ
    province = Column(String, default="")          # จังหวัด
    area_office = Column(String, default="")       # สำนักงานเขตพื้นที่การศึกษาที่สังกัด (ใช้ในหนังสือรับรอง ฯลฯ)
    tax_id = Column(String, default="")            # เลขประจำตัวผู้เสียภาษีอากรของส่วนราชการ (หนังสือรับรอง 50 ทวิ)

    director_name = Column(String, default="")     # ชื่อผู้อำนวยการ
    director_position = Column(String, default="ผู้อำนวยการโรงเรียน")

    officer_name = Column(String, default="")      # เจ้าหน้าที่ (พัสดุ)
    head_officer_name = Column(String, default="") # หัวหน้าเจ้าหน้าที่ (พัสดุ)

    finance_officer_name = Column(String, default="")  # เจ้าหน้าที่การเงิน
    audit_members = Column(Text, default="")       # กรรมการตรวจสอบพัสดุประจำปีชุดล่าสุด JSON {members, single} (จำไว้ให้ปีหน้า)
    finance_head_name = Column(String, default="")     # หัวหน้าเจ้าหน้าที่การเงิน
    admin_officer_name = Column(String, default="")    # เจ้าหน้าที่ธุรการ
    academic_head_name = Column(String, default="")    # หัวหน้าฝ่ายวิชาการ (ผู้ลงนามคนที่ 2 บนปก ปพ.5)
    academic_head_email = Column(String, default="")   # อีเมลหัวหน้าฝ่ายวิชาการ (รับแจ้งส่งแผนการสอน)
    hr_head_email = Column(String, default="")          # อีเมลหัวหน้าฝ่ายบุคคล (รับแจ้งใบลา)
    leave_times_limit = Column(Integer, default=6)       # เกณฑ์จำนวนครั้งลาป่วย+ลากิจต่อครึ่งปี (โรงเรียนตั้งเอง)
    director_email = Column(String, default="")         # อีเมล ผอ./รองผอ. (รับแจ้งเรื่องที่รอลงนาม)
    wht_track_from = Column(String, default="")         # เริ่มคุมภาษีหัก ณ ที่จ่ายในบัญชีตั้งแต่วันที่ (YYYY-MM-DD) ว่าง = ยังไม่คุม
    thai_digits = Column(Boolean, default=False)        # เอกสาร Word ใช้เลขไทย (แปลงตอนดาวน์โหลด serve_generated)
    approval_on = Column(Boolean, default=False)        # ส่งเรื่องพัสดุ/การเงินให้ ผอ. อนุมัติในระบบ (services/approval.py)
    student_portal = Column(Boolean, default=False)     # เปิดบัญชีนักเรียน (ดูเวลาเรียน ตารางเรียน เกรดที่เผยแพร่)

    # ปีของโครงการ/แผน: "budget" = ปีงบประมาณ (ต.ค.) / "academic" = ปีการศึกษา (พ.ค.)
    project_year_mode = Column(String, default="budget")
    attendance_by_subject = Column(Boolean, default=False)  # เช็กเวลาเรียนแยกรายวิชา (ไม่ใช่รายห้อง)

    doc_prefix = Column(String, default="ศธ")      # อักษรนำเลขที่หนังสือ
    # คำสั่ง สพฐ. ที่มอบอำนาจจัดซื้อจัดจ้างให้ ผอ.โรงเรียน (อ้างในคำสั่งแต่งตั้งคณะกรรมการ)
    delegation_cmd_no = Column(String, default="")
    delegation_cmd_date = Column(DateTime, nullable=True)

    # เกณฑ์วงเงิน (บาท) ที่ใช้แบ่ง "ชุดเอกสารแบบย่อ + ผู้ตรวจรับคนเดียว"
    # ออกจาก "ชุดเต็ม + คณะกรรมการตรวจรับ" - ปรับได้ตามแต่ละโรงเรียน
    doc_set_threshold = Column(Float, default=5000.0)

    ai_api_key = Column(String, default="")        # Anthropic API key (สำหรับอ่านไฟล์ด้วย AI ทางเลือก)

    logo = Column(LargeBinary, nullable=True)      # โลโก้/ตราโรงเรียน (PNG/JPEG ย่อขนาด) เก็บใน DB
    logo_ext = Column(String, default="")          # นามสกุล png/jpg


class Person(Base):
    """รายชื่อครู/บุคลากร (มาสเตอร์ลิสต์) ใช้เลือกเป็นกรรมการหรือผู้ลงนาม + ข้อมูลงานบุคคล"""
    __tablename__ = "person"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)          # ชื่อ-นามสกุล (มีคำนำหน้า)
    position = Column(String, default="ครู")       # ตำแหน่ง
    active = Column(Boolean, default=True)
    signature = Column(String, default="")         # ไฟล์ลายเซ็น (PNG โปร่งใส) ใน data/signatures/
    # ---- ข้อมูลงานบุคคล (เพิ่มเติม, ไม่บังคับ) ----
    person_type = Column(String, default="ครู")    # ครู/ผู้บริหาร/ธุรการ/นักการ/อื่นๆ
    rank = Column(String, default="")              # วิทยฐานะ/ระดับ เช่น ครู คศ.1
    id_card = Column(String, default="")           # เลขบัตรประชาชน
    birthdate = Column(DateTime, nullable=True)    # วันเดือนปีเกิด
    start_date = Column(DateTime, nullable=True)   # วันบรรจุ/เริ่มปฏิบัติงาน
    phone = Column(String, default="")
    email = Column(String, default="")
    salary = Column(Float, default=0.0)            # เงินเดือน (สำหรับหนังสือรับรอง)
    kp7_file = Column(LargeBinary, nullable=True)  # ไฟล์ ก.พ.7 ที่อัปโหลด (จากเขต) - PDF/รูป/Word
    kp7_name = Column(String, default="")          # ชื่อไฟล์ ก.พ.7

    leaves = relationship("LeaveRecord", back_populates="person",
                          cascade="all, delete-orphan", order_by="LeaveRecord.start_date")
    travels = relationship("TravelRecord", back_populates="person",
                           cascade="all, delete-orphan", order_by="TravelRecord.start_date")
    decorations = relationship("Decoration", back_populates="person",
                               cascade="all, delete-orphan", order_by="Decoration.year")
    rank_history = relationship("RankHistory", back_populates="person",
                                cascade="all, delete-orphan", order_by="RankHistory.date")


class Department(Base):
    """ฝ่าย/งานที่ขอจัดซื้อ (มาสเตอร์ลิสต์)"""
    __tablename__ = "department"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)          # เช่น ฝ่ายบริหารงานวิชาการ


class Project(Base):
    """โครงการในแผนปฏิบัติการ (รายปี) - งบที่ตั้ง + ติดตามใช้จริง + ประวัติการปรับงบ"""
    __tablename__ = "project"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    budget = Column(Float, default=0.0)            # วงเงินงบประมาณตั้งต้น (ครั้งที่ 1)
    budget_note = Column(String, default="")       # รายละเอียด/แหล่งงบเพิ่มเติม
    plan_year = Column(Integer, nullable=True)     # ปีของแผน (พ.ศ.) - ปีงบ หรือ ปีการศึกษา ตามตั้งค่าโรงเรียน
    responsible = Column(String, default="")       # ฝ่าย/ผู้รับผิดชอบโครงการ
    active = Column(Boolean, default=True)
    # ยอดตั้งต้นของโรงเรียนที่เริ่มใช้ระบบกลางปี: เงินโครงการที่ใช้ไปก่อนมาใช้ระบบ
    # ผู้ใช้ไม่ได้กรอกตัวเลขนี้ตรง ๆ แต่ตอบว่า "ตอนนี้เหลืองบกี่บาท" แล้วระบบคำนวณให้ (หน้า /projects/start)
    spent_before = Column(Float, default=0.0)
    spent_before_at = Column(DateTime, nullable=True)   # ตั้งยอดเมื่อไร

    revisions = relationship("ProjectBudgetRevision", back_populates="project",
                             cascade="all, delete-orphan", order_by="ProjectBudgetRevision.seq")


class ProjectActivity(Base):
    """กิจกรรมในโครงการ: เรื่องจัดซื้อและขอเบิกค่าอื่นของกิจกรรมเดียวกันผูกที่นี่ (งบกิจกรรมใส่หรือไม่ใส่ก็ได้)"""
    __tablename__ = "project_activity"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("project.id"), nullable=False)
    name = Column(String, nullable=False)
    budget = Column(Float, default=0.0)
    seq = Column(Integer, default=0)


class PlanBudget(Base):
    __tablename__ = "plan_budget"
    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False, unique=True)
    mode = Column(String, nullable=False)
    start_date = Column(DateTime, nullable=False)
    end_date = Column(DateTime, nullable=False)


class PlanFunding(Base):
    __tablename__ = "plan_funding"
    __table_args__ = {"sqlite_autoincrement": True}
    id = Column(Integer, primary_key=True)
    plan_id = Column(Integer, ForeignKey("plan_budget.id"), nullable=False)
    source_key = Column(String, nullable=False, unique=True)
    kind = Column(String, nullable=False)
    name = Column(String, nullable=False)
    amount = Column(Float, nullable=False, default=0)
    snapshot_id = Column(Integer, nullable=True)
    account_item_id = Column(Integer, nullable=True)
    payload = Column(Text, nullable=False, default="{}")


class ProjectFunding(Base):
    __tablename__ = "project_funding"
    __table_args__ = (UniqueConstraint("project_id", "funding_id", name="uq_project_funding"),)
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("project.id"), nullable=False)
    funding_id = Column(Integer, ForeignKey("plan_funding.id"), nullable=False)
    amount = Column(Float, nullable=False, default=0)


class ProjectBudgetRevision(Base):
    """ประวัติการปรับงบของโครงการ (ครั้งที่ 1 แผนต้นปี, ครั้งที่ 2 ปรับกลางปี ...)
    งบปัจจุบัน = amount ของ revision ล่าสุด (ถ้าไม่มี = Project.budget)"""
    __tablename__ = "project_budget_revision"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("project.id"), nullable=False)
    seq = Column(Integer, default=1)               # ครั้งที่
    date = Column(DateTime, default=datetime.now)
    amount = Column(Float, default=0.0)            # วงเงินรวมหลังปรับครั้งนี้
    reason = Column(String, default="")            # เหตุผล/หมายเหตุการปรับ

    project = relationship("Project", back_populates="revisions")


class ProjectReport(Base):
    """รายงานผลการดำเนินงานโครงการ/กิจกรรม (1 โครงการรายงานได้หลายครั้ง เช่น แยกรายกิจกรรม)

    หัวข้อตายตัวตามรูปแบบรายงานที่โรงเรียนใช้กันทั่วไป (แนว PDCA / สนองมาตรฐานการศึกษา)
    ทุกช่องเป็นข้อความอิสระ ครูกรอกเท่าที่มี ช่องว่างจะไม่ขึ้นในเอกสาร"""
    __tablename__ = "project_report"

    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("project.id"), nullable=False)
    title = Column(String, default="")             # ชื่อกิจกรรม (ว่าง = ใช้ชื่อโครงการ)
    date_start = Column(DateTime, nullable=True)   # ระยะเวลาดำเนินการ
    date_end = Column(DateTime, nullable=True)
    location = Column(String, default="")          # สถานที่ดำเนินการ
    responsible = Column(String, default="")       # ผู้รับผิดชอบ/ผู้รายงาน
    responsible_pos = Column(String, default="")   # ตำแหน่งผู้รายงาน
    std_ref = Column(Text, default="")             # สนองมาตรฐาน/กลยุทธ์/นโยบาย

    # ---- ข้อความยาว (ย่อหน้า) ----
    memo_body = Column(Text, default="")           # เนื้อความในบันทึกข้อความนำส่ง
    preface = Column(Text, default="")             # คำนำ
    principles = Column(Text, default="")          # ๑ ความเป็นมา
    suggestions = Column(Text, default="")         # ๙ ข้อเสนอแนะ
    summary_note = Column(Text, default="")        # สรุปผลเพิ่มเติม (นอกเหนือจากที่คิดให้)

    # ---- รายการเป็นข้อ ๆ / ตาราง (เก็บเป็น JSON ในคอลัมน์ข้อความ) ----
    # เก็บเป็น JSON เพื่อไม่ต้องเพิ่มตารางย่อยอีก 6 ตาราง · อ่าน/เขียนผ่าน helper ใน router
    objectives = Column(Text, default="")          # ๒ วัตถุประสงค์      [str, ...]
    target_qty = Column(Text, default="")          # ๓.๑ เชิงปริมาณ      [str, ...]
    target_qual = Column(Text, default="")         # ๓.๒ เชิงคุณภาพ      [str, ...]
    expected = Column(Text, default="")            # ๗ ผลที่คาดว่าจะได้รับ [str, ...]
    steps_items = Column(Text, default="")         # ๔ ขั้นตอน   [{act, period, who}, ...]
    budget_items = Column(Text, default="")        # ๕ งบประมาณ [{item, pay, use, mat}, ...]
    eval_items = Column(Text, default="")          # ๖ ประเมินผล [{indicator, method, tool}, ...]
    survey_items = Column(Text, default="")        # ๘ แบบสอบถาม [{item, n4, n3, n2, n1}, ...]
    obj_results = Column(Text, default="")         # ๘ บรรลุวัตถุประสงค์ [{obj, ok}, ...]

    # ---- คงไว้เพื่อความเข้ากันได้กับข้อมูลเดิม (ไม่ได้ใช้ในฟอร์ม/เอกสารแล้ว) ----
    methods = Column(Text, default="")
    results = Column(Text, default="")
    satisfaction = Column(Text, default="")
    problems = Column(Text, default="")

    budget_planned = Column(Float, default=0.0)    # งบที่ตั้งไว้สำหรับกิจกรรมนี้
    budget_used = Column(Float, default=0.0)       # ใช้จริง
    budget_note = Column(String, default="")       # หมายเหตุงบ (แหล่งงบ ฯลฯ)

    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    project = relationship("Project")
    photos = relationship("ProjectReportPhoto", back_populates="report",
                          cascade="all, delete-orphan",
                          order_by="ProjectReportPhoto.seq, ProjectReportPhoto.id")


class ProjectReportPhoto(Base):
    """ภาพกิจกรรมประกอบรายงาน (เก็บใน DB เพื่อให้รวมอยู่ในไฟล์สำรองข้อมูลด้วย)"""
    __tablename__ = "project_report_photo"

    id = Column(Integer, primary_key=True)
    report_id = Column(Integer, ForeignKey("project_report.id"), nullable=False)
    seq = Column(Integer, default=0)               # ลำดับที่แสดงในเอกสาร
    caption = Column(String, default="")           # คำบรรยายใต้ภาพ
    image = Column(LargeBinary, nullable=True)     # JPEG ย่อแล้ว

    report = relationship("ProjectReport", back_populates="photos")


class Vendor(Base):
    """ผู้ขาย / ผู้รับจ้าง"""
    __tablename__ = "vendor"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)          # ชื่อ-นามสกุล หรือชื่อร้าน
    tax_id = Column(String, default="")            # เลขประจำตัวผู้เสียภาษี
    address = Column(Text, default="")             # ที่อยู่
    phone = Column(String, default="")             # เบอร์โทร
    bank_account = Column(String, default="")      # เลขบัญชีธนาคาร
    owner_name = Column(String, default="")        # ชื่อเจ้าของ/ผู้มีอำนาจลงนาม (นาย/นาง/นางสาว...)

    procurements = relationship("Procurement", back_populates="vendor")


class Procurement(Base):
    """เรื่องจัดซื้อ/จัดจ้าง 1 เรื่อง = แม่ของทุกอย่าง"""
    __tablename__ = "procurement"
    staff_snapshot = Column(Text, default="")  # Names chosen for this case, independent of school defaults

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)  # ปีงบประมาณ พ.ศ. เช่น 2569

    subject = Column(String, nullable=False)       # ชื่อเรื่อง/รายการที่จัดซื้อ
    project_name = Column(String, default="")      # ชื่อโครงการ (ข้อความ - คงไว้เพื่อความเข้ากันได้)
    project_id = Column(Integer, ForeignKey("project.id"), nullable=True)  # ผูกกับโครงการในแผน
    activity_id = Column(Integer, nullable=True)   # กิจกรรมในโครงการ (ProjectActivity)
    department = Column(String, default="")        # ฝ่าย/งานที่ขอ
    purpose = Column(Text, default="")             # เหตุผลความจำเป็น

    proc_type = Column(String, default="ซื้อ")     # ซื้อ / จ้าง
    method = Column(String, default="เฉพาะเจาะจง") # วิธีจัดซื้อจัดจ้าง
    proc_case = Column(String, default="normal")   # รูปแบบ/ชุดเอกสาร: normal/w804/w119t1/w119t2
    case_extra = Column(Text, default="")          # ฟิลด์เสริมเฉพาะรูปแบบ (เก็บเป็น JSON)

    budget_source = Column(String, default="เงินอุดหนุน")  # แหล่งงบประมาณ
    total_amount = Column(Float, default=0.0)      # วงเงินรวม (บาท)
    price_ref_source = Column(String, default="การสืบราคาจากท้องตลาด")  # ที่มาราคากลาง
    price_ref = Column(Float, default=0.0)         # ราคากลาง (บาท) 0 = ใช้ยอดรวมรายการ
    # บันทึกขอใช้งบประมาณ (เอกสารต้นเรื่อง ออกหรือไม่ก็ได้)
    budget_memo_on = Column(Boolean, default=False)
    budget_memo_no = Column(String, default="")            # เลขบันทึก (รันจากทะเบียนบันทึกข้อความ)
    budget_owner = Column(String, default="")              # ผู้รับผิดชอบโครงการ/กิจกรรม (ข้าพเจ้า)
    budget_activity_date = Column(DateTime, nullable=True) # วันที่จัดกิจกรรม
    budget_extra = Column(Text, default="")                # ค่าใช้จ่ายอื่น JSON [{type,name,qty,unit,price}]

    delivery_days = Column(Integer, default=7)     # กำหนดส่งมอบภายใน (วัน)
    # ---- ใช้ใน TOR/ขอบเขตของงาน ตามระเบียบฯ ข้อ 21 ----
    objective = Column(Text, default="")           # วัตถุประสงค์ (เว้นว่าง = ใช้เหตุผลความจำเป็น)
    quote_valid_days = Column(Integer, default=30) # ผู้เสนอราคาต้องยืนราคาไม่น้อยกว่ากี่วัน
    warranty_text = Column(String, default="1 ปี") # รับประกันความชำรุดบกพร่องไม่น้อยกว่า
    fix_days = Column(Integer, default=7)          # ต้องซ่อมแก้ไขให้ใช้การได้ภายในกี่วันนับจากแจ้ง
    penalty_rate = Column(Float, default=0.10)     # อัตราค่าปรับ ร้อยละต่อวัน
    overdue_days = Column(Integer, default=0)      # ส่งมอบเกินกำหนด (วัน) -> คำนวณค่าปรับ

    vat_mode = Column(String, default="none")      # none = ไม่คิด VAT, include = ราคารวม VAT 7%
    wht_rate = Column(Float, default=0.0)          # อัตราภาษีหัก ณ ที่จ่าย (% ของมูลค่าก่อน VAT)
    order_signer = Column(String, default="director")  # ผู้ลงนามใบสั่ง: director / head_officer

    delivery_note_no = Column(String, default="")  # เลขที่ใบส่งของ (งานซื้อ)
    delivery_note_book = Column(String, default="")  # เล่มที่ใบส่งของ

    # โหมดตรวจรับ: "single" = ผู้ตรวจรับคนเดียว (โดยอนุโลม) / "committee" = คณะกรรมการ
    inspection_mode = Column(String, default="single")

    # เลขเอกสารแต่ละชนิด (เสนออัตโนมัติ แก้เองได้) - เก็บเป็นข้อความ เช่น "68/2569"
    memo_no = Column(String, default="")           # รายงานขอซื้อ/จ้าง (เลขหลัก ใช้ในทะเบียน)
    spec_memo_no = Column(String, default="")      # บันทึกแต่งตั้ง กก.กำหนดคุณลักษณะ
    result_memo_no = Column(String, default="")    # รายงานผลพิจารณาและขออนุมัติสั่งซื้อ
    inspect_memo_no = Column(String, default="")   # บันทึกเสนอผลตรวจรับ+ขอเบิกจ่าย
    command_no = Column(String, default="")        # คำสั่งแต่งตั้งคณะกรรมการตรวจรับ
    order_no = Column(String, default="")          # ใบสั่งซื้อ/ใบสั่งจ้าง

    status = Column(String, default="ร่าง")        # ร่าง/อนุมัติ/ตรวจรับแล้ว/เบิกจ่ายแล้ว

    vendor_id = Column(Integer, ForeignKey("vendor.id"), nullable=True)
    # "จ่ายแล้วก่อนเริ่มใช้ระบบ": เรื่องที่จ่ายเงินไปก่อนเริ่มลงเงินในระบบ (ยอดยกมาหักไปแล้ว)
    # ไม่สร้างรายการเงิน แค่ย้ายจาก "รอจ่าย" ไปนับเป็น "ก่อนเริ่มระบบ" งบโครงการที่ใช้ไปเท่าเดิม
    paid_before_system = Column(Boolean, default=False)
    paid_before_marked_at = Column(DateTime, nullable=True)
    request_date = Column(DateTime, default=datetime.now)   # วันที่รายงานขอซื้อ
    # วันที่ที่เกิดภายหลัง (แก้ไขได้ในหน้ารายละเอียด)
    quotation_no = Column(String, default="")              # เลขที่ใบเสนอราคา (ผู้ขายออกให้ · ใช้กรอก e-GP)
    quotation_date = Column(DateTime, nullable=True)       # วันที่ใบเสนอราคา
    order_date = Column(DateTime, nullable=True)            # วันที่ใบสั่งซื้อ/สั่งจ้าง
    delivery_due_date = Column(DateTime, nullable=True)     # ครบกำหนดส่งมอบ
    delivery_date = Column(DateTime, nullable=True)         # วันที่ส่งมอบจริง (ใบส่งมอบงาน)
    inspect_date = Column(DateTime, nullable=True)          # วันที่ตรวจรับพัสดุ
    spec_memo_date = Column(DateTime, nullable=True)        # วันที่แต่งตั้ง กก.กำหนดคุณลักษณะ
    spec_cmd_no = Column(String, default="")                # เลขที่คำสั่งแต่งตั้ง กก.กำหนดคุณลักษณะ (TOR)
    spec_cmd_date = Column(DateTime, nullable=True)         # วันที่คำสั่งแต่งตั้ง กก.กำหนดคุณลักษณะ
    winner_no = Column(String, default="")                  # เลขที่ประกาศผู้ชนะ (ใช้กรอก e-GP)
    winner_date = Column(DateTime, nullable=True)           # วันที่ประกาศผู้ชนะการเสนอราคา
    purchase_cmd_no = Column(String, default="")            # เลขที่คำสั่งแต่งตั้ง กก.ซื้อ/จ้าง
    purchase_cmd_date = Column(DateTime, nullable=True)     # วันที่คำสั่งแต่งตั้ง กก.ซื้อ/จ้าง
    result_memo_date = Column(DateTime, nullable=True)      # วันที่รายงานผลพิจารณา
    command_date = Column(DateTime, nullable=True)          # วันที่คำสั่งแต่งตั้งผู้ตรวจรับ
    file_path = Column(String, default="")                 # ไฟล์ต้นฉบับที่อัปโหลด (สร้างเรื่องจากไฟล์)
    created_at = Column(DateTime, default=datetime.now)

    vendor = relationship("Vendor", back_populates="procurements")
    items = relationship("ProcurementItem", back_populates="procurement",
                         cascade="all, delete-orphan")
    committees = relationship("Committee", back_populates="procurement",
                             cascade="all, delete-orphan")
    documents = relationship("Document", back_populates="procurement",
                            cascade="all, delete-orphan")

    @property
    def doc_no(self) -> str:
        """ความเข้ากันได้ย้อนหลัง: เลขหลัก = เลขรายงานขอซื้อ"""
        return self.memo_no or ""


class ProcurementItem(Base):
    """รายการพัสดุย่อยในแต่ละเรื่อง"""
    __tablename__ = "procurement_item"

    id = Column(Integer, primary_key=True)
    procurement_id = Column(Integer, ForeignKey("procurement.id"), nullable=False)

    name = Column(String, nullable=False)          # ชื่อพัสดุ
    quantity = Column(Float, default=1)            # จำนวน
    unit = Column(String, default="หน่วย")         # หน่วยนับ
    unit_price = Column(Float, default=0.0)        # ราคาต่อหน่วย
    cost_type = Column(String, default="")         # ประเภทค่าใช้จ่าย (ว่าง = ตามประเภทเรื่อง ซื้อ=ค่าวัสดุ จ้าง=ค่าใช้สอย)
    spec = Column(Text, default="")                # คุณลักษณะเฉพาะของรายการนี้ (คอลัมน์ในตาราง TOR)

    procurement = relationship("Procurement", back_populates="items")

    @property
    def amount(self) -> float:
        return (self.quantity or 0) * (self.unit_price or 0)


class Contract(Base):
    """ทะเบียนคุมสัญญา/ใบสั่งซื้อ-สั่งจ้าง/ข้อตกลง - ติดตามวันครบกำหนดและแจ้งเตือน"""
    __tablename__ = "contract"

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)   # ปีงบประมาณ พ.ศ.
    contract_no = Column(String, default="")        # เลขที่สัญญา/ใบสั่ง
    ctype = Column(String, default="ใบสั่งจ้าง")     # สัญญาจ้าง/สัญญาซื้อ/ใบสั่งจ้าง/ใบสั่งซื้อ/ข้อตกลง
    party = Column(String, default="")              # คู่สัญญา (ผู้ขาย/ผู้รับจ้าง)
    subject = Column(String, default="")            # เรื่อง/งาน
    amount = Column(Float, default=0.0)             # วงเงิน
    sign_date = Column(DateTime, nullable=True)     # วันที่ทำสัญญา/ใบสั่ง
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)      # วันสิ้นสุด/ครบกำหนดส่งมอบ (ใช้แจ้งเตือน)
    warranty_end = Column(DateTime, nullable=True)  # สิ้นสุดประกัน (ถ้ามี)
    status = Column(String, default="ระหว่างดำเนินการ")  # ระหว่างดำเนินการ/ส่งมอบแล้ว/ตรวจรับแล้ว/สิ้นสุด
    source = Column(String, default="manual")       # manual / procurement / lunch
    ref_id = Column(Integer, nullable=True)         # id ต้นทาง (procurement/lunch round)
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)


class ProcurementPlan(Base):
    """แผนการจัดซื้อจัดจ้างประจำปีงบประมาณ (ต้องประกาศเผยแพร่ต้นปีงบตามระเบียบ ม.11)"""
    __tablename__ = "procurement_plan"

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)   # ปีงบประมาณ พ.ศ.
    seq = Column(Integer, default=0)                # ลำดับ
    name = Column(String, nullable=False)           # รายการ/โครงการที่จะจัดซื้อจัดจ้าง
    budget = Column(Float, default=0.0)             # งบประมาณโดยประมาณ (บาท)
    method = Column(String, default="เฉพาะเจาะจง")  # วิธีที่คาดว่าจะใช้
    expected_period = Column(String, default="")    # เดือน/ปีที่คาดว่าจะประกาศจัดซื้อ เช่น "ตุลาคม 2568"
    source = Column(String, default="เงินอุดหนุน")  # แหล่งเงิน
    project_id = Column(Integer, ForeignKey("project.id"), nullable=True)  # ผูกโครงการในแผน (ถ้าดึงมา)
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)


class Student(Base):
    """ทะเบียนนักเรียนกลางของโรงเรียน (ใช้ซ้ำทุกปี) - ข้อมูลหลักเหมือนบุคลากร/ผู้ขาย
    งานภาวะโภชนาการดึงรายชื่อจากที่นี่เข้าโครงการรายปีเพื่อบันทึกน้ำหนัก/ส่วนสูง"""
    __tablename__ = "student"

    id = Column(Integer, primary_key=True)
    student_no = Column(String, default="")         # เลขประจำตัวนักเรียน (ไม่บังคับ)
    name = Column(String, nullable=False)           # ชื่อ-นามสกุล
    sex = Column(String, default="")                # M/F
    birthdate = Column(DateTime, nullable=True)     # วันเกิด
    level = Column(String, default="")              # ระดับชั้น เช่น ป.1
    room = Column(String, default="")               # ห้อง เช่น 1 (คู่กับ level -> "ป.1/1") ว่างได้ถ้าชั้นละห้อง
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)
    # ---- ข้อมูลทะเบียนเพิ่มเติม (ปพ.6) ----
    # ตั้งใจไม่เก็บข้อมูลอ่อนไหวของนักเรียน (เลขบัตรประชาชน · ที่อยู่ · เบอร์โทร ·
    # บิดามารดา/ผู้ปกครอง · เชื้อชาติ · ศาสนา · หมู่เลือด · โรคประจำตัว · รูปถ่าย)
    # เอกสาร ปพ.6 จะเว้นช่องว่างไว้ให้ครูเขียน/ติดรูปเอง - ดู STUDENT_PERSONAL_FIELDS
    nationality = Column(String, default="")        # สัญชาติ
    enroll_date = Column(DateTime, nullable=True)   # วันเข้าเรียน
    prev_school = Column(String, default="")        # โรงเรียนเดิม

    measures = relationship("StudentMeasure", back_populates="student",
                            cascade="all, delete-orphan",
                            order_by="StudentMeasure.term, StudentMeasure.times")


class StudentMeasure(Base):
    """การชั่งน้ำหนัก/วัดส่วนสูงของนักเรียน 1 ครั้ง (ผูกทะเบียนกลางโดยตรง มีปีการศึกษา)
    เก็บที่ส่วนกลางเพื่อใช้ร่วมทั้งงานภาวะโภชนาการ (อาหารกลางวัน) สมุดพก ปพ.6 และสมุดพกอนุบาล
    คีย์ตรรกะ = (student_id, year, term, times) · ภาคเรียนละ 2 ครั้ง = 4 ครั้งต่อปี
    (แบบบันทึกของทางราชการให้ช่องชั่งภาคเรียนละ 2 ครั้ง)"""
    __tablename__ = "student_measure"
    __table_args__ = (UniqueConstraint("student_id", "year", "term", "times",
                                       name="uq_student_measure"),)

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("student.id"), nullable=False)
    year = Column(Integer, nullable=False)          # ปีการศึกษา (พ.ศ.)
    term = Column(Integer, default=1)               # ภาคเรียน 1 / 2
    times = Column(Integer, default=1)              # ครั้งที่ 1 / 2 ของภาคเรียนนั้น
    date = Column(DateTime, nullable=True)          # วันที่ชั่ง
    weight = Column(Float, default=0.0)             # กก.
    height = Column(Float, default=0.0)             # ซม.
    created_at = Column(DateTime, default=datetime.now)

    student = relationship("Student", back_populates="measures")


class ArrivalSetting(Base):
    """ตั้งค่าช่วงเวลามาเรียน (งานบริหารทั่วไป) - มีแถวเดียวต่อโรงเรียน
    มาทันแถว = เวลามา <= ontime_end · สาย = หลัง ontime_end (ถึง late_end)"""
    __tablename__ = "arrival_setting"

    id = Column(Integer, primary_key=True)
    ontime_start = Column(String, default="07:00")   # เริ่มรับเข้าแถว
    ontime_end = Column(String, default="08:00")     # มาทันแถวถึงเวลานี้ (<= = ทัน)
    late_end = Column(String, default="09:00")       # สิ้นสุดช่วงสาย


class Arrival(Base):
    """บันทึกการเข้าแถวของนักเรียน 1 คน 1 วัน (คลิกชื่อ = ลงเวลาที่กดทันที)"""
    __tablename__ = "arrival"
    __table_args__ = (UniqueConstraint("student_id", "date", name="uq_arrival_student_date"),)

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("student.id"), nullable=False)
    date = Column(String, nullable=False)            # ISO 'YYYY-MM-DD'
    time = Column(String, default="")                # 'HH:MM'
    status = Column(String, default="ontime")        # ontime / late
    created_at = Column(DateTime, default=datetime.now)

    student = relationship("Student")


class BehaviorSetting(Base):
    """ตั้งค่าคะแนนความประพฤติ (แถวเดียวต่อโรงเรียน) ระเบียบ ศธ. ว่าด้วยการลงโทษนักเรียน 2548 ข้อ 9
    ให้แต่ละโรงเรียนกำหนดเอง ระบบจึงให้ตั้งคะแนนเต็ม เกณฑ์ และการหักอัตโนมัติจากการเข้าแถวได้"""
    __tablename__ = "behavior_setting"

    id = Column(Integer, primary_key=True)
    full = Column(Integer, default=100)              # คะแนนเริ่มต้นต่อปีการศึกษา
    warn_parent = Column(Integer, default=70)        # ต่ำกว่านี้ = เชิญผู้ปกครองพบ
    warn_probation = Column(Integer, default=50)     # ต่ำกว่านี้ = ทำทัณฑ์บน (ข้อ 8 ต้องทำเป็นหนังสือ)
    auto_late = Column(Integer, default=0)           # หักอัตโนมัติเมื่อเข้าแถว "สาย" (0 = ไม่หัก)
    auto_skip = Column(Integer, default=0)           # หักอัตโนมัติเมื่อ "โดดแถว"


class BehaviorRule(Base):
    """รายการความผิด (หัก) / ความดี (เพิ่ม) ที่โรงเรียนตั้งเอง"""
    __tablename__ = "behavior_rule"

    id = Column(Integer, primary_key=True)
    kind = Column(String, default="minus")           # minus / plus
    name = Column(String, nullable=False)
    points = Column(Integer, default=5)              # จำนวนบวกเสมอ เครื่องหมายมาจาก kind
    seq = Column(Integer, default=0)
    active = Column(Boolean, default=True)


class BehaviorRecord(Base):
    """ประวัติการหัก/เพิ่มคะแนนรายครั้ง (หลักฐานตามข้อ 9) ไม่แก้ทับ ลบได้แต่เก็บว่าใครลบไว้ใน audit"""
    __tablename__ = "behavior_record"

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("student.id"), nullable=False, index=True)
    year = Column(Integer, nullable=False, index=True)     # ปีการศึกษา (คะแนนเริ่มใหม่ทุกปี)
    date = Column(String, nullable=False)                  # ISO
    points = Column(Integer, nullable=False)               # ติดลบ = หัก บวก = เพิ่ม/ซ่อม
    label = Column(String, default="")                     # ชื่อรายการ ณ ตอนบันทึก
    rule_id = Column(Integer, nullable=True)
    source = Column(String, default="manual")              # manual / repair / late / skip
    note = Column(String, default="")
    by_name = Column(String, default="")
    by_pid = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.now)


class BehaviorLetter(Base):
    """หนังสือเชิญผู้ปกครอง / บันทึกทัณฑ์บน ที่ออกแล้ว (เก็บไว้เป็นหลักฐาน ข้อ 8-9 พิมพ์ซ้ำได้)"""
    __tablename__ = "behavior_letter"

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("student.id"), nullable=False, index=True)
    year = Column(Integer, nullable=False)
    kind = Column(String, default="probation")       # probation / parent
    date = Column(String, nullable=False)            # ISO วันที่ออกหนังสือ
    cases = Column(String, default="")               # ทัณฑ์บน: เลขกรณีตามข้อ 8 เช่น "1,3"
    facts = Column(Text, default="")                 # พฤติการณ์
    meet = Column(String, default="")                # หนังสือเชิญ: วันเวลานัดพบ (ข้อความ)
    score = Column(Integer, nullable=True)           # คะแนนคงเหลือ ณ วันออกหนังสือ
    by_name = Column(String, default="")
    by_pid = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.now)


class SavingsTxn(Base):
    """ธนาคารโรงเรียน (โรงเรียนเก็บเงินเอง): ฝาก/ถอนรายคน ไม่แก้ทับ แก้ผิดด้วยการยกเลิกรายการแล้วบันทึกใหม่"""
    __tablename__ = "savings_txn"

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("student.id"), nullable=False, index=True)
    date = Column(String, nullable=False, index=True)      # ISO
    kind = Column(String, nullable=False)                  # dep (ฝาก) / wd (ถอน)
    amount = Column(Float, nullable=False)
    note = Column(String, default="")
    by_name = Column(String, default="")
    by_pid = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.now)
    void = Column(Boolean, default=False)                  # ยกเลิกแล้ว (ไม่นับยอด แต่ยังเห็นในประวัติ)
    void_reason = Column(String, default="")
    void_by = Column(String, default="")
    void_at = Column(DateTime, nullable=True)


class SavingsLock(Base):
    """ปิดยอดรายเดือน: เดือนที่ปิดแล้วบันทึกหรือยกเลิกรายการย้อนหลังไม่ได้"""
    __tablename__ = "savings_lock"

    id = Column(Integer, primary_key=True)
    month = Column(String, nullable=False, unique=True)    # YYYY-MM
    by_name = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)


class StaffDuty(Base):
    """หน้าที่/งานพิเศษที่ระบบยังไม่รู้เอง (หัวหน้ากลุ่มสาระ เจ้าหน้าที่การเงิน ครูเวร ...) ใช้คิดภาระงาน"""
    __tablename__ = "staff_duty"

    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=False, index=True)
    year = Column(Integer, nullable=False, index=True)     # ปีการศึกษา
    name = Column(String, nullable=False)
    weight = Column(Float, default=1.0)                    # น้ำหนักภาระงาน
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)


class WorkloadSetting(Base):
    """น้ำหนักภาระงาน (แถวเดียวต่อโรงเรียน) ค่าเริ่มต้นเป็นค่ากลางที่ระบบตั้ง ไม่ได้มาจากระเบียบ แก้ได้"""
    __tablename__ = "workload_setting"

    id = Column(Integer, primary_key=True)
    w_period = Column(Float, default=1.0)       # ต่อคาบสอน/สัปดาห์
    w_homeroom = Column(Float, default=3.0)     # ครูประจำชั้น (ต่อห้อง)
    w_cohome = Column(Float, default=1.5)       # ครูคู่ชั้น (ต่อห้อง)
    w_sub = Column(Float, default=0.2)          # ต่อคาบสอนแทน (ทั้งปี)
    w_proc = Column(Float, default=0.5)         # ต่อการเป็นกรรมการจัดซื้อ/ตรวจรับ 1 เรื่อง
    w_lunch = Column(Float, default=0.5)        # ต่อการเป็นกรรมการอาหารกลางวัน 1 ชุด
    w_trip = Column(Float, default=1.0)         # ต่อการควบคุมทัศนศึกษา 1 ครั้ง
    w_project = Column(Float, default=1.0)      # ต่อการเป็นผู้รับผิดชอบโครงการ 1 โครงการ
    high_pct = Column(Integer, default=130)     # เกินค่าเฉลี่ยกี่ % = ภาระงานสูง
    low_pct = Column(Integer, default=70)       # ต่ำกว่าค่าเฉลี่ยกี่ % = ภาระงานน้อย


class ItemCatalog(Base):
    """คลังรายการพัสดุมาตรฐาน (ใช้ซ้ำ) - พิมพ์ชื่อครั้งเดียว เลือกใช้ในเรื่องจัดซื้อทุกครั้ง
    ระบบเติมให้อัตโนมัติจากรายการที่เคยกรอก (dedupe ตามชื่อ)"""
    __tablename__ = "item_catalog"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)              # ชื่อพัสดุ
    unit = Column(String, default="ชิ้น")             # หน่วยนับ
    unit_price = Column(Float, default=0.0)            # ราคาต่อหน่วยล่าสุด
    category = Column(String, default="")             # กลุ่ม/ประเภท (ไม่บังคับ)
    created_at = Column(DateTime, default=datetime.now)


class Committee(Base):
    """
    คณะกรรมการ/ผู้ตรวจรับในแต่ละเรื่อง
    kind: "spec" = กำหนดคุณลักษณะ/ราคากลาง, "inspect" = ตรวจรับพัสดุ,
          "purchase" = คณะกรรมการซื้อหรือจ้าง (ไม่บังคับ)
    mode: "single" = คนเดียว, "committee" = คณะกรรมการ
    """
    __tablename__ = "committee"

    id = Column(Integer, primary_key=True)
    procurement_id = Column(Integer, ForeignKey("procurement.id"), nullable=False)
    kind = Column(String, default="inspect")
    mode = Column(String, default="committee")

    procurement = relationship("Procurement", back_populates="committees")
    members = relationship("CommitteeMember", back_populates="committee",
                          cascade="all, delete-orphan", order_by="CommitteeMember.seq")


class CommitteeMember(Base):
    """กรรมการแต่ละคนในคณะกรรมการ"""
    __tablename__ = "committee_member"

    id = Column(Integer, primary_key=True)
    committee_id = Column(Integer, ForeignKey("committee.id"), nullable=False)

    name = Column(String, nullable=False)          # ชื่อ-นามสกุล
    position = Column(String, default="ครู")       # ตำแหน่ง
    role = Column(String, default="กรรมการ")       # ประธานกรรมการ/กรรมการ/กรรมการและเลขานุการ/ผู้ตรวจรับ
    seq = Column(Integer, default=0)               # ลำดับ

    committee = relationship("Committee", back_populates="members")


class DocNumberCounter(Base):
    """
    ตัวรันเลขทะเบียน - แยกตาม (ชนิดเอกสาร + ปีงบประมาณ)
    ชนิด: memo (บันทึกข้อความรวม), command (คำสั่ง),
          purchase_order (ใบสั่งซื้อ), hire_order (ใบสั่งจ้าง)
    """
    __tablename__ = "doc_number_counter"
    __table_args__ = (
        UniqueConstraint("doc_type", "fiscal_year", name="uq_doctype_year"),
    )

    id = Column(Integer, primary_key=True)
    doc_type = Column(String, nullable=False)
    fiscal_year = Column(Integer, nullable=False)
    last_number = Column(Integer, default=0)


class IssuedDocNo(Base):
    """ทะเบียนเลขหนังสือกลาง - บันทึกทุกเลขที่ถูกใช้จริง (ทุกงาน) ต่อชนิด/ปีงบ
    ใช้ตรวจเลขซ้ำ/เลขเลยมาแล้ว และเป็นทะเบียนเลขรวมของโรงเรียน"""
    __tablename__ = "issued_doc_no"
    __table_args__ = (
        UniqueConstraint("doc_type", "fiscal_year", "seq", name="uq_issued_type_year_seq"),
    )

    id = Column(Integer, primary_key=True)
    doc_type = Column(String, nullable=False)      # memo / command / outgoing / incoming / ...
    fiscal_year = Column(Integer, nullable=False)
    seq = Column(Integer, nullable=False)          # เลขลำดับ
    full_no = Column(String, default="")           # เลขเต็ม เช่น 68/2569
    source = Column(String, default="")            # admin / procurement / finance
    ref_id = Column(Integer, nullable=True)         # id ของเรื่องต้นทาง
    subject = Column(String, default="")           # เรื่อง (ไว้แสดงว่าเลขนี้ของอะไร)
    date = Column(DateTime, default=datetime.now)


class Document(Base):
    """เอกสารที่สร้างออกมาแล้ว (เก็บประวัติ + ที่อยู่ไฟล์)"""
    __tablename__ = "document"

    id = Column(Integer, primary_key=True)
    procurement_id = Column(Integer, ForeignKey("procurement.id"), nullable=False)

    doc_kind = Column(String, nullable=False)      # ชนิดเอกสาร
    file_path = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

    procurement = relationship("Procurement", back_populates="documents")


# ============================================================
# งานธุรการ: ทะเบียนหนังสือรับ-ส่ง / บันทึกข้อความ / คำสั่ง
# ============================================================

class IncomingLetter(Base):
    """ทะเบียนหนังสือรับ (หนังสือที่รับเข้ามาจากหน่วยงานภายนอก)"""
    __tablename__ = "incoming_letter"

    id = Column(Integer, primary_key=True)
    edit_log = Column(Text, default="")            # ประวัติแก้ไขข้อมูลทะเบียน (JSON, services/letter_edit.py)
    fiscal_year = Column(Integer, nullable=False)
    calendar_year = Column(Integer, nullable=True, index=True)  # ปีทะเบียนรับ (ปีปฏิทิน); None = รอตรวจปีเดิม
    recv_no = Column(Integer, default=0)           # เลขทะเบียนรับ (รันอัตโนมัติ)
    recv_date = Column(DateTime, nullable=True)     # วันที่รับ
    letter_no = Column(String, default="")          # ที่หนังสือ (ของผู้ส่ง)
    letter_date = Column(DateTime, nullable=True)   # ลงวันที่ (ของหนังสือ)
    from_org = Column(String, default="")           # จาก (หน่วยงาน)
    to_person = Column(String, default="")          # มอบให้/ถึง
    subject = Column(String, default="")            # เรื่อง
    action_note = Column(String, default="")        # การปฏิบัติ/หมายเหตุ
    file_path = Column(String, default="")          # ไฟล์ PDF ต้นฉบับที่แนบ (จาก AMSS)
    created_at = Column(DateTime, default=datetime.now)
    # เวียนหนังสือ: '' = ยังไม่เวียน, director = รอ ผอ. สั่งการ, sent = เวียนถึงครูแล้ว
    route_status = Column(String, default="")
    route_note = Column(Text, default="")           # ธุรการเสนอ ผอ.
    director_order = Column(Text, default="")       # ข้อสั่งการ ผอ.
    director_name = Column(String, default="")      # ผู้สั่งการ (ชื่อ)
    director_sig = Column(String, default="")       # ไฟล์ลายเซ็นผู้สั่งการ ณ ตอนสั่ง
    director_at = Column(DateTime, nullable=True)
    route_by = Column(String, default="")           # ธุรการผู้เสนอ (ชื่อ) ใช้ในเกษียณ
    route_sig = Column(String, default="")          # ไฟล์ลายเซ็นธุรการ ณ ตอนเสนอ
    route_at = Column(DateTime, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    recipients = relationship("LetterRecipient", back_populates="letter",
                              cascade="all, delete-orphan", order_by="LetterRecipient.id")


class LetterRecipient(Base):
    """ผู้รับหนังสือเวียน 1 คน + เวลารับทราบ"""
    __tablename__ = "letter_recipient"

    id = Column(Integer, primary_key=True)
    letter_id = Column(Integer, ForeignKey("incoming_letter.id"), nullable=False, index=True)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=False, index=True)
    name = Column(String, default="")               # ชื่อ ณ ตอนเวียน (เผื่อแก้ทะเบียนบุคลากรภายหลัง)
    ack_at = Column(DateTime, nullable=True)        # รับทราบเมื่อ
    ack_by = Column(String, default="")             # '' = รับทราบเอง, อื่นๆ = ชื่อธุรการที่บันทึกแทน
    email_status = Column(String, default="")       # '' ยังไม่ส่ง / sending / sent / failed / none (ไม่มีอีเมล)
    email_at = Column(DateTime, nullable=True)      # ส่งอีเมลล่าสุดเมื่อ
    email_to = Column(String, default="")           # ส่งไปที่อีเมลไหน
    created_at = Column(DateTime, default=datetime.now)
    letter = relationship("IncomingLetter", back_populates="recipients")
    task = relationship("LetterTask", back_populates="recipient", uselist=False,
                        cascade="all, delete-orphan", single_parent=True)


class LetterTask(Base):
    """An optional assignment for one recipient; old letters need no backfill."""
    __tablename__ = "letter_task"
    id = Column(Integer, primary_key=True)
    recipient_id = Column(Integer, ForeignKey("letter_recipient.id"), nullable=False, unique=True)
    instruction = Column(Text, default="")
    due_at = Column(DateTime, nullable=True)
    status = Column(String, default="pending", nullable=False)
    version = Column(Integer, default=0, nullable=False)
    recipient = relationship("LetterRecipient", back_populates="task")
    reports = relationship("LetterTaskReport", back_populates="task", cascade="all, delete-orphan",
                           order_by="LetterTaskReport.id")


class LetterTaskReport(Base):
    """Keep every submission and review, including returned versions."""
    __tablename__ = "letter_task_report"
    id = Column(Integer, primary_key=True)
    task_id = Column(Integer, ForeignKey("letter_task.id"), nullable=False, index=True)
    body = Column(Text, default="")
    file_path = Column(String, default="")
    file_name = Column(String, default="")
    submitted_at = Column(DateTime, default=datetime.now)
    status = Column(String, default="submitted")
    review_note = Column(Text, default="")
    reviewed_at = Column(DateTime, nullable=True)
    reviewed_by = Column(String, default="")
    task = relationship("LetterTask", back_populates="reports")


class OutgoingLetter(Base):
    """ทะเบียนหนังสือส่ง (หนังสือออกภายนอก เลขที่ ศธ.../เลข)"""
    __tablename__ = "outgoing_letter"

    id = Column(Integer, primary_key=True)
    edit_log = Column(Text, default="")            # ประวัติแก้ไขข้อมูลทะเบียน (JSON, services/letter_edit.py)
    fiscal_year = Column(Integer, nullable=False)
    send_seq = Column(Integer, default=0)           # เลขลำดับหนังสือส่ง
    send_no = Column(String, default="")            # เลขที่เต็ม เช่น ศธ 04123/45
    date = Column(DateTime, nullable=True)          # ลงวันที่
    to_org = Column(String, default="")             # ถึง (หน่วยงานปลายทาง)
    subject = Column(String, default="")            # เรื่อง
    file_path = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)


class OfficeMemo(Base):
    """บันทึกข้อความภายใน (ใช้เลขชุด 'memo' ร่วมกับทุกงานในโรงเรียน)"""
    __tablename__ = "office_memo"

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    memo_no = Column(String, default="")            # เลขที่บันทึก เช่น 68/2569
    seq = Column(Integer, default=0)
    date = Column(DateTime, nullable=True)
    from_dept = Column(String, default="")          # ส่วนราชการ/ฝ่ายที่ออก
    to_person = Column(String, default="")          # เรียน
    subject = Column(String, default="")            # เรื่อง
    body = Column(Text, default="")                 # เนื้อหา (หลายย่อหน้า)
    signer_name = Column(String, default="")        # ผู้ลงนาม
    signer_position = Column(String, default="")    # ตำแหน่งผู้ลงนาม
    file_path = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)


class SchoolOrder(Base):
    """คำสั่งโรงเรียน (ใช้เลขชุด 'command' ร่วมทั้งโรงเรียน)"""
    __tablename__ = "school_order"

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    order_no = Column(String, default="")           # เลขที่คำสั่ง เช่น 12/2569
    seq = Column(Integer, default=0)
    date = Column(DateTime, nullable=True)
    subject = Column(String, default="")            # เรื่อง
    body = Column(Text, default="")                 # เนื้อหาคำสั่ง
    file_path = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)


class OfficialLetter(Base):
    """หนังสือราชการภายนอก (เลขที่ใช้ชุด 'outgoing' ร่วมกับทะเบียนหนังสือส่ง)"""
    __tablename__ = "official_letter"

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    doc_no = Column(String, default="")             # เลขที่หนังสือ เช่น ศธ 04123/45
    seq = Column(Integer, default=0)
    date = Column(DateTime, nullable=True)          # ลงวันที่
    subject = Column(String, default="")            # เรื่อง
    to = Column(String, default="")                 # เรียน (ผู้รับ)
    ref = Column(String, default="")                # อ้างถึง
    enclosure = Column(String, default="")          # สิ่งที่ส่งมาด้วย
    body = Column(Text, default="")                 # เนื้อความ (หลายย่อหน้า)
    closing = Column(String, default="ขอแสดงความนับถือ")  # คำลงท้าย
    signer_name = Column(String, default="")        # ผู้ลงนาม
    signer_position = Column(String, default="")    # ตำแหน่งผู้ลงนาม
    preset = Column(String, default="")             # แม่แบบที่ใช้ (อ้างอิง)
    file_path = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)


class CertificateBatch(Base):
    """ชุดเกียรติบัตร (อัปโหลดพื้นหลัง + พิมพ์ชื่อทับ ออกหลายใบจากรายชื่อ)"""
    __tablename__ = "certificate_batch"

    id = Column(Integer, primary_key=True)
    title = Column(String, default="")              # ชื่อชุด/หัวเรื่อง (อ้างอิง)
    sub_text = Column(Text, default="")             # ข้อความเสริมใต้ชื่อ (ไม่บังคับ)
    date = Column(DateTime, nullable=True)
    bg_image = Column(String, default="")           # ไฟล์รูปพื้นหลังใน uploads
    name_x = Column(Float, default=50.0)            # ตำแหน่งชื่อ (% ของความกว้าง)
    name_y = Column(Float, default=45.0)            # ตำแหน่งชื่อ (% ของความสูง)
    name_size = Column(Integer, default=48)         # ขนาดฟอนต์ชื่อ (px เทียบความกว้างรูป)
    name_color = Column(String, default="#1a1a1a")
    names = Column(Text, default="")                # รายชื่อ (1 ชื่อ/บรรทัด)
    # เลขที่เกียรติบัตร (รันต่อเนื่องต่อโรงเรียน/ปี · พิมพ์ตามตำแหน่งที่คลิกวาง)
    cert_no_on = Column(Integer, default=0)         # 1 = ใส่เลขที่บนเกียรติบัตร
    cert_no_prefix = Column(String, default="")     # คำนำหน้าเลข เช่น "กช." (ต่อท้ายด้วย 0001/ปี)
    cert_no_x = Column(Float, default=50.0)         # ตำแหน่งเลขที่ (% กว้าง)
    cert_no_y = Column(Float, default=85.0)         # ตำแหน่งเลขที่ (% สูง)
    cert_no_size = Column(Integer, default=26)      # ขนาดฟอนต์เลขที่ (px เทียบความกว้างรูป)
    name_font = Column(String, default="semi")      # น้ำหนักฟอนต์ชื่อ regular/medium/semi/bold
    name_align = Column(String, default="center")   # จัดชื่อ center/left/right ที่จุดที่วาง
    created_at = Column(DateTime, default=datetime.now)


# ============================================================
# เฟส 3: ทะเบียนครุภัณฑ์ (+ค่าเสื่อม) และบัญชีวัสดุ (+ใบเบิก)
# ============================================================

# ============================================================
# งานการเงิน: ทะเบียนคุมเงินแยกบัญชี / ขอเบิกจ่าย / ใบเสร็จ-ใบสำคัญ
# ============================================================

class FinanceAccount(Base):
    """บัญชี/ประเภทเงิน (เงินอุดหนุน, รายได้สถานศึกษา, อาหารกลางวัน ฯลฯ)
    ยอดคงเหลือ = ยอดยกมา + รวมรับ - รวมจ่าย (คำนวณจากการเคลื่อนไหว)"""
    __tablename__ = "finance_account"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)            # ชื่อบัญชี/ประเภทเงิน
    opening_balance = Column(Float, default=0.0)     # ยอดยกมา (ต้นปีงบ)
    deposit_type = Column(String, default="bank")    # เก็บเงินไว้ที่: cash/bank/agency (สำหรับรายงานเงินคงเหลือ)
    fund_type = Column(String, default="เงินนอกงบประมาณ")  # ประเภทเงินตามงบ (สมุดเงินสด): เงินงบประมาณ/เงินรายได้แผ่นดิน/เงินนอกงบประมาณ
    eb_slot = Column(String, default="")             # ช่อง e-Budget ส่วน 2/3/5 ที่เลือกเอง (ว่าง = เดาจากชื่อ)
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

    txns = relationship("FinanceTxn", back_populates="account",
                        cascade="all, delete-orphan", order_by="FinanceTxn.id")
    openings = relationship("AccountOpening", back_populates="account",
                            cascade="all, delete-orphan")
    items = relationship("AccountItem", back_populates="account",
                         cascade="all, delete-orphan")


class EbudgetAdjust(Base):
    """e-Budget ยอดที่ไม่มีในระบบ (ก่อนเริ่มใช้ระบบกลางรอบ) ส่วนที่ 2 แทนยอดยกมา ส่วนที่ 3/4 บวกเพิ่ม (ebudget_adjust.py)"""
    __tablename__ = "ebudget_adjust"
    __table_args__ = (
        UniqueConstraint("fiscal_year", "round", "section", "code", "source", name="uq_ebadjust"),
    )

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    round = Column(Integer, nullable=False)
    section = Column(String, nullable=False)        # "2" / "3" / "4"
    code = Column(String, nullable=False)           # ช่องส่วนที่ 2 / ข้อรายรับ i... / ข้อรายจ่าย
    source = Column(String, default="")             # แหล่งเงิน (ส่วนที่ 4 เท่านั้น)
    amount = Column(Float, default=0.0)
    note = Column(String, default="")


class EbudgetStaff(Base):
    """e-Budget ส่วนที่ 1 จำนวนบุคลากรที่ครูแก้เอง (ไม่มีแถว = ใช้ตัวเลขที่นับจากทะเบียนบุคลากร)"""
    __tablename__ = "ebudget_staff"
    __table_args__ = (
        UniqueConstraint("fiscal_year", "round", "code", name="uq_ebstaff"),
    )

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    round = Column(Integer, nullable=False)
    code = Column(String, nullable=False)          # "1".."16" ตาม ebudget_staff.ROWS
    count = Column(Integer, default=0)


class AccountOpening(Base):
    """ยอดยกมาของบัญชี แยกตามปีงบประมาณ (ทำให้แต่ละปีเป็น 'เล่ม' แยกกัน)
    ปีที่ไม่มีระเบียนนี้ จะใช้ FinanceAccount.opening_balance เป็นยอดตั้งต้น"""
    __tablename__ = "account_opening"
    __table_args__ = (
        UniqueConstraint("account_id", "fiscal_year", name="uq_acct_open_year"),
    )

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("finance_account.id"), nullable=False)
    fiscal_year = Column(Integer, nullable=False)
    amount = Column(Float, default=0.0)
    places = Column(String, default="")   # ยอดยกมาแยกที่เก็บ JSON {"cash":..,"bank":..,"agency":..} ว่าง = อยู่ที่ที่เก็บของบัญชีทั้งหมด

    account = relationship("FinanceAccount", back_populates="openings")


class SubsidyCensus(Base):
    """จำนวนนักเรียนตาม DMC รายชั้น ใช้เป็นฐานคิดเงินอุดหนุน

    เก็บแยกรอบสำรวจ (10 มิ.ย. / 10 พ.ย.) เพราะเงินแต่ละงวดใช้คนละรอบ
    ดู app/services/subsidy.py สำหรับกติกาว่างวดไหนใช้รอบไหน
    """
    __tablename__ = "subsidy_census"
    __table_args__ = (UniqueConstraint("academic_year", "round", "level",
                                       name="uq_subsidy_census"),)

    id = Column(Integer, primary_key=True)
    academic_year = Column(Integer, nullable=False, index=True)  # ปีการศึกษาของรอบสำรวจ
    round = Column(String, nullable=False)        # jun = 10 มิ.ย. · nov = 10 พ.ย.
    level = Column(String, nullable=False)        # ชั้น เช่น ป.1
    count = Column(Integer, default=0)


class SubsidyRate(Base):
    """อัตราเงินอุดหนุนต่อคนต่อปี แยกรายชั้นและรายรายการ (แก้ได้ทุกปี)

    ต้องเก็บแยกปีการศึกษา เพราะอัตรามีการปรับเพิ่มเป็นระยะ
    และตัวจริงคือหนังสือแจ้งจัดสรรของเขตพื้นที่
    """
    __tablename__ = "subsidy_rate"
    __table_args__ = (UniqueConstraint("academic_year", "level", "item_key",
                                       name="uq_subsidy_rate"),)

    id = Column(Integer, primary_key=True)
    academic_year = Column(Integer, nullable=False, index=True)
    level = Column(String, nullable=False)
    item_key = Column(String, nullable=False)     # teach/book/equip/uniform/activity
    amount = Column(Float, default=0.0)           # บาท/คน/ปี


class SubsidyTermSetting(Base):
    """Term rates are explicitly attached to their fiscal year; old annual rates stay intact."""
    __tablename__ = "subsidy_term_setting"
    __table_args__ = (UniqueConstraint("fiscal_year", "term", name="uq_subsidy_term_setting"),)
    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    term = Column(Integer, nullable=False)
    payload = Column(Text, default="{}")


class SubsidyCensusRevision(Base):
    __tablename__ = "subsidy_census_revision"
    id = Column(Integer, primary_key=True)
    academic_year = Column(Integer, nullable=False, index=True)
    round = Column(String, nullable=False)
    payload = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.now)


class SubsidySnapshot(Base):
    __tablename__ = "subsidy_snapshot"
    id = Column(Integer, primary_key=True)
    academic_year = Column(Integer, nullable=False, index=True)
    term = Column(Integer, nullable=False)
    fiscal_year = Column(Integer, nullable=False)
    payload = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.now)


class SubsidyReceiptLink(Base):
    """Explicit allocations of a receipt; one receipt can fund several categories/terms."""
    __tablename__ = "subsidy_receipt_link"
    __table_args__ = (UniqueConstraint("txn_id", "academic_year", "term", "item_key", "round", name="uq_subsidy_receipt_link"),)
    id = Column(Integer, primary_key=True)
    txn_id = Column(Integer, ForeignKey("finance_txn.id"), nullable=False, index=True)
    academic_year = Column(Integer, nullable=False, index=True)
    term = Column(Integer, nullable=False)
    item_key = Column(String, nullable=False)
    round = Column(String, nullable=False)
    amount = Column(Float, nullable=False)


class SubsidyBudgetContribution(Base):
    __tablename__ = "subsidy_budget_contribution"
    __table_args__ = (UniqueConstraint("academic_year", "term", "item_key", name="uq_subsidy_contribution"),)
    id = Column(Integer, primary_key=True)
    academic_year = Column(Integer, nullable=False)
    term = Column(Integer, nullable=False)
    item_key = Column(String, nullable=False)
    account_item_id = Column(Integer, ForeignKey("account_item.id"), nullable=False)
    amount = Column(Float, default=0)
    snapshot_id = Column(Integer, nullable=False)


class SubsidyBudgetHistory(Base):
    __tablename__ = "subsidy_budget_history"
    id = Column(Integer, primary_key=True)
    snapshot_id = Column(Integer, nullable=False)
    payload = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.now)


class SubsidyItemMapping(Base):
    """Explicit per-school (tenant DB), fiscal-year subsidy destinations."""
    __tablename__ = "subsidy_item_mapping"
    __table_args__ = (UniqueConstraint("fiscal_year", "item_key", name="uq_subsidy_mapping_key"),
                     UniqueConstraint("fiscal_year", "account_item_id", name="uq_subsidy_mapping_item"))
    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    item_key = Column(String, nullable=False)
    account_item_id = Column(Integer, ForeignKey("account_item.id"), nullable=False)


class AccountItem(Base):
    """หมวด/รายการย่อยในบัญชี แยกตามปีงบ (เช่น เงินอุดหนุน -> ค่าจัดการเรียนการสอน,
    ค่าหนังสือเรียน, ค่าอุปกรณ์...) แต่ละหมวดมีงบที่ตั้งไว้ + ติดตามรับ-จ่าย-คงเหลือรายหมวด"""
    __tablename__ = "account_item"

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("finance_account.id"), nullable=False)
    parent_id = Column(Integer, ForeignKey("account_item.id"), nullable=True)  # หมวดแม่ (ซ้อนได้ 2 ชั้น) None=หมวดหลัก
    fiscal_year = Column(Integer, nullable=False)
    name = Column(String, nullable=False)            # ชื่อหมวด/รายการ
    opening_balance = Column(Float, default=0.0)  # เงินยกมาเฉพาะหมวดนี้ ไม่รวมลูกและไม่ใช่งบ
    budget = Column(Float, default=0.0)              # งบที่ตั้งไว้/ได้รับจัดสรร
    eb_slot = Column(String, default="")             # ช่อง e-Budget ที่เลือกเอง (ว่าง = เดาจากชื่อ / ตามบัญชี)
    deposit_type = Column(String, default="bank")    # เก็บเงินไว้ที่: cash/bank/agency
    note = Column(String, default="")

    account = relationship("FinanceAccount", back_populates="items")
    subsidy_mappings = relationship("SubsidyItemMapping", cascade="all, delete-orphan")
    subsidy_contributions = relationship("SubsidyBudgetContribution", cascade="all, delete-orphan")
    children = relationship("AccountItem", cascade="all, delete-orphan",
                            backref=backref("parent", remote_side=[id]))


class FinanceTxn(Base):
    """การเคลื่อนไหวเงิน: รับ (in) / จ่าย (out) ของแต่ละบัญชี"""
    __tablename__ = "finance_txn"

    id = Column(Integer, primary_key=True)
    account_id = Column(Integer, ForeignKey("finance_account.id"), nullable=False)
    item_id = Column(Integer, ForeignKey("account_item.id"), nullable=True)  # หมวดที่ผูก (ถ้ามี)
    fiscal_year = Column(Integer, nullable=False)
    date = Column(DateTime, default=datetime.now)
    kind = Column(String, default="in")              # in = รับ, out = จ่าย
    amount = Column(Float, default=0.0)
    category = Column(String, default="")            # หมวด/ประเภทรายการ
    ref = Column(String, default="")                 # อ้างอิงเอกสาร (เลขที่เรื่อง/ใบเสร็จ)
    note = Column(String, default="")                # รายการ (ช่อง "รายการ" ในทะเบียนคุมเงิน)
    remark = Column(String, default="")              # หมายเหตุ (ช่อง "หมายเหตุ" ท้ายทะเบียนคุมเงิน)
    place = Column(String, default="")               # เงินรับเข้า/จ่ายจากที่ไหน cash/bank/agency (ว่าง = ตามหมวด/บัญชี)
    disburse_id = Column(Integer, ForeignKey("disburse_memo.id"), nullable=True)
    project_id = Column(Integer, ForeignKey("project.id"), nullable=True)   # โครงการในแผนที่ใช้เงินก้อนนี้
    loan_id = Column(Integer, ForeignKey("money_loan.id"), nullable=True)
    loan_return_id = Column(Integer, ForeignKey("loan_return.id"), nullable=True)
    wht_memo_id = Column(Integer, nullable=True)     # รับภาษีหัก ณ ที่จ่ายของบันทึกขอเบิกนี้ (services/wht_ledger.py)
    wht_remit_id = Column(Integer, nullable=True)    # นำส่งแล้วด้วยรายการจ่ายนี้
    linked_existing = Column(Boolean, default=False)  # Keep original ledger entry when unlinking/deleting its memo.
    lunch_year = Column(Integer, nullable=True)      # รายการรับเงินอาหารกลางวัน: ใช้กับโครงการปีการศึกษาไหน (เว้นว่าง = ตามวันที่รับ)
    eb_code = Column(String, default="")             # หมวด e-Budget (จ่าย = ส่วนที่ 4 · รับ = ส่วนที่ 3)
    fund_borrow_id = Column(Integer, nullable=True)  # ยืมเงินระหว่างหมวด/บัญชี (services/fund_borrow.py)
    fund_return_id = Column(Integer, nullable=True)  # คืนเงินยืมระหว่างหมวด/บัญชี
    # โอนเงินภายในโรงเรียน (ฝากเงินสดเข้าธนาคาร / ถอนเงิน / โอนระหว่างบัญชี): ยอดคงเหลือขยับ
    # แต่ไม่นับเป็นรายรับ/รายจ่าย (e-Budget ส่วน 3/4 และยอดรับ-จ่ายรวม) ไม่งั้นรับ-จ่ายบวมเกินจริง
    no_count = Column(Boolean, default=False)
    # ใช้เฉพาะบัญชีเงินประกันสัญญา (ทะเบียนคุมเงินฝาก) - ต้องคืนเงินเมื่อครบกำหนด
    due_date = Column(DateTime, nullable=True)       # วันครบกำหนดคืนเงินประกัน
    refund_date = Column(DateTime, nullable=True)    # วันที่เบิกจ่ายเงินคืนผู้มีสิทธิ์

    account = relationship("FinanceAccount", back_populates="txns")
    subsidy_links = relationship("SubsidyReceiptLink", cascade="all, delete-orphan")
    item = relationship("AccountItem")
    project = relationship("Project")


class DisburseMemo(Base):
    """บันทึกข้อความขออนุมัติเบิกจ่ายเงิน (ใช้เลขชุด 'memo' ร่วมทั้งโรงเรียน)
    เชื่อมกับเรื่องจัดซื้อ/จัดจ้างได้ (procurement_id)"""
    __tablename__ = "disburse_memo"
    staff_snapshot = Column(Text, default="")  # Names chosen for this case, independent of school defaults

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    memo_no = Column(String, default="")             # เลขที่บันทึก เช่น 70/2569
    seq = Column(Integer, default=0)
    date = Column(DateTime, nullable=True)
    subject = Column(String, default="")             # เรื่อง
    payee = Column(String, default="")               # จ่ายให้ (ผู้ขาย/ผู้รับเงิน)
    amount = Column(Float, default=0.0)              # จำนวนเงินขอเบิก (รวม VAT)
    vat = Column(Float, default=0.0)                 # ภาษีมูลค่าเพิ่ม
    wht = Column(Float, default=0.0)                 # หัก ภาษี ณ ที่จ่าย
    fine = Column(Float, default=0.0)                # ค่าปรับ
    proc_kind = Column(String, default="จัดซื้อ")    # จัดซื้อ/จัดจ้าง (ใช้ในข้อความ)
    budget_source = Column(String, default="")       # แหล่งเงิน/หมวดงบ
    account_id = Column(Integer, ForeignKey("finance_account.id"), nullable=True)
    item_id = Column(Integer, ForeignKey("account_item.id"), nullable=True)  # หมวด/รายการย่อยที่หักงบ
    procurement_id = Column(Integer, ForeignKey("procurement.id"), nullable=True)
    project_id = Column(Integer, ForeignKey("project.id"), nullable=True)  # ผูกกับโครงการในแผน
    travel_request_id = Column(Integer, nullable=True)  # เบิกค่าเดินทางจากใบขอไปราชการใบนี้
    activity_id = Column(Integer, nullable=True)        # กิจกรรมในโครงการ (ProjectActivity)
    note = Column(Text, default="")                  # รายละเอียดเพิ่มเติม
    receiver_name = Column(String, default="")       # ชื่อผู้รับเงิน (คนที่มารับเงิน/เช็คจริง) ลงทะเบียนคุมหลักฐานขอเบิก
    register_note = Column(String, default="")       # หมายเหตุในทะเบียนคุมหลักฐานขอเบิก (แยกจากรายละเอียดเพิ่มเติม)
    eb_code = Column(String, default="")             # หมวด e-Budget ส่วนที่ 4 ลงจ่ายแล้วส่งต่อให้รายการเงิน
    status = Column(String, default="ร่าง")          # ร่าง / อนุมัติ / จ่ายแล้ว
    file_path = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

    account = relationship("FinanceAccount")
    splits = relationship("DisburseSplit", cascade="all, delete-orphan", order_by="DisburseSplit.seq")


class DisburseSplit(Base):
    """แยกจ่ายบันทึกขอเบิก 1 ฉบับจากหลายบัญชี/หมวด (services/disburse_split.py) ไม่แยก = ไม่มีแถว"""
    __tablename__ = "disburse_split"

    id = Column(Integer, primary_key=True)
    memo_id = Column(Integer, ForeignKey("disburse_memo.id"), nullable=False, index=True)
    seq = Column(Integer, default=1)
    account_id = Column(Integer, ForeignKey("finance_account.id"), nullable=False)
    item_id = Column(Integer, ForeignKey("account_item.id"), nullable=True)
    amount = Column(Float, default=0.0)


class MoneyLoan(Base):
    """สัญญาการยืมเงิน (แบบ 8500) + ทะเบียนคุมลูกหนี้เงินยืม
    โครงสร้างช่องตามแบบ 8500 ของกรมบัญชีกลาง (ยื่นต่อ/เลขที่/วันครบกำหนด/ผู้ยืม/สังกัด/วัตถุประสงค์)"""
    __tablename__ = "money_loan"
    staff_snapshot = Column(Text, default="")  # Names chosen for this case, independent of school defaults

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    contract_no = Column(String, default="")         # เลขที่สัญญายืม
    date = Column(DateTime, nullable=True)           # วันที่ยืม (ผู้ยืมลงชื่อ)
    receive_date = Column(DateTime, nullable=True)   # วันที่ได้รับเงิน (เริ่มนับกำหนดส่งใช้)
    due_date = Column(DateTime, nullable=True)       # วันครบกำหนดส่งใช้
    borrower = Column(String, default="")            # ข้าพเจ้า (ผู้ยืม)
    position = Column(String, default="")            # ตำแหน่ง
    submit_to = Column(String, default="")           # ยื่นต่อ
    fund_from = Column(String, default="")           # ขอยืมเงินจาก (ประเภทเงิน)
    purpose = Column(Text, default="")               # เพื่อเป็นค่าใช้จ่ายในการ
    items = Column(Text, default="")                 # รายละเอียดรายการที่ยืม (JSON [{name, amount}])
    amount = Column(Float, default=0.0)              # รวมเงินที่ยืม
    within_days = Column(Integer, default=15)        # ส่งใช้ภายใน ... วัน นับแต่วันที่ได้รับเงิน
    account_id = Column(Integer, ForeignKey("finance_account.id"), nullable=True)
    item_id = Column(Integer, nullable=True)         # หมวดเงินที่จ่ายเงินยืม (เติมให้ตอนลงทะเบียนคุมเงิน)
    project_id = Column(Integer, nullable=True)      # โครงการที่ใช้เงินยืมนี้ (หักงบตามใบสำคัญที่ส่งใช้)
    activity_id = Column(Integer, nullable=True)     # กิจกรรมในโครงการ
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

    returns = relationship("LoanReturn", back_populates="loan",
                           cascade="all, delete-orphan", order_by="LoanReturn.id")


class LoanReturn(Base):
    """รายการส่งใช้เงินยืม (ด้านหลังแบบ 8500) - ส่งใช้เป็นเงินสดหรือใบสำคัญ"""
    __tablename__ = "loan_return"

    id = Column(Integer, primary_key=True)
    loan_id = Column(Integer, ForeignKey("money_loan.id"), nullable=False)
    date = Column(DateTime, nullable=True)
    kind = Column(String, default="เงินสด")          # เงินสด / ใบสำคัญ
    amount = Column(Float, default=0.0)
    receipt_no = Column(String, default="")          # ใบรับเลขที่
    note = Column(String, default="")

    loan = relationship("MoneyLoan", back_populates="returns")


class FundBorrow(Base):
    """ยืมเงินระหว่างหมวดหรือระหว่างบัญชีของโรงเรียน (ไม่ใช่สัญญายืมเงินของบุคคล)
    เช่น ยืมเงินกิจกรรมพัฒนาผู้เรียนไปจ่ายค่าอุปกรณ์การเรียนระหว่างรอเงินโอน
    ยอดย้ายเป็นรายการ no_count (ไม่นับเป็นรายรับ-รายจ่าย) คืนได้ทีละส่วน"""
    __tablename__ = "fund_borrow"
    staff_snapshot = Column(Text, default="")

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    memo_no = Column(String, default="")              # เลขบันทึกขอยืมเงิน (ชุดเลข memo)
    date = Column(DateTime, nullable=True)
    from_account_id = Column(Integer, nullable=False)  # ยืมจาก (ผู้ให้ยืม)
    from_item_id = Column(Integer, nullable=True)
    to_account_id = Column(Integer, nullable=False)    # ไปใช้ใน (ผู้ยืม)
    to_item_id = Column(Integer, nullable=True)
    amount = Column(Float, default=0.0)
    purpose = Column(Text, default="")                # เพื่อจ่ายเป็นค่าอะไร
    reason = Column(Text, default="")                 # เหตุที่ต้องยืม (เช่น ยังไม่ได้รับเงินโอน)
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

    returns = relationship("FundReturn", back_populates="borrow",
                           cascade="all, delete-orphan", order_by="FundReturn.id")


class FundReturn(Base):
    """คืนเงินยืมระหว่างหมวด/บัญชี (ทีละส่วนได้) พร้อมเลขบันทึกส่งคืน (ไม่บังคับ)"""
    __tablename__ = "fund_return"

    id = Column(Integer, primary_key=True)
    borrow_id = Column(Integer, ForeignKey("fund_borrow.id"), nullable=False)
    date = Column(DateTime, nullable=True)
    amount = Column(Float, default=0.0)
    memo_no = Column(String, default="")
    note = Column(String, default="")

    borrow = relationship("FundBorrow", back_populates="returns")


class CheckPayment(Base):
    """ทะเบียนคุมการจ่ายเงิน (เช็ค / โอน KTB Corporate Online / เงินสด)
    ต่อยอดจากแบบฟอร์ม "ทะเบียนคุมการจ่ายเช็ค" ของสถานศึกษา แต่รองรับการโอนด้วย
    เพราะปัจจุบันโรงเรียนส่วนใหญ่จ่ายผ่านระบบโอนแทนการเขียนเช็ค"""
    __tablename__ = "check_payment"

    id = Column(Integer, primary_key=True)
    txn_id = Column(Integer, ForeignKey("finance_txn.id"), nullable=True)
    txn = relationship("FinanceTxn")
    fiscal_year = Column(Integer, nullable=False)
    date = Column(DateTime, nullable=True)           # วัน เดือน ปี ที่สั่งจ่าย
    pay_method = Column(String, default="โอน")       # เช็ค / โอน / เงินสด
    check_no = Column(String, default="")            # เลขที่เช็ค หรือ เลขอ้างอิงการโอน
    bank = Column(String, default="")                # ธนาคาร/สาขา
    payee = Column(String, default="")               # จ่ายให้
    amount = Column(Float, default=0.0)
    purpose = Column(String, default="")             # รายการ/ค่าใช้จ่าย
    account_id = Column(Integer, ForeignKey("finance_account.id"), nullable=True)
    cleared = Column(Boolean, default=False)         # เงินออกจากบัญชีแล้ว (ขึ้นเช็ค/โอนสำเร็จ) - ใช้ในงบกระทบยอด
    # วันที่เงินออกจริง ใช้ตัดสินว่ารายการนี้ยังคงค้างอยู่ไหม ณ วันที่ทำงบกระทบยอด
    # ว่างทั้งที่ติ๊กแล้ว = ข้อมูลเก่าก่อนมีช่องนี้ ถือว่าออกไปแล้วตั้งแต่ต้น
    cleared_date = Column(DateTime, nullable=True)
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)


class RevenueRemit(Base):
    """การนำส่งเงินรายได้แผ่นดิน 1 ครั้ง (ผ่านสำนักงานเขตพื้นที่ ด้วยใบแจ้งการชำระเงินของธนาคาร)
    บันทึกแล้วระบบลงรายการ "นำส่ง" (จ่ายออก) ในบัญชีเงินรายได้แผ่นดินให้ (txn_id)
    เก็บข้อมูลไว้ออกเอกสาร: บันทึกขออนุมัติ หนังสือนำส่ง ใบแจ้งการชำระเงิน"""
    __tablename__ = "revenue_remit"
    staff_snapshot = Column(Text, default="")  # Names chosen for this case, independent of school defaults

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    date = Column(DateTime, nullable=False)
    account_id = Column(Integer, ForeignKey("finance_account.id"), nullable=False)
    rtype = Column(String, nullable=False)          # interest / old_return / sale / fine / other
    amount = Column(Float, default=0.0)
    txn_id = Column(Integer, nullable=True)         # รายการนำส่งในทะเบียนคุมเงิน
    memo_no = Column(String, default="")            # ที่ บันทึกขออนุมัตินำส่ง
    letter_no = Column(String, default="")          # ที่ หนังสือนำส่งถึงเขต
    send_to = Column(String, default="")            # ส่วนราชการผู้รับ เช่น สพป.ขอนแก่น เขต 1
    company_code = Column(String, default="")       # Company Code ของเขต (กรุงไทย)
    ref1 = Column(String, default="")               # รหัสโรงเรียน (SMIS 8 หลัก)
    ref2 = Column(String, default="")               # รหัสรายได้ เช่น 821
    method = Column(String, default="เงินสด")       # เงินสด / เงินโอน / เช็ค
    payer = Column(String, default="")              # ผู้นำฝาก
    phone = Column(String, default="")
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

    account = relationship("FinanceAccount")


class FinanceHealthAck(Base):
    """หน้าตรวจสุขภาพข้อมูลการเงิน: ข้อที่โรงเรียนกด "ตรวจแล้ว ไม่ใช่ปัญหา" (เฉพาะระดับควรเช็ค/ควรสังเกต)
    sig = ลายนิ้วมือของรายการที่เห็นตอนกด ถ้ามีรายการใหม่เพิ่มเข้ามา ข้อนั้นจะกลับมาเตือนอีก"""
    __tablename__ = "finance_health_ack"

    id = Column(Integer, primary_key=True)
    key = Column(String, nullable=False, unique=True)    # ชื่อข้อตรวจ เช่น duplicate_payments
    sig = Column(String, nullable=False, default="")
    by_name = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)


class BankRecon(Base):
    """งบกระทบยอดเงินฝากธนาคาร (เทียบยอดสมุดบัญชีกับ statement ธนาคาร)"""
    __tablename__ = "bank_recon"
    staff_snapshot = Column(Text, default="")  # Names chosen for this case, independent of school defaults

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    account_id = Column(Integer, ForeignKey("finance_account.id"), nullable=True)
    as_of = Column(DateTime, nullable=True)          # ณ วันที่
    stmt_balance = Column(Float, default=0.0)        # ยอดคงเหลือตาม statement ธนาคาร
    in_transit = Column(Float, default=0.0)          # บวก เงินฝากระหว่างทาง
    outstanding = Column(Float, default=0.0)         # หัก เช็คที่ผู้รับยังไม่นำไปขึ้นเงิน
    bank_fee = Column(Float, default=0.0)            # หัก ค่าธรรมเนียมธนาคารที่ยังไม่ได้บันทึก
    interest = Column(Float, default=0.0)            # บวก ดอกเบี้ยรับที่ยังไม่ได้บันทึก
    other = Column(Float, default=0.0)               # รายการอื่น (+/-)
    other_side = Column(String, default="bank")      # รายการอื่นนี้อยู่ฝั่งธนาคาร (bank) หรือฝั่งโรงเรียน (book)
    other_note = Column(String, default="")
    book_balance = Column(Float, default=0.0)        # ยอดคงเหลือตามบัญชีของโรงเรียน
    note = Column(Text, default="")
    created_at = Column(DateTime, default=datetime.now)


class Receipt(Base):
    """ทะเบียนคุมใบเสร็จ/ใบสำคัญรับเงิน-จ่ายเงิน"""
    __tablename__ = "receipt"

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    receipt_no = Column(String, default="")          # เลขที่ใบเสร็จ/ใบสำคัญ
    date = Column(DateTime, nullable=True)
    kind = Column(String, default="รับ")             # รับ / จ่าย
    party = Column(String, default="")               # ผู้รับ/ผู้จ่ายเงิน
    amount = Column(Float, default=0.0)
    account_id = Column(Integer, ForeignKey("finance_account.id"), nullable=True)
    linked_existing = Column(Boolean, default=False)
    txn_id = Column(Integer, ForeignKey("finance_txn.id"), nullable=True)  # ผูกกับรายการรับ-จ่าย (ถ้าออกพร้อมกัน)
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

    account = relationship("FinanceAccount")
    txn = relationship("FinanceTxn")


class AssetNumberLabel(Base):
    """School-local name for a numbering prefix; existing numbers are never rewritten."""
    __tablename__ = "asset_number_label"
    prefix = Column(String, primary_key=True)
    label = Column(String, nullable=False)
    catalog_id = Column(String, default="")


class AssetNumberSeries(Base):
    __tablename__ = "asset_number_series"
    prefix = Column(String, primary_key=True)
    digits = Column(Integer, default=4)
    reset_yearly = Column(Boolean, default=True)
    append_year = Column(Boolean, default=True)


class AssetNumberCounter(Base):
    __tablename__ = "asset_number_counter"
    key = Column(String, primary_key=True)
    last = Column(Integer, default=0)


class AssetNumberUsed(Base):
    __tablename__ = "asset_number_used"
    code = Column(String, primary_key=True)


class Asset(Base):
    """ครุภัณฑ์ 1 รายการ ในทะเบียนคุมทรัพย์สิน (คำนวณค่าเสื่อมแบบเส้นตรง)"""
    __tablename__ = "asset"

    id = Column(Integer, primary_key=True)
    asset_code = Column(String, default="")        # เลขครุภัณฑ์ เช่น 7440-001-0001/2569
    name = Column(String, nullable=False)          # ชื่อครุภัณฑ์
    category = Column(String, default="ครุภัณฑ์สำนักงาน")  # ประเภท (กำหนดอายุใช้งานมาตรฐาน)

    acquired_date = Column(DateTime, nullable=True)  # วันที่ได้มา (เริ่มคิดค่าเสื่อม)
    cost = Column(Float, default=0.0)              # ราคาทุน (บาท)
    useful_life = Column(Integer, default=12)      # อายุการใช้งาน (ปี)
    salvage_value = Column(Float, default=1.0)     # มูลค่าซาก (ปกติ 1 บาท)

    location = Column(String, default="")          # สถานที่ใช้งาน/หน่วยงานรับผิดชอบ
    funding_source = Column(String, default="")    # แหล่งเงิน (ข้อความอิสระ เดิม)
    vendor_name = Column(String, default="")       # ชื่อผู้ขาย/ผู้รับจ้าง/ผู้บริจาค
    procurement_id = Column(Integer, ForeignKey("procurement.id"), nullable=True)  # มาจากเรื่องไหน
    note = Column(String, default="")
    status = Column(String, default="ใช้งาน")      # ใช้งาน / จำหน่ายแล้ว

    # การจำหน่ายพัสดุ (เมื่อชำรุด/เสื่อมสภาพ/หมดความจำเป็น)
    disposed_date = Column(DateTime, nullable=True)   # วันที่จำหน่าย/อนุมัติจำหน่าย
    dispose_method = Column(String, default="")       # ขาย/บริจาค/แลกเปลี่ยน/โอน/ทำลาย/ตัดจำหน่าย
    dispose_reason = Column(String, default="")       # ชำรุด/เสื่อมสภาพ/หมดความจำเป็น/สูญหาย
    dispose_value = Column(Float, default=0.0)        # มูลค่าที่ได้จากการจำหน่าย (กรณีขาย)
    dispose_doc_ref = Column(String, default="")      # เลขที่หนังสือ/คำสั่งอนุมัติจำหน่าย

    # ฟิลด์ตามแบบฟอร์มทะเบียนคุมทรัพย์สิน (แบบ 2)
    brand_model = Column(String, default="")       # ยี่ห้อ/รุ่น/ลักษณะเฉพาะ
    vendor_address = Column(String, default="")    # ที่อยู่ผู้ขาย/ผู้บริจาค
    fund_type = Column(String, default="เงินงบประมาณ")  # ประเภทเงิน
    acquire_method = Column(String, default="วิธีเฉพาะเจาะจง")  # วิธีการได้มา
    doc_ref = Column(String, default="")           # ที่เอกสาร (หลักฐานการได้มา)
    quantity = Column(Float, default=1)            # จำนวน
    unit = Column(String, default="หน่วย")         # หน่วย
    custodian = Column(String, default="")         # ผู้รับผิดชอบ
    created_at = Column(DateTime, default=datetime.now)


class AssetEvent(Base):
    """ประวัติรายชิ้นของครุภัณฑ์: ย้ายสถานที่ เปลี่ยนสถานะ ตรวจสภาพ"""
    __tablename__ = "asset_event"

    id = Column(Integer, primary_key=True)
    asset_id = Column(Integer, ForeignKey("asset.id", ondelete="CASCADE"), index=True, nullable=False)
    date = Column(DateTime, default=datetime.now)
    kind = Column(String, default="")      # move / status / check
    detail = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)


class AssetDisposal(Base):
    """สำนวนการจำหน่ายพัสดุ 1 เรื่อง (ต่อจากการตรวจสอบพัสดุประจำปี)

    เก็บเป็นเรคคอร์ดเพราะขั้นตอนตามระเบียบฯ 2560 ข้อ 214-218 กินเวลาหลายสัปดาห์
    และเอกสารขั้นถัดไปต้องอ้างเลขที่/วันที่/ชื่อกรรมการของขั้นก่อนหน้า
    """
    __tablename__ = "asset_disposal"

    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)            # ปีงบประมาณ
    stage = Column(String, default="fact")            # fact -> approve -> sell -> closed
    note = Column(Text, default="")

    # ---- ขั้นที่ 1 สอบหาข้อเท็จจริง (ข้อ 214) ----
    fact_memo_no = Column(String, default="")         # บันทึกขอแต่งตั้ง
    fact_memo_date = Column(DateTime, nullable=True)
    fact_order_no = Column(String, default="")        # คำสั่งแต่งตั้ง
    fact_order_date = Column(DateTime, nullable=True)
    fact_days = Column(Integer, default=7)            # ให้รายงานผลภายในกี่วันทำการ
    fact_report_no = Column(String, default="")       # บันทึกรายงานผล
    fact_report_date = Column(DateTime, nullable=True)
    fact_start = Column(DateTime, nullable=True)      # เริ่มสอบ
    fact_end = Column(DateTime, nullable=True)        # แล้วเสร็จ
    fact_found = Column(Text, default="")             # ผลการสอบหาข้อเท็จจริงปรากฏว่า...
    fact_opinion = Column(Text, default="")           # คณะกรรมการพิจารณาแล้วเห็นว่า...
    fact_liable = Column(Boolean, default=False)      # ต้องหาผู้รับผิดทางแพ่งหรือไม่

    # ---- ขั้นที่ 2 ขออนุมัติจำหน่าย + แต่งตั้งคณะกรรมการดำเนินการ (ข้อ 215) ----
    req_memo_no = Column(String, default="")
    req_memo_date = Column(DateTime, nullable=True)
    order_no = Column(String, default="")             # คำสั่งแต่งตั้ง กก.ประเมินราคากลาง/ขาย/ทำลาย
    order_date = Column(DateTime, nullable=True)

    # ---- ขั้นที่ 3 ขาย ----
    sale_mode = Column(String, default="specific")    # specific = เฉพาะเจาะจง · auction = ทอดตลาด
    invite_no = Column(String, default="")            # หนังสือขอเชิญเสนอราคา
    invite_date = Column(DateTime, nullable=True)
    invite_to = Column(String, default="")            # เชิญใคร
    quote_open = Column(DateTime, nullable=True)      # วันเสนอราคา
    quote_time = Column(String, default="")           # ช่วงเวลาเสนอราคา
    price_memo_no = Column(String, default="")        # บันทึกการประเมินราคากลาง
    price_memo_date = Column(DateTime, nullable=True)
    sale_memo_no = Column(String, default="")         # รายงานผลการดำเนินการขาย
    sale_memo_date = Column(DateTime, nullable=True)
    sale_date = Column(DateTime, nullable=True)       # วันที่ขาย/ประมูลจริง
    buyer_name = Column(String, default="")
    buyer_address = Column(String, default="")
    buyer_taxid = Column(String, default="")
    sale_total = Column(Float, default=0.0)           # ราคาที่ขายได้รวม
    bidders = Column(Text, default="")                # ผู้เสนอราคารายอื่น (บรรทัดละ ชื่อ|ราคา)

    # ---- ขายทอดตลาด ----
    auction_order_no = Column(String, default="")     # คำสั่งแต่งตั้ง กก.ขายทอดตลาด
    auction_order_date = Column(DateTime, nullable=True)
    notice_date = Column(DateTime, nullable=True)     # วันประกาศ
    view_date = Column(DateTime, nullable=True)       # วันให้ดูพัสดุ
    view_time = Column(String, default="")
    auction_date = Column(DateTime, nullable=True)    # วันขายทอดตลาด
    auction_time = Column(String, default="")
    auction_place = Column(String, default="")
    auction_fee = Column(Boolean, default=False)      # มีค่าธรรมเนียมโอนกรรมสิทธิ์ (เงื่อนไขข้อ 5)
    auction_report_no = Column(String, default="")
    auction_report_date = Column(DateTime, nullable=True)

    # ---- ทำลาย ----
    destroy_memo_no = Column(String, default="")
    destroy_memo_date = Column(DateTime, nullable=True)
    destroy_date = Column(DateTime, nullable=True)
    destroy_way = Column(String, default="")          # บด/เผา/ทุบ/ฝังกลบ

    # ---- จำหน่ายเป็นสูญ (ข้อ 217) ----
    wo_memo_no = Column(String, default="")           # บันทึกขออนุมัติจำหน่ายเป็นสูญ
    wo_memo_date = Column(DateTime, nullable=True)
    wo_reason = Column(Text, default="")              # เหตุที่สูญไป / เหตุที่ไม่ควรจำหน่ายตามข้อ 215
    wo_no_liable = Column(Boolean, default=True)      # ไม่ปรากฏตัวผู้รับผิด

    # ---- ขั้นที่ 4 ปิดเรื่อง: รายงานตามข้อ 218 (ภายใน 30 วันนับแต่วันลงจ่าย) ----
    # ระเบียบฯ ให้ส่งสำเนารายงาน 3 ทาง: สพท. · สตง.จังหวัด · ปลัดกระทรวงการคลัง
    # (ทางที่สามเฉพาะกรณีจำหน่ายเป็นสูญ)
    area_no = Column(String, default="")              # หนังสือแจ้งสำนักงานเขตพื้นที่การศึกษา
    area_date = Column(DateTime, nullable=True)
    mof_no = Column(String, default="")               # หนังสือแจ้งปลัดกระทรวงการคลัง
    mof_date = Column(DateTime, nullable=True)
    written_off_date = Column(DateTime, nullable=True)  # วันลงจ่ายออกจากทะเบียน (เริ่มนับ 30 วัน)
    sao_no = Column(String, default="")               # หนังสือแจ้ง สตง.
    sao_date = Column(DateTime, nullable=True)
    sao_region = Column(String, default="")           # สตง.จังหวัด/ภูมิภาคที่
    sao_kind = Column(String, default="จังหวัด")      # จังหวัด / ภูมิภาคที่
    revenue_kind = Column(String, default="แผ่นดิน")  # แผ่นดิน / สถานศึกษา
    remit_no = Column(String, default="")             # หนังสือนำส่งเงิน
    remit_date = Column(DateTime, nullable=True)
    remit_to = Column(String, default="")             # ส่งที่ไหน (สพป./คลังจังหวัด)
    contact_phone = Column(String, default="")

    members = Column(Text, default="")                # JSON {fact:[], price:[], sale:[], destroy:[], auction:[]}
    created_at = Column(DateTime, default=datetime.now)

    items = relationship("AssetDisposalItem", back_populates="disposal",
                         cascade="all, delete-orphan")


class AssetDisposalItem(Base):
    """ครุภัณฑ์ 1 รายการในสำนวนจำหน่าย (วิธีจำหน่าย/สาเหตุ/ราคากลาง/ราคาที่ขายได้ แยกรายชิ้น)"""
    __tablename__ = "asset_disposal_item"

    id = Column(Integer, primary_key=True)
    disposal_id = Column(Integer, ForeignKey("asset_disposal.id"), nullable=False)
    asset_id = Column(Integer, ForeignKey("asset.id"), nullable=False)
    action = Column(String, default="ขาย")            # ขาย / ทำลาย / โอน / แปรสภาพ
    cause = Column(String, default="")                # สาเหตุที่ชำรุด (ใช้ในรายงานสอบข้อเท็จจริง)
    price_mid = Column(Float, default=0.0)            # ราคากลางที่ประเมิน
    sold_price = Column(Float, default=0.0)           # ราคาที่ขายได้จริง
    receipt_no = Column(String, default="")           # เลขที่ใบเสร็จรับเงิน (บัญชีคุมขายทอดตลาด)

    disposal = relationship("AssetDisposal", back_populates="items")
    asset = relationship("Asset")

    __table_args__ = (UniqueConstraint("disposal_id", "asset_id",
                                       name="uq_asset_disposal_item"),)


class MaterialItem(Base):
    """รายการวัสดุในบัญชีวัสดุ (ยอดคงเหลือคำนวณจากการเคลื่อนไหว)"""
    __tablename__ = "material_item"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)          # ชื่อวัสดุ
    unit = Column(String, default="หน่วย")         # หน่วยนับ
    category = Column(String, default="")          # หมวด (เช่น หนังสือเรียน) - ว่าง = วัสดุทั่วไป
    book_id = Column(Integer, ForeignKey("textbook.id"), nullable=True)  # ผูกกับทะเบียนหนังสือเรียน (กันลงบัญชีซ้ำ)
    min_stock = Column(Float, default=0.0)         # จำนวนอย่างต่ำ / จุดเตือนสั่งซื้อ (0 = ไม่เตือน)
    max_stock = Column(Float, default=0.0)         # จำนวนอย่างสูง (0 = ไม่กำหนด)
    spec = Column(String, default="")              # ขนาดหรือลักษณะ
    code = Column(String, default="")              # รหัส (เช่น 01/03/3)
    location = Column(String, default="")          # ที่เก็บ
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

    txns = relationship("MaterialTxn", back_populates="material",
                        cascade="all, delete-orphan", order_by="MaterialTxn.id")


class ProcurementRegisterImport(Base):
    """Durable per-source-line receipt; intentionally survives target deletion."""
    __tablename__ = "procurement_register_import"
    key = Column(String, primary_key=True)
    procurement_id = Column(Integer, nullable=False, index=True)
    item_id = Column(Integer, nullable=False)
    destination = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.now)


class MaterialTxn(Base):
    """การเคลื่อนไหววัสดุ: รับเข้า (in) / จ่ายออก (out)"""
    __tablename__ = "material_txn"

    id = Column(Integer, primary_key=True)
    material_id = Column(Integer, ForeignKey("material_item.id"), nullable=False)
    date = Column(DateTime, default=datetime.now)
    kind = Column(String, default="in")            # in = รับเข้า, out = จ่ายออก
    qty = Column(Float, default=0.0)
    unit_price = Column(Float, default=0.0)        # ใช้กับรับเข้า
    ref = Column(String, default="")               # อ้างอิงเอกสาร/เรื่องจัดซื้อ (เลขที่เอกสาร)
    party = Column(String, default="")             # รับจาก (ร้าน/ผู้บริจาค) / จ่ายให้ (ผู้รับของ)
    note = Column(String, default="")
    requisition_id = Column(Integer, ForeignKey("requisition.id"), nullable=True)
    project_id = Column(Integer, nullable=True)    # โครงการที่ซื้อวัสดุนี้ (รับเข้า) ใช้ดึงรายการตอนเบิก

    material = relationship("MaterialItem", back_populates="txns")


class Requisition(Base):
    """ใบเบิกวัสดุ 1 ใบ (เบิกหลายรายการ)"""
    __tablename__ = "requisition"

    id = Column(Integer, primary_key=True)
    req_no = Column(String, default="")            # เลขที่ใบเบิก
    date = Column(DateTime, default=datetime.now)
    requester = Column(String, default="")         # ผู้ขอเบิก
    department = Column(String, default="")         # ฝ่าย/งาน
    purpose = Column(String, default="")           # เพื่อใช้ในงาน
    status = Column(String, default="ร่าง")        # ร่าง / จ่ายแล้ว
    # ใบเบิกหนังสือเรียนรายห้อง (ว่าง = ใบเบิกวัสดุทั่วไป) -> ใช้พิมพ์ใบรับลายมือชื่อนักเรียนแนบท้าย
    for_level = Column(String, default="")         # ระดับชั้นที่เบิกให้ เช่น ป.1
    for_room = Column(String, default="")          # ห้อง เช่น 1
    year = Column(Integer, nullable=True)          # ปีการศึกษา (พ.ศ.)
    created_at = Column(DateTime, default=datetime.now)

    items = relationship("RequisitionItem", back_populates="requisition",
                        cascade="all, delete-orphan")


class RequisitionItem(Base):
    """รายการวัสดุที่ขอเบิกในใบเบิก"""
    __tablename__ = "requisition_item"

    id = Column(Integer, primary_key=True)
    requisition_id = Column(Integer, ForeignKey("requisition.id"), nullable=False)
    material_id = Column(Integer, ForeignKey("material_item.id"), nullable=True)
    name = Column(String, default="")              # ชื่อวัสดุ (เก็บไว้เผื่ออ้างอิง)
    unit = Column(String, default="หน่วย")
    qty = Column(Float, default=0.0)

    requisition = relationship("Requisition", back_populates="items")
    material = relationship("MaterialItem")


# ==================== โครงการอาหารกลางวัน ====================
class LunchProgram(Base):
    """โครงการอาหารกลางวันต่อปีการศึกษา (คำนวณงบ + บัญชีรับ-จ่าย)
    งบ = จำนวนนักเรียนรวม x อัตราต่อหัวต่อวัน x จำนวนวัน"""
    __tablename__ = "lunch_program"

    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)          # ปีการศึกษา พ.ศ. เช่น 2568
    days = Column(Integer, default=200)             # จำนวนวันทำการ
    rate_per_head = Column(Float, default=0.0)      # อัตราต่อหัว/วัน (เลือกอัตโนมัติตามขนาด แก้ได้)
    fuel_cost = Column(Float, default=0.0)          # ค่าเชื้อเพลิงประกอบอาหาร (แก๊ส/ถ่าน) รวมในงบตั้งแต่แรก
    cook_wage = Column(Float, default=0.0)          # ค่าจ้างแม่ครัว (จ้างบุคคล) - หักจากงบรายหัว เหลือ=ค่าวัตถุดิบ
    operate_mode = Column(String, default="hire")   # hire=จ้างเหมาปรุงสำเร็จ / ingredient=ซื้อวัตถุดิบ+แม่ครัว / self=ทำเอง
    funding_org = Column(String, default="")        # อปท.ผู้จัดสรร (เทศบาล/อบต.)
    lunch_officer = Column(String, default="")      # เจ้าหน้าที่โครงการอาหารกลางวัน/ผู้จ่ายเงิน (อาจคนละคนกับ จนท.พัสดุ)
    note = Column(Text, default="")
    pool = Column(Integer, default=0)               # 1 = โปรแกรมพิเศษเก็บทะเบียนภาวะโภชนาการรวมของโรงเรียน (ซ่อนจากรายการโครงการ)
    finance_account_id = Column(Integer, ForeignKey("finance_account.id"), nullable=True)  # บัญชีเงินอาหารกลางวันในทะเบียนคุมเงิน (เลือกเอง)
    finance_item_id = Column(Integer, nullable=True)  # หมวดเงินในบัญชีนั้น (ปีงบอื่นใช้หมวดชื่อเดียวกัน) ดู lunch_finance.item_for
    created_at = Column(DateTime, default=datetime.now)

    classes = relationship("LunchClass", back_populates="program",
                           cascade="all, delete-orphan", order_by="LunchClass.seq")
    ledger = relationship("LunchLedger", back_populates="program",
                          cascade="all, delete-orphan")
    rounds = relationship("LunchHireRound", back_populates="program",
                          cascade="all, delete-orphan", order_by="LunchHireRound.seq")
    menus = relationship("LunchMenu", back_populates="program",
                         cascade="all, delete-orphan", order_by="LunchMenu.date")
    ingredients = relationship("LunchIngredient", back_populates="program",
                               cascade="all, delete-orphan",
                               order_by="(LunchIngredient.date, LunchIngredient.seq)")
    students = relationship("LunchStudent", back_populates="program",
                            cascade="all, delete-orphan", order_by="LunchStudent.name")

    @property
    def total_students(self) -> int:
        return sum(c.num_students or 0 for c in self.classes)

    @property
    def budget(self) -> float:
        return (self.total_students) * (self.rate_per_head or 0) * (self.days or 0)


class LunchClass(Base):
    """จำนวนนักเรียนแยกระดับชั้นในโครงการอาหารกลางวัน"""
    __tablename__ = "lunch_class"

    id = Column(Integer, primary_key=True)
    program_id = Column(Integer, ForeignKey("lunch_program.id"), nullable=False)
    seq = Column(Integer, default=0)                # ลำดับการแสดง
    level = Column(String, default="")              # ระดับชั้น เช่น อ.1 / ป.1 / ม.1
    num_students = Column(Integer, default=0)

    program = relationship("LunchProgram", back_populates="classes")


class LunchLedger(Base):
    """บัญชีรับ-จ่ายเงินอาหารกลางวัน (รับเงินอุดหนุนเป็นงวด / จ่าย)"""
    __tablename__ = "lunch_ledger"

    id = Column(Integer, primary_key=True)
    program_id = Column(Integer, ForeignKey("lunch_program.id"), nullable=False)
    date = Column(DateTime, nullable=True)
    kind = Column(String, default="in")             # in=รับ / out=จ่าย
    detail = Column(String, default="")             # รายละเอียด
    amount = Column(Float, default=0.0)
    ref = Column(String, default="")                # เลขที่งวด/ใบเสร็จ
    procurement_id = Column(Integer, ForeignKey("procurement.id"), nullable=True)  # ผูกเรื่องจ้างเหมา (ถ้ามี)
    round_id = Column(Integer, ForeignKey("lunch_hire_round.id"), nullable=True)   # มาจากรอบจ้างเหมา (ถ้าใช่)
    installment_id = Column(Integer, ForeignKey("lunch_installment.id"), nullable=True)  # มาจากงวด (ถ้าใช่)
    finance_txn_id = Column(Integer, ForeignKey("finance_txn.id"), nullable=True)  # รายการคู่ในบัญชีการเงินหลัก
    loan_id = Column(Integer, ForeignKey("money_loan.id"), nullable=True)          # จ่ายเงินยืมซื้อวัตถุดิบ (ถ้าใช่)
    loan_return_id = Column(Integer, ForeignKey("loan_return.id"), nullable=True)  # รับคืนเงินสดจากการส่งใช้ (ถ้าใช่)
    created_at = Column(DateTime, default=datetime.now)

    program = relationship("LunchProgram", back_populates="ledger")


class LunchHireRound(Base):
    """รอบการจ้างเหมาประกอบอาหารกลางวัน (รายวัน/สัปดาห์/เดือน)
    แต่ละรอบ = 1 ช่วงเวลา + วงเงิน ผูกเรื่องจัดจ้าง 1 เรื่อง และเมื่อจ่ายแล้วลงบัญชีอัตโนมัติ"""
    __tablename__ = "lunch_hire_round"

    id = Column(Integer, primary_key=True)
    calendar_dates = Column(Text, nullable=True)  # Frozen service dates; NULL preserves pre-upgrade counting.
    program_id = Column(Integer, ForeignKey("lunch_program.id"), nullable=False)
    seq = Column(Integer, default=1)                 # รอบที่
    period_type = Column(String, default="month")    # day=รายวัน / week=รายสัปดาห์ / month=รายเดือน
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)
    days = Column(Integer, default=0)                # จำนวนวันทำการในรอบ (หักวันหยุดแล้ว)
    vendor_id = Column(Integer, ForeignKey("vendor.id"), nullable=True)  # ผู้รับจ้าง
    amount = Column(Float, default=0.0)              # วงเงินรอบนี้ (ค่าจ้างบุคคล/จ้างเหมา)
    fuel_cost = Column(Float, default=0.0)           # ค่าเชื้อเพลิงประกอบอาหาร (แก๊ส/ถ่าน) ต่อรอบ
    cook_wage = Column(Float, default=0.0)           # ค่าจ้างแม่ครัวต่อรอบ (หักต่อรอบ)
    procurement_id = Column(Integer, ForeignKey("procurement.id"), nullable=True)  # เรื่องจัดจ้างที่ผูก
    order_no = Column(String, default="")            # เลขที่ตกลงจ้าง/ใบสั่งจ้าง เช่น 27/2568
    order_date = Column(DateTime, nullable=True)     # วันที่ตกลงจ้าง/ใบสั่งจ้าง
    memo_no = Column(String, default="")             # (เดิม) เลขบันทึกข้อความรวม - ใช้เป็น fallback
    memo_date = Column(DateTime, nullable=True)
    command_no = Column(String, default="")          # (เดิม) เลขคำสั่งรวม - fallback
    command_date = Column(DateTime, nullable=True)
    doc_nos = Column(Text, default="")               # JSON เลขที่/วันที่ราย "ฉบับเอกสาร" {kind:{no,date}} -> ทะเบียนกลาง
    status = Column(String, default="ร่าง")          # ร่าง / จ้างแล้ว / จ่ายแล้ว
    note = Column(String, default="")
    vat_include = Column(Boolean, default=False)  # ผู้รับจ้างจด VAT ราคารวม VAT 7% -> ถอด VAT ก่อนคิดภาษีหัก ณ ที่จ่าย
    pay_mode = Column(String, default="installment")  # installment=จ่ายทุกงวด / round=ส่งมอบตรวจรับรายงวด จ่ายครั้งเดียวทั้งรอบ
    paid_date = Column(DateTime, nullable=True)   # วันที่จ่ายจริงตอนปิดรอบ (แยกจากวันสิ้นสุดรอบ)
    loan_id = Column(Integer, ForeignKey("money_loan.id"), nullable=True)  # สัญญายืมเงินซื้อวัตถุดิบ (แม่ครัว/ซื้อวัตถุดิบ) ในทะเบียนคุมเงินยืม
    created_at = Column(DateTime, default=datetime.now)

    program = relationship("LunchProgram", back_populates="rounds")
    vendor = relationship("Vendor")
    loan = relationship("MoneyLoan")
    installments = relationship("LunchInstallment", back_populates="round",
                               cascade="all, delete-orphan", order_by="LunchInstallment.seq")
    committees = relationship("LunchCommittee", back_populates="round",
                             cascade="all, delete-orphan",
                             order_by="LunchCommittee.kind, LunchCommittee.seq")


class LunchCommittee(Base):
    """กรรมการในสัญญาจ้างเหมาอาหารกลางวัน 3 ชุด: จัดทำ TOR / ควบคุมงาน / ตรวจรับ"""
    __tablename__ = "lunch_committee"

    id = Column(Integer, primary_key=True)
    round_id = Column(Integer, ForeignKey("lunch_hire_round.id"), nullable=False)
    kind = Column(String, default="inspect")        # tor / control / inspect
    seq = Column(Integer, default=1)
    name = Column(String, default="")
    position = Column(String, default="ครู")        # ตำแหน่ง
    role = Column(String, default="กรรมการ")        # ประธานกรรมการ / กรรมการ / กรรมการและเลขานุการ
    inspect_days = Column(String, default="")        # วันตรวจรับของกรรมการคนนี้ (ISO date คั่นด้วย ,) - เฉพาะชุดตรวจรับ

    round = relationship("LunchHireRound", back_populates="committees")


class LunchInstallment(Base):
    """งวดงานย่อยในสัญญาจ้างเหมา 1 รอบ (แต่ละงวด: ส่งมอบ -> ตรวจรับ -> เบิกจ่าย)
    1 สัญญา (LunchHireRound) มักแบ่งเป็นหลายงวด เช่น 5 งวด งวดละ 10 วัน"""
    __tablename__ = "lunch_installment"

    id = Column(Integer, primary_key=True)
    calendar_dates = Column(Text, nullable=True)  # Frozen service dates; NULL preserves pre-upgrade counting.
    round_id = Column(Integer, ForeignKey("lunch_hire_round.id"), nullable=False)
    seq = Column(Integer, default=1)                 # งวดที่
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)
    days = Column(Integer, default=0)                # จำนวนวันในงวด
    amount = Column(Float, default=0.0)              # เงินงวดนี้
    deliver_date = Column(DateTime, nullable=True)   # วันที่ส่งมอบงาน
    inspect_date = Column(DateTime, nullable=True)   # วันที่ตรวจรับ
    status = Column(String, default="ร่าง")          # ร่าง / ส่งมอบแล้ว / ตรวจรับแล้ว / จ่ายแล้ว
    note = Column(String, default="")
    penalty_days = Column(Integer, default=0)        # วันที่ผู้รับจ้างไม่ส่งมอบตามข้อตกลง (คิดค่าปรับร้อยละ 0.2 ต่อวัน)
    created_at = Column(DateTime, default=datetime.now)

    round = relationship("LunchHireRound", back_populates="installments")


class LunchMealCount(Base):
    """จำนวนนักเรียนที่รับประทานอาหารกลางวันจริง รายวัน รายชั้น (จ้างเหมาปรุงสำเร็จ)
    คู่มือ สพฐ. 2569: โรงเรียนจ่ายเงินตามที่ได้ประกอบอาหารจริงในแต่ละงวด"""
    __tablename__ = "lunch_meal_count"
    __table_args__ = (UniqueConstraint("program_id", "date", "class_id", name="uq_lunch_meal"),)

    id = Column(Integer, primary_key=True)
    program_id = Column(Integer, ForeignKey("lunch_program.id"), nullable=False, index=True)
    date = Column(DateTime, nullable=False)
    class_id = Column(Integer, ForeignKey("lunch_class.id"), nullable=False)
    count = Column(Integer, default=0)


class LunchMenu(Base):
    """เมนู/สำรับอาหารกลางวันรายวัน (อาหารคาว + ของหวาน/ผลไม้) ใช้พิมพ์ตารางเมนูประจำเดือน"""
    __tablename__ = "lunch_menu"

    id = Column(Integer, primary_key=True)
    program_id = Column(Integer, ForeignKey("lunch_program.id"), nullable=False)
    date = Column(DateTime, nullable=True)
    main = Column(String, default="")       # อาหารคาว (จานหลัก)
    dessert = Column(String, default="")    # ของหวาน/ผลไม้
    note = Column(String, default="")
    groups = Column(String, default="")     # Legacy field; retained for existing databases, not used by menu workflows.
    created_at = Column(DateTime, default=datetime.now)

    program = relationship("LunchProgram", back_populates="menus")


class LunchIngredient(Base):
    """วัตถุดิบ/เครื่องปรุงที่ซื้อรายวัน (วิธีซื้อวัตถุดิบเอง)
    ใบรับรายงานวัตถุดิบ / ใบรับรองการจ่ายเงิน / สรุปรายการจัดซื้อ (ตรวจรับ) ดึงข้อมูลไปเติมให้"""
    __tablename__ = "lunch_ingredient"

    id = Column(Integer, primary_key=True)
    program_id = Column(Integer, ForeignKey("lunch_program.id"), nullable=False)
    date = Column(DateTime, nullable=True)          # วันที่ซื้อ/ใช้ประกอบอาหาร
    seq = Column(Integer, default=0)                # ลำดับในวันนั้น
    name = Column(String, default="")               # ชื่อวัตถุดิบ/เครื่องปรุง
    quantity = Column(Float, default=0.0)
    unit = Column(String, default="")               # หน่วยนับ (กก./ขวด/ผล ฯลฯ)
    unit_price = Column(Float, default=0.0)         # ราคาต่อหน่วย (บาท)
    created_at = Column(DateTime, default=datetime.now)

    program = relationship("LunchProgram", back_populates="ingredients")


class LunchStudent(Base):
    """นักเรียนในโครงการอาหารกลางวัน (สำหรับติดตามภาวะโภชนาการ)"""
    __tablename__ = "lunch_student"

    id = Column(Integer, primary_key=True)
    program_id = Column(Integer, ForeignKey("lunch_program.id"), nullable=False)
    student_id = Column(Integer, ForeignKey("student.id"), nullable=True)  # มาจากทะเบียนกลาง (ถ้าดึงเข้ามา)
    name = Column(String, nullable=False)           # ชื่อ-นามสกุล
    sex = Column(String, default="")                # M=ชาย / F=หญิง
    birthdate = Column(DateTime, nullable=True)     # วันเกิด (คำนวณอายุตอนชั่ง)
    level = Column(String, default="")              # ระดับชั้น เช่น ป.1
    created_at = Column(DateTime, default=datetime.now)

    program = relationship("LunchProgram", back_populates="students")
    measures = relationship("LunchMeasure", back_populates="student",
                            cascade="all, delete-orphan", order_by="LunchMeasure.term")


class LunchMeasure(Base):
    """การชั่งน้ำหนัก/วัดส่วนสูง 1 ครั้ง (ต่อเทอม) -> ใช้จัดกลุ่มภาวะโภชนาการ"""
    __tablename__ = "lunch_measure"

    id = Column(Integer, primary_key=True)
    student_id = Column(Integer, ForeignKey("lunch_student.id"), nullable=False)
    term = Column(Integer, default=1)               # เทอม 1 / 2
    date = Column(DateTime, nullable=True)          # วันที่ชั่ง
    weight = Column(Float, default=0.0)             # กก.
    height = Column(Float, default=0.0)             # ซม.
    created_at = Column(DateTime, default=datetime.now)

    student = relationship("LunchStudent", back_populates="measures")


# ============================================================
# บัญชีหนังสือเรียน / แบบฝึกหัด (เงินอุดหนุนค่าหนังสือเรียน)
# ============================================================
class TextBook(Base):
    """ทะเบียนหนังสือเรียน/แบบฝึกหัด 1 รายการ (ต่อปีการศึกษา)
    คงเหลือ = รับเข้า - เบิกออก (คำนวณจากใบเบิก)"""
    __tablename__ = "textbook"

    id = Column(Integer, primary_key=True)
    selection_key = Column(String, nullable=True, unique=True)  # ป้องกันนำเข้ารายการคัดเลือกซ้ำ
    year = Column(Integer, nullable=False)          # ปีการศึกษา พ.ศ.
    level = Column(String, default="")              # ระดับชั้น เช่น ป.1
    room = Column(String, default="")               # ห้อง เช่น 2 (ว่าง = ใช้ทุกห้องในชั้นนี้)
    subject = Column(String, default="")            # กลุ่มสาระ/วิชา
    title = Column(String, nullable=False)          # ชื่อหนังสือ
    publisher = Column(String, default="")          # สำนักพิมพ์
    unit_price = Column(Float, default=0.0)         # ราคาต่อเล่ม
    qty_received = Column(Integer, default=0)       # จำนวนรับเข้า (เล่ม)
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

    @property
    def amount(self) -> float:
        return (self.qty_received or 0) * (self.unit_price or 0)


class TextbookPurchase(Base):
    """ข้อมูลการจัดซื้อหนังสือเรียน 1 ปีการศึกษา (ใช้ออก TOR และเอกสารชุดคัดเลือก/จัดซื้อ)
    เก็บรายการคัดเลือกแยกจากทะเบียนรับเข้า; ข้อมูลเดิมที่ยังไม่มีรายการคัดเลือกใช้ทะเบียนเดิม"""
    __tablename__ = "textbook_purchase"

    id = Column(Integer, primary_key=True)
    selection_items = Column(Text, nullable=True)     # รายการคัดเลือก JSON; null = ข้อมูลเดิมจากทะเบียน
    sync_log = Column(Text, nullable=True)            # ประวัติสร้าง/แก้เรื่องจัดซื้อจากหน้านี้ JSON list
    contact_phone = Column(String, default="")
    year = Column(Integer, nullable=False)             # ปีการศึกษา พ.ศ.
    fiscal_year = Column(Integer, nullable=True)       # ปีงบประมาณ พ.ศ.
    method = Column(String, default="เฉพาะเจาะจง")     # วิธีซื้อ
    budget_source = Column(String, default="เงินอุดหนุนรัฐบาล")
    total_budget = Column(Float, default=0.0)          # วงเงินงบประมาณที่ได้รับ
    price_ref = Column(Float, default=0.0)             # ราคากลาง (0 = ใช้ยอดรวมรายการ)
    period_text = Column(String, default="")           # ระยะเวลาดำเนินการ เช่น เมษายน - พฤษภาคม 2569
    delivery_days = Column(Integer, default=15)        # ส่งมอบภายใน (วันทำการ)
    delivery_place = Column(String, default="")        # สถานที่ส่งมอบ
    purpose = Column(Text, default="")                 # วัตถุประสงค์
    conditions = Column(Text, default="")              # เงื่อนไขเพิ่มเติม (บรรทัดละข้อ)
    contact = Column(Text, default="")                 # ช่องทางติดต่อ/เสนอแนะ
    members = Column(Text, default="")                 # กก.จัดทำร่าง TOR/ตรวจรับ (JSON list)
    tor_memo_no = Column(String, default="")           # เลขที่บันทึกขอความเห็นชอบ TOR
    tor_memo_date = Column(DateTime, nullable=True)
    cmd_no = Column(String, default="")                # เลขที่คำสั่งแต่งตั้งผู้จัดทำร่าง TOR/ผู้ตรวจรับ
    cmd_date = Column(DateTime, nullable=True)
    # ---- ชุดเอกสารคัดเลือกหนังสือ (ก่อนถึงขั้นจัดซื้อ) ----
    memo_no = Column(String, default="")               # บันทึกขออนุญาตดำเนินการคัดเลือก
    memo_date = Column(DateTime, nullable=True)
    order_no = Column(String, default="")              # คำสั่งแต่งตั้งคณะกรรมการคัดเลือกหนังสือ
    order_date = Column(DateTime, nullable=True)
    announce_no = Column(String, default="")           # ประกาศแต่งตั้งคณะกรรมการภาคี 4 ฝ่าย
    announce_date = Column(DateTime, nullable=True)
    invite_no = Column(String, default="")             # หนังสือเชิญประชุม
    invite_date = Column(DateTime, nullable=True)
    meet_date = Column(DateTime, nullable=True)        # วันประชุมคัดเลือกหนังสือ
    meet_time = Column(String, default="")             # เวลา เช่น 09.00 - 12.00 น.
    meet_place = Column(String, default="")            # สถานที่ประชุม
    rates = Column(Text, default="")                   # อัตราค่าหนังสือรายหัว {ชั้น: บาท} (JSON)
    boards = Column(Text, default="")                  # กรรมการ 3 ชุด (JSON)
    parties = Column(Text, default="")                 # ภาคี 4 ฝ่าย (JSON)
    academic_head = Column(String, default="")         # หัวหน้างานวิชาการ (ผู้เสนอบันทึก)
    vendor_name = Column(String, default="")           # ผู้ขาย (ใช้ตั้งคู่สัญญาในเรื่องจัดซื้อ)
    # เรื่องจัดซื้อในงานพัสดุที่สร้างจากรายการคัดเลือกนี้ (ใช้แม่แบบเอกสารพัสดุชุดเดิม)
    procurement_id = Column(Integer, ForeignKey("procurement.id"), nullable=True)
    recorder = Column(String, default="")              # ผู้จดรายงานการประชุม
    created_at = Column(DateTime, default=datetime.now)


class TextbookBerk(Base):
    """ใบเบิกหนังสือเรียน/แบบฝึกหัด (จ่ายหนังสือให้ชั้นเรียน/ครูผู้รับ)"""
    __tablename__ = "textbook_berk"

    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)          # ปีการศึกษา พ.ศ.
    berk_no = Column(String, default="")            # เลขที่ใบเบิก
    date = Column(DateTime, nullable=True)
    recipient = Column(String, default="")          # ผู้รับ/ชั้นเรียน
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

    items = relationship("TextbookBerkItem", back_populates="berk",
                         cascade="all, delete-orphan")


class TextbookBerkItem(Base):
    """รายการหนังสือในใบเบิก 1 ใบ"""
    __tablename__ = "textbook_berk_item"

    id = Column(Integer, primary_key=True)
    berk_id = Column(Integer, ForeignKey("textbook_berk.id"), nullable=False)
    book_id = Column(Integer, ForeignKey("textbook.id"), nullable=True)
    qty = Column(Integer, default=0)

    berk = relationship("TextbookBerk", back_populates="items")
    book = relationship("TextBook")


class LeaveEntitlement(Base):
    """สิทธิ์วันลาต่อปี (ตั้งเองหรือกดตามระเบียบราชการ) ระดับโรงเรียน แยกตามปี+ประเภทลา"""
    __tablename__ = "leave_entitlement"
    __table_args__ = (UniqueConstraint("year", "leave_type", name="uq_leave_ent_year_type"),)

    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)          # ปี พ.ศ.
    leave_type = Column(String, nullable=False)     # sick/personal/vacation/maternity/ordain
    days = Column(Float, default=0.0)               # สิทธิ์ (วันทำการ) ต่อปี


class LeaveRecord(Base):
    """รายการลาของบุคลากร (คำนวณวันลาคงเหลือ + ออกใบลา)"""
    __tablename__ = "leave_record"

    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=False)
    year = Column(Integer, nullable=False)          # ปี พ.ศ. ที่นับสิทธิ์
    leave_type = Column(String, default="sick")     # sick/personal/vacation/maternity/ordain
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)
    days = Column(Float, default=0.0)               # จำนวนวันลา (วันทำการ)
    reason = Column(String, default="")             # เหตุผล/รายละเอียด
    contact = Column(String, default="")            # ที่อยู่/เบอร์ติดต่อระหว่างลา
    doc_no = Column(String, default="")             # เลขที่ใบลา (ถ้ามี)
    created_at = Column(DateTime, default=datetime.now)

    person = relationship("Person", back_populates="leaves")


class TravelRecord(Base):
    """ทะเบียนไปราชการของบุคลากร + ออกคำสั่งไปราชการ"""
    __tablename__ = "travel_record"

    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=False)
    year = Column(Integer, nullable=False)          # ปี พ.ศ.
    subject = Column(String, default="")            # เรื่อง/ภารกิจ (เช่น อบรมหลักสูตร...)
    place = Column(String, default="")              # สถานที่/จังหวัด
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)
    days = Column(Float, default=0.0)
    budget = Column(Float, default=0.0)             # ค่าใช้จ่าย/งบประมาณ
    doc_no = Column(String, default="")             # เลขที่คำสั่ง
    doc_date = Column(DateTime, nullable=True)      # วันที่คำสั่ง
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

    person = relationship("Person", back_populates="travels")


class Decoration(Base):
    """เครื่องราชอิสริยาภรณ์ที่บุคลากรได้รับ (สำหรับ ก.พ.7)"""
    __tablename__ = "decoration"

    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=False)
    name = Column(String, default="")       # ชั้นตรา เช่น เบญจมดิเรกคุณาภรณ์ (บ.ภ.)
    year = Column(Integer, nullable=True)   # ปี พ.ศ. ที่ได้รับ
    ref = Column(String, default="")        # เลขที่ประกาศ/ราชกิจจานุเบกษา
    person = relationship("Person", back_populates="decorations")


class RankHistory(Base):
    """ประวัติการดำรงตำแหน่ง/เลื่อนวิทยฐานะ (สำหรับ ก.พ.7)"""
    __tablename__ = "rank_history"

    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=False)
    date = Column(DateTime, nullable=True)  # วันที่มีผล
    position = Column(String, default="")   # ตำแหน่ง
    rank = Column(String, default="")       # วิทยฐานะ/ระดับ
    doc_no = Column(String, default="")     # เลขที่คำสั่ง
    note = Column(String, default="")
    person = relationship("Person", back_populates="rank_history")


# ===================== งานวิชาการ (ผลการเรียน · ปพ.5 / ปพ.6) =====================
# หลักคิด: ทะเบียนนักเรียนกลาง (Student) คือมาสเตอร์ที่ "ใช้ซ้ำทุกปี" และเลื่อนชั้นได้
# งานวิชาการจึง "คัดลอกตอนดึง" เข้ามาเก็บเป็นสำเนารายปี (AcadStudent) เหมือนที่งาน
# ภาวะโภชนาการทำ - เพื่อให้ผลการเรียนปี 2567 ไม่ขยับตามเมื่อเด็กเลื่อนชั้นไป ป.2

class AcadClass(Base):
    """ห้องเรียนของปีการศึกษาหนึ่ง (ปี × ชั้น × ห้อง)"""
    __tablename__ = "acad_class"

    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)          # ปีการศึกษา (พ.ศ.)
    level = Column(String, default="")              # ระดับชั้น เช่น ป.1
    room = Column(String, default="")               # ห้อง เช่น 1
    # ครูประจำชั้นเป็นความสัมพันธ์ "ปี×ชั้น×ห้อง -> ครู" ไม่ใช่คุณสมบัติของครู
    # (ถ้าเก็บไว้ที่ Person ปีหน้าครูย้ายห้อง ปพ.6 ของปีเก่าจะเปลี่ยนชื่อตามไปด้วย)
    homeroom_id = Column(Integer, ForeignKey("person.id"), nullable=True)     # ครูประจำชั้น
    co_homeroom_id = Column(Integer, ForeignKey("person.id"), nullable=True)  # ครูคู่ชั้น (ไม่บังคับ)
    note = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)

    homeroom = relationship("Person", foreign_keys=[homeroom_id])
    co_homeroom = relationship("Person", foreign_keys=[co_homeroom_id])
    students = relationship("AcadStudent", back_populates="klass",
                            cascade="all, delete-orphan")
    teachings = relationship("AcadTeaching", back_populates="klass",
                             cascade="all, delete-orphan")


class AcadStudent(Base):
    """สำเนานักเรียนในห้องนั้นของปีนั้น (ดึงจากทะเบียนกลาง แล้วเก็บสำเนาไว้)"""
    __tablename__ = "acad_student"

    id = Column(Integer, primary_key=True)
    class_id = Column(Integer, ForeignKey("acad_class.id"), nullable=False)
    student_id = Column(Integer, ForeignKey("student.id"), nullable=True)  # ย้อนไปทะเบียนกลาง (ถ้าดึงมา)
    seq = Column(Integer, default=0)                # เลขที่ในห้อง
    student_no = Column(String, default="")         # เลขประจำตัวนักเรียน (สำเนา)
    name = Column(String, nullable=False)
    sex = Column(String, default="")                # M/F

    klass = relationship("AcadClass", back_populates="students")
    scores = relationship("AcadScore", back_populates="student",
                          cascade="all, delete-orphan")
    eval = relationship("AcadEval", back_populates="student", uselist=False,
                        cascade="all, delete-orphan")


class AcadCertificate(Base):
    __tablename__ = 'acad_certificate'
    id = Column(Integer, primary_key=True)
    acad_student_id = Column(Integer, ForeignKey('acad_student.id'), nullable=False)
    number = Column(String, nullable=False, unique=True)
    payload = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.now)


class AcadSubject(Base):
    """รายวิชาของระดับชั้นในปีนั้น (ไม่ผูกห้อง - ครูผู้สอนอยู่ที่ AcadTeaching)"""
    __tablename__ = "acad_subject"

    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)          # ปีการศึกษา (พ.ศ.)
    level = Column(String, default="")              # ระดับชั้น เช่น ป.1
    code = Column(String, default="")               # รหัสวิชา เช่น ท11101
    name = Column(String, nullable=False)           # ชื่อรายวิชา
    learn_group = Column(String, default="")        # กลุ่มสาระการเรียนรู้
    kind = Column(String, default="พื้นฐาน")        # พื้นฐาน / เพิ่มเติม
    hours = Column(Integer, default=0)              # เวลาเรียน (ชม./ปี หรือ ชม./ภาค)
    credit = Column(Float, default=0.0)             # หน่วยกิต (มัธยม)
    mid_max = Column(Integer, default=70)           # คะแนนเก็บเต็ม (สัดส่วนต่างกันได้รายวิชา)
    final_max = Column(Integer, default=30)         # คะแนนปลายภาคเต็ม
    term = Column(Integer, default=0)               # 0 = ทั้งปี (ประถม) · 1/2 = ภาคเรียน (มัธยม)
    seq = Column(Integer, default=0)                # ลำดับแสดงผล
    indicator_codes = Column(Text, default="")      # ตัวชี้วัดที่ครูเลือกใช้ (คั่นด้วย |) ว่าง = ใช้ทุกตัว
    created_at = Column(DateTime, default=datetime.now)

    teachings = relationship("AcadTeaching", back_populates="subject",
                             cascade="all, delete-orphan")
    scores = relationship("AcadScore", back_populates="subject",
                          cascade="all, delete-orphan")


class AcadLessonPlan(Base):
    """Opt-in period attendance and optional term targets, per classroom/subject."""
    __tablename__ = "acad_lesson_plan"
    id = Column(Integer, primary_key=True)
    class_id = Column(Integer, ForeignKey("acad_class.id"), nullable=False)
    subject_id = Column(Integer, ForeignKey("acad_subject.id"), nullable=False)
    term1_minutes = Column(Integer, nullable=True)
    term2_minutes = Column(Integer, nullable=True)
    klass = relationship("AcadClass", backref=backref("lesson_plans", cascade="all, delete-orphan"))
    subject = relationship("AcadSubject", backref=backref("lesson_plans", cascade="all, delete-orphan"))
    __table_args__ = (UniqueConstraint("class_id", "subject_id"),)


class AcadLesson(Base):
    """Snapshot of one teaching period; calendar/timetable edits never rewrite it."""
    __tablename__ = "acad_lesson"
    id = Column(Integer, primary_key=True)
    class_id = Column(Integer, ForeignKey("acad_class.id"), nullable=False)
    subject_id = Column(Integer, ForeignKey("acad_subject.id"), nullable=False)
    date = Column(Date, nullable=False)
    term = Column(Integer, nullable=False)
    slot = Column(String, nullable=False)
    minutes = Column(Integer, nullable=False)
    source = Column(String, default="manual")
    klass = relationship("AcadClass", backref=backref("lessons", cascade="all, delete-orphan"))
    subject = relationship("AcadSubject", backref=backref("lessons", cascade="all, delete-orphan"))
    __table_args__ = (UniqueConstraint("class_id", "subject_id", "date", "slot"),)


class AcadLessonMark(Base):
    __tablename__ = "acad_lesson_mark"
    id = Column(Integer, primary_key=True)
    lesson_id = Column(Integer, ForeignKey("acad_lesson.id"), nullable=False)
    acad_student_id = Column(Integer, ForeignKey("acad_student.id"), nullable=False)
    mark = Column(String, nullable=False)
    lesson = relationship("AcadLesson", backref=backref("marks", cascade="all, delete-orphan"))
    student = relationship("AcadStudent", backref=backref("lesson_marks", cascade="all, delete-orphan"))
    __table_args__ = (UniqueConstraint("lesson_id", "acad_student_id"),)


class AcadTeaching(Base):
    """ครูผู้สอน = รายวิชา × ห้อง (วิชาเดียวกันคนละห้อง คนละครูได้)"""
    __tablename__ = "acad_teaching"

    id = Column(Integer, primary_key=True)
    class_id = Column(Integer, ForeignKey("acad_class.id"), nullable=False)
    subject_id = Column(Integer, ForeignKey("acad_subject.id"), nullable=False)
    teacher_id = Column(Integer, ForeignKey("person.id"), nullable=True)

    klass = relationship("AcadClass", back_populates="teachings")
    subject = relationship("AcadSubject", back_populates="teachings")
    teacher = relationship("Person")


class AcadScore(Base):
    """ผลการเรียนรายวิชาของนักเรียน 1 คน"""
    __tablename__ = "acad_score"

    id = Column(Integer, primary_key=True)
    acad_student_id = Column(Integer, ForeignKey("acad_student.id"), nullable=False)
    subject_id = Column(Integer, ForeignKey("acad_subject.id"), nullable=False)
    term = Column(Integer, default=0)               # 0 = ทั้งปี · 1/2 = ภาคเรียน
    score_mid = Column(Float, nullable=True)        # คะแนนเก็บ/ระหว่างภาค
    score_final = Column(Float, nullable=True)      # คะแนนปลายภาค
    score = Column(Float, nullable=True)            # คะแนนรวม (0-100)
    grade = Column(String, default="")              # 4/3.5/.../0 หรือ ร/มส (แก้มือทับได้)
    # True = ครูเลือกเกรดเอง (ไม่คิดจากคะแนน) · False = เกรดคิดอัตโนมัติ ต้องคิดใหม่ทุกครั้งที่คะแนนเปลี่ยน
    grade_manual = Column(Boolean, default=False)

    student = relationship("AcadStudent", back_populates="scores")
    subject = relationship("AcadSubject", back_populates="scores")


class AcadAssignment(Base):
    """ชิ้นงาน/การสอบที่ใช้เก็บคะแนนระหว่างภาคของรายวิชา (รวมสอบกลางภาค)
    คะแนนเก็บ (score_mid) = ผลรวมคะแนนทุกชิ้นงานของวิชานั้น ๆ ต่อภาคเรียน"""
    __tablename__ = "acad_assignment"

    id = Column(Integer, primary_key=True)
    subject_id = Column(Integer, ForeignKey("acad_subject.id"), nullable=False)
    term = Column(Integer, default=0)               # 0 = ทั้งปี · 1/2 = ภาคเรียน
    name = Column(String, default="")               # เช่น ใบงานที่ 1 / สอบกลางภาค
    max_score = Column(Float, default=10.0)         # คะแนนเต็มของชิ้นงานนี้
    is_midterm = Column(Boolean, default=False)     # ทำเครื่องหมายว่าเป็นสอบกลางภาค
    seq = Column(Integer, default=0)                # ลำดับแสดงผล

    subject = relationship("AcadSubject")
    item_scores = relationship("AcadAssignmentScore", back_populates="assignment",
                               cascade="all, delete-orphan")


class AcadAssignmentScore(Base):
    """คะแนนของนักเรียน 1 คน ต่อชิ้นงาน 1 ชิ้น"""
    __tablename__ = "acad_assignment_score"

    id = Column(Integer, primary_key=True)
    assignment_id = Column(Integer, ForeignKey("acad_assignment.id"), nullable=False)
    acad_student_id = Column(Integer, ForeignKey("acad_student.id"), nullable=False)
    score = Column(Float, nullable=True)

    assignment = relationship("AcadAssignment", back_populates="item_scores")

    __table_args__ = (UniqueConstraint("assignment_id", "acad_student_id",
                                       name="uq_assignment_student"),)


class AcadIndicatorResult(Base):
    """ผลการประเมินตัวชี้วัดรายวิชาของนักเรียน 1 คน (ตามหลักสูตรแกนกลาง 2551)
    ตัวชี้วัดผูกด้วยกลุ่มสาระ+ชั้น (ชุดข้อมูลกลาง) เก็บผลด้วย code เช่น 'ท 1.1 ป.6/1'"""
    __tablename__ = "acad_indicator_result"

    id = Column(Integer, primary_key=True)
    acad_student_id = Column(Integer, ForeignKey("acad_student.id"), nullable=False)
    subject_id = Column(Integer, ForeignKey("acad_subject.id"), nullable=False)
    code = Column(String, nullable=False)           # รหัสตัวชี้วัด เช่น ท 1.1 ป.6/1
    score = Column(Integer, nullable=True)           # คะแนน 0-3 ต่อตัวชี้วัด (ตามไฟล์จริง)
    passed = Column(Boolean, default=False)          # ผ่าน (score>=1) - คงไว้ให้ ปพ.6 เดิมใช้

    __table_args__ = (UniqueConstraint("acad_student_id", "subject_id", "code",
                                       name="uq_indicator_student"),)


class AcadEval(Base):
    """ผลการประเมินรายคน/ปี ที่ ปพ.6 (สมุดพก) ต้องใช้"""
    __tablename__ = "acad_eval"

    id = Column(Integer, primary_key=True)
    acad_student_id = Column(Integer, ForeignKey("acad_student.id"), nullable=False)
    read_think = Column(String, default="")         # อ่าน คิดวิเคราะห์ และเขียน
    desired_char = Column(String, default="")       # คุณลักษณะอันพึงประสงค์
    # DEPRECATED: กิจกรรมพัฒนาผู้เรียนย้ายไป AcadActivity/AcadActivityResult (ตั้งค่าเองได้)
    # เก็บคอลัมน์ไว้เฉย ๆ ไม่ลบ (ลบใน SQLite ยุ่งยากและไม่ได้อะไรกลับมา) แต่เลิกใช้แล้ว
    act_guidance = Column(String, default="")       # (เลิกใช้)
    act_scout = Column(String, default="")          # (เลิกใช้)
    act_club = Column(String, default="")           # (เลิกใช้)
    act_social = Column(String, default="")         # (เลิกใช้)
    days_open = Column(Integer, nullable=True)      # จำนวนวันเปิดเรียน (ปกติ = ของห้อง)
    # ครูตั้งวันเปิดเรียนของคนนี้เอง (เช่น ย้ายเข้ากลางปี) -> ห้ามให้ระบบคำนวณทับ
    # ปกติ False = เดินตามปฏิทิน/ยอดของห้องเสมอ แก้ปฏิทินแล้วตัวเลขขยับตาม
    days_open_manual = Column(Boolean, default=False)
    days_present = Column(Integer, nullable=True)   # จำนวนวันมาเรียน
    days_sick = Column(Integer, nullable=True)      # ป่วย (วัน) - สรุปเวลาเรียนใน ปพ.5
    days_leave = Column(Integer, nullable=True)     # ลา (วัน)
    days_absent = Column(Integer, nullable=True)    # ขาด (วัน)
    weight = Column(Float, nullable=True)           # น้ำหนัก (กก.)
    height = Column(Float, nullable=True)           # ส่วนสูง (ซม.)
    comment = Column(Text, default="")              # ความเห็นครูประจำชั้น

    student = relationship("AcadStudent", back_populates="eval")


class AcadCharEval(Base):
    """คุณลักษณะอันพึงประสงค์ 8 ข้อ รายวิชา (แถวละ นักเรียน x วิชา · คะแนน 0-3 ต่อข้อ)
    เฉลี่ย -> ผล (ดีเยี่ยม/ดี/ผ่าน/ไม่ผ่าน) คำนวณตอนใช้ ไม่เก็บซ้ำ"""
    __tablename__ = "acad_char_eval"

    id = Column(Integer, primary_key=True)
    acad_student_id = Column(Integer, ForeignKey("acad_student.id"), nullable=False)
    subject_id = Column(Integer, ForeignKey("acad_subject.id"), nullable=False)
    term = Column(Integer, default=0)               # 0 = ทั้งปี (มัธยม/เดิม) · 1/2 = ภาคเรียน (ประถม)
    c1 = Column(Integer, nullable=True)
    c2 = Column(Integer, nullable=True)
    c3 = Column(Integer, nullable=True)
    c4 = Column(Integer, nullable=True)
    c5 = Column(Integer, nullable=True)
    c6 = Column(Integer, nullable=True)
    c7 = Column(Integer, nullable=True)
    c8 = Column(Integer, nullable=True)


class AcadReadEval(Base):
    """อ่าน คิดวิเคราะห์ เขียนสื่อความ รายวิชา (0-3 ต่อด้าน)"""
    __tablename__ = "acad_read_eval"

    id = Column(Integer, primary_key=True)
    acad_student_id = Column(Integer, ForeignKey("acad_student.id"), nullable=False)
    subject_id = Column(Integer, ForeignKey("acad_subject.id"), nullable=False)
    term = Column(Integer, default=0)               # 0 = ทั้งปี (มัธยม/เดิม) · 1/2 = ภาคเรียน (ประถม)
    r_read = Column(Integer, nullable=True)     # การอ่าน
    r_think = Column(Integer, nullable=True)    # การคิดวิเคราะห์
    r_write = Column(Integer, nullable=True)    # การเขียนสื่อความ


class AcadOnet(Base):
    """ผลการทดสอบระดับชาติ O-NET รายคน x รายวิชา (เฉพาะชั้นปลายทาง ป.6/ม.3/ม.6)
    พิมพ์ในสมุดพก ปพ.6 หน้ากิจกรรม/ผลการทดสอบระดับชาติ"""
    __tablename__ = "acad_onet"

    id = Column(Integer, primary_key=True)
    acad_student_id = Column(Integer, ForeignKey("acad_student.id"), nullable=False)
    subject = Column(String, nullable=False)        # ชื่อวิชา (ภาษาไทย/คณิตศาสตร์/วิทยาศาสตร์/ภาษาอังกฤษ)
    full_score = Column(Float, nullable=True)       # คะแนนเต็ม
    score = Column(Float, nullable=True)            # คะแนนที่ได้


class AcadAttendance(Base):
    """วันมาเรียนรายเดือน รายคน (เดือน 1-12 ปฏิทิน · ปีการศึกษาไทย พ.ค.->มี.ค.)"""
    __tablename__ = "acad_attendance"

    id = Column(Integer, primary_key=True)
    acad_student_id = Column(Integer, ForeignKey("acad_student.id"), nullable=False)
    subject_id = Column(Integer, ForeignKey("acad_subject.id"), nullable=True)  # NULL = รายห้อง · มีค่า = แยกรายวิชา
    month = Column(Integer, nullable=False)     # 5..12, 1..3
    present = Column(Integer, nullable=True)    # วันมาเรียนของเดือนนั้น (= จำนวน "/" ใน marks)
    # ผลเช็กชื่อรายวัน: สตริง 31 ตัว ตำแหน่ง = วันที่-1
    # "." ไม่ใช่วันเรียน/ยังไม่กรอก · "/" มา · "ป" ป่วย · "ล" ลา · "ข" ขาด
    marks = Column(String, default="")


class AcadCalendar(Base):
    """ปฏิทินการศึกษาของโรงเรียน - เดือนไหนเปิดเรียนวันไหนบ้าง (ระดับโรงเรียน ไม่แยกห้อง)
    ใช้เป็นทั้งตัวหารร้อยละเวลาเรียน และคอลัมน์ของตารางเช็กชื่อรายวัน"""
    __tablename__ = "acad_calendar"

    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)      # ปีการศึกษา พ.ศ.
    month = Column(Integer, nullable=False)     # 5..12, 1..3
    days_csv = Column(String, default="")       # "3,4,5,6,7,10,11" = วันที่เปิดเรียน


class AcadHoliday(Base):
    """วันหยุดของปีการศึกษานั้น - แก้/ลบได้ทุกแถว
    kind: fixed = วันหยุดราชการที่วันที่ตายตัว (ระบบใส่ให้ได้)
          lunar = วันพระ เลื่อนทุกปีตามจันทรคติ (โรงเรียนกรอกเอง ระบบไม่เดา)
          other = วันหยุดชดเชย/วันหยุดพิเศษตามประกาศ"""
    __tablename__ = "acad_holiday"

    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)      # ปีการศึกษา พ.ศ.
    month = Column(Integer, nullable=True)      # เว้นว่างได้ = ยังไม่กรอกวันที่
    day = Column(Integer, nullable=True)
    name = Column(String, default="")
    kind = Column(String, default="other")


class AcadYearSetting(Base):
    """วันเปิด-ปิดภาคเรียนของปีการศึกษา (ใช้ตัดวันนอกเทอมออกตอนเติมปฏิทินอัตโนมัติ)"""
    __tablename__ = "acad_year_setting"

    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)
    t1_start = Column(DateTime, nullable=True)
    t1_end = Column(DateTime, nullable=True)
    t2_start = Column(DateTime, nullable=True)
    t2_end = Column(DateTime, nullable=True)


class AcadClassMonth(Base):
    """วันเปิดเรียนรายเดือนของห้อง (ตัวหารของร้อยละเวลาเรียน)"""
    __tablename__ = "acad_class_month"

    id = Column(Integer, primary_key=True)
    class_id = Column(Integer, ForeignKey("acad_class.id"), nullable=False)
    month = Column(Integer, nullable=False)
    days_open = Column(Integer, nullable=True)
    # ครูตั้งวันเปิดเรียนของเดือนนี้เอง (ต่างจากปฏิทินการศึกษาจริง ๆ)
    # ปกติ False = เดินตามปฏิทินเสมอ แก้ปฏิทินแล้วทุกห้องขยับพร้อมกัน
    days_open_manual = Column(Boolean, default=False)


class AcadActivity(Base):
    """กิจกรรมพัฒนาผู้เรียนของชั้นนั้นในปีนั้น - ตั้งค่าเองได้ (ขนานกับ AcadSubject)
    แต่ละโรงเรียนจัดกิจกรรมต่างกัน จึงไม่ฝังตายตัว"""
    __tablename__ = "acad_activity"

    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)
    level = Column(String, default="")
    code = Column(String, default="")       # ก16901
    name = Column(String, nullable=False)   # แนะแนว / ลูกเสือ-เนตรนารี / ...
    hours = Column(Integer, nullable=True)  # เวลาเรียน (ชม./ปี)
    seq = Column(Integer, default=0)


class AcadActivityResult(Base):
    """ผลประเมินกิจกรรมพัฒนาผู้เรียน รายคน x รายกิจกรรม (ผ/มผ)"""
    __tablename__ = "acad_activity_result"

    id = Column(Integer, primary_key=True)
    acad_student_id = Column(Integer, ForeignKey("acad_student.id"), nullable=False)
    activity_id = Column(Integer, ForeignKey("acad_activity.id"), nullable=False)
    result = Column(String, default="")     # "ผ" / "มผ"


class AcadTimetableConfig(Base):
    __tablename__ = 'acad_timetable_config'
    year = Column(Integer, primary_key=True)
    separated = Column(Boolean, default=False, nullable=False)


class AcadPeriod(Base):
    """โครงคาบเรียนของโรงเรียน (ตั้งเองได้) - ใช้เป็นคอลัมน์/แถวของตารางเรียน
    is_break=True = คาบพัก (พักเที่ยง/พักเบรก) ไม่ใส่วิชา"""
    __tablename__ = "acad_period"
    school_section = Column(String, default='primary', nullable=False)

    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)
    seq = Column(Integer, default=0)              # ลำดับคาบในวัน
    name = Column(String, default="")             # "คาบ 1" / "พักเที่ยง"
    time_label = Column(String, default="")       # "08:30-09:20"
    is_break = Column(Boolean, default=False)


class AcadTimetable(Base):
    """ตารางเรียนรายห้อง 1 ช่อง = (ห้อง x วัน x คาบ) -> วิชา หรือ ข้อความอิสระ
    day: 1=จันทร์ ... 7=อาทิตย์ · ครูดึงจาก AcadTeaching(ห้อง,วิชา) · note = กิจกรรม/โฮมรูม"""
    __tablename__ = "acad_timetable"

    id = Column(Integer, primary_key=True)
    class_id = Column(Integer, ForeignKey("acad_class.id"), nullable=False)
    day = Column(Integer, nullable=False)
    period_id = Column(Integer, ForeignKey("acad_period.id"), nullable=False)
    subject_id = Column(Integer, ForeignKey("acad_subject.id"), nullable=True)
    note = Column(String, default="")             # ใช้เมื่อไม่ใช่รายวิชา (เช่น ลูกเสือ/โฮมรูม)
    locked = Column(Boolean, default=False)       # ล็อกคาบ: จัดอัตโนมัติจะไม่ย้าย/ล้างช่องนี้
    blocked = Column(Boolean, default=False)      # เว้นว่าง: ช่องนี้ไม่ลงวิชา จัดอัตโนมัติข้าม และไม่ถูกล้าง

    klass = relationship("AcadClass")
    subject = relationship("AcadSubject")


class AcadTimetablePlan(Base):
    """จำนวนคาบ/สัปดาห์ และคาบคู่ ที่ตั้งไว้ต่อ (ห้อง, วิชา) ใช้คำนวณความคืบหน้าและจัดอัตโนมัติ"""
    __tablename__ = "acad_timetable_plan"

    id = Column(Integer, primary_key=True)
    class_id = Column(Integer, ForeignKey("acad_class.id"), nullable=False, index=True)
    subject_id = Column(Integer, ForeignKey("acad_subject.id"), nullable=False)
    periods = Column(Integer, default=0)
    doubles = Column(Integer, default=0)          # จำนวนชุดคาบคู่ (1 ชุด = 2 คาบติดกัน)


class AcadTimetableUndo(Base):
    """ตารางของห้องก่อนกดจัดอัตโนมัติครั้งล่าสุด (JSON) ไว้กดย้อนกลับ เก็บห้องละ 1 ชุด"""
    __tablename__ = "acad_timetable_undo"

    class_id = Column(Integer, ForeignKey("acad_class.id"), primary_key=True)
    data = Column(Text, default="[]")
    created_at = Column(DateTime, default=datetime.utcnow)


class SubstituteAssignment(Base):
    """จัดคาบสอนแทน: ครูลา/ไปราชการ 1 คาบ -> มอบครูที่ว่างสอนแทน
    1 แถว = (ครูที่ลา × วันที่ × คาบ × ห้อง) -> ครูสอนแทน"""
    __tablename__ = "substitute_assignment"

    id = Column(Integer, primary_key=True)
    year = Column(Integer, default=0)                 # ปีการศึกษา
    absent_person_id = Column(Integer, ForeignKey("person.id"), nullable=False)  # ครูที่ไม่อยู่
    date = Column(Date, nullable=True)                # วันที่สอนแทน
    day = Column(Integer, default=0)                  # 1=จันทร์..7
    period_id = Column(Integer, ForeignKey("acad_period.id"), nullable=True)
    class_id = Column(Integer, ForeignKey("acad_class.id"), nullable=True)
    subject_id = Column(Integer, ForeignKey("acad_subject.id"), nullable=True)
    substitute_person_id = Column(Integer, ForeignKey("person.id"), nullable=True)  # ครูสอนแทน
    source = Column(String, default="manual")         # leave / travel / manual
    source_id = Column(Integer, nullable=True)        # id ของ LeaveRequest/TravelRequest
    created_at = Column(DateTime, default=datetime.now)


class LessonPlan(Base):
    """ครูส่งแผนการสอน (ลิงก์ + หมายเหตุ) ให้หัวหน้าฝ่ายวิชาการตรวจ"""
    __tablename__ = "lesson_plan"

    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=False)  # ครูผู้ส่ง
    year = Column(Integer, default=0)
    term = Column(Integer, default=0)
    title = Column(String, default="")          # ชื่อ/วิชา/ชั้น ของแผน
    link = Column(Text, default="")             # (เดิม) ลิงก์ Google Drive - เลิกใช้ เปลี่ยนเป็นอัปโหลดไฟล์
    file_blob = Column(LargeBinary, nullable=True)   # ไฟล์แผนที่ครูอัปโหลด (PDF/Word)
    file_name = Column(String, default="")           # ชื่อไฟล์แผน
    units = Column(Text, default="")            # รายการหน่วยการเรียนรู้ บรรทัดละหน่วย (ขึ้นในบันทึกเสนอ ผอ.)
    note = Column(Text, default="")             # หมายเหตุจากครู
    # สเตจ: pending(รอวิชาการ) / revise(ให้แก้) / director(วิชาการผ่าน รอ ผอ.) / approved(ผอ.อนุมัติ)
    status = Column(String, default="pending")
    comment = Column(Text, default="")          # ความเห็นหัวหน้าฝ่ายวิชาการ
    submitted_at = Column(DateTime, default=datetime.now)
    reviewed_at = Column(DateTime, nullable=True)    # เวลาที่วิชาการตรวจ
    academic_by = Column(Integer, nullable=True)     # person_id หัวหน้าวิชาการที่ตรวจ (ไว้แปะลายเซ็น)
    director_by = Column(Integer, nullable=True)     # person_id ผอ./รองผอ. ที่อนุมัติ
    director_at = Column(DateTime, nullable=True)
    director_comment = Column(Text, default="")      # ความเห็น ผอ.
    # แบบการแนบ: plan = แนบทีละแผน (แถว LessonUnit = 1 แผน บันทึกหลังสอนทุกแผน)
    #            unit = แนบทั้งหน่วย (แถว LessonUnit = 1 หน่วย บันทึกหลังสอนหน่วยละครั้ง)
    # ว่าง = แผนที่ส่งก่อนมีสองแบบ ถือเป็นแบบทั้งหน่วย
    mode = Column(String, default="plan")

    teacher = relationship("Person")
    units_rows = relationship("LessonUnit", back_populates="plan",
                              cascade="all, delete-orphan", order_by="LessonUnit.seq")


class LessonUnit(Base):
    """หน่วยการเรียนรู้ในชุดแผน: ไฟล์แผน 1 ไฟล์ + บันทึกหลังการจัดการเรียนรู้ 1 ใบ

    ครูอัปโหลดเฉพาะตัวแผน ไม่ต้องมีหน้าบันทึกหลังสอนและช่องลายเซ็นมาเอง
    ระบบออกหน้านั้นให้ท้ายแต่ละหน่วย พร้อมแปะลายเซ็นครูและ ผอ.
    """
    __tablename__ = "lesson_unit"

    id = Column(Integer, primary_key=True)
    plan_id = Column(Integer, ForeignKey("lesson_plan.id"), nullable=False)
    seq = Column(Integer, default=1)              # ลำดับหน่วย (หน่วยที่ 1, 2, ...)
    name = Column(String, default="")             # ชื่อหน่วยการเรียนรู้
    hours = Column(Float, nullable=True)          # เวลาเรียน (ชั่วโมง)
    file_blob = Column(LargeBinary, nullable=True)   # ไฟล์แผนของหน่วยนี้
    file_name = Column(String, default="")
    # ---- ผลการจัดการเรียนรู้ (ครูกรอกหลังสอนจบหน่วย) ----
    k_text = Column(Text, default="")             # ด้านความรู้ (Knowledge)
    p_text = Column(Text, default="")             # ด้านกระบวนการ (Process)
    a_text = Column(Text, default="")             # ด้านคุณลักษณะอันพึงประสงค์และเจตคติ (Attitude)
    problem = Column(Text, default="")            # ปัญหาและอุปสรรค
    suggestion = Column(Text, default="")         # ข้อเสนอแนะ / แนวทางแก้ไข
    taught_at = Column(DateTime, nullable=True)   # วันที่สอนจบหน่วย (ขึ้นใต้ลายเซ็นครู)
    # แบบทีละแผน: แถวนี้คือ 1 แผน seq = แผนที่ (นับต่อกันทั้งชุด) ส่วนหน่วยที่สังกัดเก็บที่ unit_no/unit_name
    unit_no = Column(Integer, nullable=True)
    unit_name = Column(String, default="")
    # แบบทั้งหน่วย: จำนวนแผนในไฟล์หน่วยนี้ (ไม่บังคับ) ใช้ไล่เลข "แผนที่ 1 ถึง 6"
    plan_count = Column(Integer, nullable=True)
    result_at = Column(DateTime, nullable=True)   # บันทึกผลครั้งล่าสุด (ไว้ตรวจย้อน)
    # ส่งกลับให้แก้: ผู้ตรวจติ๊กแผน/หน่วยที่ต้องแก้ '' = ไม่เกี่ยว 'need' = ต้องแก้ 'done' = ครูแก้แล้ว
    fix_flag = Column(String, default="")

    plan = relationship("LessonPlan", back_populates="units_rows")
    notes = relationship("LessonNote", back_populates="unit", cascade="all, delete-orphan",
                         order_by="LessonNote.seq")


class LessonNote(Base):
    """บันทึกหลังสอนรายแผน ของแบบแนบทั้งหน่วย (ไฟล์หน่วยเดียวมีหลายแผน)

    เจ้าของขอให้บันทึกหลังสอนมีเท่าจำนวนแผน ไม่ใช่ใบเดียวต่อหน่วย
    แถวนี้สร้างตามจำนวนแผนที่ครูกรอก (LessonUnit.plan_count) seq = แผนลำดับที่เท่าไรในหน่วย
    ชื่อช่องผลการเรียนรู้เหมือน LessonUnit เพื่อใช้ฟอร์มและเอกสารชุดเดียวกัน
    """
    __tablename__ = "lesson_note"

    id = Column(Integer, primary_key=True)
    unit_id = Column(Integer, ForeignKey("lesson_unit.id"), nullable=False)
    seq = Column(Integer, default=1)
    name = Column(String, default="")             # ชื่อแผน (ไม่บังคับ)
    k_text = Column(Text, default="")
    p_text = Column(Text, default="")
    a_text = Column(Text, default="")
    problem = Column(Text, default="")
    suggestion = Column(Text, default="")
    taught_at = Column(DateTime, nullable=True)
    result_at = Column(DateTime, nullable=True)

    unit = relationship("LessonUnit", back_populates="notes")


class Approval(Base):
    """ส่งเรื่องให้ ผอ. อนุมัติ (services/approval.py) แถวใหม่ทุกการส่ง แถวล่าสุดของเรื่อง = สถานะปัจจุบัน"""
    __tablename__ = "approval"

    id = Column(Integer, primary_key=True)
    kind = Column(String, nullable=False, index=True)   # proc_request / proc_order / proc_pay / disburse / loan
    ref_id = Column(Integer, nullable=False, index=True)
    status = Column(String, default="pending")          # pending / approved / returned / cancelled
    with_sign = Column(Boolean, default=False)          # อนุมัติและแปะลายเซ็น (False = อนุมัติ ผอ. เซ็นมือเอง)
    title = Column(String, default="")
    amount = Column(Float, default=0.0)
    fingerprint = Column(String, default="")            # ลายนิ้วมือของเรื่องตอนส่ง/อนุมัติ แก้ทีหลัง = ลายเซ็นหลุด
    sent_by = Column(String, default="")
    sent_uid = Column(Integer, nullable=True)  # submitting account (including owners without Person)
    result_read_at = Column(DateTime, nullable=True)
    sent_pid = Column(Integer, nullable=True)           # person_id ผู้ส่ง (แจ้งผลกลับทางกระดิ่ง)
    sent_at = Column(DateTime, default=datetime.now)
    sent_note = Column(String, default="")
    decided_by = Column(Integer, nullable=True)         # person_id ของ ผอ. ที่กด
    decided_name = Column(String, default="")
    decided_at = Column(DateTime, nullable=True)
    comment = Column(String, default="")
    sig_file = Column(String, default="")               # สำเนาลายเซ็น ณ ตอนอนุมัติ (data/signatures)
    acting = Column(Boolean, default=False)             # ผู้อนุมัติไม่ใช่ ผอ. ตามที่ตั้งไว้ = รักษาราชการแทน (ชื่อในเอกสารเปลี่ยนตาม)


class Notification(Base):
    """แจ้งเตือนรายบุคคล (กระดิ่ง) - ผลตรวจแผน/อนุมัติใบลา-ไปราชการ ฯลฯ"""
    __tablename__ = "notification"

    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=False)  # ผู้รับแจ้ง
    title = Column(String, default="")
    reason = Column(String, default="")
    level = Column(String, default="info")   # info / warn / urgent
    link = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)
    read_at = Column(DateTime, nullable=True)


class LeaveRequest(Base):
    """ครู/บุคลากรส่งใบลาในระบบ ให้หัวหน้าฝ่ายบุคคลอนุมัติ"""
    __tablename__ = "leave_request"

    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=False)  # ผู้ลา
    leave_type = Column(String, default="ลากิจ")   # ลากิจ / ลาป่วย / ลาคลอด / อื่นๆ
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    days = Column(Float, default=0)
    reason = Column(Text, default="")
    contact = Column(String, default="")           # ที่อยู่/เบอร์ติดต่อระหว่างลา
    work_group = Column(String, default="")        # กลุ่มงาน/กลุ่มสาระ (กรอกในใบลา)
    half_day = Column(String, default="")          # "" เต็มวัน / am ครึ่งวันเช้า / pm ครึ่งวันบ่าย
    # สเตจ: pending(รอบุคคล) / personnel(บุคคลผ่าน รอ ผอ.) / approved / rejected
    status = Column(String, default="pending")
    comment = Column(Text, default="")             # ความเห็น ผอ. (ผู้อนุญาต)
    personnel_by = Column(Integer, nullable=True)  # person_id หัวหน้าบุคคลที่ให้ความเห็น
    personnel_at = Column(DateTime, nullable=True)
    personnel_comment = Column(Text, default="")   # ความเห็น/ตรวจสอบของบุคคล
    director_by = Column(Integer, nullable=True)   # person_id ผอ./รองผอ. ที่อนุญาต
    record_id = Column(Integer, nullable=True)     # ผูกกับ LeaveRecord ในทะเบียนวันลา (กันลงซ้ำ)
    attachment = Column(LargeBinary, nullable=True)   # ไฟล์ใบลาที่เซ็นแล้ว (แนบ)
    attachment_name = Column(String, default="")
    submitted_at = Column(DateTime, default=datetime.now)
    decided_at = Column(DateTime, nullable=True)   # เวลาที่ ผอ. ตัดสิน

    person = relationship("Person")


class TravelRequest(Base):
    """ครู/บุคลากรขอไปราชการ/อบรมในระบบ ให้หัวหน้าฝ่ายบุคคลอนุมัติ"""
    __tablename__ = "travel_request"

    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=False)
    subject = Column(String, default="")           # เรื่อง/ภารกิจ (เช่น อบรมหลักสูตร...)
    place = Column(String, default="")             # สถานที่/จังหวัด
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    days = Column(Float, default=0)
    budget = Column(Float, default=0)              # ค่าใช้จ่ายโดยประมาณ (ตัวเลข)
    budget_words = Column(String, default="")      # งบประมาณเป็นตัวอักษร (เช่น สองพันบาทถ้วน)
    note = Column(Text, default="")
    # ---- รายละเอียดแบบไปราชการ (กรอกในระบบ -> ลงในบันทึกข้อความ) ----
    purpose_type = Column(String, default="")      # เพื่อ: ประชุม/อบรม/สัมมนา/อื่นๆ
    purpose_other = Column(String, default="")     # ระบุ (เมื่อเลือกอื่นๆ)
    doc_ref = Column(String, default="")           # ตามหนังสือที่
    doc_date = Column(Date, nullable=True)         # ลงวันที่ (ของหนังสือ)
    reimburse = Column(String, default="")         # no=ไม่ขอเบิก / yes=ขอเบิก
    cost_types = Column(String, default="")        # CSV: พาหนะ,น้ำมัน,เบี้ยเลี้ยง,ที่พัก,รถส่วนตัว,อื่นๆ
    car_plate = Column(String, default="")         # ทะเบียนรถ (เมื่อเลือกรถส่วนตัว)
    cost_other = Column(String, default="")        # อื่นๆ ระบุ
    substitute_person_id = Column(Integer, ForeignKey("person.id"), nullable=True)  # ครูที่มอบหมายสอนแทน
    doc_attachment = Column(LargeBinary, nullable=True)   # เอกสารประกอบ (หนังสือเชิญ/คำสั่ง)
    doc_attachment_name = Column(String, default="")
    cost_detail = Column(Text, default="")          # JSON รายละเอียดค่าใช้จ่ายแยกรายการ (services/travel_cost.py)
    # สเตจ: pending(รอบุคคล) / personnel(บุคคลผ่าน รอ ผอ.) / approved / rejected
    status = Column(String, default="pending")
    comment = Column(Text, default="")             # ความเห็น ผอ.
    personnel_by = Column(Integer, nullable=True)  # person_id หัวหน้าบุคคลที่ให้ความเห็น
    personnel_at = Column(DateTime, nullable=True)
    personnel_comment = Column(Text, default="")
    director_by = Column(Integer, nullable=True)   # person_id ผอ./รองผอ. ที่อนุมัติ
    record_id = Column(Integer, nullable=True)     # ผูกกับ TravelRecord (กันลงซ้ำ)
    attachment = Column(LargeBinary, nullable=True)   # ไฟล์ใบขอไปราชการที่เซ็นแล้ว (แนบ)
    attachment_name = Column(String, default="")
    submitted_at = Column(DateTime, default=datetime.now)
    decided_at = Column(DateTime, nullable=True)

    person = relationship("Person", foreign_keys=[person_id])


class ClassroomVisit(Base):
    """แบบการเยี่ยมชั้นเรียน (ผอ. เยี่ยม -> ประเมิน 10 ข้อ + ข้อเสนอแนะ) - งานนิเทศภายใน"""
    __tablename__ = "classroom_visit"

    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=True)  # ผู้รับผิดชอบชั้นเรียน
    term = Column(Integer, default=1)
    year = Column(Integer)
    subject_group = Column(String, default="")     # กลุ่มสาระการเรียนรู้/วิชา
    topic = Column(String, default="")             # เรื่องที่สอน
    grade_level = Column(String, default="")       # ระดับชั้น (เช่น ป.3)
    period = Column(String, default="")            # คาบที่
    visit_time = Column(String, default="")        # เวลา
    visit_date = Column(Date, nullable=True)
    visitor_name = Column(String, default="")      # ผู้เยี่ยมชั้นเรียน (ปริยาย = ผอ.)
    scores = Column(String, default="")            # คะแนน 10 ข้อ (1-5) คั่นจุลภาค
    suggestion = Column(Text, default="")          # ตอนที่ 3 ข้อเสนอแนะ
    created_at = Column(DateTime, default=datetime.now)

    person = relationship("Person")


class Supervision(Base):
    """แบบบันทึกการนิเทศการจัดการเรียนรู้ (25 ข้อ 4 ด้าน + บันทึก 4 หัวข้อ) - งานนิเทศภายใน"""
    __tablename__ = "supervision"

    id = Column(Integer, primary_key=True)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=True)  # ผู้รับการนิเทศ
    subject_group = Column(String, default="")     # กลุ่มสาระการเรียนรู้
    subject_taught = Column(String, default="")    # รายวิชาที่สอน
    subject_code = Column(String, default="")      # รหัสวิชา
    grade_class = Column(String, default="")       # ชั้น
    round_no = Column(Integer, default=1)          # นิเทศครั้งที่
    sup_date = Column(Date, nullable=True)         # วัน เดือน ปี ที่รับการนิเทศ
    scores = Column(String, default="")            # คะแนน 25 ข้อ (1-5) คั่นจุลภาค
    note_found = Column(Text, default="")          # สิ่งที่พบจากการสังเกต
    note_reflect = Column(Text, default="")        # การสะท้อนความคิด
    note_impress = Column(Text, default="")        # ความประทับใจ/จุดเด่น
    note_improve = Column(Text, default="")        # สิ่งที่ควรปรับปรุง
    supervisor_name = Column(String, default="")   # ผู้นิเทศ (ปริยาย = ผอ.)
    created_at = Column(DateTime, default=datetime.now)

    person = relationship("Person")


# ============================================================
# งานบริหารทั่วไป: ทัศนศึกษา (พานักเรียนไปนอกสถานศึกษา)
# ตามระเบียบกระทรวงศึกษาธิการ ว่าด้วยการพานักเรียนและนักศึกษาไปนอกสถานศึกษา พ.ศ. 2562
# ============================================================
class FieldTrip(Base):
    """การพานักเรียนไปนอกสถานศึกษา 1 ครั้ง (ผูกโครงการในแผนได้)"""
    __tablename__ = "field_trip"

    id = Column(Integer, primary_key=True)
    year = Column(Integer, nullable=False)          # ปีการศึกษา พ.ศ.
    project_id = Column(Integer, ForeignKey("project.id"), nullable=True)
    title = Column(String, default="")              # ชื่อโครงการ/กิจกรรม
    purpose = Column(String, default="")            # ไปเพื่อ ...
    place = Column(String, default="")              # ณ ...
    province = Column(String, default="")           # จังหวัด
    trip_type = Column(String, default="day")       # day=ไม่พักแรม / overnight=พักแรม / abroad=นอกราชอาณาจักร (ข้อ 5)
    depart_at = Column(DateTime, nullable=True)     # เริ่มออกเดินทาง
    return_at = Column(DateTime, nullable=True)     # กลับถึงสถานศึกษา
    route = Column(Text, default="")                # เส้นทางผ่าน
    vehicle = Column(String, default="")            # โดยพาหนะ
    lodging = Column(String, default="")            # พักค้างที่ (เฉพาะพักแรม)
    controller_id = Column(Integer, ForeignKey("person.id"), nullable=True)  # ผู้ควบคุม (ข้อ 7(3)) ถ้าอยู่ในทะเบียน
    controller_name = Column(String, default="")   # ชื่อผู้ควบคุม (พิมพ์เองได้ - ไม่จำเป็นต้องอยู่ในทะเบียน)
    controller_pos = Column(String, default="")    # ตำแหน่งผู้ควบคุม
    request_date = Column(DateTime, nullable=True)  # วันที่ยื่นขออนุญาต (ต้องก่อนเดินทาง >= 15 วัน ข้อ 9)
    request_to = Column(String, default="")         # เรียน (ผู้อนุญาตตามข้อ 8) ว่าง = ใช้ค่าตามประเภท
    # เอกสารโครงการตามข้อ 9 วรรคสอง
    principle = Column(Text, default="")            # หลักการและเหตุผล
    objectives = Column(Text, default="")           # วัตถุประสงค์ (บรรทัดละข้อ)
    targets = Column(Text, default="")              # เป้าหมาย (บรรทัดละข้อ)
    steps = Column(Text, default="")                # ขั้นตอนการดำเนินงาน (บรรทัดละข้อ)
    responsible = Column(String, default="")        # หน่วยงาน/ผู้รับผิดชอบโครงการ
    emergency_plan = Column(Text, default="")       # แผนสำรองกรณีเหตุฉุกเฉิน
    schedule = Column(Text, default="")             # กำหนดการ JSON [{day, time, act}]
    checklist = Column(Text, default="")            # JSON ข้อที่ตรวจแล้ว (ป้าย/ปฐมพยาบาล/ประกันภัย ...)
    # รายงานผลหลังกลับ (ข้อ 13)
    result = Column(String, default="")             # เรียบร้อย / ไม่เรียบร้อย
    result_detail = Column(Text, default="")        # ชี้แจง
    report_date = Column(DateTime, nullable=True)
    status = Column(String, default="draft")        # draft / requested / approved / done / reported
    order_id = Column(Integer, ForeignKey("school_order.id"), nullable=True)      # คำสั่งแต่งตั้งผู้ควบคุม
    report_id = Column(Integer, ForeignKey("project_report.id"), nullable=True)   # รายงานโครงการ
    loan_id = Column(Integer, ForeignKey("money_loan.id"), nullable=True)         # สัญญายืมเงินที่สร้างให้
    created_at = Column(DateTime, default=datetime.now)

    project = relationship("Project")
    controller = relationship("Person", foreign_keys=[controller_id])
    @property
    def ctrl_name(self) -> str:
        return (self.controller_name or "").strip() or (self.controller.name if self.controller else "")

    @property
    def ctrl_pos(self) -> str:
        return (self.controller_pos or "").strip() or ((self.controller.position or "") if self.controller else "")

    staff = relationship("FieldTripStaff", back_populates="trip", cascade="all, delete-orphan",
                         order_by="FieldTripStaff.seq")
    students = relationship("FieldTripStudent", back_populates="trip", cascade="all, delete-orphan",
                            order_by="FieldTripStudent.seq")   # seq เรียงตามชั้น (อนุบาล->ประถม->มัธยม) ตอนบันทึก
    costs = relationship("FieldTripCost", back_populates="trip", cascade="all, delete-orphan",
                         order_by="FieldTripCost.seq")


class FieldTripStaff(Base):
    """ผู้ช่วยผู้ควบคุม (ครู/บุคคลที่ได้รับมอบหมาย 1 คน ต่อนักเรียนไม่เกิน 30 คน)"""
    __tablename__ = "field_trip_staff"

    id = Column(Integer, primary_key=True)
    trip_id = Column(Integer, ForeignKey("field_trip.id"), nullable=False)
    person_id = Column(Integer, ForeignKey("person.id"), nullable=True)
    name = Column(String, default="")               # สำเนาชื่อ (กันชื่อเปลี่ยนย้อนหลัง)
    position = Column(String, default="")
    seq = Column(Integer, default=0)

    trip = relationship("FieldTrip", back_populates="staff")


class FieldTripStudent(Base):
    """นักเรียนที่ไป (สำเนาชื่อ/ชั้นจากทะเบียนกลาง) + ผลยินยอมของผู้ปกครอง (ข้อ 6)"""
    __tablename__ = "field_trip_student"

    id = Column(Integer, primary_key=True)
    trip_id = Column(Integer, ForeignKey("field_trip.id"), nullable=False)
    student_id = Column(Integer, ForeignKey("student.id"), nullable=True)
    name = Column(String, default="")
    sex = Column(String, default="")                # M/F
    level = Column(String, default="")
    room = Column(String, default="")
    seq = Column(Integer, default=0)
    consent = Column(String, default="")            # "" ยังไม่ส่งกลับ / yes อนุญาต / no ไม่อนุญาต

    trip = relationship("FieldTrip", back_populates="students")


class FieldTripCost(Base):
    """รายการค่าใช้จ่าย · basis: student=ต่อนักเรียน / person=ต่อคน (นักเรียน+ครู) / lump=เหมาจ่าย
    เป็นเงิน = อัตรา x จำนวนหัว(ตาม basis) x ครั้ง"""
    __tablename__ = "field_trip_cost"

    id = Column(Integer, primary_key=True)
    trip_id = Column(Integer, ForeignKey("field_trip.id"), nullable=False)
    seq = Column(Integer, default=0)
    item = Column(String, default="")
    basis = Column(String, default="student")
    rate = Column(Float, default=0.0)
    times = Column(Float, default=1.0)              # จำนวนมื้อ/วัน/คัน (เหมาจ่ายใช้เป็นจำนวนหน่วย)
    kind = Column(String, default="other")          # ชนิดรายการ (fieldtrip.COST_KINDS) ใช้เตือนเพดานตาม ว 2983
    pay_method = Column(String, default="procure")  # procure=จัดซื้อจัดจ้าง / allowance=เหมาจ่ายนักเรียน
                                                    # / receipt=จ่ายตามใบเสร็จ / travel=เบิกค่าเดินทางครู
    vendor_id = Column(Integer, ForeignKey("vendor.id"), nullable=True)            # ผู้ขาย (จัดซื้อจัดจ้าง)
    procurement_id = Column(Integer, ForeignKey("procurement.id"), nullable=True)  # เรื่องที่สร้างให้แล้ว

    trip = relationship("FieldTrip", back_populates="costs")
    vendor = relationship("Vendor")
    procurement = relationship("Procurement")


# ---------------- สมุดพกอนุบาล (สมุดรายงานประจำตัวนักเรียน ระดับปฐมวัย) ----------------
class KinderResult(Base):
    """ผลประเมินพัฒนาการรายข้อของเด็กปฐมวัย 1 คน ต่อ 1 ภาคเรียน

    ตัวบ่งชี้เป็นชุดข้อมูลตายตัวตามชั้น (app/services/kinder.py) จึงเก็บด้วย code
    เช่น 'phys:3' แทนที่จะทำตารางตัวบ่งชี้แยก (ตัวบ่งชี้ไม่ได้ให้โรงเรียนแก้เอง)
    value: 3 = ปฏิบัติได้ · 2 = ปฏิบัติได้บางครั้ง · 1 = ควรเสริม
    """
    __tablename__ = "kinder_result"

    id = Column(Integer, primary_key=True)
    acad_student_id = Column(Integer, ForeignKey("acad_student.id"), nullable=False)
    term = Column(Integer, nullable=False)          # ภาคเรียน 1/2
    code = Column(String, nullable=False)           # ด้าน:ลำดับ เช่น intel:17
    value = Column(Integer, nullable=True)          # 1-3 (None = ยังไม่ประเมิน)

    __table_args__ = (UniqueConstraint("acad_student_id", "term", "code",
                                       name="uq_kinder_result"),)


class KinderNote(Base):
    """ส่วนบรรยายของสมุดพกอนุบาล 1 คน (ความเห็นครู · สรุปรายด้าน · ผลงานภาคภูมิใจ)

    เก็บเป็น JSON เพราะเป็นข้อความอิสระหลายช่องที่ไม่ได้เอาไปคำนวณต่อ
      comments = {"1": {"phys": "...", ...}, "2": {...}}     ความเห็นครูรายภาคเรียน
      improve  = {"1": "...", "2": "..."}                    พฤติกรรมที่ควรส่งเสริมและพัฒนา
      summary  = {"phys": 3, ...}                            สรุปรายด้าน (ว่าง = คิดจากผลรายข้อ)
      works    = [{"date": "...", "work": "...", "award": "...", "org": "..."}]
    """
    __tablename__ = "kinder_note"

    id = Column(Integer, primary_key=True)
    acad_student_id = Column(Integer, ForeignKey("acad_student.id"), nullable=False,
                             unique=True)
    comments = Column(Text, default="{}")
    improve = Column(Text, default="{}")
    summary = Column(Text, default="{}")
    works = Column(Text, default="[]")


class StaffOfficer(Base):
    __tablename__ = "staff_officer"
    id = Column(Integer, primary_key=True)
    role = Column(String, nullable=False)
    name = Column(String, nullable=False)
    __table_args__ = (UniqueConstraint('role', 'name', name='uq_staff_officer_role_name'),)


class WithholdingCertificate(Base):
    """Certificate details linked to a memo or an existing payment; never a cash movement."""
    __tablename__ = "withholding_certificate"
    id = Column(Integer, primary_key=True)
    memo_id = Column(Integer, ForeignKey("disburse_memo.id"), nullable=True, unique=True)
    txn_id = Column(Integer, ForeignKey("finance_txn.id"), nullable=True, unique=True)
    payee = Column(String, default="")
    tax_id = Column(String, default="")
    address = Column(Text, default="")
    income_type = Column(String, default="")
    ref_no = Column(String, default="")
    base_amount = Column(Float, default=0)
    tax_amount = Column(Float, default=0)
    staff_snapshot = Column(Text, default="")


class LunchMenuSet(Base):
    """School-local reusable recipe cycle; independent of dated program menus."""
    __tablename__='lunch_menu_set'
    id=Column(Integer,primary_key=True)
    name=Column(String(120),nullable=False)
    created_at=Column(DateTime,default=datetime.now)
    items=relationship('LunchMenuSetItem',back_populates='menu_set',cascade='all, delete-orphan',order_by='LunchMenuSetItem.seq')

class LunchMenuSetItem(Base):
    __tablename__='lunch_menu_set_item'
    id=Column(Integer,primary_key=True)
    set_id=Column(Integer,ForeignKey('lunch_menu_set.id'),nullable=False,index=True)
    seq=Column(Integer,nullable=False)
    main=Column(String(500),nullable=False)
    dessert=Column(String(500),default='')
    note=Column(String(500),default='')
    groups=Column(String,default='')
    menu_set=relationship('LunchMenuSet',back_populates='items')


class LunchDisburseLink(Base):
    """One school-local finance memo for an explicitly chosen lunch payment unit."""
    __tablename__ = 'lunch_disburse_link'
    id = Column(Integer, primary_key=True)
    source_key = Column(String(50), nullable=False, unique=True)
    round_id = Column(Integer, ForeignKey('lunch_hire_round.id'), nullable=False, index=True)
    installment_id = Column(Integer, ForeignKey('lunch_installment.id'), nullable=True)
    memo_id = Column(Integer, ForeignKey('disburse_memo.id'), nullable=False, unique=True)
    fingerprint = Column(String(64), nullable=False)
    payment_date = Column(DateTime, nullable=True)


# Activity records are tenant-local and separate from school-day configuration.
class BudgetRequest(Base):
    """คำขอใช้งบประมาณ (เอกสารต้นเรื่อง 1 ใบ หลายรายการ หลายวิธีเบิก)

    ช่วงที่ 1 (2026-11-16): สร้าง/แก้ไข ออกบันทึก Word การ์ดหน้าหลักครูผู้รับผิดชอบ
    ช่วงที่ 2 จะสร้างเรื่องจัดซื้อ/สัญญายืม/บันทึกขอเบิก จากแต่ละกลุ่มวิธีเบิก (ช่องลิงก์ในรายการเตรียมไว้แล้ว)
    """
    __tablename__ = "budget_request"

    id = Column(Integer, primary_key=True)
    fiscal_year = Column(Integer, nullable=False)
    request_no = Column(String, default="")          # เลขบันทึก รันจากทะเบียนเลขบันทึก
    date = Column(DateTime, nullable=True)           # วันที่บันทึก
    project_id = Column(Integer, ForeignKey("project.id"), nullable=True)
    activity_id = Column(Integer, nullable=True)
    owner = Column(String, default="")               # ผู้รับผิดชอบ (ชื่อที่พิมพ์ในบันทึก)
    owner_person_id = Column(Integer, ForeignKey("person.id"), nullable=True)  # ครูที่เห็นการ์ดในหน้าหลัก
    department = Column(String, default="")
    activity_date = Column(DateTime, nullable=True)  # วันที่จัดกิจกรรม
    purpose = Column(Text, default="")
    inspectors = Column(Text, default="")            # กรรมการตรวจรับ บรรทัดละ 1 คน
    status = Column(String, default="ร่าง")          # ร่าง / ส่งแล้ว / อนุมัติแล้ว / ปิดแล้ว
    travel_request_id = Column(Integer, nullable=True)  # ช่วงที่ 4: คำขอไปราชการที่เป็นต้นเรื่อง
    created_at = Column(DateTime, default=datetime.now)

    project = relationship("Project")
    lines = relationship("BudgetRequestLine", back_populates="request", cascade="all, delete-orphan",
                         order_by="BudgetRequestLine.seq")


class BudgetRequestLine(Base):
    __tablename__ = "budget_request_line"

    id = Column(Integer, primary_key=True)
    request_id = Column(Integer, ForeignKey("budget_request.id"), nullable=False)
    seq = Column(Integer, default=0)
    cost_type = Column(String, default="ค่าวัสดุ")   # ค่าวัสดุ/ค่าใช้สอย/ค่าตอบแทน/ค่าสาธารณูปโภค/ค่าครุภัณฑ์
    name = Column(String, default="")
    qty = Column(Float, default=0.0)
    unit = Column(String, default="")
    price = Column(Float, default=0.0)
    method = Column(String, default="จัดซื้อ")      # จัดซื้อ / จัดจ้าง / ยืมเงิน / เบิกจ่ายตรง
    # ช่วงที่ 2: เอกสารปลายทางของรายการนี้
    procurement_id = Column(Integer, nullable=True)
    loan_id = Column(Integer, nullable=True)
    disburse_id = Column(Integer, nullable=True)

    request = relationship("BudgetRequest", back_populates="lines")

    @property
    def amount(self):
        return round(float(self.qty or 0) * float(self.price or 0), 2)


from app.school_event_models import SchoolEvent  # noqa: E402,F401


class LunchRecipe(Base):
    """สูตรอาหารของโรงเรียน ปริมาณวัตถุดิบต่อนักเรียน 10 คน แยกระดับชั้น (ใช้คำนวณวัตถุดิบรายวัน)"""
    __tablename__ = 'lunch_recipe'
    id = Column(Integer, primary_key=True)
    name = Column(String(200), nullable=False)
    created_at = Column(DateTime, default=datetime.now)
    items = relationship('LunchRecipeItem', back_populates='recipe', cascade='all, delete-orphan',
                         order_by='LunchRecipeItem.seq')


class LunchRecipeItem(Base):
    __tablename__ = 'lunch_recipe_item'
    id = Column(Integer, primary_key=True)
    recipe_id = Column(Integer, ForeignKey('lunch_recipe.id'), nullable=False, index=True)
    seq = Column(Integer, default=0)
    name = Column(String(200), nullable=False)
    unit = Column(String(40), default='')
    q_k = Column(Float, default=0.0)        # อนุบาล ต่อ 10 คน
    q_p = Column(Float, default=0.0)        # ประถม ต่อ 10 คน
    q_m = Column(Float, default=0.0)        # มัธยม ต่อ 10 คน
    locked = Column(Integer, default=0)     # 1 = ไม่ลดตอนปรับให้พอดีงบ
    recipe = relationship('LunchRecipe', back_populates='items')



class AcadScorePublish(Base):
    """ครูเผยแพร่คะแนน/เกรดของวิชา x ห้อง x ภาค ให้นักเรียนเห็นในบัญชีนักเรียน"""
    __tablename__ = 'acad_score_publish'
    id = Column(Integer, primary_key=True)
    class_id = Column(Integer, ForeignKey('acad_class.id'), nullable=False, index=True)
    subject_id = Column(Integer, ForeignKey('acad_subject.id'), nullable=False)
    term = Column(Integer, default=0)
    published_at = Column(DateTime, default=datetime.now)


class FormDraft(Base):
    """ร่างฟอร์มที่ผู้ใช้กด "บันทึกร่าง" (เปิดทำต่อได้จากทุกเครื่อง) ข้อมูลเป็นชื่อช่อง -> รายการค่า"""
    __tablename__ = "form_draft"

    id = Column(Integer, primary_key=True)
    uid = Column(Integer, nullable=False, index=True)      # Account.id เจ้าของร่าง
    page = Column(String, nullable=False)                  # path ของหน้าฟอร์ม (รวม query)
    action = Column(String, default="")                    # path ที่ฟอร์มส่งไป
    title = Column(String, default="")
    data = Column(Text, default="{}")
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now)


class TourProgress(Base):
    """ทัวร์สอนใช้งาน: ผู้ใช้แต่ละคนทำทัวร์ไหนถึงขั้นไหน/ทำครบแล้วหรือยัง (static/tour.js)"""
    __tablename__ = "tour_progress"

    id = Column(Integer, primary_key=True)
    uid = Column(Integer, nullable=False, index=True)
    tour = Column(String, nullable=False)
    step = Column(Integer, default=0)
    done = Column(Boolean, default=False)
    updated_at = Column(DateTime, default=datetime.now)


class AssetImportBatch(Base):
    """One confirmation per uploaded asset import, including rows without asset codes."""
    __tablename__ = "asset_import_batch"
    key = Column(String(80), primary_key=True)
    count = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.now)
