# -*- coding: utf-8 -*-
"""
finance.py - งานการเงิน
หน้าหลักการเงิน + ทะเบียนคุมเงินแยกบัญชี (รับ-จ่าย-คงเหลือ)
+ บันทึกขออนุมัติเบิกจ่าย (ออก Word, เชื่อมเรื่องพัสดุ) + ทะเบียนใบเสร็จ/ใบสำคัญ
+ รายงานการเงิน (Excel) + นำเข้าข้อมูลจาก Excel
เลขบันทึกขอเบิกจ่ายใช้ชุดเลขกลาง 'memo' ร่วมกับทุกงาน
"""
from app.services.txn_order import txn_key
from pathlib import Path
from datetime import datetime, timedelta

from fastapi import APIRouter, Request, Depends, Form, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse, JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy import update
from urllib.parse import quote
from app.services import disburse_payments as payments, lunch_claim
from app.services import disburse_split as splits
from app.services.finance_txn_text import display_notes as txn_display_notes

from app.database import get_db
from app.models import (
    FinanceAccount, FinanceTxn, DisburseMemo, Receipt, Procurement, AccountOpening,
    AccountItem, Project, MoneyLoan, LoanReturn, CheckPayment, BankRecon,
)
from app.services.budget import current_plan_year, plan_year_label
from app.services.project_activity import activity_maps, valid_activity
from app.thai_utils import SCHOOL_LEVELS
from app.services.ebudget_cat import EXPENSE as EB_EXPENSE, INCOME as EB_INCOME
from app.services import ebudget_staff as eb_staff
from app.services import docno
from app.services.asset_utils import (
    account_balance, account_balance_year, opening_for, recon_sides,
    account_balance_asof, item_remaining_asof,
)
from app.services.cash_report import render_cash_report, DEPOSIT_TYPES
from app.services.fin_registers import (
    special_form, SPECIAL_LABEL, render_account_register,
    render_safe_custody, render_disburse_register,
    render_money_register, render_all_registers,
)
from app.services.ledger_book_doc import (
    render_cash_book, render_cash_book_fund, build_cash_book_xlsx, build_cash_book_fund_xlsx,
    render_general_ledger, build_ledger_xlsx,
)
from app.services.doc_number import suggest_doc_no, commit_doc_no, check_doc_no, parse_seq, remove_issued
from app.services.finance_doc import render_disburse
from app.services.finance_io import build_finance_template, import_finance_workbook
from app.services.finance_report import export_finance_report
from app.thai_utils import current_fiscal_year, parse_be_date, be_date_input, thai_date
from app.templating import templates
from app.routers.pages import get_school, _to_int, _to_float, serve_generated
from app.thai_utils import fiscal_year_options

from app.models import TravelRequest, WithholdingCertificate
from app.services import staff

router = APIRouter()
from app.routers.withholding import router as withholding_router
router.include_router(withholding_router)
from app.routers.subsidy import router as subsidy_router
router.include_router(subsidy_router)

_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

# ประเภทเงินตามงบ (คอลัมน์สมุดเงินสดราชการ) - เก็บเป็นข้อความไทยตรงๆ
from app.services.finance_types import (FUND_TYPES, FUND_DEFAULT as _FUND_DEFAULT,
                                        resolve_fund_type, fund_color)

# ชุดหมวดสำเร็จรูป (กดปุ่มเดียวสร้างทั้งโครง) - (ชื่อหมวดแม่ | None, [รายการลูก])
PRESET_SETS = {
    "subsidy_head": {
        "label": "เงินอุดหนุนรายหัว (5 รายการมาตรฐาน)",
        "parent": "เงินอุดหนุนทั่วไป",
        "children": ["ค่าจัดการเรียนการสอน", "ค่าหนังสือเรียน", "ค่าอุปกรณ์การเรียน",
                     "ค่าเครื่องแบบนักเรียน", "ค่ากิจกรรมพัฒนาคุณภาพผู้เรียน"],
    },
    "state_interest": {
        "label": "ดอกเบี้ยรายได้แผ่นดิน",
        "parent": None,
        "children": ["ดอกเบี้ยเงินฝากธนาคาร", "ดอกเบี้ยเงินอุดหนุน", "ดอกเบี้ยเงินอาหารกลางวัน"],
    },
}


# ปีงบที่ให้เลือกได้เสมอ แม้ยังไม่มีข้อมูลสักรายการ
_YEARS_BACK = 2         # ย้อนหลังกี่ปี (ไว้ลงข้อมูลเก่าที่ยังไม่ได้บันทึก)
_YEARS_AHEAD = 1        # ล่วงหน้ากี่ปี (ไว้ตั้งงบปีหน้าก่อนขึ้นปีงบใหม่)


def _finance_years(db, fy: int) -> list:
    """รายชื่อปีงบให้เลือก เรียงใหม่ไปเก่า

    เดิมคืนเฉพาะปีที่ "มีข้อมูลอยู่แล้ว" + ปีปัจจุบัน ซึ่งทำให้โรงเรียนที่เพิ่งเริ่มใช้
    เห็นปีเดียว แล้วย้อนไปลงข้อมูลปีก่อนไม่ได้เลย (ไก่กับไข่: ไม่มีข้อมูลจึงไม่มีปีให้เลือก
    พอเลือกปีไม่ได้ก็ลงข้อมูลไม่ได้) จึงเปิดช่วงปีไว้ให้เสมอ
    """
    ys = {r[0] for r in db.query(FinanceTxn.fiscal_year).distinct()}
    ys |= {r[0] for r in db.query(AccountOpening.fiscal_year).distinct()}
    ys |= {r[0] for r in db.query(AccountItem.fiscal_year).distinct()}   # ตั้งงบไว้แต่ยังไม่มีรายการ
    ys |= {r[0] for r in db.query(DisburseMemo.fiscal_year).distinct()}
    ys |= {r[0] for r in db.query(Procurement.fiscal_year).distinct()}
    return fiscal_year_options(ys, fy, _YEARS_BACK, _YEARS_AHEAD)


# ---------------- Dashboard ----------------
@router.get("/finance", response_class=HTMLResponse)
def finance_dashboard(request: Request, db: Session = Depends(get_db), year: int | None = None):
    from app.services.dashboard_tasks import finance_tasks
    from app.services.finance_setup import setup_steps as finance_setup_steps
    fy = year or current_fiscal_year()
    accounts = db.query(FinanceAccount).order_by(FinanceAccount.name).all()
    if not 2500 <= fy <= 2800:raise HTTPException(400,'ปีงบประมาณไม่ถูกต้อง')
    balances=[dict(account=a,balance=account_balance_year(a,fy)) for a in accounts]
    total_bal = sum(row['balance'] for row in balances)
    cards=finance_tasks(db,fy)
    from app.services.finance_overview import overview
    dashboard=overview(db,fy,cards)
    txns = db.query(FinanceTxn).filter_by(fiscal_year=fy).all()
    total_in = sum(t.amount or 0 for t in txns if t.kind == "in" and not t.no_count)    # โอนภายในไม่ใช่รายรับ
    total_out = sum(t.amount or 0 for t in txns if t.kind == "out" and not t.no_count)
    return templates.TemplateResponse("finance_dashboard.html", {
        "request": request, "school": get_school(db), "fiscal_year": fy,
        "years": _finance_years(db, fy), "next_year": fy + 1,
        "accounts": accounts, "total_bal": total_bal,
        "total_in": total_in, "total_out": total_out,
        "n_disburse": db.query(DisburseMemo).filter_by(fiscal_year=fy).count(),
        "n_receipt": db.query(Receipt).filter_by(fiscal_year=fy).count(),
        "task_cards": cards, "dashboard": dashboard, "account_rows": balances,
        "setup": finance_setup_steps(db, fy, get_school(db)),
        "recent_disburse": dashboard["recent"],
        "health": _health_counts(db, fy),
    })


def _health_counts(db, fy):
    from app.services.finance_health import run
    try:
        return run(db, fy)["counts"]
    except Exception as e:  # noqa: BLE001  ตรวจไม่ได้ไม่ควรทำให้หน้าแรกการเงินพัง
        print("[finance-health]", repr(e))
        return None


@router.get("/finance/health", response_class=HTMLResponse)
def finance_health_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    """ตรวจสุขภาพข้อมูลการเงิน: บอกสิ่งที่ควรแก้ / ควรเช็ค / ควรสังเกต พร้อมลิงก์ไปหน้าที่แก้ได้ (ไม่แก้ข้อมูลเอง)"""
    from app.services.finance_health import run, LEVELS
    from app.services.nav import _health_cache
    _health_cache.clear()          # เปิดหน้านี้ = ดูผลล่าสุด กระดิ่งก็ควรตรงกัน
    fy = year or current_fiscal_year()
    return templates.TemplateResponse("finance_health.html", {
        "request": request, "school": get_school(db), "fiscal_year": fy,
        "years": _finance_years(db, fy), "levels": LEVELS, "h": run(db, fy),
        "err": request.query_params.get("err", ""), "ok": request.query_params.get("ok", ""),
    })


@router.post("/finance/health/ack")
def finance_health_ack(request: Request, db: Session = Depends(get_db), year: str = Form(""),
                       key: str = Form(""), sig: str = Form("")):
    """ตรวจแล้ว ไม่ใช่ปัญหา (เฉพาะข้อควรเช็ค/ควรสังเกต) · รายการเปลี่ยนเมื่อไร ข้อนั้นกลับมาเตือนเอง"""
    from app.services.finance_health import set_ack
    y = _to_int(year, current_fiscal_year())
    try:
        set_ack(db, key.strip(), sig.strip(), request.session.get("name", ""))
    except ValueError as e:
        db.rollback()
        return RedirectResponse(f"/finance/health?year={y}&err=" + quote(str(e)), status_code=303)
    return RedirectResponse(f"/finance/health?year={y}#lv-dismissed", status_code=303)


@router.get("/finance/paid-before", response_class=HTMLResponse)
def paid_before_page(request: Request, db: Session = Depends(get_db), cutoff: str = ""):
    """เรื่องพัสดุที่จ่ายเงินไปก่อนเริ่มใช้ระบบ แต่ยังขึ้นว่ารอจ่าย ติ๊กเลือกแล้วทำเครื่องหมายทีเดียว"""
    from app.services import paid_before as pb
    cut = parse_be_date(cutoff) if cutoff.strip() else None
    cut = cut or pb.default_cutoff(db)
    rows, done = pb.candidates(db, cut), pb.marked(db)
    pids = {p.project_id for p in rows + done if p.project_id}
    projects = {p.id: p for p in db.query(Project).filter(Project.id.in_(pids))} if pids else {}
    return templates.TemplateResponse("finance_paid_before.html", {
        "request": request, "school": get_school(db), "cutoff": cut, "rows": rows, "done": done,
        "projects": projects, "proc_date": pb.proc_date,
        "msg": request.query_params.get("msg", ""), "err": request.query_params.get("err", ""),
    })


@router.post("/finance/paid-before")
async def paid_before_save(request: Request, db: Session = Depends(get_db)):
    """ทำเครื่องหมาย (on=1) หรือยกเลิก (on=0) · back = หน้าที่กดมา (หน้ารวม หรือหน้าเรื่องพัสดุ)"""
    from app.services import paid_before as pb
    form = await request.form()
    on = form.get("on") == "1"
    back = form.get("back") or "/finance/paid-before"
    if not back.startswith("/") or back.startswith("//"):
        back = "/finance/paid-before"
    sep = "&" if "?" in back else "?"
    ids = [v for v in form.getlist("pid") if str(v).isdigit()]
    if not ids:
        return RedirectResponse(back + sep + "err=" + quote("ยังไม่ได้เลือกเรื่อง"), status_code=303)
    try:
        n = pb.set_mark(db, ids, on)
    except ValueError as e:
        db.rollback()
        return RedirectResponse(back + sep + "err=" + quote(str(e)), status_code=303)
    msg = f"ทำเครื่องหมายจ่ายแล้วก่อนเริ่มใช้ระบบ {n} เรื่อง" if on else f"ยกเลิกเครื่องหมาย {n} เรื่อง"
    return RedirectResponse(back + sep + "msg=" + quote(msg), status_code=303)


@router.post("/finance/txn/{tid}/move-year")
def finance_txn_move_year(tid: int, db: Session = Depends(get_db), back: str = Form("")):
    """ย้ายรายการที่ลงผิดปีงบ ไปปีงบตามวันที่ (ปุ่มในหน้าตรวจสุขภาพข้อมูล)"""
    from app.services.finance_health import move_txn_year
    y = _to_int(back, current_fiscal_year())
    try:
        r = move_txn_year(db, tid)
    except ValueError as e:
        db.rollback()
        return RedirectResponse(f"/finance/health?year={y}&err=" + quote(str(e)), status_code=303)
    note = f"ย้ายรายการไปทะเบียนปีงบ {r['new']} แล้ว"
    if r["item_lost"]:
        note += f" แต่ปีงบ {r['new']} ไม่มีหมวด \"{r['item_name']}\" รายการจึงยังไม่ระบุหมวด เลือกหมวดได้ที่ทะเบียนปีงบ {r['new']}"
    return RedirectResponse(f"/finance/health?year={y}&ok=" + quote(note), status_code=303)


@router.post("/finance/health/unack")
def finance_health_unack(db: Session = Depends(get_db), year: str = Form(""), key: str = Form("")):
    from app.services.finance_health import clear_ack
    clear_ack(db, key.strip())
    return RedirectResponse(f"/finance/health?year={_to_int(year, current_fiscal_year())}", status_code=303)


# ---------------- ยกยอดคงเหลือไปปีงบถัดไป (ไม่ลบข้อมูลเก่า) ----------------
@router.post("/finance/carry-forward")
def carry_forward(db: Session = Depends(get_db), year: str = Form("")):
    """คัดลอกยอดคงเหลือสิ้นปีงบ {year} ไปตั้งเป็น 'ยอดยกมา' ของปีงบถัดไป
    ไม่ลบรายการเดิม (ปีเก่ายังกดกลับไปดูได้) - upsert จึงกดซ้ำได้ ค่าจะอัปเดตให้ตรงเสมอ"""
    src = _to_int(year, current_fiscal_year())
    nxt = src + 1
    from app.services.finance_openings import carry
    try:
        carry(db,src)
        db.commit()
    except ValueError as exc:
        db.rollback()      # ไม่มีอะไรเปลี่ยน · กลับหน้าการเงินพร้อมคำอธิบาย (เดิมขึ้นหน้า error 409 ให้งง)
        return RedirectResponse(f"/finance?year={nxt}&carry_err=" + quote(str(exc)), status_code=303)
    return RedirectResponse(f"/finance?year={nxt}&carried={src}", status_code=303)



@router.get("/finance/receipts/register.docx")
def receipt_register_docx(db: Session = Depends(get_db), year: int | None = None):
    """ทะเบียนคุมใบเสร็จรับเงินและใบสำคัญรับเงิน (พิมพ์เก็บเป็นหลักฐาน)"""
    from app.models import Receipt
    from app.services.fin_registers import render_receipt_register
    fy = year or current_fiscal_year()
    names = {a.id: a.name for a in db.query(FinanceAccount).all()}
    rows = [(r, names.get(r.account_id, ""))
            for r in (db.query(Receipt).filter_by(fiscal_year=fy)
                      .order_by(Receipt.date, Receipt.id).all())]
    return serve_generated(render_receipt_register(get_school(db), fy, rows), _DOCX)


# ---------------- ทะเบียนคุมเงิน (บัญชี + ledger) ----------------
@router.get("/finance/accounts", response_class=HTMLResponse)
def accounts_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    fy = year or current_fiscal_year()
    accounts = db.query(FinanceAccount).order_by(FinanceAccount.name).all()
    # งบตามหมวด (รวมทุกหมวด/รายการย่อยของบัญชี ในปีงบนั้น) - โชว์ระดับบัญชี
    budget_by_acct = {}
    items_by_acct = {}
    all_items = (db.query(AccountItem).filter_by(fiscal_year=fy)
                 .order_by(AccountItem.account_id, AccountItem.id).all())
    for it in all_items:
        budget_by_acct[it.account_id] = budget_by_acct.get(it.account_id, 0.0) + (it.budget or 0.0)
        items_by_acct.setdefault(it.account_id, []).append(it)
    # รับ-จ่าย-คงเหลือ รายรายการย่อย (เงินอุดหนุนต้องดูระดับรายการย่อยได้ ไม่ใช่เห็นแต่ยอดรวม)
    flow = {}
    for t in db.query(FinanceTxn).filter_by(fiscal_year=fy).all():
        if not t.item_id:
            continue
        cur = flow.setdefault(t.item_id, {"in": 0.0, "out": 0.0})
        cur["in" if (t.kind or "in") == "in" else "out"] += float(t.amount or 0)
    item_rows = {}
    for aid_, rows_ in items_by_acct.items():
        kids = {}
        for it in rows_:
            if it.parent_id:
                kids.setdefault(it.parent_id, []).append(it)
        out = []
        for it in rows_:
            if it.parent_id:
                continue                       # ลูกจะถูกแทรกต่อท้ายแม่ของตัวเอง
            for lv, node in [(0, it)] + [(1, k) for k in kids.get(it.id, [])]:
                fam = [node] + kids.get(node.id, [])
                got = sum(flow.get(x.id, {}).get("in", 0.0) for x in fam)
                used = sum(flow.get(x.id, {}).get("out", 0.0) for x in fam)
                budget = sum(float(x.budget or 0) for x in kids.get(node.id, [])) if kids.get(node.id) else float(node.budget or 0)
                out.append({
                    "o": node, "level": lv, "budget": budget, "got": got, "used": used,
                    "opening": sum(float(x.opening_balance or 0) for x in fam),
                    "left": sum(float(x.opening_balance or 0) for x in fam) + got - used,
                    "pct": min(100, round(used / budget * 100)) if budget else 0,
                })
        item_rows[aid_] = out
        budget_by_acct[aid_] = sum(r["budget"] for r in out if r["level"]==0)
    # จัดกลุ่มตามหมวดเงิน (งบประมาณ -> รายได้แผ่นดิน -> นอกงบประมาณ) พร้อมยอดรวมรายกลุ่ม
    # ในกลุ่มเรียงตามที่เก็บเงิน (ธนาคาร/เงินสด/ส่วนราชการ) แล้วตามชื่อ
    dep_order = {"bank": 0, "cash": 1, "agency": 2}
    groups = []
    for fund in FUND_TYPES:
        rows = [a for a in accounts if (a.fund_type or _FUND_DEFAULT) == fund]
        if not rows:
            continue
        rows.sort(key=lambda a: (dep_order.get(a.deposit_type, 9), a.name or ""))
        groups.append({
            "fund": fund, "color": fund_color(fund), "accounts": rows,
            "budget": sum(budget_by_acct.get(a.id, 0.0) for a in rows),
            "opening": sum(opening_for(a, fy) for a in rows),
            "balance": sum(account_balance_year(a, fy) for a in rows),
        })
    return templates.TemplateResponse("finance_accounts.html", {
        "request": request, "accounts": accounts, "budget_by_acct": budget_by_acct,
        "groups": groups, "fiscal_year": fy, "years": _finance_years(db, fy),
        "item_rows": item_rows,
    })


@router.post("/finance/accounts")
def account_add(db: Session = Depends(get_db), name: str = Form(...),
                opening_balance: str = Form("0"), note: str = Form(""),
                deposit_type: str = Form("bank"), fund_type: str = Form(""), eb_slot: str = Form("")):
    if name.strip():
        nm = name.strip()
        dt = deposit_type if deposit_type in DEPOSIT_TYPES else "bank"
        # ช่องเดียวรวมชื่อ+ประเภทเงิน: ถ้าชื่อตรง 3 งบ ใช้เป็น fund_type เลย · ชื่ออื่น = นอกงบฯ (ปรับได้ภายหลัง)
        ft = resolve_fund_type(nm, fund_type)
        db.add(FinanceAccount(name=nm,
                              opening_balance=_to_float(opening_balance, 0.0),
                              deposit_type=dt, fund_type=ft, note=note.strip(),
                              eb_slot=_valid_slot(eb_slot)))
        db.commit()
    return RedirectResponse("/finance/accounts", status_code=303)


def _valid_slot(slot) -> str:
    """ช่อง e-Budget ที่ส่งมาจากฟอร์ม · ไม่มีในแบบ = ว่าง (ให้ระบบเดาจากชื่อ)"""
    from app.services.ebudget import slot_choices
    slot = slot.strip() if isinstance(slot, str) else ""
    return slot if slot in dict(slot_choices()) else ""


@router.get("/finance/ebudget/guess")
def ebudget_guess(name: str = "", fund_type: str = "", account_id: int = 0, db: Session = Depends(get_db)):
    """ช่องที่ระบบเดาจากชื่อ (ฟอร์มสร้างบัญชี/หมวดใช้เลือกให้ก่อน) · other = เดาไม่ได้"""
    from app.services.ebudget import _target, OTHER_SLOTS, slot_of
    ft = fund_type
    if account_id:
        acc = db.get(FinanceAccount, account_id)
        ft = acc.fund_type if acc else ft
    code = _target(name or "", ft or "")
    if code in OTHER_SLOTS and account_id and acc:           # หมวดชื่อไม่บอก -> ใช้ของบัญชี
        code = slot_of(acc, ft)[0]
    return {"slot": code, "other": code in OTHER_SLOTS}


@router.post("/finance/accounts/{aid}/eb-slot")
def account_eb_slot(aid: int, db: Session = Depends(get_db), eb_slot: str = Form(""), year: str = Form("")):
    a = db.get(FinanceAccount, aid)
    if a:
        a.eb_slot = _valid_slot(eb_slot)
        db.commit()
    return RedirectResponse(f"/finance/accounts?year={_to_int(year, current_fiscal_year())}", status_code=303)


@router.post("/finance/accounts/{aid}/fund-type")
def account_set_fund_type(aid: int, db: Session = Depends(get_db),
                          fund_type: str = Form(_FUND_DEFAULT), year: str = Form("")):
    a = db.get(FinanceAccount, aid)
    if a and fund_type in FUND_TYPES:
        a.fund_type = fund_type
        db.commit()
    fy = _to_int(year, current_fiscal_year())
    return RedirectResponse(f"/finance/accounts/{aid}?year={fy}", status_code=303)


@router.post("/finance/accounts/{aid}/deposit-type")
def account_set_deposit_type(aid: int, db: Session = Depends(get_db),
                             deposit_type: str = Form("bank"), year: str = Form("")):
    a = db.get(FinanceAccount, aid)
    if a and deposit_type in DEPOSIT_TYPES:
        a.deposit_type = deposit_type
        db.commit()
    fy = _to_int(year, current_fiscal_year())
    return RedirectResponse(f"/finance/accounts?year={fy}", status_code=303)


@router.post("/finance/accounts/{aid}/delete")
def account_delete(aid: int, db: Session = Depends(get_db)):
    a = db.get(FinanceAccount, aid)
    if a:
        certificate = db.query(WithholdingCertificate).join(FinanceTxn, WithholdingCertificate.txn_id==FinanceTxn.id).filter(FinanceTxn.account_id==aid).first()
        if certificate:
            return RedirectResponse(f'/finance/withholding/payment/{certificate.txn_id}?source_locked=1', status_code=303)
        memo_certificate = db.query(WithholdingCertificate).join(FinanceTxn, WithholdingCertificate.memo_id==FinanceTxn.disburse_id).filter(FinanceTxn.account_id==aid).first()
        if memo_certificate:
            return RedirectResponse(f'/finance/withholding/memo/{memo_certificate.memo_id}?source_locked=1', status_code=303)
        check = db.query(CheckPayment).join(FinanceTxn, CheckPayment.txn_id==FinanceTxn.id).filter(FinanceTxn.account_id==aid).first()
        if check:
            return RedirectResponse(f"/finance/checks?year={check.fiscal_year}&message={quote('บัญชีนี้มีรายการจ่ายเชื่อมทะเบียนเช็ค/โอนอยู่ กรุณาตรวจและยกเลิกการเชื่อมก่อนลบ')}", status_code=303)
        loan_txn = db.query(FinanceTxn).filter(FinanceTxn.account_id == aid, FinanceTxn.loan_id.isnot(None)).first()
        if loan_txn:
            return RedirectResponse(f"/finance/loans/{loan_txn.loan_id}/money?message={quote('บัญชีนี้มีรายการเชื่อมเงินยืมอยู่ กรุณาตรวจรายการก่อนลบบัญชี')}", status_code=303)
        from app.services.plan_funding import drop_items
        drop_items(db,[i.id for i in a.items])
        db.delete(a); db.commit()
    return RedirectResponse("/finance/accounts", status_code=303)


def _wht_sync(db):
    """ภาษีหัก ณ ที่จ่ายที่หักไว้ ให้ตรงกับบันทึกขอเบิกที่ลงจ่ายแล้ว (เรียกซ้ำได้)"""
    from app.services import wht_ledger
    if wht_ledger.sync(db):
        db.commit()


