"""
doc_number.py
-------------
ระบบรันเลขทะเบียน (เฟส 2) - โหมด "เสนอเลข + แก้ได้ + bump"

ทำไมต้องแก้ได้: เลขบันทึกข้อความ/คำสั่ง มาจากทะเบียนหนังสือกลางของโรงเรียน
ซึ่งมีงานอื่นมาแทรกเลขด้วย ระบบจึงไม่ล็อกเลขตายตัว แต่:
  1) เสนอเลขถัดไปให้ (last + 1)
  2) ผู้ใช้แก้/พิมพ์ทับได้
  3) เมื่อบันทึก ระบบ bump ฐานเป็นเลขที่ใช้จริง (ถ้าสูงกว่าเดิม) -> ครั้งหน้าต่อจากนั้น

ชนิด counter (doc_type):
  memo           = บันทึกข้อความทุกชนิด (ใช้ชุดเดียวต่อเนื่อง)
  command        = คำสั่ง
  purchase_order = ใบสั่งซื้อ
  hire_order     = ใบสั่งจ้าง
"""
import re
import contextvars
from datetime import datetime

from sqlalchemy.orm import Session

from app.models import DocNumberCounter, IssuedDocNo

# ผู้ใช้กดยืนยันใช้เลขซ้ำในฟอร์ม (ฟอร์มส่ง ?allow_dup=1 มากับ POST, main.py ตั้งค่าให้ทั้งคำขอ)
ALLOW_DUP = contextvars.ContextVar("allow_dup", default=False)

# หนังสือราชการ (ระเบียบงานสารบรรณ) เรียงเลขตามปีปฏิทิน เริ่ม 1 ทุกวันที่ 1 มกราคม
# ส่วนใบสั่งซื้อ/สั่งจ้าง และเอกสารอื่นที่ไม่อยู่ในชุดนี้ เรียงตามปีงบประมาณเหมือนเดิม
# ช่อง fiscal_year ของ DocNumberCounter/IssuedDocNo จึงเก็บ "ปีของชุดเลข" (ปีปฏิทินสำหรับชนิดในชุดนี้)
CALENDAR_TYPES = {"memo", "command", "outgoing", "incoming"}

# ชนิด counter ที่ระบบรองรับ (ไว้ตรวจสอบและแสดงผล)
COUNTER_TYPES = {
    "memo": "บันทึกข้อความ",
    "command": "คำสั่ง",
    "outgoing": "หนังสือส่ง",
    "incoming": "หนังสือรับ",
    "purchase_order": "ใบสั่งซื้อ",
    "hire_order": "ใบสั่งจ้าง",
}


def doc_year(doc_type: str, fiscal_year: int, doc_no: str = "", date=None) -> int:
    """ปีของชุดเลขที่เอกสารนี้อยู่
    ชนิดปีปฏิทิน: ดูจากท้ายเลขที่กรอก (68/2569) ก่อน แล้วจึงวันที่บนเอกสาร
    ไม่มีทั้งคู่: ถ้าส่งปีงบปัจจุบันมา (กำลังออกเลขใหม่) ใช้ปีปฏิทินวันนี้ ปีงบอื่นคงไว้ตามเดิม"""
    if doc_type not in CALENDAR_TYPES:
        return fiscal_year
    m = re.search(r"/\s*(25\d\d)\s*$", doc_no or "")     # ท้ายเลขเป็นปี พ.ศ. 4 หลักเท่านั้น (ศธ 0400/45 ไม่ใช่ปี)
    if m:
        return int(m.group(1))
    if date is not None and getattr(date, "year", None):
        return date.year + 543
    from app.thai_utils import current_fiscal_year
    if fiscal_year == current_fiscal_year():
        return datetime.now().year + 543
    return fiscal_year


def _get_or_create(db: Session, doc_type: str, fiscal_year: int) -> DocNumberCounter:
    counter = (
        db.query(DocNumberCounter)
        .filter_by(doc_type=doc_type, fiscal_year=fiscal_year)
        .first()
    )
    if counter is None:
        counter = DocNumberCounter(doc_type=doc_type, fiscal_year=fiscal_year, last_number=0)
        db.add(counter)
        db.flush()
    return counter


def suggest_next(db: Session, doc_type: str, fiscal_year: int, *, exact_year: bool = False) -> int:
    """เสนอเลขถัดไป (ไม่บันทึก/ไม่เพิ่มเลข) ใช้แสดงเป็นค่าเริ่มต้นในฟอร์ม"""
    fiscal_year = fiscal_year if exact_year else doc_year(doc_type, fiscal_year)
    if doc_type == 'incoming':
        from app.services.incoming_register import next_number
        return next_number(db,fiscal_year)
    from app.services.doc_register import records
    top = max((r.seq for r in records(db, include_stale=True) if r.doc_type == doc_type and r.fiscal_year == fiscal_year), default=0)
    counter = db.query(DocNumberCounter).filter_by(doc_type=doc_type, fiscal_year=fiscal_year).first()
    return max(top, (counter.last_number or 0) if counter else 0) + 1



