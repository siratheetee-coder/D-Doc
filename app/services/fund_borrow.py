"""ยืมเงินระหว่างหมวด/ระหว่างบัญชีของโรงเรียน (บันทึกขอยืมเงิน ไม่ใช่สัญญายืมเงินบุคคล)

ตอนยืม: รายการจ่าย (หมวดผู้ให้ยืม) + รายการรับ (หมวดผู้ยืม) แบบ no_count
        ยอดคงเหลือแต่ละหมวดขยับ แต่ไม่นับเป็นรายรับ-รายจ่าย (e-Budget/ยอดรวมไม่บวม)
ตอนคืน: กลับทิศกัน คืนทีละส่วนได้ จนครบ = ปิดเรื่อง
เอกสาร: บันทึกขออนุมัติยืมเงิน และบันทึกขออนุมัติส่งคืนเงินยืม (แบบที่โรงเรียนใช้กันทั่วไป)
"""
from datetime import datetime

from app.models import AccountItem, FinanceAccount, FinanceTxn, FundBorrow, FundReturn
from app.thai_utils import bahttext


def returned(b) -> float:
    return round(sum(float(r.amount or 0) for r in b.returns), 2)


def remaining(b) -> float:
    return round(float(b.amount or 0) - returned(b), 2)


def fund_label(db, account_id, item_id, other_account_id=None) -> str:
    """ชื่อเงิน: "หมวด (บัญชี)" ถ้าคนละบัญชีกับอีกฝั่ง ถ้าบัญชีเดียวกันใช้ชื่อหมวดอย่างเดียว"""
    a = db.get(FinanceAccount, account_id) if account_id else None
    it = db.get(AccountItem, item_id) if item_id else None
    an = (a.name if a else "").strip()
    if it:
        if other_account_id == account_id or not an or an in it.name:
            return it.name
        return f"{it.name} ({an})"
    return an or "-"


def names(db, b):
    """(ชื่อฝั่งให้ยืม, ชื่อฝั่งยืม) ย่อชื่อบัญชีเมื่อสองฝั่งอยู่บัญชีเดียวกัน"""
    return (fund_label(db, b.from_account_id, b.from_item_id, b.to_account_id),
            fund_label(db, b.to_account_id, b.to_item_id, b.from_account_id))


def _valid_item(db, account_id, item_id, fy):
    it = db.get(AccountItem, item_id) if item_id else None
    return it.id if it and (it.account_id, it.fiscal_year) == (account_id, fy) else None


def _pair(db, b, amount, date, note, *, back=False, ret_id=None):
    """สร้างคู่รายการ จ่าย/รับ ระหว่างหมวด back=True = คืนเงิน (กลับทิศ)"""
    src = (b.to_account_id, b.to_item_id) if back else (b.from_account_id, b.from_item_id)
    dst = (b.from_account_id, b.from_item_id) if back else (b.to_account_id, b.to_item_id)
    ref = (b.memo_no or "").strip()
    for kind, (aid, iid) in (("out", src), ("in", dst)):
        db.add(FinanceTxn(account_id=aid, item_id=iid, fiscal_year=b.fiscal_year, date=date, kind=kind,
                          amount=amount, ref=ref, note=note[:200], no_count=True, remark=(b.note or "")[:300],
                          fund_borrow_id=b.id, fund_return_id=ret_id))


def create(db, *, fiscal_year, from_account_id, from_item_id, to_account_id, to_item_id,
           amount, date, memo_no="", purpose="", reason="", note=""):
    amount = round(float(amount or 0), 2)
    if amount <= 0:
        raise ValueError("ใส่จำนวนเงินที่ยืม")
    if not db.get(FinanceAccount, from_account_id) or not db.get(FinanceAccount, to_account_id):
        raise ValueError("เลือกบัญชีที่ยืมจากและบัญชีที่นำไปใช้")
    fi = _valid_item(db, from_account_id, from_item_id, fiscal_year)
    ti = _valid_item(db, to_account_id, to_item_id, fiscal_year)
    if (from_account_id, fi) == (to_account_id, ti):
        raise ValueError("ยืมจากและนำไปใช้ต้องเป็นคนละหมวดหรือคนละบัญชี")
    b = FundBorrow(fiscal_year=fiscal_year, memo_no=(memo_no or "").strip(), date=date or datetime.now(),
                   from_account_id=from_account_id, from_item_id=fi, to_account_id=to_account_id,
                   to_item_id=ti, amount=amount, purpose=(purpose or "").strip(),
                   reason=(reason or "").strip(), note=(note or "").strip()[:300])
    db.add(b); db.flush()
    _pair(db, b, amount, b.date, "")
    _fix_notes(db, b)
    return b