@router.get("/finance/accounts/{aid}", response_class=HTMLResponse)
def account_ledger(aid: int, request: Request, db: Session = Depends(get_db), year: int | None = None,
                   item: int = 0, subsidy_year: int = 0, subsidy_term: int = 0,
                   project: int = 0, kind: str = 'in'):
    a = db.get(FinanceAccount, aid)
    if not a:
        return RedirectResponse("/finance/accounts", status_code=303)
    _wht_sync(db)
    fy = year or current_fiscal_year()
    opening = opening_for(a, fy)
    txns = [t for t in a.txns if t.fiscal_year == fy]
    rows = []
    bal = opening
    for t in sorted(txns, key=txn_key):
        bal += (t.amount or 0) if t.kind == "in" else -(t.amount or 0)
        rows.append({"t": t, "balance": round(bal, 2)})
    # สรุปงบรายหมวด (เฉพาะปีงบที่เลือก) - เป็นต้นไม้ซ้อน 2 ชั้น หมวดแม่รวมยอดลูก
    items = (db.query(AccountItem).filter_by(account_id=a.id, fiscal_year=fy)
             .order_by(AccountItem.id).all())

    def _self(it):
        tin = sum(t.amount or 0 for t in txns if t.item_id == it.id and t.kind == "in")
        tout = sum(t.amount or 0 for t in txns if t.item_id == it.id and t.kind == "out")
        return tin, tout

    parents = [it for it in items if it.parent_id is None]
    children_by = {}
    for it in items:
        if it.parent_id is not None:
            children_by.setdefault(it.parent_id, []).append(it)
    item_rows = []          # เรียงตามการแสดง (หมวดแม่ตามด้วยลูก) + level
    for p in parents:
        p_in, p_out = _self(p)
        p_bud = p.budget or 0
        kids = children_by.get(p.id, [])
        krows = []
        for k in kids:
            k_in, k_out = _self(k)
            krows.append({"it": k, "level": 1, "tin": k_in, "tout": k_out,
                          "opening": k.opening_balance or 0, "budget": k.budget or 0, "remain": round((k.opening_balance or 0) + k_in - k_out, 2)})
        # หมวดแม่: รับ-จ่ายรวมลูก (เงินลงหมวดแม่ตรงๆ ก็นับ) แต่ "งบ" ไม่บวกซ้ำ
        # ถ้ามีลูก งบ = ผลรวมงบลูกเท่านั้น (งบที่เคยตั้งบนหมวดแม่จะถูกแทนด้วยผลรวมลูก)
        tin = p_in + sum(r["tin"] for r in krows)
        tout = p_out + sum(r["tout"] for r in krows)
        budget = sum(r["budget"] for r in krows) if krows else p_bud
        item_rows.append({"it": p, "level": 0, "tin": tin, "tout": tout, "budget": budget,
                          "opening": (p.opening_balance or 0)+sum(r["opening"] for r in krows),
                          "remain": round((p.opening_balance or 0)+sum(r["opening"] for r in krows) + tin - tout, 2), "has_kids": bool(krows)})
        item_rows.extend(krows)
    from app.services.finance_openings import token as opening_token
    from app.services.money_place import opening_by_place as _obp, account_place as _ap
    open_split, home_place = _obp(a, fy), _ap(a)
    # แผนที่ รายการเงิน -> เลขใบเสร็จที่ออกผูกกัน (ไว้แสดงในประวัติ)
    receipt_map = {rc.txn_id: (rc.receipt_no or "(ไม่มีเลข)")
                   for rc in db.query(Receipt).filter(Receipt.txn_id.isnot(None)).all()
                   if rc.txn_id}
    txn_project = _txn_projects(db, txns)
    from app.services.money_place import account_by_place, used_places, txn_place
    place_bal = account_by_place(a, fy)
    places_used = used_places(a, fy)
    txn_places = {t.id: txn_place(t) for t in txns}
    # รายการที่เคยลงในบัญชีนี้ (ใหม่สุดก่อน) ไว้เลือกในช่อง "รายการ"
    recent_notes = []
    for (n,) in (db.query(FinanceTxn.note).filter(FinanceTxn.account_id == a.id, FinanceTxn.note != "")
                 .order_by(FinanceTxn.id.desc()).limit(300)):
        if n and n not in recent_notes:
            recent_notes.append(n)
    # ยืมระหว่างหมวดที่เกี่ยวกับบัญชีนี้ (เปิดเป็นหน้าต่างซ้อนในหน้านี้)
    from app.models import FundBorrow, FundReturn
    from app.services import fund_borrow as _fb
    fb_rows = []
    for b in (db.query(FundBorrow).filter(FundBorrow.fiscal_year == fy)
              .filter((FundBorrow.from_account_id == a.id) | (FundBorrow.to_account_id == a.id))
              .order_by(FundBorrow.date.desc(), FundBorrow.id.desc())):
        fb_rows.append({"o": b, "src": _fb.fund_label(db, b.from_account_id, b.from_item_id),
                        "dst": _fb.fund_label(db, b.to_account_id, b.to_item_id),
                        "back": _fb.returned(b), "left": _fb.remaining(b)})
    fb_open = [r for r in fb_rows if r["left"] > 0.004]
    ret_ids = {t.fund_return_id for t in txns if t.fund_return_id}
    ret_borrow = ({r.id: r.borrow_id for r in db.query(FundReturn).filter(FundReturn.id.in_(ret_ids))}
                  if ret_ids else {})
    txn_fb = {t.id: (t.fund_borrow_id or ret_borrow.get(t.fund_return_id)) for t in txns
              if t.fund_borrow_id or t.fund_return_id}
    return templates.TemplateResponse("finance_ledger.html", {
        "fb_rows": fb_rows, "fb_open_n": len(fb_open), "fb_open_total": round(sum(r["left"] for r in fb_open), 2),
        "txn_fb": txn_fb, "fb_back": f"/finance/accounts/{a.id}", "fb_pre_acc": a.id,
        "fb_list_title": "รายการยืมที่เกี่ยวกับบัญชีนี้ ปีงบ " + str(fy),
        "accounts": _fin_accounts(db), "items_map": _items_tree_map(db, fy),
        "today_be": be_date_input(datetime.now()), "sug_memo": suggest_doc_no(db, "memo", fy),
        "recent_notes": recent_notes[:60],
        "place_bal": place_bal, "places_used": places_used, "txn_places": txn_places,
        "deposit_types": DEPOSIT_TYPES,
        "request": request, "account": a, "rows": rows, "balance": round(bal, 2),
        "txn_display_notes": txn_display_notes(txns, db),
        "txn_project": txn_project,
        "lunch_mirror": _lunch_mirror(db),
        "txn_saved": request.query_params.get("txn_saved"),
        "selected_item": item if any(i.id == item for i in items) else 0,
        "selected_project": project if any(p.id==project for p in _plan_projects(db,fy)) else 0,
        "selected_kind": 'out' if kind=='out' else 'in',
        "subsidy_year": subsidy_year if 2500 <= subsidy_year <= 2800 and subsidy_term in (1, 2) else 0,
        "subsidy_term": subsidy_term,
        "opening": opening, "fiscal_year": fy, "years": _finance_years(db, fy),
        "items": items, "item_rows": item_rows, "receipt_map": receipt_map,
        "opening_token": opening_token(db,a,fy),
        "open_split": open_split, "home_place": home_place,
        "opening_sum": round(sum(i.opening_balance or 0 for i in items),2),
        "opening_gap": round(opening-sum(i.opening_balance or 0 for i in items),2),
        "parents": parents, "fund_types": FUND_TYPES, "presets": PRESET_SETS,
        "item_budget_total": sum(r["budget"] for r in item_rows if r["level"] == 0),
        "item_remain_total": sum(r["remain"] for r in item_rows if r["level"] == 0),
        "special_key": special_form(a), "special_label": SPECIAL_LABEL,
        "projects": _plan_projects(db, fy),
        "eb_expense": EB_EXPENSE, "eb_income": EB_INCOME,
        "fund_c": fund_color(a.fund_type),
    })


@router.post("/finance/accounts/{aid}/item")
def account_item_add(aid: int, db: Session = Depends(get_db), name: str = Form(...),
                     budget: str = Form("0"), note: str = Form(""), fiscal_year: str = Form(""),
                     deposit_type: str = Form("bank"), parent_id: str = Form(""), eb_slot: str = Form("")):
    a = db.get(FinanceAccount, aid)
    fy = _to_int(fiscal_year, current_fiscal_year())
    if a and name.strip():
        dt = deposit_type if deposit_type in DEPOSIT_TYPES else "bank"
        # หมวดแม่ต้องอยู่บัญชี+ปีเดียวกัน และเป็นหมวดหลัก (ไม่ให้ซ้อนเกิน 2 ชั้น)
        pid = _to_int(parent_id, 0) or None
        if pid:
            par = db.get(AccountItem, pid)
            if not (par and par.account_id == a.id and par.fiscal_year == fy and par.parent_id is None):
                pid = None
        db.add(AccountItem(account_id=a.id, fiscal_year=fy, name=name.strip(), parent_id=pid,
                           budget=_to_float(budget, 0.0), deposit_type=dt, note=note.strip(),
                           eb_slot=_valid_slot(eb_slot)))
        db.commit()
    return RedirectResponse(f"/finance/accounts/{aid}?year={fy}", status_code=303)


@router.post("/finance/accounts/{aid}/preset")
def account_add_preset(aid: int, db: Session = Depends(get_db),
                       preset: str = Form(""), fiscal_year: str = Form("")):
    """สร้างชุดหมวดสำเร็จรูป (หมวดแม่ + ลูก) ในคลิกเดียว - ข้ามชื่อที่มีอยู่แล้ว"""
    a = db.get(FinanceAccount, aid)
    fy = _to_int(fiscal_year, current_fiscal_year())
    spec = PRESET_SETS.get(preset)
    if a and spec:
        existing = {it.name.strip() for it in a.items if it.fiscal_year == fy}
        parent = None
        if spec["parent"]:
            parent = next((it for it in a.items if it.fiscal_year == fy
                           and it.name.strip() == spec["parent"] and it.parent_id is None), None)
            if not parent:
                parent = AccountItem(account_id=a.id, fiscal_year=fy, name=spec["parent"])
                db.add(parent); db.flush()
        for cname in spec["children"]:
            if cname not in existing:
                db.add(AccountItem(account_id=a.id, fiscal_year=fy, name=cname,
                                   parent_id=parent.id if parent else None))
        db.commit()
    return RedirectResponse(f"/finance/accounts/{aid}?year={fy}", status_code=303)


@router.post("/finance/accounts/{aid}/copy-items")
def account_copy_items(aid: int, db: Session = Depends(get_db), year: str = Form("")):
    """คัดลอกรายชื่อหมวด + งบที่ตั้งไว้ จากปีงบก่อนหน้า มายังปีงบที่เลือก
    (ข้ามหมวดชื่อซ้ำที่มีอยู่แล้วในปีนี้)"""
    a = db.get(FinanceAccount, aid)
    fy = _to_int(year, current_fiscal_year())
    if a:
        existing = {it.name.strip() for it in a.items if it.fiscal_year == fy}
        prev = [it for it in a.items if it.fiscal_year == fy - 1]
        id_map = {}  # old item id -> new AccountItem (คงโครงหมวดแม่-ลูก)
        # หมวดแม่ก่อน แล้วค่อยลูก (จะได้ผูก parent_id ได้ถูก)
        for it in sorted(prev, key=lambda x: (x.parent_id is not None, x.id)):
            if it.name.strip() in existing:
                continue
            pid = id_map[it.parent_id].id if (it.parent_id and it.parent_id in id_map) else None
            new = AccountItem(account_id=a.id, fiscal_year=fy, name=it.name, parent_id=pid,
                              budget=it.budget, deposit_type=it.deposit_type, note=it.note)
            db.add(new); db.flush()
            id_map[it.id] = new
            existing.add(it.name.strip())
        db.commit()
    return RedirectResponse(f"/finance/accounts/{aid}?year={fy}", status_code=303)


@router.post("/finance/items/{iid}/update")
def account_item_update(iid: int, db: Session = Depends(get_db), budget: str = Form(None),
                        name: str = Form(None), deposit_type: str = Form(None),
                        note: str = Form(None), year: str = Form(""), eb_slot: str = Form(None)):
    """แก้ไขหมวดในตาราง (งบ/ชื่อ/เก็บที่/หมายเหตุ/ช่อง e-Budget) - บันทึกอินไลน์"""
    it = db.get(AccountItem, iid)
    if it:
        if budget is not None:
            it.budget = _to_float(budget, it.budget or 0.0)
        if name is not None and name.strip():
            it.name = name.strip()
        if deposit_type is not None and deposit_type in DEPOSIT_TYPES:
            it.deposit_type = deposit_type
        if note is not None:
            it.note = note.strip()
        if eb_slot is not None:
            it.eb_slot = _valid_slot(eb_slot)
        db.commit()
    aid = it.account_id if it else None
    fy = _to_int(year, it.fiscal_year if it else current_fiscal_year())
    return RedirectResponse(f"/finance/accounts/{aid}?year={fy}" if aid else "/finance/accounts",
                            status_code=303)


@router.post("/finance/items/{iid}/delete")
def account_item_delete(iid: int, db: Session = Depends(get_db)):
    it = db.get(AccountItem, iid)
    aid = it.account_id if it else None
    fy = it.fiscal_year if it else current_fiscal_year()
    if it:
        from app.services.plan_funding import drop_items
        drop_items(db,[it.id]+[i.id for i in db.query(AccountItem).filter_by(parent_id=it.id)])
        # ปลดการผูกหมวดออกจากรายการที่อ้างถึง (ไม่ลบรายการเงิน)
        for t in db.query(FinanceTxn).filter_by(item_id=it.id).all():
            t.item_id = None
        db.delete(it); db.commit()
    return RedirectResponse(f"/finance/accounts/{aid}?year={fy}" if aid else "/finance/accounts", status_code=303)


@router.post("/finance/accounts/{aid}/txn")
def account_txn_add(aid: int, db: Session = Depends(get_db), kind: str = Form("in"),
                    amount: str = Form("0"), date: str = Form(""), category: str = Form(""),
                    ref: str = Form(""), note: str = Form(""), fiscal_year: str = Form(""),
                    remark: str = Form(""), place: str = Form(""),
                    item_id: str = Form(""), receipt_no: str = Form(""), party: str = Form(""),
                    due_date: str = Form(""), refund_date: str = Form(""),
                    project_id: str = Form(""), eb_code: str = Form(""), no_count: str = Form(""),
                    ref_mode: str = Form(""), ref_yfmt: str = Form("2"),
                    subsidy_year: int = Form(0), subsidy_term: int = Form(0)):
    a = db.get(FinanceAccount, aid)
    fy = _to_int(fiscal_year, current_fiscal_year())
    if a:
        k = "out" if kind == "out" else "in"
        amt = _to_float(amount, 0.0)
        dt = parse_be_date(date) or datetime.now()
        # วันที่ต้องอยู่ในปีงบที่ลง ไม่งั้นยอดคงเหลือของทั้งสองปีเพี้ยน (เจอจริงหลายโรงเรียน: ลงย้อนหลังในหน้าปีงบใหม่)
        real_fy = dt.year + 543 + (1 if dt.month >= 10 else 0)
        if real_fy != fy:
            why = (f"วันที่ {dt.day}/{dt.month}/{dt.year + 543} อยู่ในปีงบ {real_fy} แต่กำลังลงในทะเบียนปีงบ {fy} "
                   f"เลือกปีงบ {real_fy} ที่ช่องด้านบนก่อนบันทึก หรือแก้วันที่ให้ถูก" if date.strip()
                   else f"กรุณากรอกวันที่ (ถ้าไม่กรอก ระบบใช้วันนี้ ซึ่งอยู่ในปีงบ {real_fy} ไม่ใช่ปีงบ {fy})")
            return RedirectResponse(f"/finance/accounts/{aid}?year={fy}&txn_err=" + quote(why) + "#txn-entry",
                                    status_code=303)
        note = note.strip()
        if not note:      # ไม่กรอกรายการ: ประกอบจากประเภท หมวด และผู้รับ/ผู้จ่าย ไม่ให้ช่องรายการในทะเบียนว่าง
            it = db.get(AccountItem, _to_int(item_id, 0)) if _to_int(item_id, 0) else None
            note = " ".join(x for x in [("รับเงิน" if kind != "out" else "จ่ายเงิน"),
                                        (it.name if it else ""), party.strip()] if x)
        if ref_mode in docno.PREFIXES:
            # ออกเลขตอนบันทึกจริง (ไม่ใช้เลขที่โชว์ในฟอร์ม) กันเลขซ้ำถ้ามีคนบันทึกก่อนหน้า
            ref = docno.next_ref(db, ref_mode, fy, "4" if ref_yfmt == "4" else "2")
        t = FinanceTxn(
            account_id=a.id, fiscal_year=fy, item_id=_to_int(item_id, 0) or None,
            project_id=_to_int(project_id, 0) or None,
            eb_code="" if no_count else (eb_code or "").strip(),
            no_count=bool(no_count),
            kind=k, amount=amt, date=dt,
            category=category.strip(), ref=ref.strip(), note=note, remark=remark.strip()[:300],
            place=place if place in DEPOSIT_TYPES else "",
            due_date=parse_be_date(due_date) if due_date else None,
            refund_date=parse_be_date(refund_date) if refund_date else None,
        )
        db.add(t); db.flush()
        # ถ้ากรอกเลขใบเสร็จ/ผู้รับเงิน -> สร้างรายการในทะเบียนใบเสร็จให้อัตโนมัติ (ผูกกัน)
        if receipt_no.strip() or party.strip():
            db.add(Receipt(
                fiscal_year=fy, receipt_no=receipt_no.strip(), date=dt,
                kind=("จ่าย" if k == "out" else "รับ"), party=party.strip(),
                amount=amt, account_id=a.id, txn_id=t.id, note=note.strip(),
            ))
        db.commit()
    back = f"&subsidy_year={subsidy_year}&subsidy_term={subsidy_term}" if 2500 <= subsidy_year <= 2800 and subsidy_term in (1, 2) else ""
    if a and k == "out":
        back += _place_short_warn(db, a, fy, t)
        back += _pending_memo_warn(db, fy, t)
    return RedirectResponse(f"/finance/accounts/{aid}?year={fy}{back}" + ("#txn-entry" if back else ""), status_code=303)


def _pending_memo_warn(db, fy, txn) -> str:
    """จ่ายตรงในทะเบียน แต่มีบันทึกขอเบิกยอดเท่ากันที่ยังไม่ลงจ่าย -> เตือนให้เชื่อม ไม่งั้นกดบันทึกจ่ายในบันทึกจะตัดเงินซ้ำ"""
    if txn.no_count or not txn.amount:
        return ""
    paid = {d for (d,) in db.query(FinanceTxn.disburse_id).filter(FinanceTxn.disburse_id.isnot(None))}
    for memo in (db.query(DisburseMemo).filter(DisburseMemo.fiscal_year == fy, DisburseMemo.status != "จ่ายแล้ว")
                 .order_by(DisburseMemo.id.desc())):
        if memo.id not in paid and round(float(memo.amount or 0) - float(txn.amount), 2) == 0:
            return f"&memo_match={memo.id}"
    return ""


def _place_short_warn(db, account, fy, txn) -> str:
    """จ่ายแล้วที่เก็บนั้นติดลบ (เช่น จ่ายเงินสดเกินเงินสดที่มี) -> พารามิเตอร์เตือนให้ถอนเงินก่อน"""
    from app.services.money_place import account_by_place, txn_place
    db.refresh(account)
    p = txn_place(txn)
    bal = account_by_place(account, fy)[p]
    return f"&short={p}&short_amt={-bal:.2f}" if bal < -0.005 else ""


@router.post("/finance/txn/{tid}/remark")
def txn_remark(tid: int, db: Session = Depends(get_db), remark: str = Form("")):
    """แก้หมายเหตุ (ช่องท้ายทะเบียนคุม) ได้ทุกรายการ ไม่กระทบยอดเงิน ยืมระหว่างหมวดแก้ทั้งคู่"""
    t = db.get(FinanceTxn, tid)
    if not t:
        return RedirectResponse("/finance/accounts", status_code=303)
    val = remark.strip()[:300]
    rows = [t]
    if t.fund_borrow_id:
        rows = db.query(FinanceTxn).filter_by(fund_borrow_id=t.fund_borrow_id, fund_return_id=t.fund_return_id).all()
    for x in rows:
        x.remark = val
    if t.fund_borrow_id:          # ให้ข้อมูลในรายการยืมตรงกับทะเบียน
        from app.models import FundBorrow, FundReturn
        src = db.get(FundReturn, t.fund_return_id) if t.fund_return_id else db.get(FundBorrow, t.fund_borrow_id)
        if src:
            src.note = val
    db.commit()
    return RedirectResponse(f"/finance/accounts/{t.account_id}?year={t.fiscal_year}#t{t.id}", status_code=303)


@router.post("/finance/accounts/{aid}/move")
def account_move_money(aid: int, db: Session = Depends(get_db), fiscal_year: str = Form(""),
                       src: str = Form(""), dst: str = Form(""), amount: str = Form("0"),
                       date: str = Form(""), item_id: str = Form(""), ref: str = Form(""), note: str = Form(""),
                       remark: str = Form("")):
    """ถอน/ฝากเงินระหว่างที่เก็บในบัญชีเดียวกัน เช่น ถอนจากธนาคารมาเป็นเงินสด
    = รายการจ่ายจากที่หนึ่ง + รับเข้าอีกที่ ไม่นับเป็นรายรับ-รายจ่าย (ยอดรวมบัญชีเท่าเดิม)"""
    a = db.get(FinanceAccount, aid)
    fy = _to_int(fiscal_year, current_fiscal_year())
    amt = round(_to_float(amount, 0.0), 2)
    if not a or src not in DEPOSIT_TYPES or dst not in DEPOSIT_TYPES or src == dst or amt <= 0:
        return RedirectResponse(f"/finance/accounts/{aid}?year={fy}&txn_err=" + quote("เลือกที่ต้นทางและปลายทางให้ต่างกัน และใส่จำนวนเงิน") + "#move", status_code=303)
    dt = parse_be_date(date) or datetime.now()
    if dt.year + 543 + (1 if dt.month >= 10 else 0) != fy:
        return RedirectResponse(f"/finance/accounts/{aid}?year={fy}&txn_err=" + quote(f"วันที่ไม่อยู่ในปีงบ {fy}") + "#move", status_code=303)
    names = {"cash": "เงินสด", "bank": "ธนาคาร", "agency": "ส่วนราชการผู้เบิก"}
    if src == "bank" and dst == "cash":
        what = "ถอนเงินจากธนาคารมาเป็นเงินสด"
    elif src == "cash" and dst == "bank":
        what = "นำเงินสดฝากธนาคาร"
    else:
        what = f"ย้ายเงินจาก{names[src]}ไป{names[dst]}"
    desc = (note.strip() or what)[:200]
    iid = _to_int(item_id, 0) or None
    for kind, place in (("out", src), ("in", dst)):
        db.add(FinanceTxn(account_id=a.id, fiscal_year=fy, item_id=iid, kind=kind, amount=amt, date=dt,
                          ref=ref.strip(), note=desc, place=place, no_count=True, remark=remark.strip()[:300]))
    db.commit()
    return RedirectResponse(f"/finance/accounts/{aid}?year={fy}&moved_place=1#move", status_code=303)


@router.get("/finance/projects/quick-form")
def project_quick_form(db: Session = Depends(get_db), year: str = ""):
    """ข้อมูลสำหรับ pop-up เพิ่มโครงการ: ฝ่าย และปีแผน"""
    from app.models import Department
    school = get_school(db)
    cur = current_plan_year(school)
    py = _to_int(year, 0)
    if not 2500 <= py <= 2800:
        py = cur
    return JSONResponse({
        "plan_year": py, "current": cur, "year_label": plan_year_label(school),
        "years": _plan_year_list(db, cur),
        "departments": [d.name for d in db.query(Department).order_by(Department.name)],
    })


@router.post("/finance/projects/quick")
async def project_quick_add(request: Request, db: Session = Depends(get_db)):
    """เพิ่มโครงการจาก pop-up ในฟอร์มบันทึกรายการ/ขอเบิกจ่าย (ไม่ต้องออกจากหน้า)
    ชื่อซ้ำในปีแผนเดียวกัน = แจ้งและใช้โครงการเดิม"""
    f = await request.form()
    name = " ".join(str(f.get("name") or "").split())
    if not name:
        raise HTTPException(400, "กรุณาพิมพ์ชื่อโครงการ")
    if len(name) > 300:
        raise HTTPException(400, "ชื่อโครงการยาวเกินไป")
    py = _to_int(f.get("plan_year"), 0)
    if not 2500 <= py <= 2800:
        py = current_plan_year(get_school(db))
    responsible = " ".join(str(f.get("responsible") or "").split())[:200]
    budget = max(0.0, _to_float(f.get("budget"), 0.0))
    pj = db.query(Project).filter(Project.plan_year == py, Project.name == name).first()
    if pj is not None:
        return JSONResponse({"id": pj.id, "label": f"{pj.name} · ปีแผน {pj.plan_year}", "created": False,
                             "link": f"/projects/{pj.id}",
                             "message": f"มีโครงการชื่อนี้ในปี {py} อยู่แล้ว ระบบเลือกโครงการเดิมให้"})
    pj = Project(name=name, budget=budget, responsible=responsible, plan_year=py, active=True)
    db.add(pj)
    db.commit()
    return JSONResponse({"id": pj.id, "label": f"{pj.name} · ปีแผน {pj.plan_year}", "created": True,
                         "link": f"/projects/{pj.id}"})


@router.get("/finance/docno/next")
def docno_next(db: Session = Depends(get_db), prefix: str = "", year: str = "", yfmt: str = "2"):
    """เลข บจ./บค. ถัดไปของปีงบ (โชว์ในฟอร์มก่อนกดบันทึก)"""
    if prefix not in docno.PREFIXES:
        raise HTTPException(400, "ไม่มีชนิดเลขนี้")
    fy = _to_int(year, current_fiscal_year())
    return JSONResponse({"ref": docno.next_ref(db, prefix, fy, "4" if yfmt == "4" else "2")})


