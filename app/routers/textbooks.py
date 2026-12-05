# -*- coding: utf-8 -*-
"""
textbooks.py - บัญชีหนังสือเรียน/แบบฝึกหัด (เงินอุดหนุนค่าหนังสือเรียน)
ทะเบียนหนังสือ (รับเข้า) + ใบเบิก (จ่ายออกให้ชั้นเรียน) + นำเข้า/ส่งออก Excel
ตารางใหม่สร้างอัตโนมัติด้วย init_school_db (ไม่ต้อง ALTER)
"""
import io
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Request, Depends, Form, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse, Response
from sqlalchemy.orm import Session

from app.database import get_db, get_data_dir
from app.models import (TextBook, TextbookBerk, TextbookBerkItem,
                        MaterialItem, MaterialTxn, TextbookPurchase)
from app.thai_utils import (current_academic_year, parse_be_date, be_date_input,
                            thai_date, SCHOOL_LEVELS)
from app.templating import templates
from app.routers.pages import get_school, _to_int, _to_float, serve_generated

from app.services.textbook_people import read_people, read_parties, PARTY_LABELS
from app.services.textbook_selection import load_selection, parse_selection, selection_groups
from app.thai_utils import level_key

router = APIRouter()

THAI_FONT = "TH Sarabun New"


def _years(db) -> list:
    ys = {r[0] for r in db.query(TextBook.year).distinct() if r[0]}
    ys |= {r[0] for r in db.query(TextbookBerk.year).distinct() if r[0]}
    cur = current_academic_year()
    ys |= set(range(cur - 2, cur + 2))
    return sorted(ys, reverse=True)


def _issued_map(db, year: int) -> dict:
    """book_id -> จำนวนที่เบิกออกไปแล้วรวม (ปีการศึกษานั้น)"""
    out: dict = {}
    berks = db.query(TextbookBerk).filter_by(year=year).all()
    for b in berks:
        for it in b.items:
            if it.book_id:
                out[it.book_id] = out.get(it.book_id, 0) + (it.qty or 0)
    return out


# ---------------- ทะเบียนหนังสือเรียน ----------------
@router.get("/textbooks", response_class=HTMLResponse)
def textbooks_page(request: Request, db: Session = Depends(get_db), year: int | None = None):
    yr = year or current_academic_year()
    books = sorted(db.query(TextBook).filter_by(year=yr).all(),
                   key=lambda b: (level_key(b.level), b.subject or "", b.title or ""))
    issued = _issued_map(db, yr)
    rows = [{"b": b, "issued": issued.get(b.id, 0),
             "left": (b.qty_received or 0) - issued.get(b.id, 0)} for b in books]
    return templates.TemplateResponse("textbooks.html", {
        "request": request, "school": get_school(db), "rows": rows,
        "year": yr, "years": _years(db),
        "total_qty": sum(b.qty_received or 0 for b in books),
        "total_amount": sum(b.amount for b in books),
        "saved": request.query_params.get("saved"),
    })


@router.post("/textbooks/add")
def textbook_add(db: Session = Depends(get_db), year: str = Form(""), level: str = Form(""),
                 subject: str = Form(""), title: str = Form(""), publisher: str = Form(""),
                 unit_price: str = Form("0"), qty_received: str = Form("0"), note: str = Form(""),
                 room: str = Form("")):
    yr = _to_int(year, current_academic_year())
    if (title or "").strip():
        db.add(TextBook(year=yr, level=level.strip(), room=room.strip(), subject=subject.strip(),
                        title=title.strip(), publisher=publisher.strip(),
                        unit_price=_to_float(unit_price, 0.0),
                        qty_received=_to_int(qty_received, 0), note=note.strip()))
        db.commit()
    return RedirectResponse(f"/textbooks?year={yr}&saved=1", status_code=303)


@router.post("/textbooks/{bid}/update")
def textbook_update(bid: int, db: Session = Depends(get_db), level: str = Form(""),
                    subject: str = Form(""), title: str = Form(""), publisher: str = Form(""),
                    unit_price: str = Form("0"), qty_received: str = Form("0"), note: str = Form(""),
                    room: str = Form("")):
    b = db.get(TextBook, bid)
    if b:
        b.level = level.strip(); b.room = room.strip(); b.subject = subject.strip()
        b.title = title.strip() or b.title; b.publisher = publisher.strip()
        b.unit_price = _to_float(unit_price, 0.0); b.qty_received = _to_int(qty_received, 0)
        b.note = note.strip()
        db.commit()
    yr = b.year if b else current_academic_year()
    return RedirectResponse(f"/textbooks?year={yr}&saved=1", status_code=303)


@router.post("/textbooks/{bid}/delete")
def textbook_delete(bid: int, db: Session = Depends(get_db)):
    b = db.get(TextBook, bid)
    yr = b.year if b else current_academic_year()
    if b:
        db.delete(b); db.commit()
    return RedirectResponse(f"/textbooks?year={yr}", status_code=303)


# ---------------- จัดซื้อหนังสือเรียน (TOR + ชุดเอกสารคัดเลือก) ----------------
def _purchase_for(db, yr) -> TextbookPurchase:
    """ข้อมูลการจัดซื้อของปีนั้น (สร้างให้อัตโนมัติถ้ายังไม่มี)"""
    tp = db.query(TextbookPurchase).filter_by(year=yr).first()
    if tp is None:
        tp = TextbookPurchase(year=yr, fiscal_year=yr)
        db.add(tp); db.commit(); db.refresh(tp)
    return tp


def _book_groups(db, yr) -> list:
    """รายการหนังสือแยกตามชั้น สำหรับตารางใน TOR
    จำนวน = จำนวนนักเรียนในชั้นนั้น (ถ้ายังไม่มีนักเรียน ใช้จำนวนที่รับเข้าในทะเบียน)"""
    tp = db.query(TextbookPurchase).filter_by(year=yr).first()
    if tp is not None and tp.selection_items is not None:
        return selection_groups(load_selection(tp.selection_items), SCHOOL_LEVELS)
    from app.models import Student
    counts = {}
    for st in db.query(Student).all():
        lv = (st.level or "").strip()
        if lv:
            counts[lv] = counts.get(lv, 0) + 1
    books = sorted(db.query(TextBook).filter_by(year=yr).all(),
                   key=lambda b: (level_key(b.level), b.title or ""))
    by_level = {}
    for b in books:
        lv = (b.level or "").strip()
        by_level.setdefault(lv, []).append({
            "title": b.title or "", "price": float(b.unit_price or 0),
            "qty": counts.get(lv, 0) or int(b.qty_received or 0)})
    return [(lv, by_level[lv]) for lv in sorted(
        by_level, key=lambda l: SCHOOL_LEVELS.index(l) if l in SCHOOL_LEVELS else 99)]


