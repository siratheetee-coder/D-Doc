# -*- coding: utf-8 -*-
"""
accounts.py
-----------
ฐานข้อมูลกลาง (data/accounts.db) สำหรับระบบคลาวด์หลายโรงเรียน (SaaS):
- Tenant  : โรงเรียนผู้ใช้บริการ (เปิด/ปิด, วันหมดอายุ)
- Account : ผู้ใช้ล็อกอิน (ผูกกับโรงเรียน) + ผู้ดูแลระบบ (superadmin = ผู้ขาย)

รหัสผ่านเก็บเป็น hash (pbkdf2_hmac, stdlib) ไม่เก็บ plaintext
"""
import os
import hashlib
import secrets
import shutil
from datetime import datetime, date, timedelta

from sqlalchemy import (
    create_engine, event, Column, Integer, String, Boolean, DateTime, Date, ForeignKey,
    Float, LargeBinary, Text, UniqueConstraint
)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship

from app.database import get_data_dir
from app.modules import ALL_MODULES_CSV, MODULE_KEYS, modules_csv, modules_from_label, parse_modules

AccBase = declarative_base()
_engine = None
_Session = None


class SignupThrottle(AccBase):
    __tablename__ = "signup_throttle"
    key = Column(String, primary_key=True)
    started = Column(Integer, nullable=False)
    count = Column(Integer, nullable=False, default=0)


class Tenant(AccBase):
    """โรงเรียนผู้ใช้บริการ (1 โรงเรียน = 1 ฐานข้อมูลแยก ที่ data/schools/<id>/)"""
    __tablename__ = "tenant"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    slug = Column(String, unique=True)
    teacher_code = Column(String, nullable=True)   # รหัสต่อท้ายไอดีครู (owner ตั้งเอง) เช่น 104 -> teacher1.104 · unique ทั้งระบบ
    active = Column(Boolean, default=True)         # ระงับการใช้งานได้
    expiry_date = Column(Date, nullable=True)      # วันหมดอายุ (None = ไม่จำกัด)
    trial_expiry_date = Column(Date, nullable=True)  # วันสิ้นสุดทดลองเดิม ไม่เปลี่ยนเมื่อซื้อ/ต่ออายุ
    max_users = Column(Integer, default=4)         # จำนวนผู้ใช้สูงสุดต่อโรงเรียน
    plan = Column(String, default="member")        # trial = ทดลองใช้, member = สมาชิก(จ่ายแล้ว)
    docs_used = Column(Integer, default=0)         # จำนวนเอกสารที่ออกไปแล้ว (ใช้กับโควตาทดลอง)
    docs_limit = Column(Integer, default=0)        # โควตาเอกสารทดลองใช้ (0 = ไม่จำกัด/ซื้อครบแล้ว)
    # งานที่ "ซื้อแล้ว" (CSV) - ไม่ใช่ "งานที่เข้าได้" · ว่าง = ยังไม่ซื้อ ใช้สิทธิ์ทดลองอยู่
    # สิทธิ์เข้าใช้จริง = ซื้อแล้ว OR โควตาทดลองยังเหลือ (ดู can_use_module)
    modules = Column(String, default="")
    created_at = Column(DateTime, default=datetime.now)
    # ---- นโยบายลบข้อมูลเมื่อไม่มีการใช้งาน (ดู app/services/retention.py) ----
    policy_accepted_at = Column(DateTime, nullable=True)   # ยอมรับนโยบายความเป็นส่วนตัวเมื่อไหร่
    policy_version = Column(String, default="")            # ฉบับที่ยอมรับ (วันที่ปรับปรุงนโยบาย)
    policy_accept_ip = Column(String, default="")          # ยอมรับจากไอพีไหน
    last_active_at = Column(DateTime, nullable=True)   # ล็อกอินล่าสุดของคนใดคนหนึ่งในโรงเรียน
    inactive_stage = Column(Integer, default=0)        # เตือนไปแล้วกี่ครั้ง (0-3) · ใช้งานอีกครั้ง = รีเซ็ต
    inactive_notified_at = Column(DateTime, nullable=True)  # เตือนครั้งล่าสุดเมื่อไหร่
    trial_notice_stage = Column(Integer, default=0)    # อีเมลเตือนทดลองใช้ที่ส่งแล้ว 0-3 (ดู services/trial_notice.py)
    nurture_stage = Column(Integer, default=0)         # อีเมลแนะนำช่วงทดลอง 0-3 · 99 = ขอไม่รับ (ดู services/trial_nurture.py)
    member_notice_stage = Column(Integer, default=0)   # อีเมลเตือนต่ออายุที่ส่งแล้ว 0-4 (ดู services/member_notice.py)
    # ---- ช่องทางที่ลูกค้ารู้จักเรา (หน้าสรุปการตลาดในคอนโซล) ----
    signup_source = Column(String, default="")      # ปุ่มที่กดตอนสมัคร "รู้จักเราจากไหน"
    signup_ref = Column(String, default="")         # ลิงก์ที่มา (?ref= ในลิงก์ที่แชร์)
    from_sandbox = Column(Boolean, default=False)   # เคยลองระบบตัวอย่างก่อนสมัคร
    ai_help = Column(Boolean, default=False)        # เปิดบริการเสริม "ถาม AI" (ผู้ขายเปิดให้ในคอนโซล)
    research_pilot = Column(Boolean, default=False) # โรงเรียนนำร่องโครงการวิจัย TDRI เก็บสรุปการใช้งาน 400 วัน

    accounts = relationship("Account", back_populates="tenant",
                            cascade="all, delete-orphan")
    support_messages = relationship('SupportMessage', cascade='all, delete-orphan')
    support_reads = relationship('SupportRead', cascade='all, delete-orphan')


class Account(AccBase):
    """ผู้ใช้ล็อกอิน - role=user ผูกกับโรงเรียน, role=superadmin คือผู้ขาย (ไม่มี tenant)"""
    __tablename__ = "account"
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey("tenant.id"), nullable=True)
    username = Column(String, unique=True, nullable=False)
    password_hash = Column(String, nullable=False)
    display_name = Column(String, default="")
    role = Column(String, default="user")          # user / superadmin
    active = Column(Boolean, default=True)
    is_owner = Column(Boolean, default=False)       # ไอดีหลักของโรงเรียน: เห็นทุกงาน + จัดการผู้ใช้ได้
    is_director = Column(Boolean, default=False)    # ผอ./รองผอ.: อนุมัติแผนการสอน/ลา/ไปราชการ (ลงนามขั้นสุดท้าย)
    modules = Column(String, default="")            # งานที่ไอดีย่อยเข้าได้ (CSV) · owner ไม่ใช้ (เห็นทุกงาน)
    person_id = Column(Integer, nullable=True)      # บัญชีครู: ผูกกับ Person.id ใน DB โรงเรียน -> สิทธิ์เฉพาะวิชา/ห้องตัวเอง
    student_id = Column(Integer, nullable=True)     # บัญชีนักเรียน: ผูก Student.id (ทะเบียนกลาง) -> เห็นเฉพาะข้อมูลตัวเอง
    welcomed = Column(Boolean, default=False)       # เห็นการ์ดต้อนรับ/แนะนำจัดการผู้ใช้ตอนล็อกอินครั้งแรกแล้ว
    seen_modules = Column(String, default="")       # งานที่ไอดีหลักรับรู้แล้ว (เทียบกับที่ซื้อ -> แจ้งเตือนงานที่ซื้อเพิ่ม)
    must_change_password = Column(Boolean, default=False)   # บังคับเปลี่ยนรหัสครั้งแรก
    verified = Column(Boolean, default=True)        # ยืนยันอีเมลแล้วหรือยัง (สมัครใหม่ = False ถ้าเปิด SMTP)
    avatar = Column(LargeBinary, nullable=True)     # รูปโปรไฟล์ (JPEG ย่อ 256px) - ว่าง = ใช้อักษรย่อแทน
    last_seen_at = Column(DateTime, nullable=True)  # ใช้งานล่าสุด (ดูว่าใครออนไลน์ก่อนรีสตาร์ท)
    last_path = Column(String, default="")          # หน้าล่าสุดที่เปิด (บอกว่ากำลังทำงานอะไร)
    # ---- ยืนยันตัวตน 2 ชั้น (TOTP) · สมัครใจ ไม่บังคับ ----
    totp_secret = Column(String, default="")        # คีย์ลับ (มีตั้งแต่ตอนเริ่มตั้งค่า แต่ยังไม่เปิดใช้)
    totp_enabled = Column(Boolean, default=False)   # เปิดใช้จริงแล้ว (ยืนยันรหัสจากแอปสำเร็จ)
    totp_last_step = Column(Integer, default=0)     # step ล่าสุดที่ใช้ - กันใช้รหัสเดิมซ้ำ
    totp_recovery = Column(String, default="")      # รหัสสำรอง (เก็บเป็น sha256 ไม่ใช่ตัวรหัส)
    verify_token = Column(String, default="")       # โทเคนยืนยันอีเมล (ล้างเมื่อยืนยันแล้ว)
    reset_token = Column(String, default="")        # โทเคนรีเซ็ตรหัสผ่าน (ล้างเมื่อใช้แล้ว)
    reset_expires = Column(DateTime, nullable=True)  # วันหมดอายุของลิงก์รีเซ็ต
    created_at = Column(DateTime, default=datetime.now)

    tenant = relationship("Tenant", back_populates="accounts")
    support_reads = relationship('SupportRead', cascade='all, delete-orphan')


class SupportMessage(AccBase):
    __tablename__ = 'support_message'
    __table_args__ = (UniqueConstraint('sender_id', 'nonce'),)
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey('tenant.id'), nullable=False, index=True)
    sender_id = Column(Integer, nullable=False)
    sender_name = Column(String, nullable=False)
    staff = Column(Boolean, nullable=False, default=False)
    body = Column(Text, nullable=False)
    nonce = Column(String(80), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class SupportRead(AccBase):
    __tablename__ = 'support_read'
    account_id = Column(Integer, ForeignKey('account.id'), primary_key=True)
    tenant_id = Column(Integer, ForeignKey('tenant.id'), primary_key=True)
    last_id = Column(Integer, nullable=False, default=0)


class AiQuestion(AccBase):
    """คำถามที่ถาม AI (นับโควตารายวัน + ให้ผู้ขายดูว่าถามอะไร/ค่าใช้จ่ายเท่าไหร่)"""
    __tablename__ = 'ai_question'
    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, ForeignKey('tenant.id'), nullable=False, index=True)
    account_id = Column(Integer, nullable=False)
    path = Column(String, default='')               # หน้าที่ผู้ใช้อยู่ตอนถาม
    question = Column(Text, nullable=False)
    answer = Column(Text, default='')
    cost_thb = Column(Float, default=0)
    created_at = Column(DateTime, default=datetime.now, nullable=False, index=True)


class Lead(AccBase):
    """คำขอจากหน้าเว็บสาธารณะ (landing): quote=ขอใบเสนอราคา, order=สั่งซื้อ/แจ้งชำระเงิน
    เก็บในฐานข้อมูลกลาง (ยังไม่ผูกโรงเรียน) - ผู้ขายดูได้ในคอนโซลผู้ดูแลระบบ"""
    __tablename__ = "lead"
    id = Column(Integer, primary_key=True)
    kind = Column(String, default="quote")        # quote / order
    school_name = Column(String, default="")
    address = Column(Text, default="")
    tax_id = Column(String, default="")
    contact_name = Column(String, default="")
    email = Column(String, default="")
    phone = Column(String, default="")
    packages = Column(String, default="")         # งานที่เลือก (ข้อความ - ใช้แสดงผล/ใบเสนอราคา)
    modules = Column(String, default="")          # งานที่เลือก (CSV - ค่าที่ระบบใช้จริงตอนอนุมัติ)
    amount = Column(Float, default=0.0)
    years = Column(Integer, default=1)            # แพ็กเกจกี่ปี (1/3/5) - อนุมัติแล้วต่ออายุ 365 x ปี
    slip_file = Column(String, default="")        # ชื่อไฟล์สลิป (เฉพาะ order)
    note = Column(Text, default="")
    status = Column(String, default="ใหม่")        # ใหม่ / ตอบแล้ว / ปิด / อนุมัติแล้ว / ทดลองใช้
    tenant_id = Column(Integer, nullable=True)     # โรงเรียนที่สร้างจากคำขอนี้ (หลังอนุมัติ)
    login_user = Column(String, default="")        # ชื่อผู้ใช้ที่สร้างให้ลูกค้า
    wht_file = Column(String, default="")          # 50 ทวิ ที่โรงเรียนแนบส่งให้ผู้ขาย (ยอดตั้งแต่ 10,000)
    wht_at = Column(DateTime, nullable=True)       # แนบเมื่อไหร่
    created_at = Column(DateTime, default=datetime.now)


class SaleDoc(AccBase):
    """เลขที่เอกสารขาย: quotation=ใบเสนอราคา (QT), receipt=ใบเสร็จ (RC) - 1 lead/kind มีเลขเดียว (กันออกซ้ำ)"""
    __tablename__ = "sale_doc"
    id = Column(Integer, primary_key=True)
    lead_id = Column(Integer, nullable=True)
    kind = Column(String)                          # quotation / receipt
    year = Column(Integer)                         # พ.ศ.
    seq = Column(Integer)
    doc_no = Column(String)
    created_at = Column(DateTime, default=datetime.now)


class LoginFail(AccBase):
    """นับล็อกอินผิดต่อ IP - เก็บใน DB เพื่อให้ใช้ร่วมกันได้ทุก worker
    (ถ้าเก็บในหน่วยความจำ พอรันหลายโปรเซส ผู้โจมตีจะได้โควตาคูณจำนวน worker)"""
    __tablename__ = "login_fail"
    ip = Column(String, primary_key=True)
    count = Column(Integer, default=0)
    first_at = Column(Float, default=0.0)          # epoch seconds ของครั้งแรกในหน้าต่างเวลานี้


class AuditLog(AccBase):
    """บันทึกเหตุการณ์สำคัญ - ตอบให้ได้ว่า "ใคร ทำอะไร เมื่อไหร่ จากที่ไหน"

    เก็บใน accounts.db (ไม่ใช่ DB โรงเรียน) เพื่อให้
    - ครอบคลุมเหตุการณ์ที่ยังไม่รู้ว่าโรงเรียนไหน (ล็อกอินผิด) และเหตุการณ์ของผู้ดูแลระบบ
    - ไม่ถูกเขียนทับตอนโรงเรียนกู้คืนฐานข้อมูลตัวเอง (หลักฐานต้องไม่หายไปพร้อมข้อมูล)

    ตั้งใจบันทึกเฉพาะ "เหตุการณ์สำคัญ" ไม่ใช่ทุกการเปิดหน้า
    เพราะ log ที่มีแต่ noise = อ่านไม่ออก และตัวมันเองก็เป็นข้อมูลส่วนบุคคล
    """
    __tablename__ = "audit_log"
    id = Column(Integer, primary_key=True)
    at = Column(DateTime, default=datetime.now, index=True)
    tenant_id = Column(Integer, nullable=True, index=True)   # None = เหตุการณ์ระดับระบบ
    uid = Column(Integer, nullable=True)
    username = Column(String, default="")       # เก็บชื่อไว้ด้วย เผื่อบัญชีถูกลบทีหลัง
    action = Column(String, default="", index=True)
    target = Column(String, default="")         # สิ่งที่ถูกกระทำ (ชื่อผู้ใช้/ไฟล์/โรงเรียน)
    detail = Column(String, default="")
    ip = Column(String, default="")


# ประเภทประกาศ · คุมถ้อยคำ/สี/ไอคอน ทั้งบนการ์ดและในอีเมลจากที่เดียว
# (ชื่อตารางยังเป็น maintenance_notice ตามเดิม เพื่อไม่ต้องย้ายข้อมูลเก่า)
NOTICE_KINDS = {
    "maint": {
        "label": "ปิดปรับปรุงระบบ",
        "sub": "ขออภัยในความไม่สะดวก",
        "icon": "ic-tool",
        "when_label": "ช่วงที่ปิดปรับปรุง",
        "items_label": "สิ่งที่จะปรับปรุง",
        "lead": "ระบบจะมีการปรับปรุงในช่วงเวลาต่อไปนี้ ช่วงดังกล่าวอาจเข้าใช้งานไม่ได้ชั่วคราว",
        "css": "maint",
        "grad": "linear-gradient(120deg,#b45309,#f59e0b)",
        "title_hint": "แจ้งปิดปรับปรุงระบบชั่วคราว",
        "note_hint": "ข้อมูลของท่านยังอยู่ครบ ไม่ต้องดำเนินการใด ๆ",
    },
    "update": {
        "label": "อัปเดตของใหม่",
        "sub": "มีอะไรใหม่ในระบบ",
        "icon": "ic-star",
        "when_label": "เริ่มใช้งานได้",
        "items_label": "สิ่งที่เพิ่มและปรับปรุง",
        "lead": "ระบบเพิ่มความสามารถใหม่ให้แล้ว เข้าใช้งานได้ตามปกติ",
        "css": "news",
        "grad": "linear-gradient(120deg,#1d4ed8,#3b82f6)",
        "title_hint": "อัปเดตใหม่ในระบบ",
        "note_hint": "เข้าใช้งานได้ตามปกติ ไม่ต้องตั้งค่าอะไรเพิ่ม",
    },
    "info": {
        "label": "ประกาศทั่วไป",
        "sub": "ประกาศจากทีมงาน",
        "icon": "ic-bell",
        "when_label": "แจ้งเมื่อ",
        "items_label": "รายละเอียด",
        "lead": "มีเรื่องแจ้งให้ทราบดังนี้",
        "css": "info",
        "grad": "linear-gradient(120deg,#047857,#10b981)",
        "title_hint": "ประกาศจากทีมงาน Easy Ekkasan",
        "note_hint": "",
    },
}
NOTICE_KINDS["promo"] = {
    "label": "สิทธิพิเศษ / บริการ", "sub": "สิทธิพิเศษสำหรับโรงเรียน",
    "icon": "ic-star", "when_label": "เริ่มรับสิทธิ์", "items_label": "รายละเอียด",
    "lead": "บริการและสิทธิพิเศษสำหรับโรงเรียนที่ใช้ Easy Ekkasan",
    "css": "news", "grad": "linear-gradient(120deg,#2563eb,#1d4ed8)",
    "title_hint": "สิทธิพิเศษสำหรับโรงเรียน", "note_hint": "",
}
# อวยพร: when_label ว่าง = ไม่มีกล่องวันเวลา ทั้งบนการ์ดและในอีเมล
NOTICE_KINDS["greet"] = {
    "label": "อวยพร / ทักทาย", "sub": "จากทีมงาน Easy Ekkasan",
    "icon": "ic-star", "when_label": "", "items_label": "ข้อความ", "lead": "",
    "css": "info", "grad": "linear-gradient(120deg,#7c3aed,#db2777)",
    "title_hint": "สวัสดีจากทีมงาน Easy Ekkasan", "note_hint": "",
}
DEFAULT_KIND = "maint"