def _txn_edit_context(request,db,t,form=None,error=''):
    from app.services import finance_txn_edit as editor
    values={key: (be_date_input(getattr(t,key)) if key in ('date','due_date','refund_date') else getattr(t,key) or '') for key in editor.FIELDS}
    if form is not None: values.update({key:str(form.get(key,'')) for key in editor.FIELDS})
    return {"request":request,"t":t,"values":values,"error":error,
        "version":str(form.get('version','')) if form is not None else editor.token(db,t),
        "recons":db.query(BankRecon).filter(BankRecon.account_id==t.account_id,BankRecon.fiscal_year==t.fiscal_year).count(),
        "locked":editor.source(db,t),"back":f"/finance/accounts/{t.account_id}?year={t.fiscal_year}#t{t.id}",
        "receipts":db.query(Receipt).filter_by(txn_id=t.id).all(),
        "items":db.query(AccountItem).filter_by(account_id=t.account_id,fiscal_year=t.fiscal_year).all(),
        "deposit_types":DEPOSIT_TYPES,"eb_income":EB_INCOME,"eb_expense":EB_EXPENSE}


def _fb_locked(t):
    """รายการย้ายเงินของการยืมระหว่างหมวด แก้/ลบที่หน้ายืมระหว่างหมวดเท่านั้น (ไม่งั้นสองฝั่งไม่ตรงกัน)"""
    return RedirectResponse(f"/finance/fund-borrow?year={t.fiscal_year}&err="
                            + quote("รายการนี้มาจากการยืมเงินระหว่างหมวด แก้หรือลบที่หน้านี้") + f"#fb-{t.fund_borrow_id}", status_code=303)


@router.get("/finance/txn/{tid}/edit",response_class=HTMLResponse)
def account_txn_edit(tid:int,request:Request,db:Session=Depends(get_db)):
    t=db.get(FinanceTxn,tid)
    if not t: raise HTTPException(404,"ไม่พบรายการ")
    if t.fund_borrow_id: return _fb_locked(t)
    return templates.TemplateResponse("finance_txn_edit.html",_txn_edit_context(request,db,t))


@router.post("/finance/txn/{tid}/edit")
async def account_txn_update(tid:int,request:Request,db:Session=Depends(get_db)):
    from app.services import finance_txn_edit as editor
    t=db.get(FinanceTxn,tid)
    if not t: raise HTTPException(404,"ไม่พบรายการ")
    if t.fund_borrow_id: return _fb_locked(t)
    form=await request.form()
    try:
        editor.save(db,t,form)
        db.commit()
    except ValueError as error:
        db.rollback()
        return templates.TemplateResponse("finance_txn_edit.html",_txn_edit_context(request,db,t,form,str(error)),status_code=409)
    return RedirectResponse(f"/finance/accounts/{t.account_id}?year={t.fiscal_year}&txn_saved=1#t{t.id}",status_code=303)


@router.post("/finance/txn/{tid}/no-count")
def account_txn_no_count(tid: int, db: Session = Depends(get_db), value: str = Form("")):
    """สลับ "ไม่นับเป็นรายรับ/รายจ่าย" ของรายการที่บันทึกไปแล้ว (โอนเงินภายในโรงเรียน)"""
    t = db.get(FinanceTxn, tid)
    if t is None:
        raise HTTPException(404, "ไม่พบรายการ")
    t.no_count = value == "1"
    if t.no_count:
        t.eb_code = ""
    db.commit()
    return RedirectResponse(f"/finance/accounts/{t.account_id}?year={t.fiscal_year}#txn-history", status_code=303)


@router.post("/finance/txn/{tid}/delete")
def account_txn_delete(tid: int, db: Session = Depends(get_db),
                       return_to: str = "", year: int | None = None, account: int | None = None):
    t = db.get(FinanceTxn, tid)
    aid = t.account_id if t else None
    fy = t.fiscal_year if t else None
    from app.services.lunch_finance import mirror_map
    certificate = (db.query(WithholdingCertificate).filter_by(txn_id=t.id).first()
                   or (db.query(WithholdingCertificate).filter_by(memo_id=t.disburse_id).first() if t.disburse_id else None)) if t else None
    if certificate:
        certificate_path = f'memo/{certificate.memo_id}' if certificate.memo_id else f'payment/{t.id}'
        return RedirectResponse(f'/finance/withholding/{certificate_path}?source_locked=1', status_code=303)
    if t and db.query(CheckPayment).filter_by(txn_id=t.id).first():
        return RedirectResponse(f"/finance/checks?year={fy}&message={quote('รายการนี้เชื่อมทะเบียนเช็ค/โอนอยู่ กรุณายกเลิกการเชื่อมก่อนลบรายการเงินจริง')}", status_code=303)
    if t and t.fund_borrow_id:
        return _fb_locked(t)
    if t and t.loan_id:
        return RedirectResponse(f"/finance/loans/{t.loan_id}/money?message={quote('รายการนี้เชื่อมเงินยืมอยู่ กรุณายกเลิกการเชื่อมก่อนลบรายการเงินจริง')}", status_code=303)
    if t and t.disburse_id and db.query(FinanceTxn).filter(FinanceTxn.disburse_id == t.disburse_id,
                                                           FinanceTxn.id != t.id).first():
        # บันทึกที่แยกหลายบัญชี ลบส่วนเดียวแล้วยอดจะไม่ครบ ให้ไปจัดการที่บันทึกขอเบิก
        return RedirectResponse(f"/finance/disburse/{t.disburse_id}?payment_message="
                                + quote("รายการนี้เป็นส่วนหนึ่งของบันทึกที่แยกจ่ายหลายบัญชี แก้หรือลบที่บันทึกขอเบิกนี้"),
                                status_code=303)
    if t and t.id in mirror_map(db):
        t = None          # รายการที่หน้าอาหารกลางวันคัดลอกมา แก้/ลบที่หน้าอาหารกลางวันเท่านั้น (ไม่งั้นสองฝั่งไม่ตรงกัน)
    if t:
        # ลบใบเสร็จที่ออกพร้อมรายการนี้ด้วย (กันยอดค้างในทะเบียนใบเสร็จ)
        from app.services.receipt_money import release_for_deleted_txn
        release_for_deleted_txn(db,t)
        mid = t.disburse_id
        db.delete(t)
        db.flush()
        if mid and not db.query(FinanceTxn).filter_by(disburse_id=mid).first():
            memo = db.get(DisburseMemo, mid)
            if memo:
                memo.status = "อนุมัติ"
        db.commit()
    url = f"/finance/accounts/{aid}?year={fy}" if aid else "/finance/accounts"
    if return_to == "cashbook":
        url = f"/finance/cashbook?year={year or fy or current_fiscal_year()}"
        if account:
            url += f"&account={account}"
    return RedirectResponse(url, status_code=303)


# ---------------- บันทึกขออนุมัติเบิกจ่าย ----------------
def _items_map(db, fy) -> dict:
    """แผนที่ {account_id: [{id, name}]} ของหมวด/รายการย่อยในปีงบนั้น (ใช้ทำ dropdown หมวดตามบัญชี)"""
    out: dict = {}
    for it in (db.query(AccountItem).filter_by(fiscal_year=fy)
               .order_by(AccountItem.name).all()):
        out.setdefault(it.account_id, []).append({"id": it.id, "name": it.name})
    return out


def _items_tree_map(db, fy) -> dict:
    """เหมือน _items_map แต่เรียงหมวดแม่ตามด้วยหมวดย่อย (ชื่อหมวดย่อยมี └ นำหน้า)"""
    rows = db.query(AccountItem).filter_by(fiscal_year=fy).order_by(AccountItem.name).all()
    kids: dict = {}
    for it in rows:
        kids.setdefault(it.parent_id, []).append(it)
    ids = {it.id for it in rows}
    out: dict = {}

    def walk(it, level):
        out.setdefault(it.account_id, []).append({"id": it.id, "name": ("  " * (level - 1) + "└ " if level else "") + it.name})
        for k in kids.get(it.id, []):
            walk(k, level + 1)
    for it in rows:
        if not it.parent_id or it.parent_id not in ids:
            walk(it, 0)
    return out


def _loan_item(db, form, account_id, fy):
    """หมวดที่เลือกในฟอร์มเงินยืม ต้องอยู่ในบัญชีและปีงบเดียวกัน ไม่ตรง = ไม่ระบุ"""
    it = db.get(AccountItem, _to_int(form.get("item_id"), 0))
    return it.id if it and account_id and (it.account_id, it.fiscal_year) == (account_id, fy) else None


@router.get("/finance/project-sources/{pid}")
def project_sources_json(pid: int, fy: int = 0, db: Session = Depends(get_db)):
    """หมวดที่โครงการนี้ใช้ ในปีงบ fy (ให้ฟอร์มเบิกจ่ายเติมบัญชี+หมวดให้เอง)"""
    from app.services.project_money import project_sources
    fy = fy if 2500 <= fy <= 2800 else current_fiscal_year()
    return JSONResponse({"sources": project_sources(db, pid, fy)})


def _lunch_mirror(db) -> dict:
    """{txn_id: program_id} รายการที่หน้าอาหารกลางวันคัดลอกมา ให้ขึ้นว่า "แก้ที่หน้าอาหารกลางวัน" แทนปุ่มลบ"""
    from app.services.lunch_finance import mirror_map
    return mirror_map(db)


def _txn_projects(db, txns) -> dict:
    """{txn_id: Project} ของรายการจ่าย · ผูกตรง หรือผ่านบันทึกเบิกจ่าย หรือผ่านเรื่องจัดซื้อของบันทึกนั้น

    ไม่ได้เก็บโครงการซ้ำลงในรายการเงิน เพราะจะมีสองที่ต้องคอยให้ตรงกัน
    แก้โครงการในบันทึกเบิกจ่ายแล้วรายการเงินจะชี้โครงการเก่าค้างอยู่
    """
    from app.models import Project
    memo_ids = {t.disburse_id for t in txns if t.disburse_id}
    memos = {m.id: m for m in db.query(DisburseMemo).filter(DisburseMemo.id.in_(memo_ids))} if memo_ids else {}
    proc_ids = {m.procurement_id for m in memos.values() if m.procurement_id and not m.project_id}
    procs = {p.id: p for p in db.query(Procurement).filter(Procurement.id.in_(proc_ids))} if proc_ids else {}
    pid_of = {}
    for t in txns:
        pid = t.project_id
        m = memos.get(t.disburse_id) if t.disburse_id else None
        if not pid and m is not None:
            pid = m.project_id or (procs[m.procurement_id].project_id
                                   if m.procurement_id in procs else None)
        if pid:
            pid_of[t.id] = pid
    projects = {p.id: p for p in db.query(Project).filter(Project.id.in_(set(pid_of.values())))}         if pid_of else {}
    return {tid: projects[pid] for tid, pid in pid_of.items() if pid in projects}


def _name_suggest(db) -> dict:
    """รายชื่อแนะนำในช่อง "จ่ายให้" และ "ชื่อผู้รับเงิน" (พิมพ์ชื่อใหม่เองได้)
    payee = ผู้ขาย/ผู้รับจ้างในระบบ + ชื่อที่เคยจ่าย · receiver = เจ้าของร้าน + บุคลากร + ชื่อที่เคยรับเงิน"""
    from collections import Counter
    from app.models import Vendor

    def uniq(names):
        out, seen = [], set()
        for n in names:
            n = (n or "").strip()
            if n and n not in seen:
                seen.add(n); out.append(n)
        return out
    memos = db.query(DisburseMemo.payee, DisburseMemo.receiver_name).all()
    used_payee = [n for n, _ in Counter((p or "").strip() for p, _ in memos).most_common()]
    used_recv = [n for n, _ in Counter((r or "").strip() for _, r in memos).most_common()]
    vendors = db.query(Vendor).order_by(Vendor.name).all()
    return {
        "payee": uniq(used_payee + [v.name for v in vendors]),
        "receiver": uniq(used_recv + [v.owner_name for v in vendors] + [p.name for p in _fin_persons(db)]),
    }


def _appr_map(db, kind):
    try:
        from app.services import approval
        return approval.latest_status_map(db, kind)
    except Exception:  # noqa: BLE001
        return {}


def proc_claims_open(cs):
    return bool(cs)


@router.get("/finance/disburse", response_class=HTMLResponse)
def disburse_page(request: Request, db: Session = Depends(get_db), proc: int | None = None, year: str | None = None,
                  project: int | None = None, travel: int | None = None, activity: int | None = None, lunch_inst: int | None = None, lunch_round: int | None = None, more: str = "",
                  br: int | None = None, br_m: str = ""):
    from app.services import travel_claim
    lunch_source=None
    if lunch_inst or lunch_round:
        if proc or project or travel:raise HTTPException(400,'เลือกเรื่องต้นทางอย่างใดอย่างหนึ่ง')
        lunch_source=lunch_claim.source(db,lunch_inst,lunch_round)
        old=lunch_claim.existing(db,lunch_source)
        if old:return RedirectResponse(f'/finance/disburse/{old.id}',303)
    if travel and (proc or project):
        raise HTTPException(400, 'เลือกคำขอไปราชการหรือเรื่องต้นทางอย่างใดอย่างหนึ่ง')
    travel_source = travel_claim.source(db, travel) if travel else None
    if travel_source:
        existing = travel_claim.existing(db, travel_source.id)
        if existing:
            return RedirectResponse(f'/finance/disburse/{existing.id}', status_code=303)
    source = db.get(Procurement, proc) if proc else None
    all_years = year == 'all'
    if year is not None and not all_years:
        if not year.isdigit() or not 2500 <= int(year) <= 2800:
            raise HTTPException(400, 'ปีงบประมาณไม่ถูกต้อง')
        year = int(year)
    else:
        year = None
    fy = year or (current_fiscal_year(lunch_source['date']) if lunch_source and lunch_source['date'] else None) or (source.fiscal_year if source else None) or (current_fiscal_year(travel_source.start_date) if travel_source and travel_source.start_date else None) or current_fiscal_year()
    if not 2500 <= fy <= 2800:
        raise HTTPException(400, 'ปีงบประมาณไม่ถูกต้อง')
    query = db.query(DisburseMemo)
    if request.query_params.get('attention') == '1':
        fy = _to_int(request.query_params.get('year'), fy)
        query = query.filter(DisburseMemo.fiscal_year == fy, DisburseMemo.status.in_(['ร่าง', 'อนุมัติ']))
    elif not all_years:
        query = query.filter(DisburseMemo.fiscal_year == fy)
    rows = query.order_by(DisburseMemo.id.desc()).all()
    # prefill จากเรื่องจัดซื้อ/จัดจ้าง (ถ้าระบุ ?proc=<id>)
    from app.services import procurement_claims
    if source and source.fiscal_year!=fy:raise HTTPException(400,'เรื่องจัดซื้อไม่ตรงกับปีงบที่เลือก')
    claim_state=procurement_claims.state(db,source) if source and not lunch_source else None
    # เรื่องนี้มีบันทึกขอเบิกแล้ว: เปิดบันทึกเดิมเสมอ จะออกฉบับใหม่ต้องกด "เบิกงวดถัดไป" จากบันทึกเดิม (more=1)
    if claim_state and claim_state['resume'] and (more != '1' or (claim_state['valid'] and claim_state['total']>0 and claim_state['remaining']<=0)):
        return RedirectResponse(f"/finance/disburse/{claim_state['resume'].id}?existing_claim=1",303)
    prefill = None
    if lunch_source:
        src=lunch_source;rnd=src['rnd'];v=rnd.vendor
        prefill=dict(subject=src['title'],payee=v.name if v else '',amount=src['amount'],wht=src['wht'],fine=src['fine'],
            budget_source='เงินอาหารกลางวัน',procurement_id=rnd.procurement_id,project_id=db.get(Procurement,rnd.procurement_id).project_id if rnd.procurement_id and db.get(Procurement,rnd.procurement_id) else None,
            proc_kind='จัดจ้าง',memo_no='',date=src['date'],account_id=src['program'].finance_account_id,
            item_id=__import__('app.services.lunch_finance',fromlist=['x']).item_for(db,src['program'],src['program'].finance_account_id,fy))
    elif proc:
        p = source
        if p and p.fiscal_year != fy:
            raise HTTPException(400, 'เรื่องจัดซื้อไม่ตรงกับปีงบที่เลือก')
        if p:
            prefill = {
                "subject": p.subject or "",
                "payee": p.vendor.name if p.vendor else "",
                "amount": max(claim_state["remaining"],0) if claim_state else (p.total_amount or 0),
                "budget_source": p.budget_source or "",
                "procurement_id": p.id,
                "project_id": p.project_id,
                "proc_kind": "จัดจ้าง" if (p.proc_type or "") == "จ้าง" else "จัดซื้อ",
                # เลขบันทึก+วันที่ ดึงจากบันทึกขอเบิกจ่าย/รายงานขอซื้อของเรื่องนั้น
                "memo_no": "" if claim_state and claim_state["rows"] else (p.inspect_memo_no or ""),
                "date": p.inspect_date or p.request_date,
                "item_id": None,
            }
            _amt = float(prefill["amount"] or 0)
            _goods = round(_amt / 1.07, 2) if p.vat_mode == "include" else _amt
            prefill["vat"] = round(_amt - _goods, 2)
            prefill["wht"] = round(_goods * float(p.wht_rate or 0) / 100, 2)
    elif travel:
        # ปุ่ม "ทำเรื่องเบิกค่าเดินทาง" ในใบขอไปราชการที่อนุมัติแล้ว: เติมชื่อครู เรื่อง ยอดเงินให้ เหลือเลือกโครงการ
        from app.models import TravelRequest
        tr = travel_source
        if tr:
            place = f" ณ {tr.place}" if tr.place else ""
            prefill = {"subject": f"ค่าใช้จ่ายในการเดินทางไปราชการ {tr.subject or ''}{place}".strip(),
                       "payee": tr.person.name if tr.person else "", "amount": float(tr.budget or 0),
                       "budget_source": "", "procurement_id": None, "project_id": None,
                       "proc_kind": "ค่าใช้จ่ายอื่น", "memo_no": "", "date": None, "item_id": None,
                       "travel_request_id": tr.id}
            if br and br_m == "เบิกจ่ายตรง":
                from app.routers.budget_request import br_source
                src = br_source(db, br, br_m)
                if src:
                    req, _m, pre = src
                    prefill.update(amount=pre["total"], project_id=req.project_id, activity_id=req.activity_id,
                                   from_br=req.id, from_br_no=req.request_no)
    elif br and br_m == "เบิกจ่ายตรง":
        from app.routers.budget_request import br_source
        src = br_source(db, br, br_m)
        if src:
            req, _m, pre = src
            prefill = {"subject": pre["subject"], "payee": req.owner or "", "amount": pre["total"], "budget_source": "",
                       "procurement_id": None, "project_id": req.project_id, "proc_kind": "ค่าใช้จ่ายอื่น", "memo_no": "",
                       "date": None, "item_id": None, "activity_id": req.activity_id,
                       "from_br": req.id, "from_br_no": req.request_no}
    elif project and db.get(Project, project):
        # มาจากปุ่ม "เบิกค่าใช้จ่ายอื่น" หน้าโครงการ: ค่าเดินทาง ค่าตอบแทน ฯลฯ ที่ไม่ผ่านจัดซื้อ
        prefill = {"subject": "", "payee": "", "amount": 0, "budget_source": "", "procurement_id": None,
                   "project_id": project, "proc_kind": "ค่าใช้จ่ายอื่น", "memo_no": "", "date": None, "item_id": None,
                   "activity_id": valid_activity(db, activity, project)}
    return templates.TemplateResponse("disburse_form.html", {
        "request": request, "rows": rows, "fiscal_year": fy, "all_years": all_years,
        "years": _finance_years(db, fy),
        "sug_memo": suggest_doc_no(db, "memo", fy),
        "accounts": db.query(FinanceAccount).order_by(FinanceAccount.name).all(),
        "items_map": _items_map(db, fy),
        "procs": db.query(Procurement).filter(Procurement.fiscal_year == fy, Procurement.paid_before_system.isnot(True))
                 .order_by(Procurement.id.desc()).all(),
        "projects": _plan_projects(db, fy),
        "pj_acts": activity_maps(db),
        "prefill": prefill, "proc_claims": claim_state, "travel_source": travel_source, "lunch_source": lunch_source,
        "names": _name_suggest(db), "eb_expense": EB_EXPENSE,
        "appr": _appr_map(db, "disburse"),
        "open_form": bool(prefill or lunch_source or travel_source or proc_claims_open(claim_state)),
    })


@router.get("/finance/disburse-check-no")
def disburse_check_no(db: Session = Depends(get_db), no: str = "", fy: str = "", date: str = "", mid: str = ""):
    """เช็กเลขบันทึกซ้ำระหว่างกรอก (ฟอร์มเตือนก่อนกดบันทึก ไม่ต้องเด้งไปหน้า 409)"""
    from app.services.doc_number import used_by_other, doc_year
    no = no.strip()
    year = _to_int(fy, current_fiscal_year())
    ref = _to_int(mid, 0) or None
    if not no:
        return JSONResponse({"ok": True})
    dup = payments.duplicate_number(db, no, year, exclude=ref)
    if dup:
        return JSONResponse({"ok": False, "no": no, "subject": (dup.subject or '').strip() or 'ไม่ระบุเรื่อง',
                             "href": f"/finance/disburse/{dup.id}", "next": suggest_doc_no(db, "memo", year)})
    seq = parse_seq(no)
    if seq:
        d = parse_be_date(date) if date.strip() else None
        used = used_by_other(db, "memo", doc_year("memo", year, no, d), seq, "finance" if ref else "", ref)
        if used:
            return JSONResponse({"ok": False, "no": used.full_no, "subject": used.subject or 'ไม่ระบุเรื่อง',
                                 "href": getattr(used, 'href', '') or '', "next": suggest_doc_no(db, "memo", year)})
    return JSONResponse({"ok": True})


@router.post("/finance/disburse")
def disburse_create(db: Session = Depends(get_db), fiscal_year: str = Form(""),
                    memo_no: str = Form(""), date: str = Form(""), subject: str = Form(""),
                    payee: str = Form(""), amount: str = Form("0"), budget_source: str = Form(""),
                    account_id: str = Form(""), procurement_id: str = Form(""), note: str = Form(""),
                    vat: str = Form("0"), wht: str = Form("0"), fine: str = Form("0"),
                    proc_kind: str = Form("จัดซื้อ"), project_id: str = Form(""),
                    item_id: str = Form(""), receiver_name: str = Form(""), register_note: str = Form(""),
                    travel_request_id: str = Form(""), activity_id: str = Form(""), staff_selection: str | None = Form(None), after_save: str = Form(""),
                    split_account: list[str] = Form([]), split_item: list[str] = Form([]), split_amount: list[str] = Form([]),
                    eb_code: str = Form(""), lunch_inst: str = Form(""), lunch_round: str = Form(""), claim_version: str = Form(""), more: str = Form(""),
                    from_br: str = Form(""), from_br_m: str = Form(""), allow_dup: str = Form("")):
    lunch_source=None
    if lunch_inst.strip() or lunch_round.strip():
        payments.lock(db)
        lunch_source=lunch_claim.source(db,_to_int(lunch_inst,0),_to_int(lunch_round,0))
        if travel_request_id.strip():raise HTTPException(400,'เลือกเรื่องต้นทางอย่างใดอย่างหนึ่ง')
        old=lunch_claim.existing(db,lunch_source)
        if old:return RedirectResponse(f'/finance/disburse/{old.id}',303)
    travel_id = _to_int(travel_request_id, 0)
    if travel_request_id.strip():
        if not travel_id or _to_int(procurement_id, 0):
            raise HTTPException(400, 'คำขอไปราชการที่เชื่อมไม่ถูกต้อง')
        from app.services import travel_claim
        payments.lock(db)  # Serialize duplicate submissions, including multiple browser tabs.
        travel_claim.source(db, travel_id)
        existing = travel_claim.existing(db, travel_id)
        if existing:
            return RedirectResponse(f'/finance/disburse/{existing.id}', status_code=303)
    fy = _to_int(fiscal_year, current_fiscal_year())
    if procurement_id.strip() and not lunch_source:
        from app.services import procurement_claims
        payments.lock(db)
        claim_proc=db.get(Procurement,_to_int(procurement_id,0))
        if not claim_proc or claim_proc.fiscal_year!=fy:raise HTTPException(400,'เรื่องพัสดุไม่ตรงกับปีงบที่เลือก')
        claimed=procurement_claims.state(db,claim_proc)
        if claim_version and claim_version!=claimed['version']:
            if claimed['resume']:
                return RedirectResponse(f"/finance/disburse/{claimed['resume'].id}?claim_changed=1",303)
            raise HTTPException(409,'ข้อมูลวงเงินเปลี่ยนแล้ว กรุณาเปิดแบบฟอร์มใหม่ก่อนบันทึก')
        if claimed['resume'] and (more != '1' or (claimed['valid'] and claimed['total']>0 and claimed['remaining']<=0)):
            return RedirectResponse(f"/finance/disburse/{claimed['resume'].id}?existing_claim=1",303)
        try:procurement_claims.validate(db,claim_proc,_to_float(amount,0.0))
        except ValueError as exc:raise HTTPException(409,str(exc))
    no = memo_no.strip() or suggest_doc_no(db, "memo", fy)
    dup = None if allow_dup == "1" else payments.duplicate_number(db, no, fy)
    if dup:
        raise HTTPException(409, f"เลขบันทึก {no} ปีงบ {fy} ใช้กับบันทึกขอเบิกอื่นแล้ว (รหัส #{dup.id}) กรุณาเปิดบันทึกเดิมหรือใช้เลขใหม่")
    m = DisburseMemo(
        fiscal_year=fy, memo_no=no, seq=parse_seq(no), date=parse_be_date(date),
        subject=subject.strip(), payee=payee.strip(), amount=_to_float(amount, 0.0),
        vat=_to_float(vat, 0.0), wht=_to_float(wht, 0.0), fine=_to_float(fine, 0.0),
        proc_kind=proc_kind.strip() or "จัดซื้อ",
        budget_source=budget_source.strip(), account_id=_to_int(account_id, 0) or None,
        item_id=_to_int(item_id, 0) or None,
        procurement_id=_to_int(procurement_id, 0) or None, note=note,
        project_id=_to_int(project_id, 0) or None,
        receiver_name=receiver_name.strip()[:200], register_note=register_note.strip()[:300],
        travel_request_id=_to_int(travel_request_id, 0) or None,
    )
    if lunch_source:
        m.procurement_id=lunch_source['rnd'].procurement_id
        try:lunch_claim.validate(db,m,lunch_source)
        except ValueError as exc:raise HTTPException(400,str(exc))
        if len(splits.parse(split_account,split_item,split_amount))>=2:raise HTTPException(400,'งวดอาหารกลางวันใช้บัญชีเดียว')
    m.activity_id = valid_activity(db, activity_id, m.project_id)
    # หมวด e-Budget: ครูเลือกเอง หรือระบบเดาให้ (เดิมลงจ่ายแล้วไม่มีหมวด ต้องไปไล่เติมย้อนหลังทุกงวด)
    from app.services.ebudget_cat import memo_guess
    m.eb_code = eb_code.strip()[:20] or memo_guess(db, m)
    staff.apply(db, m, staff_selection)
    db.add(m); db.flush()
    if lunch_source:lunch_claim.attach(db,m,lunch_source)
    if from_br and from_br_m == "เบิกจ่ายตรง":
        from app.routers.budget_request import link_from_form
        link_from_form(db, {"from_br": from_br, "from_br_m": from_br_m}, m.id)
    elif m.travel_request_id:
        from app.services.budget_request import link_travel_memo
        link_travel_memo(db, m)
    commit_doc_no(db, "memo", fy, no, source="finance", ref_id=m.id, date=m.date, allow_dup=allow_dup == "1",
                  subject=((m.subject or "").strip() if (m.subject or "").strip().startswith("ขออนุมัติเบิกจ่าย")
                           else f"ขออนุมัติเบิกจ่าย {(m.subject or '').strip()}".strip()))
    # แยกจ่ายหลายบัญชี ยอดไม่ครบก็ยังเก็บบันทึกไว้ แล้วให้แก้ต่อในหน้ารายละเอียด ข้อมูลที่กรอกจะได้ไม่หาย
    split_msg = ""
    try:
        with db.begin_nested():
            splits.apply(db, m, splits.parse(split_account, split_item, split_amount))
    except ValueError as exc:
        split_msg = str(exc)
    db.commit(); db.refresh(m)
    if after_save == 'withholding' and m.wht > 0 and not split_msg:
        return RedirectResponse(f'/finance/withholding/memo/{m.id}', status_code=303)
    return RedirectResponse(f"/finance/disburse/{m.id}" + (f"?payment_message={quote(split_msg)}" if split_msg else ""),
                            status_code=303)