def _jload_safe(raw, default):
    import json
    try:
        v = json.loads(raw or "")
        return v if v else default
    except Exception:
        return default


def _student_counts(db) -> dict:
    from app.models import Student
    out = {}
    for st in db.query(Student).all():
        lv = (st.level or "").strip()
        if lv:
            out[lv] = out.get(lv, 0) + 1
    return out


def _estimate_rows(db, tp, groups) -> list:
    """ตารางประมาณการค่าหนังสือ: อัตราต่อคนใช้ที่กรอกไว้ ถ้าไม่กรอกใช้ยอดหนังสือรวมของชั้นนั้น"""
    import json
    try:
        rates = json.loads(tp.rates or "{}")
    except Exception:
        rates = {}
    counts = _student_counts(db)
    rows = []
    from app.models import AcadClass
    items_by_level = dict(groups)
    levels = set(counts) | set(items_by_level) | {
        (row.level or "").strip()
        for row in db.query(AcadClass).filter_by(year=tp.year).all()
        if (row.level or "").strip()
    }
    for lv in sorted(levels, key=lambda value: (
            SCHOOL_LEVELS.index(value) if value in SCHOOL_LEVELS else 99, value)):
        items = items_by_level.get(lv, [])
        per_head = sum(float(it["price"]) for it in items)      # ค่าหนังสือ 1 คนของชั้นนี้
        rate = float(rates.get(lv) or 0) or per_head
        rows.append({"level": lv, "students": counts.get(lv, 0), "rate": rate})
    return rows


def _survey_groups(db, yr) -> list:
    """รายการหนังสือรายชั้นสำหรับแบบสำรวจ (มีสำนักพิมพ์ด้วย)"""
    tp = db.query(TextbookPurchase).filter_by(year=yr).first()
    if tp is not None and tp.selection_items is not None:
        return selection_groups(load_selection(tp.selection_items), SCHOOL_LEVELS, selected_only=False)
    counts = _student_counts(db)
    books = sorted(db.query(TextBook).filter_by(year=yr).all(),
                   key=lambda b: (level_key(b.level), b.title or ""))
    by = {}
    for b in books:
        lv = (b.level or "").strip()
        by.setdefault(lv, []).append({
            "title": b.title or "", "publisher": b.publisher or "",
            "price": float(b.unit_price or 0),
            "qty": counts.get(lv, 0) or int(b.qty_received or 0)})
    return [(lv, by[lv]) for lv in sorted(
        by, key=lambda l: SCHOOL_LEVELS.index(l) if l in SCHOOL_LEVELS else 99)]


def _legacy_selection(db, yr):
    counts = _student_counts(db)
    return [{"key": f"legacy-{book.id}", "title": book.title, "level": book.level,
             "publisher": book.publisher or "", "subject": book.subject or "",
             "price": book.unit_price or 0, "qty": counts.get(book.level, 0) or book.qty_received or 0,
             "selected": True, "source_id": "", "publication": ""}
            for book in db.query(TextBook).filter_by(year=yr).order_by(TextBook.id).all()]


@router.get("/textbooks/purchase/catalog")
def textbook_catalog(q: str = "", level: str = "", page: int = 1, subject: str = "", publisher: str = "", publication: str = "", refresh: bool = False):
    from app.services.textbook_catalog import search_catalog
    try:
        return search_catalog(q, level, page, subject, publisher, publication, refresh)
    except Exception:
        raise HTTPException(status_code=502, detail="ติดต่อฐานข้อมูลหนังสือเรียนไม่ได้ในขณะนี้ กรุณาลองใหม่หรือกรอกรายการเอง")