def notice_kind(code: str) -> dict:
    """ข้อมูลประเภทประกาศ · ไม่รู้จัก = ถือเป็นปิดปรับปรุงเหมือนประกาศเก่าก่อนมีประเภท"""
    return NOTICE_KINDS.get((code or "").strip() or DEFAULT_KIND, NOTICE_KINDS[DEFAULT_KIND])


def notice_when(notice) -> str:
    """ข้อความวันเวลาของประกาศ · เขียนที่เดียว การ์ดกับอีเมลจะได้พูดตรงกัน

    ปิดปรับปรุง = บอกช่วงเวลาด้วย (ข้ามวันก็บอกวันจบให้) · ประเภทอื่น = บอกแค่วัน
    """
    from app.thai_utils import thai_date
    st, en = notice.start_at, notice.end_at
    if notice_kind(getattr(notice, "kind", ""))["css"] != "maint":
        return thai_date(st)
    if en.date() != st.date():
        return f"{thai_date(st)} เวลา {st:%H:%M} น. ถึง {thai_date(en)} เวลา {en:%H:%M} น."
    return f"{thai_date(st)} เวลา {st:%H:%M} - {en:%H:%M} น."


class MaintenanceNotice(AccBase):
    """ประกาศถึงผู้ใช้ทุกโรงเรียน - โชว์เป็นการ์ดบนเว็บ + ส่งอีเมลแจ้งไอดีหลัก

    ใช้ได้ทั้งแจ้งปิดปรับปรุง แจ้งของใหม่ และประกาศทั่วไป (ดู NOTICE_KINDS)
    เก็บที่ accounts.db เพราะเป็นประกาศระดับระบบ ไม่ใช่ของโรงเรียนใดโรงเรียนหนึ่ง
    การ์ดจะขึ้นเองตั้งแต่ตอนประกาศจนถึง end_at แล้วหายไปเอง (ไม่ต้องตามปิด)
    """
    __tablename__ = "maintenance_notice"

    id = Column(Integer, primary_key=True)
    kind = Column(String, default=DEFAULT_KIND)     # maint / update / info
    title = Column(String, default="แจ้งปิดปรับปรุงระบบชั่วคราว")
    start_at = Column(DateTime, nullable=False)     # เริ่มปิดปรับปรุง
    end_at = Column(DateTime, nullable=False)       # คาดว่าเสร็จ (การ์ดหายเองหลังเวลานี้)
    items = Column(Text, default="")                # สิ่งที่จะปรับปรุง บรรทัดละข้อ
    note = Column(String, default="")               # ข้อความท้ายการ์ด (เช่น ข้อมูลอยู่ครบ)
    active = Column(Boolean, default=True)
    display_mode = Column(String, default="inline")
    display_after = Column(DateTime, nullable=True)
    image_url = Column(String, default="")
    cta_label = Column(String, default="")
    cta_href = Column(String, default="")
    emailed_at = Column(DateTime, nullable=True)    # ส่งอีเมลแจ้งครบแล้วเมื่อไหร่
    email_count = Column(Integer, default=0)        # ส่งไปแล้วกี่โรงเรียน (เพิ่มระหว่างส่ง)
    email_started_at = Column(DateTime, nullable=True)   # เริ่มส่งเมื่อไหร่ (ใช้บอกว่ากำลังส่งอยู่)
    email_total = Column(Integer, default=0)        # ต้องส่งทั้งหมดกี่โรงเรียน
    created_at = Column(DateTime, default=datetime.now)

    def entries(self) -> list:
        """รายการในประกาศ [{text, href}] · ข้อใหม่ขึ้นต้นด้วย "- " บรรทัดอื่นต่อจากข้อเดิม (ขึ้นบรรทัดในข้อได้)
        บรรทัด ">> /path" = ปุ่ม "ไปดู" ของข้อนั้น (ลิงก์ในระบบเท่านั้น)
        ประกาศเก่าที่ไม่มี "- " เลย ถือว่าบรรทัดละข้อเหมือนเดิม"""
        raw = [x.strip() for x in (self.items or "").splitlines()]
        marked = any(x[:1] in ("-", "•", "*") for x in raw if x)
        out = []
        for s in raw:
            if not s:
                continue
            if s.startswith(">>"):
                href = s[2:].strip()
                if out and href.startswith("/") and not href.startswith("//") and len(href) < 300:
                    out[-1]["href"] = href
                continue
            if not marked or s[:1] in ("-", "•", "*"):
                out.append({"text": s.lstrip("-•* ").strip() if marked else s, "href": ""})
            elif out:
                out[-1]["text"] += "\n" + s
            else:
                out.append({"text": s, "href": ""})
        return [e for e in out if e["text"]]

    def lines(self) -> list:
        return [e["text"] for e in self.entries()]


class SandboxVisit(AccBase):
    """ทุกครั้งที่มีคนกด "ทดลองใช้ระบบตัวอย่าง" (ระบบตัวอย่างถูกลบใน 24 ชม. แต่ยอดนับยังอยู่)
    ไม่เก็บไอพีหรือข้อมูลส่วนบุคคล เก็บแค่เวลาและลิงก์ที่มา"""
    __tablename__ = "sandbox_visit"
    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=datetime.now, index=True)
    ref = Column(String, default="")


class UsageLifetime(AccBase):
    """ยอดสะสมตลอดอายุของแต่ละโรงเรียน: แถว UsageDay ที่เกิน 90 วันถูกรวมมาไว้ที่นี่ก่อนลบ
    (ตัวเลข "ใช้งานไปแล้ว" บนหน้า landing จึงไม่ลดลงเมื่อข้อมูลรายวันเก่าถูกลบ)"""
    __tablename__ = "usage_lifetime"
    tenant_id = Column(Integer, primary_key=True)
    hits = Column(Integer, default=0)
    writes = Column(Integer, default=0)
    docs = Column(Integer, default=0)


class UsageDay(AccBase):
    """สรุปการใช้งาน 1 บัญชี ต่อ 1 วัน (ดูรายละเอียดที่ app/usage.py)

    ไม่เก็บ URL ที่เปิดหรือข้อมูลที่กรอก เก็บแค่ยอดรวมพอให้ตอบได้ว่า
    "วันนี้ใครใช้ ใช้งานไหน แก้ข้อมูลกี่ครั้ง ออกเอกสารกี่ฉบับ"
    """
    __tablename__ = "usage_day"
    __table_args__ = (UniqueConstraint("tenant_id", "uid", "day", name="uq_usage_day"),)

    id = Column(Integer, primary_key=True)
    tenant_id = Column(Integer, nullable=False, index=True)
    uid = Column(Integer, nullable=False, index=True)
    day = Column(String, nullable=False, index=True)   # YYYY-MM-DD
    username = Column(String, default="")
    display_name = Column(String, default="")
    hits = Column(Integer, default=0)        # จำนวนครั้งที่เรียกใช้ระบบ
    writes = Column(Integer, default=0)      # ในจำนวนนั้น เป็นการบันทึก/แก้ข้อมูลกี่ครั้ง
    docs = Column(Integer, default=0)        # ออกเอกสาร (Word/Excel/PDF) กี่ฉบับ
    modules = Column(Text, default="{}")     # {"งาน": จำนวนครั้ง} เป็น JSON
    first_at = Column(DateTime, nullable=True)
    last_at = Column(DateTime, nullable=True)
    hours = Column(Text, default="{}")       # {"ชั่วโมง 0-23": จำนวนครั้ง} ดูว่าใช้ช่วงไหนของวัน
    active_sec = Column(Integer, default=0)  # วินาทีที่ใช้งานจริง (หน้าเปิดอยู่ด้านหน้า + มีการขยับ) เฉพาะโรงเรียนนำร่อง
    pages = Column(Text, default="{}")       # {"หน้า (ตัดเลขรหัสออก)": [วินาที, ครั้งที่เปิด]} เฉพาะโรงเรียนนำร่อง
    clicks = Column(Text, default="{}")      # จุดคลิกหน้าหลัก {หน้า: {g: {"x,y": n}, e: {ปุ่ม: n}, r: {...}, d: {...}}} เฉพาะนำร่อง
    events = Column(Text, default="{}")      # จุดติดขัด {ชนิด: {คีย์: จำนวน}} เฉพาะโรงเรียนนำร่อง (ดู usage.EVENT_TYPES)


# ===================== engine / session =====================
def _ensure_engine():
    from app import setup_models  # Register shared onboarding tables before create_all.
    global _engine, _Session
    if _engine is None:
        path = get_data_dir() / "accounts.db"
        _engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})

        # accounts.db ถูกอ่านทุก request (ตรวจสิทธิ์) และถูกเขียนบ่อย (ล็อกอิน/หักโควตาเอกสาร)
        # WAL = คนอ่านไม่ถูกบล็อกตอนมีคนเขียน · busy_timeout = รอแทนที่จะ error ทันที
        # จำเป็นมากถ้ารันหลาย worker (หลายโปรเซสใช้ไฟล์เดียวกัน)
        @event.listens_for(_engine, "connect")
        def _acc_pragma(dbapi_con, _):
            cur = dbapi_con.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA busy_timeout=5000")
            cur.close()

        AccBase.metadata.create_all(bind=_engine)
        # เพิ่มคอลัมน์ใหม่บน accounts.db เก่า (ปลอดภัย: ข้ามถ้ามีแล้ว)
        for sql in ("ALTER TABLE account ADD COLUMN must_change_password BOOLEAN DEFAULT 0",
                    "ALTER TABLE lead ADD COLUMN tenant_id INTEGER",
                    "ALTER TABLE lead ADD COLUMN login_user VARCHAR DEFAULT ''",
                    "ALTER TABLE tenant ADD COLUMN plan VARCHAR DEFAULT 'member'",
                    "ALTER TABLE tenant ADD COLUMN docs_used INTEGER DEFAULT 0",
                    "ALTER TABLE tenant ADD COLUMN docs_limit INTEGER DEFAULT 0",
                    "ALTER TABLE tenant ADD COLUMN trial_expiry_date DATE",
                    "UPDATE tenant SET trial_expiry_date=COALESCE(expiry_date, DATE(created_at, '+30 days')) "
                    "WHERE plan='trial' AND trial_expiry_date IS NULL",
                    "UPDATE tenant SET trial_expiry_date=DATE(created_at, '+30 days') "
                    "WHERE plan='member' AND trial_expiry_date IS NULL AND EXISTS "
                    "(SELECT 1 FROM lead WHERE lead.tenant_id=tenant.id AND lead.kind='trial' "
                    "AND lead.created_at >= tenant.created_at)",
                    "ALTER TABLE account ADD COLUMN verified BOOLEAN DEFAULT 1",
                    "ALTER TABLE account ADD COLUMN verify_token VARCHAR DEFAULT ''",
                    "ALTER TABLE account ADD COLUMN reset_token VARCHAR DEFAULT ''",
                    "ALTER TABLE account ADD COLUMN reset_expires DATETIME",
                    "ALTER TABLE tenant ADD COLUMN modules VARCHAR DEFAULT ''",
                    "ALTER TABLE lead ADD COLUMN modules VARCHAR DEFAULT ''",
                    "ALTER TABLE lead ADD COLUMN years INTEGER DEFAULT 1",
                    "ALTER TABLE lead ADD COLUMN wht_file VARCHAR DEFAULT ''",
                    "ALTER TABLE lead ADD COLUMN wht_at DATETIME",
                    # ระบบสิทธิ์รายบัญชี: ไอดีหลัก (เห็นทุกงาน+จัดการผู้ใช้) + งานที่ไอดีย่อยเข้าได้
                    "ALTER TABLE account ADD COLUMN is_owner BOOLEAN DEFAULT 0",
                    "ALTER TABLE account ADD COLUMN modules VARCHAR DEFAULT ''",
                    "ALTER TABLE account ADD COLUMN welcomed BOOLEAN DEFAULT 0",
                    "ALTER TABLE account ADD COLUMN seen_modules VARCHAR DEFAULT ''",
                    "ALTER TABLE account ADD COLUMN person_id INTEGER",   # บัญชีครู -> ผูก Person.id
                    "ALTER TABLE account ADD COLUMN student_id INTEGER",  # บัญชีนักเรียน -> ผูก Student.id
                    "ALTER TABLE account ADD COLUMN is_director BOOLEAN DEFAULT 0",   # ผอ./รองผอ. อนุมัติเอกสาร
                    "ALTER TABLE tenant ADD COLUMN teacher_code VARCHAR",  # รหัสต่อท้ายไอดีครู (owner ตั้ง)
                    "ALTER TABLE account ADD COLUMN avatar BLOB",          # รูปโปรไฟล์
                    "ALTER TABLE account ADD COLUMN last_seen_at DATETIME",
                    "ALTER TABLE account ADD COLUMN last_path VARCHAR DEFAULT ''",
                    "ALTER TABLE account ADD COLUMN totp_secret VARCHAR DEFAULT ''",
                    "ALTER TABLE usage_day ADD COLUMN hours TEXT DEFAULT '{}'",
                    "ALTER TABLE usage_day ADD COLUMN active_sec INTEGER DEFAULT 0",
                    "ALTER TABLE usage_day ADD COLUMN pages TEXT DEFAULT '{}'",
                    "ALTER TABLE usage_day ADD COLUMN events TEXT DEFAULT '{}'",
                    "ALTER TABLE usage_day ADD COLUMN clicks TEXT DEFAULT '{}'",
                    "ALTER TABLE account ADD COLUMN totp_enabled BOOLEAN DEFAULT 0",
                    "ALTER TABLE account ADD COLUMN totp_last_step INTEGER DEFAULT 0",
                    "ALTER TABLE account ADD COLUMN totp_recovery VARCHAR DEFAULT ''",
                    "ALTER TABLE tenant ADD COLUMN policy_accepted_at DATETIME",
                    "ALTER TABLE tenant ADD COLUMN policy_version VARCHAR DEFAULT ''",
                    "ALTER TABLE tenant ADD COLUMN policy_accept_ip VARCHAR DEFAULT ''",
                    "ALTER TABLE tenant ADD COLUMN last_active_at DATETIME",
                    "ALTER TABLE tenant ADD COLUMN inactive_stage INTEGER DEFAULT 0",
                    "ALTER TABLE tenant ADD COLUMN inactive_notified_at DATETIME",
                    "ALTER TABLE tenant ADD COLUMN trial_notice_stage INTEGER DEFAULT 0",
                    "ALTER TABLE tenant ADD COLUMN member_notice_stage INTEGER DEFAULT 0",
                    "ALTER TABLE maintenance_notice ADD COLUMN kind VARCHAR DEFAULT 'maint'",
                    "ALTER TABLE maintenance_notice ADD COLUMN display_mode VARCHAR DEFAULT 'inline'",
                    "ALTER TABLE maintenance_notice ADD COLUMN display_after DATETIME",
                    "ALTER TABLE maintenance_notice ADD COLUMN image_url VARCHAR DEFAULT ''",
                    "ALTER TABLE maintenance_notice ADD COLUMN cta_label VARCHAR DEFAULT ''",
                    "ALTER TABLE maintenance_notice ADD COLUMN cta_href VARCHAR DEFAULT ''",
                    "ALTER TABLE maintenance_notice ADD COLUMN email_started_at DATETIME",
                    "ALTER TABLE maintenance_notice ADD COLUMN email_total INTEGER DEFAULT 0",
                    "ALTER TABLE tenant ADD COLUMN nurture_stage INTEGER DEFAULT 0",
                    "ALTER TABLE tenant ADD COLUMN signup_source VARCHAR DEFAULT ''",
                    "ALTER TABLE tenant ADD COLUMN signup_ref VARCHAR DEFAULT ''",
                    "ALTER TABLE tenant ADD COLUMN from_sandbox BOOLEAN DEFAULT 0",
                    "ALTER TABLE tenant ADD COLUMN ai_help BOOLEAN DEFAULT 0",
                    "ALTER TABLE tenant ADD COLUMN research_pilot BOOLEAN DEFAULT 0",
                    # โรงเรียนเดิมยังไม่มีค่า -> ถือว่าใช้งานล่าสุด ณ วันที่สร้างบัญชี
                    # (ไม่ใช่ NULL ไม่งั้นจะถูกนับว่าไม่ใช้งานมานานทันทีตั้งแต่วันอัปเดต)
                    "UPDATE tenant SET last_active_at = created_at WHERE last_active_at IS NULL",
                    # backfill: บัญชีแรก (id น้อยสุด) ของแต่ละโรงเรียน = ไอดีหลัก · รันซ้ำได้ (ตั้งค่าแถวเดิม)
                    "UPDATE account SET is_owner=1 WHERE tenant_id IS NOT NULL "
                    "AND id IN (SELECT MIN(id) FROM account WHERE tenant_id IS NOT NULL GROUP BY tenant_id)",
                    # โรงเรียนที่จ่ายเงินแล้วก่อนมีระบบสิทธิ์รายงาน -> ให้ครบทุกงาน (ไม่มีใครใช้งานสะดุด)
                    # ยิงเฉพาะแถวที่ยังว่าง จึงรันซ้ำได้ และไม่แตะโรงเรียนที่ยังทดลองอยู่ (ต้องเป็น '' ต่อไป
                    # ไม่งั้นจะกลายเป็น "ซื้อครบ" = ใช้ฟรีไม่จำกัด)
                    f"UPDATE tenant SET modules='{ALL_MODULES_CSV}' "
                    f"WHERE plan='member' AND (modules IS NULL OR modules='')"):
            try:
                conn = _engine.raw_connection(); cur = conn.cursor()
                cur.execute(sql); conn.commit(); conn.close()
            except Exception:
                pass
        # ครั้งเดียว (2026-12-02): โควตาบัญชีเจ้าหน้าที่ 3 -> 4 (ครบ 4 ฝ่ายงาน) โรงเรียนที่ยังเป็น 3 หรือว่าง
        # ไม่แตะโรงเรียนที่ตั้งไว้มากกว่า และระบบตัวอย่าง ทำเสร็จแล้วจดไฟล์ไว้ กันทับค่าที่แก้ทีหลัง
        _mark = get_data_dir() / "quota4.done"
        if not _mark.exists():
            try:
                conn = _engine.raw_connection(); cur = conn.cursor()
                cur.execute("UPDATE tenant SET max_users = 4 WHERE (max_users IS NULL OR max_users = 3) "
                            "AND COALESCE(plan, '') != 'sandbox'")
                conn.commit(); conn.close()
                _mark.write_text("ok", encoding="utf-8")
            except Exception:
                pass
        _Session = sessionmaker(autocommit=False, autoflush=False, bind=_engine)
    return _engine