def _ap_state(db, kind, ref_id, obj=None):
    """กล่องส่ง ผอ. อนุมัติ (services/approval.py) None = โรงเรียนยังไม่เปิดใช้"""
    from app.services import approval
    return approval.state(db, kind, ref_id, obj) if approval.enabled(db) else None


@router.get("/finance/disburse/{mid}", response_class=HTMLResponse)
def disburse_detail(mid: int, request: Request, db: Session = Depends(get_db)):
    m = db.get(DisburseMemo, mid)
    if not m:
        return RedirectResponse("/finance/disburse", status_code=303)
    _wht_sync(db)
    from app.services import payment_date_edit
    payment_info=payments.summary(db,m)
    date_edit=payment_date_edit.context(db,m,payment_info['rows'])
    from app.services.payment_relationship import settled_elsewhere
    payment_relation=settled_elsewhere(db,m,payment_info)
    return templates.TemplateResponse("disburse_detail.html", {
        "request": request, "m": m, "school": get_school(db),
        "posted": db.query(FinanceTxn).filter_by(disburse_id=m.id).first() is not None,
        "payment_info": payment_info, "payment_relation": payment_relation, "payment_date_edit": date_edit, "lunch_source": lunch_claim.for_memo(db,m),
        "lunch_closed_like": [] if db.query(FinanceTxn).filter_by(disburse_id=m.id).first() else __import__("app.services.lunch_close_pay", fromlist=["x"]).rounds_like(db, m),
        "proc_claimed": sum(float(x.amount or 0) for x in db.query(DisburseMemo).filter_by(procurement_id=m.procurement_id)) if m.procurement_id else 0,
        "payment_candidates": payments.candidates(db, m),
        "payment_near": [] if db.query(FinanceTxn).filter_by(disburse_id=m.id).first() else payments.near(db, m),
        "split_rows": splits.rows_of(db, m) if splits.is_split(m) else [],
        "accounts": db.query(FinanceAccount).order_by(FinanceAccount.name).all(),
        "items_map": _items_map(db, m.fiscal_year),
        "projects": _plan_projects(db, m.fiscal_year),
        "pj_acts": activity_maps(db),
        "proc": db.get(Procurement, m.procurement_id) if m.procurement_id else None,
        "travel_source": db.get(TravelRequest, m.travel_request_id) if m.travel_request_id else None,
        "names": _name_suggest(db),
        # ปีงบตามวันที่ในบันทึก ถ้าไม่ตรงกับปีงบของบันทึก รายการจ่ายจะลงผิดปีงบ (เตือนเฉย ๆ ไม่บังคับ)
        "date_fy": (m.date.year + 543 + (1 if m.date.month >= 10 else 0)) if m.date else None,
        "posted_txn": db.query(FinanceTxn).filter_by(disburse_id=m.id).first(),
        "eb_expense": EB_EXPENSE,
        "ap_state": _ap_state(db, "disburse", m.id, m),
    })


def _quick_payment_context(db,tid):
    from app.services import payment_date_edit
    txn=db.get(FinanceTxn,tid)
    if not txn:raise HTTPException(404,"ไม่พบรายการจ่าย")
    memo=db.get(DisburseMemo,txn.disburse_id) if txn.disburse_id else None
    why=payment_date_edit.restriction(db,memo,txn)
    if why:raise HTTPException(409,why)
    return txn,memo


@router.get("/finance/txn/{tid}/payment-date")
def quick_payment_date_get(tid:int,db:Session=Depends(get_db)):
    from app.services import payment_date_edit
    txn,memo=_quick_payment_context(db,tid)
    return JSONResponse({"id":txn.id,"be_date":be_date_input(txn.date),"version":payment_date_edit.token(db,txn),
        "subject":(memo.subject if memo else txn.note) or txn.ref or "รายการจ่าย",
        "amount_label":f"{txn.amount or 0:,.2f}","memo_date":be_date_input(memo.date) if memo and memo.date else '',
        "recon":db.query(BankRecon).filter_by(account_id=txn.account_id,fiscal_year=txn.fiscal_year).first() is not None})


@router.post("/finance/txn/{tid}/payment-date")
def quick_payment_date_save(tid:int,db:Session=Depends(get_db),paid_date:str=Form(""),version:str=Form("")):
    from app.services import payment_date_edit
    from app.thai_utils import thai_date_short
    payments.lock(db)
    txn,memo=_quick_payment_context(db,tid)
    try:
        payment_date_edit.save(db,memo,txn,paid_date,version)
        db.commit()
    except ValueError as exc:
        db.rollback()
        return JSONResponse({"detail":str(exc)},status_code=409)
    return JSONResponse({"id":txn.id,"be_date":be_date_input(txn.date),"label_short":thai_date_short(txn.date),
        "label_long":thai_date(txn.date),"version":payment_date_edit.token(db,txn)})


@router.post("/finance/disburse/{mid}/payments/{tid}/date")
def disburse_payment_date(mid:int,tid:int,db:Session=Depends(get_db),paid_date:str=Form(""),version:str=Form("")):
    from app.services import payment_date_edit
    payments.lock(db)
    memo=db.get(DisburseMemo,mid)
    txn=db.get(FinanceTxn,tid)
    if not memo or not txn:raise HTTPException(404,"ไม่พบรายการจ่าย")
    try:
        payment_date_edit.save(db,memo,txn,paid_date,version)
        db.commit()
    except ValueError as exc:
        db.rollback()
        return RedirectResponse(f"/finance/disburse/{mid}?payment_date_error={quote(str(exc))}#payment-records",303)
    return RedirectResponse(f"/finance/disburse/{mid}?payment_date_saved=1#payment-records",303)


@router.post("/finance/disburse/{mid}/update")
def disburse_update(mid: int, db: Session = Depends(get_db), memo_no: str = Form(""),
                    date: str = Form(""), subject: str = Form(""), payee: str = Form(""),
                    amount: str = Form("0"), budget_source: str = Form(""),
                    account_id: str = Form(""), status: str = Form(""), note: str = Form(""),
                    vat: str = Form("0"), wht: str = Form("0"), fine: str = Form("0"),
                    proc_kind: str = Form("จัดซื้อ"), project_id: str = Form(""),
                    item_id: str = Form(""), receiver_name: str = Form(""), register_note: str = Form(""),
                    activity_id: str = Form(""), staff_selection: str | None = Form(None), after_save: str = Form(""),
                    split_account: list[str] = Form([]), split_item: list[str] = Form([]), split_amount: list[str] = Form([]),
                    eb_code: str = Form(""), allow_dup: str = Form("")):
    payments.lock(db)
    m = db.get(DisburseMemo, mid)
    if m:
        previous_amount=float(m.amount or 0)
        lunch_source=lunch_claim.for_memo(db,m)
        if lunch_source and db.query(FinanceTxn).filter_by(disburse_id=m.id).first():
            old=(m.amount,m.wht,m.fine,m.account_id,m.item_id,m.project_id,m.date)
            new=(_to_float(amount,0),_to_float(wht,0),_to_float(fine,0),_to_int(account_id,0) or None,_to_int(item_id,0) or None,_to_int(project_id,0) or None,parse_be_date(date))
            if old!=new or len(splits.parse(split_account,split_item,split_amount))>=2:
                return RedirectResponse(f'/finance/disburse/{mid}?payment_message='+quote('รายการนี้เชื่อมงวดอาหารกลางวันและจ่ายแล้ว กรุณายกเลิกการบันทึกจ่ายก่อนแก้ยอด บัญชี หรือวันที่'),303)
        if m.procurement_id and not lunch_source and _to_float(amount,0.0)>previous_amount:
            from app.services import procurement_claims
            claim_proc=db.get(Procurement,m.procurement_id)
            if claim_proc:
                try:procurement_claims.validate(db,claim_proc,_to_float(amount,0.0),exclude=m.id)
                except ValueError as exc:
                    db.rollback()
                    return RedirectResponse(f"/finance/disburse/{mid}?payment_message={quote(str(exc))}",303)
        dup = None if allow_dup == "1" else payments.duplicate_number(db, memo_no, m.fiscal_year, exclude=m.id)
        if dup:
            db.rollback()
            return RedirectResponse(f"/finance/disburse/{mid}?payment_message="+quote(f"เลขบันทึก {memo_no.strip()} ใช้กับบันทึกขอเบิกอื่นแล้ว (รหัส #{dup.id}) กรุณาใช้เลขอื่น"),303)
        staff.apply(db, m, staff_selection)
        m.memo_no = memo_no.strip(); m.seq = parse_seq(memo_no)
        m.date = parse_be_date(date); m.subject = subject.strip(); m.payee = payee.strip()
        m.amount = _to_float(amount, 0.0); m.budget_source = budget_source.strip()
        m.vat = _to_float(vat, 0.0); m.wht = _to_float(wht, 0.0); m.fine = _to_float(fine, 0.0)
        m.proc_kind = proc_kind.strip() or "จัดซื้อ"
        m.account_id = _to_int(account_id, 0) or None
        m.item_id = _to_int(item_id, 0) or None
        m.project_id = _to_int(project_id, 0) or None
        m.activity_id = valid_activity(db, activity_id, m.project_id)
        m.note = note
        m.receiver_name = receiver_name.strip()[:200]
        m.register_note = register_note.strip()[:300]
        m.eb_code = eb_code.strip()[:20]
        # ถ้าบันทึกนี้ลงจ่ายเข้าทะเบียนคุมเงินไปแล้ว ให้ปรับรายการในทะเบียนให้ตรงกัน
        # (แก้หมวด/บัญชี/จำนวน/วันที่ ย้อนหลังได้ ยอดคงเหลือรายหมวดจะอัปเดตตาม)
        txns = db.query(FinanceTxn).filter_by(disburse_id=m.id).all()
        txn = txns[0] if txns else None
        rows = splits.parse(split_account, split_item, split_amount)
        multi = len(rows) >= 2 or len(txns) >= 2       # เกี่ยวกับหลายบัญชี ใช้ทางแยก ไม่แตะทางเดิมบัญชีเดียว
        try:
            splits.apply(db, m, rows)
            if multi and txns:
                payments.validate_new(db, m, excluding={t.id for t in txns})
                splits.sync(db, m, txns)
        except ValueError as exc:
            db.rollback()
            return RedirectResponse(f"/finance/disburse/{mid}?payment_message={quote(str(exc))}", status_code=303)
        if txn and not multi:
            try:
                receipt = db.query(Receipt).filter_by(txn_id=txn.id).first()
                if receipt and not txn.linked_existing and (m.account_id != txn.account_id or round(m.amount,2) != round(txn.amount,2)):
                    raise ValueError('รายการจ่ายนี้เชื่อมใบเสร็จ/ใบสำคัญอยู่ กรุณายกเลิกการเชื่อมก่อนเปลี่ยนบัญชีหรือยอด')
                check = db.query(CheckPayment).filter_by(txn_id=txn.id).first()
                if check and not txn.linked_existing and (m.account_id != txn.account_id or round(m.amount,2) != round(txn.amount,2)):
                    raise ValueError('รายการจ่ายนี้เชื่อมทะเบียนเช็ค/โอนอยู่ กรุณายกเลิกการเชื่อมก่อนเปลี่ยนบัญชี ยอด หรือวันที่')
                if txn.linked_existing:
                    source_proc = db.get(Procurement, m.procurement_id) if m.procurement_id else None
                    effective_project = m.project_id or (source_proc.project_id if source_proc else None)
                    if txn.project_id and txn.project_id != effective_project:
                        raise ValueError('โครงการไม่ตรงกับรายการจ่ายเดิม กรุณายกเลิกการเชื่อมก่อนเปลี่ยนโครงการ')
                    if (m.account_id, m.item_id, round(m.amount, 2)) != (txn.account_id, txn.item_id, round(txn.amount, 2)):
                        raise ValueError('รายการนี้ใช้ยอดจ่ายเดิม หากต้องการเปลี่ยนบัญชี หมวด หรือยอด ให้ยกเลิกการเชื่อมก่อน')
                else:
                    payments.validate_new(db, m, excluding=txn.id)
            except ValueError as exc:
                db.rollback()
                return RedirectResponse(f"/finance/disburse/{mid}?payment_message={quote(str(exc))}", status_code=303)
        if txn and not m.account_id:
            db.rollback()
            return RedirectResponse(f"/finance/disburse/{mid}?payment_error=account", status_code=303)
        m.status = "จ่ายแล้ว" if txn else (status.strip() if status.strip() in ("ร่าง", "อนุมัติ") else "อนุมัติ")
        if txn and not multi and not txn.linked_existing and not lunch_source:
            if m.account_id:
                txn.account_id = m.account_id
            txn.item_id = m.item_id
            txn.amount = m.amount or 0
            txn.ref = m.memo_no or txn.ref
            txn.note = splits.txn_note(m)
        if txn and not multi and m.eb_code:
            txn.eb_code = m.eb_code                  # หมวด e-Budget ตามบันทึก (รวมรายการที่เชื่อมยอดเดิม)
        remove_issued(db, "finance", m.id, "memo")   # ล้างเลขเก่า (กันค้างเมื่อเปลี่ยนเลข)
        commit_doc_no(db, "memo", m.fiscal_year, m.memo_no, source="finance", ref_id=m.id, date=m.date, allow_dup=allow_dup == "1",
                  subject=((m.subject or "").strip() if (m.subject or "").strip().startswith("ขออนุมัติเบิกจ่าย")
                           else f"ขออนุมัติเบิกจ่าย {(m.subject or '').strip()}".strip()))
        db.commit()
    if m and after_save == 'withholding' and (m.wht or 0) > 0:
        return RedirectResponse(f'/finance/withholding/memo/{mid}', status_code=303)
    return RedirectResponse(f"/finance/disburse/{mid}?saved=1", status_code=303)


@router.post("/finance/disburse/{mid}/post")
def disburse_post(mid: int, db: Session = Depends(get_db), paid_date: str = Form(""), confirm_new: str = Form("")):
    """ลงรายการจ่ายเงินจริงเข้าทะเบียนคุมเงิน (ตามบัญชีที่เลือก) + ตั้งสถานะจ่ายแล้ว"""
    payments.lock(db)
    m = db.get(DisburseMemo, mid)
    if not m:
        return RedirectResponse("/finance/disburse", status_code=303)
    txn = db.query(FinanceTxn).filter_by(disburse_id=mid).first()
    if not txn:
        if not m.account_id or not db.get(FinanceAccount, m.account_id):
            db.rollback()
            return RedirectResponse(f"/finance/disburse/{mid}?payment_error=account", status_code=303)
        try:
            pay_date=parse_be_date(paid_date)
            if not pay_date:raise ValueError('กรุณาระบุวันที่จ่ายเงินจริงให้ถูกต้อง')
            if current_fiscal_year(pay_date)!=m.fiscal_year:
                raise ValueError('วันที่จ่ายเงินจริงไม่อยู่ในปีงบของบันทึก กรุณาตรวจปีงบก่อนลงจ่าย')
            lunch_source=lunch_claim.for_memo(db,m)
            if lunch_source:
                lunch_claim.validate(db,m,lunch_source,posting=True)
                pay_date=parse_be_date(paid_date)
                if not pay_date:raise ValueError('กรุณาระบุวันที่จ่ายเงินจริง')
                inspected=lunch_source['inst'].inspect_date if lunch_source['inst'] else max((i.inspect_date for i in lunch_source['rnd'].installments if i.inspect_date),default=None)
                if inspected and pay_date<inspected:raise ValueError('วันที่จ่ายเงินจริงต้องไม่ก่อนวันตรวจรับ')
                if current_fiscal_year(pay_date)!=m.fiscal_year:raise ValueError('วันที่จ่ายเงินจริงไม่อยู่ในปีงบของบันทึก กรุณาตรวจปีงบก่อนลงจ่าย')
            payments.validate_new(db, m)
        except ValueError as exc:
            db.rollback()
            return RedirectResponse(f"/finance/disburse/{mid}?payment_message={quote(str(exc))}", status_code=303)
        # เคยลงจ่ายยอดนี้เองในหน้ารับ-จ่ายหรือไม่ ต้องให้ผู้ใช้เลือกเองก่อน (เชื่อมรายการเดิม หรือยืนยันว่าเป็นการจ่ายใหม่)
        if confirm_new != "1" and not lunch_claim.for_memo(db, m) and (payments.candidates(db, m) or payments.near(db, m)):
            db.rollback()
            return RedirectResponse(f"/finance/disburse/{mid}?check_existing=1#existing-payments", status_code=303)
        if not (m.eb_code or "").strip():
            from app.services.ebudget_cat import memo_guess
            m.eb_code = memo_guess(db, m)
        splits.post(db, m, paid_date=pay_date)
    try:lunch_claim.sync_paid(db,m)
    except ValueError as exc:
        db.rollback();return RedirectResponse(f'/finance/disburse/{mid}?payment_message='+quote(str(exc)),303)
    m.status = "จ่ายแล้ว"
    db.commit()
    return RedirectResponse(f"/finance/disburse/{mid}?posted=1", status_code=303)


@router.post("/finance/disburse/{mid}/link-payment")
def disburse_link_payment(mid: int, db: Session = Depends(get_db), txn_id: int = Form(...)):
    payments.lock(db)
    m = db.get(DisburseMemo, mid)
    if not m:
        return RedirectResponse("/finance/disburse", status_code=303)
    t = db.get(FinanceTxn, txn_id)
    try:
        if t and db.query(WithholdingCertificate).filter_by(txn_id=t.id).first():
            raise ValueError('รายการจ่ายนี้มีหนังสือรับรองหักภาษีอยู่แล้ว กรุณาตรวจที่เมนูภาษีหัก ณ ที่จ่ายก่อนเชื่อม')
        info = payments.summary(db, m)
        if info['own'] or not payments.compatible(db, m, t):
            raise ValueError('รายการนี้ไม่ตรงกับบัญชี หมวด ปี หรือยอดเบิก หรือมีการเชื่อมไปแล้ว กรุณาตรวจใหม่')
        # Lunch entries already belong to the source total; do not count them twice.
        if t.id not in {x.id for x in info['rows']} and round(info['paid'] + t.amount - info['total'], 2) > 0:
            raise ValueError('ยอดรวมเกินยอดของเรื่อง กรุณาตรวจรายการจ่ายเดิม')
        src=lunch_claim.for_memo(db,m)
        if src:
            lunch_claim.validate(db,m,src)
            if src['stale']:raise ValueError('ข้อมูลงวดเปลี่ยนแล้ว กรุณาปรับข้อมูลจากงวดล่าสุดก่อนเชื่อม')
        t.disburse_id = m.id
        t.linked_existing = True
        lunch_claim.sync_paid(db,m)
        m.status = 'จ่ายแล้ว'
        db.commit()
    except ValueError as exc:
        db.rollback()
        return RedirectResponse(f"/finance/disburse/{mid}?payment_message={quote(str(exc))}", status_code=303)
    return RedirectResponse(f"/finance/disburse/{mid}?linked=1", status_code=303)


@router.post("/finance/disburse/{mid}/unlink-payment")
def disburse_unlink_payment(mid: int, db: Session = Depends(get_db)):
    payments.lock(db)
    m = db.get(DisburseMemo, mid)
    if m:
        for t in db.query(FinanceTxn).filter_by(disburse_id=mid).all():
            if t.linked_existing:
                t.disburse_id = None
                t.linked_existing = False
        if not db.query(FinanceTxn).filter_by(disburse_id=mid).first():
            m.status = 'อนุมัติ'
        db.commit()
    return RedirectResponse(f"/finance/disburse/{mid}?unlinked=1", status_code=303)


@router.post("/finance/disburse/{mid}/delete")
def disburse_delete(mid: int, db: Session = Depends(get_db)):
    payments.lock(db)
    m = db.get(DisburseMemo, mid)
    if m:
        src=lunch_claim.for_memo(db,m)
        if src and db.query(FinanceTxn).filter_by(disburse_id=m.id,linked_existing=False).first():
            return RedirectResponse(f'/finance/disburse/{mid}?payment_message='+quote('กรุณายกเลิกการบันทึกจ่ายอาหารกลางวันก่อนลบบันทึก'),303)
        if db.query(WithholdingCertificate).filter_by(memo_id=m.id).first():
            return RedirectResponse(f'/finance/withholding/memo/{m.id}?source_locked=1',status_code=303)
        owned_ids = db.query(FinanceTxn.id).filter(FinanceTxn.disburse_id==mid, FinanceTxn.linked_existing.isnot(True))
        if db.query(CheckPayment).filter(CheckPayment.txn_id.in_(owned_ids)).first():
            return RedirectResponse(f"/finance/disburse/{mid}?payment_message={quote('ยังลบไม่ได้ รายการจ่ายเชื่อมทะเบียนเช็ค/โอนอยู่ กรุณายกเลิกการเชื่อมก่อน')}", status_code=303)
        # ลบรายการเงินที่ผูกกับบันทึกนี้ด้วย (ถ้ามี)
        for t in db.query(FinanceTxn).filter_by(disburse_id=m.id).all():
            if t.linked_existing:
                t.disburse_id = None
                t.linked_existing = False
            else:
                from app.services.receipt_money import release_for_deleted_txn
                release_for_deleted_txn(db,t)
                db.delete(t)
        if src:db.delete(src['link'])
        db.delete(m); db.commit()
    return RedirectResponse("/finance/disburse", status_code=303)


@router.get("/finance/disburse/{mid}/generate")
def disburse_generate(mid: int, db: Session = Depends(get_db)):
    m = db.get(DisburseMemo, mid)
    if not m:
        return RedirectResponse("/finance/disburse", status_code=303)
    path = render_disburse(m, get_school(db))
    return serve_generated(path, _DOCX)


# ---------------- ทะเบียนใบเสร็จ/ใบสำคัญ ----------------
@router.get("/finance/receipts", response_class=HTMLResponse)
def receipts_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    fy = year or current_fiscal_year()
    rows = (db.query(Receipt).filter_by(fiscal_year=fy)
            .order_by(Receipt.date, Receipt.id).all())
    years = fiscal_year_options(
        [r[0] for r in db.query(Receipt.fiscal_year).distinct()], fy)
    from app.services.receipt_money import candidates
    choices = {r.id: candidates(db,r) for r in rows}
    return templates.TemplateResponse("receipts.html", {
        "request": request, "rows": rows, "choices": choices, "fiscal_year": fy, "years": years,
        "accounts": db.query(FinanceAccount).order_by(FinanceAccount.name).all(),
    })


@router.post("/finance/receipts")
def receipt_add(db: Session = Depends(get_db), fiscal_year: str = Form(""),
                receipt_no: str = Form(""), date: str = Form(""), kind: str = Form("รับ"),
                party: str = Form(""), amount: str = Form("0"), account_id: str = Form(""),
                note: str = Form("")):
    fy = _to_int(fiscal_year, current_fiscal_year())
    db.add(Receipt(
        fiscal_year=fy, receipt_no=receipt_no.strip(), date=parse_be_date(date),
        kind=("จ่าย" if "จ่าย" in kind else "รับ"), party=party.strip(),
        amount=_to_float(amount, 0.0), account_id=_to_int(account_id, 0) or None,
        note=note.strip(),
    ))
    db.commit()
    return RedirectResponse("/finance/receipts", status_code=303)


