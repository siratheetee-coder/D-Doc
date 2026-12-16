"""
database.py
-----------
จุดเชื่อมต่อฐานข้อมูล SQLite ด้วย SQLAlchemy

โหมด multi-tenant: **1 โรงเรียน = 1 ไฟล์ฐานข้อมูล** (data/schools/<id>/school.db)
- ตัวเลือก engine/session ต่อโรงเรียนอยู่ใน app/tenancy.py
- get_db() เลือกฐานข้อมูลตามโรงเรียนที่ล็อกอิน (current_school_id)
- ฐานข้อมูลกลาง (บัญชีผู้ใช้/โรงเรียน) อยู่ใน app/accounts.py

โมเดลและ migration เดิมใช้ต่อได้ทั้งหมด เพราะภายในแต่ละ DB ยังเป็น "โรงเรียนเดียว"
"""
from pathlib import Path
import sys
import shutil
from datetime import datetime

from sqlalchemy.orm import declarative_base


def get_data_dir() -> Path:
    """โฟลเดอร์เก็บข้อมูล (data/) - รากโปรเจกต์ หรือข้าง ๆ .exe เมื่อแพ็กแล้ว"""
    if getattr(sys, "frozen", False):
        base = Path(sys.executable).parent
    else:
        base = Path(__file__).resolve().parent.parent
    data_dir = base / "data"
    data_dir.mkdir(exist_ok=True)
    return data_dir


# Base = คลาสแม่ของทุกตารางในไฟล์ models.py (ใช้ร่วมทุกโรงเรียน)
Base = declarative_base()