@router.get("/textbooks/purchase/catalog/cover/{filename}")
def textbook_cover(filename: str):
    import time
    from app.services.textbook_catalog import fetch_cover
    try:
        data, mime = fetch_cover(filename, int(time.time() // 300))
    except Exception:
        raise HTTPException(status_code=404, detail="ไม่พบรูปปกหนังสือ")
    return Response(data, media_type=mime, headers={
        'Cache-Control': 'private, max-age=300', 'X-Content-Type-Options': 'nosniff'})


@router.post("/textbooks/purchase/to-register")
def selected_to_register(db: Session = Depends(get_db), year: int = Form(...), update: str = Form("")):
    tp = db.query(TextbookPurchase).filter_by(year=year).first()
    rows = load_selection(tp.selection_items) if tp and tp.selection_items is not None else []
    added = skipped = updated = 0
    changed = []
    for row in rows:
        if not row.get("selected"):
            continue
        key = row["key"]
        existing = db.query(TextBook).filter_by(selection_key=key).first()
        if key.startswith("legacy-"):
            existing = db.query(TextBook).filter_by(id=int(key[7:]), year=year).first() or existing
        if existing:
            new = {"title": row["title"], "level": row["level"], "publisher": row.get("publisher", ""),
                   "subject": row.get("subject", ""), "unit_price": float(row["price"] or 0)}
            diff = [k for k, v in new.items()
                    if (float(getattr(existing, k) or 0) != v if k == "unit_price" else (getattr(existing, k) or "") != v)]
            if not diff:
                skipped += 1
            elif update == "1":
                for k in diff:
                    setattr(existing, k, new[k])
                updated += 1
            else:
                changed.append(row["title"])
            continue
        db.add(TextBook(year=year, level=row["level"], title=row["title"],
                        publisher=row.get("publisher", ""), subject=row.get("subject", ""),
                        unit_price=row["price"], qty_received=0, selection_key=key,
                        note=f"จากรายการคัดเลือก จำนวนที่วางแผน {row['qty']} เล่ม"))
        db.flush()
        added += 1
    if changed:
        db.rollback()
        return {"need_update": len(changed), "titles": changed[:10]}
    db.commit()
    return {"added": added, "skipped": skipped, "updated": updated}


@router.get("/textbooks/purchase", response_class=HTMLResponse)
def book_purchase_page(request: Request, db: Session = Depends(get_db),
                       year: int | None = None, saved: str = ""):
    import json
    from app.models import Person, Vendor
    yr = year or current_academic_year()
    tp = _purchase_for(db, yr)
    groups = _book_groups(db, yr)
    total = sum(it["price"] * it["qty"] for _, items in groups for it in items)
    try:
        members = json.loads(tp.members or "[]")
    except Exception:
        members = []
    members = [m for m in members if (m.get("name") or "").strip()]
    parties = _jload_safe(tp.parties, {})
    party_rows = [{**row, "kind": kind} for kind in PARTY_LABELS
                  for row in parties.get(kind, []) if (row.get("name") or "").strip()]
    selection = load_selection(tp.selection_items)
    if selection is None:
        selection = _legacy_selection(db, yr)
    from app.routers.pages import POSITION_CHOICES
    from app.models import Procurement
    old_proc = None
    _op = db.get(Procurement, tp.procurement_id) if tp.procurement_id else None
    if _op is not None:
        old_proc = {"status": _op.status or "ร่าง", "total": float(_op.total_amount or 0),
                    "timeline": _book_timeline(db, tp, _op),
                    "items": [{"name": i.name, "qty": float(i.quantity or 0), "price": float(i.unit_price or 0)}
                              for i in _op.items]}
    return templates.TemplateResponse("textbook_purchase.html", {
        "old_proc": old_proc,
        "request": request, "school": get_school(db), "tp": tp, "year": yr,
        "years": _years(db), "groups": groups, "total": total,
        "n_items": sum(len(i) for _, i in groups), "members": members,
        "persons": db.query(Person).filter_by(active=True).order_by(Person.name).all(),
        "positions": POSITION_CHOICES, "saved": saved,
        "be_date_input": be_date_input,
        "boards": _jload_safe(tp.boards, {}), "parties": parties,
        "party_rows": party_rows, "party_labels": PARTY_LABELS,
        "selection": selection, "school_levels": SCHOOL_LEVELS,
        "est_rows": _estimate_rows(db, tp, groups),
        "levels": [lv for lv, _ in groups],
        "vendors": db.query(Vendor).order_by(Vendor.name).all(),
    })


@router.post("/textbooks/purchase/save")
async def book_purchase_save(request: Request, db: Session = Depends(get_db)):
    import json
    form = await request.form(max_fields=10000)
    order = {}
    yr = _to_int(form.get("year"), current_academic_year())
    tp = _purchase_for(db, yr)
    tp.fiscal_year = _to_int(form.get("fiscal_year"), yr)
    tp.method = (form.get("method") or "เฉพาะเจาะจง").strip()
    tp.budget_source = (form.get("budget_source") or "").strip()
    tp.total_budget = _to_float(form.get("total_budget"), 0.0)
    tp.price_ref = _to_float(form.get("price_ref"), 0.0)
    tp.period_text = (form.get("period_text") or "").strip()
    tp.delivery_days = _to_int(form.get("delivery_days"), 15)
    tp.delivery_place = (form.get("delivery_place") or "").strip()
    tp.contact_phone = (form.get("contact_phone") or "").strip()
    tp.vendor_name = (form.get("vendor_name") or "").strip()
    # Preserve historical free text in storage; new TOR uses the standard template.
    tp.members = json.dumps(read_people(form, "m"), ensure_ascii=False)
    if form.get("selection_editor") == "1":
        try:
            previous = load_selection(tp.selection_items)
            if previous is None:
                previous = _legacy_selection(db, yr)
            tp.selection_items = json.dumps(parse_selection(form, previous, order), ensure_ascii=False)
        except ValueError as error:
            db.rollback()
            raise HTTPException(status_code=400, detail=str(error))

    # ---- ชุดคัดเลือกหนังสือ ----
    tp.academic_head = (form.get("academic_head") or "").strip()
    tp.recorder = (form.get("recorder") or "").strip()
    for f in ("memo_no", "order_no", "announce_no", "invite_no"):
        setattr(tp, f, (form.get(f) or "").strip())
    for f in ("memo_date", "order_date", "announce_date", "invite_date", "meet_date"):
        setattr(tp, f, parse_be_date(form.get(f) or ""))
    tp.meet_time = (form.get("meet_time") or "").strip()
    tp.meet_place = (form.get("meet_place") or "").strip()

    tp.boards = json.dumps({"exec": read_people(form, "ex"), "select": read_people(form, "sel"),
                            "meeting": read_people(form, "mt"),
                            # คณะกรรมการขั้นจัดซื้อ (ส่งต่อเข้างานพัสดุ)
                            "buy": read_people(form, "buy"),
                            "inspect": read_people(form, "insp")}, ensure_ascii=False)
    try:
        tp.parties = json.dumps(read_parties(form), ensure_ascii=False)
    except ValueError as error:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(error))
    rates = {}
    for lv, rt in zip(form.getlist("rate_level"), form.getlist("rate_value")):
        lv = (lv or "").strip()
        if lv and _to_float(rt, 0) > 0:
            rates[lv] = _to_float(rt, 0)
    tp.rates = json.dumps(rates, ensure_ascii=False)
    db.commit()
    if request.headers.get("X-Requested-With") == "fetch":
        return {"saved": True, "selection": load_selection(tp.selection_items) or [], "keys": order}
    return RedirectResponse(f"/textbooks/purchase?year={yr}&saved=1", status_code=303)


@router.get("/textbooks/purchase/doc/{kind}")
def book_select_doc(kind: str, db: Session = Depends(get_db), year: int | None = None):
    """ออกเอกสารชุดคัดเลือกหนังสือ ทีละฉบับหรือทั้งชุด"""
    from app.services import book_select_doc as bs
    yr = year or current_academic_year()
    tp = _purchase_for(db, yr)
    school = get_school(db)
    groups = _book_groups(db, yr)
    est = _estimate_rows(db, tp, groups)
    survey = _survey_groups(db, yr)
    makers = {
        "memo": lambda: bs.render_select_memo(school, tp),
        "estimate": lambda: bs.render_estimate(school, tp, est),
        "order": lambda: bs.render_select_order(school, tp),
        "parties": lambda: bs.render_parties_announce(school, tp),
        "invite": lambda: bs.render_invite(school, tp),
        "survey": lambda: bs.render_survey(school, tp, survey),
        "all": lambda: bs.render_select_bundle(school, tp, groups, est, survey),
    }
    if kind not in makers:
        return RedirectResponse(f"/textbooks/purchase?year={yr}", status_code=303)
    return serve_generated(makers[kind](),
                           "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


_DOC_LABELS = [("tor", "ร่างขอบเขตงาน (TOR)"), ("memo", "1 บันทึกขออนุญาต"), ("estimate", "2 ประมาณการค่าหนังสือ"),
               ("order", "3 คำสั่งแต่งตั้งกรรมการคัดเลือก"), ("parties", "4 ประกาศภาคี 4 ฝ่าย"),
               ("invite", "5 หนังสือเชิญประชุม"), ("survey", "6 แบบสำรวจความต้องการ")]


@router.get("/textbooks/purchase/preview")
def book_doc_preview(db: Session = Depends(get_db), year: int | None = None, doc: str = "", start: str = ""):
    """ดูตัวอย่างเอกสารบนหน้าเว็บ (doc-preview.js) doc ว่าง = รายชื่อเอกสาร"""
    from fastapi.responses import JSONResponse
    from app.services import doc_preview as dp
    from app.services import book_select_doc as bs
    from app.services.book_tor_doc import render_book_tor
    from app.tenancy import current_school_id
    yr = year or current_academic_year()
    if not doc:
        return JSONResponse({"docs": [{"key": k, "label": lb, "file": f"/textbooks/purchase/doc/{k}?year={yr}"
                                       if k != "tor" else f"/textbooks/purchase/tor.docx?year={yr}", "first": k == start}
                                      for k, lb in _DOC_LABELS]})
    if doc not in dict(_DOC_LABELS):
        return JSONResponse({"ok": False, "msg": "ไม่พบเอกสารนี้"})
    if not dp.available():
        return JSONResponse({"ok": False, "msg": "เซิร์ฟเวอร์ยังไม่พร้อมแสดงตัวอย่าง ดาวน์โหลดไปเปิดแทน"})
    tp = _purchase_for(db, yr)
    school = get_school(db)
    groups = _book_groups(db, yr)
    try:
        if doc == "tor":
            path = render_book_tor(school, tp, groups)
        elif doc == "estimate":
            path = bs.render_estimate(school, tp, _estimate_rows(db, tp, groups))
        elif doc == "survey":
            path = bs.render_survey(school, tp, _survey_groups(db, yr))
        else:
            path = {"memo": bs.render_select_memo, "order": bs.render_select_order,
                    "parties": bs.render_parties_announce, "invite": bs.render_invite}[doc](school, tp)
        m = dp.build(path, current_school_id.get())
    except (dp.PreviewBusy, dp.PreviewFailed) as e:
        return JSONResponse({"ok": False, "msg": str(e)})
    except Exception:
        return JSONResponse({"ok": False, "msg": "สร้างตัวอย่างไม่สำเร็จ ดาวน์โหลดไปเปิดแทน"})
    return JSONResponse({"ok": True, "total": m["total"], "cut": m["cut"],
                         "pages": [f"/approvals/preview/{m['key']}/{i}.png" for i in range(1, m["pages"] + 1)]})


@router.get("/textbooks/purchase/tor.docx")
def book_purchase_tor(db: Session = Depends(get_db), year: int | None = None):
    from app.services.book_tor_doc import render_book_tor
    yr = year or current_academic_year()
    tp = _purchase_for(db, yr)
    path = render_book_tor(get_school(db), tp, _book_groups(db, yr))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# ---------------- ลงบัญชีวัสดุ (หนังสือเรียนเป็น "วัสดุ" ตามระเบียบ) ----------------
BOOK_CATEGORY = "หนังสือเรียน"


@router.post("/textbooks/to-materials")
def textbooks_to_materials(db: Session = Depends(get_db), year: int = Form(0)):
    """ลงหนังสือเรียนของปีนี้เข้าบัญชีวัสดุ (รับเข้าตามจำนวนในทะเบียน)

    กดซ้ำได้ไม่เพิ่มซ้ำ: รายการวัสดุผูกกับหนังสือด้วย book_id และการรับเข้า
    ผูกด้วยข้อความอ้างอิงของปีนั้น ถ้ามีแล้วจะข้าม (แต่ยังสร้างรายการวัสดุที่ยังไม่มีให้)
    """
    yr = year or current_academic_year()
    books = db.query(TextBook).filter_by(year=yr).all()
    ref = f"ทะเบียนหนังสือเรียน ปีการศึกษา {yr}"
    added = posted = skipped = 0
    for b in books:
        item = db.query(MaterialItem).filter_by(book_id=b.id).first()
        if item is None:
            title = (b.title or "").strip()
            if not title:
                continue
            where = (b.level or "").strip()
            if where and (b.room or "").strip():
                where = f"{where}/{b.room.strip()}"
            name = f"{title} ({where})" if where else title
            item = MaterialItem(name=name, unit="เล่ม", category=BOOK_CATEGORY, book_id=b.id)
            db.add(item); db.flush()
            added += 1
        qty = int(b.qty_received or 0)
        if qty <= 0:
            continue
        dup = (db.query(MaterialTxn)
               .filter_by(material_id=item.id, kind="in", ref=ref).first())
        if dup:
            skipped += 1
            continue
        db.add(MaterialTxn(material_id=item.id, kind="in", qty=qty,
                           unit_price=float(b.unit_price or 0), date=datetime.now(),
                           ref=ref, note="รับเข้าจากทะเบียนหนังสือเรียน"))
        posted += 1
    db.commit()
    return RedirectResponse(
        f"/textbooks?year={yr}&mat={added}-{posted}-{skipped}", status_code=303)


# ---------------- ใบเบิกหนังสือเรียน (รายห้อง -> ใบเบิกวัสดุจริง) ----------------
@router.get("/textbooks/berk", response_class=HTMLResponse)
def berk_page(request: Request, db: Session = Depends(get_db), year: int | None = None,
              err: str = ""):
    """หน้าออกใบเบิกหนังสือเรียนรายห้อง · ใช้ระบบใบเบิกวัสดุตัวเดียวกับงานพัสดุ
    (ใบเบิกแบบเก่ายังเปิดดูได้ในตารางด้านล่าง แต่ไม่สร้างใหม่แล้ว)"""
    from app.models import Person, Student, AcadClass, Requisition
    yr = year or current_academic_year()
    books = sorted(db.query(TextBook).filter_by(year=yr).all(),
                   key=lambda b: (level_key(b.level), b.title or ""))
    mat_ready = {b.id for b in books
                 if db.query(MaterialItem).filter_by(book_id=b.id).first()}

    # ห้องเรียนที่มีนักเรียน + ครูประจำชั้น
    rooms = {}
    for st in db.query(Student).all():
        key = ((st.level or "").strip(), (st.room or "").strip())
        if key[0]:
            rooms[key] = rooms.get(key, 0) + 1
    advisors = {}
    for k in db.query(AcadClass).filter_by(year=yr).all():
        names = [db.get(Person, pid).name for pid in (k.homeroom_id, k.co_homeroom_id)
                 if pid and db.get(Person, pid)]
        if names:
            advisors[((k.level or "").strip(), (k.room or "").strip())] = " และ".join(names)
    room_list = [{"level": lv, "room": rm, "n": n,
                  "label": f"{lv}/{rm}" if rm else lv,
                  "advisor": advisors.get((lv, rm), ""),
                  "books": len([b for b in books if (b.level or "").strip() == lv
                                 and (b.room or "").strip() in ("", rm)])}
                 for (lv, rm), n in sorted(
                     rooms.items(),
                     key=lambda kv: (SCHOOL_LEVELS.index(kv[0][0]) if kv[0][0] in SCHOOL_LEVELS else 99,
                                     kv[0][1]))]

    reqs = (db.query(Requisition).filter(Requisition.year == yr,
                                         Requisition.for_level != "")
            .order_by(Requisition.id.desc()).all())
    berks = (db.query(TextbookBerk).filter_by(year=yr)
             .order_by(TextbookBerk.date, TextbookBerk.id).all())
    return templates.TemplateResponse("textbook_berk.html", {
        "request": request, "school": get_school(db), "books": books, "berks": berks,
        "year": yr, "years": _years(db), "today_be": be_date_input(datetime.now()),
        "rooms": room_list, "reqs": reqs, "err": err,
        "need_material": len(books) - len(mat_ready),
    })


@router.post("/textbooks/berk/room")
async def berk_room_create(request: Request, db: Session = Depends(get_db)):
    """สร้างใบเบิกหนังสือเรียน 1 ห้อง = 1 ใบ (เป็นใบเบิกวัสดุจริง ตัดยอดตอนกด 'จ่ายแล้ว')"""
    from app.models import Student, Requisition, RequisitionItem
    form = await request.form()
    yr = _to_int(form.get("year"), current_academic_year())
    lv, _, rm = (form.get("room") or "").partition("|")
    lv, rm = lv.strip(), rm.strip()
    if not lv:
        return RedirectResponse(f"/textbooks/berk?year={yr}&err=room", status_code=303)

    n_students = (db.query(Student)
                  .filter(Student.level == lv, Student.room == rm).count())
    # หนังสือของชั้นนี้: เล่มที่ไม่ระบุห้อง (ใช้ทุกห้อง) + เล่มที่ระบุห้องนี้โดยเฉพาะ
    books = [b for b in db.query(TextBook).filter_by(year=yr, level=lv)
             .order_by(TextBook.title).all()
             if (b.room or "").strip() in ("", rm)]
    items = []
    for b in books:
        item = db.query(MaterialItem).filter_by(book_id=b.id).first()
        if item is None:          # ยังไม่ได้ลงบัญชีวัสดุ -> เบิกไม่ได้
            continue
        items.append(RequisitionItem(name=item.name, unit=item.unit or "เล่ม",
                                     qty=float(n_students or 0), material_id=item.id))
    if not items:
        return RedirectResponse(f"/textbooks/berk?year={yr}&err=nomat", status_code=303)

    label = f"{lv}/{rm}" if rm else lv
    req = Requisition(
        req_no=(form.get("req_no") or "").strip(),
        date=parse_be_date(form.get("date") or "") or datetime.now(),
        requester=(form.get("requester") or "").strip(),
        department="งานวิชาการ",
        purpose=(f"จ่ายหนังสือเรียนให้นักเรียน ชั้น {label} ปีการศึกษา {yr} "
                 f"(นักเรียน {n_students} คน)"),
        for_level=lv, for_room=rm, year=yr)
    req.items.extend(items)
    db.add(req); db.commit(); db.refresh(req)
    return RedirectResponse(f"/requisitions/{req.id}", status_code=303)


@router.post("/textbooks/berk/add")
async def berk_add(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    yr = _to_int(form.get("year"), current_academic_year())
    berk = TextbookBerk(year=yr, berk_no=(form.get("berk_no") or "").strip(),
                        date=parse_be_date(form.get("date") or "") or datetime.now(),
                        recipient=(form.get("recipient") or "").strip(),
                        note=(form.get("note") or "").strip())
    db.add(berk)
    db.flush()
    book_ids = form.getlist("book_id")
    qtys = form.getlist("qty")
    for i, bid in enumerate(book_ids):
        bid_i = _to_int(bid, 0)
        q = _to_int(qtys[i] if i < len(qtys) else 0, 0)
        if bid_i and q > 0:
            db.add(TextbookBerkItem(berk_id=berk.id, book_id=bid_i, qty=q))
    db.commit()
    return RedirectResponse(f"/textbooks/berk?year={yr}", status_code=303)


@router.post("/textbooks/berk/{berk_id}/delete")
def berk_delete(berk_id: int, db: Session = Depends(get_db)):
    b = db.get(TextbookBerk, berk_id)
    yr = b.year if b else current_academic_year()
    if b:
        db.delete(b); db.commit()
    return RedirectResponse(f"/textbooks/berk?year={yr}", status_code=303)


@router.get("/textbooks/berk/{berk_id}/print", response_class=HTMLResponse)
def berk_print(berk_id: int, request: Request, db: Session = Depends(get_db)):
    b = db.get(TextbookBerk, berk_id)
    if not b:
        return RedirectResponse("/textbooks/berk", status_code=303)
    return templates.TemplateResponse("textbook_berk_print.html", {
        "request": request, "school": get_school(db), "b": b,
        "total": sum((it.qty or 0) * (it.book.unit_price if it.book else 0) for it in b.items),
    })


# ---------------- นำเข้า/ส่งออก Excel ----------------
@router.get("/textbooks/template.xlsx")
def berk_template():
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook(); ws = wb.active; ws.title = "หนังสือเรียน"
    headers = ["ระดับชั้น", "กลุ่มสาระ/วิชา", "ชื่อหนังสือ", "สำนักพิมพ์",
               "ราคาต่อเล่ม", "จำนวนรับเข้า(เล่ม)", "หมายเหตุ", "ห้อง (เว้นว่าง = ทุกห้อง)"]
    ws.append(headers)
    for c in range(1, len(headers) + 1):
        ws.cell(1, c).font = Font(name=THAI_FONT, bold=True, size=14)
        ws.column_dimensions[chr(64 + c)].width = 20
    ws.append(["ป.1", "ภาษาไทย", "ภาษาพาที ป.1", "สสวท.", 85, 40, "", ""])
    out = get_data_dir() / "documents"; out.mkdir(exist_ok=True)
    path = out / "แบบฟอร์มนำเข้าหนังสือเรียน.xlsx"
    wb.save(str(path))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@router.post("/textbooks/import")
async def textbook_import(db: Session = Depends(get_db), year: str = Form(""),
                          file: UploadFile = File(...)):
    from openpyxl import load_workbook
    yr = _to_int(year, current_academic_year())
    data = await file.read()
    n = 0
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True)
        ws = wb.active
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row or not row[0] and not (len(row) > 2 and row[2]):
                continue
            title = str(row[2]).strip() if len(row) > 2 and row[2] else ""
            if not title:
                continue
            db.add(TextBook(
                year=yr, level=str(row[0] or "").strip(),
                subject=str(row[1] or "").strip() if len(row) > 1 else "",
                title=title, publisher=str(row[3] or "").strip() if len(row) > 3 else "",
                unit_price=_to_float(row[4] if len(row) > 4 else 0, 0.0),
                qty_received=_to_int(row[5] if len(row) > 5 else 0, 0),
                note=str(row[6] or "").strip() if len(row) > 6 else "",
                room=str(row[7] or "").strip() if len(row) > 7 else ""))
            n += 1
        db.commit()
    except Exception:
        return RedirectResponse(f"/textbooks?year={yr}", status_code=303)
    return RedirectResponse(f"/textbooks?year={yr}&saved={n}", status_code=303)


_LEVEL_ORDER = SCHOOL_LEVELS           # ใช้ลิสต์ร่วมจาก thai_utils (แหล่งความจริงเดียว)


@router.get("/textbooks/receipt.docx")
def book_receipt(db: Session = Depends(get_db), year: int | None = None):
    """แบบรับหนังสือเรียน แยกตามห้อง (Word) - นักเรียนจากทะเบียนกลาง 1 ห้อง = 1 แผ่น"""
    from app.models import Student, AcadClass, Person
    from app.services.book_receipt_doc import render_book_receipt
    yr = year or current_academic_year()
    students = db.query(Student).order_by(Student.student_no, Student.name).all()

    # ครูที่ปรึกษาของแต่ละห้อง (จากห้องเรียนในงานวิชาการ ถ้ามี)
    advisors = {}
    for k in db.query(AcadClass).filter_by(year=yr).all():
        names = []
        for pid in (k.homeroom_id, k.co_homeroom_id):
            if pid:
                pp = db.get(Person, pid)
                if pp and pp.name:
                    names.append(pp.name)
        if names:
            advisors[((k.level or "").strip(), (k.room or "").strip())] = " และ".join(names)

    # จัดกลุ่มตามชั้น+ห้อง (เรียงตามลำดับชั้นจริง แล้วตามเลขห้อง)
    groups_map = {}
    for s in students:
        key = ((s.level or "").strip(), (s.room or "").strip())
        groups_map.setdefault(key, []).append(s)

    def _key(k):
        lv, rm = k
        return (_LEVEL_ORDER.index(lv) if lv in _LEVEL_ORDER else 99, lv, rm)

    # หนังสือของแต่ละห้อง (เล่มกลางของชั้น + เล่มเฉพาะห้องนั้น)
    all_books = db.query(TextBook).filter_by(year=yr).order_by(TextBook.title).all()

    def _books_for(lv, rm):
        return [{"name": b.title, "qty": len(groups_map.get((lv, rm), [])),
                 "unit": "เล่ม", "price": float(b.unit_price or 0)}
                for b in all_books
                if (b.level or "").strip() == lv and (b.room or "").strip() in ("", rm)]

    groups = [(lv, rm, advisors.get((lv, rm), ""), groups_map[(lv, rm)], _books_for(lv, rm))
              for lv, rm in sorted(groups_map, key=_key)]
    if not groups:
        groups = [("", "", "", [], [])]    # ยังไม่มีนักเรียน -> ออกแบบฟอร์มเปล่า
    path = render_book_receipt(yr, groups, get_school(db))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/textbooks/export.xlsx")
def textbook_export(db: Session = Depends(get_db), year: int | None = None):
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, Border, Side, PatternFill
    yr = year or current_academic_year()
    books = sorted(db.query(TextBook).filter_by(year=yr).all(),
                   key=lambda b: (level_key(b.level), b.subject or "", b.title or ""))
    issued = _issued_map(db, yr)
    school = get_school(db)
    wb = Workbook(); ws = wb.active; ws.title = f"หนังสือเรียน {yr}"[:31]
    thin = Side(style="thin"); border = Border(left=thin, right=thin, top=thin, bottom=thin)
    ws.append([f"ทะเบียนคุมหนังสือเรียน/แบบฝึกหัด  ปีการศึกษา {yr}"])
    ws.append([(school.name if school else "")])
    ws.append([])
    headers = ["ลำดับ", "ระดับชั้น", "ห้อง", "กลุ่มสาระ/วิชา", "ชื่อหนังสือ", "สำนักพิมพ์",
               "ราคา/เล่ม", "รับเข้า", "เบิกออก", "คงเหลือ", "มูลค่ารับเข้า (บาท)"]
    ws.append(headers)
    n_col = len(headers)
    for c in range(1, n_col + 1):
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n_col)
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=n_col)
        cell = ws.cell(4, c)
        cell.font = Font(name=THAI_FONT, bold=True, size=13)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
        cell.fill = PatternFill("solid", fgColor="D9E1F2")
    ws.cell(1, 1).font = Font(name=THAI_FONT, bold=True, size=16)
    ws.cell(1, 1).alignment = Alignment(horizontal="center")
    ws.cell(2, 1).font = Font(name=THAI_FONT, size=14)
    ws.cell(2, 1).alignment = Alignment(horizontal="center")
    for i, b in enumerate(books, start=1):
        iss = issued.get(b.id, 0)
        ws.append([i, b.level, (b.room or "ทุกห้อง"), b.subject, b.title, b.publisher, b.unit_price or 0,
                   b.qty_received or 0, iss, (b.qty_received or 0) - iss, b.amount])
    widths = [7, 12, 9, 18, 30, 18, 11, 10, 10, 10, 16]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[chr(64 + i)].width = w
    for row in ws.iter_rows(min_row=5):
        for cell in row:
            cell.font = Font(name=THAI_FONT, size=13)
            cell.border = border
            cell.alignment = Alignment(vertical="top", wrap_text=True)
        row[5].number_format = "#,##0.00"
        row[9].number_format = "#,##0.00"
    out = get_data_dir() / "documents"; out.mkdir(exist_ok=True)
    path = out / f"ทะเบียนหนังสือเรียน_ปีการศึกษา{yr}.xlsx"
    wb.save(str(path))
    return serve_generated(path, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ================= ส่งเรื่องเข้างานพัสดุ (ใช้แม่แบบเอกสารจัดซื้อชุดเดิม) =================
# หนังสือเรียนเป็น "การจัดซื้อ" ปกติ เอกสารตั้งแต่รายงานขอซื้อจนถึงใบตรวจรับ
# จึงใช้แม่แบบเดียวกับงานพัสดุทั่วไป ไม่ต้องทำเอกสารชุดใหม่ซ้ำ
# ที่นี่ทำแค่ "สะพาน" แปลงรายการที่คัดเลือกไว้ -> เรื่องจัดซื้อ + รายการพัสดุ + คณะกรรมการ

def _book_proc_subject(tp) -> str:
    return f"หนังสือเรียนและแบบฝึกหัด ปีการศึกษา {tp.year}"


def _sync_book_procurement(db: Session, tp: TextbookPurchase, groups) -> "Procurement":
    """สร้าง/อัปเดตเรื่องจัดซื้อในงานพัสดุจากรายการหนังสือที่คัดเลือกไว้

    - ครั้งแรก: สร้างเรื่องใหม่ + ออกเลขรายงานขอซื้อให้ + ตั้งคณะกรรมการจาก กก.จัดทำ TOR
    - ครั้งถัดไป: อัปเดตเฉพาะรายการพัสดุกับวงเงิน ไม่ทับเลขที่/วันที่/กรรมการที่ครูแก้ไว้เอง
    """
    from app.models import Procurement, ProcurementItem, Committee, CommitteeMember
    from app.services.doc_number import suggest_doc_no, commit_doc_no
    from app.thai_utils import current_fiscal_year

    fy = tp.fiscal_year or current_fiscal_year()
    rows = [(lv, it) for lv, items in groups for it in items]
    total = sum(float(it["price"]) * float(it["qty"]) for _, it in rows)

    proc = db.get(Procurement, tp.procurement_id) if tp.procurement_id else None
    created = proc is None
    if created:
        proc = Procurement(fiscal_year=fy, subject=_book_proc_subject(tp),
                           memo_no=suggest_doc_no(db, "memo", fy),
                           request_date=tp.memo_date or datetime.now())
        db.add(proc)
        db.flush()
        tp.procurement_id = proc.id

    proc.fiscal_year = fy
    proc.subject = _book_proc_subject(tp)
    proc.proc_type = "ซื้อ"
    proc.method = tp.method or "เฉพาะเจาะจง"
    proc.budget_source = tp.budget_source or "เงินอุดหนุนรัฐบาล"
    proc.total_amount = round(total, 2)
    proc.delivery_days = tp.delivery_days or 15
    proc.price_ref_source = "ราคาตามบัญชีกำหนดสื่อการเรียนรู้ฯ / สืบราคาจากสำนักพิมพ์"
    proc.price_ref = tp.price_ref or 0.0
    # ผู้ขาย: ใช้ที่กรอกไว้ในหน้าหนังสือเรียน (ยังไม่มีในระบบ = สร้างให้อัตโนมัติ)
    vname = (tp.vendor_name or "").strip()
    if vname:
        from app.models import Vendor
        v = db.query(Vendor).filter(Vendor.name == vname).first()
        if v is None:
            v = Vendor(name=vname)
            db.add(v); db.flush()
        proc.vendor_id = v.id
    proc.purpose = (tp.purpose or "").strip() or (
        "เพื่อใช้เป็นสื่อการเรียนการสอนให้แก่นักเรียนตามโครงการสนับสนุนค่าใช้จ่าย"
        "ในการจัดการศึกษาตั้งแต่ระดับอนุบาลจนจบการศึกษาขั้นพื้นฐาน")

    # รายการพัสดุ: ล้างของเดิมแล้วลงใหม่ตามรายการคัดเลือกล่าสุด
    for old in list(proc.items):
        db.delete(old)
    db.flush()
    for lv, it in rows:
        name = (it.get("title") or "").strip()
        if it.get("publisher"):
            name += f" ({it['publisher']})"
        if lv:
            name = f"ชั้น{lv} - {name}"
        db.add(ProcurementItem(procurement_id=proc.id, name=name,
                               quantity=float(it.get("qty") or 0), unit="เล่ม",
                               unit_price=float(it.get("price") or 0)))

    if created:
        commit_doc_no(db, "memo", fy, proc.memo_no, source="procurement", ref_id=proc.id,
                      subject=f"รายงานขอซื้อ{proc.subject}", date=proc.request_date)

    # คณะกรรมการ: ยึดตามที่กรอกไว้ในหน้าจัดซื้อหนังสือเรียน (ชุดไหนว่างไม่แตะของเดิม)
    boards = _jload_safe(tp.boards, {})
    sources = {
        "spec": _jload_safe(tp.members, []),     # ผู้จัดทำร่าง TOR
        "purchase": boards.get("buy") or [],     # กก.จัดซื้อโดยวิธีเฉพาะเจาะจง
        "inspect": boards.get("inspect") or [],  # กก.ตรวจรับพัสดุ
    }
    roles = ["ประธานกรรมการ", "กรรมการ", "กรรมการ"]
    for kind, rows in sources.items():
        rows = [m for m in rows if (m.get("name") or "").strip()]
        if not rows:
            continue
        for old in [c for c in proc.committees if c.kind == kind]:
            db.delete(old)
        db.flush()
        cm = Committee(procurement_id=proc.id, kind=kind, mode="committee")
        db.add(cm); db.flush()
        for i, m in enumerate(rows):
            db.add(CommitteeMember(
                committee_id=cm.id, name=(m.get("name") or "").strip(),
                position=(m.get("position") or "").strip() or "ครู",
                role=(m.get("role") or "").strip()
                     or (roles[i] if i < len(roles) else "กรรมการ"), seq=i))
    db.commit()
    return proc


def _book_timeline(db, tp, proc) -> list:
    """ลำดับสถานะของเรื่องจัดซื้อหนังสือ: สร้าง/แก้จากหน้านี้ + ส่ง ผอ./ผลพิจารณา เรียงตามเวลา"""
    from datetime import datetime
    from app.models import Approval
    from app.services import approval as appr
    ev = []
    log = _jload_safe(tp.sync_log, []) or []
    for e in log:
        try:
            at = datetime.fromisoformat(e["at"])
        except Exception:
            continue
        if e.get("kind") == "create":
            ev.append((at, "done", "สร้างเรื่องจัดซื้อ", f"{e.get('items', 0)} รายการ วงเงิน {e.get('total', 0):,.2f} บาท", "สร้างแล้ว"))
        else:
            ev.append((at, "edit", "แก้ไขข้อมูล", f"อัปเดตรายการ วงเงินเป็น {e.get('total', 0):,.2f} บาท"
                       + (" เรื่องกลับเป็นร่าง" if e.get("reset") else ""), "แก้ไขแล้ว"))
    if not any(e.get("kind") == "create" for e in log) and getattr(proc, "created_at", None):
        ev.append((proc.created_at, "done", "สร้างเรื่องจัดซื้อ", "", "สร้างแล้ว"))
    kinds = list(appr.PROC_STAGES) + ["proc_alt"]
    for a in db.query(Approval).filter(Approval.ref_id == proc.id, Approval.kind.in_(kinds)).all():
        label = appr.KINDS.get(a.kind, {}).get("label", "ขออนุมัติ")
        if a.sent_at:
            ev.append((a.sent_at, "wait", "ส่งพิจารณา", label, "ส่งแล้ว"))
        if a.decided_at and a.status == "approved":
            ev.append((a.decided_at, "done", "อนุมัติ", label + (f" โดย {a.decided_name}" if a.decided_name else ""), "อนุมัติแล้ว"))
        elif a.decided_at and a.status == "returned":
            ev.append((a.decided_at, "back", "ส่งกลับแก้ไข", a.comment or label, "ส่งกลับ"))
    ev.sort(key=lambda x: x[0])
    out = []
    for at, kind, title, sub, badge in ev:
        out.append({"at": f"{at.day} {_TH_MON[at.month - 1]} {at.year + 543} เวลา {at:%H:%M} น.",
                    "kind": kind, "title": title, "sub": sub, "badge": badge})
    return out[-8:]


_TH_MON = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]