@router.post('/finance/receipts/{rid}/link')
def receipt_link(rid: int, db: Session = Depends(get_db), txn_id: int = Form(0), mode: str = Form('link')):
    from app.services.receipt_money import eligible
    payments.lock(db)
    r = db.get(Receipt,rid)
    if not r:
        return RedirectResponse('/finance/receipts',status_code=303)
    if mode == 'unlink':
        r.txn_id=None
        r.linked_existing=False
        message='ยกเลิกการเชื่อมแล้ว เอกสารและรายการเงินจริงยังอยู่'
    elif r.txn_id:
        message='เอกสารนี้เชื่อมรายการเงินแล้ว ไม่ได้ลงรับหรือจ่ายเพิ่ม'
    elif eligible(db,r,db.get(FinanceTxn,txn_id)):
        r.txn_id=txn_id
        r.linked_existing=True
        message='เชื่อมรายการเดิมแล้ว ยอดเงินไม่เปลี่ยน'
    else:
        message='บัญชี ปี ประเภทรายการ และยอดต้องตรงกัน และรายการเงินต้องไม่เชื่อมใบเสร็จ/ใบสำคัญฉบับอื่น'
    db.commit()
    return RedirectResponse(f'/finance/receipts?year={r.fiscal_year}&message={quote(message)}',status_code=303)


@router.post("/finance/receipts/{rid}/delete")
def receipt_delete(rid: int, db: Session = Depends(get_db)):
    r = db.get(Receipt, rid)
    if r:
        db.delete(r); db.commit()
    return RedirectResponse("/finance/receipts", status_code=303)


# ---------------- รายงานการเงิน ----------------
@router.get("/finance/report", response_class=HTMLResponse)
def report_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    fy = year or current_fiscal_year()
    accounts = db.query(FinanceAccount).order_by(FinanceAccount.name).all()
    txns = db.query(FinanceTxn).filter_by(fiscal_year=fy).all()
    years = fiscal_year_options(
        [r[0] for r in db.query(FinanceTxn.fiscal_year).distinct()], fy)
    # สรุปแยกบัญชี (เฉพาะปีงบที่เลือก)
    summary = []
    for a in accounts:
        tin = sum(t.amount or 0 for t in a.txns if t.kind == "in" and t.fiscal_year == fy)
        tout = sum(t.amount or 0 for t in a.txns if t.kind == "out" and t.fiscal_year == fy)
        summary.append({"name": a.name, "opening": opening_for(a, fy),
                        "tin": tin, "tout": tout, "bal": account_balance_year(a, fy)})
    return templates.TemplateResponse("finance_report.html", {
        "request": request, "fiscal_year": fy, "years": years, "summary": summary,
        "total_in": sum(s["tin"] for s in summary),
        "total_out": sum(s["tout"] for s in summary),
        "total_bal": sum(s["bal"] for s in summary),
    })


# ---------------- รายงานเงินคงเหลือประจำวัน ----------------
def _blank_amt():
    return {"cash": 0.0, "bank": 0.0, "agency": 0.0, "total": 0.0}


def _add_amt(dst, src):
    for k in ("cash", "bank", "agency", "total"):
        dst[k] += src[k]


def _build_cash_rows(accounts, fy, as_of):
    """สร้างแถวรายงานเงินคงเหลือแบบแบ่งชั้น: 3 งบใหญ่ → บัญชี → หมวดแม่ → หมวดย่อย
    แต่ละชั้นมียอดรวม แยกคอลัมน์ (เงินสด/ธนาคาร/ส่วนราชการผู้เบิก/รวม)
    row = {name, level(0-3), kind(group/sub/leaf), cash, bank, agency, total}"""
    rows = []
    tot = _blank_amt()

    def col_of(dt):
        return dt if dt in DEPOSIT_TYPES else "bank"

    def amt_of(col, val):
        a = _blank_amt(); a[col] = val; a["total"] = val
        return a

    # เงินของหมวด/บัญชีอาจอยู่หลายที่ (ถอนจากธนาคารมาเป็นเงินสด ฯลฯ) แยกตามที่เก็บของแต่ละรายการ
    from app.services.money_place import account_by_place, item_by_place

    def amt_places(d):
        a = _blank_amt()
        for k, v in d.items():
            a[k] = v
        a["total"] = round(sum(d.values()), 2)
        return a

    for fund in FUND_TYPES:
        f_accts = [a for a in accounts if (a.fund_type or _FUND_DEFAULT) == fund]
        f_sub = _blank_amt()
        body = []
        for a in f_accts:
            acc_col = col_of(a.deposit_type)
            items = [it for it in a.items if it.fiscal_year == fy]
            # ชื่อบัญชี = ชื่อกลุ่มงบ -> ไม่แสดงแถวบัญชีซ้ำ เลื่อนหมวดขึ้นมาอยู่ใต้กลุ่มงบเลย
            redundant = a.name.strip() == fund
            off = 0 if redundant else 1
            if items:
                a_sub = _blank_amt()
                a_body = []
                parents = [it for it in items if it.parent_id is None]
                kids_by = {}
                for it in items:
                    if it.parent_id is not None:
                        kids_by.setdefault(it.parent_id, []).append(it)
                for p in parents:
                    p_col = col_of(p.deposit_type or acc_col)
                    kids = kids_by.get(p.id, [])
                    if kids:
                        # หมวดแม่มีลูก: ไม่นับงบตัวเอง (นับเฉพาะเงินที่ลงหมวดแม่ตรงๆ) + รวมลูก
                        p_roll = amt_places(item_by_place(p, as_of))
                        krows = []
                        for k in kids:
                            k_amt = amt_places(item_by_place(k, as_of))
                            krows.append({"name": k.name, "level": 2 + off, "kind": "leaf", **k_amt})
                            _add_amt(p_roll, k_amt)
                        a_body.append({"name": p.name, "level": 1 + off, "kind": "sub", **p_roll})
                        a_body.extend(krows)
                        _add_amt(a_sub, p_roll)
                    else:
                        p_amt = amt_places(item_by_place(p, as_of))
                        a_body.append({"name": p.name, "level": 1 + off, "kind": "leaf", **p_amt})
                        _add_amt(a_sub, p_amt)
                whole = account_by_place(a, fy, as_of)
                rest = {k: round(whole[k] - a_sub[k], 2) for k in whole}
                if any(abs(v) > 0.005 for v in rest.values()):
                    amt = amt_places(rest)
                    rest_name = ("เงินที่แยกที่เก็บไว้ (ไม่ระบุหมวด)" if abs(amt["total"]) < 0.005
                                 else "ยอดที่ยังไม่แยกหมวด / รายการไม่ระบุหมวด")
                    a_body.append({"name":rest_name,"level":1+off,"kind":"leaf",**amt})
                    _add_amt(a_sub,amt)
                if not redundant:
                    body.append({"name": a.name, "level": 1, "kind": "sub", **a_sub})
                body.extend(a_body)
                _add_amt(f_sub, a_sub)
            else:
                b_amt = amt_places(account_by_place(a, fy, as_of))
                if not redundant:
                    body.append({"name": a.name, "level": 1, "kind": "leaf", **b_amt})
                _add_amt(f_sub, b_amt)
        rows.append({"name": fund, "level": 0, "kind": "group", **f_sub})
        rows.extend(body)
        _add_amt(tot, f_sub)
    return rows, {k: round(v, 2) for k, v in tot.items()}


@router.get("/finance/cash-report", response_class=HTMLResponse)
def cash_report_page(request: Request, db: Session = Depends(get_db),
                     year: int | None = None, date: str | None = None):
    as_of = parse_be_date(date) if date else datetime.now()
    fy = year or current_fiscal_year(as_of)   # ปีงบคิดจากวันที่ที่เลือก
    accounts = db.query(FinanceAccount).order_by(FinanceAccount.id).all()
    rows, totals = _build_cash_rows(accounts, fy, as_of)
    return templates.TemplateResponse("cash_report.html", {
        "request": request, "fiscal_year": fy, "years": _finance_years(db, fy),
        "rows": rows, "totals": totals, "as_of": as_of,
        "as_of_be": be_date_input(as_of), "deposit_types": DEPOSIT_TYPES,
        "school": get_school(db),
    })


@router.get("/finance/cash-report.docx")
def cash_report_docx(db: Session = Depends(get_db),
                     year: int | None = None, date: str | None = None):
    as_of = parse_be_date(date) if date else datetime.now()
    fy = year or current_fiscal_year(as_of)
    accounts = db.query(FinanceAccount).order_by(FinanceAccount.id).all()
    rows, totals = _build_cash_rows(accounts, fy, as_of)
    path = render_cash_report(get_school(db), rows, totals, as_of)
    return serve_generated(path, _DOCX)


# ---------------- สมุดเงินสด + บัญชีแยกประเภท (แบบ สตง.) ----------------
_MONTH_NAME = {1: "มกราคม", 2: "กุมภาพันธ์", 3: "มีนาคม", 4: "เมษายน", 5: "พฤษภาคม",
               6: "มิถุนายน", 7: "กรกฎาคม", 8: "สิงหาคม", 9: "กันยายน",
               10: "ตุลาคม", 11: "พฤศจิกายน", 12: "ธันวาคม"}


def _build_book_rows(txns, opening, *, acct_names=None, ledger=False):
    """สร้างแถวสมุดเงินสด/บัญชีแยกประเภท: เรียงตามวันที่ + ยอดคงเหลือสะสม + แถวรวมรายเดือน
    txns: FinanceTxn (in=เดบิต/รับ, out=เครดิต/จ่าย)
    acct_names: {account_id: ชื่อบัญชี} เพื่อใส่ชื่อบัญชีนำหน้ารายการ (โหมดรวมทุกบัญชี)
    ledger=True: เพิ่มคอลัมน์ 'ดุล' (เดบิต/เครดิต) จากยอดคงเหลือ"""
    rows = []
    bal = float(opening or 0)
    tot_d = tot_c = 0.0
    ordered = sorted(txns, key=txn_key)
    cur_month = None
    m_d = m_c = 0.0

    def _side():
        return "เดบิต" if bal >= 0 else "เครดิต"

    def flush():
        nonlocal m_d, m_c
        if cur_month is not None:
            r = {"subtotal": True, "date": "", "ref": "",
                 "desc": f"รวมรับ-จ่ายเดือน{_MONTH_NAME.get(cur_month, '')}",
                 "debit": round(m_d, 2), "credit": round(m_c, 2), "balance": round(bal, 2)}
            if ledger:
                r["side"] = _side()
            rows.append(r)
        m_d = m_c = 0.0

    for t in ordered:
        m = t.date.month if t.date else None
        if cur_month is not None and m != cur_month:
            flush()
        cur_month = m
        debit = (t.amount or 0) if t.kind == "in" else 0.0
        credit = (t.amount or 0) if t.kind == "out" else 0.0
        bal += debit - credit
        m_d += debit; m_c += credit
        tot_d += debit; tot_c += credit
        desc = " ".join(x for x in [(t.category or "").strip(), (t.note or "").strip()] if x) or "-"
        if acct_names:
            nm = acct_names.get(t.account_id)
            if nm:
                desc = f"[{nm}] {desc}"
        r = {"date": thai_date(t.date) if t.date else "", "desc": desc, "ref": (t.ref or "").strip(),
             "debit": debit, "credit": credit, "balance": round(bal, 2)}
        if ledger:
            r["side"] = _side()
        rows.append(r)
    flush()
    return rows, {"debit": round(tot_d, 2), "credit": round(tot_c, 2), "balance": round(bal, 2)}


def _cashbook_data(db, fy, account_id=None):
    accounts = db.query(FinanceAccount).order_by(FinanceAccount.id).all()
    if account_id:
        acc = db.get(FinanceAccount, account_id)
        scope = acc.name if acc else "ทุกบัญชี"
        opening = opening_for(acc, fy) if acc else 0.0
        txns = [t for t in (acc.txns if acc else []) if t.fiscal_year == fy]
        acct_names = None
    else:
        scope = "ทุกบัญชี"
        opening = sum(opening_for(a, fy) for a in accounts)
        txns = db.query(FinanceTxn).filter_by(fiscal_year=fy).all()
        acct_names = {a.id: a.name for a in accounts}
    rows, totals = _build_book_rows(txns, opening, acct_names=acct_names)
    return accounts, scope, opening, rows, totals


_TH_MONTH_FULL = ["", "มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
                  "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"]
_FY_MONTHS = [10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9]


def _fy_month_range(fy: int, month: int):
    """เดือนในปีงบ (พ.ศ.) -> (วันแรก, วันแรกของเดือนถัดไป, ป้าย "ประจำเดือน พฤศจิกายน 2569")
    ต.ค.-ธ.ค. อยู่ปี ค.ศ. ก่อนหน้าปีงบ"""
    y = fy - 543 - (1 if month >= 10 else 0)
    start = datetime(y, month, 1)
    end = datetime(y + (month == 12), 1 if month == 12 else month + 1, 1)
    return start, end, f"ประจำเดือน {_TH_MONTH_FULL[month]} {y + 543}"


def _month_options(fy: int):
    return [(m, _fy_month_range(fy, m)[2].replace("ประจำเดือน ", "")) for m in _FY_MONTHS]


def _valid_month(month) -> int:
    m = _to_int(month, 0)
    return m if 1 <= m <= 12 else 0


def _cashbook_fund_data(db, fy, account_id=None, month=0):
    """ข้อมูลสมุดเงินสดแบบราชการ (แยกด้านรับ/จ่าย + แยกประเภทเงินตามงบ)
    คืน (scope, open_by_fund{งบ:ยอดยกมา}, receipts[], payments[])
    แต่ละรายการ = {date, ref, desc, amount, fund}
    month (1-12) = เฉพาะเดือนนั้น · ยอดยกมา = ยกมาต้นปี + รับ - จ่าย ก่อนวันที่ 1 ของเดือน
    (รายการไม่ระบุวันที่ไม่อยู่ในรายงานรายเดือน ดู _cashbook_undated)"""
    if account_id:
        acc = db.get(FinanceAccount, account_id)
        accts = [acc] if acc else []
        scope = acc.name if acc else "ทุกบัญชี"
        multi = False
    else:
        accts = db.query(FinanceAccount).order_by(FinanceAccount.id).all()
        scope = "ทุกบัญชี"
        multi = True
    fund_of = {a.id: (a.fund_type or _FUND_DEFAULT) for a in accts}
    name_of = {a.id: a.name for a in accts}
    open_by_fund = {f: 0.0 for f in FUND_TYPES}
    for a in accts:
        open_by_fund[fund_of[a.id]] = open_by_fund.get(fund_of[a.id], 0.0) + (opening_for(a, fy) or 0.0)
    aids = set(fund_of)
    txns = [t for t in db.query(FinanceTxn).filter_by(fiscal_year=fy).all() if t.account_id in aids]
    if month:
        m_start, m_end, _lbl = _fy_month_range(fy, month)
        for t in txns:
            if t.date and t.date < m_start:
                f = fund_of.get(t.account_id, _FUND_DEFAULT)
                amt = t.amount or 0.0
                open_by_fund[f] = open_by_fund.get(f, 0.0) + (amt if t.kind == "in" else -amt)
        open_by_fund = {f: round(v, 2) for f, v in open_by_fund.items()}
        txns = [t for t in txns if t.date and m_start <= t.date < m_end]
    receipts, payments = [], []
    for t in sorted(txns, key=txn_key):
        desc = " ".join(x for x in [(t.category or "").strip(), (t.note or "").strip()] if x) or "-"
        if multi and name_of.get(t.account_id):
            desc = f"[{name_of[t.account_id]}] {desc}"
        row = {"id": t.id, "date": thai_date(t.date) if t.date else "", "ref": (t.ref or "").strip(),
               "desc": desc, "amount": t.amount or 0.0, "fund": fund_of.get(t.account_id, _FUND_DEFAULT)}
        (receipts if t.kind == "in" else payments).append(row)
    return scope, open_by_fund, receipts, payments


def _cashbook_undated(db, fy, account_id=None) -> int:
    q = db.query(FinanceTxn).filter(FinanceTxn.fiscal_year == fy, FinanceTxn.date.is_(None))
    if account_id:
        q = q.filter(FinanceTxn.account_id == account_id)
    return q.count()


def _cashbook_context(db, fy, account, month):
    """ตัวเลขที่หน้าเว็บกับหน้าพิมพ์ใช้ร่วมกัน"""
    scope, open_by_fund, receipts, payments = _cashbook_fund_data(db, fy, account, month)

    def _sect_tot(rows, opening=None):
        tot = {"cash": 0.0}
        for f in FUND_TYPES:
            tot[f] = 0.0
        if opening is not None:
            for f in FUND_TYPES:
                tot[f] += opening.get(f, 0.0); tot["cash"] += opening.get(f, 0.0)
        for r in rows:
            tot["cash"] += r["amount"]; tot[r["fund"]] = tot.get(r["fund"], 0.0) + r["amount"]
        return tot

    rin = _sect_tot(receipts, open_by_fund)
    rout = _sect_tot(payments)
    opening_cash = sum(open_by_fund.get(f, 0.0) for f in FUND_TYPES)
    recv_total = sum(r["amount"] for r in receipts)
    pay_total = sum(r["amount"] for r in payments)
    carry = {"cash": rin["cash"] - rout["cash"]}
    for f in FUND_TYPES:
        carry[f] = rin[f] - rout[f]
    sections = [
        {"title": "ด้านรับ  (เดบิต = เงินสด · เครดิตแยกตามประเภทเงิน)",
         "total_label": "รวมด้านรับ", "rows": receipts, "opening": open_by_fund, "tot": rin},
        {"title": "ด้านจ่าย  (เครดิต = เงินสด · เดบิตแยกตามประเภทเงิน)",
         "total_label": "รวมด้านจ่าย", "rows": payments, "opening": None, "tot": rout},
    ]
    return {
        "school": get_school(db), "fiscal_year": fy, "sel_account": account,
        "month": month, "period_label": _fy_month_range(fy, month)[2] if month else f"ประจำปีงบประมาณ {fy}",
        "undated": _cashbook_undated(db, fy, account) if month else 0,
        "scope": scope, "funds": FUND_TYPES, "sections": sections, "carry": carry,
        "opening_cash": opening_cash, "recv_total": recv_total, "pay_total": pay_total,
    }


@router.get("/finance/cashbook", response_class=HTMLResponse)
def cashbook_page(request: Request, db: Session = Depends(get_db),
                  year: int | None = None, account: int | None = None, month: str = ""):
    fy = year or current_fiscal_year()
    ctx = _cashbook_context(db, fy, account, _valid_month(month))
    ctx.update({
        "request": request, "lunch_mirror": _lunch_mirror(db), "years": _finance_years(db, fy),
        "accounts": db.query(FinanceAccount).order_by(FinanceAccount.name).all(),
        "month_options": _month_options(fy),
    })
    return templates.TemplateResponse("finance_cashbook.html", ctx)


@router.get("/finance/cashbook/print", response_class=HTMLResponse)
def cashbook_print(request: Request, db: Session = Depends(get_db),
                   year: int | None = None, account: int | None = None, month: str = ""):
    """สมุดเงินสดสำหรับพิมพ์ / บันทึกเป็น PDF (ทั้งปีงบ หรือรายเดือน)"""
    fy = year or current_fiscal_year()
    ctx = _cashbook_context(db, fy, account, _valid_month(month))
    ctx["request"] = request
    return templates.TemplateResponse("finance_cashbook_print.html", ctx)


@router.get("/finance/cashbook.docx")
def cashbook_docx(db: Session = Depends(get_db), year: int | None = None, account: int | None = None,
                  month: str = ""):
    fy = year or current_fiscal_year()
    m = _valid_month(month)
    scope, open_by_fund, receipts, payments = _cashbook_fund_data(db, fy, account, m)
    path = render_cash_book_fund(get_school(db), fy, scope, open_by_fund, receipts, payments,
                                 period_label=_fy_month_range(fy, m)[2] if m else "")
    return serve_generated(path, _DOCX)


@router.get("/finance/cashbook-monthly.docx")
def cashbook_monthly_docx(db: Session = Depends(get_db), year: int | None = None, account: int | None = None):
    """สมุดเงินสดรายเดือนทั้งปีงบ เดือนละหน้า (เดือนที่ไม่มีรายการเลยข้ามไป)"""
    from app.services.ledger_book_doc import render_cash_book_monthly
    fy = year or current_fiscal_year()
    pages, scope = [], ""
    for m in _FY_MONTHS:
        scope, open_by_fund, receipts, payments = _cashbook_fund_data(db, fy, account, m)
        if receipts or payments:
            pages.append((_fy_month_range(fy, m)[2], open_by_fund, receipts, payments))
    return serve_generated(render_cash_book_monthly(get_school(db), fy, scope, pages), _DOCX)


@router.get("/finance/cashbook.xlsx")
def cashbook_xlsx(db: Session = Depends(get_db), year: int | None = None, account: int | None = None,
                  month: str = ""):
    fy = year or current_fiscal_year()
    m = _valid_month(month)
    scope, open_by_fund, receipts, payments = _cashbook_fund_data(db, fy, account, m)
    path = build_cash_book_fund_xlsx(fy, scope, open_by_fund, receipts, payments,
                                     period_label=_fy_month_range(fy, m)[2] if m else "")
    return serve_generated(path, _XLSX)


def _ledger_data(db, aid, fy):
    a = db.get(FinanceAccount, aid)
    if not a:
        return None, 0.0, []
    opening = opening_for(a, fy)
    txns = [t for t in a.txns if t.fiscal_year == fy]
    rows, _totals = _build_book_rows(txns, opening, ledger=True)
    return a, opening, rows


@router.get("/finance/accounts/{aid}/ledger.docx")
def ledger_docx(aid: int, db: Session = Depends(get_db), year: int | None = None):
    fy = year or current_fiscal_year()
    a, opening, rows = _ledger_data(db, aid, fy)
    if not a:
        return RedirectResponse("/finance/accounts", status_code=303)
    path = render_general_ledger(get_school(db), a, fy, rows, opening)
    return serve_generated(path, _DOCX)


@router.get("/finance/accounts/{aid}/ledger.xlsx")
def ledger_xlsx(aid: int, db: Session = Depends(get_db), year: int | None = None):
    fy = year or current_fiscal_year()
    a, opening, rows = _ledger_data(db, aid, fy)
    if not a:
        return RedirectResponse("/finance/accounts", status_code=303)
    path = build_ledger_xlsx(a, fy, rows, opening)
    return serve_generated(path, _XLSX)


# ---------------- ศูนย์รายงานแบบ สตง. ----------------
@router.get("/finance/audit", response_class=HTMLResponse)
def audit_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    fy = year or current_fiscal_year()
    accounts = db.query(FinanceAccount).order_by(FinanceAccount.name).all()
    return templates.TemplateResponse("finance_audit.html", {
        "request": request, "school": get_school(db), "fiscal_year": fy,
        "years": _finance_years(db, fy), "accounts": accounts,
        "today_be": be_date_input(datetime.now()),
    })


@router.get("/finance/report.xlsx")
def report_xlsx(db: Session = Depends(get_db), year: int | None = None):
    fy = year or current_fiscal_year()
    accounts = db.query(FinanceAccount).order_by(FinanceAccount.name).all()
    txns = db.query(FinanceTxn).filter_by(fiscal_year=fy).all()
    path = export_finance_report(accounts, txns, fy)
    return serve_generated(path, _XLSX)


# ---------------- นำเข้า Excel ----------------
@router.get("/finance/import", response_class=HTMLResponse)
def finance_import_page(request: Request, imported: str | None = None, import_err: str | None = None):
    lines = []
    if imported and imported != "none":
        for part in imported.split(","):
            if ":" in part:
                sheet, n = part.split(":", 1)
                lines.append(f"{sheet}: เพิ่ม {n} รายการ")
    err = {"type": "ไฟล์ต้องเป็น .xlsx เท่านั้น",
           "read": "อ่านไฟล์ไม่สำเร็จ ตรวจสอบว่าใช้เทมเพลตที่ถูกต้อง",
           "expired": "ไฟล์ที่รอยืนยันหมดอายุแล้ว กรุณาอัปโหลดใหม่"}.get(import_err)
    return templates.TemplateResponse("finance_import.html", {
        "request": request, "import_lines": lines, "import_err": err, "plan": None,
    })


@router.get("/finance/template.xlsx")
def finance_template():
    path = build_finance_template()
    return serve_generated(path, _XLSX)


def _fin_import_path(token):
    """ไฟล์ที่อัปโหลดรอยืนยัน เก็บแยกตามโรงเรียน (ชื่อไฟล์มีเลขโรงเรียน กันใช้ข้ามโรงเรียน)"""
    import re, tempfile
    from app.tenancy import current_school_id
    if not re.fullmatch(r"[0-9a-f]{32}", token or ""):
        return None
    return Path(tempfile.gettempdir()) / f"ddoc_finimport_{current_school_id.get()}_{token}.xlsx"


@router.post("/finance/import")
async def finance_import(request: Request, db: Session = Depends(get_db), file: UploadFile = File(...)):
    """ขั้นที่ 1: อ่านไฟล์แล้วแสดงหน้าตรวจ (ยังไม่บันทึก)"""
    from uuid import uuid4
    from app.services.finance_io import parse_finance_workbook
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        return RedirectResponse("/finance/import?import_err=type", status_code=303)
    content = await file.read()
    try:
        plan = parse_finance_workbook(content, db)
    except Exception:
        return RedirectResponse("/finance/import?import_err=read", status_code=303)
    token = uuid4().hex
    _fin_import_path(token).write_bytes(content)
    return templates.TemplateResponse("finance_import.html", {
        "request": request, "import_lines": [], "import_err": None, "plan": plan, "token": token,
        "filename": file.filename})