# รายการเพิ่มคอลัมน์ใหม่บน DB เก่า (ปลอดภัย: ข้ามถ้ามีอยู่แล้ว)
MIGRATIONS = [
    ("lunch_installment", "calendar_dates", "TEXT"),
    ("lunch_hire_round", "calendar_dates", "TEXT"),
    ("procurement", "staff_snapshot", "TEXT DEFAULT ''"),
    ("disburse_memo", "staff_snapshot", "TEXT DEFAULT ''"),
    ("money_loan", "staff_snapshot", "TEXT DEFAULT ''"),
    ("bank_recon", "staff_snapshot", "TEXT DEFAULT ''"),
    ("revenue_remit", "staff_snapshot", "TEXT DEFAULT ''"),

    ("acad_eval", "days_open_manual", "BOOLEAN DEFAULT 0"),
    ("acad_class_month", "days_open_manual", "BOOLEAN DEFAULT 0"),
    ("procurement_item", "spec", "TEXT DEFAULT ''"),
    ("procurement", "objective", "TEXT DEFAULT ''"),
    ("procurement", "quote_valid_days", "INTEGER DEFAULT 30"),
    ("procurement", "warranty_text", "VARCHAR DEFAULT '1 ปี'"),
    ("procurement", "fix_days", "INTEGER DEFAULT 7"),
    ("procurement", "price_ref", "FLOAT DEFAULT 0"),
    ("procurement", "budget_memo_on", "BOOLEAN DEFAULT 0"),
    ("procurement", "budget_memo_no", "VARCHAR DEFAULT ''"),
    ("procurement", "budget_owner", "VARCHAR DEFAULT ''"),
    ("procurement", "budget_activity_date", "DATETIME"),
    ("procurement", "budget_extra", "TEXT DEFAULT ''"),
    ("procurement_item", "cost_type", "VARCHAR DEFAULT ''"),
    ("school", "delegation_cmd_no", "VARCHAR DEFAULT ''"),
    ("school", "delegation_cmd_date", "DATETIME"),
    ("field_trip", "schedule", "TEXT DEFAULT ''"),
    ("field_trip", "controller_name", "VARCHAR DEFAULT ''"),
    ("field_trip", "controller_pos", "VARCHAR DEFAULT ''"),
    ("field_trip", "loan_id", "INTEGER"),
    ("field_trip_cost", "kind", "VARCHAR DEFAULT 'other'"),
    ("field_trip_cost", "pay_method", "VARCHAR DEFAULT 'procure'"),
    ("field_trip_cost", "vendor_id", "INTEGER"),
    ("field_trip_cost", "procurement_id", "INTEGER"),
    ("textbook_purchase", "vendor_name", "VARCHAR DEFAULT ''"),
    ("textbook_purchase", "procurement_id", "INTEGER"),
    ("textbook_purchase", "contact_phone", "VARCHAR DEFAULT ''"),
    ("textbook", "selection_key", "VARCHAR"),
    ("textbook_purchase", "selection_items", "TEXT"),
    ("textbook_purchase", "sync_log", "TEXT"),
    ("finance_txn", "due_date", "DATETIME"),
    ("finance_txn", "refund_date", "DATETIME"),
    ("check_payment", "pay_method", "VARCHAR DEFAULT 'โอน'"),
    ("check_payment", "cleared_date", "DATETIME"),
    ("bank_recon", "other_side", "VARCHAR DEFAULT 'bank'"),
    ("textbook_purchase", "memo_no", "VARCHAR DEFAULT ''"),
    ("textbook_purchase", "memo_date", "DATETIME"),
    ("textbook_purchase", "order_no", "VARCHAR DEFAULT ''"),
    ("textbook_purchase", "order_date", "DATETIME"),
    ("textbook_purchase", "announce_no", "VARCHAR DEFAULT ''"),
    ("textbook_purchase", "announce_date", "DATETIME"),
    ("textbook_purchase", "invite_no", "VARCHAR DEFAULT ''"),
    ("textbook_purchase", "invite_date", "DATETIME"),
    ("textbook_purchase", "meet_date", "DATETIME"),
    ("textbook_purchase", "meet_time", "VARCHAR DEFAULT ''"),
    ("textbook_purchase", "meet_place", "VARCHAR DEFAULT ''"),
    ("textbook_purchase", "rates", "TEXT DEFAULT ''"),
    ("textbook_purchase", "boards", "TEXT DEFAULT ''"),
    ("textbook_purchase", "parties", "TEXT DEFAULT ''"),
    ("textbook_purchase", "academic_head", "VARCHAR DEFAULT ''"),
    ("textbook_purchase", "recorder", "VARCHAR DEFAULT ''"),
    ("textbook", "room", "VARCHAR DEFAULT ''"),
    ("requisition", "for_level", "VARCHAR DEFAULT ''"),
    ("requisition", "for_room", "VARCHAR DEFAULT ''"),
    ("requisition", "year", "INTEGER"),
    ("material_item", "category", "VARCHAR DEFAULT ''"),
    ("material_item", "book_id", "INTEGER"),
    ("procurement", "spec_cmd_no", "VARCHAR DEFAULT ''"),
    ("procurement", "spec_cmd_date", "DATETIME"),
    ("procurement", "winner_date", "DATETIME"),
    ("procurement", "purchase_cmd_no", "VARCHAR DEFAULT ''"),
    ("procurement", "purchase_cmd_date", "DATETIME"),
    ("school", "director_email", "VARCHAR DEFAULT ''"),
    ("school", "approval_on", "BOOLEAN DEFAULT 0"),
    ("school", "student_portal", "BOOLEAN DEFAULT 0"),
    ("approval", "acting", "BOOLEAN DEFAULT 0"),
    ("approval", "sent_uid", "INTEGER"),
    ("approval", "result_read_at", "DATETIME"),
    ("project_report", "memo_body", "TEXT DEFAULT ''"),
    ("project_report", "preface", "TEXT DEFAULT ''"),
    ("project_report", "summary_note", "TEXT DEFAULT ''"),
    ("project_report", "expected", "TEXT DEFAULT ''"),
    ("project_report", "steps_items", "TEXT DEFAULT ''"),
    ("project_report", "budget_items", "TEXT DEFAULT ''"),
    ("project_report", "eval_items", "TEXT DEFAULT ''"),
    ("project_report", "survey_items", "TEXT DEFAULT ''"),
    ("project_report", "obj_results", "TEXT DEFAULT ''"),
    ("certificate_batch", "cert_no_on",     "INTEGER DEFAULT 0"),
    ("certificate_batch", "cert_no_prefix", "VARCHAR DEFAULT ''"),
    ("certificate_batch", "cert_no_x",      "FLOAT DEFAULT 50.0"),
    ("certificate_batch", "cert_no_y",      "FLOAT DEFAULT 85.0"),
    ("certificate_batch", "cert_no_size",   "INTEGER DEFAULT 26"),
    ("certificate_batch", "name_font",      "VARCHAR DEFAULT 'semi'"),
    ("certificate_batch", "name_align",     "VARCHAR DEFAULT 'center'"),
    ("vendor",      "owner_name",       "VARCHAR DEFAULT ''"),
    ("procurement", "spec_memo_date",   "DATETIME"),
    ("procurement", "result_memo_date", "DATETIME"),
    ("procurement", "command_date",     "DATETIME"),
    ("procurement", "delivery_date",    "DATETIME"),
    ("project",     "budget",           "FLOAT DEFAULT 0"),
    ("project",     "budget_note",      "VARCHAR DEFAULT ''"),
    ("incoming_letter", "calendar_year", "INTEGER"),
    ("incoming_letter", "file_path",    "VARCHAR DEFAULT ''"),
    ("incoming_letter", "route_status",   "VARCHAR DEFAULT ''"),
    ("incoming_letter", "route_note",     "TEXT DEFAULT ''"),
    ("incoming_letter", "director_order", "TEXT DEFAULT ''"),
    ("incoming_letter", "director_name",  "VARCHAR DEFAULT ''"),
    ("incoming_letter", "director_sig",   "VARCHAR DEFAULT ''"),
    ("incoming_letter", "director_at",    "DATETIME"),
    ("incoming_letter", "sent_at",        "DATETIME"),
    ("incoming_letter", "route_by",       "VARCHAR DEFAULT ''"),
    ("incoming_letter", "route_sig",      "VARCHAR DEFAULT ''"),
    ("incoming_letter", "route_at",       "DATETIME"),
    ("procurement",     "file_path",    "VARCHAR DEFAULT ''"),
    ("school",          "ai_api_key",   "VARCHAR DEFAULT ''"),
    ("finance_txn",     "item_id",      "INTEGER"),
    ("receipt",         "txn_id",       "INTEGER"),
    ("finance_account", "deposit_type", "VARCHAR DEFAULT 'bank'"),
    ("account_item",    "opening_balance", "FLOAT DEFAULT 0"),
    ("account_item",    "deposit_type", "VARCHAR DEFAULT 'bank'"),
    ("disburse_memo",   "vat",          "FLOAT DEFAULT 0"),
    ("disburse_memo",   "wht",          "FLOAT DEFAULT 0"),
    ("disburse_memo",   "fine",         "FLOAT DEFAULT 0"),
    ("disburse_memo",   "travel_request_id", "INTEGER"),
    ("disburse_memo",   "activity_id",  "INTEGER"),
    ("procurement",     "activity_id",  "INTEGER"),
    ("material_item",   "max_stock",    "FLOAT DEFAULT 0"),
    ("material_item",   "spec",         "VARCHAR DEFAULT ''"),
    ("material_item",   "code",         "VARCHAR DEFAULT ''"),
    ("material_item",   "location",     "VARCHAR DEFAULT ''"),
    ("material_txn",    "party",        "VARCHAR DEFAULT ''"),
    ("material_txn",    "project_id",   "INTEGER"),
    ("money_loan",      "project_id",   "INTEGER"),
    ("money_loan",      "item_id",      "INTEGER"),
    ("money_loan",      "activity_id",  "INTEGER"),
    ("finance_txn",     "remark",       "VARCHAR DEFAULT ''"),
    ("finance_txn",     "place",        "VARCHAR DEFAULT ''"),
    ("account_opening", "places",       "VARCHAR DEFAULT ''"),
    ("disburse_memo",   "proc_kind",    "VARCHAR DEFAULT 'จัดซื้อ'"),
    ("school", "finance_officer_name",  "VARCHAR DEFAULT ''"),
    ("school", "finance_head_name",     "VARCHAR DEFAULT ''"),
    ("school", "admin_officer_name",    "VARCHAR DEFAULT ''"),
    ("asset", "brand_model",     "VARCHAR DEFAULT ''"),
    ("asset", "vendor_address",  "VARCHAR DEFAULT ''"),
    ("asset", "fund_type",       "VARCHAR DEFAULT 'เงินงบประมาณ'"),
    ("asset", "acquire_method",  "VARCHAR DEFAULT 'วิธีเฉพาะเจาะจง'"),
    ("asset", "doc_ref",         "VARCHAR DEFAULT ''"),
    ("asset", "quantity",        "FLOAT DEFAULT 1"),
    ("asset", "unit",            "VARCHAR DEFAULT 'หน่วย'"),
    ("asset", "custodian",       "VARCHAR DEFAULT ''"),
    ("project", "plan_year",     "INTEGER"),
    ("project", "responsible",   "VARCHAR DEFAULT ''"),
    ("project", "active",        "BOOLEAN DEFAULT 1"),
    ("project", "spent_before",    "FLOAT DEFAULT 0"),     # ใช้ไปก่อนเริ่มใช้ระบบ (โรงเรียนที่เริ่มกลางปี)
    ("project", "spent_before_at", "DATETIME"),
    ("procurement", "project_id", "INTEGER"),
    ("procurement", "proc_case", "VARCHAR DEFAULT 'normal'"),
    ("procurement", "case_extra", "TEXT DEFAULT ''"),
    ("procurement", "wht_rate", "FLOAT DEFAULT 0"),
    ("disburse_memo", "project_id", "INTEGER"),
    ("disburse_memo", "item_id", "INTEGER"),
    ("school", "project_year_mode", "VARCHAR DEFAULT 'budget'"),
    ("asset", "disposed_date",   "DATETIME"),
    ("asset", "dispose_method",  "VARCHAR DEFAULT ''"),
    ("asset", "dispose_reason",  "VARCHAR DEFAULT ''"),
    ("asset", "dispose_value",   "FLOAT DEFAULT 0"),
    ("asset", "dispose_doc_ref", "VARCHAR DEFAULT ''"),
    ("lunch_ledger", "round_id", "INTEGER"),
    ("lunch_installment", "penalty_days", "INTEGER DEFAULT 0"),
    ("lunch_hire_round", "pay_mode", "VARCHAR DEFAULT 'installment'"),
    ("lunch_hire_round", "loan_id", "INTEGER"),
    ("lunch_hire_round", "vat_include", "BOOLEAN DEFAULT 0"),
    ("lunch_hire_round", "paid_date", "DATETIME"),
    ("lunch_ledger", "loan_id", "INTEGER"),
    ("lunch_ledger", "loan_return_id", "INTEGER"),
    ("letter_recipient", "email_status", "VARCHAR DEFAULT ''"),
    ("letter_recipient", "email_at", "DATETIME"),
    ("letter_recipient", "email_to", "VARCHAR DEFAULT ''"),
    ("school", "audit_members", "TEXT DEFAULT ''"),
    ("lunch_ledger", "installment_id", "INTEGER"),
    ("lunch_program", "fuel_cost", "FLOAT DEFAULT 0"),
    ("lunch_program", "cook_wage", "FLOAT DEFAULT 0"),
    ("lunch_hire_round", "fuel_cost", "FLOAT DEFAULT 0"),
    ("lunch_hire_round", "cook_wage", "FLOAT DEFAULT 0"),
    ("lunch_hire_round", "order_no", "VARCHAR DEFAULT ''"),
    ("lunch_hire_round", "order_date", "DATETIME"),
    ("lunch_committee", "inspect_days", "VARCHAR DEFAULT ''"),
    ("lunch_hire_round", "memo_no", "VARCHAR DEFAULT ''"),
    ("lunch_hire_round", "memo_date", "DATETIME"),
    ("lunch_hire_round", "command_no", "VARCHAR DEFAULT ''"),
    ("lunch_hire_round", "command_date", "DATETIME"),
    ("lunch_hire_round", "doc_nos", "TEXT DEFAULT ''"),
    ("procurement", "quotation_date", "DATETIME"),
    ("lunch_ledger", "finance_txn_id", "INTEGER"),   # ผูกกับรายการในบัญชีการเงินหลัก
    ("lunch_student", "student_id", "INTEGER"),       # ดึงมาจากทะเบียนนักเรียนกลาง
    ("person", "signature", "VARCHAR DEFAULT ''"),    # ไฟล์ลายเซ็นบุคลากร (PNG โปร่งใส)
    ("finance_account", "fund_type", "VARCHAR DEFAULT 'เงินนอกงบประมาณ'"),  # ประเภทเงินตามงบ (สมุดเงินสด)
    ("account_item", "parent_id", "INTEGER"),         # หมวดแม่ (ซ้อนหมวดย่อย 2 ชั้น)
    ("lunch_program", "pool", "INTEGER DEFAULT 0"),   # 1 = ทะเบียนภาวะโภชนาการรวมของโรงเรียน (ซ่อนจากรายการโครงการ)
    ("lunch_program", "lunch_officer", "VARCHAR DEFAULT ''"),   # เจ้าหน้าที่โครงการอาหารกลางวัน (คนละคนกับ จนท.พัสดุได้)
    ("lunch_program", "finance_account_id", "INTEGER"),
    ("lunch_program", "finance_item_id", "INTEGER"),   # บัญชีเงินอาหารกลางวันในทะเบียนคุมเงิน
    ("finance_txn", "lunch_year", "INTEGER"),             # รับเงินอาหารกลางวัน ใช้กับปีการศึกษาไหน
    ("finance_txn", "fund_borrow_id", "INTEGER"),         # ยืมเงินระหว่างหมวด/บัญชี
    ("finance_txn", "fund_return_id", "INTEGER"),
    ("lunch_menu", "groups", "VARCHAR DEFAULT ''"),   # หมู่อาหารครบ 5 หมู่ (1-5 คั่นจุลภาค)
    # ---- งานบุคคล: ข้อมูลเพิ่มใน Person ----
    ("person", "person_type", "VARCHAR DEFAULT 'ครู'"),
    ("person", "rank", "VARCHAR DEFAULT ''"),
    ("person", "id_card", "VARCHAR DEFAULT ''"),
    ("person", "birthdate", "DATETIME"),
    ("person", "start_date", "DATETIME"),
    ("person", "phone", "VARCHAR DEFAULT ''"),
    ("person", "email", "VARCHAR DEFAULT ''"),
    ("person", "salary", "FLOAT DEFAULT 0"),
    ("person", "kp7_file", "BLOB"),
    ("person", "kp7_name", "VARCHAR DEFAULT ''"),
    # ---- สายอนุมัติเอกสาร (แผนการสอน/ลา/ไปราชการ) ผ่าน ผอ. ----
    ("lesson_plan", "file_blob", "BLOB"),                 # ไฟล์แผนที่ครูอัปโหลด (แทนลิงก์ Drive)
    ("lesson_plan", "file_name", "VARCHAR DEFAULT ''"),
    ("lesson_plan", "academic_by", "INTEGER"),            # ผู้ตรวจวิชาการ (person_id) ไว้แปะลายเซ็น
    ("lesson_plan", "director_by", "INTEGER"),            # ผอ.ที่อนุมัติ
    ("lesson_plan", "director_at", "DATETIME"),
    ("lesson_plan", "director_comment", "TEXT DEFAULT ''"),
    ("lesson_plan", "units", "TEXT DEFAULT ''"),      # รายการหน่วยการเรียนรู้ (บรรทัดละหน่วย)
    ("lesson_plan", "mode", "VARCHAR DEFAULT ''"),         # plan/unit ว่าง = แผนเดิม (ทั้งหน่วย)
    ("lesson_unit", "unit_no", "INTEGER"),
    ("lesson_unit", "unit_name", "VARCHAR DEFAULT ''"),
    ("lesson_unit", "plan_count", "INTEGER"),
    ("lesson_unit", "fix_flag", "VARCHAR DEFAULT ''"),
    ("leave_request", "work_group", "VARCHAR DEFAULT ''"),
    ("leave_request", "personnel_by", "INTEGER"),
    ("leave_request", "personnel_at", "DATETIME"),
    ("leave_request", "personnel_comment", "TEXT DEFAULT ''"),
    ("leave_request", "director_by", "INTEGER"),
    ("travel_request", "budget_words", "VARCHAR DEFAULT ''"),
    ("travel_request", "purpose_type", "VARCHAR DEFAULT ''"),
    ("travel_request", "purpose_other", "VARCHAR DEFAULT ''"),
    ("travel_request", "doc_ref", "VARCHAR DEFAULT ''"),
    ("travel_request", "doc_date", "DATE"),
    ("travel_request", "reimburse", "VARCHAR DEFAULT ''"),
    ("travel_request", "cost_types", "VARCHAR DEFAULT ''"),
    ("travel_request", "car_plate", "VARCHAR DEFAULT ''"),
    ("travel_request", "cost_other", "VARCHAR DEFAULT ''"),
    ("travel_request", "substitute_person_id", "INTEGER"),
    ("travel_request", "doc_attachment", "BLOB"),
    ("travel_request", "doc_attachment_name", "VARCHAR DEFAULT ''"),
    ("travel_request", "personnel_by", "INTEGER"),
    ("travel_request", "personnel_at", "DATETIME"),
    ("travel_request", "personnel_comment", "TEXT DEFAULT ''"),
    ("travel_request", "director_by", "INTEGER"),
    ("school", "academic_year", "INTEGER"),
    ("school", "area_office", "VARCHAR DEFAULT ''"),   # สำนักงานเขตพื้นที่การศึกษาที่สังกัด
    ("student", "room", "VARCHAR DEFAULT ''"),         # ห้องเรียน (งานวิชาการ: ปพ.5 เป็นเอกสารรายห้อง)
    ("acad_subject", "mid_max", "INTEGER DEFAULT 70"),   # สัดส่วนคะแนนเก็บ (ต่างกันได้รายวิชา)
    ("acad_subject", "final_max", "INTEGER DEFAULT 30"), # สัดส่วนคะแนนปลายภาค
    ("school", "academic_head_name", "VARCHAR DEFAULT ''"),  # หัวหน้าฝ่ายวิชาการ (ปก ปพ.5)
    ("acad_eval", "days_sick", "INTEGER"),               # สรุปเวลาเรียน ปพ.5: ป่วย/ลา/ขาด (วัน)
    ("acad_eval", "days_leave", "INTEGER"),
    ("acad_eval", "days_absent", "INTEGER"),
    ("acad_attendance", "marks", "VARCHAR DEFAULT ''"),  # เช็กชื่อรายวัน (31 ตัวอักษร)
    # ---- ข้อมูลส่วนตัวนักเรียน (สมุดพก ปพ.6 หน้าข้อมูลส่วนตัว) ----
    ("student", "id_card", "VARCHAR DEFAULT ''"),
    ("student", "father_name", "VARCHAR DEFAULT ''"),
    ("student", "mother_name", "VARCHAR DEFAULT ''"),
    ("student", "race", "VARCHAR DEFAULT ''"),
    ("student", "nationality", "VARCHAR DEFAULT ''"),
    ("student", "religion", "VARCHAR DEFAULT ''"),
    ("student", "blood_group", "VARCHAR DEFAULT ''"),
    ("student", "congenital_disease", "VARCHAR DEFAULT ''"),
    ("student", "addr_no", "VARCHAR DEFAULT ''"),
    ("student", "addr_moo", "VARCHAR DEFAULT ''"),
    ("student", "addr_soi", "VARCHAR DEFAULT ''"),
    ("student", "addr_road", "VARCHAR DEFAULT ''"),
    ("student", "addr_tambon", "VARCHAR DEFAULT ''"),
    ("student", "addr_amphoe", "VARCHAR DEFAULT ''"),
    ("student", "addr_province", "VARCHAR DEFAULT ''"),
    ("student", "addr_zip", "VARCHAR DEFAULT ''"),
    ("student", "phone", "VARCHAR DEFAULT ''"),
    ("student", "enroll_date", "DATETIME"),
    ("student", "prev_school", "VARCHAR DEFAULT ''"),
    ("student", "photo", "BLOB"),
    ("student", "photo_ext", "VARCHAR DEFAULT ''"),
    ("school", "logo", "BLOB"),
    ("school", "logo_ext", "VARCHAR DEFAULT ''"),
    ("acad_indicator_result", "score", "INTEGER"),
    ("acad_subject", "indicator_codes", "TEXT DEFAULT ''"),
    ("acad_char_eval", "term", "INTEGER DEFAULT 0"),
    ("acad_read_eval", "term", "INTEGER DEFAULT 0"),
    ("acad_attendance", "subject_id", "INTEGER"),
    ("school", "attendance_by_subject", "BOOLEAN DEFAULT 0"),
    ("school", "academic_head_email", "VARCHAR DEFAULT ''"),
    ("school", "hr_head_email", "VARCHAR DEFAULT ''"),
    ("leave_request", "half_day", "VARCHAR DEFAULT ''"),
    ("travel_request", "cost_detail", "TEXT DEFAULT ''"),
    ("incoming_letter", "edit_log", "TEXT DEFAULT ''"),
    ("outgoing_letter", "edit_log", "TEXT DEFAULT ''"),
    ("school", "leave_times_limit", "INTEGER DEFAULT 6"),
    ("leave_request", "record_id", "INTEGER"),
    ("leave_request", "attachment", "BLOB"),
    ("leave_request", "attachment_name", "VARCHAR DEFAULT ''"),
    ("travel_request", "attachment", "BLOB"),
    ("travel_request", "attachment_name", "VARCHAR DEFAULT ''"),
    ("student", "father_job", "VARCHAR DEFAULT ''"),
    ("student", "mother_job", "VARCHAR DEFAULT ''"),
    ("student", "guardian_name", "VARCHAR DEFAULT ''"),
    ("student", "guardian_relation", "VARCHAR DEFAULT ''"),
    ("student", "guardian_job", "VARCHAR DEFAULT ''"),
    ("acad_score", "grade_manual", "BOOLEAN DEFAULT 0"),
    ("acad_period", "school_section", "VARCHAR NOT NULL DEFAULT 'primary'"),
    ("school", "tax_id", "VARCHAR DEFAULT ''"),
    ("school", "thai_digits", "BOOLEAN DEFAULT 0"),
    ("school", "wht_track_from", "VARCHAR DEFAULT ''"),
    ("finance_txn", "wht_memo_id", "INTEGER"),
    ("finance_txn", "wht_remit_id", "INTEGER"),
    ("finance_txn", "project_id", "INTEGER"),
    ("procurement", "quotation_no", "VARCHAR DEFAULT ''"),
    ("procurement", "winner_no", "VARCHAR DEFAULT ''"),
    ("receipt", "linked_existing", "BOOLEAN DEFAULT 0"),
    ("check_payment", "txn_id", "INTEGER"),
    ("finance_txn", "loan_id", "INTEGER"),
    ("finance_txn", "loan_return_id", "INTEGER"),
    ("finance_txn", "linked_existing", "BOOLEAN DEFAULT 0"),
    ("finance_txn", "eb_code", "VARCHAR DEFAULT ''"),
    ("finance_account", "eb_slot", "VARCHAR DEFAULT ''"),
    ("account_item", "eb_slot", "VARCHAR DEFAULT ''"),
    ("finance_txn", "no_count", "BOOLEAN DEFAULT 0"),
    ("disburse_memo", "receiver_name", "VARCHAR DEFAULT ''"),
    ("disburse_memo", "register_note", "VARCHAR DEFAULT ''"),
    ("disburse_memo", "eb_code", "VARCHAR DEFAULT ''"),
    ("procurement", "paid_before_system", "BOOLEAN DEFAULT 0"),
    ("procurement", "paid_before_marked_at", "DATETIME"),
    ("acad_timetable", "locked", "BOOLEAN DEFAULT 0"),
    ("acad_timetable", "blocked", "BOOLEAN DEFAULT 0"),
    ("budget_request", "travel_request_id", "INTEGER"),
    ("workload_setting", "w_project", "FLOAT DEFAULT 1.0"),
    # ---- ตารางกลาง StudentMeasure สร้างอัตโนมัติผ่าน create_all (ไม่ต้อง migrate คอลัมน์) ----
]