def _fix_notes(db, b):
    """ข้อความในทะเบียนคุมเงิน: ฝั่งให้ยืม "ให้...ยืม" ฝั่งยืม "ยืมจาก..." """
    db.flush()
    from_n, to_n = names(db, b)
    for t in db.query(FinanceTxn).filter_by(fund_borrow_id=b.id, fund_return_id=None):
        t.note = (f"ถูกยืมเงินไปใช้ใน {to_n}" if t.kind == "out" else f"ยืมเงินจาก {from_n}")
        if b.purpose:
            t.note += f" เพื่อเป็นค่า{b.purpose}"
        t.note = t.note[:200]


def add_return(db, b, *, amount, date, memo_no="", note=""):
    amount = round(float(amount or 0), 2)
    if amount <= 0:
        raise ValueError("ใส่จำนวนเงินที่คืน")
    if amount > remaining(b) + 0.004:
        raise ValueError(f"คืนได้ไม่เกินยอดค้าง {remaining(b):,.2f} บาท")
    r = FundReturn(borrow_id=b.id, date=date or datetime.now(), amount=amount,
                   memo_no=(memo_no or "").strip(), note=(note or "").strip()[:300])
    db.add(r); db.flush()
    if r not in b.returns:
        b.returns.append(r)
    from_n, to_n = names(db, b)
    for kind, aid, iid, text in (("out", b.to_account_id, b.to_item_id, f"คืนเงินยืมให้ {from_n}"),
                                 ("in", b.from_account_id, b.from_item_id, f"รับคืนเงินยืมจาก {to_n}")):
        db.add(FinanceTxn(account_id=aid, item_id=iid, fiscal_year=b.fiscal_year, date=r.date, kind=kind,
                          amount=amount, ref=r.memo_no or b.memo_no or "", note=text[:200], no_count=True, remark=r.note or "",
                          fund_borrow_id=b.id, fund_return_id=r.id))
    return r


def delete_return(db, r):
    db.query(FinanceTxn).filter_by(fund_return_id=r.id).delete(synchronize_session=False)
    db.delete(r)


def delete(db, b):
    db.query(FinanceTxn).filter_by(fund_borrow_id=b.id).delete(synchronize_session=False)
    db.delete(b)


def outstanding(db, fy=None):
    q = db.query(FundBorrow)
    if fy:
        q = q.filter(FundBorrow.fiscal_year == fy)
    return [b for b in q.order_by(FundBorrow.date) if remaining(b) > 0.004]


# ------------------------------------------------------------------ เอกสาร
def doc_names(db, b):
    """ชื่อในเอกสาร: มีหมวด = "เงินหมวด..." ไม่มีหมวด = "เงิน..." (ชื่อบัญชี)"""
    out = []
    for x, item in zip(names(db, b), (b.from_item_id, b.to_item_id)):
        out.append(x if x.startswith("เงิน") else ("เงินหมวด" if item else "เงิน") + x)
    return tuple(out)



def _sign(doc, name, role):
    from app.services.asset_dispose_set import _BLANK
    from app.services.build_templates import _sign_table
    _sign_table(doc, [[("ลงชื่อ ......................................", "center"),
                       (f"( {(name or '').strip() or _BLANK} )", "center"), (role, "center")]])


def _approve(doc, school):
    from app.services.asset_dispose_set import _director_line
    from app.services.build_templates import _p
    _p(doc, "", after=4)
    _p(doc, "ความเห็นผู้อำนวยการ", bold=True, indent=1.25, after=2)
    _p(doc, "(   )  อนุมัติ          (   )  ไม่อนุมัติ", indent=1.25, after=10)
    _sign(doc, school.director_name, _director_line(school))
    _p(doc, "วันที่ ........./............./..................", align="center", after=2)