@router.post("/finance/import/confirm")
def finance_import_confirm(db: Session = Depends(get_db), token: str = Form("")):
    """ขั้นที่ 2: ตรวจไฟล์เดิมซ้ำอีกครั้ง (ข้อมูลอาจเปลี่ยนระหว่างรอ) แล้วบันทึกเฉพาะแถวที่ผ่าน"""
    from app.services.finance_io import parse_finance_workbook, apply_finance_import
    path = _fin_import_path(token)
    if not path or not path.exists():
        return RedirectResponse("/finance/import?import_err=expired", status_code=303)
    try:
        summary = apply_finance_import(parse_finance_workbook(path.read_bytes(), db), db)
    finally:
        path.unlink(missing_ok=True)
    q = ",".join(f"{k}:{v}" for k, v in summary.items()) or "none"
    return RedirectResponse(f"/finance/import?imported={q}", status_code=303)


# ==================== เงินยืม · เช็ค · กระทบยอด · 50 ทวิ · ไตรมาส ====================
def _fin_accounts(db):
    return db.query(FinanceAccount).order_by(FinanceAccount.name).all()


def _fin_persons(db):
    """รายชื่อบุคลากร (ใช้เลือกผู้ยืมในหน้าเงินยืม)"""
    from app.models import Person
    return db.query(Person).filter_by(active=True).order_by(Person.name).all()


# ---------------- ใบสำคัญรับเงิน (พิมพ์จากทะเบียนใบเสร็จ) ----------------
@router.get("/finance/receipts/{rid}/voucher")
def receipt_voucher_doc(rid: int, db: Session = Depends(get_db)):
    """พิมพ์ใบสำคัญรับเงินจากรายการในทะเบียนใบเสร็จ"""
    from app.services.receipt_voucher import render_receipt_voucher
    r = db.get(Receipt, rid)
    if not r:
        return RedirectResponse("/finance/receipts", status_code=303)
    path = render_receipt_voucher(
        get_school(db), payee=r.party or "", payee_address="",
        items=[((r.note or "").strip() or f"รับเงินตามใบเสร็จเลขที่ {r.receipt_no or '-'}",
                 float(r.amount or 0))],
        total=float(r.amount or 0), date=r.date,
        subject=f"ใบสำคัญรับเงิน_{r.receipt_no or r.id}")
    return serve_generated(path, _DOCX)


# ---------------- เงินยืม (สัญญาแบบ 8500 + ทะเบียนคุมลูกหนี้) ----------------
# ==================== นำส่งเงินรายได้แผ่นดิน ====================
@router.get("/finance/revenue", response_class=HTMLResponse)
def revenue_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    """เงินรายได้แผ่นดินค้างนำส่ง + ทำเรื่องนำส่ง (บันทึก/หนังสือนำส่ง/ใบแจ้งการชำระเงิน) + รายงานประจำเดือน"""
    from app.models import RevenueRemit
    from app.services import revenue_remit as rr
    fy = year or current_fiscal_year()
    school = get_school(db)
    now = datetime.now()
    remits = (db.query(RevenueRemit).filter_by(fiscal_year=fy)
              .order_by(RevenueRemit.date.desc(), RevenueRemit.id.desc()).all())
    from app.services import approval as ap
    ap_rev = {r.id: ap.state(db, "revenue", r.id, r) for r in remits} if ap.enabled(db) else None
    return templates.TemplateResponse("finance_revenue.html", {
        "ap_rev": ap_rev,
        "request": request, "school": school, "fiscal_year": fy, "years": _finance_years(db, fy),
        "summary": rr.summary(db), "types": rr.TYPES, "methods": rr.METHODS, "names": rr.NAMES,
        "defaults": rr.defaults(db, school), "limit": rr.CASH_LIMIT,
        "remits": remits,
        "today_be": be_date_input(now), "this_month": f"{now.year + 543}-{now.month:02d}",
        "msg": request.query_params.get("msg", ""), "err": request.query_params.get("err", ""),
    })


@router.post("/finance/revenue")
def revenue_create(db: Session = Depends(get_db), account_id: int = Form(0), rtype: str = Form(""),
                   amount: str = Form(""), date: str = Form(""), memo_no: str = Form(""), letter_no: str = Form(""),
                   send_to: str = Form(""), company_code: str = Form(""), ref1: str = Form(""), ref2: str = Form(""),
                   method: str = Form("เงินสด"), payer: str = Form(""), phone: str = Form(""), note: str = Form(""), staff_selection: str | None = Form(None)):
    from urllib.parse import quote
    from app.services import revenue_remit as rr
    d = parse_be_date(date)
    try:
        r = rr.create(db, account_id=account_id, rtype=rtype, amount=_to_float(amount, 0.0), date=d,
                      memo_no=memo_no, letter_no=letter_no, send_to=send_to, company_code=company_code,
                      ref1=ref1, ref2=ref2, method=method if method in rr.METHODS else "เงินสด",
                      payer=payer, phone=phone, note=note)
        staff.apply(db, r, staff_selection)
        db.commit()
    except ValueError as e:
        db.rollback()
        return RedirectResponse(f"/finance/revenue?err={quote(str(e))}#remit-form", status_code=303)
    return RedirectResponse(f"/finance/revenue?year={r.fiscal_year}&msg=saved#remit-{r.id}", status_code=303)


@router.post("/finance/revenue/{rid}/delete")
def revenue_delete(rid: int, db: Session = Depends(get_db)):
    from app.models import RevenueRemit
    from app.services import revenue_remit as rr
    r = db.get(RevenueRemit, rid)
    fy = r.fiscal_year if r else current_fiscal_year()
    if r:
        rr.delete(db, r)
        db.commit()
    return RedirectResponse(f"/finance/revenue?year={fy}&msg=deleted", status_code=303)


@router.get("/finance/revenue/{rid}/{which}.docx")
def revenue_doc(rid: int, which: str, db: Session = Depends(get_db)):
    from app.models import RevenueRemit
    from app.services import revenue_remit as rr
    r = db.get(RevenueRemit, rid)
    if not r or which not in list(rr.RENDERERS) + ["all"]:
        return RedirectResponse("/finance/revenue", status_code=303)
    return serve_generated(revenue_stamped(db, r, which), _DOCX)


def revenue_stamped(db, r, which):
    """สร้างเอกสารนำส่งรายได้แผ่นดิน + แปะลายเซ็น ผอ. ถ้าอนุมัติแล้ว (services/approval.py)"""
    from app.services import revenue_remit as rr
    from app.services.approval import stamp_current
    path = rr.render(get_school(db), r, which)
    sc = staff.school_for(r, get_school(db))
    stamp_current("revenue", r.id, path, (sc.director_name or "") if sc else "", tick=("อนุมัติ",))
    return path


@router.get("/finance/revenue/{rid}/open")
def revenue_open(rid: int, db: Session = Depends(get_db)):
    """ลิงก์จากกล่องรออนุมัติ: เปิดหน้าปีงบของรายการนี้แล้วเลื่อนไปที่แถว"""
    from app.models import RevenueRemit
    r = db.get(RevenueRemit, rid)
    if not r:
        return RedirectResponse("/finance/revenue", status_code=303)
    return RedirectResponse(f"/finance/revenue?year={r.fiscal_year}#remit-{rid}", status_code=303)


@router.get("/finance/revenue/report.docx")
def revenue_month_report(db: Session = Depends(get_db), month: str = "", m: int = 0, y: int = 0):
    """รายงานการรับและนำส่งเงินรายได้แผ่นดินประจำเดือน (m = เดือน, y = ปี พ.ศ. หรือ month = ปปปป-ดด)"""
    from app.services import revenue_remit as rr
    try:
        if not (m and y):
            y, m = (int(x) for x in month.split("-"))
        if y > 2400:
            y -= 543
        if not 1 <= m <= 12:
            raise ValueError
    except ValueError:
        now = datetime.now(); y, m = now.year, now.month
    return serve_generated(rr.render_month_report(db, get_school(db), y, m), _DOCX)


@router.get("/finance/loans", response_class=HTMLResponse)
def loans_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    fy = year or current_fiscal_year()
    from app.services.dashboard_tasks import loan_state
    from app.thai_utils import thai_today
    attention = request.query_params.get('attention')
    query = db.query(MoneyLoan)
    if attention not in ('overdue', 'soon', 'undated'):
        query = query.filter_by(fiscal_year=fy)
    loans = query.order_by(MoneyLoan.due_date, MoneyLoan.id).all()
    if attention in ('overdue', 'soon', 'undated'):
        today = thai_today()
        loans = [loan for loan in loans if loan_state(loan, today)[0] == attention]
    rows = []
    projects = {p.id: p for p in _plan_projects(db, fy)}
    from app.models import ProjectActivity
    acts = {a.id: a for a in db.query(ProjectActivity)}
    for ln in loans:
        paid = sum(float(r.amount or 0) for r in (ln.returns or []))
        out_txn = db.query(FinanceTxn).filter(FinanceTxn.loan_id == ln.id, FinanceTxn.loan_return_id.is_(None)).first()
        rows.append({"o": ln, "paid": paid, "left": float(ln.amount or 0) - paid,
                     "out": float(out_txn.amount or 0) if out_txn else 0.0, "out_set": bool(out_txn),
                     "project": projects.get(ln.project_id), "activity": acts.get(ln.activity_id),
                     "ap": _ap_state(db, "loan", ln.id, ln)})
    from app.routers.budget_request import br_source
    src = br_source(db, request.query_params.get("br"), request.query_params.get("br_m") or "")
    br = dict(req=src[0], m=src[1], pre=src[2]) if src and src[1] == "ยืมเงิน" else None
    pre_pj = br["req"].project_id if br else _to_int(request.query_params.get("project"), 0)
    pre_pj = pre_pj if pre_pj in projects else 0
    return templates.TemplateResponse("finance_loans.html", {
        "request": request, "school": get_school(db), "fiscal_year": fy,
        "years": _finance_years(db, fy), "rows": rows,
        "accounts": _fin_accounts(db), "today_be": be_date_input(datetime.now()), "now_dt": datetime.now(),
        "persons": _fin_persons(db), "items_map": _items_tree_map(db, fy),
        "projects": list(projects.values()), "pj_acts": activity_maps(db),
        "pre_project": pre_pj,
        "pre_activity": valid_activity(db, br["req"].activity_id if br else request.query_params.get("activity"), pre_pj) or "",
        "br": br,
    })