def run_migrations(engine) -> None:
    """เพิ่มคอลัมน์ใหม่บน DB ของโรงเรียนที่ระบุ"""
    conn = engine.raw_connection()
    cursor = conn.cursor()
    for table, col, coltype in MIGRATIONS:
        try:
            cursor.execute(f"ALTER TABLE {table} ADD COLUMN {col} {coltype}")
        except Exception:
            pass
    # เกรดพิเศษ (ร/มส/ผ/มผ) คิดจากคะแนนไม่ได้ ต้องเป็นค่าที่ครูเลือกเอง -> ติดธงไว้กันถูกคิดทับ
    try:
        cursor.execute("UPDATE acad_score SET grade_manual = 1 "
                       "WHERE grade IN ('ร', 'มส', 'ผ', 'มผ') AND COALESCE(grade_manual, 0) = 0")
    except Exception:
        pass
    conn.commit()
    conn.close()


# ข้อมูลอ่อนไหวของนักเรียนที่เลิกเก็บแล้ว - ล้างค่าที่เคยกรอกไว้ทิ้งตอนอัปเดตระบบ
# (คอลัมน์ยังอยู่ใน SQLite เพื่อไม่ให้ต้อง rebuild ตาราง แต่จะไม่มีข้อมูลและไม่มีที่กรอกแล้ว)
_STUDENT_DROPPED = [
    "id_card", "father_name", "father_job", "mother_name", "mother_job",
    "guardian_name", "guardian_relation", "guardian_job", "race", "religion",
    "blood_group", "congenital_disease", "addr_no", "addr_moo", "addr_soi",
    "addr_road", "addr_tambon", "addr_amphoe", "addr_province", "addr_zip",
    "phone", "photo", "photo_ext",
]