def acc_session():
    _ensure_engine()
    return _Session()


# ===================== รหัสผ่าน =====================
def hash_password(pw: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()
    return f"{salt}${h}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        salt, h = (stored or "").split("$", 1)
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()
        return secrets.compare_digest(calc, h)
    except Exception:
        return False


# ---- เกณฑ์ความแข็งแรงของรหัสผ่าน (ใช้ร่วมกันทุกจุดที่ตั้ง/เปลี่ยนรหัส) ----
PW_MIN_LEN = 8

# รหัสที่คนไทยตั้งบ่อยและเดาง่าย (เทียบแบบตัดตัวเลขท้ายออกด้วย)
_PW_COMMON = {
    # รหัสยอดฮิตทั่วไป
    "password", "passw0rd", "12345678", "123456789", "1234567890", "11111111",
    "qwerty", "qwertyui", "abc", "abcd", "abcde", "abcdef", "iloveyou", "sunshine",
    "letmein", "monkey", "dragon", "football", "baseball", "computer", "internet",
    # คำฐานที่มักตั้งแล้วต่อท้ายด้วยปี/ตัวเลข (เทียบหลังตัดตัวเลขท้ายออก)
    "admin", "administrator", "welcome", "login", "user", "test", "changeme",
    "school", "teacher", "student", "kru", "kroo", "ekkasan", "easyekkasan",
    "thailand", "bangkok",
    # รหัสตัวอย่างที่โชว์ในหน้าสมัคร (_pw_rules.html) ห้ามเอาไปใช้จริง
    "mango4827",
}


def password_problem(pw: str) -> str | None:
    """ตรวจความแข็งแรงของรหัสผ่าน · คืนข้อความปัญหา (ภาษาไทย) หรือ None ถ้าผ่าน

    เกณฑ์: ยาว >= 8 · มีทั้งตัวอักษรและตัวเลข · ไม่ใช่รหัสยอดฮิต
    (เน้นความยาว + ไม่เดาง่าย ตามแนวทาง NIST มากกว่าบังคับอักขระพิเศษจนจำไม่ได้)
    หน้าเว็บตรวจด้วยเกณฑ์เดียวกันใน static/pw-rules.js - แก้ที่นี่ต้องแก้ที่นั่นด้วย
    """
    pw = pw or ""
    if len(pw) < PW_MIN_LEN:
        return f"รหัสผ่านต้องยาวอย่างน้อย {PW_MIN_LEN} ตัวอักษร"
    if pw.strip() != pw:
        return "รหัสผ่านต้องไม่ขึ้นต้นหรือลงท้ายด้วยช่องว่าง"
    has_alpha = any(c.isalpha() for c in pw)
    has_digit = any(c.isdigit() for c in pw)
    if not (has_alpha and has_digit):
        return "รหัสผ่านต้องมีทั้งตัวอักษรและตัวเลข"
    low = pw.lower()
    if low in _PW_COMMON or low.rstrip("0123456789") in _PW_COMMON:
        return "รหัสผ่านนี้เดาง่ายเกินไป กรุณาตั้งรหัสอื่น"
    if len(set(pw)) <= 3:
        return "รหัสผ่านซ้ำตัวเดิมมากเกินไป กรุณาตั้งรหัสอื่น"
    return None


# ===================== ชื่อผู้ใช้ (ไม่สนตัวพิมพ์เล็ก/ใหญ่) =====================
def _accounts_named(db, username: str) -> list:
    """บัญชีที่ชื่อผู้ใช้ตรงกันโดยไม่สนตัวพิมพ์เล็ก/ใหญ่ · ตัวที่สะกดตรงเป๊ะมาก่อน"""
    from sqlalchemy import func
    name = (username or "").strip()
    if not name:
        return []
    rows = (db.query(Account).filter(func.lower(Account.username) == func.lower(name))
            .order_by(Account.id).all())
    return sorted(rows, key=lambda a: a.username != name)


def find_account(db, username: str):
    """หาบัญชีจากชื่อผู้ใช้/อีเมล · สะกดตรงเป๊ะก่อน ไม่เจอค่อยหาแบบไม่สนตัวพิมพ์
    บัญชีเก่าที่ชื่อต่างกันแค่ตัวพิมพ์มีหลายบัญชี -> ไม่เดาให้ คืน None"""
    rows = _accounts_named(db, username)
    if rows and (len(rows) == 1 or rows[0].username == (username or "").strip()):
        return rows[0]
    return None


def username_taken(db, username: str) -> bool:
    """ชื่อนี้มีคนใช้แล้วไหม (Finance กับ finance ถือว่าซ้ำ)"""
    return bool(_accounts_named(db, username))


def login_fail_count(ip: str, window: int) -> int:
    """จำนวนครั้งที่ล็อกอินผิดของ IP นี้ในหน้าต่างเวลา (นับข้าม worker ได้)"""
    import time as _t
    db = acc_session()
    try:
        r = db.get(LoginFail, ip)
        if not r or (_t.time() - (r.first_at or 0)) > window:
            return 0
        return r.count or 0
    finally:
        db.close()


def login_fail_record(ip: str, window: int) -> int:
    """บันทึกล็อกอินผิด 1 ครั้ง (รีเซ็ตถ้าเลยหน้าต่างเวลาแล้ว) คืนจำนวนสะสม"""
    import time as _t
    now = _t.time()
    db = acc_session()
    try:
        r = db.get(LoginFail, ip)
        if not r:
            r = LoginFail(ip=ip, count=0, first_at=now)
            db.add(r)
        if (now - (r.first_at or 0)) > window:
            r.count, r.first_at = 0, now
        r.count = (r.count or 0) + 1
        db.commit()
        return r.count
    finally:
        db.close()


def login_fail_clear(ip: str) -> None:
    """ล็อกอินสำเร็จ -> ล้างประวัติผิดของ IP นั้น"""
    db = acc_session()
    try:
        r = db.get(LoginFail, ip)
        if r:
            db.delete(r)
            db.commit()
    finally:
        db.close()


def change_password(uid: int, current_pw: str, new_pw: str) -> tuple[bool, str]:
    """เปลี่ยนรหัสผ่านของผู้ใช้เอง (ตรวจรหัสเดิมก่อน) คืน (สำเร็จ, ข้อความ)"""
    _bad = password_problem(new_pw)
    if _bad:
        return False, _bad
    db = acc_session()
    try:
        u = db.get(Account, uid)
        if not u:
            return False, "ไม่พบบัญชีผู้ใช้"
        if not verify_password(current_pw, u.password_hash):
            return False, "รหัสผ่านเดิมไม่ถูกต้อง"
        u.password_hash = hash_password(new_pw)
        u.must_change_password = False
        db.commit()
        return True, "เปลี่ยนรหัสผ่านเรียบร้อยแล้ว"
    finally:
        db.close()


def authenticate(username: str, password: str) -> dict | None:
    """ตรวจ user/password คืน dict ข้อมูลผู้ใช้ (ตัดการผูก ORM) หรือ None"""
    db = acc_session()
    try:
        u = find_account(db, username)
        if u and u.active and verify_password(password, u.password_hash):
            return {"uid": u.id, "username": u.username, "role": u.role,
                    "tenant_id": u.tenant_id, "display_name": u.display_name,
                    "must_change": bool(u.must_change_password),
                    "verified": bool(getattr(u, "verified", True)),
                    "is_owner": bool(getattr(u, "is_owner", False)),
                    "is_director": bool(getattr(u, "is_director", False)),
                    "modules": getattr(u, "modules", "") or "",
                    "person_id": getattr(u, "person_id", None),
                    "student_id": getattr(u, "student_id", None),
                    "welcomed": bool(getattr(u, "welcomed", False))}
        return None
    finally:
        db.close()


def touch_tenant_active(tenant_id) -> None:
    """บันทึกว่าโรงเรียนนี้มีการใช้งาน (เรียกตอนล็อกอินสำเร็จ)
    เขียนแค่วันละครั้งพอ - ล็อกอินวันละหลายรอบไม่ต้องเขียน DB ทุกครั้ง"""
    if not tenant_id:
        return
    db = acc_session()
    try:
        t = db.get(Tenant, tenant_id)
        if not t:
            return
        now = datetime.now()
        if t.last_active_at and (now - t.last_active_at).total_seconds() < 43200                 and not t.inactive_stage:
            return                      # ใช้งานอยู่แล้วภายใน 12 ชม. และไม่ได้ค้างสถานะเตือน
        t.last_active_at = now
        t.inactive_stage = 0            # กลับมาใช้งาน = ล้างสถานะเตือนทิ้ง
        t.inactive_notified_at = None
        db.commit()
    except Exception:
        pass
    finally:
        db.close()


RESET_KEEP_DAYS = 30


def reset_tenant_data(tenant_id, keep_accounts: bool = False) -> dict:
    """รีเซ็ตข้อมูลโรงเรียนเริ่มใหม่ทั้งหมด (คำขอโรงเรียนผ่านผู้ขาย)
    เก็บ: โรงเรียน แพ็กเกจ งานที่ซื้อ วันหมดอายุ และไอดีหลัก
    ล้าง: ฐานข้อมูลของโรงเรียนทั้งก้อน + บัญชีครู/เจ้าหน้าที่/นักเรียนทุกบัญชี
    keep_accounts=True: เก็บบัญชีผู้ใช้ทุกบัญชี (ไอดี รหัสผ่าน อีเมล สิทธิ์) ตัดแค่การผูกรายชื่อบุคลากรที่ถูกล้างไป
    สำรองก่อนล้างเสมอที่ data/reset-backups/<tid>-<เวลา>/ (school.db ผ่าน snapshot API + บัญชี) เก็บ 30 วัน"""
    import json
    import shutil
    from app.tenancy import school_db_path, ensure_school_db
    from app.services.db_snapshot import snapshot
    db = acc_session()
    try:
        t = db.get(Tenant, tenant_id)
        if not t:
            return {"error": "ไม่พบโรงเรียน"}
        name = t.name
    finally:
        db.close()
    src = get_data_dir() / "schools" / str(int(tenant_id))
    bdir = get_data_dir() / "reset-backups" / f"{int(tenant_id)}-{datetime.now():%Y%m%d-%H%M%S}"
    bdir.mkdir(parents=True, exist_ok=True)
    dbf = school_db_path(tenant_id)
    if dbf.exists():
        snapshot(dbf, bdir / "school.db")
    if src.exists():   # ไฟล์อื่นในโฟลเดอร์โรงเรียน (ไม่ใช่ฐานข้อมูล) คัดลอกตรงได้
        for f in src.rglob("*"):
            if f.is_file() and not f.name.startswith("school.db"):
                dst = bdir / "files" / f.relative_to(src)
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dst)
    (bdir / "accounts.json").write_text(json.dumps(
        {"tenant_id": tenant_id, "name": name, "at": datetime.now().isoformat(timespec="seconds"),
         "accounts": export_accounts(tenant_id)}, ensure_ascii=False, indent=1), encoding="utf-8")
    db = acc_session()
    try:
        removed = 0
        for u in db.query(Account).filter_by(tenant_id=tenant_id).all():
            if u.is_owner or keep_accounts:
                u.person_id = None          # รายชื่อบุคลากรเดิมถูกล้างไปแล้ว
            else:
                db.delete(u); removed += 1
        db.commit()
    finally:
        db.close()
    _wipe_stale_school(tenant_id)
    ensure_school_db(tenant_id)
    return {"ok": True, "name": name, "removed": removed, "backup": bdir.name}


def prune_reset_backups(dry_run=False) -> int:
    """ลบสำเนาก่อนรีเซ็ตที่เก็บไว้เกิน 30 วัน"""
    import shutil
    root = get_data_dir() / "reset-backups"
    if not root.exists():
        return 0
    n, old = 0, datetime.now() - timedelta(days=RESET_KEEP_DAYS)
    for d in root.iterdir():
        try:
            when = datetime.strptime(d.name.split("-", 1)[1], "%Y%m%d-%H%M%S")
        except (IndexError, ValueError):
            continue
        if d.is_dir() and when < old:
            n += 1
            if not dry_run:
                shutil.rmtree(d)
    return n


def purge_tenant(tenant_id) -> dict:
    """ลบโรงเรียนออกจากระบบถาวร: บัญชีผู้ใช้ + ข้อมูลกลาง + ไฟล์ฐานข้อมูลของโรงเรียน
    ใช้ร่วมกันระหว่างคอนโซลผู้ดูแลระบบและงานลบอัตโนมัติเมื่อไม่มีการใช้งาน"""
    import shutil
    from app.setup_models import SetupRequest, SetupEvent, SetupFile, SetupNotification, SetupMail
    db = acc_session()
    try:
        t = db.get(Tenant, tenant_id)
        if not t:
            return {"error": "ไม่พบโรงเรียน"}
        name = t.name
        setup_ids = [rid for (rid,) in db.query(SetupRequest.id).filter_by(tenant_id=tenant_id).all()]
        account_ids = [uid for (uid,) in db.query(Account.id).filter_by(tenant_id=tenant_id).all()]
        db.query(SetupNotification).filter(SetupNotification.account_id.in_(account_ids)).delete(synchronize_session=False)
        for model in (SetupMail, SetupNotification, SetupFile, SetupEvent):
            db.query(model).filter(model.request_id.in_(setup_ids)).delete(synchronize_session=False)
        db.query(SetupRequest).filter_by(tenant_id=tenant_id).delete()
        n = db.query(Account).filter_by(tenant_id=tenant_id).delete()
        # แชทกับเจ้าหน้าที่ของโรงเรียนนี้ (ระบบตัวอย่างคุยได้ ลบพร้อมกันเมื่อหมดเวลา)
        db.query(SupportMessage).filter_by(tenant_id=tenant_id).delete()
        db.query(SupportRead).filter_by(tenant_id=tenant_id).delete()
        db.delete(t)
        db.commit()
    finally:
        db.close()
    try:
        setup_root = (get_data_dir() / 'setup-service').resolve()
        for rid in setup_ids:
            folder = (setup_root / str(int(rid))).resolve()
            if folder.parent == setup_root and folder.exists():
                shutil.rmtree(folder)
        from app.tenancy import dispose_engine
        dispose_engine(tenant_id)
        folder = get_data_dir() / "schools" / str(tenant_id)
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)
    except Exception:
        pass
    return {"name": name, "users": n}


# ---------------- ใครกำลังใช้งานอยู่ (ดูในคอนโซลก่อนรีสตาร์ทเซิร์ฟเวอร์) ----------------
_SEEN_EVERY = 60        # เขียน DB ไม่เกินนาทีละครั้งต่อคน (ไม่งั้นทุกคลิกจะเขียน accounts.db)
_seen_cache: dict = {}  # uid -> เวลาที่เขียนล่าสุด (ต่อโปรเซส)
_seen_page: dict = {}   # uid -> หน้าล่าสุดที่ "เปิดดูจริง" (ยังไม่ได้เขียนลง DB)