def commit_number(db: Session, doc_type: str, fiscal_year: int, used_number: int) -> None:
    """
    บันทึกว่าใช้เลข used_number ไปแล้ว และ bump ฐานเป็นเลขนี้ถ้าสูงกว่าเดิม
    (เรียกตอนผู้ใช้กดบันทึกเอกสาร)
    """
    _commit_number(db, doc_type, doc_year(doc_type, fiscal_year), used_number)


def _commit_number(db: Session, doc_type: str, fiscal_year: int, used_number: int) -> None:
    if not used_number:
        return
    counter = _get_or_create(db, doc_type, fiscal_year)
    if used_number > counter.last_number:
        counter.last_number = used_number
        db.flush()


def format_doc_no(number: int, fiscal_year: int) -> str:
    """จัดรูปเลขที่เอกสาร เช่น 68/2569"""
    return f"{number}/{fiscal_year}"


def parse_seq(doc_no: str) -> int:
    """
    ดึงเฉพาะเลขลำดับจากข้อความเลขที่เอกสาร เช่น '68/2569' -> 68
    คืน 0 ถ้าหาไม่เจอ (เช่น เป็นเครื่องหมาย '-')
    """
    m = re.match(r"\s*(\d+)", doc_no or "")
    return int(m.group(1)) if m else 0


def parse_outgoing_seq(doc_no: str) -> int:
    """ศธ 04002/45 -> 45; 45/2569 -> 45. Never reserve a ministry prefix as a sequence."""
    text = (doc_no or '').strip()
    match = re.search(r'(\d+)\s*/\s*(?:ว\s*)?(\d+)\s*$', text)
    if match:
        before, after = map(int, match.groups())
        return before if 2500 <= after <= 2699 else after
    return parse_seq(text)


def suggest_doc_no(db: Session, doc_type: str, fiscal_year: int) -> str:
    """เสนอเลขที่เอกสารแบบเต็ม เช่น '68/2569' (หนังสือราชการใช้ปีปฏิทิน)"""
    return format_doc_no(suggest_next(db, doc_type, fiscal_year), doc_year(doc_type, fiscal_year))


def used_by_other(db: Session, doc_type: str, fiscal_year: int, seq: int, source: str = "", ref_id=None):
    """เลขนี้ (ปีตาม doc_year แล้ว) เป็นของเอกสารอื่นในทะเบียนกลางหรือไม่ คืนแถวที่ชน หรือ None"""
    from app.services.doc_register import records
    from app.services.doc_number_links import same_document
    for used in records(db):
        if (used.doc_type, used.fiscal_year, used.seq) != (doc_type, fiscal_year, seq):
            continue
        same_owner = source and ref_id is not None and (used.source, used.ref_id) == (source, ref_id)
        unclaimed = not used.source and used.ref_id is None
        shared = same_document(db,doc_type,fiscal_year,seq,source,ref_id,used.source,used.ref_id)
        if not same_owner and not unclaimed and not shared:
            return used
    return None


def log_issued(db: Session, doc_type: str, fiscal_year: int, seq: int,
               full_no: str = "", source: str = "", ref_id=None, subject: str = "",
               date=None, allow_dup: bool = False) -> None:
    """บันทึก/อัปเดตเลขที่ใช้จริงลงทะเบียนเลขกลาง (upsert ตาม doc_type+ปีงบ+seq)
    date = วันที่บนเอกสาร (ที่ผู้ใช้กรอก) · ถ้าไม่ส่งมาจึงใช้วันที่ปัจจุบัน"""
    if not seq:
        return
    fiscal_year = doc_year(doc_type, fiscal_year, full_no, date)
    from fastapi import HTTPException
    from app.services.doc_number_links import same_document
    used = used_by_other(db, doc_type, fiscal_year, seq, source, ref_id)
    if used and (allow_dup or ALLOW_DUP.get()):
        # ผู้ใช้ยืนยันใช้เลขซ้ำ: ไม่ทับแถวของเรื่องเดิม ทะเบียนเลขยังเห็นเรื่องนี้จากต้นทางพร้อมป้ายเลขซ้ำ
        return
    if used:
        raise HTTPException(409, f"เลข {used.full_no} ถูกใช้แล้ว: {used.subject or 'ไม่ระบุเรื่อง'} กรุณาเลือกเลขใหม่ ข้อมูลเดิมยังไม่ถูกเปลี่ยน")
    row = (db.query(IssuedDocNo)
           .filter_by(doc_type=doc_type, fiscal_year=fiscal_year, seq=seq).first())
    if row is None:
        row = IssuedDocNo(doc_type=doc_type, fiscal_year=fiscal_year, seq=seq)
        db.add(row)
    if row.source and row.ref_id is not None and (row.source,row.ref_id)!=(source,ref_id):
        if same_document(db,doc_type,fiscal_year,seq,source,ref_id,row.source,row.ref_id):
            # Keep the original registry owner and its document fields. The linked source is projected below.
            return
    row.full_no = full_no or format_doc_no(seq, fiscal_year)
    if source:
        row.source = source
    if ref_id is not None:
        row.ref_id = ref_id
    if subject:
        row.subject = subject
    row.date = date or datetime.now()
    db.flush()