def _officer(school):
    return (school.finance_officer_name or school.officer_name or "").strip()


def _render_borrow(doc, db, school, b):
    from app.services.asset_dispose_set import _d, _memo_header, _sname
    from app.services.build_templates import _p
    amt = float(b.amount or 0)
    src, dst = doc_names(db, b)
    _memo_header(doc, school, "ขออนุมัติยืมเงินระหว่างหมวดเงิน", b.memo_no, _d(b.date))
    why = b.reason or "." * 70
    _p(doc, f"ด้วย{_sname(school)} มีความจำเป็นต้องจ่าย{dst}"
            + (f" เพื่อเป็นค่า{b.purpose}" if b.purpose else "")
            + f" แต่{why}", align="justify", indent=1.25, after=2)
    _p(doc, f"งานการเงินจึงขออนุมัติยืม{src} จำนวน {amt:,.2f} บาท ({bahttext(amt)}) "
            f"ไปสำรองจ่ายเป็นค่าใช้จ่ายของ{dst}ก่อน และเมื่อได้รับเงินโอนหรือเงินจัดสรรแล้ว "
            f"จะดำเนินการส่งคืน{src}ทันที", align="justify", indent=1.25, after=2)
    _p(doc, "จึงเรียนมาเพื่อโปรดพิจารณาอนุมัติ", align="justify", indent=1.25, after=10)
    _sign(doc, _officer(school), "เจ้าหน้าที่การเงิน")
    head = (getattr(school, "finance_head_name", "") or "").strip()
    if head:
        _p(doc, "", after=4)
        _sign(doc, head, "หัวหน้าเจ้าหน้าที่การเงิน")
    _approve(doc, school)


def _render_return(doc, db, school, b, r):
    from app.services.asset_dispose_set import _d, _memo_header, _sname
    from app.services.build_templates import _p
    amt = float(r.amount or 0)
    src, dst = doc_names(db, b)
    _memo_header(doc, school, "ขออนุมัติส่งคืนเงินยืมระหว่างหมวดเงิน", r.memo_no, _d(r.date))
    ref = f" ตามบันทึกขออนุมัติยืมเงิน ที่ {b.memo_no}" if b.memo_no else ""
    _p(doc, f"ตามที่{_sname(school)} ได้รับอนุมัติให้ยืม{src} ไปสำรองจ่ายเป็นค่าใช้จ่ายของ{dst}"
            + ref + f" ลงวันที่ {_d(b.date)} จำนวน {float(b.amount or 0):,.2f} บาท นั้น",
       align="justify", indent=1.25, after=2)
    upto = sum(float(x.amount or 0) for x in b.returns if x.id <= r.id)
    left = round(float(b.amount or 0) - upto, 2)    # ยอดค้าง ณ การคืนครั้งนี้ (ไม่ใช่ยอดล่าสุด)
    rest = ("ครบตามจำนวนที่ยืมแล้ว" if left <= 0.004 else f"คงค้างส่งคืนอีก {left:,.2f} บาท")
    _p(doc, f"บัดนี้ได้รับ{dst}แล้ว งานการเงินจึงขออนุมัติส่งคืนเงินยืมเข้า{src} "
            f"จำนวน {amt:,.2f} บาท ({bahttext(amt)}) {rest}", align="justify", indent=1.25, after=2)
    _p(doc, "จึงเรียนมาเพื่อโปรดพิจารณาอนุมัติ", align="justify", indent=1.25, after=10)
    _sign(doc, _officer(school), "เจ้าหน้าที่การเงิน")
    _approve(doc, school)


def render(db, school, b, which="borrow", ret=None) -> str:
    from app.services.asset_dispose_set import _break, _new, _save
    from app.services.staff import school_for
    school = school_for(b, school)
    doc = _new()
    _break(doc)
    if which == "return" and ret is not None:
        _render_return(doc, db, school, b, ret)
        name = f"บันทึกส่งคืนเงินยืมระหว่างหมวด_{b.id}_{ret.id}"
    else:
        _render_borrow(doc, db, school, b)
        name = f"บันทึกขอยืมเงินระหว่างหมวด_{b.id}"
    return _save(doc, name)