def remember_page(uid, path: str) -> None:
    """จดหน้าที่ผู้ใช้เปิดได้สำเร็จ (เขียนลง DB พร้อมรอบถัดไปของ touch_last_seen)"""
    if uid and path:
        _seen_page[uid] = path


def touch_last_seen(uid, path: str = "", page: bool = True) -> None:
    """บันทึกว่าบัญชีนี้เพิ่งใช้งาน · เรียกจากมิดเดิลแวร์ทุก request แต่เขียนจริงนาทีละครั้ง

    page=False = คำขอเบื้องหลัง (แชทเช็กข้อความทุก 15 วิ, ค้นหาสด ฯลฯ) นับว่ายังออนไลน์
    แต่ไม่ใช่ "หน้าที่กำลังทำงาน" · เคยบันทึกทุกคำขอ คอนโซลจึงขึ้น /support/chat ทุกคน"""
    import time as _t
    if not uid:
        return
    if page and path:
        _seen_page[uid] = path
    now = _t.time()
    if now - _seen_cache.get(uid, 0) < _SEEN_EVERY:
        return
    _seen_cache[uid] = now
    db = acc_session()
    try:
        a = db.get(Account, uid)
        if a:
            a.last_seen_at = datetime.now()
            if _seen_page.get(uid):
                a.last_path = _seen_page[uid][:120]
            db.commit()
    except Exception:
        pass
    finally:
        db.close()


