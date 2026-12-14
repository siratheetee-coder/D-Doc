# -*- coding: utf-8 -*-
"""หนังสือรับรองการหักภาษี ณ ที่จ่าย (50 ทวิ) ที่โรงเรียนออกให้ Easy Ekkasan
ค่าบริการตั้งแต่ 10,000 บาท โรงเรียนหัก 1% ระบบกรอกแบบ 4235 ให้ แล้วแนบฉบับเซ็นแล้วส่งกลับในหน้าเดียว"""
import secrets
from datetime import datetime
from types import SimpleNamespace

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app import accounts as ac
from app.database import get_data_dir, get_db
from app.seller_config import SELLER
from app.templating import templates

router = APIRouter()
PAGE = "/membership/wht"
RATE = 0.01


def _dir():
    return get_data_dir() / "leads"


def _owner(request: Request) -> int:
    tid = request.session.get("tid")
    if not tid or not request.session.get("owner"):
        raise HTTPException(403, "เฉพาะไอดีหลักของโรงเรียน")
    return tid


def _mine(lid: int, tid: int) -> dict:
    lead = ac.get_lead(lid)
    if not lead or lead.get("tenant_id") != tid or lead.get("kind") != "order" or (lead.get("amount") or 0) < 10000:
        raise HTTPException(404, "ไม่พบรายการ")
    return lead


def _calc(lead):
    amt = float(lead.get("amount") or 0)
    tax = round(amt * RATE, 2)
    return amt, tax, amt - tax


@router.get(PAGE, response_class=HTMLResponse)
def wht_page(request: Request, msg: str = ""):
    tid = _owner(request)
    rows = []
    for l in ac.tenant_wht_leads(tid):
        amt, tax, net = _calc(l)
        rows.append({**l, "tax": tax, "net": net, "rc": ac.sale_doc_no("receipt", l["id"])})
    return templates.TemplateResponse("vendor_wht.html", {
        "request": request, "rows": rows, "msg": msg,
        "seller": {k: SELLER.get(k, "") for k in ("name", "tax_id", "address")}})


@router.get(PAGE + "/{lid}/form.docx")
def wht_form(lid: int, request: Request, db: Session = Depends(get_db)):
    from app.routers.pages import get_school, serve_generated
    from app.services.finance_forms_doc import _new, _save, write_wht_4235
    lead = _mine(lid, _owner(request))
    amt, tax, _net = _calc(lead)
    memo = SimpleNamespace(amount=amt, vat=0, wht=tax, fine=0, payee=SELLER.get("name", ""),
                           date=lead.get("created_at"), memo_no="")
    doc = _new()
    rc = ac.sale_doc_no("receipt", lid)
    write_wht_4235(doc, get_school(db), memo, payee_tax_id=SELLER.get("tax_id", ""),
                   payee_address=SELLER.get("address", ""), pay_type="ค่าบริการ", rate=1.0,
                   ref_no=rc or f"#{lid}", ref_label="ใบเสร็จรับเงิน" if rc else "คำสั่งซื้อ")
    path = _save(doc, f"หนังสือรับรองหักภาษีณที่จ่าย_EasyEkkasan_{rc or lid}")
    return serve_generated(path, count=False)


@router.post(PAGE + "/{lid}/upload")
async def wht_upload(lid: int, request: Request, file: UploadFile = File(None)):
    from app.services.slip_upload import SlipError, read_slip
    tid = _owner(request)
    _mine(lid, tid)
    if not (file and file.filename):
        return RedirectResponse(f"{PAGE}?msg=กรุณาเลือกไฟล์", 303)
    try:
        data, ext = await read_slip(file)
    except SlipError:
        return RedirectResponse(f"{PAGE}?msg=ไฟล์ต้องเป็น PDF หรือรูปภาพ ขนาดไม่เกิน 10 MB", 303)
    _dir().mkdir(parents=True, exist_ok=True)
    name = f"wht_{datetime.now():%Y%m%d%H%M%S}_{secrets.token_hex(4)}{ext}"
    (_dir() / name).write_bytes(data)
    ac.set_lead_wht(lid, tid, name)
    try:
        from app.services.mailer import send_order_notice
        send_order_notice("wht", school=request.session.get("name", ""), contact="", email="", phone="",
                          packages="ส่งหนังสือรับรองการหักภาษี ณ ที่จ่าย (50 ทวิ)", amount=_calc(ac.get_lead(lid))[1],
                          ref=lid, note="", has_slip=True)
    except Exception:
        pass
    return RedirectResponse(f"{PAGE}?msg=ส่งให้ Easy Ekkasan แล้ว ขอบคุณครับ", 303)


@router.get(PAGE + "/{lid}/file")
def wht_file(lid: int, request: Request):
    lead = _mine(lid, _owner(request))
    return _serve(lead.get("wht_file") or "")


def _serve(name: str):
    import re
    if not re.match(r"^wht_\d{14}_[0-9a-f]{8}\.(png|jpg|jpeg|webp|pdf)$", name or ""):
        raise HTTPException(404)
    path = _dir() / name
    if not path.exists():
        raise HTTPException(404)
    mt = "application/pdf" if name.endswith(".pdf") else "image/*"
    return FileResponse(str(path), media_type=mt, content_disposition_type="inline")


@router.get("/admin-console/leads/wht/{name}")
def console_wht(name: str):
    return _serve(name)