def _purge_report_photos(engine) -> None:
    """ลบรูปภาพกิจกรรมในรายงานโครงการที่เคยอัปโหลดไว้ (เลิกใช้ฟีเจอร์นี้แล้ว)
    ครูวางรูปเองในไฟล์ Word แทน · รูปกิจกรรมมักมีหน้านักเรียน ไม่ควรเก็บค้างโดยไม่มีที่ใช้"""
    conn = engine.raw_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' "
                    "AND name='project_report_photo'")
        if not cur.fetchone():
            return
        cur.execute("DELETE FROM project_report_photo")
        conn.commit()
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _purge_student_sensitive(engine) -> None:
    """ล้างข้อมูลอ่อนไหวของนักเรียนที่ระบบเลิกเก็บแล้ว · idempotent (แถวที่ว่างอยู่แล้วไม่ถูกแตะ)"""
    conn = engine.raw_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='student'")
        if not cur.fetchone():
            return
        have = {r[1] for r in cur.execute("PRAGMA table_info(student)").fetchall()}
        cols = [c for c in _STUDENT_DROPPED if c in have]
        if not cols:
            return
        sets = ", ".join(f"{c}=NULL" if c == "photo" else f"{c}=''" for c in cols)
        where = " OR ".join(f"({c} IS NOT NULL AND {c} != '')" for c in cols)
        cur.execute(f"UPDATE student SET {sets} WHERE {where}")
        conn.commit()
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _textbook_key_index(engine) -> None:
    """ดัชนีกันรหัสคัดเลือกหนังสือซ้ำ · ถ้าข้อมูลเดิมซ้ำอยู่แล้วจะสร้างไม่ได้ (ไม่เป็นไร)"""
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS ux_textbook_selection_key "
            "ON textbook(selection_key)")


