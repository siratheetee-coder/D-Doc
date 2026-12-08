# -*- coding: utf-8 -*-
"""
lunch.py - งานอาหารกลางวัน
โครงการอาหารกลางวันต่อปีการศึกษา: คำนวณงบ (นักเรียน x อัตรา/หัว/วัน x จำนวนวัน)
+ บัญชีรับ-จ่ายเงินอาหารกลางวัน + เชื่อมไปเรื่องจ้างเหมา (โมดูลจัดซื้อ)
ตารางใหม่สร้างอัตโนมัติด้วย init_school_db (ไม่ต้อง ALTER)
"""
import re
from datetime import datetime, timedelta

from app.services import school_calendar as sc, lunch_calendar as lcal, lunch_claim
from app.modules import parse_modules
from fastapi import APIRouter, Request, Depends, Form
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import (LunchProgram, LunchClass, LunchLedger, LunchHireRound,
                        LunchInstallment, LunchMenu, LunchStudent, LunchMeasure, Vendor,
                        FinanceAccount, FinanceTxn, Procurement)
from app.services.growth_ref import (classify_all, age_months,
                                     WH_LABELS, HA_LABELS, WA_LABELS)
from app.thai_utils import parse_be_date, be_date_input, current_fiscal_year, SCHOOL_LEVELS, thai_date
from app.templating import templates
from app.routers.pages import get_school, _to_int, _to_float, serve_generated

_DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
router = APIRouter()

PERIOD_TYPES = {"day": "รายวัน", "week": "รายสัปดาห์", "month": "รายเดือน"}

# ระดับชั้นมาตรฐาน (เติม 0 ได้ถ้าไม่มีชั้นนั้น)
DEFAULT_LEVELS = SCHOOL_LEVELS         # ใช้ลิสต์ร่วมจาก thai_utils (แหล่งความจริงเดียว)

OPERATE_MODES = {
    "hire": "จ้างเหมาประกอบอาหาร (ปรุงสำเร็จ) ร้าน/ผู้รับจ้างทำมาส่ง",
    "person": "จ้างบุคคลประกอบอาหาร (แม่ครัว) จ้างคนทำ + ซื้อวัตถุดิบให้ครบในตัว",
    "ingredient": "ซื้อวัตถุดิบมาทำเอง ไม่จ้างคน (ยืมเงิน)",
    "self": "โรงเรียนดำเนินการเอง (ไม่ออกเอกสารจัดซื้อจัดจ้าง)",
}

# ตัวอย่างเมนูอาหารกลางวัน
STD_MENUS = [
    {"main": "ข้าว + ผัดกะเพราไก่ ไข่ดาว", "dessert": "กล้วยน้ำว้า"},
    {"main": "ข้าว + แกงจืดเต้าหู้หมูสับ", "dessert": "ส้ม"},
    {"main": "ข้าว + ไข่พะโล้ + ผักลวก", "dessert": "มะละกอสุก"},
    {"main": "ข้าว + ผัดผักรวมใส่หมู", "dessert": "แตงโม"},
    {"main": "ก๋วยเตี๋ยวหมูตุ๋น ใส่ผัก", "dessert": "ฝรั่ง"},
    {"main": "ข้าว + ไก่ทอด + ต้มจืดผัก", "dessert": "สับปะรด"},
    {"main": "ข้าว + แกงเขียวหวานไก่", "dessert": "กล้วยบวชชี"},
    {"main": "ข้าว + หมูผัดขิง + ผักลวก", "dessert": "มะม่วงสุก"},
    {"main": "ข้าวผัดหมู/ไก่ ใส่ผัก", "dessert": "นมจืด + กล้วย"},
    {"main": "ข้าว + ปลาทอด + ต้มจืดฟัก", "dessert": "องุ่น"},
]


def lunch_rate(total: int) -> float:
    """อัตราเงินอุดหนุนต่อหัว/วัน ตามขนาดโรงเรียน (มติ ครม. 8 พ.ย. 2565)"""
    if total <= 0:
        return 0.0
    if total <= 40:
        return 36.0
    if total <= 100:
        return 27.0
    if total <= 120:
        return 24.0
    return 22.0


def _current_academic_year() -> int:
    """ปีการศึกษาปัจจุบัน (พ.ศ.) - เปิดเทอม พ.ค. ถึง มี.ค."""
    now = datetime.now()
    y = now.year + 543
    return y if now.month >= 4 else y - 1


def _ledger_totals(prog: LunchProgram, db=None) -> dict:
    if db is not None:                       # รวมรายการรับที่ดึงจากทะเบียนคุมเงิน (บัญชีที่เลือก)
        from app.services.lunch_finance import totals
        return totals(db, prog)
    rin = sum(l.amount or 0 for l in prog.ledger if l.kind == "in")
    rout = sum(l.amount or 0 for l in prog.ledger if l.kind == "out")
    return {"in": rin, "out": rout, "balance": rin - rout}


# ---------------- หน้าหลัก ----------------
@router.get("/lunch", response_class=HTMLResponse)
def lunch_home(request: Request, db: Session = Depends(get_db), year: int = 0, pid: int = 0):
    from app.routers.academic import _acad_year
    from app.services.lunch_dashboard import overview
    from app.services.lunch_finance import thai_short
    can_finance = bool(request.session.get("owner") or request.session.get("director")
                       or "finance" in parse_modules(request.session.get("mods", "")))
    dashboard = overview(db, _acad_year(db), year, pid, can_finance)
    return templates.TemplateResponse("lunch_home.html", {
        "request": request, "school": get_school(db), "dashboard": dashboard,
        "today_label": thai_short(dashboard["today"]),
        "calendar_link": sc.settings_link(dashboard["year"],
            f"/lunch?year={dashboard['year']}&pid={dashboard['program'].id if dashboard['program'] else 0}"),
        "setup": _lunch_setup(db),
    })


def _lunch_setup(db):
    """ขั้นเริ่มต้นของโครงการปีการศึกษาปัจจุบัน (ปีจากตั้งค่าโรงเรียน เหมือนงานวิชาการ)"""
    from app.routers.academic import _acad_year
    from app.services.module_setup import lunch_steps
    return lunch_steps(db, _acad_year(db))


# ---------------- ตั้งค่า/แก้ไขโครงการ ----------------
@router.get("/lunch/setup", response_class=HTMLResponse)
def lunch_setup_new(request: Request, db: Session = Depends(get_db)):
    return _setup_form(request, db, None)


@router.get("/lunch/{pid}/edit", response_class=HTMLResponse)
def lunch_setup_edit(pid: int, request: Request, db: Session = Depends(get_db)):
    prog = db.get(LunchProgram, pid)
    if not prog:
        return RedirectResponse("/lunch", status_code=303)
    return _setup_form(request, db, prog)


def _setup_form(request, db, prog):
    from_roster = False
    if prog and prog.classes:
        levels = [{"level": c.level, "num": c.num_students or 0} for c in prog.classes]
    else:
        # โครงการใหม่: ดึงจำนวนนักเรียนแต่ละชั้นจากทะเบียนนักเรียนกลางให้อัตโนมัติ
        from app.models import Student
        from collections import Counter
        counts = Counter((s.level or "").strip() for s in db.query(Student).all()
                         if (s.level or "").strip())
        ordered = list(DEFAULT_LEVELS) + [lv for lv in counts if lv not in DEFAULT_LEVELS]
        levels = [{"level": lv, "num": counts.get(lv, 0)} for lv in ordered]
        from_roster = bool(counts)
    from app.models import Person
    from app.services.lunch_finance import default_account
    persons = db.query(Person).order_by(Person.name).all()
    accounts = db.query(FinanceAccount).order_by(FinanceAccount.name).all()
    pre = prog.finance_account_id if prog and prog.finance_account_id else (getattr(default_account(db), "id", None))
    return templates.TemplateResponse("lunch_setup.html", {
        "accounts": accounts, "account_pre": pre,
        "items_map": __import__("app.routers.finance", fromlist=["x"])._items_tree_map(db, current_fiscal_year()),
        "item_pre": prog.finance_item_id if prog else None,
        "request": request, "school": get_school(db), "p": prog,
        "levels": levels, "modes": OPERATE_MODES, "from_roster": from_roster,
        "default_year": prog.year if prog else _current_academic_year(),
        "persons": persons,
    })