def _book_proc_changed(proc, groups) -> bool:
    """รายการหรือวงเงินที่จะส่งต่างจากเรื่องจัดซื้อเดิมไหม"""
    def fp(rows):
        return sorted((round(float(q), 2), round(float(p), 2)) for q, p in rows)
    new = [(it.get("qty") or 0, it.get("price") or 0) for _, items in groups for it in items]
    cur = [(i.quantity or 0, i.unit_price or 0) for i in proc.items]
    return fp(new) != fp(cur)


@router.post("/textbooks/purchase/to-procurement")
def book_to_procurement(db: Session = Depends(get_db), year: int = Form(...), confirm: str = Form("")):
    """ส่งรายการหนังสือที่คัดเลือกแล้วเข้างานพัสดุ -> ได้เอกสารจัดซื้อชุดเต็ม"""
    tp = _purchase_for(db, year)
    groups = _book_groups(db, year)
    if not any(items for _, items in groups):
        return {"error": "ยังไม่มีรายการหนังสือที่คัดเลือก"}
    zero = [it.get("title") or "" for _, items in groups for it in items
            if float(it.get("qty") or 0) <= 0 or float(it.get("price") or 0) <= 0]
    if zero:
        return {"error": "จำนวนและราคาต้องมากกว่า 0 ก่อนส่งจัดซื้อ: " + ", ".join(zero[:5])}
    from app.models import Procurement
    old = db.get(Procurement, tp.procurement_id) if tp.procurement_id else None
    _changed = old is not None and _book_proc_changed(old, groups)
    _was_approved = False
    if _changed:
        if old.status in ("ตรวจรับแล้ว", "เบิกจ่ายแล้ว"):
            return {"error": f"เรื่องจัดซื้อเดิม{old.status} แก้รายการหรือวงเงินไม่ได้ ถ้าต้องซื้อเพิ่มให้ทำเรื่องใหม่"}
        from app.services import approval as appr
        approved = (old.status or "ร่าง") != "ร่าง" or any(
            st["code"] in ("approved", "signed", "pending") for st in appr.proc_states(db, old))
        if approved and confirm != "1":
            new_total = sum(float(it["price"]) * float(it["qty"]) for _, items in groups for it in items)
            return {"confirm": f"เรื่องจัดซื้อเดิมอนุมัติแล้ว วงเงินจะเปลี่ยนจาก {float(old.total_amount or 0):,.2f} "
                               f"เป็น {new_total:,.2f} บาท เรื่องจะกลับเป็นร่างและต้องส่งอนุมัติใหม่ ทำต่อไหม"}
        _was_approved = bool(approved)
        if approved:
            old.status = "ร่าง"
    was_new = old is None
    proc = _sync_book_procurement(db, tp, groups)
    if was_new or _changed:
        import json as _json
        from datetime import datetime as _dt
        log = _jload_safe(tp.sync_log, []) or []
        log.append({"at": _dt.now().isoformat(timespec="minutes"), "kind": "create" if was_new else "update",
                    "total": float(proc.total_amount or 0), "items": len(proc.items),
                    "reset": bool(not was_new and _was_approved)})
        tp.sync_log = _json.dumps(log[-30:], ensure_ascii=False)
        db.commit()
    return {"procurement_id": proc.id, "url": f"/procurement/{proc.id}",
            "items": len(proc.items), "amount": proc.total_amount}