def init_school_db(engine) -> None:
    """สร้างตารางทั้งหมด + เพิ่มคอลัมน์ใหม่ บน DB ของโรงเรียนที่ระบุ

    ขั้นตอนซ่อม/ย้ายข้อมูลแต่ละตัวแยกกันคนละ try
    ถ้าตัวใดตัวหนึ่งพังกับข้อมูลของโรงเรียนใดโรงเรียนหนึ่ง (เช่น ข้อมูลเดิมซ้ำจน
    สร้างดัชนี unique ไม่ได้) ต้องไม่ลาก "ทั้งโรงเรียน" ล่มตามไปด้วย
    เพราะ engine สร้างไม่สำเร็จ = ทุกหน้าของโรงเรียนนั้นขึ้น 500 หมด
    ซึ่งหนักกว่าการที่งานย่อยงานเดียวไม่สมบูรณ์มาก
    """
    from app import models  # noqa: F401  (ลงทะเบียนตารางทั้งหมด)
    Base.metadata.create_all(bind=engine)      # ไม่มีตาราง = ใช้งานไม่ได้จริง ต้องให้ดังถ้าพัง
    steps = (
        ("เพิ่มคอลัมน์ใหม่", run_migrations),
        ("ปีปฏิทินทะเบียนรับ", _incoming_calendar_year),
        ("ดัชนีรหัสหนังสือ", _textbook_key_index),
        ("ซ่อมประเภทเงิน", _repair_finance_fund_types),
        ("ล้างข้อมูลอ่อนไหวของนักเรียน", _purge_student_sensitive),
        ("ล้างภาพรายงาน", _purge_report_photos),
        ("ย้ายข้อมูลชั่งน้ำหนัก", _migrate_lunch_measures),
        ("เติมชื่อเรื่องบันทึก", _backfill_memo_subjects),
        ("เก็บกวาดทะเบียนเลขหนังสือ", _prune_stale_procurement_docnos),
        ("ปรับรูปแบบงานอาหารกลางวัน", _fix_lunch_proc_case),
        ("เพิ่มครั้งที่ชั่งน้ำหนัก", _migrate_measure_times),
        ("เติมรับจาก/จ่ายให้ในบัญชีวัสดุ", _backfill_material_party),
        ("เติมโครงการให้วัสดุที่รับจากเรื่องจัดซื้อ", _backfill_material_project),
        ("สถานะเรื่องจัดซื้อที่เบิกจ่ายครบแล้ว", _backfill_proc_paid),
    )
    for label, fn in steps:
        try:
            fn(engine)
        except Exception as e:      # noqa: BLE001
            try:
                print(f"[school-db] ข้ามขั้นตอน '{label}' ของโรงเรียนนี้: {e!r}")
            except UnicodeEncodeError:      # คอนโซลไม่รองรับภาษาไทย ห้ามล้มเพราะ log
                print(f"[school-db] skipped a repair step: {e!r}")


