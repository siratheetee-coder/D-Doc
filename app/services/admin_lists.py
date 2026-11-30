"""รายการรวมของหน้าธุรการ (หนังสือส่ง บันทึกข้อความ คำสั่ง) สำหรับหน้าแบบรายการก่อน

รวมเลขที่ธุรการออกเองกับเลขที่งานอื่นออกจากชุดเลขเดียวกัน ให้เห็นในรายการเดียว
กรองตามงานต้นทางได้ และมีปุ่มเปิดต้นทาง
"""
from app.services.doc_number import doc_year

SOURCE_LABEL = {"admin": "ธุรการ", "procurement": "พัสดุ", "finance": "การเงิน", "lunch": "อาหารกลางวัน",
                "asset_audit": "ตรวจพัสดุประจำปี", "outgoing_register": "ทะเบียนหนังสือส่ง",
                "incoming_register": "ทะเบียนหนังสือรับ"}


def _ext(db, doc_type):
    from app.services.doc_register import records
    return [r for r in records(db) if r.doc_type == doc_type and r.source and r.source != "admin"]


def doc_items(db, doc_type, own_rows, no_field, base):
    """own_rows = แถวที่ธุรการสร้าง (OfficeMemo / SchoolOrder) base = '/admin/memos' หรือ '/admin/orders'"""
    out = []
    for m in own_rows:
        no = getattr(m, no_field) or ""
        out.append({
            "no": no, "date": m.date, "subject": m.subject or "", "to": getattr(m, "to_person", "") or "",
            "source": "admin", "source_label": "ธุรการ", "href": f"{base}/{m.id}",
            "word": "" if m.file_path else f"{base}/{m.id}/generate",
            "file": m.file_path or "", "status": "issued" if no else "draft",
            "year": doc_year(doc_type, m.fiscal_year, no, m.date), "seq": getattr(m, "seq", 0) or 0,
            "own": True,
        })
    for r in _ext(db, doc_type):
        out.append({
            "no": r.full_no or "", "date": r.date, "subject": r.subject or "", "to": "",
            "source": r.source, "source_label": SOURCE_LABEL.get(r.source, r.source), "href": r.href or "",
            "word": "", "file": "", "status": "issued",
            "year": doc_year(doc_type, r.fiscal_year, r.full_no, r.date), "seq": r.seq or 0, "own": False,
        })
    out.sort(key=lambda x: (x["year"] or 0, x["seq"]), reverse=True)
    return out


def outgoing_items(db, cy, letters, officials):
    """ทะเบียนหนังสือส่ง: ลงทะเบียนจากภายนอก (OutgoingLetter) + สร้างในระบบ (OfficialLetter)"""
    out = []
    for r in letters:
        out.append({"kind": "ext", "id": r.id, "no": r.send_no or str(r.send_seq or ""), "seq": r.send_seq or 0,
                    "date": r.date, "to": r.to_org or "", "subject": r.subject or "", "file": r.file_path or "",
                    "href": f"/admin/outgoing/{r.id}/edit"})
    for lt in officials:
        if doc_year("outgoing", lt.fiscal_year, lt.doc_no, lt.date) != cy:
            continue
        out.append({"kind": "sys", "id": lt.id, "no": lt.doc_no or "", "seq": lt.seq or 0,
                    "date": lt.date, "to": lt.to or "", "subject": lt.subject or "", "file": lt.file_path or "",
                    "href": f"/admin/letters/{lt.id}"})
    out.sort(key=lambda x: x["seq"], reverse=True)
    return out