def remove_issued(db: Session, source: str, ref_id, doc_type: str | None = None) -> int:
    """ลบรายการเลขในทะเบียนกลางที่ผูกกับเอกสารต้นทาง (เรียกตอนลบเอกสารต้นทาง)
    เพื่อให้ทะเบียนเลขหนังสือกับงานต้นทาง (ธุรการ/พัสดุ/การเงิน) ตรงกันเสมอ
    ไม่รีเซ็ต counter (เลขที่เดินแล้วถือว่าใช้ไป กันเลขซ้ำ)"""
    if ref_id is None:
        return 0
    q = db.query(IssuedDocNo).filter(IssuedDocNo.source == source, IssuedDocNo.ref_id == ref_id)
    if doc_type:
        q = q.filter(IssuedDocNo.doc_type == doc_type)
    n = q.delete(synchronize_session=False)
    return n


def commit_doc_no(db: Session, doc_type: str, fiscal_year: int, doc_no: str,
                  source: str = "", ref_id=None, subject: str = "", date=None,
                  allow_dup: bool = False) -> None:
    """แยกเลขลำดับจากข้อความเลขที่ แล้ว bump counter + บันทึกลงทะเบียนเลขกลาง
    date = วันที่บนเอกสาร (ที่ผู้ใช้กรอก) เพื่อให้ทะเบียนตรงกับเอกสารจริง"""
    seq = parse_outgoing_seq(doc_no) if doc_type == "outgoing" else parse_seq(doc_no)
    fiscal_year = doc_year(doc_type, fiscal_year, doc_no, date)
    _commit_number(db, doc_type, fiscal_year, seq)
    if seq:
        log_issued(db, doc_type, fiscal_year, seq, full_no=(doc_no or "").strip(),
                   source=source, ref_id=ref_id, subject=subject, date=date, allow_dup=allow_dup)


def check_doc_no(db: Session, doc_type: str, fiscal_year: int, doc_no: str,
                 exclude_ref=None, exclude_source: str = "") -> dict | None:
    """ตรวจเลขที่กรอก คืน None ถ้าปกติ หรือ dict เตือน:
      {'level':'duplicate'|'passed', 'msg':..., 'owner':...}
    - duplicate = มีเลขนี้ในทะเบียนแล้ว (ของเรื่องอื่น)
    - passed    = เลขต่ำกว่า/เท่ากับเลขล่าสุดที่ใช้ไป (เลยเลขมาแล้ว)
    """
    seq = parse_outgoing_seq(doc_no) if doc_type == "outgoing" else parse_seq(doc_no)
    if not seq:
        return None
    fiscal_year = doc_year(doc_type, fiscal_year, doc_no)
    from app.services.doc_register import records
    from app.services.doc_number_links import same_document
    dup = next((r for r in records(db,include_stale=True)
                if (r.doc_type,r.fiscal_year,r.seq)==(doc_type,fiscal_year,seq)
                and not (exclude_ref is not None and r.ref_id==exclude_ref and r.source==exclude_source)
                and not same_document(db,doc_type,fiscal_year,seq,exclude_source,exclude_ref,r.source,r.ref_id)),None)
    if dup:
        owner = (dup.subject or "").strip() or "(ไม่ระบุเรื่อง)"
        return {"level": "duplicate",
                "msg": f"เลข {dup.full_no} ถูกใช้แล้ว: {owner}", "owner": owner}
    counter = (db.query(DocNumberCounter)
               .filter_by(doc_type=doc_type, fiscal_year=fiscal_year).first())
    last = counter.last_number if counter else 0
    if seq <= last:
        return {"level": "passed",
                "msg": f"เลขนี้เลยเลขล่าสุดที่ใช้ไปแล้ว (ล่าสุดคือ {last}/{fiscal_year})", "owner": ""}
    return None