def _backfill_proc_paid(engine) -> None:
    from app.services.proc_paid import backfill
    backfill(engine)


def _migrate_measure_times(engine) -> None:
    """เพิ่มคอลัมน์ times (ครั้งที่ชั่งในภาคเรียน) ให้ student_measure

    ของเดิมคีย์เป็น (student_id, year, term) ซึ่งเป็น UNIQUE ที่ประกาศใน CREATE TABLE
    SQLite ลบไม่ได้ จึงต้องสร้างตารางใหม่แล้วย้ายข้อมูล (แถวเดิม = ครั้งที่ 1)
    idempotent: ทำครั้งเดียว ถ้ามีคอลัมน์ times แล้วข้าม
    """
    try:
        with engine.begin() as conn:
            cols = [r[1] for r in conn.exec_driver_sql(
                "PRAGMA table_info(student_measure)").fetchall()]
            if not cols or "times" in cols:
                return
            conn.exec_driver_sql("""
                CREATE TABLE student_measure_new (
                    id INTEGER NOT NULL PRIMARY KEY,
                    student_id INTEGER NOT NULL REFERENCES student(id),
                    year INTEGER NOT NULL,
                    term INTEGER,
                    times INTEGER DEFAULT 1,
                    date DATETIME,
                    weight FLOAT,
                    height FLOAT,
                    created_at DATETIME,
                    CONSTRAINT uq_student_measure UNIQUE (student_id, year, term, times)
                )""")
            conn.exec_driver_sql(
                "INSERT INTO student_measure_new "
                "(id, student_id, year, term, times, date, weight, height, created_at) "
                "SELECT id, student_id, year, term, 1, date, weight, height, created_at "
                "FROM student_measure")
            conn.exec_driver_sql("DROP TABLE student_measure")
            conn.exec_driver_sql("ALTER TABLE student_measure_new RENAME TO student_measure")
    except Exception:
        pass


def _backfill_material_party(engine) -> None:
    """บัญชีวัสดุเดิมไม่มีช่อง รับจาก/จ่ายให้ (idempotent: เติมเฉพาะแถวที่ยังว่าง)
    - จ่ายจากใบเบิก: ชื่อผู้เบิกจากใบเบิก (เดิมอยู่ในหมายเหตุ "เบิกโดย ...") แล้วล้างหมายเหตุนั้น
    - รับจากเรื่องจัดซื้อ (อ้างอิง "เรื่องจัดซื้อ <เลขบันทึก/ไอดี>"): ชื่อร้านของเรื่องนั้น"""
    with engine.begin() as conn:
        conn.exec_driver_sql(
            "UPDATE material_txn SET party = (SELECT requester FROM requisition r WHERE r.id = material_txn.requisition_id) "
            "WHERE (party IS NULL OR party = '') AND requisition_id IS NOT NULL")
        conn.exec_driver_sql(
            "UPDATE material_txn SET note = '' WHERE requisition_id IS NOT NULL AND note LIKE 'เบิกโดย %' "
            "AND party IS NOT NULL AND party <> ''")
        rows = conn.exec_driver_sql(
            "SELECT id, ref FROM material_txn WHERE (party IS NULL OR party = '') AND kind = 'in' "
            "AND ref LIKE 'เรื่องจัดซื้อ %'").fetchall()
        for tid, ref in rows:
            key = (ref or "")[len("เรื่องจัดซื้อ "):].strip()
            hit = conn.exec_driver_sql(
                "SELECT v.name FROM procurement p JOIN vendor v ON v.id = p.vendor_id "
                "WHERE p.memo_no = ? OR CAST(p.id AS TEXT) = ? ORDER BY p.memo_no = ? DESC LIMIT 1",
                (key, key, key)).fetchone()
            if hit and hit[0]:
                conn.exec_driver_sql("UPDATE material_txn SET party = ? WHERE id = ?", (hit[0], tid))