def online_accounts(minutes: int = 5) -> list:
    """บัญชีโรงเรียนที่ใช้งานภายใน N นาทีล่าสุด (ไม่รวมผู้ดูแลระบบ) - ใหม่สุดก่อน"""
    from datetime import timedelta
    db = acc_session()
    try:
        cut = datetime.now() - timedelta(minutes=minutes)
        rows = (db.query(Account, Tenant)
                .outerjoin(Tenant, Account.tenant_id == Tenant.id)
                .filter(Account.last_seen_at >= cut, Account.role != "superadmin")
                .order_by(Account.last_seen_at.desc()).all())
        now = datetime.now()
        return [{"username": a.username, "name": a.display_name or a.username,
                 "school": t.name if t else "-",
                 "ago": max(0, int((now - a.last_seen_at).total_seconds() // 60)),
                 "path": a.last_path or ""} for a, t in rows]
    finally:
        db.close()


def account_for_login(uid) -> dict | None:
    """ข้อมูลผู้ใช้รูปแบบเดียวกับ authenticate() แต่ค้นด้วย uid
    ใช้ตอนผ่านขั้นยืนยัน 2 ชั้นแล้ว (ตรวจรหัสผ่านไปก่อนหน้าแล้ว)"""
    db = acc_session()
    try:
        u = db.query(Account).filter_by(id=uid, active=True).first()
        if not u:
            return None
        return {"uid": u.id, "username": u.username, "role": u.role,
                "tenant_id": u.tenant_id, "display_name": u.display_name,
                "must_change": bool(u.must_change_password),
                "verified": bool(getattr(u, "verified", True)),
                "is_owner": bool(getattr(u, "is_owner", False)),
                "is_director": bool(getattr(u, "is_director", False)),
                "modules": getattr(u, "modules", "") or "",
                "person_id": getattr(u, "person_id", None),
                "welcomed": bool(getattr(u, "welcomed", False))}
    finally:
        db.close()


# ===================== สถานะโรงเรียน (ใช้ใน middleware) =====================
def tenant_state(tenant_id) -> dict | None:
    """คืนสถานะโรงเรียน {name, active, expired} หรือ None ถ้าไม่พบ"""
    db = acc_session()
    try:
        t = db.get(Tenant, tenant_id)
        if not t:
            return None
        expired = bool(t.expiry_date and t.expiry_date < date.today())
        return {"name": t.name, "active": bool(t.active), "expired": expired,
                "expiry_date": t.expiry_date, "plan": t.plan or "member",
                "pilot": bool(getattr(t, "research_pilot", False))}
    finally:
        db.close()


def members_since(start) -> int:
    """นับจำนวนโรงเรียนที่เป็นสมาชิก (จ่ายแล้ว) ตั้งแต่วันที่ start เป็นต้นมา
    ใช้คิด 'สิทธิ์ที่เหลือ' ของโปรโมชั่นเปิดตัวจากยอดจริง"""
    from datetime import datetime as _dt
    if isinstance(start, str):
        try:
            start = date.fromisoformat(start.strip())
        except (ValueError, TypeError):
            return 0
    db = acc_session()
    try:
        start_dt = _dt.combine(start, _dt.min.time())
        return (db.query(Tenant)
                  .filter(Tenant.plan == "member", Tenant.created_at >= start_dt)
                  .count())
    finally:
        db.close()


def tenant_status(tenant_id) -> dict | None:
    """สถานะแพ็กเกจสำหรับแสดงในแอป - คืน "ทั้งสองด้าน" พร้อมกันเสมอ เพราะโรงเรียนหนึ่ง
    อาจเป็นสมาชิกของบางงาน และยังใช้สิทธิ์ทดลองกับงานที่เหลืออยู่ในเวลาเดียวกัน

    {plan, modules, modules_count,            # ด้านสมาชิก (งานที่ซื้อแล้ว)
     days_left, expiry_date, unlimited,       # ด้านสมาชิก (อายุ)
     docs_limit, docs_used, docs_left}        # ด้านทดลอง (None ถ้าไม่มีโควตาแล้ว)
    """
    if not tenant_id:
        return None
    db = acc_session()
    try:
        t = db.get(Tenant, tenant_id)
        if not t:
            return None
        mods = parse_modules(t.modules)
        limit = t.docs_limit or 0
        used = t.docs_used or 0
        out = {
            "plan": t.plan or "member",
            "modules": [k for k in MODULE_KEYS if k in mods],
            "modules_count": len(mods),
            "docs_limit": limit or None,
            "docs_used": used,
            "docs_left": max(0, limit - used) if limit else None,
            "days_left": None, "expiry_date": None, "unlimited": True,
            "trial_expiry_date": t.trial_expiry_date,
            "trial_days_left": ((t.trial_expiry_date - date.today()).days if t.trial_expiry_date else None),
        }
        if t.expiry_date:
            out.update({"days_left": (t.expiry_date - date.today()).days,
                        "expiry_date": t.expiry_date, "unlimited": False})
        return out
    finally:
        db.close()


def tenant_modules(tenant_id) -> set:
    """งานที่โรงเรียนนี้ "ซื้อแล้ว" · fail-open: อ่านไม่ได้ให้ถือว่าครบทุกงาน
    (นี่คือการกั้นรายได้ ไม่ใช่การกั้นความปลอดภัย - DB สะดุดต้องไม่ล็อกคนที่จ่ายเงินแล้วออกจากระบบ)"""
    if not tenant_id:
        return set(MODULE_KEYS)
    try:
        db = acc_session()
        try:
            t = db.get(Tenant, tenant_id)
            return parse_modules(t.modules) if t else set(MODULE_KEYS)
        finally:
            db.close()
    except Exception:
        return set(MODULE_KEYS)


def can_use_module(tenant_id, module) -> bool:
    """สิทธิ์เข้าใช้งานหนึ่ง ๆ = **ซื้อแล้ว** หรือ **โควตาทดลองยังเหลือ**

    รวมกติกาไว้ที่เดียว (middleware/เทมเพลตเรียกอันนี้) จะได้ไม่มีใครลืมเงื่อนไขทดลอง
    เฟส 2 (ไอดีย่อยรายงาน) ค่อยเพิ่มพารามิเตอร์ account_id แล้ว intersect เพิ่มอีกชั้นตรงนี้จุดเดียว
    """
    if not module:
        return True
    if not tenant_id:
        return True
    try:
        db = acc_session()
        try:
            t = db.get(Tenant, tenant_id)
            if not t:
                return True
            mods = parse_modules(t.modules)
            if module in mods:                           # ซื้องานนี้แล้ว
                return True
            if (t.plan or "member") == "trial":
                # ทดลองใช้ -> เข้าดูได้ทุกงาน (คุมที่ "การออกเอกสาร" ไม่ใช่การเข้าหน้า)
                return True
            if t.trial_expiry_date and date.today() <= t.trial_expiry_date:
                return True
            if not mods:                                 # กันเคสข้อมูลผิดปกติ (สมาชิกแต่ modules ว่าง)
                return True
            return False                                 # สมาชิกที่ไม่ได้ซื้องานนี้
        finally:
            db.close()
    except Exception:
        return True


def ai_key_for(tenant_id) -> str:
    """คืน AI key กลาง (หลังบ้าน) เฉพาะโรงเรียนที่เป็นสมาชิก (จ่ายแล้ว ไม่ใช่ trial)
    มิฉะนั้นคืน '' (ปิด AI) - key ไม่เคยผูก per-tenant/ไม่ส่งถึง client"""
    from app.seller_config import SELLER
    key = (SELLER.get("ai_api_key") or "").strip()
    if not key or not tenant_id:
        return ""
    db = acc_session()
    try:
        t = db.get(Tenant, tenant_id)
        if not t or (t.plan or "member") in ("trial", "sandbox"):
            return ""
        return key
    finally:
        db.close()


TRIAL_DAYS = 30   # ทดลองใช้: เต็มระบบ 30 วัน (นับจากวันสมัคร)


def _trial_ok(t) -> bool:
    """ทดลองใช้ยังไม่หมดอายุ (ภายใน TRIAL_DAYS วัน) · ถ้าไม่ใช่ trial คืน True (ไปเช็คที่อื่น)"""
    from datetime import timedelta
    if (getattr(t, "plan", "member") or "member") != "trial":
        return True
    exp = t.trial_expiry_date or t.expiry_date or (((t.created_at.date() if t.created_at else date.today()))
                            + timedelta(days=TRIAL_DAYS))
    return date.today() <= exp


def consume_doc_quota(tenant_id, module=None) -> tuple:
    """เรียกก่อนออกเอกสาร - ทดลองใช้ = เต็มระบบ 30 วัน (ไม่จำกัดจำนวนเอกสาร)

    - งานที่ซื้อแล้ว -> ผ่านฟรี
    - ทดลองใช้ยังไม่หมดอายุ -> ผ่านฟรี (ออกเอกสารไม่จำกัด) · หมดอายุ -> (False, info)
    - สมาชิก -> ผ่าน (อายุคุมที่ล็อกอิน/มิดเดิลแวร์)
    """
    if not tenant_id:
        return True, None
    db = acc_session()
    try:
        t = db.get(Tenant, tenant_id)
        if not t:
            return True, None
        if module and module in parse_modules(t.modules):   # ซื้องานนี้แล้ว
            return True, None
        if (t.plan or "member") == "trial":                 # ทดลองใช้ -> คุมด้วยเวลา 30 วัน
            return (True, None) if _trial_ok(t) else (False, {"expired": True, "trial": True})
        if module and parse_modules(t.modules):
            if t.trial_expiry_date and date.today() <= t.trial_expiry_date:
                return True, None
            return False, {"expired": True, "trial": True}
        return True, None                                   # สมาชิก
    finally:
        db.close()


# ===================== คำขอจากหน้าเว็บ (leads) =====================
def add_lead(**fields) -> int:
    """บันทึกคำขอ (ขอใบเสนอราคา/สั่งซื้อ) จากหน้าเว็บสาธารณะ คืน id"""
    db = acc_session()
    try:
        lead = Lead(**{k: v for k, v in fields.items() if hasattr(Lead, k)})
        db.add(lead); db.commit()
        return lead.id
    finally:
        db.close()


def list_leads(kind: str | None = None) -> list[dict]:
    """รายการคำขอทั้งหมด (ใหม่ก่อน) แบบ dict (ตัดการผูก ORM)"""
    db = acc_session()
    try:
        q = db.query(Lead).order_by(Lead.id.desc())
        if kind:
            q = q.filter_by(kind=kind)
        return [{c.name: getattr(l, c.name) for c in Lead.__table__.columns} for l in q.all()]
    finally:
        db.close()


def set_lead_status(lead_id: int, status: str) -> None:
    db = acc_session()
    try:
        l = db.get(Lead, lead_id)
        if l:
            l.status = status; db.commit()
    finally:
        db.close()


def delete_lead(lead_id: int) -> bool:
    """ลบคำขอ 1 รายการ (ผู้ขายกดลบในคอนโซล) คืน True ถ้าลบจริง"""
    db = acc_session()
    try:
        l = db.get(Lead, lead_id)
        if not l:
            return False
        db.delete(l); db.commit()
        return True
    finally:
        db.close()


def delete_leads(kind: str | None = None, status: str | None = None) -> int:
    """ลบคำขอเป็นชุด (เช่น ล้างที่ปิดแล้ว) คืนจำนวนที่ลบ
    ต้องระบุอย่างน้อย 1 เงื่อนไข กันเผลอลบทั้งตาราง"""
    if not kind and not status:
        return 0
    db = acc_session()
    try:
        q = db.query(Lead)
        if kind:
            q = q.filter_by(kind=kind)
        if status:
            q = q.filter_by(status=status)
        n = q.delete(synchronize_session=False)
        db.commit()
        return n
    finally:
        db.close()


def lead_counts() -> dict:
    """จำนวนคำขอแยกตามประเภท + รวม + ที่ยังใหม่ (ไว้โชว์ตัวเลขบนแท็บ/ลิงก์คอนโซล)"""
    from sqlalchemy import func as _func
    db = acc_session()
    try:
        out = {"all": db.query(Lead).count(),
               "new": db.query(Lead).filter_by(status="ใหม่").count(),
               "closed": db.query(Lead).filter_by(status="ปิด").count()}
        for k, n in db.query(Lead.kind, _func.count(Lead.id)).group_by(Lead.kind).all():
            out[k or "quote"] = n
        return out
    finally:
        db.close()


def last_order_contact(tenant_id, uid) -> dict | None:
    """ผู้ติดต่อ/ที่อยู่ใบเสร็จจากคำสั่งซื้อล่าสุดของโรงเรียน ไว้เติมให้ตอนซื้อครั้งถัดไป
    ไอดีหลักเห็นของทั้งโรงเรียน ไอดีอื่นเห็นเฉพาะที่ตัวเองเคยสั่ง (มีเบอร์โทรส่วนตัว)"""
    db = acc_session()
    try:
        a = db.get(Account, uid) if uid else None
        if not a or not tenant_id or a.tenant_id != tenant_id:
            return None
        q = db.query(Lead).filter(Lead.tenant_id == tenant_id, Lead.kind == "order")
        if not a.is_owner:
            q = q.filter(Lead.login_user == a.username)
        l = q.order_by(Lead.id.desc()).first()
        return {"school_name": l.school_name or "", "contact_name": l.contact_name or "",
                "phone": l.phone or "", "address": l.address or ""} if l else None
    finally:
        db.close()


def purchase_account(uid) -> dict | None:
    """Read the verified school account for public purchase routes (fresh from DB)."""
    if not uid:
        return None
    db = acc_session()
    try:
        a = db.get(Account, uid)
        if not a or not a.active or not a.verified or a.role == "superadmin" or a.must_change_password:
            return None
        t = db.get(Tenant, a.tenant_id) if a.tenant_id else None
        if not t or not t.active:
            return None
        return {"uid": a.id, "username": a.username, "tenant_id": t.id, "school_name": t.name}
    finally:
        db.close()


def bind_payment_account(lead_id: int, uid) -> bool:
    """Explicit bearer-link confirmation; never transfer an already bound quote."""
    account = purchase_account(uid)
    if not account:
        return False
    db = acc_session()
    try:
        lead = db.get(Lead, lead_id)
        if not lead:
            return False
        if lead.tenant_id:
            return lead.tenant_id == account["tenant_id"]
        if lead.slip_file or lead.status == "ต่ออายุแล้ว":
            return False
        changed = db.query(Lead).filter(Lead.id == lead_id, Lead.tenant_id.is_(None)).update(
            {"tenant_id": account["tenant_id"], "login_user": account["username"]}, synchronize_session=False)
        db.commit()
        return changed == 1
    finally:
        db.close()


def attach_lead_slip(lead_id: int, slip_file: str, tenant_id=None) -> dict | None:
    """ลูกค้าอัปสลิปผ่านลิงก์ชำระเงิน -> แนบสลิป + เปลี่ยนเป็นออเดอร์รอตรวจ (เข้าแท็บสั่งซื้อในคอนโซล)
    คืน dict ข้อมูล lead (ไว้ส่งแจ้งเตือนผู้ขาย) หรือ None"""
    db = acc_session()
    try:
        l = db.get(Lead, lead_id)
        if not l:
            return None
        if tenant_id is not None:
            if l.tenant_id != tenant_id or l.slip_file or l.status == "ต่ออายุแล้ว":
                return None
            changed = db.query(Lead).filter(
                Lead.id == lead_id, Lead.tenant_id == tenant_id,
                (Lead.slip_file == "") | Lead.slip_file.is_(None),
                Lead.status != "ต่ออายุแล้ว").update(
                    {"slip_file": slip_file, "kind": "order", "status": "ใหม่"}, synchronize_session=False)
            if not changed:
                return None
            db.commit()
            db.refresh(l)
            return {c.name: getattr(l, c.name) for c in Lead.__table__.columns}
        l.slip_file = slip_file
        l.kind = "order"
        l.status = "ใหม่"
        db.commit()
        return {"id": l.id, "school_name": l.school_name, "contact_name": l.contact_name,
                "email": l.email, "phone": l.phone, "packages": l.packages,
                "amount": l.amount, "note": l.note}
    finally:
        db.close()


def count_new_leads() -> int:
    db = acc_session()
    try:
        return db.query(Lead).filter_by(status="ใหม่").count()
    finally:
        db.close()


def tenant_wht_leads(tid: int, min_amount: float = 10000) -> list[dict]:
    """คำสั่งซื้อของโรงเรียนที่ยอดถึงเกณฑ์หักภาษี ณ ที่จ่าย (ใหม่ก่อน)"""
    if not tid:
        return []
    db = acc_session()
    try:
        q = (db.query(Lead).filter(Lead.tenant_id == tid, Lead.kind == "order", Lead.amount >= min_amount)
             .order_by(Lead.id.desc()))
        return [{c.name: getattr(l, c.name) for c in Lead.__table__.columns} for l in q.all()]
    finally:
        db.close()


def set_lead_wht(lead_id: int, tid: int, fname: str) -> bool:
    """บันทึกไฟล์ 50 ทวิ ที่โรงเรียนแนบ (เฉพาะคำสั่งซื้อของโรงเรียนนั้น)"""
    db = acc_session()
    try:
        l = db.get(Lead, lead_id)
        if not l or l.tenant_id != tid or l.kind != "order":
            return False
        l.wht_file = fname; l.wht_at = datetime.now(); db.commit()
        return True
    finally:
        db.close()


def sale_doc_no(kind: str, lead_id: int) -> str:
    """เลขเอกสารขายที่ออกไปแล้ว (ไม่สร้างใหม่) ไม่มีคืนค่าว่าง"""
    db = acc_session()
    try:
        d = (db.query(SaleDoc).filter_by(kind=kind, lead_id=lead_id).order_by(SaleDoc.id.desc()).first())
        return d.doc_no if d else ""
    finally:
        db.close()


def get_lead(lead_id: int) -> dict | None:
    db = acc_session()
    try:
        l = db.get(Lead, lead_id)
        if not l:
            return None
        return {c.name: getattr(l, c.name) for c in Lead.__table__.columns}
    finally:
        db.close()


def issue_sale_doc(kind: str, lead_id: int, year: int) -> dict:
    """คืนเลขที่เอกสารของ lead+kind นี้ (ถ้ามีแล้วใช้ซ้ำ ไม่มีก็สร้างเลขถัดไปของปีนั้น)
    kind: quotation -> QT-<ปีพ.ศ.>-0001, receipt -> RC-<ปีพ.ศ.>-0001"""
    db = acc_session()
    try:
        exist = (db.query(SaleDoc).filter_by(kind=kind, lead_id=lead_id)
                 .order_by(SaleDoc.id.desc()).first())
        if exist:
            return {"doc_no": exist.doc_no, "seq": exist.seq, "created_at": exist.created_at}
        last = (db.query(SaleDoc).filter_by(kind=kind, year=year)
                .order_by(SaleDoc.seq.desc()).first())
        seq = (last.seq if last else 0) + 1
        prefix = "QT" if kind == "quotation" else "RC"
        doc_no = f"{prefix}-{year}-{seq:04d}"
        d = SaleDoc(lead_id=lead_id, kind=kind, year=year, seq=seq, doc_no=doc_no)
        db.add(d); db.commit()
        return {"doc_no": doc_no, "seq": seq, "created_at": d.created_at}
    finally:
        db.close()


# ===================== จัดการโรงเรียน/ผู้ใช้ (super-admin) =====================
def provision_tenant(name: str, slug: str, admin_user: str, admin_pw: str,
                     expiry_date=None, max_users: int = 4, must_change: bool = True,
                     plan: str = "member", docs_limit: int = 0,
                     modules: str | None = None) -> int:
    """สร้างโรงเรียนใหม่ + ผู้ใช้แรก + สร้างไฟล์ฐานข้อมูลของโรงเรียน คืน tenant_id

    modules = งานที่ "ซื้อแล้ว" · ไม่ระบุ -> สมาชิก = ครบทุกงาน, ทดลองใช้ = ว่าง
    (ทดลองใช้ต้องเป็นค่าว่าง ไม่งั้นจะกลายเป็น "ซื้อครบ" = ใช้ฟรีไม่จำกัด - สิทธิ์ทดลองมาจากโควตาเอกสารแทน)
    """
    from app.tenancy import ensure_school_db
    if modules is None:
        modules = "" if plan == "trial" else ALL_MODULES_CSV
    db = acc_session()
    try:
        t = Tenant(name=name.strip(), slug=slug.strip(), expiry_date=expiry_date,
                   trial_expiry_date=expiry_date if plan == 'trial' else None,
                   max_users=max_users, plan=plan, docs_limit=docs_limit,
                   modules=modules_csv(parse_modules(modules)))
        db.add(t); db.flush()
        db.add(Account(tenant_id=t.id, username=admin_user.strip(),
                       password_hash=hash_password(admin_pw), role="user",
                       display_name=name.strip(), must_change_password=must_change,
                       is_owner=True))   # บัญชีแรกของโรงเรียน = ไอดีหลัก (เห็นทุกงาน + จัดการผู้ใช้)
        db.commit()
        tid = t.id
    finally:
        db.close()
    _wipe_stale_school(tid)
    ensure_school_db(tid)   # สร้างไฟล์ DB + ตารางของโรงเรียน
    return tid


def _wipe_stale_school(tid):
    """โรงเรียนใหม่ต้องเริ่มจากฐานข้อมูลว่างเสมอ
    SQLite ใช้เลข id ซ้ำได้หลังลบโรงเรียนเลขท้ายสุด (เช่น ระบบตัวอย่างที่หมดเวลา)
    ถ้าไฟล์หรือ engine ของโรงเรียนเก่าค้างอยู่ โรงเรียนใหม่จะเห็นข้อมูลของโรงเรียนเก่า"""
    import shutil
    from app.tenancy import dispose_engine
    dispose_engine(tid)
    try:
        from app.services import sandbox
        sandbox._cache.pop(tid, None)
    except Exception:
        pass
    folder = get_data_dir() / "schools" / str(tid)
    if folder.exists():
        shutil.rmtree(folder)


# ===================== จัดการผู้ใช้ในโรงเรียน (ไอดีหลักทำเอง) =====================
def list_tenant_users(tenant_id) -> list:
    """รายชื่อบัญชีของโรงเรียนนี้ (ไอดีหลักก่อน) ไม่รวมบัญชีนักเรียน (จัดการที่ทะเบียนนักเรียน)"""
    db = acc_session()
    try:
        us = (db.query(Account).filter(Account.tenant_id == tenant_id, Account.student_id.is_(None))
              .order_by(Account.is_owner.desc(), Account.id).all())
        return [{"id": u.id, "username": u.username, "display_name": u.display_name or "",
                 "is_owner": bool(u.is_owner), "active": bool(u.active),
                 "is_director": bool(getattr(u, "is_director", False)),
                 "modules": u.modules or "", "person_id": u.person_id,
                 "totp": bool(getattr(u, "totp_enabled", False))} for u in us]
    finally:
        db.close()


def director_person_ids(tenant_id) -> list:
    """person_id ของบัญชี ผอ./รองผอ. ในโรงเรียนนี้ (ที่ผูก Person) - ไว้แจ้งเตือน/แปะลายเซ็น"""
    if not tenant_id:
        return []
    db = acc_session()
    try:
        us = (db.query(Account)
              .filter(Account.tenant_id == tenant_id, Account.is_director == True,  # noqa: E712
                      Account.person_id.isnot(None)).all())
        return [u.person_id for u in us]
    finally:
        db.close()


def get_account_access(uid) -> dict | None:
    """สิทธิ์บัญชีสด ๆ จาก DB (ใช้ใน middleware กัน session ค้าง)
    คืน {uid, username, display_name, is_owner, modules, active, ...} หรือ None ถ้าไม่พบบัญชี

    uid/username/display_name ต้องมีด้วย เพราะ usage.record() ใช้ระบุว่าใครใช้งาน
    (ถ้าไม่มี uid สถิติการใช้งานในคอนโซลจะว่างเปล่าทั้งระบบ)"""
    db = acc_session()
    try:
        u = db.query(Account).filter_by(id=uid).first()
        if not u:
            return None
        return {"uid": u.id, "username": u.username or "",
                "display_name": u.display_name or "",
                "is_owner": bool(u.is_owner), "modules": u.modules or "", "active": bool(u.active),
                "is_director": bool(getattr(u, "is_director", False)),
                "welcomed": bool(u.welcomed), "person_id": u.person_id,
                "student_id": getattr(u, "student_id", None)}
    finally:
        db.close()


def mark_welcomed(uid) -> None:
    """บันทึกว่าผู้ใช้เห็นการ์ดต้อนรับแล้ว (ไม่ต้องเด้งอีก)"""
    db = acc_session()
    try:
        u = db.query(Account).filter_by(id=uid).first()
        if u and not u.welcomed:
            u.welcomed = True; db.commit()
    finally:
        db.close()


def sync_seen_modules(uid) -> None:
    """ตั้ง 'งานที่รับรู้แล้ว' = งานที่โรงเรียนซื้อตอนนี้ (กดรับรู้แบนเนอร์ซื้อเพิ่ม/ปิดการ์ดต้อนรับ)"""
    db = acc_session()
    try:
        u = db.query(Account).filter_by(id=uid).first()
        if not u:
            return
        t = db.query(Tenant).filter_by(id=u.tenant_id).first()
        u.seen_modules = (t.modules if t else "") or ""; db.commit()
    finally:
        db.close()


def owner_new_modules(uid) -> list:
    """งานที่โรงเรียนซื้อแล้วแต่ไอดีหลักยังไม่รับรู้ (ใช้แจ้งเตือน 'ซื้อเพิ่ม -> ไปเปิดสิทธิ์')
    คืน [] ถ้าไม่ใช่ไอดีหลัก หรือยังไม่ผ่านการ์ดต้อนรับ (ครั้งแรกให้การ์ดต้อนรับจัดการแทน)"""
    from app.modules import parse_modules, MODULE_KEYS
    db = acc_session()
    try:
        u = db.query(Account).filter_by(id=uid).first()
        if not u or not u.is_owner or not u.welcomed:
            return []
        t = db.query(Tenant).filter_by(id=u.tenant_id).first()
        if not t:
            return []
        owned, seen = parse_modules(t.modules), parse_modules(u.seen_modules)
        return [k for k in MODULE_KEYS if k in owned and k not in seen]
    finally:
        db.close()


def tenant_billing(tenant_id) -> dict | None:
    """สถานะการเรียกเก็บเงินของโรงเรียน (ใช้หน้า checkout ตัดสินว่าซื้อเพิ่ม prorate ได้ไหม)
    คืน {plan, expiry_date, days_left, modules(csv), active}"""
    from datetime import date
    db = acc_session()
    try:
        t = db.query(Tenant).filter_by(id=tenant_id).first()
        if not t:
            return None
        days = (t.expiry_date - date.today()).days if t.expiry_date else None
        return {"plan": t.plan, "expiry_date": t.expiry_date, "days_left": days,
                "modules": t.modules or "", "active": bool(t.active)}
    finally:
        db.close()


def tenant_max_users(tenant_id) -> int:
    db = acc_session()
    try:
        t = db.query(Tenant).filter_by(id=tenant_id).first()
        return (t.max_users or 4) if t else 4
    finally:
        db.close()


def _own_user(db, tenant_id, uid):
    """คืน Account ที่อยู่ในโรงเรียนนี้เท่านั้น (กันแก้/ลบข้ามโรงเรียน)"""
    return db.query(Account).filter_by(id=uid, tenant_id=tenant_id).first()


AVATAR_PX = 256          # รูปโปรไฟล์ใช้แค่วงกลมเล็ก ๆ ย่อให้เล็กเพื่อไม่ให้ accounts.db บวม


def set_avatar(uid, data: bytes) -> dict:
    """ตั้งรูปโปรไฟล์ (ย่อ+ครอบเป็นสี่เหลี่ยมจัตุรัสกลางภาพเป็น JPEG) · คืน {"ok"} หรือ {"error"}"""
    import io as _io
    from PIL import Image, ImageOps
    try:
        img = ImageOps.exif_transpose(Image.open(_io.BytesIO(data))).convert("RGB")
    except Exception:
        return {"error": "ไฟล์นี้ไม่ใช่รูปภาพ (รองรับ JPG PNG HEIC จากมือถือ)"}
    # ครอบกลางภาพให้เป็นจัตุรัสก่อน วงกลมจะได้ไม่บีบเบี้ยว
    side = min(img.width, img.height)
    left, top = (img.width - side) // 2, (img.height - side) // 2
    img = img.crop((left, top, left + side, top + side)).resize(
        (AVATAR_PX, AVATAR_PX), Image.LANCZOS)
    buf = _io.BytesIO()
    img.save(buf, "JPEG", quality=85, optimize=True)
    db = acc_session()
    try:
        a = db.get(Account, uid)
        if not a:
            return {"error": "ไม่พบบัญชีผู้ใช้"}
        a.avatar = buf.getvalue()
        db.commit()
        return {"ok": True}
    finally:
        db.close()


def clear_avatar(uid):
    db = acc_session()
    try:
        a = db.get(Account, uid)
        if a:
            a.avatar = None
            db.commit()
    finally:
        db.close()


def get_avatar(uid):
    """คืน bytes รูปโปรไฟล์ หรือ None (ใช้ตอนส่งรูปให้เบราว์เซอร์)"""
    db = acc_session()
    try:
        a = db.get(Account, uid)
        return a.avatar if a else None
    finally:
        db.close()


def has_avatar(uid) -> bool:
    db = acc_session()
    try:
        a = db.get(Account, uid)
        return bool(a and a.avatar)
    finally:
        db.close()


def totp_status(uid) -> dict:
    """สถานะ 2FA ของบัญชี -> {enabled, has_secret, recovery_left}"""
    from app.services import totp as _t
    db = acc_session()
    try:
        a = db.get(Account, uid)
        if not a:
            return {"enabled": False, "has_secret": False, "recovery_left": 0}
        return {"enabled": bool(a.totp_enabled), "has_secret": bool(a.totp_secret),
                "recovery_left": _t.recovery_left(a.totp_recovery or "")}
    finally:
        db.close()


def totp_begin(uid) -> str | None:
    """เริ่มตั้งค่า 2FA - สร้างคีย์ใหม่ (ยังไม่เปิดใช้จนกว่าจะยืนยันรหัสสำเร็จ)
    ถ้าเปิดใช้อยู่แล้วจะไม่สร้างทับ (กันเผลอทำให้แอปเดิมใช้ไม่ได้)"""
    from app.services import totp as _t
    db = acc_session()
    try:
        a = db.get(Account, uid)
        if not a or a.totp_enabled:
            return None
        a.totp_secret = _t.new_secret()
        db.commit()
        return a.totp_secret
    finally:
        db.close()


def totp_confirm(uid, code) -> dict:
    """ยืนยันรหัสจากแอปเพื่อเปิดใช้จริง · สำเร็จ -> คืนรหัสสำรอง (โชว์ครั้งเดียว)"""
    from app.services import totp as _t
    db = acc_session()
    try:
        a = db.get(Account, uid)
        if not a or not a.totp_secret:
            return {"error": "ยังไม่ได้เริ่มตั้งค่า กรุณากดเริ่มใหม่อีกครั้ง"}
        if a.totp_enabled:
            return {"error": "เปิดใช้อยู่แล้ว"}
        st, step = _t.verify(a.totp_secret, code, last_step=a.totp_last_step or 0)
        if st == "used":
            return {"error": "รหัสนี้ถูกใช้ไปแล้ว รอให้แอปเปลี่ยนรหัสใหม่แล้วลองอีกครั้ง"}
        if st != "ok":
            return {"error": "รหัสไม่ถูกต้อง ลองใหม่อีกครั้ง (รหัสเปลี่ยนทุก 30 วินาที)"}
        codes = _t.new_recovery_codes()
        a.totp_enabled = True
        a.totp_last_step = step
        a.totp_recovery = _t.hash_recovery(codes)
        db.commit()
        return {"codes": codes}
    finally:
        db.close()


def totp_disable(uid, password) -> dict:
    """ปิด 2FA - ต้องกรอกรหัสผ่านซ้ำ (กันคนที่แอบใช้เครื่องที่ล็อกอินค้างไว้ปิดทิ้ง)"""
    db = acc_session()
    try:
        a = db.get(Account, uid)
        if not a:
            return {"error": "ไม่พบบัญชีผู้ใช้"}
        if not verify_password(password or "", a.password_hash):
            return {"error": "รหัสผ่านไม่ถูกต้อง"}
        a.totp_enabled = False
        a.totp_secret = ""
        a.totp_recovery = ""
        a.totp_last_step = 0
        db.commit()
        return {"ok": True}
    finally:
        db.close()


def totp_reset_for(uid, tenant_id=None) -> dict:
    """ปิด 2FA ให้ผู้ใช้คนอื่น - ใช้ตอนเจ้าตัวทำมือถือหายและรหัสสำรองหมด

    ต่างจาก totp_disable() ตรงที่ไม่ต้องใช้รหัสผ่านของเจ้าตัว
    จึงต้องเรียกจาก route ที่ตรวจสิทธิ์ผู้ดูแลมาแล้วเท่านั้น
    tenant_id: ถ้าส่งมา จะยอมปลดเฉพาะบัญชีในโรงเรียนนั้น (กันไอดีหลักข้ามโรงเรียน)
    """
    db = acc_session()
    try:
        a = db.get(Account, uid)
        if not a:
            return {"error": "ไม่พบบัญชีผู้ใช้"}
        if tenant_id is not None and a.tenant_id != tenant_id:
            return {"error": "บัญชีนี้ไม่ได้อยู่ในโรงเรียนของท่าน"}
        if not a.totp_enabled and not a.totp_secret:
            return {"error": "บัญชีนี้ไม่ได้เปิดยืนยัน 2 ชั้นไว้"}
        a.totp_enabled = False
        a.totp_secret = ""
        a.totp_recovery = ""
        a.totp_last_step = 0
        db.commit()
        return {"username": a.username}
    finally:
        db.close()


def totp_reset_tenant(tenant_id) -> int:
    """ปิด 2FA ของทุกบัญชีในโรงเรียน (ผู้ดูแลระบบใช้ช่วยโรงเรียนที่ล็อกตัวเองออก)"""
    db = acc_session()
    try:
        rows = (db.query(Account).filter_by(tenant_id=tenant_id)
                .filter(Account.totp_enabled == True).all())      # noqa: E712
        for a in rows:
            a.totp_enabled = False
            a.totp_secret = ""
            a.totp_recovery = ""
            a.totp_last_step = 0
        db.commit()
        return len(rows)
    finally:
        db.close()


def totp_check(uid, code) -> dict:
    """ตรวจรหัสตอนล็อกอิน · รับได้ทั้งรหัส 6 หลักจากแอป และรหัสสำรอง
    คืน {ok: True, recovery: bool, left: int} หรือ {error}"""
    from app.services import totp as _t
    db = acc_session()
    try:
        a = db.get(Account, uid)
        if not a or not a.totp_enabled:
            return {"error": "บัญชีนี้ไม่ได้เปิดยืนยัน 2 ชั้น"}
        st, step = _t.verify(a.totp_secret, code, last_step=a.totp_last_step or 0)
        if st == "ok":
            a.totp_last_step = step
            db.commit()
            return {"ok": True, "recovery": False}
        if st == "used":
            return {"error": "รหัสนี้ถูกใช้ไปแล้ว รอให้แอปเปลี่ยนรหัสใหม่ (ประมาณ 30 วินาที)"}
        used, left = _t.use_recovery(a.totp_recovery or "", code)
        if used:
            a.totp_recovery = left
            db.commit()
            return {"ok": True, "recovery": True, "left": _t.recovery_left(left)}
        return {"error": "รหัสไม่ถูกต้อง"}
    finally:
        db.close()


def totp_required(uid) -> bool:
    db = acc_session()
    try:
        a = db.get(Account, uid)
        return bool(a and a.totp_enabled and a.totp_secret)
    finally:
        db.close()


AUDIT_KEEP_DAYS = 365      # เก็บ log ย้อนหลังกี่วัน (เกินนั้นลบ - ไม่เก็บนานเกินจำเป็นตาม PDPA)

# คำอธิบายภาษาไทยของแต่ละเหตุการณ์ (ใช้ทั้งหน้าแสดงผลและกันพิมพ์ action มั่ว)
AUDIT_LABELS = {
    "login.ok": "เข้าสู่ระบบสำเร็จ",
    "login.fail": "เข้าสู่ระบบไม่สำเร็จ",
    "login.blocked": "ถูกบล็อกชั่วคราว (ลองเข้าระบบถี่เกินไป)",
    "bot.blocked": "กันบอทกรอกฟอร์มสาธารณะ (ไม่บันทึก ไม่ส่งอีเมล)",
    "trial.nurture": "ส่งอีเมลแนะนำการใช้งานช่วงทดลอง",
    "signup.unverified_purged": "ลบการสมัครที่ไม่ยืนยันอีเมล",
    "tenant.restored": "กู้คืนโรงเรียนที่ถูกลบจากไฟล์สำรอง",
    "logout": "ออกจากระบบ",
    "password.change": "เปลี่ยนรหัสผ่านตัวเอง",
    "password.forgot": "ขอลิงก์ตั้งรหัสผ่านใหม่",
    "password.reset": "ตั้งรหัสผ่านใหม่ผ่านลิงก์อีเมล",
    "user.add": "เพิ่มผู้ใช้",
    "user.delete": "ลบผู้ใช้",
    "user.reset_password": "รีเซ็ตรหัสผ่านให้ผู้ใช้",
    "user.modules": "แก้สิทธิ์การเข้าถึงงาน",
    "user.active": "เปิด/ปิดการใช้งานบัญชี",
    "user.director": "ตั้ง/ยกเลิกสิทธิ์ผู้อำนวยการ",
    "teacher.add": "สร้างบัญชีครู",
    "teacher.code": "ตั้งรหัสต่อท้ายไอดีครู",
    "data.download": "ดาวน์โหลดไฟล์สำรองข้อมูล",
    "data.restore": "กู้คืนข้อมูลจากไฟล์สำรอง",
    "data.import": "นำเข้าข้อมูลจากไฟล์",
    "admin.tenant_delete": "ผู้ดูแลระบบลบโรงเรียน",
    "admin.tenant_reset": "ผู้ดูแลระบบรีเซ็ตข้อมูลโรงเรียน",
    "2fa.enable": "เปิดยืนยันตัวตน 2 ชั้น",
    "2fa.disable": "ปิดยืนยันตัวตน 2 ชั้น",
    "2fa.fail": "ใส่รหัสยืนยัน 2 ชั้นผิด",
    "2fa.recovery": "เข้าระบบด้วยรหัสสำรอง",
    "2fa.reset": "ปลดล็อกยืนยัน 2 ชั้นให้ผู้ใช้",
    "retention.warn": "แจ้งเตือนบัญชีไม่มีการใช้งาน",
    "retention.delete": "ลบข้อมูลอัตโนมัติ (ไม่มีการใช้งานนาน)",
    "admin.tenant_edit": "ผู้ดูแลระบบแก้ข้อมูลโรงเรียน",
}


def client_ip(request) -> str:
    """IP ผู้ใช้ (หลัง nginx ต้องเปิด --proxy-headers ไม่งั้นจะได้ 127.0.0.1 หมด)"""
    try:
        return request.client.host if request and request.client else ""
    except Exception:
        return ""


def audit(action, *, request=None, tenant_id=None, uid=None, username="",
          target="", detail="", ip="") -> None:
    """บันทึกเหตุการณ์ · ห้าม raise เด็ดขาด - log พังต้องไม่ทำให้ผู้ใช้ทำงานไม่ได้"""
    try:
        sess = getattr(request, "session", {}) if request is not None else {}
        row = AuditLog(
            tenant_id=tenant_id if tenant_id is not None else sess.get("tid"),
            uid=uid if uid is not None else sess.get("uid"),
            username=(username or sess.get("username") or "")[:120],
            action=str(action)[:60],
            target=str(target)[:200],
            detail=str(detail)[:400],
            ip=(ip or client_ip(request))[:60],
        )
        db = acc_session()
        try:
            db.add(row)
            db.commit()
        finally:
            db.close()
    except Exception:
        pass


def audit_list(tenant_id=None, *, limit=200, offset=0, action="", q=""):
    """อ่านรายการเหตุการณ์ · tenant_id=None = ทุกโรงเรียน (เฉพาะผู้ดูแลระบบ)"""
    db = acc_session()
    try:
        qs = db.query(AuditLog)
        if tenant_id is not None:
            qs = qs.filter(AuditLog.tenant_id == tenant_id)
        if action:
            qs = qs.filter(AuditLog.action == action)
        if q:
            like = f"%{q.strip()}%"
            qs = qs.filter((AuditLog.username.like(like)) | (AuditLog.target.like(like))
                           | (AuditLog.detail.like(like)) | (AuditLog.ip.like(like)))
        total = qs.count()
        rows = (qs.order_by(AuditLog.at.desc(), AuditLog.id.desc())
                .offset(offset).limit(limit).all())
        return [{"at": r.at, "username": r.username, "action": r.action,
                 "label": AUDIT_LABELS.get(r.action, r.action), "target": r.target,
                 "detail": r.detail, "ip": r.ip, "tenant_id": r.tenant_id} for r in rows], total
    finally:
        db.close()


def audit_prune(days: int = AUDIT_KEEP_DAYS) -> int:
    """ลบ log ที่เก่ากว่ากำหนด · คืนจำนวนแถวที่ลบ"""
    from datetime import timedelta
    db = acc_session()
    try:
        cut = datetime.now() - timedelta(days=days)
        n = db.query(AuditLog).filter(AuditLog.at < cut).delete(synchronize_session=False)
        db.commit()
        return n
    except Exception:
        return 0
    finally:
        db.close()


def set_display_name(uid, name: str) -> dict:
    """ผู้ใช้แก้ "ชื่อที่แสดง" ของบัญชีตัวเอง (ไม่ใช่ชื่อโรงเรียนบนเอกสาร - อันนั้นอยู่หน้าตั้งค่าโรงเรียน)"""
    name = (name or "").strip()
    if not name:
        return {"error": "กรุณากรอกชื่อที่ต้องการแสดง"}
    if len(name) > 80:
        return {"error": "ชื่อยาวเกินไป (ไม่เกิน 80 ตัวอักษร)"}
    db = acc_session()
    try:
        a = db.get(Account, uid)
        if not a:
            return {"error": "ไม่พบบัญชีผู้ใช้"}
        a.display_name = name
        db.commit()
        return {"name": name}
    finally:
        db.close()


def add_tenant_user(tenant_id, username, password, modules="", display_name="") -> dict:
    """ไอดีหลักเพิ่มไอดีย่อย (จำกัดตาม max_users) + กำหนดสิทธิ์งาน (CSV)"""
    from app.modules import modules_csv, parse_modules
    username = (username or "").strip()
    if not username:
        return {"error": "กรอกชื่อผู้ใช้"}
    _bad = password_problem(password)
    if _bad:
        return {"error": _bad}
    db = acc_session()
    try:
        t = db.query(Tenant).filter_by(id=tenant_id).first()
        if not t:
            return {"error": "ไม่พบโรงเรียน"}
        # บัญชีครู (งานวิชาการ · ผูก Person) ไม่นับในโควตา -> นับเฉพาะไอดีเจ้าหน้าที่
        billable = (db.query(Account)
                    .filter(Account.tenant_id == tenant_id, Account.person_id.is_(None),
                            Account.student_id.is_(None)).count())
        if billable >= (t.max_users or 4):
            return {"error": f"เกินจำนวนผู้ใช้สูงสุดของโรงเรียน ({t.max_users or 4} คน)"}
        if username_taken(db, username):
            return {"error": "ชื่อผู้ใช้นี้ถูกใช้แล้ว เลือกชื่ออื่น"}
        db.add(Account(tenant_id=tenant_id, username=username,
                       password_hash=hash_password(password), role="user",
                       display_name=(display_name or "").strip(), is_owner=False,
                       modules=modules_csv(parse_modules(modules)), verified=True))
        db.commit()
        return {"ok": True}
    finally:
        db.close()


import re as _re


def _tenant_code(tenant) -> str:
    """รหัสต่อท้ายไอดีครูของโรงเรียน: ใช้ที่ owner ตั้งไว้ (teacher_code) ก่อน ไม่งั้น fallback เป็น slug"""
    if tenant is None:
        return ""
    return ((tenant.teacher_code or tenant.slug or f"t{getattr(tenant, 'id', '')}") or "").strip()


def teacher_username(base, tenant) -> str:
    """ไอดีเข้าระบบของครู = ชื่อที่ตั้ง + รหัสต่อท้ายของโรงเรียน กันซ้ำข้ามโรงเรียน
    เช่น 'teacher1' + รหัส '104' -> 'teacher1.104'"""
    base = (base or "").strip().replace(" ", "")
    code = _tenant_code(tenant)
    return f"{base}.{code}" if base else ""


def normalize_teacher_code(code) -> str:
    """รหัสต่อท้าย: ตัวอักษร/ตัวเลข/ขีดกลางเท่านั้น ตัดช่องว่าง (ห้ามมีจุด = ตัวคั่น)"""
    return (code or "").strip().replace(" ", "")


def get_teacher_code(tenant_id):
    """รหัสต่อท้ายปัจจุบันของโรงเรียน (ที่ตั้งเอง) + fallback slug ถ้ายังไม่ตั้ง · คืน (code, is_custom)"""
    db = acc_session()
    try:
        t = db.query(Tenant).filter_by(id=tenant_id).first()
        if not t:
            return ("", False)
        return (_tenant_code(t), bool(t.teacher_code))
    finally:
        db.close()


def set_teacher_code(tenant_id, code) -> dict:
    """owner ตั้ง/แก้รหัสต่อท้ายไอดีครู - บังคับไม่ซ้ำกับโรงเรียนอื่น
    หมายเหตุ: ไอดีครูที่สร้างไปแล้วจะไม่เปลี่ยนตาม (คงใช้ของเดิมได้)"""
    code = normalize_teacher_code(code)
    if not code:
        return {"error": "กรอกรหัสต่อท้าย"}
    if not _re.fullmatch(r"[A-Za-z0-9-]{1,20}", code):
        return {"error": "รหัสต่อท้ายใช้ได้เฉพาะ ตัวอักษร/ตัวเลข/ขีดกลาง (ไม่เกิน 20 ตัว ห้ามเว้นวรรค)"}
    db = acc_session()
    try:
        # กันซ้ำกับโรงเรียนอื่น (ทั้ง teacher_code ที่ตั้งเอง และ slug ที่บางโรงเรียนใช้เป็น fallback)
        dup = (db.query(Tenant)
               .filter(Tenant.id != tenant_id,
                       (Tenant.teacher_code == code) | (Tenant.slug == code)).first())
        if dup:
            return {"error": "รหัสต่อท้ายนี้มีโรงเรียนอื่นใช้แล้ว กรุณาตั้งรหัสอื่น"}
        t = db.query(Tenant).filter_by(id=tenant_id).first()
        if not t:
            return {"error": "ไม่พบโรงเรียน"}
        t.teacher_code = code
        db.commit()
        return {"ok": True, "code": code}
    finally:
        db.close()


def add_teacher_account(tenant_id, person_id, username, password, display_name="") -> dict:
    """สร้างบัญชีครู (ผูกกับ Person.id ในโรงเรียน) - เข้าได้เฉพาะงานวิชาการ + สิทธิ์เฉพาะวิชา/ห้องตัวเอง
    ไอดีเข้าระบบจะเติมรหัสโรงเรียนต่อท้ายให้อัตโนมัติ กันซ้ำกับครูโรงเรียนอื่น (เช่น teacher1.rongrian-1)"""
    base = (username or "").strip().replace(" ", "")
    if not base:
        return {"error": "กรอกชื่อผู้ใช้"}
    _bad = password_problem(password)
    if _bad:
        return {"error": _bad}
    if not person_id:
        return {"error": "เลือกครูที่จะผูกกับบัญชีนี้"}
    db = acc_session()
    try:
        t = db.query(Tenant).filter_by(id=tenant_id).first()
        if not t:
            return {"error": "ไม่พบโรงเรียน"}
        # บัญชีครู (งานวิชาการ) ไม่จำกัดจำนวน - ยกเว้นจากโควตา max_users ของโรงเรียน
        if db.query(Account).filter_by(tenant_id=tenant_id, person_id=person_id).first():
            return {"error": "ครูคนนี้มีบัญชีอยู่แล้ว"}
        # ไอดี = ชื่อที่ตั้ง + รหัสโรงเรียน · เติมเลขต่อท้ายถ้าซ้ำภายในโรงเรียน (ครู 2 คนตั้งชื่อเดียวกัน)
        final = teacher_username(base, t)
        uname, n = final, 1
        while username_taken(db, uname):
            n += 1
            uname = f"{final}-{n}"
        db.add(Account(tenant_id=tenant_id, username=uname,
                       password_hash=hash_password(password), role="user",
                       display_name=(display_name or "").strip(), is_owner=False,
                       modules="academic", person_id=int(person_id), verified=True))
        db.commit()
        return {"ok": True, "username": uname}
    finally:
        db.close()


def list_teacher_accounts(tenant_id) -> list:
    """บัญชีครู (person_id ไม่ว่าง) ของโรงเรียน -> [{id, username, display_name, person_id, active}]"""
    db = acc_session()
    try:
        us = (db.query(Account)
              .filter(Account.tenant_id == tenant_id, Account.person_id.isnot(None))
              .order_by(Account.id).all())
        return [{"id": u.id, "username": u.username, "display_name": u.display_name or "",
                 "person_id": u.person_id, "active": bool(u.active)} for u in us]
    finally:
        db.close()


def set_user_modules(tenant_id, uid, modules) -> dict:
    """กำหนดงานที่ไอดีย่อยเข้าได้ (owner เห็นทุกงานอยู่แล้ว ไม่ต้องตั้ง)"""
    from app.modules import modules_csv, parse_modules
    db = acc_session()
    try:
        u = _own_user(db, tenant_id, uid)
        if not u:
            return {"error": "ไม่พบผู้ใช้"}
        if u.is_owner:
            return {"error": "ไอดีหลักเห็นทุกงานอยู่แล้ว"}
        u.modules = modules_csv(parse_modules(modules)); db.commit()
        return {"ok": True}
    finally:
        db.close()


def reset_user_password(tenant_id, uid, new_password) -> dict:
    db = acc_session()
    try:
        u = _own_user(db, tenant_id, uid)
        if not u:
            return {"error": "ไม่พบผู้ใช้"}
        _bad = password_problem(new_password)
        if _bad:
            return {"error": _bad}
        u.password_hash = hash_password(new_password); u.must_change_password = False
        db.commit()
        return {"ok": True}
    finally:
        db.close()


def toggle_user_active(tenant_id, uid) -> dict:
    db = acc_session()
    try:
        u = _own_user(db, tenant_id, uid)
        if not u:
            return {"error": "ไม่พบผู้ใช้"}
        if u.is_owner:
            return {"error": "ปิดใช้งานไอดีหลักไม่ได้"}
        u.active = not u.active; db.commit()
        return {"ok": True, "active": bool(u.active)}
    finally:
        db.close()


def toggle_user_director(tenant_id, uid) -> dict:
    """สลับสิทธิ์ ผอ./รองผอ. (อนุมัติแผนการสอน/ลา/ไปราชการ ขั้นสุดท้าย)"""
    db = acc_session()
    try:
        u = _own_user(db, tenant_id, uid)
        if not u:
            return {"error": "ไม่พบผู้ใช้"}
        u.is_director = not bool(getattr(u, "is_director", False)); db.commit()
        return {"ok": True, "is_director": bool(u.is_director)}
    finally:
        db.close()


def delete_tenant_user(tenant_id, uid) -> dict:
    db = acc_session()
    try:
        u = _own_user(db, tenant_id, uid)
        if not u:
            return {"error": "ไม่พบผู้ใช้"}
        if u.is_owner:
            return {"error": "ลบไอดีหลักไม่ได้"}
        db.delete(u); db.commit()
        return {"ok": True}
    finally:
        db.close()


# ===================== สร้างบัญชีจากคำขอ (B) + ทดลองใช้ฟรี (A) =====================
# ---------- สำรอง/กู้คืน "บัญชีผู้ใช้ของโรงเรียน" (ไปกับไฟล์สำรองของโรงเรียน) ----------
# ฟิลด์ที่เก็บลงไฟล์สำรอง · ตั้งใจไม่เก็บ role (กันไฟล์สำรองสร้างสิทธิ์ผู้ดูแลระบบ)
# และไม่เก็บอะไรที่เป็นของ Tenant (แพ็กเกจ/วันหมดอายุ/งานที่ซื้อ) เพราะกู้คืนไม่ได้ตามใจ
_ACC_BACKUP_FIELDS = [
    "username", "password_hash", "display_name", "active", "is_owner", "is_director",
    "modules", "person_id", "welcomed", "seen_modules", "must_change_password", "verified",
    "totp_secret", "totp_enabled", "totp_recovery",
]


def export_accounts(tenant_id) -> list:
    """รายชื่อบัญชีของโรงเรียนนี้ (สำหรับใส่ในไฟล์สำรอง) · รูปโปรไฟล์เก็บเป็น base64"""
    import base64
    db = acc_session()
    try:
        out = []
        for a in db.query(Account).filter_by(tenant_id=tenant_id).order_by(Account.id).all():
            row = {f: getattr(a, f, None) for f in _ACC_BACKUP_FIELDS}
            row["avatar_b64"] = base64.b64encode(a.avatar).decode() if a.avatar else ""
            out.append(row)
        return out
    finally:
        db.close()


def import_accounts(tenant_id, rows, keep_username: str = "") -> dict:
    """กู้คืนบัญชีผู้ใช้ของโรงเรียนนี้จากไฟล์สำรอง

    กติกาความปลอดภัย (ไฟล์สำรองเป็นไฟล์ที่ผู้ใช้อัปโหลดเอง จึงต้องกันไว้ทุกทาง):
      1) ทุกบัญชีถูกบังคับให้อยู่กับโรงเรียนที่กำลังล็อกอินเท่านั้น (tenant_id ปัจจุบัน)
      2) role เป็น "user" เสมอ -> ไฟล์สำรองสร้างผู้ดูแลระบบ (superadmin) ไม่ได้
      3) ชื่อผู้ใช้ที่เป็นของโรงเรียนอื่นอยู่แล้ว -> ข้าม (กันแย่งบัญชีคนอื่น)
      4) ไม่ลบบัญชีที่มีอยู่ตอนนี้แต่ไม่มีในไฟล์ (กันล็อกตัวเองออกจากระบบ)
      5) บัญชีที่กำลังใช้งานอยู่ (keep_username) จะไม่ถูกปิดใช้งาน/ถอดสิทธิ์เจ้าของ
      6) ไม่แตะข้อมูลแพ็กเกจ/วันหมดอายุ/งานที่ซื้อของโรงเรียน
      7) บัญชี "ใหม่" ที่ไม่ใช่บัญชีครู ต้องอยู่ในโควตา max_users เหมือนการเพิ่มผู้ใช้ปกติ
    """
    import base64
    added = updated = skipped = 0
    db = acc_session()
    try:
        t = db.query(Tenant).filter_by(id=tenant_id).first()
        quota = (t.max_users if t else 4) or 4
        billable = (db.query(Account)
                    .filter(Account.tenant_id == tenant_id, Account.person_id.is_(None),
                            Account.student_id.is_(None)).count())
        for r in (rows or []):
            if not isinstance(r, dict):
                skipped += 1
                continue
            uname = (r.get("username") or "").strip()
            pwh = (r.get("password_hash") or "").strip()
            if not uname or not pwh:
                skipped += 1
                continue
            acc = db.query(Account).filter_by(username=uname).first()
            if acc and acc.tenant_id != tenant_id:
                skipped += 1          # ชื่อผู้ใช้นี้เป็นของโรงเรียนอื่น - ห้ามเขียนทับ
                continue
            is_me = (uname == keep_username)
            if acc is None:
                # บัญชีใหม่ที่ไม่ใช่บัญชีครู -> ต้องไม่เกินโควตาผู้ใช้ของโรงเรียน
                if not r.get("person_id"):
                    if billable >= quota:
                        skipped += 1
                        continue
                    billable += 1
                acc = Account(username=uname, password_hash=pwh)
                db.add(acc)
                added += 1
            else:
                updated += 1
            acc.tenant_id = tenant_id
            acc.role = "user"
            acc.password_hash = pwh
            for f in _ACC_BACKUP_FIELDS:
                if f in ("username", "password_hash"):
                    continue
                if f in r:
                    setattr(acc, f, r.get(f))
            if is_me:                 # กันล็อกตัวเองออก
                acc.active = True
                acc.is_owner = True
            b64 = r.get("avatar_b64") or ""
            if b64:
                try:
                    acc.avatar = base64.b64decode(b64)
                except Exception:
                    pass
        db.commit()
    finally:
        db.close()
    return {"added": added, "updated": updated, "skipped": skipped}


def _slugify_acc(s: str) -> str:
    import re
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s or "school"


def _uniq_username(db, base: str) -> str:
    base = (base or "school")[:20]
    u, n = base, 1
    while username_taken(db, u):
        n += 1; u = f"{base}{n}"
    return u


def _uniq_slug(db, base: str) -> str:
    base = base or "school"
    s, n = base, 1
    while db.query(Tenant).filter_by(slug=s).first():
        n += 1; s = f"{base}-{n}"
    return s


def _gen_password(length: int = 8) -> str:
    import secrets, string
    alpha = string.ascii_lowercase + string.digits
    return "".join(secrets.choice(alpha) for _ in range(length))


def username_available(username: str) -> bool:
    db = acc_session()
    try:
        return not username_taken(db, username)
    finally:
        db.close()


import re as _re
_EMAIL_RE = _re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def account_by_email(email: str):
    """คืน dict บัญชี {uid, username, tenant_id, ...} จากอีเมล (username) หรือ None"""
    db = acc_session()
    try:
        a = find_account(db, email)
        if not a:
            return None
        return {"uid": a.id, "username": a.username, "tenant_id": a.tenant_id,
                "display_name": a.display_name, "must_change": bool(a.must_change_password)}
    finally:
        db.close()


TRIAL_DOC_LIMIT = 50   # ทดลองใช้: ออกเอกสารฟรีได้กี่ฉบับ (นับรวมทุกงาน)


def _registration_existing(account):
    if not account.verified and account.active and account.role != 'superadmin':
        return {'error': 'บัญชีนี้สมัครแล้วและกำลังรอยืนยันอีเมล', 'exists': True, 'pending_verify': True}
    return {'error': 'อีเมลนี้มีบัญชีอยู่แล้ว กรุณาเข้าสู่ระบบ หรือกดลืมรหัสผ่าน', 'exists': True}


POLICY_VERSION = "2569-09-01"      # ต้องตรงกับวันที่ปรับปรุงในหน้า /privacy


def record_policy_accept(tenant_id, ip: str = "") -> None:
    """บันทึกว่าโรงเรียนนี้ยอมรับนโยบายฉบับไหน เมื่อไหร่ จากไอพีใด
    (PDPA: ต้องพิสูจน์ได้ว่ามีการให้ความยินยอมจริง แค่มีป๊อปอัปให้กดไม่พอ)"""
    if not tenant_id:
        return
    db = acc_session()
    try:
        t = db.get(Tenant, tenant_id)
        if t:
            t.policy_accepted_at = datetime.now()
            t.policy_version = POLICY_VERSION
            t.policy_accept_ip = (ip or "")[:60]
            db.commit()
    except Exception:
        pass
    finally:
        db.close()


def registration_problem(email: str, password: str, school_name: str) -> str | None:
    """ตรวจเฉพาะสิ่งที่กรอก (ไม่แตะฐานข้อมูล) · หน้าสมัครเรียกก่อนนับจำนวนครั้ง คนกรอกผิดจะได้แก้แล้วส่งใหม่ได้ทันที"""
    if not _EMAIL_RE.match((email or "").strip()):
        return "อีเมลไม่ถูกต้อง"
    return password_problem(password) or (None if (school_name or "").strip() else "กรุณากรอกชื่อโรงเรียน")


def register_account(email: str, password: str, school_name: str,
                     contact_name: str = "", phone: str = "", trial_days: int = TRIAL_DAYS) -> dict:
    """ลงทะเบียน: อีเมล = ชื่อผู้ใช้, ตั้งรหัสเอง -> ทดลองใช้ TRIAL_DAYS วัน ไม่จำกัดจำนวนเอกสาร + auto-login
    อีเมลเดิมใช้เป็น username ตลอด (ต่ออายุก็อีเมลนี้) · คืน {uid, tenant_id, username, display_name} หรือ {error}"""
    from datetime import date, timedelta
    email = (email or "").strip().lower()
    school_name = (school_name or "").strip()
    _bad = registration_problem(email, password, school_name)
    if _bad:
        return {"error": _bad}
    db = acc_session()
    try:
        existing = next(iter(_accounts_named(db, email)), None)
        if existing:
            return _registration_existing(existing)
        slug = _uniq_slug(db, _slugify_acc(email.split("@")[0]))
    finally:
        db.close()
    # ทดลองใช้: เต็มระบบ 30 วัน (นับจากวันสมัคร) · ไม่จำกัดจำนวนเอกสาร
    from sqlalchemy.exc import IntegrityError
    try:
        tid = provision_tenant(school_name, slug, email, password,
                               expiry_date=date.today() + timedelta(days=TRIAL_DAYS),
                               max_users=4, must_change=False, plan="trial", docs_limit=0)
    except IntegrityError:
        # Another request may have created the account after our initial check.
        db = acc_session()
        try:
            existing = next(iter(_accounts_named(db, email)), None)
            if existing:
                return _registration_existing(existing)
        finally:
            db.close()
        raise
    import secrets
    # บังคับยืนยันอีเมลเสมอ (fail-closed): บัญชีใหม่ต้องยืนยันอีเมลก่อนเข้าใช้งาน
    token = secrets.token_urlsafe(24)
    db = acc_session()
    try:
        acc = db.query(Account).filter_by(username=email).first()
        acc.verified = False
        acc.verify_token = token
        db.add(Lead(kind="trial", school_name=school_name, contact_name=contact_name.strip(),
                    email=email, phone=phone.strip(), tenant_id=tid,
                    login_user=email, status="ทดลองใช้"))
        db.commit()
        return {"uid": acc.id, "tenant_id": tid, "username": email, "display_name": school_name,
                "needs_verify": True, "verify_token": token, "email": email}
    finally:
        db.close()


def verify_email(token: str) -> dict | None:
    """ยืนยันอีเมลจากโทเคน -> เปิดใช้งานบัญชี คืนข้อมูลบัญชี (สำหรับ auto-login) หรือ None"""
    token = (token or "").strip()
    if not token:
        return None
    db = acc_session()
    try:
        a = db.query(Account).filter_by(verify_token=token).first()
        if not a:
            return None
        a.verified = True
        a.verify_token = ""
        db.commit()
        return {"uid": a.id, "username": a.username, "role": a.role,
                "tenant_id": a.tenant_id, "display_name": a.display_name}
    finally:
        db.close()


def new_verify_token(email: str) -> str | None:
    """ออกโทเคนยืนยันใหม่ (สำหรับส่งอีเมลซ้ำ) คืนโทเคน หรือ None ถ้าไม่พบ/ยืนยันแล้ว"""
    import secrets
    db = acc_session()
    try:
        a = find_account(db, email)
        if not a or a.verified:
            return None
        a.verify_token = secrets.token_urlsafe(24)
        db.commit()
        return a.verify_token
    finally:
        db.close()


def create_reset_token(email: str) -> str | None:
    """ออกโทเคนรีเซ็ตรหัสผ่าน (อายุ 1 ชม.) คืนโทเคน หรือ None ถ้าไม่พบอีเมล/บัญชีถูกระงับ"""
    import secrets
    from datetime import timedelta
    db = acc_session()
    try:
        a = find_account(db, email)
        if not a or not a.active:
            return None
        a.reset_token = secrets.token_urlsafe(24)
        a.reset_expires = datetime.now() + timedelta(hours=1)
        db.commit()
        return a.reset_token
    finally:
        db.close()


def account_by_reset_token(token: str):
    """ตรวจโทเคนรีเซ็ต -> คืน {uid, username} ถ้ายังไม่หมดอายุ หรือ None"""
    token = (token or "").strip()
    if not token:
        return None
    db = acc_session()
    try:
        a = db.query(Account).filter_by(reset_token=token).first()
        if not a or not a.reset_expires or a.reset_expires < datetime.now():
            return None
        return {"uid": a.id, "username": a.username}
    finally:
        db.close()


def reset_password_with_token(token: str, new_password: str) -> dict:
    """ตั้งรหัสผ่านใหม่จากโทเคนรีเซ็ต -> {ok, username} หรือ {error}
    ผู้ที่รีเซ็ตได้ = เข้าถึงอีเมลจริง จึงถือว่ายืนยันอีเมลแล้วด้วย"""
    token = (token or "").strip()
    _bad = password_problem(new_password)
    if _bad:
        return {"error": _bad}
    db = acc_session()
    try:
        a = db.query(Account).filter_by(reset_token=token).first()
        if not a or not a.reset_expires or a.reset_expires < datetime.now():
            return {"error": "ลิงก์รีเซ็ตหมดอายุหรือไม่ถูกต้อง กรุณาขอลิงก์ใหม่"}
        a.password_hash = hash_password(new_password)
        a.reset_token = ""
        a.reset_expires = None
        a.must_change_password = False
        a.verified = True
        db.commit()
        return {"ok": True, "username": a.username}
    finally:
        db.close()


def renew_lead(lead_id: int, days: int | None = None) -> dict | None:
    """(B) อนุมัติคำสั่งซื้อ -> ต่ออายุบัญชีเดิมของลูกค้า +days (ไม่สร้างบัญชีใหม่ ใช้อีเมลเดิม)
    หา tenant จาก lead.tenant_id ก่อน ถ้าไม่มีลองจับคู่จากอีเมล · คืน {username, tenant_id, expiry} หรือ {error}"""
    from datetime import date, timedelta
    db = acc_session()
    try:
        lead = db.get(Lead, lead_id)
        if not lead:
            return None
        if days is None:                       # แพ็กเกจหลายปี: ต่ออายุ 365 x ปี
            days = 365 * (lead.years if lead.years in (1, 3, 5) else 1)
        tid = lead.tenant_id
        email = (lead.email or "").strip().lower()
        if not tid and email:
            a = find_account(db, email)
            tid = a.tenant_id if a else None
        if not tid:
            return {"error": "คำสั่งซื้อนี้ไม่ได้ผูกกับบัญชี - ลูกค้าต้องลงทะเบียน/เข้าสู่ระบบก่อนสั่งซื้อ"}
        t = db.get(Tenant, tid)
        if not t:
            return {"error": "ไม่พบบัญชีโรงเรียน"}
        # สิทธิ์งานที่ซื้อ (lead เก่าที่ยังไม่มีคอลัมน์ modules -> แกะจากข้อความ packages)
        bought = parse_modules(lead.modules) or modules_from_label(lead.packages)
        owned = parse_modules(t.modules)
        if t.plan == 'trial' and not t.trial_expiry_date:
            t.trial_expiry_date = t.expiry_date or (t.created_at.date() + timedelta(days=TRIAL_DAYS))
        # Model B: "ซื้อเพิ่มกลางรอบ" (co-term) = สมาชิกที่ยังไม่หมดอายุ + งานที่ซื้อเป็นงานใหม่ล้วน
        #   -> เพิ่มงานให้หมดอายุพร้อมของเดิม ไม่ขยับวันหมดอายุ
        # อื่น ๆ (ทดลอง/หมดอายุ/ต่ออายุงานเดิม) = ต่ออายุ +days ตามปกติ
        is_addon = (t.plan == "member" and t.expiry_date and t.expiry_date >= date.today()
                    and bought and bought.isdisjoint(owned))
        if not is_addon:
            base = t.expiry_date if (t.expiry_date and t.expiry_date >= date.today()) else date.today()
            t.expiry_date = base + timedelta(days=days)
        t.active = True
        t.plan = "member"          # อัปเกรดจากทดลองใช้ -> สมาชิก
        if bought:
            t.modules = modules_csv(owned | bought)

        # โควตาทดลอง: ล้างเฉพาะเมื่อซื้อครบทุกงานแล้ว
        # ถ้าซื้อบางงาน ต้องคงโควตาที่เหลือไว้ให้ใช้กับงานที่ยังไม่ได้ซื้อ -
        # การซื้องานแรกต้องเป็นการอัปเกรดล้วน ๆ ห้ามริบสิทธิ์ทดลองของงานที่เหลือ
        if parse_modules(t.modules) == set(MODULE_KEYS):
            t.docs_limit = 0       # ซื้อครบ: ออกเอกสารไม่จำกัดทุกงาน
        acc = db.query(Account).filter_by(tenant_id=tid).first()
        lead.tenant_id = tid
        lead.login_user = acc.username if acc else email
        lead.status = "ต่ออายุแล้ว"
        db.commit()
        return {"tenant_id": tid, "username": lead.login_user, "expiry": t.expiry_date.isoformat()}
    finally:
        db.close()


# ===================== bootstrap ตอนเริ่มระบบ =====================
def get_secret_key() -> str:
    """คีย์เซ็นคุกกี้ session (เก็บไฟล์ data/secret.key สร้างครั้งเดียว)"""
    p = get_data_dir() / "secret.key"
    if p.exists():
        return p.read_text(encoding="utf-8").strip()
    key = secrets.token_hex(32)
    p.write_text(key, encoding="utf-8")
    return key


def _log(*parts) -> None:
    """พิมพ์ข้อความลง log โดยไม่ทำให้โปรแกรมล้มถ้าคอนโซลไม่รองรับภาษาไทย

    ข้อความ log ต้องไม่ทำให้ระบบเปิดไม่ขึ้นเด็ดขาด (บางเครื่องคอนโซลเป็น cp1252
    พอพิมพ์ภาษาไทยจะโยน UnicodeEncodeError ตั้งแต่ตอน bootstrap)
    """
    text = " ".join(str(p) for p in parts)
    try:
        print(text)
    except UnicodeEncodeError:
        import sys
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        print(text.encode(enc, "replace").decode(enc, "replace"))


def _restore_if_truly_empty() -> None:
    """กู้คืนจากคลาวด์ตอนเปิดเครื่อง เฉพาะกรณีดิสก์ว่างเปล่าจริง ๆ เท่านั้น

    ทำไมต้องระวังขนาดนี้
      ท่านี้มีไว้สำหรับโฮสต์แบบดิสก์ชั่วคราว (ไฟล์หายทุกครั้งที่ deploy)
      แต่บนเซิร์ฟเวอร์ที่ดิสก์อยู่ถาวร ถ้า accounts.db หายไปชั่วคราวด้วยเหตุอื่น
      (ดิสก์ยังไม่ mount ตอนบูต · ไฟล์ถูกย้าย · สคริปต์ deploy เผลอลบ)
      แล้วระบบดึงไฟล์สำรองเก่ามาทับ โรงเรียนที่สมัครหลังเวลาสำรองจะหายทั้งแถว
      ทั้งที่โฟลเดอร์ข้อมูลยังอยู่บนดิสก์ และไม่มีร่องรอยใน audit log เลย
      (เพราะ audit log อยู่ในไฟล์ accounts.db ที่ถูกทับไปแล้วเหมือนกัน)

    กติกาใหม่
      1) มีโฟลเดอร์ข้อมูลโรงเรียนอยู่แล้ว = ดิสก์มีข้อมูลสด -> ไม่กู้คืนเด็ดขาด
         ให้คนตรวจเองว่าทำไม accounts.db หาย ดีกว่าย้อนข้อมูลทับเงียบ ๆ
      2) เปิดใช้ท่านี้ต้องตั้ง DDOC_RESTORE_ON_EMPTY=1 ไว้ชัดเจน
    """
    import os
    data_dir = get_data_dir()
    if (data_dir / "accounts.db").exists():
        return

    schools = data_dir / "schools"
    existing = [p for p in schools.iterdir()
                if p.is_dir() and p.name.isdigit()] if schools.exists() else []
    if existing:
        _log("=" * 70)
        _log("[Easy Ekkasan] *** ไม่พบไฟล์ accounts.db แต่มีข้อมูลโรงเรียนอยู่บนดิสก์ "
              f"{len(existing)} แห่ง ***")
        _log("  ไม่กู้คืนจากคลาวด์ให้อัตโนมัติ เพราะจะทับข้อมูลที่ใหม่กว่า")
        _log("  โปรดตรวจว่าทำไมไฟล์หาย (ดิสก์ยังไม่ mount? สคริปต์ deploy ลบ?)")
        _log("  ถ้าตั้งใจจะกู้คืนจริง ให้กู้ด้วยมือ แล้วตรวจจำนวนโรงเรียนก่อนเปิดใช้งาน")
        _log("=" * 70)
        return

    if os.environ.get("DDOC_RESTORE_ON_EMPTY") != "1":
        _log("[Easy Ekkasan] ดิสก์ว่าง และไม่ได้ตั้ง DDOC_RESTORE_ON_EMPTY=1 "
              "-> เริ่มต้นใหม่ ไม่ดึงไฟล์สำรองมาทับ")
        return

    try:
        from app.services.backup import restore_latest_from_s3
        restore_latest_from_s3()
    except Exception as e:      # noqa: BLE001
        _log("[Easy Ekkasan] กู้คืนจากคลาวด์ตอนเปิดไม่สำเร็จ:", e)


def bootstrap():
    """เริ่มระบบ: สร้าง accounts.db, superadmin เริ่มต้น, และย้ายข้อมูลเดิม (ถ้ามี) เป็นโรงเรียนแรก"""
    _restore_if_truly_empty()
    _ensure_engine()
    db = acc_session()
    try:
        # 1) superadmin เริ่มต้น (ผู้ขาย) - เปลี่ยนรหัสได้ภายหลัง
        if not db.query(Account).filter_by(role="superadmin").first():
            su = os.environ.get("DDOC_SUPERADMIN", "admin")
            sp = os.environ.get("DDOC_SUPERADMIN_PW", "admin123")
            db.add(Account(username=su, password_hash=hash_password(sp),
                           role="superadmin", display_name="ผู้ดูแลระบบ",
                           must_change_password=True))
            db.commit()
            print(f"[Easy Ekkasan] สร้าง superadmin เริ่มต้น: {su} / {sp}  (โปรดเปลี่ยนรหัสผ่าน)")

        has_tenant = db.query(Tenant).first() is not None
    finally:
        db.close()

    # 2) ย้ายฐานข้อมูลเดิม (data/school.db) เป็นโรงเรียนแรก (ครั้งเดียว)
    if not has_tenant:
        _migrate_legacy_db()

    # 3) ตั้ง baseline ของระบบสำรอง = สถานะตอนเปิดเครื่อง
    #    -> ตัวจับเวลาจะอัปขึ้นคลาวด์ "เฉพาะเมื่อข้อมูลเปลี่ยนหลังจากนี้" (ประหยัด bandwidth)
    try:
        from app.services.backup import mark_synced
        mark_synced()
    except Exception:
        pass


def _migrate_legacy_db():
    """ถ้ามี data/school.db เดิม -> สร้างโรงเรียนแรกแล้วย้ายไฟล์เข้า data/schools/<id>/
    ถ้าไม่มีข้อมูลเดิม (deploy ใหม่บนคลาวด์) -> ไม่สร้างอะไร ให้ superadmin สร้างโรงเรียนเองผ่านคอนโซล"""
    from app.tenancy import school_db_path, ensure_school_db
    legacy = get_data_dir() / "school.db"
    if not legacy.exists():
        return
    name = "โรงเรียนของฉัน"
    if legacy.exists():
        # อ่านชื่อโรงเรียนจาก DB เดิม (ถ้าอ่านได้)
        try:
            eng = create_engine(f"sqlite:///{legacy}", connect_args={"check_same_thread": False})
            with eng.connect() as c:
                row = c.exec_driver_sql("SELECT name FROM school LIMIT 1").fetchone()
                if row and row[0]:
                    name = row[0]
            eng.dispose()
        except Exception:
            pass

    db = acc_session()
    try:
        t = Tenant(name=name, slug="rongrian-1", max_users=4)
        db.add(t); db.flush()
        db.add(Account(tenant_id=t.id, username="school", password_hash=hash_password("school123"),
                       role="user", display_name=name, must_change_password=True))
        db.commit()
        tid = t.id
    finally:
        db.close()

    dest = school_db_path(tid)
    if legacy.exists() and not dest.exists():
        shutil.copy2(legacy, dest)              # คัดลอกข้อมูลเดิมเข้าโรงเรียนแรก
        print(f"[Easy Ekkasan] ย้ายข้อมูลเดิมเป็นโรงเรียน '{name}' (id={tid})")
    ensure_school_db(tid)
    print(f"[Easy Ekkasan] โรงเรียนแรก: ผู้ใช้ school / school123  (โปรดเปลี่ยนรหัสผ่าน)")


# ===================== ประกาศแจ้งปิดปรับปรุงระบบ =====================
def active_notice():
    """ประกาศที่ยังไม่พ้นกำหนด (ล่าสุดอันเดียว) · คืน dict ให้เทมเพลตใช้ หรือ None"""
    from app.thai_utils import thai_now
    from datetime import timezone, timedelta
    from sqlalchemy import or_, case
    db = acc_session()
    try:
        now = thai_now().replace(tzinfo=None)
        n = (db.query(MaintenanceNotice)
             .filter(MaintenanceNotice.active.is_(True), MaintenanceNotice.end_at >= now)
             .filter(or_(MaintenanceNotice.display_after.is_(None), MaintenanceNotice.display_after <= now))
             .filter(or_(MaintenanceNotice.display_mode.is_(None),
                         MaintenanceNotice.display_mode != 'popup', MaintenanceNotice.start_at <= now))
             .order_by(case((or_(MaintenanceNotice.kind.is_(None), MaintenanceNotice.kind.in_(['','maint'])), 0), else_=1),
                       case((or_(MaintenanceNotice.kind.is_(None), MaintenanceNotice.kind.in_(['','maint'])), MaintenanceNotice.start_at), else_=None),
                       MaintenanceNotice.created_at.desc(), MaintenanceNotice.id.desc()).first())
        if not n:
            return None
        # ตั้งชื่อ lines ไม่ใช่ items เพราะ Jinja เรียก dict.items เป็นเมธอดของ dict
        # key = คีย์จำว่า "กดรับทราบแล้ว" ต้องผูกเวลาที่สร้างด้วย เพราะ SQLite เอา id เดิม
        # กลับมาใช้ซ้ำหลังลบแถว ถ้าใช้แค่ id ประกาศใหม่จะถูกซ่อนตามของเก่าที่เคยกดรับทราบ
        stamp = int((n.created_at or n.start_at).timestamp() * 1_000_000)
        return {"id": n.id, "key": f"{n.id}_{stamp}", "title": n.title,
                "start_at": n.start_at, "end_at": n.end_at,
                "lines": n.lines(), "entries": n.entries(), "note": n.note, "k": notice_kind(n.kind),
                "when": notice_when(n), "display_mode": n.display_mode or "inline",
                "image_url": n.image_url or "", "cta_label": n.cta_label or "", "cta_href": n.cta_href or "",
                "expires_ms": int(n.end_at.replace(tzinfo=timezone(timedelta(hours=7))).timestamp() * 1000)}
    except Exception as e:      # noqa: BLE001
        print("[notice] อ่านประกาศไม่สำเร็จ:", e)
        return None
    finally:
        db.close()


def owner_emails(with_skipped: bool = False):
    """อีเมลไอดีหลักของทุกโรงเรียนที่ยังใช้งานอยู่ (ไม่ส่งซ้ำอีเมลเดียวกัน)

    ไอดีล็อกอินของบัญชีที่สมัครเองคืออีเมล · บัญชีที่แอดมินตั้งให้อาจเป็นชื่อธรรมดา
    ซึ่งส่งอีเมลไม่ได้ จึงข้ามไว้ · with_skipped=True คืน (รายชื่อ, ที่ส่งไม่ได้) ด้วย
    """
    db = acc_session()
    try:
        rows = (db.query(Account.username, Tenant.name)
                .join(Tenant, Account.tenant_id == Tenant.id)
                .filter(Account.is_owner.is_(True), Account.active.is_(True),
                        Tenant.active.is_(True), Tenant.plan != "sandbox").all())
        out, seen, skipped = [], set(), []
        for username, school in rows:
            addr = (username or "").strip()      # ไอดีล็อกอิน = อีเมลที่สมัครไว้
            if "@" not in addr:
                skipped.append(school or addr)
                continue
            if addr.lower() in seen:
                continue
            seen.add(addr.lower())
            out.append({"email": addr, "school": school or ""})
        return (out, skipped) if with_skipped else out
    finally:
        db.close()



# ---------------- บัญชีนักเรียน (ดูข้อมูลตัวเองอย่างเดียว) ----------------
import re
def student_portal_allowed(tenant_id) -> bool:
    """เปิดบัญชีนักเรียนได้ทุกโรงเรียนที่จ่ายเงินแล้ว (สมาชิก) ไม่ต้องซื้องานวิชาการ
    (ไม่มีงานวิชาการ นักเรียนเห็นคะแนนความประพฤติและเงินออม)"""
    if not tenant_id:
        return False
    db = acc_session()
    try:
        t = db.get(Tenant, tenant_id)
        return bool(t and t.active and (t.plan or "member") == "member")
    finally:
        db.close()


def _student_pw() -> str:
    import secrets
    return "".join(secrets.choice("23456789") for _ in range(6))


def student_must_change(level) -> bool:
    """บังคับเปลี่ยนรหัสครั้งแรกตั้งแต่ ป.4 ขึ้นไป และมัธยมทุกชั้น"""
    lv = (level or "").replace(" ", "")
    if lv.startswith("ม"):
        return True
    m = re.match(r"ป\.?(\d+)", lv)
    return bool(m and int(m.group(1)) >= 4)


def student_accounts(tenant_id) -> dict:
    """{student_id: {id, username, active}} ของโรงเรียนนี้"""
    db = acc_session()
    try:
        us = db.query(Account).filter(Account.tenant_id == tenant_id, Account.student_id.isnot(None)).all()
        return {u.student_id: {"id": u.id, "username": u.username, "active": bool(u.active)} for u in us}
    finally:
        db.close()


def create_student_accounts(tenant_id, students) -> list:
    """สร้างบัญชีให้นักเรียนที่ยังไม่มี · students = [{student_id, student_no, name, level}]
    คืน [{student_id, name, username, password}] (รหัสผ่านเห็นครั้งเดียวตอนนี้ ไว้พิมพ์บัตร)
    ไม่นับรวมโควตาผู้ใช้ของโรงเรียน"""
    out = []
    db = acc_session()
    try:
        t = db.get(Tenant, tenant_id)
        if not t:
            return out
        have = {u.student_id for u in db.query(Account).filter(
            Account.tenant_id == tenant_id, Account.student_id.isnot(None)).all()}
        for st in students:
            sid = int(st["student_id"])
            if sid in have:
                continue
            base = re.sub(r"[^0-9A-Za-z-]", "", str(st.get("student_no") or "")) or f"s{sid}"
            final = teacher_username(base, t)
            uname, n = final, 1
            while username_taken(db, uname):
                n += 1
                uname = f"{final}-{n}"
            pw = _student_pw()
            db.add(Account(tenant_id=tenant_id, username=uname, password_hash=hash_password(pw),
                           role="student", display_name=(st.get("name") or "").strip(), is_owner=False,
                           modules="", student_id=sid, verified=True,
                           must_change_password=student_must_change(st.get("level"))))
            have.add(sid)
            out.append({"student_id": sid, "name": st.get("name") or "", "username": uname, "password": pw})
        db.commit()
        return out
    finally:
        db.close()


def reset_student_password(tenant_id, student_id, level="") -> dict | None:
    """ครูรีเซ็ตรหัสนักเรียน -> รหัสสุ่มใหม่ (คืนไว้พิมพ์บัตร) · กันข้ามโรงเรียน"""
    db = acc_session()
    try:
        u = db.query(Account).filter_by(tenant_id=tenant_id, student_id=int(student_id)).first()
        if not u:
            return None
        pw = _student_pw()
        u.password_hash = hash_password(pw)
        u.must_change_password = student_must_change(level)
        u.active = True
        db.commit()
        return {"student_id": u.student_id, "name": u.display_name, "username": u.username, "password": pw}
    finally:
        db.close()


def set_student_active(tenant_id, student_id, active: bool) -> bool:
    db = acc_session()
    try:
        u = db.query(Account).filter_by(tenant_id=tenant_id, student_id=int(student_id)).first()
        if not u:
            return False
        u.active = bool(active)
        db.commit()
        return True
    finally:
        db.close()