@router.post("/lunch/save")
async def lunch_save(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    pid = _to_int(form.get("pid"), 0)
    prog = db.get(LunchProgram, pid) if pid else None
    if not prog:
        prog = LunchProgram()
        db.add(prog)
    if prog.id and (form.get('operate_mode') or 'hire')!=prog.operate_mode:
        for rnd in prog.rounds:
            try:lunch_claim.guard_source(db,rnd)
            except ValueError as e:return _calendar_error(f'/lunch/{prog.id}',e)
    prog.year = _to_int(form.get("year"), _current_academic_year())
    prog.days = _to_int(form.get("days"), 200)
    prog.operate_mode = form.get("operate_mode") or "hire"
    prog.funding_org = (form.get("funding_org") or "").strip()
    prog.lunch_officer = (form.get("lunch_officer") or "").strip()
    prog.note = (form.get("note") or "").strip()
    # บัญชีเงินอาหารกลางวัน: โครงการใหม่ตั้งได้เลย · โครงการเดิมที่มีรายการคัดลอกไปบัญชีอื่น
    # ต้องยืนยันการย้ายก่อน (บอกจำนวนและยอด) จึงยังไม่เปลี่ยนตรงนี้
    new_acc = _to_int(form.get("finance_account_id"), 0) or None
    move_to = None
    if new_acc != prog.finance_account_id:
        from app.services.lunch_finance import move_preview
        if prog.id and new_acc and move_preview(db, prog, new_acc)["n"]:
            move_to = new_acc
        else:
            prog.finance_account_id = new_acc
    from app.models import AccountItem
    _it = db.get(AccountItem, _to_int(form.get("finance_item_id"), 0) or 0)
    prog.finance_item_id = _it.id if _it and _it.account_id == (move_to or prog.finance_account_id) else None

    # ระดับชั้น (ล้างของเดิม สร้างใหม่ตามที่กรอก)
    prog.classes.clear()
    db.flush()
    levels = form.getlist("level")
    nums = form.getlist("num")
    total = 0
    for i, lv in enumerate(levels):
        lv = (lv or "").strip()
        n = _to_int(nums[i] if i < len(nums) else 0, 0)
        if not lv:
            continue
        prog.classes.append(LunchClass(seq=i, level=lv, num_students=n))
        total += n

    # อัตราต่อหัว: ถ้ากรอกมาใช้ตามนั้น ไม่งั้นเลือกอัตโนมัติตามขนาด
    rate = _to_float(form.get("rate_per_head"), 0.0)
    prog.rate_per_head = rate if rate > 0 else lunch_rate(total)

    db.commit()
    if move_to:
        return RedirectResponse(f"/lunch/{prog.id}/finance-account?to={move_to}", status_code=303)
    return RedirectResponse(f"/lunch/{prog.id}", status_code=303)


@router.get("/lunch/{pid}/finance-account", response_class=HTMLResponse)
def lunch_move_finance_page(pid: int, request: Request, to: int = 0, db: Session = Depends(get_db)):
    """ยืนยันย้ายรายการที่หน้าอาหารกลางวันเคยคัดลอกไปบัญชีเดิม (มักเป็นบัญชี "อาหารกลางวัน" ที่ระบบสร้าง)
    ไปบัญชีที่เลือก บอกจำนวนและยอดก่อน (เจ้าของกำหนด)"""
    from app.services.lunch_finance import move_preview
    prog, acc = db.get(LunchProgram, pid), db.get(FinanceAccount, to)
    if not prog or not acc:
        return RedirectResponse("/lunch", status_code=303)
    return templates.TemplateResponse("lunch_move_finance.html", {
        "request": request, "school": get_school(db), "p": prog, "acc": acc,
        "pv": move_preview(db, prog, acc.id),
        "current": db.get(FinanceAccount, prog.finance_account_id) if prog.finance_account_id else None,
    })


@router.post("/lunch/{pid}/finance-account")
def lunch_move_finance(pid: int, to: int = Form(0), db: Session = Depends(get_db)):
    from app.services.lunch_finance import move
    prog, acc = db.get(LunchProgram, pid), db.get(FinanceAccount, to)
    if not prog or not acc:
        return RedirectResponse("/lunch", status_code=303)
    for rnd in prog.rounds:
        for claim in lunch_claim.view_map(db,rnd).values():
            if db.query(FinanceTxn).filter_by(disburse_id=claim['id']).first():
                return _calendar_error(f'/lunch/{pid}','มีงวดที่จ่ายผ่านการเงินแล้ว กรุณายกเลิกการบันทึกจ่ายก่อนย้ายบัญชี')
    n = move(db, prog, acc.id)
    db.commit()
    return RedirectResponse(f"/lunch/{pid}?moved={n}", status_code=303)


@router.post("/lunch/{pid}/delete")
def lunch_delete(pid: int, db: Session = Depends(get_db)):
    prog = db.get(LunchProgram, pid)
    if prog:
        for rnd in prog.rounds:
            try:lunch_claim.guard_source(db,rnd)
            except ValueError as e:return _calendar_error(f'/lunch/{pid}',e)
        # ลบรายการคู่ในการเงินก่อน (cascade ลบ LunchLedger แต่ไม่ลบ FinanceTxn ให้)
        for l in list(prog.ledger):
            _unmirror_finance(db, l)
        db.delete(prog)
        db.commit()
    return RedirectResponse("/lunch", status_code=303)


@router.post("/lunch/{pid}/duplicate")
def lunch_duplicate(pid: int, db: Session = Depends(get_db)):
    """คัดลอกโครงการ (ปีถัดไป): ก็อปตั้งค่า + ชั้นเรียน/จำนวนนักเรียน
    ไม่ก็อปรอบ/เมนู/บัญชี (เป็นข้อมูลรายช่วง เริ่มใหม่)"""
    from app.models import LunchClass
    src = db.get(LunchProgram, pid)
    if not src:
        return RedirectResponse("/lunch", status_code=303)
    new = LunchProgram(year=(src.year or _current_academic_year()) + 1,
                       days=src.days, rate_per_head=src.rate_per_head,
                       operate_mode=src.operate_mode, funding_org=src.funding_org,
                       lunch_officer=src.lunch_officer, note=src.note, pool=0)
    db.add(new); db.flush()
    for c in sorted(src.classes, key=lambda x: (x.seq, x.id)):
        db.add(LunchClass(program_id=new.id, seq=c.seq, level=c.level,
                          num_students=c.num_students))
    db.commit()
    return RedirectResponse(f"/lunch/{new.id}", status_code=303)


# ---------------- ภาวะโภชนาการ (เมนูของตัวเอง - ต้องมาก่อน /lunch/{pid}) ----------------
@router.get("/lunch/nutrition", response_class=HTMLResponse)
def nutrition_page(request: Request, db: Session = Depends(get_db), year: str = ""):
    """หน้าภาวะโภชนาการ (อ่าน/เขียนทะเบียนกลางร่วมกับหน้าทะเบียนนักเรียนและสมุดพก ปพ.6)"""
    from app.services import growth
    yr = _to_int(year, 0) or growth.current_academic_year()
    ctx = growth.build_ctx(db, yr)
    ctx.update({"request": request, "school": get_school(db), "slots": growth.SLOTS,
                "years": growth.available_years(db), "today_be": be_date_input(datetime.now()),
                "page_title": "ภาวะโภชนาการนักเรียน", "page_url": "/lunch/nutrition",
                "report_url": "/lunch/nutrition/report.docx"})
    return templates.TemplateResponse("growth.html", ctx)


# ---------------- รายละเอียดโครงการ + บัญชีรับ-จ่าย ----------------
def _latest_pid(db):
    p = db.query(LunchProgram).order_by(LunchProgram.year.desc(), LunchProgram.id.desc()).first()
    return p.id if p else None


@router.get("/lunch/recipes")
def recipes_latest(db: Session = Depends(get_db)):
    """ทางลัดจากช่องค้นหา: เปิดสูตรอาหารของโครงการล่าสุด"""
    pid = _latest_pid(db)
    return RedirectResponse(f"/lunch/{pid}/recipes" if pid else "/lunch", status_code=303)


@router.get("/lunch/shopping")
def shopping_latest(db: Session = Depends(get_db)):
    pid = _latest_pid(db)
    return RedirectResponse(f"/lunch/{pid}/shopping" if pid else "/lunch", status_code=303)


@router.get("/lunch/{pid}", response_class=HTMLResponse)
def lunch_detail(pid: int, request: Request, db: Session = Depends(get_db)):
    prog = db.get(LunchProgram, pid)
    if not prog:
        return RedirectResponse("/lunch", status_code=303)
    from app.services import lunch_finance as lf
    incomes = lf.account_incomes(db, prog)
    items = [dict(l=l, t=None, date=l.date, detail=l.detail, ref=l.ref, kind=l.kind, amount=l.amount or 0,
                  key=(l.date or datetime.min, 0, l.id)) for l in prog.ledger]
    items += [dict(l=None, t=t, date=t.date, detail=t.note or t.category or "รับเงินอาหารกลางวัน", ref=t.ref,
                   kind="in", amount=t.amount or 0, key=(t.date or datetime.min, 1, t.id)) for t in incomes]
    items.sort(key=lambda r: r["key"])
    running = 0.0
    for r in items:                          # ยอดคงเหลือสะสมต่อรายการ
        running += r["amount"] if r["kind"] == "in" else -r["amount"]
        r["running"] = running
    dups = lf.duplicates([(r["detail"], r["date"], r["amount"]) for r in items if r["kind"] == "in"])
    acc = db.get(FinanceAccount, prog.finance_account_id) if prog.finance_account_id else None
    years = [prog.year - 1, prog.year, prog.year + 1]
    return templates.TemplateResponse("lunch_detail.html", {
        "request": request, "school": get_school(db), "p": prog,
        "rows": items, "totals": _ledger_totals(prog, db), "acc": acc, "dups": dups,
        "years": years, "year_range": lf.year_range_text, "txn_year": lf.txn_year,
        "err": request.query_params.get("err", ""),
        "modes": OPERATE_MODES, "auto_rate": lunch_rate(prog.total_students),
    })


@router.post("/lunch/{pid}/ledger/add")
def lunch_ledger_add(pid: int, db: Session = Depends(get_db),
                     date: str = Form(""), kind: str = Form("in"),
                     detail: str = Form(""), amount: str = Form(""),
                     ref: str = Form("")):
    prog = db.get(LunchProgram, pid)
    if not prog:
        return RedirectResponse("/lunch", status_code=303)
    if kind != "out" and prog.finance_account_id:
        from urllib.parse import quote
        return RedirectResponse(f"/lunch/{pid}?err=" + quote("รายการรับให้การเงินลงที่ทะเบียนคุมเงิน แล้วจะขึ้นที่นี่เอง"),
                                status_code=303)
    led = LunchLedger(
        program_id=pid, date=parse_be_date(date) or datetime.now(),
        kind=("out" if kind == "out" else "in"), detail=detail.strip(),
        amount=_to_float(amount, 0.0), ref=ref.strip(),
    )
    db.add(led)
    db.flush()
    _mirror_finance(db, led)     # สะท้อนเข้าบัญชีการเงินหลัก
    db.commit()
    return RedirectResponse(f"/lunch/{pid}", status_code=303)


@router.post("/lunch/ledger/{lid}/delete")
def lunch_ledger_delete(lid: int, db: Session = Depends(get_db)):
    row = db.get(LunchLedger, lid)
    pid = row.program_id if row else None
    if row:
        t=db.get(FinanceTxn,row.finance_txn_id) if row.finance_txn_id else None
        from app.models import DisburseMemo
        memo=db.get(DisburseMemo,t.disburse_id) if t and t.disburse_id else None
        if memo and lunch_claim.link_of(db,memo):
            return _calendar_error(f'/lunch/{pid}','รายการนี้จ่ายจากการเงิน ให้ยกเลิกการบันทึกจ่ายที่บันทึกขอเบิกต้นทาง')
        _delete_ledger(db, row)
        db.commit()
    return RedirectResponse(f"/lunch/{pid}" if pid else "/lunch", status_code=303)


@router.get("/lunch/ledger/{lid}/receipt.docx")
def lunch_receipt_docx(lid: int, db: Session = Depends(get_db)):
    """ใบสำคัญรับเงินของรายการรับหรือจ่ายในบัญชีอาหารกลางวัน (ฟอร์มกลาง ตารางรายการ/จำนวนเงิน)"""
    from app.services.lunch_receipt import render_ledger_voucher
    led = db.get(LunchLedger, lid)
    if not led:
        return RedirectResponse("/lunch", status_code=303)
    path = render_ledger_voucher(get_school(db), led.program, led, _ledger_vendor(db, led))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/lunch/ledger/{lid}/official-receipt.docx")
def lunch_official_receipt_docx(lid: int, db: Session = Depends(get_db)):
    """ใบเสร็จรับเงินที่โรงเรียนออกให้ อปท. (เฉพาะรายการรับ) ต้นฉบับ + สำเนา"""
    from app.services.lunch_receipt import render_official_receipt
    led = db.get(LunchLedger, lid)
    if not led or led.kind != "in":
        return RedirectResponse(f"/lunch/{led.program_id}" if led else "/lunch", status_code=303)
    path = render_official_receipt(get_school(db), led.program, led)
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def _lunch_income(db, pid, tid):
    """รายการรับในบัญชีของโครงการนี้ (ไม่ใช่รายการที่หน้าอาหารกลางวันคัดลอกไปเอง) หรือ None"""
    from app.services.lunch_finance import mirror_map
    prog, t = db.get(LunchProgram, pid), db.get(FinanceTxn, tid)
    if not prog or not t or t.kind != "in" or not prog.finance_account_id \
            or t.account_id != prog.finance_account_id or t.id in mirror_map(db):
        return prog, None
    return prog, t


@router.post("/lunch/{pid}/income/{tid}/year")
def lunch_income_year(pid: int, tid: int, lunch_year: int = Form(0), db: Session = Depends(get_db)):
    """เปลี่ยนว่ารายการรับนี้ใช้กับโครงการปีการศึกษาไหน (ตั้งตามวันที่รับเป็นค่าเริ่มต้น)"""
    from app.services.lunch_finance import lunch_year_of
    prog, t = _lunch_income(db, pid, tid)
    if t is not None and 2500 <= lunch_year <= 2800:
        t.lunch_year = None if lunch_year == lunch_year_of(t.date) else lunch_year
        db.commit()
    return RedirectResponse(f"/lunch/{pid}#ledger", status_code=303)


def _income_as_ledger(t):
    from types import SimpleNamespace
    return SimpleNamespace(id=f"f{t.id}", kind="in", amount=t.amount or 0, date=t.date, ref=t.ref or "",
                           detail=t.note or t.category or "")


@router.get("/lunch/{pid}/income/{tid}/receipt.docx")
def lunch_income_voucher(pid: int, tid: int, db: Session = Depends(get_db)):
    from app.services.lunch_receipt import render_ledger_voucher
    prog, t = _lunch_income(db, pid, tid)
    if t is None:
        return RedirectResponse(f"/lunch/{pid}" if prog else "/lunch", status_code=303)
    return serve_generated(render_ledger_voucher(get_school(db), prog, _income_as_ledger(t)),
                           "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/lunch/{pid}/income/{tid}/official-receipt.docx")
def lunch_income_official(pid: int, tid: int, db: Session = Depends(get_db)):
    from app.services.lunch_receipt import render_official_receipt
    prog, t = _lunch_income(db, pid, tid)
    if t is None:
        return RedirectResponse(f"/lunch/{pid}" if prog else "/lunch", status_code=303)
    return serve_generated(render_official_receipt(get_school(db), prog, _income_as_ledger(t)),
                           "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def _ledger_vendor(db, led):
    """ผู้รับเงินของรายการจ่าย = ผู้รับจ้าง/ร้านของรอบ (รายการที่ระบบสร้างจากรอบหรืองวด)"""
    rnd = db.get(LunchHireRound, led.round_id) if led.round_id else None
    if rnd is None and led.installment_id:
        inst = db.get(LunchInstallment, led.installment_id)
        rnd = inst.round if inst else None
    return rnd.vendor if rnd is not None else None


# ---------------- จ้างเหมารายรอบ ----------------
def _weekday_count(start, end) -> int:
    """นับวันจันทร์-ศุกร์ระหว่างสองวันที่ (รวมปลายทาง) ใช้เสนอจำนวนวันทำการ"""
    if not start or not end or end < start:
        return 0
    n, cur = 0, start
    while cur <= end:
        if cur.weekday() < 5:
            n += 1
        cur = cur.fromordinal(cur.toordinal() + 1)
    return n


LUNCH_ACCOUNT_NAME = "อาหารกลางวัน"


def _ensure_lunch_account(db: Session) -> FinanceAccount:
    """หา/สร้างบัญชี 'อาหารกลางวัน' ในโมดูลการเงิน (ปลายทางที่รายการอาหารกลางวันไปสะท้อน)"""
    acc = db.query(FinanceAccount).filter_by(name=LUNCH_ACCOUNT_NAME).first()
    if not acc:
        acc = FinanceAccount(name=LUNCH_ACCOUNT_NAME, deposit_type="agency",
                             note="เชื่อมอัตโนมัติจากงานอาหารกลางวัน")
        db.add(acc)
        db.flush()
    return acc


def _mirror_finance(db: Session, ledger: LunchLedger) -> None:
    """สร้าง/อัปเดตรายการคู่ใน FinanceTxn (บัญชีอาหารกลางวัน) ให้ตรงกับรายการบัญชีอาหารกลางวัน 1 แถว
    -> ยอดรับ-จ่ายอาหารกลางวันไปโผล่ในงบการเงินรวม/รายงานเงินคงเหลือ"""
    prog = ledger.program or db.get(LunchProgram, ledger.program_id)
    acc = (db.get(FinanceAccount, prog.finance_account_id) if prog and prog.finance_account_id else None) \
        or _ensure_lunch_account(db)
    d = ledger.date or datetime.now()
    txn = db.get(FinanceTxn, ledger.finance_txn_id) if ledger.finance_txn_id else None
    if not txn:
        txn = FinanceTxn(account_id=acc.id, fiscal_year=current_fiscal_year(d))
        db.add(txn)
    if txn.disburse_id and txn.linked_existing and (txn.account_id != acc.id or txn.fiscal_year != current_fiscal_year(d) or round(txn.amount or 0, 2) != round(ledger.amount or 0, 2)):
        from app.models import DisburseMemo
        memo = db.get(DisburseMemo, txn.disburse_id)
        if memo:
            memo.status = 'อนุมัติ'
        txn.disburse_id = None
        txn.linked_existing = False
    from app.services.lunch_finance import item_for
    iid = item_for(db, prog, acc.id, current_fiscal_year(d))
    if iid or txn.account_id != acc.id or txn.fiscal_year != current_fiscal_year(d):
        txn.item_id = iid
    txn.account_id = acc.id
    txn.fiscal_year = current_fiscal_year(d)
    txn.date = d
    txn.kind = ledger.kind
    txn.amount = ledger.amount or 0
    txn.category = LUNCH_ACCOUNT_NAME
    txn.ref = ledger.ref or ""
    txn.note = ledger.detail or ""
    db.flush()
    ledger.finance_txn_id = txn.id


def _unmirror_finance(db: Session, ledger: LunchLedger) -> None:
    """ลบรายการคู่ในการเงินเมื่อรายการบัญชีอาหารกลางวันถูกลบ"""
    if ledger.finance_txn_id:
        t = db.get(FinanceTxn, ledger.finance_txn_id)
        if t:
            if t.disburse_id:
                from app.models import DisburseMemo
                memo = db.get(DisburseMemo, t.disburse_id)
                if memo:
                    memo.status = 'อนุมัติ'
            db.delete(t)
        ledger.finance_txn_id = None


def _delete_ledger(db: Session, ledger: LunchLedger) -> None:
    """ลบรายการบัญชีอาหารกลางวัน + รายการคู่ในการเงิน"""
    _unmirror_finance(db, ledger)
    db.delete(ledger)


def _sync_round_procurement(db: Session, rnd: LunchHireRound) -> None:
    """ผูกใบสั่งจ้างของรอบกับ 'เรื่องจัดจ้าง' ในงานพัสดุ เมื่อกรอกเลขที่ใบสั่งจ้างแล้ว
    -> เลขที่ใบสั่งจ้างไปโผล่ในทะเบียนคุมการจัดจ้างอัตโนมัติ (ไม่ต้องสร้างเรื่องเอง)"""
    if not (rnd.order_no or "").strip():
        return   # ยังไม่ออกใบสั่งจ้าง -> ไม่สร้างเรื่อง (กันทะเบียนรก)
    prog = rnd.program
    fy = current_fiscal_year(rnd.order_date) if rnd.order_date else (prog.year or current_fiscal_year())
    subject = f"จ้างเหมาประกอบอาหารกลางวัน รอบที่ {rnd.seq} ปีการศึกษา {prog.year}"
    proc = db.get(Procurement, rnd.procurement_id) if rnd.procurement_id else None
    if not proc:
        proc = Procurement(fiscal_year=fy, subject=subject, proc_type="จ้าง",
                           method="เฉพาะเจาะจง", proc_case="normal",
                           budget_source=prog.funding_org or "เงินอุดหนุนอาหารกลางวัน")
        db.add(proc)
        db.flush()
        rnd.procurement_id = proc.id
    proc.fiscal_year = fy
    proc.proc_type = "จ้าง"
    # จ้างเหมาประกอบอาหารเป็นการจัดจ้างตาม พ.ร.บ.ฯ วิธีเฉพาะเจาะจง (ม.56 วรรคหนึ่ง (2)(ข))
    # ไม่ใช่ ว.119 ตารางที่ 2 -> ต้องใช้ชุดเอกสารเต็มรูป (เคยตั้งผิดเป็น w119t2)
    if (proc.proc_case or "") in ("", "w119t2"):
        proc.proc_case = "normal"
    proc.subject = subject
    proc.order_no = (rnd.order_no or "").strip()
    proc.order_date = rnd.order_date
    proc.total_amount = rnd.amount or 0
    proc.vendor_id = rnd.vendor_id
    proc.status = ("เบิกจ่ายแล้ว" if rnd.status == "จ่ายแล้ว"
                   else "อนุมัติ" if rnd.status == "จ้างแล้ว" else "ร่าง")


def round_ingredient_total(rnd) -> float:
    """ค่าวัตถุดิบจริงที่ครูกรอกไว้ในช่วงวันของรอบนี้ (โหมดซื้อวัตถุดิบ/แม่ครัว)"""
    sd = rnd.start_date.date() if rnd.start_date else None
    ed = rnd.end_date.date() if rnd.end_date else None
    if not (sd and ed):
        return 0.0
    total = 0.0
    for ig in rnd.program.ingredients:
        d = ig.date.date() if ig.date else None
        if d and sd <= d <= ed:
            total += (ig.quantity or 0) * (ig.unit_price or 0)
    return round(total, 2)


def round_spend(rnd) -> float:
    """ยอดเงินที่จ่ายจริงของรอบนี้ - ใช้ลงบัญชี (คิดคนละแบบตามโหมดดำเนินการ)

    hire (จ้างเหมา)     = วงเงินตามสัญญาที่กรอกไว้ (rnd.amount)
    person (จ้างแม่ครัว) = ค่าจ้างแม่ครัว + ค่าเชื้อเพลิง + ค่าวัตถุดิบจริง
    ingredient (ซื้อเอง) = ค่าเชื้อเพลิง + ค่าวัตถุดิบจริง

    สองโหมดหลังไม่ใช้ rnd.amount เพราะเลิกแบ่งงวด/ไม่มีวงเงินเหมาตายตัวแล้ว
    ยอดจริงมาจากวัตถุดิบที่ครูกรอกรายวัน (ถ้าใช้ rnd.amount จะลงบัญชีเป็น 0 ทั้งที่จ่ายเงินไปแล้ว)
    """
    mode = getattr(rnd.program, "operate_mode", "hire")
    if mode in ("person", "ingredient"):
        wage = float(getattr(rnd, "cook_wage", 0) or 0) if mode == "person" else 0.0
        fuel = float(getattr(rnd, "fuel_cost", 0) or 0)
        return round(round_ingredient_total(rnd) + fuel + wage, 2)
    from app.services.lunch_meals import pays_by_round
    if pays_by_round(rnd) and rnd.installments:     # จ่ายครั้งเดียวทั้งรอบ: รวมค่าจ้างทุกงวด (คิดจากยอดนักเรียน)
        return round(sum(float(i.amount or 0) for i in rnd.installments), 2)
    return round(float(rnd.amount or 0), 2)


def _round_ledger_detail(rnd) -> str:
    """ข้อความในบัญชี - ต้องบอกให้ตรงว่าเป็นค่าอะไร (เดิมเขียน "จ้างเหมา" ทุกโหมด)"""
    mode = getattr(rnd.program, "operate_mode", "hire")
    if mode in ("person", "ingredient") and getattr(rnd, "loan_id", None):
        # วัตถุดิบ/เชื้อเพลิงจ่ายจากเงินยืมแล้ว รายการปิดรอบเหลือค่าจ้าง + ส่วนที่เงินยืมไม่พอ
        from app.services.lunch_loan import close_info
        base = close_info(rnd)[1] or "ปิดรอบ"
        detail = f"{base} รอบที่ {rnd.seq} (วัตถุดิบจ่ายจากเงินยืมแล้ว)"
        return detail
    if mode == "person":
        parts = []
        if float(getattr(rnd, "cook_wage", 0) or 0):
            parts.append("ค่าจ้างบุคคลประกอบอาหารกลางวัน")
        if round_ingredient_total(rnd):
            parts.append("ค่าวัตถุดิบ")
        if float(getattr(rnd, "fuel_cost", 0) or 0):
            parts.append("ค่าเชื้อเพลิง")
        base = " + ".join(parts) or "ค่าจ้างบุคคลประกอบอาหารกลางวัน"
    elif mode == "ingredient":
        base = "ค่าวัตถุดิบประกอบอาหารกลางวัน"
        if float(getattr(rnd, "fuel_cost", 0) or 0):
            base += " + ค่าเชื้อเพลิง"
    else:
        base = "ค่าจ้างเหมาอาหารกลางวัน"
    detail = f"{base} รอบที่ {rnd.seq}"
    if rnd.start_date and rnd.end_date:
        detail += f" ({be_date_input(rnd.start_date)}-{be_date_input(rnd.end_date)})"
    return detail


def resync_program_ledger(db: Session, prog) -> None:
    """คิดยอดในบัญชีใหม่ทุกรอบที่ 'จ่ายแล้ว' ของโครงการนี้

    ต้องเรียกทุกครั้งที่วัตถุดิบเปลี่ยน (เพิ่ม/แก้/ลบ/คัดลอก) เพราะโหมดซื้อวัตถุดิบ
    และโหมดแม่ครัวคิดยอดลงบัญชีจากวัตถุดิบจริง ถ้าไม่คิดใหม่ ยอดในบัญชีจะค้างของเก่า
    """
    if not prog or getattr(prog, "operate_mode", "hire") not in ("person", "ingredient"):
        return
    for rnd in prog.rounds:
        if rnd.status == "จ่ายแล้ว":
            _sync_round_ledger(db, rnd)


def _sync_round_ledger(db: Session, rnd: LunchHireRound) -> None:
    """ผูกบัญชีอัตโนมัติ: รอบที่ 'จ่ายแล้ว' -> มีรายการจ่ายในบัญชี (1 รอบ = 1 รายการ)
    ถ้ายังไม่จ่าย/ลบรอบ/ยอดเป็น 0 -> ลบรายการบัญชีที่ผูกไว้"""
    existing = db.query(LunchLedger).filter_by(round_id=rnd.id).first()
    if lunch_claim.view_map(db,rnd).get(f'r:{rnd.id}'):return
    amount = round_spend(rnd)
    if getattr(rnd, "loan_id", None):
        # ค่าวัตถุดิบที่จ่ายจากเงินยืมลงบัญชีไปแล้วตอนจ่ายเงินยืม/รับคืน ไม่นับซ้ำ
        from app.services.lunch_loan import close_info
        amount = close_info(rnd)[0]
    if rnd.status == "จ่ายแล้ว" and amount > 0:
        detail = _round_ledger_detail(rnd)
        d = getattr(rnd, "paid_date", None) or rnd.end_date or rnd.start_date or datetime.now()
        if existing:
            existing.amount = amount
            existing.detail = detail
            existing.date = d
            existing.procurement_id = rnd.procurement_id
            led = existing
        else:
            led = LunchLedger(program_id=rnd.program_id, round_id=rnd.id, kind="out",
                              detail=detail, amount=amount, date=d,
                              procurement_id=rnd.procurement_id)
            db.add(led)
        db.flush()
        _mirror_finance(db, led)
    elif existing:
        from app.services import lunch_close_pay
        lunch_close_pay.release(db, rnd, existing)
        _delete_ledger(db, existing)


def _lunch_holidays(prog) -> dict:
    """วันหยุดราชการ (ISO ค.ศ.) ครอบคลุมปีการศึกษาของโครงการ (พ.ค.-มี.ค.) เผื่อ +/-1"""
    from app.services.thai_holidays import holiday_map
    base = (prog.year or 2568) - 543
    result=holiday_map([base - 1, base, base + 1])
    from sqlalchemy.orm import object_session
    from app.services.academic import holiday_map as school_holidays,academic_ce_year
    db=object_session(prog)
    if db:
        for (month,day),name in school_holidays(prog.year,db).items():
            try:result[datetime(academic_ce_year(prog.year,month),month,day).date().isoformat()]=name
            except ValueError:pass
    return result


def _rounds_page(request, db, prog, edit=None):
    vendors = db.query(Vendor).order_by(Vendor.name).all()
    from app.services.lunch_dashboard import round_card, MODE_LABELS
    cards = [round_card(db, r) for r in prog.rounds]
    cards.sort(key=lambda c: (c["complete"], -(c["r"].start_date or datetime.min).toordinal(), -c["r"].id))
    returned = sum(float(l.amount or 0) for l in prog.ledger if l.kind == "in" and l.loan_return_id)
    paid = round(sum(float(l.amount or 0) for l in prog.ledger if l.kind == "out") - returned, 2)
    committed = sum(r.amount or 0 for r in prog.rounds)
    choices = db.query(LunchProgram).filter(LunchProgram.year == prog.year,
        (LunchProgram.pool == 0) | LunchProgram.pool.is_(None)).order_by(LunchProgram.id.desc()).all()
    return templates.TemplateResponse("lunch_rounds.html", {
        "request": request, "school": get_school(db), "p": prog,
        "rounds": prog.rounds, "vendors": vendors, "periods": PERIOD_TYPES,
        "edit": edit, "paid": paid, "committed": committed,
        "round_cards": cards, "returned": returned, "mode_labels": MODE_LABELS, "program_choices": choices,
        "complete_count": sum(c["complete"] for c in cards), "active_count": sum(not c["complete"] for c in cards),
        "default_period": "month", "holidays": _lunch_holidays(prog),
        "school_days":sc.state(db,prog.year),"calendar_link":sc.settings_link(prog.year,request.url.path),
    })


@router.get("/lunch/{pid}/rounds", response_class=HTMLResponse)
def rounds_page(pid: int, request: Request, db: Session = Depends(get_db)):
    prog = db.get(LunchProgram, pid)
    if not prog:
        return RedirectResponse("/lunch", status_code=303)
    return _rounds_page(request, db, prog)


@router.get("/lunch/round/{rid}/edit", response_class=HTMLResponse)
def round_edit(rid: int, request: Request, db: Session = Depends(get_db)):
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    return _rounds_page(request, db, rnd.program, edit=rnd)


def _maybe_new_vendor(db, form):
    """ถ้ากรอกชื่อผู้รับจ้างใหม่ในฟอร์ม -> สร้าง Vendor แล้วคืน id (ไม่งั้นคืน None)"""
    name = (form.get("nv_name") or "").strip()
    if not name:
        return None
    v = Vendor(
        name=name,
        owner_name=(form.get("nv_owner") or "").strip(),
        tax_id=(form.get("nv_tax") or "").strip(),
        phone=(form.get("nv_phone") or "").strip(),
        address=(form.get("nv_address") or "").strip(),
        bank_account=(form.get("nv_bank") or "").strip(),
    )
    db.add(v)
    db.flush()
    return v.id


def _populate_round(rnd, form, db):
    old_range=(rnd.start_date,rnd.end_date);old_status=rnd.status;new_record=rnd.id is None
    # รายวัน/สัปดาห์/เดือน เลิกให้เลือกแล้ว: ไม่ได้ใช้คำนวณหรือออกเอกสาร ช่วงวันที่บอกอยู่แล้ว
    # (เจ้าของถามว่าจำเป็นไหม) คอลัมน์ยังอยู่ เก็บค่าเดิมไว้ไม่ทับ
    rnd.period_type = form.get("period_type") or rnd.period_type or "month"
    rnd.start_date = parse_be_date(form.get("start_date") or "")
    rnd.end_date = parse_be_date(form.get("end_date") or "")
    rnd.days = _to_int(form.get("days"), 0)
    new_vid = _maybe_new_vendor(db, form)
    rnd.vendor_id = new_vid or (_to_int(form.get("vendor_id"), 0) or None)
    rnd.amount = _to_float(form.get("amount"), 0.0)
    if "cook_wage" in form:                                 # ค่าจ้างแม่ครัวต่อรอบ
        rnd.cook_wage = _to_float(form.get("cook_wage"), 0.0)
    if "fuel_cost" in form:                                 # ค่าเชื้อเพลิงประกอบอาหารต่อรอบ
        rnd.fuel_cost = _to_float(form.get("fuel_cost"), 0.0)
    rnd.procurement_id = _to_int(form.get("procurement_id"), 0) or None
    rnd.order_no = (form.get("order_no") or "").strip()
    rnd.order_date = parse_be_date(form.get("order_date") or "")
    rnd.status = form.get("status") or "ร่าง"
    rnd.note = (form.get("note") or "").strip()
    if new_record or old_range!=(rnd.start_date,rnd.end_date):
        if not new_record and old_status=='จ่ายแล้ว':raise ValueError('รอบนี้จ่ายแล้ว กรุณาตรวจรายการเดิมก่อนแก้ช่วงวันที่')
        prog=db.get(LunchProgram,rnd.program_id)
        dates=lcal.freeze(rnd,prog,db)
        if rnd.start_date and rnd.end_date:
            if not dates:raise ValueError('ช่วงวันที่นี้ไม่มีวันเรียน กรุณาตรวจปฏิทินโรงเรียน')
            rnd.days=len(dates)
    # เลขที่บันทึกข้อความ/คำสั่งย้ายไปกรอกรายฉบับที่หน้าจัดการงวด (ก่อนออกเอกสาร)


# ชุดฟิลด์เลข/วันที่ต่อเอกสาร: (field_key, ป้ายชื่อ, ชนิด["no"|"date"])
_F_MEMO = [("no", "เลขที่", "no"), ("date", "วันที่", "date")]
_F_DATE = [("date", "วันที่ประกาศ", "date")]
_F_LOAN = [("no", "เลขที่สัญญายืม", "no"),
           ("date", "วันที่ยืม (ผู้ยืมลงชื่อ)", "date"),
           ("present_date", "วันที่เสนอ จนท.การเงิน/ผอ.อนุมัติ", "date"),
           ("receive_date", "วันที่ได้รับเงิน", "date")]

# เอกสารอาหารกลางวันที่ต้องกรอกเลข/วันที่ (อิงชุดเอกสารจริงของแต่ละแบบ)
#   label=ป้ายชื่อ · doc_type=ประเภททะเบียนกลาง (None=ไม่ลงทะเบียนหนังสือ เช่น สัญญายืม/ประกาศ)
#   idx=ดัชนีคงที่ (ref_id=rnd.id*100+idx, unique) · fields=ช่องกรอก
#   ลำดับ+เลือกตามโหมด กำหนดใน _MODE_DOCS (แยกจาก idx เพื่อ reuse kind ข้ามโหมดได้)
LUNCH_DOC_META = {
    "report":         {"label": "รายงานขอซื้อวัตถุดิบ",                    "doc_type": "memo",       "idx": 1,  "fields": _F_MEMO},
    "borrow":         {"label": "ขออนุมัติยืมเงิน",                         "doc_type": "memo",       "idx": 2,  "fields": _F_MEMO},
    "loan":           {"label": "สัญญาการยืมเงิน",                          "doc_type": None,         "idx": 3,  "fields": _F_LOAN},
    "repay":          {"label": "ขออนุมัติเบิกจ่ายเพื่อส่งใช้เงินยืม",        "doc_type": "memo",       "idx": 4,  "fields": _F_MEMO},
    "inspect-notify": {"label": "การตรวจรับพัสดุ (แจ้งประธานกรรมการ)",     "doc_type": "memo",       "idx": 6,  "fields": _F_MEMO},
    "inspect-assign": {"label": "มอบหมายการตรวจรับวัตถุดิบ",              "doc_type": "memo",       "idx": 5,  "fields": _F_MEMO},
    "hire-report":    {"label": "รายงานขอจ้างเหมาประกอบอาหาร",            "doc_type": "memo",       "idx": 7,  "fields": _F_MEMO},
    "result":         {"label": "รายงานผลการพิจารณาจ้าง",                   "doc_type": "memo",       "idx": 8,  "fields": _F_MEMO},
    "order":          {"label": "บันทึกตกลงจ้าง",                           "doc_type": "hire_order", "idx": 9,  "fields": _F_MEMO},
    # --- เฉพาะจ้างเหมาปรุงสำเร็จ (hire) ---
    "tor-request":    {"label": "รายงานขอจัดทำขอบเขตงาน (TOR)",           "doc_type": "memo",       "idx": 10, "fields": _F_MEMO},
    "winner":         {"label": "ประกาศผู้ชนะการเสนอราคา",                 "doc_type": None,         "idx": 12, "fields": _F_DATE},
    "hire-order":     {"label": "ใบสั่งจ้าง",                               "doc_type": "hire_order", "idx": 13, "fields": _F_MEMO},
    # --- คำสั่งแต่งตั้งกรรมการ แยกรายฉบับ (แต่ละคำสั่งมีเลขของตัวเอง) ---
    "cmd-tor":          {"label": "คำสั่งแต่งตั้งกรรมการจัดทำ TOR",           "doc_type": "command", "idx": 11, "fields": _F_MEMO},
    "cmd-control":      {"label": "คำสั่งแต่งตั้งกรรมการควบคุมงาน",           "doc_type": "command", "idx": 14, "fields": _F_MEMO},
    "cmd-inspect":      {"label": "คำสั่งแต่งตั้งกรรมการตรวจรับ",             "doc_type": "command", "idx": 15, "fields": _F_MEMO},
    "cmd-cook_control": {"label": "คำสั่งแต่งตั้งผู้ควบคุมการประกอบอาหาร",    "doc_type": "command", "idx": 16, "fields": _F_MEMO},
    "cmd-food_inspect": {"label": "คำสั่งแต่งตั้งกรรมการตรวจการประกอบอาหาร", "doc_type": "command", "idx": 17, "fields": _F_MEMO},
}

# เอกสารที่ต้องกรอกเลข + ลำดับที่แสดง แยกตามวิธีดำเนินการ (ตามชุดเอกสารจริงของแต่ละแบบ)
#  จ้างเหมา/จ้างแม่ครัว: คำสั่งแต่งตั้งกรรมการ 3 ฉบับ กรอกเลขแยกกัน (cmd-*)
_MODE_DOCS = {
    # สัญญายืม (loan) กรอกที่การ์ดยืมเงินของรอบ (lunch_loan.py) ไม่อยู่ในรายการเลขที่หนังสือ
    "ingredient": ["report", "borrow", "repay", "inspect-notify", "inspect-assign"],
    # ช่วงที่ 1 ซื้อวัตถุดิบ (ยืมเงิน/ส่งใช้) -> ช่วงที่ 2 จ้างแม่ครัว (รายงานขอจ้าง->ตกลงจ้าง + คำสั่งกรรมการ)
    "person":     ["borrow", "repay",
                   "hire-report", "result", "order",
                   "cmd-inspect", "cmd-cook_control", "cmd-food_inspect"],
    "hire":       ["tor-request", "cmd-tor", "cmd-control", "cmd-inspect",
                   "hire-report", "result", "winner", "hire-order"],
}


def _lunch_doc_list(prog):
    """รายการเอกสารที่ต้องออกเลข ของโหมดนี้ (ตามลำดับใน _MODE_DOCS)"""
    mode = getattr(prog, "operate_mode", "hire")
    return [dict(LUNCH_DOC_META[k], kind=k) for k in _MODE_DOCS.get(mode, [])]


def _round_doc_nos(rnd) -> dict:
    import json
    try:
        return json.loads(rnd.doc_nos or "{}") or {}
    except Exception:
        return {}


def _register_one_docno(db, rnd, kind, no, dt):
    """ผูกเลขของเอกสารฉบับหนึ่งเข้าทะเบียนกลาง (ref_id แยกต่อฉบับ = rnd.id*100+idx)
    เฉพาะเอกสารที่มี doc_type (สัญญายืม doc_type=None ไม่ลงทะเบียนหนังสือ)"""
    from app.services.doc_number import commit_doc_no, remove_issued
    meta = LUNCH_DOC_META.get(kind)
    if not meta or not meta["doc_type"]:
        return
    doc_type = meta["doc_type"]
    ref = rnd.id * 100 + meta["idx"]
    remove_issued(db, "lunch", ref, doc_type)
    if (no or "").strip():
        prog = rnd.program
        fy = current_fiscal_year(dt) if dt else (prog.year or current_fiscal_year())
        commit_doc_no(db, doc_type, fy, no, source="lunch", ref_id=ref,
                      subject=f"{meta['label']} (อาหารกลางวัน รอบที่ {rnd.seq} ปี {prog.year})", date=dt)


def _register_round_docnos(db, rnd):
    """ผูกเลขทุกฉบับของรอบเข้าทะเบียนกลาง (source=lunch) ล้างของเก่ารวมแบบเดิมด้วย"""
    from app.services.doc_number import remove_issued
    remove_issued(db, "lunch", rnd.id, "memo")      # ล้างเลขรวมแบบเดิม (ก่อนแยกรายฉบับ)
    remove_issued(db, "lunch", rnd.id, "command")
    for kind, ent in _round_doc_nos(rnd).items():
        dt = None
        if ent.get("date"):
            try:
                dt = datetime.fromisoformat(ent["date"])
            except Exception:
                dt = None
        _register_one_docno(db, rnd, kind, (ent.get("no") or "").strip(), dt)


@router.post("/lunch/{pid}/rounds/add")
async def round_add(pid: int, request: Request, db: Session = Depends(get_db)):
    prog = db.get(LunchProgram, pid)
    if not prog:
        return RedirectResponse("/lunch", status_code=303)
    form = await request.form()
    seq = max([r.seq for r in prog.rounds], default=0) + 1
    rnd = LunchHireRound(program_id=pid, seq=seq)
    try:_populate_round(rnd, form, db)
    except ValueError as e:
        db.rollback();return _calendar_error(f"/lunch/{prog.id}/rounds" if 'prog' in locals() else f"/lunch/round/{rid}/edit",e)
    db.add(rnd)
    db.flush()
    _sync_round_procurement(db, rnd)   # ผูกเรื่องจัดจ้าง (ถ้ามีเลขใบสั่งจ้าง)
    _sync_round_ledger(db, rnd)
    _register_round_docnos(db, rnd)    # ผูกเลขบันทึก/คำสั่งเข้าทะเบียนกลาง
    n_inst = _to_int(form.get("n_inst"), 0)
    try:split = prog.operate_mode == "hire" and _split_round(db, rnd, n_inst)
    except ValueError as e:
        db.rollback();return _calendar_error(f"/lunch/{pid}/rounds",e)
    db.commit()
    if split:                          # แบ่งงวดแล้ว พาไปดูงวดที่สร้างให้เลย
        return RedirectResponse(f"/lunch/round/{rnd.id}/plan#installments", status_code=303)
    return RedirectResponse(f"/lunch/{pid}/rounds", status_code=303)


def _split_parts(days: int, n: int) -> list:
    """แบ่งวันให้เท่า ๆ กัน เศษไปไว้งวดต้น ๆ เช่น 100 วัน 3 งวด = [34, 33, 33]"""
    base, extra = divmod(days, n)
    return [base + (1 if i < extra else 0) for i in range(n)]


def _split_round(db: Session,rnd: LunchHireRound,n:int)->bool:
    if n<=0 or not rnd.start_date or (rnd.days or 0)<n or rnd.installments:return False
    parts=_split_parts(rnd.days,n);prog=rnd.program
    ranges=sc.ranges(db,prog.year,rnd.start_date,parts)
    if rnd.end_date and ranges[-1][-1]>rnd.end_date.date():raise ValueError('จำนวนวันเกินวันสิ้นสุดรอบ กรุณาตรวจช่วงรอบก่อนแบ่งงวด')
    import json
    total=float(rnd.amount or 0);per_day=float(prog.rate_per_head or 0)*int(prog.total_students or 0);given=0
    for k,dates in enumerate(ranges):
        d=len(dates);amount=round(total-given,2) if total and k==n-1 else round(total*d/rnd.days,2) if total else round(d*per_day,2)
        given=round(given+amount,2);start=datetime.combine(dates[0],datetime.min.time());end=datetime.combine(dates[-1],datetime.min.time())
        db.add(LunchInstallment(round_id=rnd.id,seq=k+1,start_date=start,end_date=end,days=d,amount=amount,
            status='ร่าง',deliver_date=end,inspect_date=end,calendar_dates=json.dumps([x.isoformat() for x in dates])))
    db.flush();return True


@router.post("/lunch/round/{rid}/update")
async def round_update(rid: int, request: Request, db: Session = Depends(get_db)):
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    if rnd:
        claims=lunch_claim.view_map(db,rnd)
        if any(db.query(FinanceTxn).filter_by(disburse_id=c['id']).first() for c in claims.values()):
            return _calendar_error(f'/lunch/round/{rid}/plan','รอบนี้มีงวดที่จ่ายผ่านการเงินแล้ว กรุณายกเลิกการบันทึกจ่ายก่อนแก้รอบ')
    form = await request.form()
    try:_populate_round(rnd, form, db)
    except ValueError as e:
        db.rollback();return _calendar_error(f"/lunch/{prog.id}/rounds" if 'prog' in locals() else f"/lunch/round/{rid}/edit",e)
    _sync_round_procurement(db, rnd)   # ผูก/อัปเดตเรื่องจัดจ้าง (ถ้ามีเลขใบสั่งจ้าง)
    _sync_round_ledger(db, rnd)
    _register_round_docnos(db, rnd)    # อัปเดตเลขบันทึก/คำสั่งในทะเบียนกลาง
    db.commit()
    return RedirectResponse(f"/lunch/{rnd.program_id}/rounds", status_code=303)


@router.post("/lunch/round/{rid}/docno")
async def round_set_docno(rid: int, request: Request, db: Session = Depends(get_db)):
    """บันทึกเลขที่/วันที่เอกสารรายฉบับ (kind) ที่หน้าจัดการงวด ก่อนออกเอกสาร
    รับได้หลายช่องต่อเอกสาร (ตาม meta['fields']) เก็บลง rnd.doc_nos (JSON)
    + ผูกช่อง no/date เข้าทะเบียนเลขหนังสือกลาง (เฉพาะเอกสารที่มี doc_type)"""
    import json
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return JSONResponse({"ok": False}, status_code=404)
    form = await request.form()
    kind = (form.get("kind") or "").strip()
    meta = LUNCH_DOC_META.get(kind)
    if not meta:
        return JSONResponse({"ok": False, "error": "kind"}, status_code=400)
    ent, dates_be = {}, {}
    for fkey, _label, ftype in meta["fields"]:
        if ftype == "date":
            dt = parse_be_date(form.get(fkey) or "")
            if dt:
                ent[fkey] = dt.isoformat()
                dates_be[fkey] = be_date_input(dt)
        else:
            v = (form.get(fkey) or "").strip()
            if v:
                ent[fkey] = v
    data = _round_doc_nos(rnd)
    if ent:
        data[kind] = ent
    else:
        data.pop(kind, None)
    rnd.doc_nos = json.dumps(data, ensure_ascii=False)
    # ทะเบียนกลาง: ใช้ช่อง no + date เป็นหลัก
    reg_dt = None
    if ent.get("date"):
        try:
            reg_dt = datetime.fromisoformat(ent["date"])
        except Exception:
            reg_dt = None
    _register_one_docno(db, rnd, kind, ent.get("no", ""), reg_dt)
    db.commit()
    return JSONResponse({"ok": True, "dates_be": dates_be})


def _back_buy(rid, msg="", err=""):
    from urllib.parse import quote
    q = ("?msg=" + quote(msg)) if msg else (("?err=" + quote(err)) if err else "")
    return RedirectResponse(f"/lunch/round/{rid}/plan{q}#buy", status_code=303)


@router.post("/lunch/round/{rid}/bk")
def round_bk(rid: int, db: Session = Depends(get_db), action: str = Form("run"),
             day: str = Form(""), no: str = Form("")):
    from app.services import lunch_bk
    from urllib.parse import quote
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    msg = ""
    try:
        d = datetime.fromisoformat(day).date() if day else None
    except ValueError:
        d = None
    if action == "all":
        lunch_bk.run_missing(db, rnd)
    elif d and action == "run":
        lunch_bk.run_day(db, rnd, d)
    elif d and action == "save":
        msg = lunch_bk.set_manual(db, rnd, d, no)
    q = ("&bk=" + quote(msg)) if msg else ""
    return RedirectResponse(f"/lunch/round/{rid}/plan?_={datetime.now().timestamp():.0f}{q}#bk-days", status_code=303)


@router.post("/lunch/round/{rid}/loan")
async def round_loan_save(rid: int, request: Request, db: Session = Depends(get_db)):
    """ยืมเงินซื้อวัตถุดิบ: กรอกที่หน้ารอบ ระบบสร้างสัญญาในทะเบียนคุมเงินยืมของการเงินให้"""
    from app.services import lunch_loan as ll
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    form = await request.form()
    if form.get("action") == "remove":
        loan = ll.loan_of(rnd)
        if loan and loan.returns:
            return _back_buy(rid, err="บันทึกส่งใช้ไปแล้ว ยกเลิกการส่งใช้ก่อนยกเลิกสัญญายืม")
        ll.remove(db, rnd)
        _sync_round_ledger(db, rnd)
        db.commit()
        return _back_buy(rid, msg="ยกเลิกสัญญายืมเงินแล้ว")
    loan, err = ll.save(db, rnd, get_school(db), contract_no=form.get("contract_no") or "",
                        date=parse_be_date(form.get("date") or ""),
                        receive_date=parse_be_date(form.get("receive_date") or ""),
                        amount=_to_float(form.get("amount"), 0.0), borrower=form.get("borrower") or "")
    if err:
        db.rollback()
        return _back_buy(rid, err=err)
    _sync_round_ledger(db, rnd)
    db.commit()
    return _back_buy(rid, msg="บันทึกการยืมเงินแล้ว" + (" ลงจ่ายเงินยืมในบัญชีแล้ว" if loan.receive_date else ""))


@router.post("/lunch/round/{rid}/loan/repay")
async def round_loan_repay(rid: int, request: Request, db: Session = Depends(get_db)):
    """ส่งใช้เงินยืม: ใบสำคัญ = ค่าวัตถุดิบ + ค่าเชื้อเพลิง เงินสดเหลือคืนลงรับในบัญชี"""
    from app.services import lunch_loan as ll
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    form = await request.form()
    if form.get("action") == "undo":
        ll.undo_repay(db, rnd)
        msg, err = "ยกเลิกการส่งใช้แล้ว", ""
    else:
        err = ll.repay(db, rnd, parse_be_date(form.get("date") or ""))
        msg = "" if err else "บันทึกส่งใช้เงินยืมแล้ว"
    if err:
        db.rollback()
        return _back_buy(rid, err=err)
    _sync_round_ledger(db, rnd)
    db.commit()
    return _back_buy(rid, msg=msg)


@router.post("/lunch/round/{rid}/status")
async def round_set_status(rid: int, request: Request, db: Session = Depends(get_db),
                           status: str = Form(""), paid_date: str = Form(""), link_txn: str = Form("")):
    """เปลี่ยนสถานะรอบตรงจากตาราง (ร่าง/จ้างแล้ว/จ่ายแล้ว) - เปลี่ยนกลับไปมาได้
    ซิงก์เรื่องจัดจ้าง + บัญชีให้อัตโนมัติ (จ่ายแล้ว->ลงบัญชี, ถอย->ลบรายการบัญชี)"""
    rnd = db.get(LunchHireRound, rid)
    ok = False
    if rnd and status.strip()!=rnd.status:
        try:lunch_claim.guard_source(db,rnd)
        except ValueError as e:return _calendar_error(f'/lunch/round/{rnd.id}/plan',e)
    if rnd and status.strip() in ("ร่าง", "จ้างแล้ว", "จ่ายแล้ว"):
        from app.services import lunch_close_pay
        lunch_close_pay.before_status(db, rnd, status.strip(), paid_date, link_txn)
        rnd.status = status.strip()
        _sync_round_procurement(db, rnd)
        _sync_round_ledger(db, rnd)
        db.commit()
        ok = True
    if request.headers.get("X-Requested-With") == "fetch":
        return JSONResponse({"ok": ok})
    form = await request.form()
    back = (form.get("back") or "").strip()
    if rnd and back.startswith(f"/lunch/round/{rnd.id}/"):
        return RedirectResponse(back, status_code=303)
    return RedirectResponse(f"/lunch/{rnd.program_id}/rounds" if rnd else "/lunch", status_code=303)


@router.post("/lunch/round/{rid}/delete")
def round_delete(rid: int, db: Session = Depends(get_db)):
    rnd = db.get(LunchHireRound, rid)
    pid = rnd.program_id if rnd else None
    if rnd:
        try:lunch_claim.guard_source(db,rnd)
        except ValueError as e:return _calendar_error(f'/lunch/round/{rnd.id}/plan',e)
        # ลบรายการบัญชี (+ รายการคู่ในการเงิน) ที่ผูกกับรอบนี้ รวมงวดย่อยด้วย
        insts = {i.id for i in rnd.installments}
        for l in db.query(LunchLedger).filter_by(round_id=rnd.id).all():
            _delete_ledger(db, l)
        for iid in insts:
            for l in db.query(LunchLedger).filter_by(installment_id=iid).all():
                _delete_ledger(db, l)
        # ลบเรื่องจัดจ้างที่ระบบผูกให้อัตโนมัติ (ดูจากชื่อเรื่องที่ระบบตั้งเอง)
        if rnd.procurement_id:
            proc = db.get(Procurement, rnd.procurement_id)
            if proc and "จ้างเหมาประกอบอาหารกลางวัน" in (proc.subject or ""):
                db.delete(proc)
        from app.services.doc_number import remove_issued
        from app.services.lunch_loan import remove as _loan_remove
        _loan_remove(db, rnd)                           # สัญญายืม + รายการจ่าย/รับคืนเงินยืม
        remove_issued(db, "lunch", rnd.id, "memo")      # ล้างเลขรวมแบบเดิม (ก่อนแยกรายฉบับ)
        remove_issued(db, "lunch", rnd.id, "command")
        for _k, meta in LUNCH_DOC_META.items():         # ล้างเลขรายฉบับ (ref = rnd.id*100+idx)
            if meta["doc_type"]:
                remove_issued(db, "lunch", rnd.id * 100 + meta["idx"], meta["doc_type"])
        db.delete(rnd)
        db.commit()
    return RedirectResponse(f"/lunch/{pid}/rounds" if pid else "/lunch", status_code=303)


@router.post("/lunch/round/{rid}/duplicate")
def round_duplicate(rid: int, db: Session = Depends(get_db)):
    """คัดลอกรอบจ้างเหมา (งวดถัดไป): ก็อปผู้รับจ้าง/วงเงิน/ประเภทรอบ + กรรมการทุกชุด
    เลื่อนวันไปงวดถัดไป (ระยะเวลาเท่าเดิม) · เลขที่สั่งจ้างเว้นว่าง (ออกเลขใหม่) · ไม่ก็อปงวดย่อย"""
    from app.models import LunchCommittee
    from datetime import timedelta
    src = db.get(LunchHireRound, rid)
    if not src:
        return RedirectResponse("/lunch", status_code=303)
    prog = src.program
    seq = max([r.seq for r in prog.rounds], default=0) + 1
    ns = ne = None
    if src.start_date and src.end_date:
        try:dates=sc.ranges(db,prog.year,src.end_date+timedelta(days=1),[int(src.days or len(lcal.round_days(src)))])[0]
        except ValueError as e:return _calendar_error(f"/lunch/{prog.id}/rounds",e)
        ns=datetime.combine(dates[0],datetime.min.time());ne=datetime.combine(dates[-1],datetime.min.time())
    new = LunchHireRound(program_id=prog.id, seq=seq, period_type=src.period_type,
                         start_date=ns, end_date=ne, days=src.days,
                         vendor_id=src.vendor_id, amount=src.amount, order_no="")
    db.add(new); db.flush()
    lcal.freeze(new,prog,db)
    for m in sorted(src.committees, key=lambda x: (x.kind, x.seq)):
        db.add(LunchCommittee(round_id=new.id, kind=m.kind, seq=m.seq,
                              name=m.name, position=m.position, role=m.role))
    db.commit()
    return RedirectResponse(f"/lunch/round/{new.id}/plan", status_code=303)


# ---------------- เมนู/สำรับ ----------------
@router.get("/lunch/{pid}/menu", response_class=HTMLResponse)
def menu_page(pid: int, request: Request, db: Session = Depends(get_db),
              edit: int | None = None, back: str = ""):
    prog = db.get(LunchProgram, pid)
    if not prog:
        return RedirectResponse("/lunch", status_code=303)
    edit_row = db.get(LunchMenu, edit) if edit else None
    if edit_row and edit_row.program_id != pid:
        edit_row = None
    # คลังเมนูที่เคยใช้ (ทุกโครงการของโรงเรียน) เลือกใช้ซ้ำได้ ไม่ต้องพิมพ์ใหม่
    seen, past = set(), []
    for mm in db.query(LunchMenu).order_by(LunchMenu.id.desc()).all():
        key = (mm.main or "").strip()
        if key and key not in seen:
            seen.add(key)
            past.append({"main": key, "dessert": (mm.dessert or "").strip()})
    desserts = sorted({(mm.dessert or "").strip() for mm in db.query(LunchMenu).all() if (mm.dessert or "").strip()})
    menu_rows = [{'m':m} for m in prog.menus]
    # prefill ช่วงวันจาก "รอบจ้างล่าสุด" (รอบที่เริ่มช้าสุด = รอบที่กำลังทำอยู่)
    # ไม่ใช้รอบแรกสุด เพราะจะย้อนไปสร้างเมนูรอบเก่าที่ผ่านไปแล้ว
    rounds_with_start = [r for r in prog.rounds if r.start_date]
    latest_round = max(rounds_with_start, key=lambda r: r.start_date) if rounds_with_start else None
    term_start = latest_round.start_date if latest_round else None
    term_end = latest_round.end_date if latest_round else None
    # วันที่ตั้งต้นในฟอร์มเพิ่มเมนู: วันเปิดเรียนถัดจากเมนูล่าสุด (กรอกไล่วันได้เลย ไม่ต้องแก้)
    # ถ้ายังไม่มีเมนู -> วันเริ่มรอบล่าสุด · ถ้าไม่มีรอบ -> วันนี้
    from app.services.thai_holidays import next_workday
    from datetime import timedelta
    menu_dates = [m.date for m in prog.menus if m.date]
    if menu_dates:
        base = (max(menu_dates) + timedelta(days=1)).date()
    elif term_start:
        base = term_start.date()
    else:
        base = datetime.now().date()
    available=[d for d in sc.open_dates(db,prog.year) if d>=base]
    nd=available[0] if available else base
    default_menu_date = datetime(nd.year, nd.month, nd.day)
    # วันที่เลือกได้ = วันทำการภายในรอบล่าสุด (กันเลือกวันเลยวันสิ้นสุดรอบ)
    from app.services.thai_holidays import is_workday
    menu_days = []
    if term_start and term_end:
        have_dates = {m.date.date().isoformat() for m in prog.menus if m.date}
        holset = set(_lunch_holidays(prog).keys())
        served_days=set(lcal.round_days(latest_round))
        dd, ee = term_start.date(), term_end.date()
        while dd <= ee:
            if dd in served_days:
                menu_days.append({"be": be_date_input(datetime(dd.year, dd.month, dd.day)),
                                  "has": dd.isoformat() in have_dates})
            dd += timedelta(days=1)
    from app.services.lunch_menu_daily import daily_context
    daily=daily_context(request,db,prog,edit_row,default_menu_date)
    return templates.TemplateResponse("lunch_menu.html", {
        "request": request, "school": get_school(db), "p": prog, "menu_days": menu_days, "daily":daily,
        "menu_rows": menu_rows, "edit": edit_row, "past_menus": past, "desserts": desserts,
        "today_be": be_date_input(default_menu_date),
        "term_start_be": be_date_input(term_start) if term_start else "",
        "term_end_be": be_date_input(term_end) if term_end else "",
        "menu_count": len(menu_rows),
        "filled": request.query_params.get("filled"),
        "back": _safe_back(back, ""),
    })


def _safe_back(back: str, default: str) -> str:
    """คืน path ภายในระบบเท่านั้น (กัน open-redirect)"""
    b = (back or "").strip()
    return b if b.startswith("/") and not b.startswith("//") else default


def _stay_url(base: str, back: str) -> str:
    """คงหน้าเดิม (base) หลังบันทึก แต่พา back ติดไปด้วย (ปุ่มกลับยังทำงาน)
    ใช้แทนการเด้งไป back ทันที เพื่อให้ผู้ใช้ทำงานต่อหน้าเดิมได้"""
    from urllib.parse import quote
    b = _safe_back(back, "")
    return f"{base}?back={quote(b, safe='/')}" if b else base


@router.post("/lunch/{pid}/menu/add")
def menu_add(pid: int, db: Session = Depends(get_db),
             date: str = Form(""), main: str = Form(""), dessert: str = Form(""),
             note: str = Form(""), back: str = Form("")):
    if not db.get(LunchProgram, pid):
        return RedirectResponse("/lunch", status_code=303)
    db.add(LunchMenu(program_id=pid, date=parse_be_date(date), main=main.strip(),
                     dessert=dessert.strip(), note=note.strip()))
    db.commit()
    from urllib.parse import quote
    url = _stay_url(f"/lunch/{pid}/menu", back)          # คงวันที่ที่เลือกไว้ (กันเด้งกลับวันแรก)
    if (date or "").strip():
        url += ("&" if "?" in url else "?") + "d=" + quote(date.strip())
    return RedirectResponse(url, status_code=303)


@router.post("/lunch/{pid}/menu/fill-term")
def menu_fill_term(pid: int, db: Session = Depends(get_db),
                   cycle_size: str = Form("5"), start_date: str = Form(""),
                   end_date: str = Form(""), skip_holiday: str = Form(""), back: str = Form("")):
    """สร้างเมนูทั้งสัญญาแบบหมุนเวียนรายสัปดาห์:
    เอา N เมนูแรกเป็นชุดหมุนเวียน ไล่ใส่ทุกวันเปิดเรียน (ข้ามเสาร์-อาทิตย์ + วันหยุดถ้าเลือก)
    ผูกเมนูกับ 'ลำดับวันเปิดเรียน' -> วันจันทร์ทุกสัปดาห์ได้เมนูเดียวกัน (เมื่อชุด=5)
    ข้ามวันที่ที่มีเมนูอยู่แล้ว (ไม่ทับ)"""
    from datetime import timedelta
    from app.services.thai_holidays import is_workday
    prog = db.get(LunchProgram, pid)
    if not prog:
        return RedirectResponse("/lunch", status_code=303)
    n = max(1, _to_int(cycle_size, 5))
    # ชุดหมุนเวียน = เมนูตั้งต้นที่ยังไม่มีวันที่ (ที่ผู้ใช้เพิ่มไว้เป็นชุด) ถ้าไม่มีค่อยใช้เมนูที่มีวันที่
    dateless = sorted((m for m in prog.menus if not m.date), key=lambda m: m.id)
    dated = sorted((m for m in prog.menus if m.date), key=lambda m: (m.date, m.id))
    source = dateless or dated
    cycle = [(m.main, m.dessert) for m in source[:n]]
    s = parse_be_date(start_date)
    e = parse_be_date(end_date)
    if not cycle or not s or not e or e < s:
        return RedirectResponse(_stay_url(f"/lunch/{pid}/menu", back) + ("&" if back else "?") + "filled=0", status_code=303)
    hol = _lunch_holidays(prog) if skip_holiday else None
    existing = {m.date.date() for m in prog.menus if m.date}
    d, end = s.date(), e.date()
    ordinal, created = 0, 0
    while d <= end:
        weekend = d.weekday() >= 5
        holiday = bool(hol) and d.isoformat() in hol
        if sc.state(db,prog.year).get(d.isoformat(),False):
            if d not in existing:
                main, dessert = cycle[ordinal % len(cycle)]
                db.add(LunchMenu(program_id=pid, date=datetime(d.year, d.month, d.day),
                                 main=main, dessert=dessert))
                existing.add(d)
                created += 1
            ordinal += 1
        d += timedelta(days=1)
    # เมนูตั้งต้นที่ไม่มีวันที่ = แค่ชุดตั้งต้นสำหรับหมุนเวียน เมื่อกระจายลงวันแล้วลบทิ้งให้อัตโนมัติ
    if created:
        db.query(LunchMenu).filter(LunchMenu.program_id == pid,
                                   LunchMenu.date.is_(None)).delete(synchronize_session=False)
    db.commit()
    return RedirectResponse(_stay_url(f"/lunch/{pid}/menu", back) + ("&" if back else "?") + f"filled={created}", status_code=303)


@router.post("/lunch/{pid}/menu/delete-all")
def menu_delete_all(pid: int, db: Session = Depends(get_db), back: str = Form("")):
    """ลบเมนูทั้งหมดของโครงการทีเดียว (เช่น สร้างวนผิดช่วง อยากเริ่มใหม่)"""
    if db.get(LunchProgram, pid):
        db.query(LunchMenu).filter_by(program_id=pid).delete(synchronize_session=False)
        db.commit()
    return RedirectResponse(_stay_url(f"/lunch/{pid}/menu", back), status_code=303)


# ---------------- วัตถุดิบรายวัน (วิธีซื้อวัตถุดิบเอง) ----------------
@router.get("/lunch/{pid}/ingredients", response_class=HTMLResponse)
def ingredients_page(pid: int, request: Request, db: Session = Depends(get_db), back: str = ""):
    from app.models import LunchIngredient, Person
    prog = db.get(LunchProgram, pid)
    if not prog:
        return RedirectResponse("/lunch", status_code=303)
    # จัดกลุ่มวัตถุดิบตามวัน + วันจากเมนู (ให้กรอกวัตถุดิบต่อวันได้ครบ)
    from itertools import groupby
    ings = sorted(prog.ingredients, key=lambda x: (x.date or datetime.max, x.seq, x.id))
    groups = []
    for d, rows in groupby(ings, key=lambda x: (x.date.date() if x.date else None)):
        rows = list(rows)
        groups.append({"date": d, "be": be_date_input(rows[0].date) if rows[0].date else "",
                       "menu": next((m.main for m in prog.menus if m.date and m.date.date() == d), ""),
                       "rows": rows, "total": sum((r.quantity or 0) * (r.unit_price or 0) for r in rows)})
    menu_days = [{"be": be_date_input(m.date), "main": m.main} for m in prog.menus if m.date]
    # งบคงเหลือสำหรับวัตถุดิบ ของรอบที่กำลังจัดการ (จาก back) หรือรอบล่าสุด
    import re as _re
    mrid = _re.search(r"/lunch/round/(\d+)/", back or "")
    cur = db.get(LunchHireRound, int(mrid.group(1))) if mrid else None
    if not cur:
        rws = [r for r in prog.rounds if r.start_date]
        cur = max(rws, key=lambda r: r.start_date) if rws else None
    ing_budget = ing_remaining = None
    if cur and cur.start_date and cur.end_date:
        sd, ed = cur.start_date.date(), cur.end_date.date()
        rt = sum((ig.quantity or 0) * (ig.unit_price or 0) for ig in prog.ingredients
                 if ig.date and sd <= ig.date.date() <= ed)
        wage = float(getattr(cur, "cook_wage", 0) or 0) if prog.operate_mode == "person" else 0.0
        fuel = float(getattr(cur, "fuel_cost", 0) or 0)
        allocated = float(prog.total_students or 0) * float(prog.rate_per_head or 0) * float(cur.days or 0)
        ing_budget = allocated - wage - fuel
        ing_remaining = ing_budget - rt
    return templates.TemplateResponse("lunch_ingredients.html", {
        "request": request, "school": get_school(db), "p": prog,
        "groups": groups, "menu_days": menu_days, "today_be": be_date_input(datetime.now()),
        "ing_budget": ing_budget, "ing_remaining": ing_remaining,
        "back": _safe_back(back, ""),
    })


@router.post("/lunch/{pid}/ingredients/add")
def ingredient_add(pid: int, db: Session = Depends(get_db), date: str = Form(""),
                   name: str = Form(""), quantity: str = Form("0"), unit: str = Form(""),
                   unit_price: str = Form("0"), back: str = Form("")):
    from app.models import LunchIngredient
    prog = db.get(LunchProgram, pid)
    d = parse_be_date(date)
    if prog and name.strip():
        seq = max([x.seq for x in prog.ingredients if x.date and d and x.date.date() == d.date()], default=0) + 1
        db.add(LunchIngredient(program_id=pid, date=d, seq=seq, name=name.strip(),
                               quantity=_to_float(quantity, 0.0), unit=unit.strip(),
                               unit_price=_to_float(unit_price, 0.0)))
        db.commit()
        resync_program_ledger(db, prog); db.commit()
    from urllib.parse import quote
    url = _stay_url(f"/lunch/{pid}/ingredients", back)   # คงวันที่ที่เลือกไว้ (กันเด้งกลับวันแรก)
    if (date or "").strip():
        url += ("&" if "?" in url else "?") + "d=" + quote(date.strip())
    return RedirectResponse(url, status_code=303)


@router.post("/lunch/ingredient/{iid}/update")
def ingredient_update(iid: int, request: Request, db: Session = Depends(get_db),
                      name: str = Form(""), quantity: str = Form("0"), unit: str = Form(""),
                      unit_price: str = Form("0")):
    from app.models import LunchIngredient
    it = db.get(LunchIngredient, iid)
    if it:
        it.name = name.strip(); it.quantity = _to_float(quantity, 0.0)
        it.unit = unit.strip(); it.unit_price = _to_float(unit_price, 0.0)
        db.commit()
        resync_program_ledger(db, db.get(LunchProgram, it.program_id)); db.commit()
    if request.headers.get("X-Requested-With") == "fetch":
        return JSONResponse({"ok": bool(it)})
    return RedirectResponse(f"/lunch/{it.program_id if it else ''}/ingredients", status_code=303)


@router.post("/lunch/ingredient/{iid}/delete")
def ingredient_delete(iid: int, db: Session = Depends(get_db), back: str = Form("")):
    from app.models import LunchIngredient
    it = db.get(LunchIngredient, iid)
    pid = it.program_id if it else None
    if it:
        db.delete(it); db.commit()
        resync_program_ledger(db, db.get(LunchProgram, pid)); db.commit()
    return RedirectResponse(_stay_url(f"/lunch/{pid}/ingredients", back) if pid else "/lunch", status_code=303)


@router.post("/lunch/menu/{mid}/update")
def menu_update(mid: int, db: Session = Depends(get_db),
                date: str = Form(""), main: str = Form(""), dessert: str = Form(""),
                note: str = Form(""), back: str = Form("")):
    m = db.get(LunchMenu, mid)
    if not m:
        return RedirectResponse("/lunch", status_code=303)
    m.date = parse_be_date(date)
    m.main = main.strip()
    m.dessert = dessert.strip()
    m.note = note.strip()
    db.commit()
    return RedirectResponse(_stay_url(f"/lunch/{m.program_id}/menu", back), status_code=303)


@router.post("/lunch/menu/{mid}/delete")
def menu_delete(mid: int, db: Session = Depends(get_db), back: str = Form("")):
    m = db.get(LunchMenu, mid)
    pid = m.program_id if m else None
    if m:
        db.delete(m)
        db.commit()
    return RedirectResponse(_stay_url(f"/lunch/{pid}/menu", back) if pid else "/lunch", status_code=303)


@router.get("/lunch/{pid}/menu/print", response_class=HTMLResponse)
def menu_print(pid: int, request: Request, db: Session = Depends(get_db)):
    prog = db.get(LunchProgram, pid)
    if not prog:
        return RedirectResponse("/lunch", status_code=303)
    return templates.TemplateResponse("lunch_menu_print.html", {
        "request": request, "school": get_school(db), "p": prog,
        "menus": sorted(prog.menus, key=lambda m: (m.date or datetime.min)),
    })


# ---------------- ภาวะโภชนาการ ----------------
# ตรรกะภาวะโภชนาการย้ายไป app/services/growth.py (เก็บข้อมูลที่ทะเบียนนักเรียนกลาง
# ใช้ร่วมกับหน้าทะเบียนนักเรียนและสมุดพก ปพ.6) · หน้านี้เป็นเพียงมุมมองของงานอาหารกลางวัน


@router.get("/lunch/nutrition/report.docx")
def nutrition_report_docx(db: Session = Depends(get_db), year: str = ""):
    from app.services.nutrition_report import render_nutrition_report
    from app.services import growth
    yr = _to_int(year, 0) or growth.current_academic_year()
    cats, class_counts, sex_counts, totals, assessed = growth.report_data(db, yr)
    path = render_nutrition_report(get_school(db), cats, class_counts, sex_counts, totals, assessed,
                                   as_of=datetime.now())
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# หมายเหตุ: การเพิ่ม/แก้ไข/ลบนักเรียน และบันทึกการชั่ง ย้ายไปหน้าทะเบียนนักเรียนกลาง
# (/students, /students/{id}/measure) แล้ว · หน้าอาหารกลางวันแสดงข้อมูลชุดเดียวกัน


# ---------------- งวดงานย่อยในสัญญา ----------------
def _sync_installment_ledger(db: Session, inst: LunchInstallment) -> None:
    """ผูกบัญชีอัตโนมัติรายงวด: งวด 'จ่ายแล้ว' -> รายการจ่ายในบัญชี ; ไม่งั้นลบ"""
    existing = db.query(LunchLedger).filter_by(installment_id=inst.id).first()
    if lunch_claim.view_map(db,inst.round).get(f'i:{inst.id}'):return  # Finance owns the linked payment.
    from app.services.lunch_meals import pays_by_round
    if pays_by_round(inst.round):                    # จ่ายครั้งเดียวทั้งรอบ ลงบัญชีที่รอบ ไม่ใช่รายงวด
        if existing:
            _delete_ledger(db, existing)
        return
    if inst.status == "จ่ายแล้ว" and (inst.amount or 0) > 0:
        detail = f"ค่าจ้างเหมาอาหารกลางวัน งวดที่ {inst.seq}"
        if inst.start_date and inst.end_date:
            detail += f" ({be_date_input(inst.start_date)}-{be_date_input(inst.end_date)})"
        d = inst.inspect_date or inst.end_date or datetime.now()
        rnd = inst.round
        if existing:
            existing.amount = inst.amount
            existing.detail = detail
            existing.date = d
            existing.procurement_id = rnd.procurement_id if rnd else None
            led = existing
        else:
            led = LunchLedger(program_id=inst.round.program_id, installment_id=inst.id,
                              kind="out", detail=detail, amount=inst.amount, date=d,
                              procurement_id=inst.round.procurement_id)
            db.add(led)
        db.flush()
        _mirror_finance(db, led)
    elif existing:
        _delete_ledger(db, existing)


def _ap_lunch_boxes(db, rnd):
    """กล่องส่ง ผอ. อนุมัติของรอบ (services/lunch_approval.py) None = โรงเรียนยังไม่เปิดใช้"""
    from app.services import approval as ap
    if not ap.enabled(db):
        return None
    boxes = [ap.state(db, "lunch_round", rnd.id, rnd)]
    pay = ap.state(db, "lunch_pay", rnd.id, rnd)
    if pay["docs"]:
        boxes.append(pay)
    for i in sorted(rnd.installments, key=lambda x: x.seq):
        st = ap.state(db, "lunch_inst", i.id, i)
        st["step"] = f"งวดที่ {i.seq}"
        boxes.append(st)
    return [b for b in boxes if b["docs"]]


@router.get("/lunch/round/{rid}/plan", response_class=HTMLResponse)
def contract_plan(rid: int, request: Request, db: Session = Depends(get_db)):
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    from app.models import Person
    paid = sum(i.amount or 0 for i in rnd.installments if i.status == "จ่ายแล้ว")
    com_kinds = _committee_kinds(rnd.program)
    committees = {k: [m for m in rnd.committees if m.kind == k] for k in com_kinds}
    # รอบอื่นในโครงการเดียวกันที่มีกรรมการอยู่แล้ว (ไว้ดึงมาใช้ ไม่ต้องกรอกใหม่)
    other_rounds = [{"id": r2.id, "seq": r2.seq, "count": len(r2.committees)}
                    for r2 in sorted(rnd.program.rounds, key=lambda x: x.seq)
                    if r2.id != rnd.id and r2.committees]
    # รอบอื่น (ทุกโครงการของโรงเรียน) ที่มีเมนูอยู่ในช่วง - ให้เลือกคัดลอกเมนู/วัตถุดิบ
    rounds_with_plan = []
    for r2 in db.query(LunchHireRound).all():
        if r2.id == rnd.id or not r2.start_date or not r2.end_date:
            continue
        sd2, ed2 = r2.start_date.date(), r2.end_date.date()
        nm = sum(1 for m in r2.program.menus if m.date and sd2 <= m.date.date() <= ed2)
        if nm:
            rounds_with_plan.append({"id": r2.id,
                                     "label": f"ปี {r2.program.year} รอบ {r2.seq} ({nm} เมนู)"})
    persons = db.query(Person).order_by(Person.name).all()
    sel_kind = request.query_params.get("kind")
    if sel_kind not in com_kinds:
        sel_kind = next(iter(com_kinds))

    # ---- เมนูอาหารในช่วงสัญญา (ให้สร้างเมนูต่อจากงวดในหน้าเดียว + เลือกวันจาก dropdown) ----
    from datetime import timedelta
    from app.services.thai_holidays import is_workday
    prog = rnd.program
    holset = set(_lunch_holidays(prog).keys())
    have = {m.date.date().isoformat(): m for m in prog.menus if m.date}
    menu_days = []
    if rnd.start_date and rnd.end_date:
        served_days=set(lcal.round_days(rnd))
        d, end = rnd.start_date.date(), rnd.end_date.date()
        while d <= end:
            if d in served_days:
                menu_days.append({"be": be_date_input(datetime(d.year, d.month, d.day)),
                                  "has": d.isoformat() in have})
            d += timedelta(days=1)
    round_menus = sorted(
        [m for m in prog.menus if m.date and rnd.start_date and rnd.end_date
         and rnd.start_date <= m.date <= rnd.end_date],
        key=lambda m: (m.date or datetime.min))
    past_mains = sorted({(m.main or "").strip() for m in prog.menus if (m.main or "").strip()})
    past_desserts = sorted({(m.dessert or "").strip() for m in prog.menus if (m.dessert or "").strip()})

    # ---- เลขที่/วันที่เอกสารรายฉบับ (กรอกก่อนออกเอกสาร ผูกทะเบียนกลาง) ----
    from app.services.doc_number import suggest_doc_no
    saved_nos = _round_doc_nos(rnd)
    fy = prog.year or current_fiscal_year()
    doc_no_rows = []
    for meta in _lunch_doc_list(prog):
        ent = saved_nos.get(meta["kind"]) or {}
        fields = []
        for fkey, flabel, ftype in meta["fields"]:
            raw = ent.get(fkey) or ""
            if ftype == "date":
                dt = None
                try:
                    dt = datetime.fromisoformat(raw) if raw else None
                except Exception:
                    dt = None
                val = be_date_input(dt) if dt else ""
            else:
                val = (raw or "").strip()
            fields.append({"key": fkey, "label": flabel, "type": ftype, "value": val})
        doc_no_rows.append({
            "kind": meta["kind"], "label": meta["label"], "doc_type": meta["doc_type"],
            "fields": fields,
            "suggest": suggest_doc_no(db, meta["doc_type"], fy) if meta["doc_type"] else "",
        })

    # งบจากวัตถุดิบจริง (โหมดซื้อวัตถุดิบ/แม่ครัว = ไม่หารงวด คิดจากวัตถุดิบที่กรอก)
    ing_total = round_ingredient_total(rnd)
    fuel_cost = float(getattr(rnd, "fuel_cost", 0) or 0)
    wage = float(getattr(rnd, "cook_wage", 0) or 0) if rnd.program.operate_mode == "person" else 0.0
    round_budget = ing_total + fuel_cost + wage
    # งบที่จัดสรรให้รอบนี้ (รายหัว × วันในรอบ) แล้วหักค่าจ้าง+เชื้อเพลิง = งบสำหรับวัตถุดิบ
    _rate = float(rnd.program.rate_per_head or 0)
    allocated = float(rnd.program.total_students or 0) * _rate * float(rnd.days or 0)
    ing_budget = allocated - wage - fuel_cost
    ing_remaining = ing_budget - ing_total

    # จ้างเหมาปรุงสำเร็จ: สรุปยอดนักเรียนรายงวด (ใช้ซ้ำกับกราฟรายรอบและตรวจก่อนออกเอกสาร)
    hire = rnd.program.operate_mode == "hire"
    meal_sum = {i.id: _meal_summary(db, i) for i in rnd.installments} if hire else {}
    doc_check, chart = {}, None
    if hire and rnd.installments:
        from app.services import lunch_checks as lc
        doc_check = lc.doc_checks(db, rnd, get_school(db), meal_sum)
        doc_check["r"] = lc.overview(doc_check)     # ทั้งรอบ: เรื่องเดียวกันหลายงวดรวมเป็นบรรทัดเดียว
        chart = lc.round_chart(db, rnd, meal_sum)

    return templates.TemplateResponse("lunch_contract.html", {
        "ap_lunch": _ap_lunch_boxes(db, rnd),
        "request": request, "school": get_school(db), "r": rnd, "p": rnd.program,
        "detail_ui": _detail_ui(db, rnd, request),
        "installments": rnd.installments, "paid": paid, "lunch_claims": lunch_claim.view_map(db,rnd), "can_finance": bool(request.session.get("owner") or request.session.get("director") or "finance" in parse_modules(request.session.get("mods",""))),
        "ing_total": ing_total, "fuel_cost": fuel_cost, "wage": wage, "round_budget": round_budget,
        "ing_budget": ing_budget, "ing_remaining": ing_remaining,
        "committed": sum(i.amount or 0 for i in rnd.installments),
        "committees": committees, "com_kinds": com_kinds, "com_roles": COMMITTEE_ROLES,
        "insp_workdays": [{"iso": d.isoformat(),
                           "label": be_date_input(datetime(d.year, d.month, d.day))}
                          for d in _round_workdays(rnd)],
        "other_rounds": other_rounds, "rounds_with_plan": rounds_with_plan,
        "persons": persons, "persons_pos": {p.name: p.position for p in persons},
        "sel_kind": sel_kind,
        "holidays": _lunch_holidays(rnd.program),
        "school_days":sc.state(db,rnd.program.year),"calendar_link":sc.settings_link(rnd.program.year,f"/lunch/round/{rnd.id}/plan#installments"),
        "today_be": be_date_input(datetime.now()),
        "menu_days": menu_days, "round_menus": round_menus,
        "past_mains": past_mains, "past_desserts": past_desserts,
        "doc_no_rows": doc_no_rows,
        "meal_sum": meal_sum, "doc_check": doc_check, "round_chart": chart,
        "check_list": doc_check.get("r", []),
        "pay_by_round": _pays_by_round(rnd),
        "round_pay": _round_pay(db, rnd) if _pays_by_round(rnd) else None,
        "loan": _loan_state(rnd) if rnd.program.operate_mode in ("person", "ingredient") else None,
        "bk_days": __import__("app.services.lunch_bk", fromlist=["x"]).day_rows(db, rnd) if rnd.program.operate_mode in ("person", "ingredient") else [],
        "bk_msg": request.query_params.get("bk", ""),
        "loan_fy": (lambda fy: {"fy": fy, "used": __import__("app.services.loan_no", fromlist=["x"]).used(db, fy),
                                "next": __import__("app.services.loan_no", fromlist=["x"]).next_no(db, fy)})(
            current_fiscal_year(rnd.start_date or datetime.now())) if rnd.program.operate_mode in ("person", "ingredient") else None,
        **_close_ctx(rnd),
        "missing": __import__("app.services.lunch_missing", fromlist=["x"]).buy_missing(
            rnd, committees, com_kinds, doc_no_rows, _loan_state(rnd), ing_total,
            __import__("app.services.lunch_bk", fromlist=["x"]).day_rows(db, rnd))
            if rnd.program.operate_mode in ("person", "ingredient") else [],
        "setup": _round_setup(rnd, committees, com_kinds, doc_no_rows, menu_days, ing_total, ing_remaining),
    })


def _loan_state(rnd):
    from app.services.lunch_loan import state
    return state(rnd)


def _close_ctx(rnd) -> dict:
    """ยอดที่จะลงบัญชีตอนปิดรอบ (แม่ครัว/ซื้อวัตถุดิบ) ให้หน้ารอบบอกก่อนกด"""
    if rnd.program.operate_mode not in ("person", "ingredient"):
        return {"close_amount": 0.0, "close_parts": "", "close_total": 0.0}
    from app.services.lunch_loan import close_info
    amount, parts = close_info(rnd)
    from sqlalchemy.orm import object_session
    from app.services import lunch_close_pay
    db = object_session(rnd)
    return {"close_amount": amount, "close_parts": parts,
            "close_acc": lunch_close_pay.account_name(db, rnd),
            "close_paid": lunch_close_pay.paid_date(db, rnd),
            "today_be": be_date_input(datetime.now()),
            "close_total": round_spend(rnd),
            "close_dupes": lunch_close_pay.candidates(db, rnd, amount) if rnd.status != "จ่ายแล้ว" else []}


@router.post("/lunch/round/{rid}/paid-date")
def round_paid_date(rid: int, db: Session = Depends(get_db), paid_date: str = Form("")):
    """แก้วันที่จ่ายจริงของรายการปิดรอบ (ไม่ผูกกับวันสิ้นสุดรอบ)"""
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    d = parse_be_date(paid_date)
    if d and rnd.status == "จ่ายแล้ว":
        rnd.paid_date = d
        _sync_round_ledger(db, rnd)
        db.commit()
    return RedirectResponse(f"/lunch/round/{rid}/plan#close", status_code=303)


def _pays_by_round(rnd):
    from app.services.lunch_meals import pays_by_round
    return pays_by_round(rnd)


def _round_pay(db, rnd):
    from app.services.lunch_meals import round_pay
    return round_pay(db, rnd)


def _meal_summary(db, inst):
    from app.services.lunch_meals import summary
    return summary(db, inst)


def _round_setup(rnd, committees, com_kinds, doc_rows, menu_days, ing_total, ing_remaining):
    from app.services.module_setup import lunch_round_steps
    return lunch_round_steps(rnd, committees=committees, com_labels=com_kinds, doc_rows=doc_rows,
                             menu_days=menu_days, ing_total=ing_total, ing_remaining=ing_remaining)


@router.post("/lunch/round/{rid}/installment/add")
def installment_add(rid: int, db: Session = Depends(get_db),
                    start_date: str = Form(""), end_date: str = Form(""),
                    days: str = Form(""), amount: str = Form(""),
                    deliver_date: str = Form(""), inspect_date: str = Form(""),
                    status: str = Form("ร่าง")):
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    seq = max([i.seq for i in rnd.installments], default=0) + 1
    inst = LunchInstallment(
        round_id=rid, seq=seq, start_date=parse_be_date(start_date),
        end_date=parse_be_date(end_date), days=_to_int(days, 0),
        amount=_to_float(amount, 0.0), deliver_date=parse_be_date(deliver_date),
        inspect_date=parse_be_date(inspect_date), status=status)
    db.add(inst)
    db.flush()
    err=_range_error(db,inst,(None,None))
    if err:
        db.rollback();return _calendar_error(f"/lunch/round/{rid}/plan",err)
    dates=lcal.freeze(inst,rnd.program,db)
    if not dates:
        db.rollback();return _calendar_error(f"/lunch/round/{rid}/plan",'ช่วงวันที่นี้ไม่มีวันเรียน')
    inst.days=len(dates)
    _sync_installment_ledger(db, inst)
    db.commit()
    return RedirectResponse(f"/lunch/round/{rid}/plan", status_code=303)


@router.post("/lunch/round/{rid}/installments/auto")
def installments_auto(rid: int, db: Session = Depends(get_db),
                      start_date: str = Form(""), n_inst: str = Form(""), days_each: str = Form("")):
    """แบ่งงวดอัตโนมัติ: กรอกจำนวนงวด + จำนวนวันต่องวด -> สร้างงวดพร้อมช่วงวัน (ไม่นับวันหยุด)"""
    from app.services.thai_holidays import generate_installment_ranges
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    start = parse_be_date(start_date) or rnd.start_date
    n = _to_int(n_inst, 0)
    de = _to_int(days_each, 0)
    if start and n > 0 and de > 0:
        try:
            parts=sc.ranges(db,rnd.program.year,start,[de]*n)
            if rnd.end_date and parts[-1][-1]>rnd.end_date.date():raise ValueError('ช่วงงวดเกินวันสิ้นสุดรอบ กรุณาตรวจช่วงรอบก่อน')
            if rnd.installments and any(i.end_date and parts[0][0]<=i.end_date.date() for i in rnd.installments):raise ValueError('ช่วงงวดที่จะสร้างซ้อนกับงวดเดิม')
        except ValueError as e:return _calendar_error(f"/lunch/round/{rid}/plan",e)
        ranges=[(d[0],d[-1]) for d in parts]
        seq0 = max([i.seq for i in rnd.installments], default=0)
        prog = rnd.program
        rate = float(prog.rate_per_head or 0)
        students = int(prog.total_students or 0)
        for k, (s, e) in enumerate(ranges):
            end_dt = datetime(e.year, e.month, e.day)
            inst = LunchInstallment(
                round_id=rid, seq=seq0 + k + 1,
                start_date=datetime(s.year, s.month, s.day), end_date=end_dt,
                days=de, amount=round(de * students * rate, 2), status="ร่าง",
                deliver_date=end_dt, inspect_date=end_dt)   # ปกติส่งมอบ/ตรวจรับวันสุดท้ายของงวด (แก้ได้)
            db.add(inst)
            import json
            inst.calendar_dates=json.dumps([d.isoformat() for d in parts[k]])
        db.commit()
    return RedirectResponse(f"/lunch/round/{rid}/plan", status_code=303)


def _range_error(db, inst, old_range) -> str:
    """ตรวจช่วงวันที่งวดที่แก้ใหม่ คืนข้อความผิด ('' = ใช้ได้)"""
    from app.models import LunchMealCount
    if any(old_range) and (inst.status not in ('ร่าง','') or inst.round.status=='จ่ายแล้ว' or db.query(LunchLedger).filter_by(installment_id=inst.id).first()):
        return "งวดนี้ส่งมอบ ตรวจรับ หรือจ่ายแล้ว จึงไม่เปลี่ยนช่วงวันที่ย้อนหลัง"
    if old_range[0] and old_range[1]:
        proposed=set(sc.days(db,inst.round.program.year,inst.start_date,inst.end_date))
        for row in db.query(LunchMealCount).filter(LunchMealCount.program_id==inst.round.program_id,LunchMealCount.date>=old_range[0],LunchMealCount.date<=old_range[1]):
            if row.date.date() not in proposed:return 'วันที่จะตัดออกมียอดนักเรียนบันทึกไว้แล้ว กรุณาตรวจข้อมูลก่อนแก้ช่วงงวด'
    s, e = inst.start_date, inst.end_date
    if not s or not e:
        return "กรอกวันเริ่มและวันสิ้นสุดของงวดให้ครบ"
    if e < s:
        return "วันสิ้นสุดต้องไม่ก่อนวันเริ่ม"
    for o in inst.round.installments:
        if o.id != inst.id and o.start_date and o.end_date and not (e < o.start_date or s > o.end_date):
            return f"ช่วงวันที่ซ้อนกับงวดที่ {o.seq} ({be_date_input(o.start_date)} ถึง {be_date_input(o.end_date)})"
    return ""


def _recalc_installment(db, inst) -> None:
    """ช่วงวันที่เปลี่ยน: นับวันทำการใหม่ ค่าจ้างงวด = ยอดนักเรียนจริงถ้าบันทึกครบ ไม่งั้น วัน x นักเรียน x ราคาต่อหัว"""
    from app.services.lunch_meals import apply_amount, workdays
    lcal.freeze(inst,inst.round.program,db)
    inst.days = len(workdays(inst))
    prog = inst.round.program
    inst.amount = round(inst.days * int(prog.total_students or 0) * float(prog.rate_per_head or 0), 2)
    apply_amount(db, inst)


@router.post("/lunch/installment/{iid}/update")
async def installment_update(iid: int, request: Request, db: Session = Depends(get_db)):
    """อัปเดตงวด - เติมเฉพาะช่องที่ส่งมา (รองรับทั้งฟอร์มเต็มและแก้เฉพาะสถานะ/วันในตาราง)"""
    form = await request.form()
    inst = db.get(LunchInstallment, iid)
    if not inst:
        return RedirectResponse("/lunch", status_code=303)

    def has(k):
        return k in form

    def val(k):
        return (form.get(k) or "").strip()

    if form.get('flow_action')=='1':
        from app.services.disburse_payments import lock
        lock(db);db.refresh(inst)
        expected={'ร่าง':'ส่งมอบแล้ว','ส่งมอบแล้ว':'ตรวจรับแล้ว'}.get(inst.status)
        delivery=parse_be_date(val('deliver_date')) if has('deliver_date') else inst.deliver_date
        inspection=parse_be_date(val('inspect_date')) if has('inspect_date') else inst.inspect_date
        error=''
        if val('status')!=expected:error='สถานะงวดเปลี่ยนแล้ว กรุณาโหลดหน้าใหม่ก่อนทำขั้นถัดไป'
        elif not delivery:error='กรุณาระบุวันส่งมอบก่อนบันทึก'
        elif expected=='ตรวจรับแล้ว' and not inspection:error='กรุณาระบุวันตรวจรับ'
        elif expected=='ตรวจรับแล้ว' and inspection<delivery:error='วันตรวจรับต้องไม่ก่อนวันส่งมอบ'
        if error:
            db.rollback();return JSONResponse({'ok':False,'error':error},400)
    old_range = (inst.start_date, inst.end_date)
    claim=lunch_claim.view_map(db,inst.round).get(f'i:{inst.id}')
    if claim and (has('status') or db.query(FinanceTxn).filter_by(disburse_id=claim['id']).first()):
        err='งวดนี้เชื่อมงานการเงินแล้ว กรุณาจัดการสถานะจ่ายที่บันทึกขอเบิกในการเงิน'
        if request.headers.get('x-requested-with')=='fetch':return JSONResponse({'ok':False,'error':err},400)
        return _calendar_error(f'/lunch/round/{inst.round_id}/plan',err)
    if has("start_date"):
        inst.start_date = parse_be_date(val("start_date"))
    if has("end_date"):
        inst.end_date = parse_be_date(val("end_date"))
    if (inst.start_date, inst.end_date) != old_range:
        err = _range_error(db, inst, old_range)
        if err:
            db.rollback()
            if request.headers.get("x-requested-with") == "fetch":
                return JSONResponse({"ok": False, "error": err}, status_code=400)
            from urllib.parse import quote
            return RedirectResponse(f"/lunch/round/{inst.round_id}/plan?err={quote(err)}#installments", status_code=303)
        if not has("days") and not has("amount"):
            _recalc_installment(db, inst)
    if has("days"):
        inst.days = _to_int(val("days"), 0)
    if has("amount"):
        inst.amount = _to_float(val("amount"), 0.0)
    if has("deliver_date"):
        inst.deliver_date = parse_be_date(val("deliver_date"))
    if has("inspect_date"):
        inst.inspect_date = parse_be_date(val("inspect_date"))
    if has("status"):
        inst.status = val("status")
        from app.services.lunch_meals import pays_by_round
        if inst.status == "จ่ายแล้ว" and pays_by_round(inst.round):
            inst.status = "ตรวจรับแล้ว"              # จ่ายทั้งรอบ: งวดจบที่ตรวจรับ
    _sync_installment_ledger(db, inst)
    if inst.round.status == "จ่ายแล้ว":
        _sync_round_ledger(db, inst.round)       # ยอดงวดเปลี่ยนหลังจ่ายรอบแล้ว ให้บัญชีตรงกัน
    db.commit()
    if request.headers.get("x-requested-with") == "fetch":
        return JSONResponse({"ok": True})
    return RedirectResponse(f"/lunch/round/{inst.round_id}/plan#installments", status_code=303)


@router.post("/lunch/installment/{iid}/delete")
def installment_delete(iid: int, db: Session = Depends(get_db)):
    inst = db.get(LunchInstallment, iid)
    rid = inst.round_id if inst else None
    if inst:
        try:lunch_claim.guard_source(db,inst.round,inst)
        except ValueError as e:return _calendar_error(f'/lunch/round/{inst.round_id}/plan',e)
        for l in db.query(LunchLedger).filter_by(installment_id=inst.id).all():
            _delete_ledger(db, l)
        db.delete(inst)
        db.commit()
    return RedirectResponse(f"/lunch/round/{rid}/plan" if rid else "/lunch", status_code=303)


@router.get("/lunch/installment/{iid}/doc")
def installment_doc(iid: int, db: Session = Depends(get_db)):
    """ออกเอกสาร 'งวด X' (ควบคุม+ส่งมอบ+ตรวจรับ) พร้อมเมนูรายวันในช่วงงวด"""
    from app.services.lunch_approval import render_stamped
    inst = db.get(LunchInstallment, iid)
    if not inst:
        return RedirectResponse("/lunch", status_code=303)
    return serve_generated(render_stamped(db, "inst", inst, get_school(db)), _DOCX_MIME)


@router.get("/lunch/installment/{iid}/disburse-doc")
def installment_disburse_doc(iid: int, db: Session = Depends(get_db)):
    """ออกเอกสารขอเบิกจ่ายรายงวด (บันทึก+ใบสำคัญรับเงิน+หนังสือรับรองหักภาษี)"""
    from app.services.lunch_approval import render_stamped
    inst = db.get(LunchInstallment, iid)
    if not inst:
        return RedirectResponse("/lunch", status_code=303)
    return serve_generated(render_stamped(db, "inst-disburse", inst, get_school(db)), _DOCX_MIME)


@router.post("/lunch/round/{rid}/vat")
def round_vat(rid: int, db: Session = Depends(get_db), vat_include: str = Form("")):
    """ผู้รับจ้างจด VAT หรือไม่ ใช้ถอด VAT ก่อนคิดภาษีหัก ณ ที่จ่าย"""
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    rnd.vat_include = bool(vat_include)
    db.commit()
    return RedirectResponse(f"/lunch/round/{rid}/plan#installments", status_code=303)


@router.post("/lunch/round/{rid}/pay-mode")
def round_pay_mode(rid: int, db: Session = Depends(get_db), pay_mode: str = Form("installment")):
    """เลือกวิธีจ่ายเงินของรอบจ้างเหมา: จ่ายทุกงวด / จ่ายครั้งเดียวทั้งรอบ (งวดใช้ส่งมอบ-ตรวจรับ)"""
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    mode = "round" if pay_mode == "round" else "installment"
    back = f"/lunch/round/{rid}/plan#installments"
    try:lunch_claim.guard_source(db,rnd)
    except ValueError as e:return _calendar_error(f'/lunch/round/{rnd.id}/plan',e)
    if mode == "round" and any((i.status or "") == "จ่ายแล้ว" for i in rnd.installments):
        from urllib.parse import quote
        return RedirectResponse(f"/lunch/round/{rid}/plan?err=" + quote(
            "มีงวดที่บันทึกว่าจ่ายแล้ว เปลี่ยนเป็นจ่ายทั้งรอบไม่ได้ ให้เปลี่ยนสถานะงวดนั้นเป็นตรวจรับแล้วก่อน") + "#installments",
            status_code=303)
    rnd.pay_mode = mode
    if mode == "installment" and rnd.status == "จ่ายแล้ว":
        rnd.status = "จ้างแล้ว"                   # กลับไปจ่ายรายงวด: ยกเลิกการจ่ายทั้งรอบ
    db.flush()
    for i in rnd.installments:
        _sync_installment_ledger(db, i)
    _sync_round_ledger(db, rnd)
    db.commit()
    return RedirectResponse(back, status_code=303)


@router.get("/lunch/round/{rid}/disburse-doc")
def round_disburse_doc(rid: int, db: Session = Depends(get_db)):
    """เอกสารขอเบิกจ่ายทั้งรอบ (บันทึก + ใบสำคัญรับเงิน + หนังสือรับรองหักภาษี) รวมทุกงวด"""
    from app.services.lunch_approval import render_stamped
    rnd = db.get(LunchHireRound, rid)
    if not rnd or not rnd.installments:
        return RedirectResponse(f"/lunch/round/{rid}/plan" if rnd else "/lunch", status_code=303)
    return serve_generated(render_stamped(db, "round-disburse", rnd, get_school(db)), _DOCX_MIME)


@router.get("/lunch/installment/{iid}/meals", response_class=HTMLResponse)
def installment_meals(iid: int, request: Request, db: Session = Depends(get_db)):
    """บันทึกจำนวนนักเรียนที่รับประทานจริง รายวัน x รายชั้น ของงวดหนึ่ง (จ้างเหมาปรุงสำเร็จ)"""
    from app.services import lunch_meals as lm
    inst = db.get(LunchInstallment, iid)
    if not inst:
        return RedirectResponse("/lunch", status_code=303)
    rnd, prog = inst.round, inst.round.program
    s = lm.summary(db, inst)
    menus = {m.date.date(): " ".join(x for x in ((m.main or "").strip(), (m.dessert or "").strip()) if x)
             for m in prog.menus if m.date}
    return templates.TemplateResponse("lunch_meals.html", {
        "request": request, "i": inst, "r": rnd, "p": prog, "s": s, "menus": menus,
        "classes": list(prog.classes), "installments": list(rnd.installments),
        "penalty_rate": lm.PENALTY_RATE, "wht_rate": lm.WHT_RATE, "by_round": lm.pays_by_round(rnd),
    })


@router.post("/lunch/installment/{iid}/meals")
async def installment_meals_save(iid: int, request: Request, db: Session = Depends(get_db)):
    """บันทึกยอดนักเรียนรายวันทั้งงวด (ช่อง m_<วัน ISO>_<class_id>) + วันที่ไม่ส่งมอบ แล้วตั้งค่าจ้างงวดตามยอดนักเรียน"""
    from datetime import date as _date
    from app.services import lunch_meals as lm
    inst = db.get(LunchInstallment, iid)
    if not inst:
        return RedirectResponse("/lunch", status_code=303)
    prog = inst.round.program
    form = await request.form()
    valid_days = set(lm.workdays(inst))
    class_ids = {c.id for c in prog.classes}
    per_day = {}
    for key, raw in form.items():
        if not key.startswith("m_"):
            continue
        try:
            _, iso, cid = key.split("_", 2)
            day, cid = _date.fromisoformat(iso), int(cid)
        except ValueError:
            continue
        if day in valid_days and cid in class_ids and str(raw).strip() != "":
            per_day.setdefault(day, {})[cid] = _to_int(raw, 0)
    for day, per_class in per_day.items():
        lm.save_day(db, prog, day, per_class)
    if "penalty_days" in form and (inst.status or "") != "จ่ายแล้ว":
        inst.penalty_days = max(0, _to_int(form.get("penalty_days"), 0))
    db.flush()
    if form.get("use_value") == "1" and (inst.status or "") != "จ่ายแล้ว":
        inst.amount = lm.summary(db, inst)["value"]
        changed = True
    else:
        changed = lm.apply_amount(db, inst)
    db.commit()
    return RedirectResponse(f"/lunch/installment/{iid}/meals?saved=1{'&amt=1' if changed else ''}", status_code=303)


@router.get("/lunch/round/{rid}/receipt-voucher")
def contract_receipt_voucher(rid: int, db: Session = Depends(get_db)):
    """ใบสำคัญรับเงิน (ผู้รับจ้าง/ผู้รับเงิน ลงชื่อรับเงินค่าจ้าง/ค่าวัตถุดิบ)"""
    from app.services.receipt_voucher import render_receipt_voucher
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    school = get_school(db)
    prog = rnd.program
    v = rnd.vendor
    payee = (v.name if v else "") or ""
    payee_addr = (getattr(v, "address", "") or "").strip() if v else ""
    mode = getattr(prog, "operate_mode", "hire")
    what = "ค่าวัตถุดิบประกอบอาหารกลางวัน" if mode == "ingredient" else "ค่าจ้างเหมาประกอบอาหารกลางวัน"
    period = ""
    if rnd.start_date and rnd.end_date:
        period = f" ระหว่างวันที่ {thai_date(rnd.start_date)} ถึงวันที่ {thai_date(rnd.end_date)}"
    payer = (getattr(school, "finance_officer_name", "") or "").strip() \
        or (getattr(school, "director_name", "") or "").strip()
    path = render_receipt_voucher(
        school, payee=payee, payee_address=payee_addr,
        items=[(f"{what}{period}", round(float(rnd.amount or 0), 2))],
        total=round(float(rnd.amount or 0), 2),
        date=rnd.order_date or rnd.end_date, payer=payer,
        subject=f"รอบที่{rnd.seq} ปี{prog.year}")
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/lunch/round/{rid}/order-doc")
def contract_order_doc(rid: int, db: Session = Depends(get_db)):
    """ออกใบสั่งจ้าง (สัญญาต่อรอบ)"""
    from pathlib import Path
    from fastapi.responses import FileResponse
    from app.services.lunch_doc import render_order_doc
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    from app.services.lunch_approval import render_stamped
    path = render_stamped(db, "order", rnd, get_school(db))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# ---------------- คณะกรรมการในสัญญา ----------------
# ชนิดกรรมการต่างกันตามวิธีดำเนินการ:
#  - จ้างเหมา/จ้างบุคคล = TOR / ควบคุมงาน / ตรวจรับ
#  - ซื้อวัตถุดิบเอง = ตรวจรับพัสดุ / ผู้ควบคุมการประกอบอาหาร / ตรวจการประกอบอาหาร
COMMITTEE_KINDS = {"tor": "จัดทำขอบเขตของงาน (TOR)", "control": "ควบคุมงาน", "inspect": "ตรวจรับ"}
COMMITTEE_KINDS_INGREDIENT = {"inspect": "ตรวจรับพัสดุ",
                              "cook_control": "ผู้ควบคุมการประกอบอาหาร",
                              "food_inspect": "ตรวจการประกอบอาหาร"}
COMMITTEE_ROLES = ["ประธานกรรมการ", "กรรมการ", "กรรมการและเลขานุการ"]


def _committee_kinds(prog):
    """ชนิดกรรมการที่ใช้ตามวิธีดำเนินการของโครงการ
    ซื้อวัตถุดิบ + จ้างแม่ครัว (person) = ตรวจรับพัสดุ / ผู้ควบคุมประกอบอาหาร / ตรวจการประกอบอาหาร"""
    if prog and prog.operate_mode in ("ingredient", "person"):
        return COMMITTEE_KINDS_INGREDIENT
    return COMMITTEE_KINDS


@router.post("/lunch/round/{rid}/committee/add")
def committee_add(rid: int, db: Session = Depends(get_db),
                  kind: str = Form("inspect"), name: str = Form(""),
                  position: str = Form("ครู"), role: str = Form("กรรมการ")):
    from app.models import LunchCommittee
    rnd = db.get(LunchHireRound, rid)
    if not rnd or not name.strip():
        return RedirectResponse(f"/lunch/round/{rid}/plan", status_code=303)
    seq = max([m.seq for m in rnd.committees if m.kind == kind], default=0) + 1
    db.add(LunchCommittee(round_id=rid, kind=kind, seq=seq, name=name.strip(),
                          position=position.strip() or "ครู", role=role or "กรรมการ"))
    db.commit()
    return RedirectResponse(f"/lunch/round/{rid}/plan?kind={kind}#committee", status_code=303)


@router.post("/lunch/round/{rid}/committee/pull")
def committee_pull(rid: int, db: Session = Depends(get_db), src_round: str = Form("")):
    """คัดลอกกรรมการทุกชุด (TOR/ควบคุมงาน/ตรวจรับ) จากรอบอื่นในโครงการเดียวกันมาใส่รอบนี้
    ข้ามชื่อที่ซ้ำ (kind เดียวกัน) ไม่ให้เพิ่มซ้ำ"""
    from app.models import LunchCommittee
    rnd = db.get(LunchHireRound, rid)
    src = db.get(LunchHireRound, _to_int(src_round, 0))
    if not rnd or not src or src.id == rnd.id or src.program_id != rnd.program_id:
        return RedirectResponse(f"/lunch/round/{rid}/plan#committee", status_code=303)
    existing = {(m.kind, (m.name or "").strip()) for m in rnd.committees}
    seq_by_kind = {}
    for c in rnd.committees:
        seq_by_kind[c.kind] = max(seq_by_kind.get(c.kind, 0), c.seq)
    lcal.freeze(new,prog,db)
    for m in sorted(src.committees, key=lambda x: (x.kind, x.seq)):
        key = (m.kind, (m.name or "").strip())
        if not key[1] or key in existing:
            continue
        seq_by_kind[m.kind] = seq_by_kind.get(m.kind, 0) + 1
        db.add(LunchCommittee(round_id=rid, kind=m.kind, seq=seq_by_kind[m.kind],
                              name=m.name, position=m.position, role=m.role))
        existing.add(key)
    db.commit()
    return RedirectResponse(f"/lunch/round/{rid}/plan#committee", status_code=303)


@router.post("/lunch/committee/{mid}/inspect-days")
def committee_inspect_days(mid: int, db: Session = Depends(get_db),
                           days: list[str] = Form(default=[])):
    """บันทึกวันตรวจรับของกรรมการตรวจรับคนหนึ่ง (เลือกจากวันทำการในรอบ) เก็บเป็น ISO คั่นด้วย ,"""
    from app.models import LunchCommittee
    m = db.get(LunchCommittee, mid)
    if not m:
        return RedirectResponse("/lunch", status_code=303)
    rid = m.round_id
    # 1 วัน 1 คน: ตัดวันที่กรรมการคนอื่นเลือกไว้แล้วออก (กันชนกัน คนอื่นได้สิทธิ์ก่อน)
    others = set()
    for mm in (m.round.committees if m.round else []):
        if mm.kind == "inspect" and mm.id != m.id:
            others |= {d.strip() for d in (mm.inspect_days or "").split(",") if d.strip()}
    clean = [d.strip() for d in days if d and d.strip() and d.strip() not in others]
    m.inspect_days = ",".join(dict.fromkeys(clean))   # ไม่ซ้ำ + คงลำดับ
    db.commit()
    return RedirectResponse(f"/lunch/round/{rid}/plan?kind=inspect#committee", status_code=303)


def _round_workdays(rnd):
    return lcal.round_days(rnd)


@router.post("/lunch/round/{rid}/copy-plan")
def copy_plan(rid: int, db: Session = Depends(get_db), src_round: str = Form(""),
              copy_menu: str = Form(""), copy_ing: str = Form("")):
    """คัดลอกเมนู(+วัตถุดิบ) จากรอบอื่นมาใส่รอบนี้ โดยจับคู่ 'วันทำการที่ N' ของต้นทาง->ปลายทาง
    (ข้ามวันที่ปลายทางมีข้อมูลอยู่แล้ว กันซ้ำ)"""
    from app.models import LunchMenu, LunchIngredient
    rnd = db.get(LunchHireRound, rid)
    src = db.get(LunchHireRound, _to_int(src_round, 0))
    if not rnd or not src or src.id == rnd.id:
        return RedirectResponse(f"/lunch/round/{rid}/plan", status_code=303)
    want_menu = bool(copy_menu)
    want_ing = bool(copy_ing)
    prog, sprog = rnd.program, src.program
    src_days, tgt_days = _round_workdays(src), _round_workdays(rnd)
    src_menu = {m.date.date(): m for m in sprog.menus if m.date}
    src_ing = {}
    for ig in sprog.ingredients:
        if ig.date:
            src_ing.setdefault(ig.date.date(), []).append(ig)
    have_menu = {m.date.date() for m in prog.menus if m.date}
    have_ing = {ig.date.date() for ig in prog.ingredients if ig.date}
    n_menu = n_ing = 0
    for i, sd in enumerate(src_days):
        if i >= len(tgt_days):
            break
        td = tgt_days[i]
        tdt = datetime(td.year, td.month, td.day)
        if want_menu and sd in src_menu and td not in have_menu:
            m = src_menu[sd]
            db.add(LunchMenu(program_id=prog.id, date=tdt, main=m.main, dessert=m.dessert,
                             note=m.note))
            have_menu.add(td); n_menu += 1
        if want_ing and sd in src_ing and td not in have_ing:
            for k, ig in enumerate(sorted(src_ing[sd], key=lambda x: x.seq), 1):
                db.add(LunchIngredient(program_id=prog.id, date=tdt, seq=k, name=ig.name,
                                       quantity=ig.quantity, unit=ig.unit, unit_price=ig.unit_price))
            have_ing.add(td); n_ing += 1
    db.commit()
    resync_program_ledger(db, prog); db.commit()
    from urllib.parse import quote
    msg = f"คัดลอกแล้ว: เมนู {n_menu} วัน · วัตถุดิบ {n_ing} วัน"
    return RedirectResponse(f"/lunch/round/{rid}/plan?msg={quote(msg)}", status_code=303)


@router.post("/lunch/committee/{cid}/delete")
def committee_delete(cid: int, db: Session = Depends(get_db)):
    from app.models import LunchCommittee
    m = db.get(LunchCommittee, cid)
    rid = m.round_id if m else None
    kind = m.kind if m else ""
    if m:
        db.delete(m)
        db.commit()
    return RedirectResponse(f"/lunch/round/{rid}/plan?kind={kind}#committee" if rid else "/lunch",
                           status_code=303)


@router.get("/lunch/round/{rid}/committee-doc")
def committee_order_doc(rid: int, db: Session = Depends(get_db)):
    """ออกคำสั่งแต่งตั้งคณะกรรมการ (3 คำสั่ง: TOR/ควบคุมงาน/ตรวจรับ)"""
    from pathlib import Path
    from fastapi.responses import FileResponse
    from app.services.lunch_doc import render_committee_order_doc
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    from app.services.lunch_approval import render_stamped
    path = render_stamped(db, "committee", rnd, get_school(db))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/lunch/round/{rid}/hire-report-doc")
def contract_hire_report_doc(rid: int, db: Session = Depends(get_db)):
    """ออกรายงานขอจ้าง (บันทึกข้อความเปิดเรื่อง)"""
    from pathlib import Path
    from fastapi.responses import FileResponse
    from app.services.lunch_doc import render_hire_report_doc
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    from app.services.lunch_approval import render_stamped
    path = render_stamped(db, "hire-report", rnd, get_school(db))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def _round_docfile(rid, db, render_name):
    from pathlib import Path
    from fastapi.responses import FileResponse
    import app.services.lunch_doc as ld
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    path = getattr(ld, render_name)(rnd, get_school(db))
    _key = {"render_winner_doc": "winner", "render_result_doc": "result"}.get(render_name)
    if _key:
        from app.services.lunch_approval import KIND_OF, stamp
        stamp(KIND_OF[_key], rnd.id, path, get_school(db))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/lunch/round/{rid}/winner-doc")
def contract_winner_doc(rid: int, db: Session = Depends(get_db)):
    return _round_docfile(rid, db, "render_winner_doc")


@router.get("/lunch/round/{rid}/result-doc")
def contract_result_doc(rid: int, db: Session = Depends(get_db)):
    return _round_docfile(rid, db, "render_result_doc")


@router.get("/lunch/round/{rid}/tor-request-doc")
def contract_tor_request_doc(rid: int, db: Session = Depends(get_db)):
    return _round_docfile(rid, db, "render_tor_request_doc")


@router.get("/lunch/round/{rid}/tor-doc")
def contract_tor_doc(rid: int, db: Session = Depends(get_db)):
    return _round_docfile(rid, db, "render_tor_doc")


@router.get("/lunch/round/{rid}/quotation-doc")
def contract_quotation_doc(rid: int, db: Session = Depends(get_db)):
    return _round_docfile(rid, db, "render_quotation_doc")


@router.get("/lunch/round/{rid}/bundle-doc")
def contract_bundle_doc(rid: int, db: Session = Depends(get_db)):
    """ออกเอกสารต่อรอบทั้งชุดเป็นไฟล์เดียว"""
    return _round_docfile(rid, db, "render_contract_bundle")


# ---------------- เอกสารรูปแบบ 1: ซื้อวัตถุดิบ (ยืมเงิน->ส่งใช้) ----------------
def _round_ingredient_doc(rid, db, render_name):
    from pathlib import Path
    from fastapi.responses import FileResponse
    import app.services.lunch_ingredient_doc as ig
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse("/lunch", status_code=303)
    path = getattr(ig, render_name)(rnd, get_school(db))
    _key = next((f"i:{k}" for k, v in _INGREDIENT_DOCS.items() if v == render_name), "")
    from app.services.lunch_approval import KIND_OF, stamp
    if _key in KIND_OF:
        stamp(KIND_OF[_key], rnd.id, path, get_school(db))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# kind -> ฟังก์ชัน สำหรับเอกสารซื้อวัตถุดิบ
_INGREDIENT_DOCS = {
    "menu-list": "render_menu_list", "report": "render_purchase_report",
    "borrow": "render_borrow_memo", "loan": "render_loan_contract",
    "photos": "render_food_photos", "estimate": "render_estimate",
    "purchase": "render_purchase_form", "material": "render_material_report_form",
    "receipt": "render_receipt_form", "control": "render_control_report",
    "summary": "render_purchase_summary", "inspect-assign": "render_inspect_assign",
    "inspect-notify": "render_inspect_notify", "inspect-note": "render_inspection_note",
    "repay": "render_repay_memo", "bundle": "render_ingredient_bundle",
    "reimburse": "render_reimburse_summary", "purchase-attach": "render_purchase_attach",
    "ingredient-deliver": "render_ingredient_deliver", "inspect-detail": "render_inspect_detail",
    "reimburse-advance": "render_reimburse_advance", "wht-cook": "render_wht_cook",
    "ingredient-receipt": "render_ingredient_receipt",
}


@router.get("/lunch/round/{rid}/ingredient-doc/{kind}")
def contract_ingredient_doc(rid: int, kind: str, db: Session = Depends(get_db)):
    render_name = _INGREDIENT_DOCS.get(kind)
    if not render_name:
        return RedirectResponse(f"/lunch/round/{rid}/plan", status_code=303)
    return _round_ingredient_doc(rid, db, render_name)


# ---------------- เอกสารรูปแบบ 2: จ้างเหมาประกอบอาหาร (จ้างแม่ครัว) วิธีเฉพาะเจาะจง ----------------
_PERSON_DOCS = {
    "hire-report": "render_p_hire_report", "tor": "render_p_tor",
    "quotation": "render_p_quotation", "result": "render_p_result",
    "winner": "render_p_winner", "order": "render_p_order",
    "hire-order": "render_order_doc", "bundle": "render_person_bundle",
}


@router.get("/lunch/round/{rid}/person-doc/{kind}")
def contract_person_doc(rid: int, kind: str, db: Session = Depends(get_db)):
    import app.services.lunch_person_doc as pd
    rnd = db.get(LunchHireRound, rid)
    if not rnd:
        return RedirectResponse(f"/lunch/round/{rid}/plan", status_code=303)
    _mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    # เอกสารค่าจ้างระดับรอบ (แม่ครัวไม่แบ่งงวด: ส่งมอบ/ตรวจรับ/เบิกจ่าย = ทั้งรอบ 1 ครั้ง)
    if kind in ("deliver", "disburse"):
        from app.services.lunch_approval import render_stamped
        return serve_generated(render_stamped(db, "p:" + kind, rnd, get_school(db)), _mime)
    render_name = _PERSON_DOCS.get(kind)
    if not render_name:
        return RedirectResponse(f"/lunch/round/{rid}/plan", status_code=303)
    path = getattr(pd, render_name)(rnd, get_school(db))
    from app.services.lunch_approval import KIND_OF, stamp
    if "p:" + kind in KIND_OF:
        stamp(KIND_OF["p:" + kind], rnd.id, path, get_school(db))
    return serve_generated(path, _mime)


def _calendar_error(back,error):
    from urllib.parse import quote
    return RedirectResponse(back+'?err='+quote(str(error))+'#installments',303)


@router.get('/lunch/round/{rid}/calendar-review',response_class=HTMLResponse)
def calendar_review(rid:int,request:Request,db:Session=Depends(get_db)):
    rnd=db.get(LunchHireRound,rid)
    if not rnd:return RedirectResponse('/lunch',303)
    return templates.TemplateResponse('lunch_calendar_review.html',dict(request=request,r=rnd,p=rnd.program,
        review=lcal.preview(db,rnd),calendar_link=sc.settings_link(rnd.program.year,f'/lunch/round/{rid}/plan#installments')))


@router.post('/lunch/round/{rid}/calendar-review')
async def calendar_review_apply(rid:int,request:Request,db:Session=Depends(get_db)):
    rnd=db.get(LunchHireRound,rid)
    if not rnd:return RedirectResponse('/lunch',303)
    form=await request.form()
    try:
        n=lcal.apply(db,rnd,form.get('token',''));db.commit()
    except ValueError as e:
        db.rollback();return _calendar_error(f'/lunch/round/{rid}/calendar-review',e)
    return RedirectResponse(f'/lunch/round/{rid}/plan?calendar_updated={n}#installments',303)


# Explicit served-day selection shares the same safeguards and stale-data check
# as automatic calendar realignment. No financial records are generated here.
@router.get('/lunch/installment/{iid}/dates')
def installment_dates(iid:int,request:Request,db:Session=Depends(get_db)):
    i=db.get(LunchInstallment,iid)
    if not i:return JSONResponse({'error':'ไม่พบงวดนี้'},status_code=404)
    rnd=i.round
    linked=db.query(LunchLedger).filter_by(installment_id=i.id).first() is not None
    readonly=(request.session.get('director') and not request.session.get('owner')) or rnd.status=='จ่ายแล้ว' or i.status not in ('ร่าง','') or linked
    previous=db.query(LunchInstallment).filter_by(round_id=rnd.id).order_by(LunchInstallment.seq,LunchInstallment.id).all()
    prior=previous[:next(n for n,x in enumerate(previous) if x.id==i.id)]
    lower=([rnd.start_date.date()] if rnd.start_date else [])+[x.end_date.date()+timedelta(days=1) for x in prior if x.end_date]
    minimum=max(lower) if lower else None
    return JSONResponse(dict(id=i.id,seq=i.seq,days=int(i.days or len(lcal.stored_days(i,rnd.program))),readonly=bool(readonly),
        selected=[d.isoformat() for d in lcal.stored_days(i,rnd.program)],
        calendar=sc.state(db,rnd.program.year),minimum=minimum.isoformat() if minimum else '',
        round_end=rnd.end_date.date().isoformat() if rnd.end_date else '',
        preview_url=f'/lunch/installment/{iid}/dates-preview'))


async def _selected_dates_page(iid,request,db,confirm=False):
    import json
    i=db.get(LunchInstallment,iid)
    if not i:return RedirectResponse('/lunch',303)
    rnd=i.round;form=await request.form()
    try:
        selected=json.loads(form.get('selected_dates','[]'))
        if not isinstance(selected,list) or len(selected)>366:raise ValueError('รายการวันที่ไม่ถูกต้อง')
        if confirm:
            n=lcal.apply(db,rnd,form.get('token',''),iid,selected);db.commit()
            return RedirectResponse(f'/lunch/round/{rnd.id}/plan?calendar_updated={n}#inst-{iid}',303)
        review=lcal.preview(db,rnd,iid,selected)
        return templates.TemplateResponse('lunch_calendar_review.html',dict(request=request,r=rnd,p=rnd.program,
            review=review,manual=True,selected_dates=json.dumps(selected),selected_iid=iid,
            review_title=f'ตรวจวันที่ที่เลือก · งวด {i.seq}',new_label='หลังแก้ไข',
            confirm_action=f'/lunch/installment/{iid}/dates-confirm',
            calendar_link=sc.settings_link(rnd.program.year,f'/lunch/round/{rnd.id}/plan#installments')))
    except (ValueError,TypeError) as e:
        db.rollback();return _calendar_error(f'/lunch/round/{rnd.id}/plan',e)


@router.post('/lunch/installment/{iid}/dates-preview',response_class=HTMLResponse)
async def installment_dates_preview(iid:int,request:Request,db:Session=Depends(get_db)):
    return await _selected_dates_page(iid,request,db)


@router.post('/lunch/installment/{iid}/dates-confirm')
async def installment_dates_confirm(iid:int,request:Request,db:Session=Depends(get_db)):
    return await _selected_dates_page(iid,request,db,confirm=True)


def _detail_ui(db, rnd, request):
    from app.services.lunch_dashboard import round_card
    ids = {i.id for i in rnd.installments}
    rows = [l for l in rnd.program.ledger if l.round_id == rnd.id or l.installment_id in ids
            or (rnd.loan_id and l.loan_id == rnd.loan_id)]
    paid = sum(float(l.amount or 0) * (1 if l.kind == "out" else -1 if l.loan_return_id else 0) for l in rows)
    can_finance = bool(request.session.get("owner") or request.session.get("director")
                       or "finance" in parse_modules(request.session.get("mods", "")))
    return dict(card=round_card(db, rnd, can_finance), paid=round(paid,2),
                budget=float(rnd.program.total_students or 0)*float(rnd.program.rate_per_head or 0)*float(rnd.days or 0))


@router.post("/lunch/installment/{iid}/undo-step")
def undo_installment_step(iid: int, db: Session = Depends(get_db), expected_status: str = Form("")):
    from app.services.disburse_payments import lock
    lock(db)
    inst = db.get(LunchInstallment, iid)
    if not inst:
        db.rollback();return RedirectResponse('/lunch',status_code=303)
    db.refresh(inst)
    rnd=inst.round;back=f'/lunch/round/{rnd.id}/plan'
    claims=lunch_claim.view_map(db,rnd)
    posted=db.query(LunchLedger).filter((LunchLedger.installment_id==iid)|(LunchLedger.round_id==rnd.id)).first()
    if inst.status!=expected_status or inst.status not in ('ส่งมอบแล้ว','ตรวจรับแล้ว'):
        db.rollback();return _calendar_error(back,'สถานะงวดเปลี่ยนแล้ว กรุณาโหลดหน้าใหม่ก่อนย้อนขั้นตอน')
    if rnd.status=='จ่ายแล้ว' or posted or claims.get(f'i:{iid}') or claims.get(f'r:{rnd.id}'):
        db.rollback();return _calendar_error(back,'มีรายการบัญชีหรือเรื่องขอเบิกที่เชื่อมอยู่ กรุณาจัดการที่ต้นทางก่อนย้อนสถานะ')
    if inst.status=='ตรวจรับแล้ว':
        inst.status='ส่งมอบแล้ว';inst.inspect_date=None
    else:
        inst.status='ร่าง';inst.deliver_date=None;inst.inspect_date=None
    db.commit()
    return RedirectResponse(back+f'#inst-{iid}',status_code=303)