def _backfill_material_project(engine) -> None:
    """วัสดุที่รับเข้าจากเรื่องจัดซื้อแต่ยังไม่มีโครงการ: ผูกโครงการของเรื่องนั้นให้ idempotent
    โครงการของเรื่อง = project_id หรือ โครงการของกิจกรรม หรือ ชื่อโครงการที่พิมพ์ไว้ตรงกับในแผน
    จับคู่รายการรับด้วยเลขเอกสารใดก็ได้ของเรื่อง (บันทึก/ใบสั่ง/ตรวจรับ) + ชื่อวัสดุอยู่ในรายการของเรื่อง"""
    with engine.begin() as conn:
        procs = conn.exec_driver_sql(
            "SELECT p.id, COALESCE(p.project_id, a.project_id, "
            "  (SELECT j.id FROM project j WHERE p.project_name <> '' AND j.name = p.project_name LIMIT 1)), "
            "  p.memo_no, p.order_no, p.inspect_memo_no "
            "FROM procurement p LEFT JOIN project_activity a ON a.id = p.activity_id").fetchall()
        for pid, prj, memo, order, insp in procs:
            if not prj:
                continue
            names = [n for (n,) in conn.exec_driver_sql(
                "SELECT DISTINCT name FROM procurement_item WHERE procurement_id = ?", (pid,)) if n]
            if not names:
                continue
            refs = {x.strip() for x in (memo, order, insp) if x and x.strip()}
            refs |= {f"{w} {x}" for x in list(refs) for w in ("เรื่องจัดซื้อ", "ใบสั่งซื้อ", "ใบสั่งจ้าง")}
            refs.add(f"เรื่องจัดซื้อ {pid}")
            rq = ",".join("?" * len(refs)); nq = ",".join("?" * len(names))
            conn.exec_driver_sql(
                f"UPDATE material_txn SET project_id = ? WHERE project_id IS NULL AND kind = 'in' "
                f"AND TRIM(ref) IN ({rq}) AND material_id IN (SELECT id FROM material_item WHERE name IN ({nq}))",
                (prj, *refs, *names))


def _fix_lunch_proc_case(engine) -> None:
    """เรื่องจัดจ้างอาหารกลางวันที่ระบบเคยผูกให้ ตั้งรูปแบบผิดเป็น ว.119 ตารางที่ 2
    ทั้งที่จ้างเหมาประกอบอาหารเป็นการจัดจ้างวิธีเฉพาะเจาะจงตาม พ.ร.บ.ฯ
    -> แก้เป็นแบบปกติ เพื่อให้ปุ่ม "เอกสารจัดจ้าง" เปิดชุดเอกสารเต็มรูป (idempotent)"""
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "UPDATE procurement SET proc_case='normal' WHERE proc_case='w119t2' "
                "AND id IN (SELECT procurement_id FROM lunch_hire_round "
                "           WHERE procurement_id IS NOT NULL)")
    except Exception:
        pass


def _backfill_memo_subjects(engine) -> None:
    """เติมชื่อรายงานนำหน้าให้บันทึกข้อความเก่าในทะเบียนเลขหนังสือ (พัสดุ/การเงิน) ครั้งเดียว
    idempotent: อัปเดตเฉพาะแถวที่ subject ยังไม่ตรงกับที่คำนวณได้ (รันซ้ำแล้วไม่เขียนเพิ่ม)"""
    from sqlalchemy.orm import Session
    from app.models import IssuedDocNo, Procurement, DisburseMemo
    from app.services.doc_number import parse_seq

    def _pt(p, base):
        pt = p.proc_type or ""
        return {
            parse_seq(p.memo_no): f"รายงานขอ{pt}{base}",
            parse_seq(p.result_memo_no): f"รายงานผลการพิจารณาและขออนุมัติสั่ง{pt} {base}".strip(),
            parse_seq(p.spec_memo_no): f"ขออนุมัติแต่งตั้งคณะกรรมการกำหนดคุณลักษณะเฉพาะและราคากลาง {base}".strip(),
            parse_seq(p.inspect_memo_no): f"รายงานผลการตรวจรับพัสดุและอนุมัติเบิกจ่ายเงิน {base}".strip(),
        }

    with Session(bind=engine) as db:
        try:
            rows = (db.query(IssuedDocNo)
                    .filter(IssuedDocNo.doc_type == "memo",
                            IssuedDocNo.ref_id.isnot(None),
                            IssuedDocNo.source.in_(("procurement", "finance"))).all())
            changed = 0
            for r in rows:
                new = None
                if r.source == "procurement":
                    p = db.get(Procurement, r.ref_id)
                    if p:
                        new = _pt(p, (p.subject or "").strip()).get(r.seq)
                elif r.source == "finance":
                    m = db.get(DisburseMemo, r.ref_id)
                    if m:
                        s = (m.subject or "").strip()
                        new = s if s.startswith("ขออนุมัติเบิกจ่าย") else f"ขออนุมัติเบิกจ่าย {s}".strip()
                if new and (r.subject or "") != new:
                    r.subject = new
                    changed += 1
            if changed:
                db.commit()
        except Exception:
            db.rollback()


def _prune_stale_procurement_docnos(engine) -> None:
    """เก็บกวาดทะเบียนเลขหนังสือฝั่งพัสดุให้ตรงกับเรื่องจริง (idempotent)

    เดิมตอนแก้เลข (เช่น ใบสั่งซื้อ 21 -> 22) ระบบลงเลขใหม่โดยไม่ลบเลขเก่า
    ทะเบียนจึงมีสองเลขสำหรับเอกสารใบเดียว และเลขเก่ายังค้างชื่อเรื่องเดิม
    เช่น "(สำเนา)" ไว้ด้วย · อีกกรณีคือเรื่องถูกลบไปแล้วแต่เลขยังอยู่

    ทำ 2 อย่าง
      1) เลขที่ผูกกับเรื่องพัสดุ แต่เรื่องหายไป / ไม่ใช่เลขที่เรื่องนั้นใช้อยู่ -> ลบ
      2) เลขลอย (ไม่รู้ว่าของงานไหน) ที่ตรงกับเลขบันทึกของเรื่องพัสดุ -> ผูกคืนให้เรื่องนั้น
         (มาจากการคัดลอกเรื่องรุ่นเก่าที่ไม่ได้ผูก ref_id ไว้)
    """
    from sqlalchemy.orm import Session
    from app.models import IssuedDocNo, Procurement
    from app.services.doc_number import parse_seq

    def _nos(p):
        """{doc_type: {seq ที่เรื่องนี้ใช้อยู่จริง}}"""
        order_type = "purchase_order" if p.proc_type == "ซื้อ" else "hire_order"
        out = {
            "memo": {p.memo_no, p.result_memo_no, p.spec_memo_no, p.inspect_memo_no},
            "command": {p.command_no, p.spec_cmd_no, p.purchase_cmd_no},
            order_type: {p.order_no},
        }
        return {k: {s for s in map(parse_seq, v) if s} for k, v in out.items()}

    with Session(bind=engine) as db:
        try:
            changed = 0
            for r in db.query(IssuedDocNo).filter(IssuedDocNo.source == "procurement").all():
                p = db.get(Procurement, r.ref_id) if r.ref_id else None
                if p is None or r.seq not in _nos(p).get(r.doc_type, set()):
                    db.delete(r)
                    changed += 1
            floating = (db.query(IssuedDocNo)
                        .filter(IssuedDocNo.ref_id.is_(None),
                                (IssuedDocNo.source == "") | (IssuedDocNo.source.is_(None)),
                                IssuedDocNo.doc_type == "memo").all())
            if floating:
                by_year = {}
                for p in db.query(Procurement).all():
                    by_year.setdefault(p.fiscal_year, {}).setdefault(parse_seq(p.memo_no), p)
                for r in floating:
                    p = by_year.get(r.fiscal_year, {}).get(r.seq)
                    if p is None:
                        continue
                    r.source, r.ref_id = "procurement", p.id
                    r.subject = f"รายงานขอ{p.proc_type or ''}{(p.subject or '').strip()}".strip()
                    changed += 1
            if changed:
                db.commit()
        except Exception:
            db.rollback()