@router.post("/finance/loans")
async def loan_add(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    fy = _to_int(form.get("fiscal_year"), current_fiscal_year())
    borrow_date = parse_be_date(form.get("date"))
    receive_date = parse_be_date(form.get("receive_date"))
    within_days = max(1, _to_int(form.get("within_days"), 15))
    # Match the contract: count from receipt of the money, falling back to borrowing date.
    base_date = receive_date or borrow_date
    due_date = base_date + timedelta(days=within_days) if base_date else None
    ln = MoneyLoan(
        fiscal_year=fy, contract_no=(form.get("contract_no") or "").strip(),
        date=borrow_date, receive_date=receive_date,
        due_date=due_date,
        borrower=(form.get("borrower") or "").strip(),
        position=(form.get("position") or "").strip(),
        submit_to=(form.get("submit_to") or "").strip(),
        fund_from=(form.get("fund_from") or "").strip(),
        purpose=(form.get("purpose") or "").strip(),
        amount=_to_float(form.get("amount"), 0.0),
        within_days=within_days,
        account_id=_to_int(form.get("account_id"), 0) or None,
        note=(form.get("note") or "").strip())
    from app.models import AccountItem as _AI
    _it = db.get(_AI, _to_int(form.get("item_id"), 0) or 0)   # หมวดต้องอยู่บัญชีและปีงบเดียวกัน
    ln.item_id = _it.id if _it and ln.account_id and (_it.account_id, _it.fiscal_year) == (ln.account_id, fy) else None
    from app.services.project_activity import valid_activity as _valid_activity
    ln.project_id = _to_int(form.get("project_id"), 0) or None
    ln.activity_id = _valid_activity(db, form.get("activity_id"), ln.project_id)
    staff.apply(db, ln, form.get("staff_selection"))
    db.add(ln); db.flush()
    from app.routers.budget_request import link_from_form
    from app.models import BudgetRequest
    breq = db.get(BudgetRequest, _to_int(form.get("from_br"), 0))
    if breq and form.get("from_br_m") == "ยืมเงิน":
        import json as _json
        from app.services import budget_request as _brs
        ln.items = _json.dumps([{"name": x.name, "amount": x.amount} for x in _brs.pending_lines(breq, "ยืมเงิน", db)], ensure_ascii=False)
    rid = link_from_form(db, form, ln.id)
    db.commit()
    if rid:
        return RedirectResponse(f"/budget-requests/{rid}?linked=1", status_code=303)
    return RedirectResponse(f"/finance/loans?year={fy}", status_code=303)


@router.post("/finance/loans/{lid}/project")
async def loan_set_project(lid: int, request: Request, db: Session = Depends(get_db)):
    """ผูก/เปลี่ยนโครงการและกิจกรรมของสัญญายืมเงิน (งบโครงการนับตามใบสำคัญที่ส่งใช้)"""
    form = await request.form()
    ln = db.get(MoneyLoan, lid)
    if ln:
        ln.project_id = _to_int(form.get("project_id"), 0) or None
        ln.activity_id = valid_activity(db, form.get("activity_id"), ln.project_id)
        db.commit()
    return RedirectResponse(f"/finance/loans?year={ln.fiscal_year if ln else ''}#loan-{lid}", status_code=303)


@router.post("/finance/loans/{lid}/return")
async def loan_return_add(lid: int, request: Request, db: Session = Depends(get_db)):
    """บันทึกการส่งใช้เงินยืม (เงินสดหรือใบสำคัญ)"""
    form = await request.form()
    payments.lock(db)
    ln = db.get(MoneyLoan, lid)
    if ln:
        try:
            # ฟอร์มใหม่: ใบสำคัญ + เงินสดคืน ในครั้งเดียว (แยกเป็น 2 รายการตามแบบ 8500)
            if 'voucher_amount' in form or 'cash_amount' in form:
                parts = [('ใบสำคัญ', round(_to_float(form.get('voucher_amount'), 0), 2)),
                         ('เงินสด', round(_to_float(form.get('cash_amount'), 0), 2))]
                parts = [(k, a) for k, a in parts if a]
                if not parts:
                    raise ValueError('กรอกยอดใบสำคัญหรือเงินสดคืนอย่างน้อย 1 ช่อง')
            else:
                kind = (form.get('kind') or '').strip()
                if kind not in ('เงินสด', 'ใบสำคัญ'):
                    raise ValueError('เลือกส่งใช้เป็นเงินสดหรือใบสำคัญ')
                parts = [(kind, _to_float(form.get('amount'), 0))]
            for _, a in parts:
                payments.validate_amount(a)
            total = sum(a for _, a in parts)
            if round(sum(r.amount or 0 for r in ln.returns) + total - ln.amount, 2) > 0:
                raise ValueError('ยอดส่งใช้รวมเกินจำนวนเงินยืม')
            date = parse_be_date(form.get('date'))
            if not date:
                raise ValueError('กรุณาระบุวันที่ส่งใช้')
            for k, a in parts:
                db.add(LoanReturn(loan_id=lid, date=date, kind=k, amount=a,
                    receipt_no=(form.get('receipt_no') or '').strip(), note=(form.get('note') or '').strip()))
            db.commit()
            if any(k == 'เงินสด' for k, _ in parts):
                return RedirectResponse(f"/finance/loans/{lid}/money?message={quote('บันทึกส่งใช้แล้ว ลงรับคืนเงินสดเข้าทะเบียนคุมเงินต่อได้ที่หน้านี้')}", status_code=303)
            return RedirectResponse(f"/finance/loans?year={ln.fiscal_year}#loan-{lid}", status_code=303)
        except ValueError as exc:
            db.rollback()
            return RedirectResponse(f"/finance/loans/{lid}/money?message={quote(str(exc))}", status_code=303)
    return RedirectResponse(f"/finance/loans/{lid}/money", status_code=303)


@router.post("/finance/loans/{lid}/delete")
def loan_delete(lid: int, db: Session = Depends(get_db)):
    payments.lock(db)
    if db.query(FinanceTxn).filter_by(loan_id=lid).first():
        return RedirectResponse(f"/finance/loans/{lid}/money?message={quote('ยังลบสัญญาไม่ได้ เพราะมีรายการเงินจริงเชื่อมอยู่ กรุณาตรวจและยกเลิกการเชื่อมก่อน')}", status_code=303)
    ln = db.get(MoneyLoan, lid)
    fy = ln.fiscal_year if ln else current_fiscal_year()
    if ln:
        db.delete(ln); db.commit()
    return RedirectResponse(f"/finance/loans?year={fy}", status_code=303)


@router.get("/finance/loans/{lid}/money", response_class=HTMLResponse)
def loan_money_page(lid: int, request: Request, db: Session = Depends(get_db)):
    from app.services import loan_money as lm
    loan = db.get(MoneyLoan, lid)
    if not loan:
        return RedirectResponse('/finance/loans', status_code=303)
    entries = []
    for ret in [None] + list(loan.returns):
        rid = ret.id if ret else 0
        err = ''
        try:
            _, amount, date, fy, kind = lm.details(db, loan, rid)
        except ValueError as exc:
            amount, date, fy, kind = (ret.amount if ret else loan.amount), (ret.date if ret else loan.receive_date), loan.fiscal_year, ('in' if ret else 'out')
            err = str(exc)
        txns = db.query(FinanceTxn).filter_by(fiscal_year=fy, kind=kind, loan_id=None, disburse_id=None).order_by(FinanceTxn.date.desc()).all()
        txns = [t for t in txns if lm.eligible(db,t,t.account_id,amount,fy,kind,t.item_id)] if not err else []
        entries.append(dict(rid=rid, ret=ret, amount=amount, date=date, fy=fy, error=err,
                            txn=lm.linked(db,lid,rid), candidates=txns))
    return templates.TemplateResponse('loan_money.html', dict(request=request, loan=loan, entries=entries,
        accounts=_fin_accounts(db), items_maps={e['fy']: _items_tree_map(db, e['fy']) for e in entries}))


@router.post('/finance/loans/{lid}/money/{rid}')
async def loan_money_record(lid: int, rid: int, request: Request, db: Session = Depends(get_db)):
    from app.services import loan_money as lm
    form = await request.form()
    try:
        if form.get('mode') == 'unlink':
            lm.unlink(db,lid,rid)
            message = 'ยกเลิกการเชื่อมแล้ว รายการเงินจริงยังอยู่ หากต้องการยกเลิกเงินจริงให้ตรวจและลบในหน้ารับ–จ่าย'
        else:
            lm.record(db,lid,rid,form.get('mode'),_to_int(form.get('account_id'),0),
                      _to_int(form.get('item_id'),0) or None,_to_int(form.get('txn_id'),0))
            message = 'บันทึกการเชื่อมทะเบียนคุมเงินแล้ว'
        db.commit()
    except ValueError as exc:
        db.rollback()
        message = str(exc)
    return RedirectResponse(f'/finance/loans/{lid}/money?message={quote(message)}', status_code=303)


@router.get("/finance/loans/{lid}/contract.docx")
def loan_contract_doc(lid: int, db: Session = Depends(get_db)):
    from app.services.finance_forms_doc import render_loan_contract
    ln = db.get(MoneyLoan, lid)
    if not ln:
        return RedirectResponse("/finance/loans", status_code=303)
    return serve_generated(render_loan_contract(get_school(db), ln), _DOCX)


@router.get("/finance/loans/{lid}/returns.docx")
def loan_returns_doc(lid: int, db: Session = Depends(get_db)):
    from app.services.finance_forms_doc import render_loan_returns
    ln = db.get(MoneyLoan, lid)
    if not ln or not ln.returns:
        return RedirectResponse("/finance/loans", status_code=303)
    return serve_generated(render_loan_returns(get_school(db), ln), _DOCX)


@router.get("/finance/loans/register.docx")
def loan_register_doc(request: Request, db: Session = Depends(get_db),
                      year: int | None = None):
    from app.services.finance_forms_doc import render_loan_register
    fy = year or current_fiscal_year()
    from app.services.dashboard_tasks import loan_state
    from app.thai_utils import thai_today
    attention = request.query_params.get('attention')
    query = db.query(MoneyLoan)
    if attention not in ('overdue', 'soon', 'undated'):
        query = query.filter_by(fiscal_year=fy)
    loans = query.order_by(MoneyLoan.due_date, MoneyLoan.id).all()
    if attention in ('overdue', 'soon', 'undated'):
        today = thai_today()
        loans = [loan for loan in loans if loan_state(loan, today)[0] == attention]
    return serve_generated(render_loan_register(get_school(db), fy, loans), _DOCX)


# ---------------- ทะเบียนคุมการจ่ายเช็ค ----------------
@router.get("/finance/checks", response_class=HTMLResponse)
def checks_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    fy = year or current_fiscal_year()
    rows = (db.query(CheckPayment).filter_by(fiscal_year=fy)
            .order_by(CheckPayment.date, CheckPayment.id).all())
    from app.services.check_money import candidates
    choices = {c.id: candidates(db,c) for c in rows}
    return templates.TemplateResponse("finance_checks.html", {
        "request": request, "school": get_school(db), "fiscal_year": fy,
        "years": _finance_years(db, fy), "rows": rows, "choices": choices, "accounts": _fin_accounts(db),
        "today_be": be_date_input(datetime.now()), "open_txns": _check_open_txns(db, fy),
    })


def _check_open_txns(db, fy):
    """รายการจ่ายในทะเบียนคุมเงินที่ยังไม่ผูกเช็ค/โอน (ให้เลือกตอนบันทึกวิธีจ่าย ระบบเติมยอด/วันที่/บัญชีให้)"""
    from app.models import LunchLedger
    used = {t for (t,) in db.query(CheckPayment.txn_id).filter(CheckPayment.txn_id.isnot(None))}
    lunch = {t for (t,) in db.query(LunchLedger.finance_txn_id).filter(LunchLedger.finance_txn_id.isnot(None))}
    out = []
    for t in (db.query(FinanceTxn).filter(FinanceTxn.fiscal_year == fy, FinanceTxn.kind == "out")
              .order_by(FinanceTxn.date.desc(), FinanceTxn.id.desc()).limit(300)):
        if t.id in used or t.id in lunch or not t.date or (t.amount or 0) <= 0:
            continue
        out.append({"id": t.id, "date": be_date_input(t.date), "date_th": thai_date(t.date), "amount": round(t.amount, 2),
                    "account_id": t.account_id, "label": (t.note or t.category or t.ref or "").strip()[:60], "ref": t.ref or ""})
    return out


@router.post("/finance/checks")
async def check_add(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    fy = _to_int(form.get("fiscal_year"), current_fiscal_year())
    db.add(CheckPayment(
        fiscal_year=fy, date=parse_be_date(form.get("date")),
        pay_method=(form.get("pay_method") or "โอน").strip(),
        check_no=(form.get("check_no") or "").strip(), bank=(form.get("bank") or "").strip(),
        payee=(form.get("payee") or "").strip(), amount=_to_float(form.get("amount"), 0.0),
        purpose=(form.get("purpose") or "").strip(),
        account_id=_to_int(form.get("account_id"), 0) or None,
        note=(form.get("note") or "").strip()))
    db.flush()
    msg = ""
    tid = _to_int(form.get("txn_id"), 0)
    if tid:
        from app.services.check_money import eligible
        c = db.query(CheckPayment).order_by(CheckPayment.id.desc()).first()
        if eligible(db, c, db.get(FinanceTxn, tid)):
            c.txn_id = tid
            msg = "บันทึกวิธีจ่ายและเชื่อมรายการเดิมแล้ว ยอดเงินไม่ถูกตัดเพิ่ม"
        else:
            msg = "บันทึกวิธีจ่ายแล้ว แต่เชื่อมรายการไม่ได้ ยอด บัญชี และวันที่ต้องตรงกับรายการจ่ายเดิม"
    db.commit()
    return RedirectResponse(f"/finance/checks?year={fy}" + (f"&message={quote(msg)}" if msg else ""), status_code=303)


@router.post('/finance/checks/{cid}/link')
def check_link(cid: int, db: Session = Depends(get_db), txn_id: int = Form(0), mode: str = Form('link')):
    from app.services.check_money import eligible
    payments.lock(db)
    c = db.get(CheckPayment,cid)
    if not c:
        return RedirectResponse('/finance/checks',status_code=303)
    if mode == 'unlink':
        c.txn_id = None
        message = 'ยกเลิกการเชื่อมแล้ว รายการเงินจริงยังอยู่'
    elif c.txn_id:
        message = 'รายการนี้เชื่อมไว้แล้ว ไม่ได้สร้างรายการจ่ายเพิ่ม'
    elif eligible(db,c,db.get(FinanceTxn,txn_id)):
        c.txn_id = txn_id
        message = 'เชื่อมรายการจ่ายเดิมแล้ว ยอดเงินไม่ถูกตัดเพิ่ม'
    else:
        message = 'เลือกยอด บัญชี ปี และวันที่ตรงกัน รายการต้องไม่เชื่อมเช็ค/โอนอื่น และไม่ใช่รายการอัตโนมัติจากอาหารกลางวัน'
    db.commit()
    return RedirectResponse(f'/finance/checks?year={c.fiscal_year}&message={quote(message)}',status_code=303)


@router.post("/finance/checks/{cid}/toggle")
def check_toggle(cid: int, db: Session = Depends(get_db),
                 date: str = Form("", alias="cleared_date")):
    """สลับสถานะ 'เงินออกจากบัญชีแล้ว' พร้อมวันที่เงินออกจริง

    วันที่นี้ทำให้ย้อนไปทำงบกระทบยอดของเดือนก่อนได้ถูกต้อง เช็คที่เพิ่งขึ้นเงิน
    เดือนนี้ต้องยังนับเป็นรายการคงค้างของเดือนที่แล้ว ไม่ใช่หายไปทั้งแถว
    """
    ck = db.get(CheckPayment, cid)
    fy = ck.fiscal_year if ck else current_fiscal_year()
    if ck:
        ck.cleared = not bool(ck.cleared)
        ck.cleared_date = (parse_be_date(date) or datetime.now()) if ck.cleared else None
        db.commit()
    return RedirectResponse(f"/finance/checks?year={fy}", status_code=303)


@router.post("/finance/checks/{cid}/delete")
def check_delete(cid: int, db: Session = Depends(get_db)):
    ck = db.get(CheckPayment, cid)
    fy = ck.fiscal_year if ck else current_fiscal_year()
    if ck:
        db.delete(ck); db.commit()
    return RedirectResponse(f"/finance/checks?year={fy}", status_code=303)


@router.get("/finance/checks/register.docx")
def check_register_doc(db: Session = Depends(get_db), year: int | None = None):
    from app.services.finance_forms_doc import render_check_register
    fy = year or current_fiscal_year()
    rows = (db.query(CheckPayment).filter_by(fiscal_year=fy)
            .order_by(CheckPayment.date, CheckPayment.id).all())
    return serve_generated(render_check_register(get_school(db), fy, rows), _DOCX)


# ---------------- งบกระทบยอดเงินฝากธนาคาร ----------------
def _book_balance(db, fy, account_id, upto=None):
    """ยอดคงเหลือตามบัญชีของโรงเรียน = ยอดยกมาของปีงบนั้น + รับ - จ่าย

    upto = ตัดยอด ณ วันที่ (กระทบยอดสิ้นเดือนไหน ต้องใช้ยอดถึงวันนั้น
    ไม่ใช่ยอดทั้งปีที่รวมเดือนถัด ๆ ไปที่ลงบัญชีไปแล้ว)
    รายการที่ไม่มีวันที่ถือว่าอยู่ในช่วงเสมอ จะได้ไม่หายไปเงียบ ๆ
    """
    acc = db.get(FinanceAccount, account_id) if account_id else None
    if not acc:
        return 0.0
    bal = opening_for(acc, fy)      # ยอดยกมาของปีงบนั้น ไม่ใช่ยอดตั้งต้นของบัญชี
    for t in db.query(FinanceTxn).filter_by(account_id=acc.id, fiscal_year=fy).all():
        if upto is not None and t.date is not None and t.date.date() > upto.date():
            continue
        bal += float(t.amount or 0) if t.kind == "in" else -float(t.amount or 0)
    return round(bal, 2)


def _recon_rows(db, fy, account_id):
    """งบกระทบยอดที่ทำไว้ เฉพาะบัญชีที่กำลังดู ไม่ปนบัญชีอื่น"""
    q = db.query(BankRecon).filter_by(fiscal_year=fy)
    if account_id:
        q = q.filter(BankRecon.account_id == account_id)
    return q.order_by(BankRecon.as_of.desc(), BankRecon.id.desc()).all()


def _outstanding_checks(db, fy, account_id, as_of=None):
    """รายการจ่ายที่เงินยังไม่ออก -> (ของบัญชีนี้, ที่ยังไม่ได้ระบุบัญชี)

    ของเดิมถือว่ารายการที่ไม่ระบุบัญชีเป็นของบัญชีที่กำลังดู ทำให้โรงเรียน
    ที่มีหลายบัญชีเอายอดเดียวกันไปหักซ้ำทุกบัญชี · แยกออกมาเตือนให้ไประบุบัญชีแทน

    as_of = ตัดสิน ณ วันที่ทำงบ รายการที่เงินออกหลังวันนั้น ยังถือว่าคงค้างอยู่
    ติ๊กแล้วแต่ไม่มีวันที่ = ข้อมูลเก่าก่อนมีช่องนี้ ถือว่าออกไปแล้วตั้งแต่ต้น
    """
    def still_out(c):
        if c.pay_method == 'เงินสด' or (as_of and c.date and c.date.date() > as_of.date()):
            return False
        if not c.cleared:
            return True
        return bool(as_of and c.cleared_date and c.cleared_date.date() > as_of.date())

    rows = [c for c in db.query(CheckPayment).filter_by(fiscal_year=fy)
            .order_by(CheckPayment.date).all() if still_out(c)]
    mine = [c for c in rows if account_id and c.account_id == account_id]
    loose = [c for c in rows if not c.account_id]
    return mine, loose


@router.get("/finance/bank-recon", response_class=HTMLResponse)
def bank_recon_page(request: Request, db: Session = Depends(get_db),
                    year: int | None = None, account_id: int = 0):
    fy = year or current_fiscal_year()
    accounts = _fin_accounts(db)
    aid = account_id or (accounts[0].id if accounts else 0)
    outstanding, loose = _outstanding_checks(db, fy, aid)
    # ยอดตามบัญชีรายวัน ให้หน้าจอขยับตามวันที่ที่เลือกได้เองโดยไม่ต้องโหลดใหม่
    daily, run = {}, opening_for(db.get(FinanceAccount, aid), fy) if aid else 0.0
    if aid:
        txns = sorted(db.query(FinanceTxn).filter_by(account_id=aid, fiscal_year=fy).all(),
                      key=lambda t: (t.date or datetime.min))
        for t in txns:
            run += float(t.amount or 0) if t.kind == "in" else -float(t.amount or 0)
            if t.date:
                daily[t.date.strftime("%Y-%m-%d")] = round(run, 2)
    return templates.TemplateResponse("finance_bank_recon.html", {
        "request": request, "school": get_school(db), "fiscal_year": fy,
        "years": _finance_years(db, fy),
        "rows": [(r, recon_sides(r)) for r in _recon_rows(db, fy, aid)],
        "accounts": accounts,
        "account_id": aid, "today_be": be_date_input(datetime.now()),
        "book_balance": _book_balance(db, fy, aid),
        "opening": opening_for(db.get(FinanceAccount, aid), fy) if aid else 0.0,
        "daily_balance": daily,
        "months": sorted(_MONTH_NAME.items()),
        "this_month": datetime.now().month,
        "this_year_be": datetime.now().year + 543,
        "outstanding": outstanding, "loose_checks": loose,
        "unlinked_checks": db.query(CheckPayment).filter(CheckPayment.fiscal_year==fy,
            CheckPayment.account_id==aid, CheckPayment.pay_method!='เงินสด', CheckPayment.txn_id.is_(None)).count(),
        "outstanding_sum": sum(float(c.amount or 0) for c in outstanding),
        # ให้หน้าจอคิดรายการคงค้าง ณ วันที่ที่เลือกได้เอง ไม่ต้องโหลดหน้าใหม่
        "check_data": [{"amount": float(c.amount or 0), "cleared": bool(c.cleared),
                        "cleared_on": c.cleared_date.strftime("%Y-%m-%d") if c.cleared_date else "",
                        "payee": c.payee or "", "no": c.check_no or "",
                        "on": c.date.strftime("%Y-%m-%d") if c.date else ""}
                       for c in db.query(CheckPayment).filter_by(fiscal_year=fy)
                       .order_by(CheckPayment.date).all() if c.account_id == aid and c.pay_method != "เงินสด"],
        # รายการรับจ่ายในทะเบียนคุม ใช้เทียบว่าผลต่างตรงกับรายการไหนพอดี
        "txn_data": [{"amount": float(t.amount or 0), "kind": t.kind,
                      "note": (t.note or t.ref or t.category or "")[:60],
                      "on": t.date.strftime("%Y-%m-%d") if t.date else ""}
                     for t in (db.query(FinanceTxn).filter_by(account_id=aid, fiscal_year=fy)
                               .order_by(FinanceTxn.date.desc()).limit(400).all() if aid else [])],
    })


@router.post("/finance/bank-recon")
async def bank_recon_add(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    fy = _to_int(form.get("fiscal_year"), current_fiscal_year())
    aid = _to_int(form.get("account_id"), 0) or None
    rec = BankRecon(
        fiscal_year=fy, account_id=aid, as_of=parse_be_date(form.get("as_of")),
        stmt_balance=_to_float(form.get("stmt_balance"), 0.0),
        in_transit=_to_float(form.get("in_transit"), 0.0),
        outstanding=_to_float(form.get("outstanding"), 0.0),
        bank_fee=_to_float(form.get("bank_fee"), 0.0),
        interest=_to_float(form.get("interest"), 0.0),
        other=_to_float(form.get("other"), 0.0),
        other_side=("book" if form.get("other_side") == "book" else "bank"),
        other_note=(form.get("other_note") or "").strip(),
        book_balance=_to_float(form.get("book_balance"), 0.0),
        note=(form.get("note") or "").strip())
    staff.apply(db, rec, form.get("staff_selection"))
    db.add(rec); db.commit()
    return RedirectResponse(f"/finance/bank-recon?year={fy}&account_id={aid or 0}",
                            status_code=303)


@router.post("/finance/bank-recon/{rid}/delete")
def bank_recon_delete(rid: int, db: Session = Depends(get_db)):
    rec = db.get(BankRecon, rid)
    fy = rec.fiscal_year if rec else current_fiscal_year()
    if rec:
        db.delete(rec); db.commit()
    return RedirectResponse(f"/finance/bank-recon?year={fy}", status_code=303)


def _last_active_day(db, fy, month_be, month):
    """วันสุดท้ายของเดือนที่มีการรับ-จ่ายเงินจริง (คู่มือ 2544 ให้ส่งรายงานของวันนั้น)

    ไม่ใช่วันสิ้นเดือนตามปฏิทิน เพราะบางเดือนวันสุดท้ายตรงกับวันหยุด
    ไม่มีรายการเคลื่อนไหวเลยทั้งเดือน ก็ใช้วันสิ้นเดือนไปก่อน
    """
    import calendar
    ce = month_be - 543
    last = datetime(ce, month, calendar.monthrange(ce, month)[1])
    rows = (db.query(FinanceTxn.date).filter(FinanceTxn.fiscal_year == fy)
            .filter(FinanceTxn.date >= datetime(ce, month, 1))
            .filter(FinanceTxn.date <= last).all())
    days = [r[0] for r in rows if r[0]]
    return max(days) if days else last


@router.get("/finance/bank-recon/monthly.docx")
def bank_recon_monthly(db: Session = Depends(get_db), year: int | None = None,
                       month_be: int | None = None, month: int | None = None):
    """ชุดส่งเขตประจำเดือน: งบกระทบยอดทุกบัญชี + รายงานเงินคงเหลือประจำวันของเดือนนั้น

    คู่มือการบัญชีหน่วยงานย่อยให้ส่งงบเทียบยอดพร้อมรายงานเงินคงเหลือ
    ของวันสุดท้ายที่มีการรับ-จ่ายในเดือนนั้น ให้ส่วนราชการผู้เบิก
    """
    from app.services.finance_forms_doc import render_bank_recon
    now = datetime.now()
    fy = year or current_fiscal_year()
    month = month or now.month
    month_be = month_be or (now.year + 543)
    as_of = _last_active_day(db, fy, month_be, month)
    school = get_school(db)

    # งบกระทบยอดของเดือนนี้ เอาฉบับล่าสุดของแต่ละบัญชี
    picked = {}
    for r in _recon_rows(db, fy, 0):
        if r.as_of and r.as_of.month == month and (r.as_of.year + 543) == month_be:
            picked.setdefault(r.account_id, r)
    doc = None
    for aid, rec in sorted(picked.items(), key=lambda kv: (kv[0] or 0)):
        if doc is None:
            from app.services.finance_forms_doc import _new
            doc = _new()
        acc = db.get(FinanceAccount, aid) if aid else None
        checks, _loose = _outstanding_checks(db, fy, rec.account_id, as_of=rec.as_of)
        render_bank_recon(school, rec, acc.name if acc else "", checks, doc=doc)

    accounts = db.query(FinanceAccount).order_by(FinanceAccount.id).all()
    rows, totals = _build_cash_rows(accounts, fy, as_of)
    if doc is None:                       # ยังไม่ได้ทำงบกระทบยอดเดือนนี้ ส่งแค่เงินคงเหลือ
        path = render_cash_report(school, rows, totals, as_of)
    else:
        render_cash_report(school, rows, totals, as_of, doc=doc)
        from app.services.finance_forms_doc import _save
        path = _save(doc, f"ชุดส่งเขต_{_MONTH_NAME.get(month, month)}_{month_be}")
    return serve_generated(path, _DOCX)


@router.get("/finance/bank-recon/{rid}.docx")
def bank_recon_doc(rid: int, db: Session = Depends(get_db)):
    from app.services.finance_forms_doc import render_bank_recon
    rec = db.get(BankRecon, rid)
    if not rec:
        return RedirectResponse("/finance/bank-recon", status_code=303)
    acc = db.get(FinanceAccount, rec.account_id) if rec.account_id else None
    # รายการคงค้าง ณ วันที่ของงบใบนี้ ไม่ใช่ ณ วันที่กดพิมพ์
    checks, _ = _outstanding_checks(db, rec.fiscal_year, rec.account_id, as_of=rec.as_of)
    return serve_generated(
        render_bank_recon(get_school(db), rec, acc.name if acc else "", checks), _DOCX)


# ---------------- หนังสือรับรองการหักภาษี ณ ที่จ่าย (50 ทวิ) ----------------
def _payee_vendor(db, memo):
    """ผู้ขายของบันทึกขอเบิก: ผู้ขายของเรื่องจัดซื้อที่ผูกไว้ ก่อน · ไม่มีก็หาจากชื่อผู้รับเงินในทะเบียนผู้ขาย"""
    from app.models import Procurement, Vendor
    if memo.procurement_id:
        p = db.get(Procurement, memo.procurement_id)
        if p and p.vendor:
            return p.vendor
    name = (memo.payee or "").strip()
    if not name:
        return None
    # ชื่อต้องตรงกันเป๊ะ - เว้นว่างให้เขียนเองดีกว่าดึงเลขภาษีของร้านอื่นมาผิดคน
    return db.query(Vendor).filter(Vendor.name == name).first()


@router.get("/finance/disburse/{mid}/wht.docx")
def wht_certificate_doc(mid: int, db: Session = Depends(get_db),
                        tax_id: str = "", address: str = "",
                        pay_type: str = "ค่าจ้างทำของ"):
    from app.services.finance_forms_doc import render_wht_certificate
    memo = db.get(DisburseMemo, mid)
    if not memo:
        return RedirectResponse("/finance/disburse", status_code=303)
    if (memo.wht or 0) <= 0:
        raise HTTPException(400, 'กรอกและบันทึกยอดภาษีหัก ณ ที่จ่ายก่อนออกหนังสือรับรอง')
    saved_certificate = db.query(WithholdingCertificate).filter_by(memo_id=mid).first()
    if saved_certificate and not tax_id and not address and pay_type == 'ค่าจ้างทำของ':
        from app.services.withholding import render
        return serve_generated(render(db,'memo',mid,get_school(db)), _DOCX)
    # ผู้ถูกหักภาษี: ดึงเลขผู้เสียภาษี/ที่อยู่จากทะเบียนผู้ขาย (ส่งค่าใน URL มาเองได้ทับ)
    v = _payee_vendor(db, memo)
    from app.models import Procurement
    proc = db.get(Procurement, memo.procurement_id) if memo.procurement_id else None
    path = render_wht_certificate(
        get_school(db), memo,
        ref_no=((proc.order_no or "").strip() if proc else "") or (memo.memo_no or ""),
        payee_tax_id=tax_id.strip() or ((v.tax_id or "").strip() if v else ""),
        payee_address=address.strip() or ((v.address or "").strip() if v else ""),
        pay_type=pay_type)
    return serve_generated(path, _DOCX)


# ---------------- รายงานผลการใช้จ่ายงบประมาณรายไตรมาส ----------------
_Q_MONTHS = {1: (10, 11, 12), 2: (1, 2, 3), 3: (4, 5, 6), 4: (7, 8, 9)}


def _quarter_rows(db, fy, quarter):
    """ยอดยกมา (ก่อนไตรมาส) · รับ/จ่ายในไตรมาส · คงเหลือ แยกตามบัญชี"""
    months = _Q_MONTHS.get(quarter, ())
    rows = []
    tot = {"opening": 0.0, "income": 0.0, "expense": 0.0, "balance": 0.0}
    for acc in _fin_accounts(db):
        # ต้องใช้ opening_for ไม่ใช่ acc.opening_balance ไม่งั้นปีที่ยกยอดมา
        # จะกลับไปใช้ยอดตั้งต้นตอนสร้างบัญชี (ยอดยกมาที่ยกไว้หายทั้งก้อน)
        opening = opening_for(acc, fy)
        inc = exp = 0.0
        for t in db.query(FinanceTxn).filter_by(account_id=acc.id, fiscal_year=fy).all():
            mth = t.date.month if t.date else 0
            amt = float(t.amount or 0)
            if mth in months:
                if t.kind == "in":
                    inc += amt
                else:
                    exp += amt
            elif _before_quarter(mth, quarter):
                opening += amt if t.kind == "in" else -amt
        bal = opening + inc - exp
        rows.append({"account": acc.name, "opening": opening, "income": inc,
                     "expense": exp, "balance": bal})
        tot["opening"] += opening; tot["income"] += inc
        tot["expense"] += exp; tot["balance"] += bal
    return rows, tot


def _before_quarter(month, quarter) -> bool:
    """เดือนนี้อยู่ก่อนไตรมาสที่เลือกไหม (ปีงบเริ่ม ต.ค.)"""
    order = [10, 11, 12, 1, 2, 3, 4, 5, 6, 7, 8, 9]
    if month not in order:
        return False
    start = (quarter - 1) * 3
    return order.index(month) < start


@router.get("/finance/quarter", response_class=HTMLResponse)
def quarter_page(request: Request, db: Session = Depends(get_db),
                 year: int | None = None, q: int = 1):
    fy = year or current_fiscal_year()
    q = q if q in (1, 2, 3, 4) else 1
    rows, tot = _quarter_rows(db, fy, q)
    from app.services.finance_forms_doc import QUARTERS
    return templates.TemplateResponse("finance_quarter.html", {
        "request": request, "school": get_school(db), "fiscal_year": fy,
        "years": _finance_years(db, fy), "rows": rows, "totals": tot,
        "quarter": q, "quarters": QUARTERS,
    })


@router.get("/finance/quarter.docx")
def quarter_doc(db: Session = Depends(get_db), year: int | None = None, q: int = 1):
    from app.services.finance_forms_doc import render_quarter_report
    fy = year or current_fiscal_year()
    q = q if q in (1, 2, 3, 4) else 1
    rows, tot = _quarter_rows(db, fy, q)
    return serve_generated(render_quarter_report(get_school(db), fy, q, rows, tot), _DOCX)


# ---------------- ทะเบียนคุมเงิน (ฟอร์มกลาง ใช้ได้ทุกบัญชีและทุกรายการย่อย) ----------------
def _register_rows(db, fy):
    """แถวสำหรับออกทะเบียนคุม: บัญชี + รายการย่อยที่มีงบหรือมีรายการเคลื่อนไหว

    บัญชีที่แบ่งเป็นรายการย่อย (เช่น เงินอุดหนุน) "ไม่มีทะเบียนคุมของตัวเอง"
    ของจริงคุมแยกทีละประเภทย่อย (ค่าจัดการเรียนการสอน, ค่าหนังสือเรียน, ...)
    จึงออกเฉพาะระดับรายการย่อย ตามที่แบบฟอร์มระบุ "ประเภทเงิน ..." ไว้ด้านบน
    """
    rows = []
    for a in db.query(FinanceAccount).order_by(FinanceAccount.name).all():
        txns = [t for t in a.txns if t.fiscal_year == fy]
        items = (db.query(AccountItem)
                 .filter_by(account_id=a.id, fiscal_year=fy)
                 .order_by(AccountItem.id).all())
        if not items:
            rows.append((a, None, txns, opening_for(a, fy)))
            continue
        for it in items:
            ids = _item_family(db, it)
            sub = [t for t in txns if t.item_id in ids]
            item_opening=sum(x.opening_balance or 0 for x in items if x.id in ids)
            if not sub and not item_opening and not (it.budget or 0):
                continue                       # รายการย่อยที่ยังไม่มีอะไรเลย ไม่ต้องพิมพ์
            rows.append((a, it, sub, item_opening))
        # Keep unclassified openings/transactions visible in the combined register.
        known={it.id for it in items}
        unclassified=[t for t in txns if t.item_id not in known]
        unallocated=round(opening_for(a,fy)-sum(it.opening_balance or 0 for it in items),2)
        if unallocated or unclassified:
            from types import SimpleNamespace
            label=SimpleNamespace(name='ยอดที่ยังไม่แยกหมวด / รายการไม่ระบุหมวด',deposit_type=a.deposit_type)
            rows.append((a,label,unclassified,unallocated))
    return rows


def _item_family(db, it):
    """id ของรายการย่อยนี้ + หมวดลูกทั้งหมด (หมวดหลักต้องคุมรวมของลูกด้วย)"""
    ids = {it.id}
    ids.update(x.id for x in db.query(AccountItem)
               .filter_by(parent_id=it.id, fiscal_year=it.fiscal_year).all())
    return ids


@router.get("/finance/accounts/{aid}/money-register.docx")
def account_money_register_docx(aid: int, db: Session = Depends(get_db),
                                year: int | None = None, item: int | None = None, monthly: int = 0):
    """ทะเบียนคุมเงินของบัญชีนี้ (ใส่ item=<id> เพื่อออกเฉพาะรายการย่อยนั้น)"""
    fy = year or current_fiscal_year()
    a = db.get(FinanceAccount, aid)
    if not a:
        return RedirectResponse("/finance/accounts", status_code=303)
    txns = [t for t in a.txns if t.fiscal_year == fy]
    sub = None
    if item:
        sub = db.get(AccountItem, item)
        if not sub or sub.account_id != a.id or sub.fiscal_year != fy:
            raise HTTPException(status_code=404, detail="ไม่พบรายการย่อยนี้ในบัญชี")
        ids = _item_family(db, sub)
        txns = [t for t in txns if t.item_id in ids]
    opening = sum(i.opening_balance or 0 for i in a.items if i.id in ids) if sub else opening_for(a, fy)
    if monthly:                      # เดือนละหน้า เดือนใหม่ขึ้นหน้าใหม่
        from app.services.fin_registers import render_money_register_monthly
        path = render_money_register_monthly(get_school(db), a, txns, opening, fy, item=sub)
    else:
        path = render_money_register(get_school(db), a, txns, opening, fy, item=sub)
    return serve_generated(path, _DOCX)


# ใช้ /finance/registers.docx ไม่ใช่ /finance/accounts/registers.docx
# เพราะจะไปชนกับ /finance/accounts/{aid} (aid เป็น int -> ได้ 422 แทนไฟล์)
@router.get("/finance/registers.docx")
def all_money_registers_docx(db: Session = Depends(get_db), year: int | None = None, monthly: int = 0):
    """ออกทะเบียนคุมทุกบัญชีและทุกรายการย่อย รวมเป็นไฟล์เดียว (monthly=1 แยกเดือนละหน้า)"""
    fy = year or current_fiscal_year()
    try:
        path = render_all_registers(get_school(db), _register_rows(db, fy), fy, monthly=bool(monthly))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return serve_generated(path, _DOCX)


# ---------------- ทะเบียนคุมเฉพาะประเภทเงิน (เกาะกับบัญชีที่ครูตั้งไว้) ----------------
@router.get("/finance/accounts/{aid}/register.docx")
def account_register_docx(aid: int, db: Session = Depends(get_db), year: int | None = None):
    """พิมพ์ทะเบียนคุมตามรูปแบบเฉพาะของประเภทบัญชี
    (เงินประกันสัญญา / เงินรายได้แผ่นดิน / เงินฝากส่วนราชการผู้เบิก)"""
    fy = year or current_fiscal_year()
    a = db.get(FinanceAccount, aid)
    key = special_form(a) if a else ""
    if not a or not key:
        return RedirectResponse(f"/finance/accounts/{aid}?year={fy}", status_code=303)
    txns = [t for t in a.txns if t.fiscal_year == fy]
    path = render_account_register(get_school(db), a, txns, opening_for(a, fy), fy, key)
    return serve_generated(path, _DOCX)


@router.get("/finance/safe-custody.docx")
def safe_custody_docx(db: Session = Depends(get_db),
                      year: int | None = None, date: str | None = None):
    """บันทึกการรับเงินเพื่อเก็บรักษา - คู่กับรายงานเงินคงเหลือประจำวัน
    นับเฉพาะ "เงินสด" เพราะเป็นเงินที่ต้องเก็บในตู้นิรภัย"""
    as_of = parse_be_date(date) if date else datetime.now()
    fy = year or current_fiscal_year(as_of)
    accounts = db.query(FinanceAccount).order_by(FinanceAccount.id).all()
    rows, totals = _build_cash_rows(accounts, fy, as_of)
    cash_rows = [(r["name"], r.get("cash") or 0)
                 for r in rows if r.get("kind") != "group" and (r.get("cash") or 0)]
    path = render_safe_custody(get_school(db), cash_rows, totals.get("cash") or 0, as_of)
    return serve_generated(path, _DOCX)


@router.get("/finance/disburse-register.docx")
def disburse_register_docx(db: Session = Depends(get_db), year: int | None = None):
    """ทะเบียนคุมหลักฐานขอเบิก - สรุปบันทึกขอเบิกจ่ายทั้งปีงบ"""
    fy = year or current_fiscal_year()
    memos = (db.query(DisburseMemo).filter_by(fiscal_year=fy)
             .order_by(DisburseMemo.date, DisburseMemo.id).all())
    path = render_disburse_register(get_school(db), fy, memos)
    return serve_generated(path, _DOCX)


def _plan_projects(db, year=None):
    """Keep historical and closed projects available for late financial entries."""
    return db.query(Project).order_by(Project.plan_year.desc(), Project.name, Project.id).all()


# ---------------- ทะเบียนคุมโครงการ (ผูกกับเงินที่จ่ายจริง) ----------------
def _project_register_rows(db, year):
    """โครงการของปีแผนนั้น + รายการใช้เงินจริงทุกทาง (จัดซื้อ · ขอเบิกจ่าย · จ่ายตรง)"""
    from app.models import Project
    from app.services.project_summary import build_rows
    projects = (db.query(Project).filter(Project.plan_year == year)
                .order_by(Project.name).all())
    return build_rows(db, projects)


def _plan_year_list(db, cur):
    from app.models import Project
    ys = {y for (y,) in db.query(Project.plan_year).distinct().all() if y}
    return fiscal_year_options(ys, cur)


@router.get("/finance/projects", response_class=HTMLResponse)
def finance_projects_page(request: Request, db: Session = Depends(get_db),
                          year: int | None = None, view: str = ""):
    """ทะเบียนคุมโครงการ: งบที่ตั้งไว้ · ใช้ไปเท่าไร · เหลือเท่าไร · ใช้ไปกับอะไรบ้าง
    view=month ตารางรายเดือน ทุกโครงการในตารางเดียว"""
    school = get_school(db)
    cur = year or current_plan_year(school)
    rows = _project_register_rows(db, cur)
    monthly = None
    if view == "month":
        from app.services.project_monthly import build
        monthly = build(db, cur, [r["p"] for r in rows])
    return templates.TemplateResponse("finance_projects.html", {
        "request": request, "rows": rows, "fiscal_year": cur, "view": "month" if monthly else "", "monthly": monthly,
        "year_label": plan_year_label(school,cur), "years": _plan_year_list(db, cur),
        "total_budget": sum(r["budget"] for r in rows),
        "total_spent": sum(r["spent"] for r in rows),
        "total_left": sum(r["left"] for r in rows),
    })


@router.get("/finance/projects/register.docx")
def finance_projects_register_docx(db: Session = Depends(get_db),
                                   year: int | None = None, project: int | None = None):
    """ทะเบียนคุมโครงการเป็นไฟล์ Word (ใส่ project=<id> เพื่อออกเฉพาะโครงการนั้น)"""
    from app.services.project_register import render_project_register
    school = get_school(db)
    cur = year or current_plan_year(school)
    rows = _project_register_rows(db, cur)
    if project:
        rows = [r for r in rows if r["p"].id == project]
        if not rows:
            raise HTTPException(status_code=404, detail="ไม่พบโครงการนี้ในปีที่เลือก")
    path = render_project_register(school, cur, plan_year_label(school,cur), rows)
    return serve_generated(path, _DOCX)


@router.get("/finance/projects/monthly.xlsx")
def finance_projects_monthly_xlsx(db: Session = Depends(get_db), year: int | None = None):
    """ทะเบียนคุมโครงการรายเดือนเป็น Excel"""
    from app.routers.pages import _xlsx_download
    from app.services.project_monthly import build, xlsx
    school = get_school(db)
    cur = year or current_plan_year(school)
    rows = _project_register_rows(db, cur)
    label = plan_year_label(school, cur)
    wb = xlsx(school.name or "", label, cur, build(db, cur, [r["p"] for r in rows]))
    return _xlsx_download(wb, f"ทะเบียนคุมโครงการรายเดือน {label} {cur}.xlsx")


# ---------------- ช่วยกรอก e-Budget (ระบบบัญชีการศึกษาขั้นพื้นฐาน สนผ. สพฐ.) ----------------
@router.get("/finance/ebudget", response_class=HTMLResponse)
def ebudget_page(request: Request, db: Session = Depends(get_db),
                 year: int | None = None, round: int = 0):
    """คำนวณตัวเลขทุกส่วนของ e-Budget ให้ แล้วคัดลอกไปกรอกในเว็บ สพฐ. ทีละช่อง

    ไม่ได้ส่งข้อมูลไปที่ e-Budget · ครูยังต้องเปิดเว็บแล้ววางเอง (เหมือนหน้าช่วยกรอก e-GP)
    """
    from app.services.ebudget import ORDER, SOURCES, build, period, slot_choices, checklist, section3_rows
    fy, rnd = _eb_period(year, round)
    data = build(db, fy, rnd)
    choices = slot_choices()
    names = dict(choices)
    own = [{"kind": "account", "id": a.id, "name": a.name, "account": a.name, "account_id": a.id,
            "slot": a.eb_slot, "label": names.get(a.eb_slot, a.eb_slot)}
           for a in db.query(FinanceAccount).order_by(FinanceAccount.name) if (a.eb_slot or "").strip()]
    own += [{"kind": "item", "id": i.id, "name": i.name, "account": i.account.name if i.account else "",
             "account_id": i.account_id, "slot": i.eb_slot, "label": names.get(i.eb_slot, i.eb_slot)}
            for i in db.query(AccountItem).filter_by(fiscal_year=fy).order_by(AccountItem.id)
            if (i.eb_slot or "").strip()]
    return templates.TemplateResponse("finance_ebudget.html", {
        "request": request, "d": data, "order": ORDER, "sources": SOURCES,
        "fiscal_year": fy, "round": rnd, "years": _finance_years(db, fy),
        "school": get_school(db), "slot_choices": choices, "own_slots": own,
        "setup": checklist(data, fy, rnd), "sec3": section3_rows(data), "slot_names": names,
        "slot_saved": request.query_params.get("slot_saved"),
        "staff": eb_staff.rows(db, fy, rnd), "staff_saved": request.query_params.get("staff_saved"),
        "adj_rows": ebudget_adjust_rows(db, fy, rnd), "joined": _eb_joined(db, fy),
        "eb_income": EB_INCOME, "eb_expense": EB_EXPENSE,
    })


def ebudget_adjust_rows(db, fy, rnd):
    from app.services import ebudget_adjust
    return ebudget_adjust.rows(db, fy, rnd)


def _eb_joined(db, fy) -> bool:
    """เริ่มลงเงินในระบบปีงบนี้ (ปีก่อนไม่มีข้อมูล) = รอบแรกอาจคร่อมวันเริ่มใช้ระบบ กางกล่องกรอกยอดให้"""
    from app.services.finance_health import _joined
    return _joined(db, fy)


@router.post("/finance/ebudget/staff")
async def ebudget_staff_save(request: Request, db: Session = Depends(get_db)):
    """ส่วนที่ 1 จำนวนบุคลากร · reset=1 กลับไปนับจากทะเบียนบุคลากร"""
    form = await request.form()
    fy = _to_int(form.get("year"), current_fiscal_year())
    rnd = 2 if form.get("round") == "2" else 1
    if form.get("reset"):
        eb_staff.reset(db, fy, rnd)
    else:
        eb_staff.save(db, fy, rnd, {c: _to_int(form.get("n_" + c), 0) for c in eb_staff.CODES})
    return RedirectResponse(f"/finance/ebudget?year={fy}&round={rnd}&staff_saved=1#eb-staff", status_code=303)


@router.post("/finance/ebudget/adjust")
async def ebudget_adjust_save(request: Request, db: Session = Depends(get_db)):
    """ยอดที่ไม่มีในระบบ (เริ่มใช้ระบบกลางรอบ) ส่วนที่ 2 / 3 / 4 · delete=<id> ลบ"""
    from urllib.parse import quote
    from app.services import ebudget_adjust
    form = await request.form()
    fy = _to_int(form.get("year"), current_fiscal_year())
    rnd = 2 if form.get("round") == "2" else 1
    back = f"/finance/ebudget?year={fy}&round={rnd}"
    try:
        if form.get("delete"):
            ebudget_adjust.remove(db, fy, rnd, _to_int(form.get("delete"), 0))
        else:
            raw = str(form.get("amount") or "").replace(",", "").strip()
            if not raw:
                raise ValueError("กรอกจำนวนเงิน")
            ebudget_adjust.save(db, fy, rnd, str(form.get("section") or ""), str(form.get("code") or ""),
                                str(form.get("source") or ""), _to_float(raw, 0.0), str(form.get("note") or ""))
        db.commit()
    except ValueError as e:
        db.rollback()
        return RedirectResponse(back + "&adj_err=" + quote(str(e)) + "#eb-adjust", status_code=303)
    return RedirectResponse(back + "&adj_saved=1#eb-adjust", status_code=303)


@router.get("/finance/ebudget/print", response_class=HTMLResponse)
def ebudget_print(request: Request, db: Session = Depends(get_db), year: int | None = None, round: int = 0):
    """รายงาน e-Budget ครบ 5 ส่วน สำหรับพิมพ์เก็บเป็นหลักฐาน / ให้ ผอ. ตรวจก่อนกรอกในเว็บ"""
    from app.services.ebudget import ORDER, SOURCES, build, section3_rows
    fy, rnd = _eb_period(year, round)
    data = build(db, fy, rnd)
    return templates.TemplateResponse("finance_ebudget_print.html", {
        "request": request, "d": data, "order": ORDER, "sources": SOURCES,
        "fiscal_year": fy, "round": rnd, "school": get_school(db),
        "sec3": [r for r in section3_rows(data) if r["amount"] or r["level"] == 0],
        "staff": eb_staff.rows(db, fy, rnd),
    })


@router.post("/finance/ebudget/slot")
def ebudget_slot_save(db: Session = Depends(get_db), kind: str = Form(""), id: str = Form(""),
                      slot: str = Form(""), year: str = Form(""), round: str = Form("")):
    """เลือกเองว่าเงินในบัญชี/หมวดย่อยนี้ลงช่องไหนของ e-Budget (ส่วน 2/3/5) · ว่าง = กลับไปเดาจากชื่อ
    เลือกครั้งเดียวใช้ตลอด (หมวดย่อยยกไปปีถัดไปพร้อมค่าที่เลือก)"""
    from app.services.ebudget import slot_choices
    slot = (slot or "").strip()
    if slot and slot not in dict(slot_choices()):
        raise HTTPException(400, "ไม่มีช่องนี้ในแบบ e-Budget")
    obj = (db.get(FinanceAccount, _to_int(id, 0)) if kind == "account"
           else db.get(AccountItem, _to_int(id, 0)) if kind == "item" else None)
    if obj is None:
        raise HTTPException(404, "ไม่พบบัญชีหรือหมวดนี้")
    obj.eb_slot = slot
    db.commit()
    fy, rnd = _to_int(year, current_fiscal_year()), (2 if round == "2" else 1)
    return RedirectResponse(f"/finance/ebudget?year={fy}&round={rnd}&slot_saved=1#eb-slots", status_code=303)


def _eb_period(year: int | None, rnd: int) -> tuple:
    """ปีงบ + รอบ e-Budget ที่จะเปิดให้ เมื่อไม่ได้เลือกมา
    ต.ค. ยังยื่นรอบที่ 2 ของปีงบที่เพิ่งจบ พ.ย. ถึง ก.ย. เป็นปีงบปัจจุบัน
    ปีงบปัจจุบันเปิดรอบที่ 1 (รอบที่ 2 ยื่นหลังปีงบจบ) ปีงบที่ผ่านไปแล้วเปิดรอบที่ 2"""
    from app.thai_utils import thai_now
    now, cur = thai_now(), current_fiscal_year()
    if rnd in (1, 2):
        return (year or cur), rnd
    if not year:
        if now.month == 10:
            return cur - 1, 2
        year = cur
    if year < cur:
        return year, 2
    return year, 1


@router.get("/finance/ebudget/fill", response_class=HTMLResponse)
def ebudget_fill_page(request: Request, db: Session = Depends(get_db),
                      year: int | None = None, round: int = 0, all: int = 0):
    """ไล่เติมหมวด e-Budget ย้อนหลัง - ระบบเดาให้ก่อน ครูแค่ตรวจทานแล้วกดบันทึก

    all=1 แสดงทุกรายการในงวด (ไว้แก้ของที่เคยเติมไว้) · ปกติแสดงเฉพาะที่ยังว่าง
    """
    from app.models import AccountItem, FinanceAccount, FinanceTxn, Project
    from app.services.ebudget import period, slot_of
    from app.services.ebudget_cat import EXPENSE, INCOME, LEGACY_INCOME, guess
    fy, rnd = _eb_period(year, round)
    start, end, label = period(fy, rnd)
    accts = {a.id: a for a in db.query(FinanceAccount).all()}
    items = {i.id: i for i in db.query(AccountItem).filter_by(fiscal_year=fy).all()}
    projs = {p.id: p for p in db.query(Project).all()}
    rows = []
    for t in db.query(FinanceTxn).filter_by(fiscal_year=fy).order_by(FinanceTxn.date).all():
        d = t.date
        if not d or not (start.date() <= d.date() <= end.date()):
            continue
        legacy = (t.eb_code or "").strip() in LEGACY_INCOME      # เคยเลือกแค่ข้อใหญ่ ต้องระบุข้อย่อย
        if not all and (t.eb_code or "").strip() and not legacy:
            continue
        if t.no_count:                       # โอนภายใน ไม่ลง e-Budget ไม่ต้องเลือกหมวด
            continue
        it = items.get(t.item_id)
        pj = projs.get(t.project_id)
        acct = accts.get(t.account_id)
        slot = ""
        if acct is not None:
            slot = slot_of(it, acct.fund_type)[0] if it is not None else ""
            if not slot or slot in ("3.13", "2.5"):
                slot = slot_of(acct, acct.fund_type)[0]
        rows.append({
            "t": t, "account": (accts.get(t.account_id).name if accts.get(t.account_id) else ""),
            "item": it.name if it else "", "project": pj.name if pj else "",
            "current": "" if legacy else (t.eb_code or "").strip(),
            "guess": guess(t, it.name if it else "", pj.name if pj else "",
                           acct.name if acct else "", slot),
        })
    return templates.TemplateResponse("finance_ebudget_fill.html", {
        "request": request, "rows": rows, "fiscal_year": fy, "round": rnd,
        "label": label, "start": start, "end": end, "show_all": bool(all),
        "eb_expense": EXPENSE, "eb_income": INCOME,
    })


@router.post("/finance/ebudget/fill")
async def ebudget_fill_save(request: Request, db: Session = Depends(get_db)):
    """บันทึกหมวดที่ครูตรวจทานแล้ว (ส่งมาเป็น eb_<txn_id>)"""
    from app.models import FinanceTxn
    form = await request.form()
    fy = _to_int(form.get("year"), current_fiscal_year())
    rnd = _to_int(form.get("round"), 1)
    saved = 0
    for key, val in form.items():
        if not key.startswith("eb_"):
            continue
        t = db.get(FinanceTxn, _to_int(key[3:], 0))
        if t is None:
            continue
        new = (val or "").strip()
        if (t.eb_code or "") != new:
            t.eb_code = new
            saved += 1
    db.commit()
    return RedirectResponse(f"/finance/ebudget?year={fy}&round={rnd}&saved={saved}",
                            status_code=303)


@router.post('/finance/accounts/{aid}/openings')
async def save_account_openings(aid: int, request: Request, db: Session=Depends(get_db)):
    from app.services.finance_openings import save
    form=await request.form()
    a=db.get(FinanceAccount,aid)
    if not a:raise HTTPException(404,'ไม่พบบัญชี')
    try:
        fy=int(form.get('fiscal_year',0))
        if not 2500<=fy<=2700:raise ValueError('ปีงบไม่ถูกต้อง')
        save(db,a,fy,form)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(409,str(exc))
    return RedirectResponse(f'/finance/accounts/{aid}?year={fy}',status_code=303)


def _staff_case(db, kind, rid):
    from app.models import MoneyLoan, BankRecon, RevenueRemit
    from fastapi import HTTPException
    cls = {'loans': MoneyLoan, 'bank-recon': BankRecon, 'revenue': RevenueRemit}.get(kind)
    record = db.get(cls, rid) if cls else None
    if record is None: raise HTTPException(404, 'ไม่พบเรื่องนี้ในโรงเรียน')
    return record

@router.get('/finance/staff/{kind}/{rid}', response_class=HTMLResponse)
def case_staff_page(kind: str, rid: int, request: Request, db: Session = Depends(get_db)):
    record = _staff_case(db, kind, rid)
    return templates.TemplateResponse('case_staff_edit.html', {'request': request, 'record': record, 'kind': kind})

@router.post('/finance/staff/{kind}/{rid}')
def case_staff_save(kind: str, rid: int, db: Session = Depends(get_db), staff_selection: str = Form(...)):
    record = _staff_case(db, kind, rid)
    staff.apply(db, record, staff_selection); db.commit()
    return RedirectResponse(f'/finance/{kind}?year={record.fiscal_year}', status_code=303)


@router.get('/finance/travel-claims', response_class=HTMLResponse)
def travel_claim_queue(request: Request, page: int = 1, db: Session = Depends(get_db)):
    from app.services.travel_claim import pending
    query=pending(db)
    count=query.count(); pages=max(1,(count+29)//30)
    page=max(1,min(page,pages))
    rows=query.order_by(TravelRequest.submitted_at,TravelRequest.id).offset((page-1)*30).limit(30).all()
    return templates.TemplateResponse('finance_travel_claims.html',{
        'request':request,'rows':rows,'count':count,'page':page,'pages':pages,
        'be_date':be_date_input,'fy_of':current_fiscal_year})


@router.post('/finance/disburse/{mid}/lunch-refresh')
def lunch_memo_refresh(mid:int,db:Session=Depends(get_db)):
    payments.lock(db);m=db.get(DisburseMemo,mid)
    if not m:return RedirectResponse('/finance/disburse',303)
    src=lunch_claim.for_memo(db,m)
    if src and not db.query(FinanceTxn).filter_by(disburse_id=mid).first():
        m.amount,m.wht,m.fine=src['amount'],src['wht'],src['fine']
        src['link'].fingerprint=src['fingerprint'];m.status='ร่าง';db.commit()
    return RedirectResponse(f'/finance/disburse/{mid}?saved=1',303)


@router.post('/finance/disburse/{mid}/lunch-cancel-payment')
def lunch_memo_cancel(mid:int,db:Session=Depends(get_db)):
    payments.lock(db);m=db.get(DisburseMemo,mid)
    if not m:return RedirectResponse('/finance/disburse',303)
    try:lunch_claim.cancel_payment(db,m);db.commit()
    except ValueError as exc:
        db.rollback();return RedirectResponse(f'/finance/disburse/{mid}?payment_message='+quote(str(exc)),303)
    return RedirectResponse(f'/finance/disburse/{mid}?payment_message='+quote('ยกเลิกการบันทึกจ่ายแล้ว งวดกลับเป็นตรวจรับแล้ว และคืนยอดในทะเบียนคุมเงิน'),303)


# ---------------------------------------------------------------- ยืมเงินระหว่างหมวด/บัญชี
@router.get("/finance/fund-borrow", response_class=HTMLResponse)
def fund_borrow_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    from app.models import FundBorrow
    from app.services import fund_borrow as fb
    fy = year or current_fiscal_year()
    rows = []
    for b in db.query(FundBorrow).filter_by(fiscal_year=fy).order_by(FundBorrow.date.desc(), FundBorrow.id.desc()):
        rows.append({"o": b, "src": fb.fund_label(db, b.from_account_id, b.from_item_id),
                     "dst": fb.fund_label(db, b.to_account_id, b.to_item_id),
                     "back": fb.returned(b), "left": fb.remaining(b)})
    old = [dict(o=b, dst=fb.fund_label(db, b.to_account_id, b.to_item_id), left=fb.remaining(b))
           for b in fb.outstanding(db) if b.fiscal_year != fy]
    return templates.TemplateResponse("finance_fund_borrow.html", {
        "request": request, "school": get_school(db), "fiscal_year": fy,
        "years": _finance_years(db, fy), "rows": rows, "old": old,
        "accounts": _fin_accounts(db), "items_map": _items_tree_map(db, fy),
        "today_be": be_date_input(datetime.now()), "sug_memo": suggest_doc_no(db, "memo", fy),
        "left_total": round(sum(r["left"] for r in rows), 2),
    })


def _fb_back(fy, msg="", err="", anchor="", back=""):
    q = f"?year={fy}" + (f"&msg={quote(msg)}" if msg else "") + (f"&err={quote(err)}" if err else "")
    import re
    if re.fullmatch(r"/finance/accounts/\d+", back or ""):
        # มาจากหน้าทะเบียนคุมเงิน: กลับไปที่เดิมแล้วเปิดหน้าต่างยืมระหว่างหมวดค้างไว้
        q = q.replace("&msg=", "&fbmsg=").replace("&err=", "&fberr=") + "&fb=" + (anchor[4:] if anchor.startswith("#fb-") else ("new" if err else "list"))
        return RedirectResponse(f"{back}{q}", status_code=303)
    return RedirectResponse(f"/finance/fund-borrow{q}{anchor}", status_code=303)


@router.post("/finance/fund-borrow")
def fund_borrow_add(db: Session = Depends(get_db), fiscal_year: str = Form(""), memo_no: str = Form(""),
                    date: str = Form(""), from_account_id: str = Form(""), from_item_id: str = Form(""),
                    to_account_id: str = Form(""), to_item_id: str = Form(""), amount: str = Form("0"),
                    purpose: str = Form(""), reason: str = Form(""), note: str = Form(""), back: str = Form("")):
    from app.services import fund_borrow as fb
    fy = _to_int(fiscal_year, current_fiscal_year())
    no = memo_no.strip()
    try:
        b = fb.create(db, fiscal_year=fy, from_account_id=_to_int(from_account_id, 0),
                      from_item_id=_to_int(from_item_id, 0) or None, to_account_id=_to_int(to_account_id, 0),
                      to_item_id=_to_int(to_item_id, 0) or None, amount=_to_float(amount, 0.0),
                      date=parse_be_date(date), memo_no=no, purpose=purpose, reason=reason, note=note)
    except ValueError as exc:
        db.rollback()
        return _fb_back(fy, err=str(exc), anchor="#new", back=back)
    if no:
        commit_doc_no(db, "memo", fy, no, source="fund_borrow", ref_id=b.id, date=b.date,
                      subject="ขออนุมัติยืมเงินระหว่างหมวดเงิน")
    db.commit()
    return _fb_back(fy, msg="บันทึกการยืมแล้ว ยอดในทะเบียนคุมเงินย้ายให้แล้ว", anchor=f"#fb-{b.id}", back=back)


@router.post("/finance/fund-borrow/{bid}/return")
def fund_borrow_return(bid: int, db: Session = Depends(get_db), amount: str = Form("0"), date: str = Form(""),
                       memo_no: str = Form(""), note: str = Form(""), back: str = Form("")):
    from app.models import FundBorrow
    from app.services import fund_borrow as fb
    b = db.get(FundBorrow, bid)
    if not b:
        return _fb_back(current_fiscal_year(), back=back)
    try:
        r = fb.add_return(db, b, amount=_to_float(amount, 0.0), date=parse_be_date(date), memo_no=memo_no, note=note)
    except ValueError as exc:
        db.rollback()
        return _fb_back(b.fiscal_year, err=str(exc), anchor=f"#fb-{bid}", back=back)
    if r.memo_no:
        commit_doc_no(db, "memo", b.fiscal_year, r.memo_no, source="fund_return", ref_id=r.id, date=r.date,
                      subject="ขออนุมัติส่งคืนเงินยืมระหว่างหมวดเงิน")
    db.commit()
    return _fb_back(b.fiscal_year, msg="บันทึกการคืนเงินแล้ว", anchor=f"#fb-{bid}", back=back)


@router.post("/finance/fund-borrow/{bid}/return/{rid}/delete")
def fund_borrow_return_delete(bid: int, rid: int, db: Session = Depends(get_db), back: str = Form("")):
    from app.models import FundReturn
    from app.services import fund_borrow as fb
    r = db.get(FundReturn, rid)
    if not r or r.borrow_id != bid:
        return _fb_back(current_fiscal_year(), back=back)
    fy = r.borrow.fiscal_year
    remove_issued(db, "fund_return", r.id, "memo")
    fb.delete_return(db, r); db.commit()
    return _fb_back(fy, msg="ลบรายการคืนเงินแล้ว", anchor=f"#fb-{bid}", back=back)


@router.post("/finance/fund-borrow/{bid}/delete")
def fund_borrow_delete(bid: int, db: Session = Depends(get_db), back: str = Form("")):
    from app.models import FundBorrow
    from app.services import fund_borrow as fb
    b = db.get(FundBorrow, bid)
    if not b:
        return _fb_back(current_fiscal_year(), back=back)
    fy = b.fiscal_year
    for r in b.returns:
        remove_issued(db, "fund_return", r.id, "memo")
    remove_issued(db, "fund_borrow", b.id, "memo")
    fb.delete(db, b); db.commit()
    return _fb_back(fy, msg="ลบการยืมและรายการในทะเบียนคุมเงินแล้ว", back=back)


@router.get("/finance/fund-borrow/{bid}/borrow.docx")
def fund_borrow_doc(bid: int, db: Session = Depends(get_db)):
    from app.models import FundBorrow
    from app.services import fund_borrow as fb
    b = db.get(FundBorrow, bid)
    if not b:
        return RedirectResponse("/finance/fund-borrow", status_code=303)
    return serve_generated(fb.render(db, get_school(db), b), _DOCX)


@router.get("/finance/fund-borrow/{bid}/return/{rid}.docx")
def fund_return_doc(bid: int, rid: int, db: Session = Depends(get_db)):
    from app.models import FundReturn
    from app.services import fund_borrow as fb
    r = db.get(FundReturn, rid)
    if not r or r.borrow_id != bid:
        return RedirectResponse("/finance/fund-borrow", status_code=303)
    return serve_generated(fb.render(db, get_school(db), r.borrow, "return", r), _DOCX)