def _migrate_lunch_measures(engine) -> None:
    """ย้ายข้อมูลชั่งน้ำหนัก/ส่วนสูงเดิม (LunchMeasure -> StudentMeasure ส่วนกลาง) ครั้งเดียว
    เฉพาะแถวที่ผูกทะเบียนกลาง (LunchStudent.student_id) · idempotent (ข้ามถ้ามีอยู่แล้ว)"""
    from sqlalchemy.orm import Session
    from app.models import Student, StudentMeasure, LunchStudent, LunchMeasure, LunchProgram
    now = __import__("datetime").datetime.now()
    cur_year = (now.year + 543) if now.month >= 4 else (now.year + 543 - 1)
    with Session(bind=engine) as db:
        try:
            valid_ids = {sid for (sid,) in db.query(Student.id).all()}
            prog_year = {p.id: (p.year or cur_year) for p in db.query(LunchProgram).all()}
            existing = {(sm.student_id, sm.year, sm.term, sm.times or 1)
                        for sm in db.query(StudentMeasure).all()}
            ls_map = {ls.id: ls for ls in db.query(LunchStudent).all()}
            added = 0
            for lm in db.query(LunchMeasure).all():
                ls = ls_map.get(lm.student_id)
                if not ls or not ls.student_id or ls.student_id not in valid_ids:
                    continue
                if not lm.weight and not lm.height:
                    continue
                year = prog_year.get(ls.program_id, cur_year)
                key = (ls.student_id, year, lm.term or 1, 1)
                if key in existing:
                    continue
                db.add(StudentMeasure(student_id=ls.student_id, year=year, term=lm.term or 1,
                                      times=1, date=lm.date,
                                      weight=lm.weight or 0.0, height=lm.height or 0.0))
                existing.add(key)
                added += 1
            if added:
                db.commit()
        except Exception:
            db.rollback()


def get_db():
    """ส่งเซสชันของ DB โรงเรียนที่ล็อกอินอยู่ (current_school_id) ให้แต่ละคำขอ"""
    from app.tenancy import current_school_id, session_for
    sid = current_school_id.get()
    db = session_for(sid)
    try:
        yield db
    finally:
        db.close()


# ===================== สำรอง / กู้คืน (ของโรงเรียนปัจจุบัน) =====================
def backups_dir() -> Path:
    d = get_data_dir() / "backups"
    d.mkdir(exist_ok=True)
    return d


def _current_engine_path():
    from app.tenancy import current_school_id, engine_for, school_db_path
    sid = current_school_id.get()
    return engine_for(sid), school_db_path(sid)


def _checkpoint() -> None:
    """บังคับเขียนข้อมูลค้าง (WAL) ลงไฟล์ก่อนสำรอง"""
    try:
        engine, _ = _current_engine_path()
        with engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA wal_checkpoint(FULL)")
    except Exception:
        pass


def make_backup_copy(label: str = "auto") -> Path:
    """ก๊อปไฟล์ DB ของโรงเรียนปัจจุบันเก็บใน data/backups/"""
    _checkpoint()
    _, db_path = _current_engine_path()
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = backups_dir() / f"school-{label}-{ts}.db"
    from app.services.db_snapshot import snapshot   # ห้าม shutil.copy ฐานที่เปิดอยู่ (ล็อกหลุด -wal หาย)
    snapshot(db_path, dest)
    return dest


def restore_db(data: bytes) -> None:
    """กู้คืน DB ของโรงเรียนปัจจุบันจากไฟล์ที่อัปโหลด (สำรองไฟล์ปัจจุบันก่อนเสมอ)"""
    from app.tenancy import current_school_id, dispose_engine, school_db_path
    make_backup_copy("before-restore")
    sid = current_school_id.get()
    db_path = school_db_path(sid)
    dispose_engine(sid)          # ปิด+ลบ engine ที่แคชไว้ ก่อนเขียนทับ
    # เขียนทับผ่าน backup API ของ SQLite (เดิม open("wb") ทับไฟล์ตรง ๆ: worker อื่นที่เปิดฐานอยู่
    # ยังมี -wal เก่า ข้อมูลเก่าใหม่ปนกันได้ และล็อกของโปรเซสนี้หลุด)
    from app.services.db_snapshot import restore_into
    restore_into(db_path, data)


def current_db_path() -> Path:
    """ที่อยู่ไฟล์ DB ของโรงเรียนปัจจุบัน (ใช้ดาวน์โหลดสำรอง)"""
    _, db_path = _current_engine_path()
    return db_path


def _repair_finance_fund_types(engine):
    from sqlalchemy import text
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS app_data_migration (name TEXT PRIMARY KEY)"))
        key = "finance-fund-types-20260913"
        if conn.execute(text("SELECT 1 FROM app_data_migration WHERE name=:key"), {"key": key}).first():
            return
        for name in ("เงินงบประมาณ", "เงินรายได้แผ่นดิน"):
            conn.execute(text("UPDATE finance_account SET fund_type=:name WHERE trim(name)=:name "
                              "AND (fund_type IS NULL OR fund_type='' OR fund_type='เงินนอกงบประมาณ')"), {"name": name})
        conn.execute(text("INSERT INTO app_data_migration(name) VALUES (:key)"), {"key": key})


def _incoming_calendar_year(engine):
    """Only a recorded receipt date can classify an old letter; never renumber."""
    with engine.begin() as conn:
        conn.exec_driver_sql("""UPDATE incoming_letter
            SET calendar_year = CAST(strftime('%Y', recv_date) AS INTEGER) + 543
            WHERE calendar_year IS NULL AND recv_date IS NOT NULL
            AND CAST(strftime('%Y', recv_date) AS INTEGER) BETWEEN 1900 AND 2200""")
        conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_incoming_letter_calendar_year ON incoming_letter(calendar_year)")
