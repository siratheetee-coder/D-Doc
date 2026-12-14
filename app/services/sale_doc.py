# -*- coding: utf-8 -*-
"""
sale_doc.py - ออกใบเสนอราคา / ใบเสร็จรับเงิน (Word) จากข้อมูลผู้ขาย (seller_config) + ลูกค้า (lead)
ฟอนต์ TH Sarabun + โลโก้ + รวมเป็นตัวอักษร (บาทถ้วน)
"""
from pathlib import Path
from datetime import datetime, timedelta

from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn

from app.services.doc_page import set_a4

from app.database import get_data_dir
from app.thai_utils import thai_date, bahttext

THAI_FONT = "TH Sarabun New"
_STATIC = Path(__file__).resolve().parent.parent / "static"
BLUE = RGBColor(0x1d, 0x4e, 0xd8)



def _lead_years(lead) -> int:
    """จำนวนปีของแพ็กเกจในคำขอ (lead เก่าไม่มีค่า = 1 ปี)"""
    try:
        y = int(lead.get("years") or 1)
    except (TypeError, ValueError):
        return 1
    return y if y in (1, 3, 5) else 1

def _rows(lead) -> list:
    """รายการในใบ: ใบรวมหลายโรงเรียนส่ง lead["items"] มา (desc, qty, amount) ไม่งั้นเป็น 1 รายการตามแพ็กเกจ"""
    items = lead.get("items")
    if items:
        return [(str(i.get("desc", "")), str(i.get("qty", "")), float(i.get("amount") or 0)) for i in items]
    y = _lead_years(lead)
    desc = ("ค่าบริการระบบบริหารงานเอกสารโรงเรียน Easy Ekkasan - " + (lead.get("packages") or "ครบทุกงาน")
            + (f" (ระยะเวลา {y} ปี ชำระครั้งเดียว)" if y > 1 else " (สมาชิกรายปี)"))
    return [(desc, f"{y} ปี", float(lead.get("amount") or 0))]


WHT_MIN = 10000


def wht_lines(amount: float, is_q: bool) -> list:
    """หมายเหตุหักภาษี ณ ที่จ่าย 1% (ค่าบริการ ยอดตั้งแต่ 10,000 บาทต่อครั้ง)"""
    if (amount or 0) < WHT_MIN:
        return []
    tax = round(amount * 0.01, 2)
    net = amount - tax
    if is_q:
        return ["ภาษีหัก ณ ที่จ่าย: เป็นค่าบริการ ยอดตั้งแต่ 10,000 บาท ผู้ซื้อหักภาษี ณ ที่จ่าย 1% เป็นเงิน "
                + _fmt(tax) + " บาท",
                "ยอดโอนสุทธิ " + _fmt(net) + " บาท และขอหนังสือรับรองการหักภาษี ณ ที่จ่าย (50 ทวิ) ส่งให้ผู้ขาย"]
    return ["หักภาษี ณ ที่จ่าย 1% (ค่าบริการ) " + _fmt(tax) + " บาท ได้รับเงินสุทธิ " + _fmt(net) + " บาท",
            "ผู้ซื้อส่งหนังสือรับรองการหักภาษี ณ ที่จ่าย (50 ทวิ) ให้ผู้ขาย"]


def _safe(text: str) -> str:
    from app.services.filenames import fit_name
    return fit_name(_safe_chars(text))


def _safe_chars(text: str) -> str:
    for ch in '<>:"/\\|?*':
        text = text.replace(ch, "_")
    return text.strip()


def _fmt(v) -> str:
    return "{:,.2f}".format(v or 0)


def _run(p, text, *, bold=False, size=14, color=None):
    r = p.add_run(text)
    r.bold = bold
    r.font.size = Pt(size)
    r.font.name = THAI_FONT
    if color is not None:
        r.font.color.rgb = color
    r._element.rPr.rFonts.set(qn("w:cs"), THAI_FONT)
    r._element.rPr.rFonts.set(qn("w:ascii"), THAI_FONT)
    r._element.rPr.rFonts.set(qn("w:hAnsi"), THAI_FONT)
    return r


def _p(doc, text="", *, align="left", bold=False, size=14, after=2, color=None):
    p = doc.add_paragraph()
    p.alignment = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
                   "right": WD_ALIGN_PARAGRAPH.RIGHT}[align]
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(0)
    if text:
        _run(p, text, bold=bold, size=size, color=color)
    return p


def _set_cell(cell, text, *, bold=False, align="left", size=13.5, fill=None):
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
                   "right": WD_ALIGN_PARAGRAPH.RIGHT}[align]
    p.paragraph_format.space_after = Pt(0)
    _run(p, text, bold=bold, size=size)
    if fill is not None:
        shd = cell._tc.get_or_add_tcPr().makeelement(qn("w:shd"), {
            qn("w:val"): "clear", qn("w:color"): "auto", qn("w:fill"): fill})
        cell._tc.get_or_add_tcPr().append(shd)


def _header(doc, seller, title, doc_no, doc_date):
    """หัวเอกสาร: โลโก้+ผู้ขาย (ซ้าย) / ชื่อเอกสาร+เลขที่+วันที่ (ขวา)"""
    t = doc.add_table(rows=1, cols=2)
    t.autofit = False
    t.columns[0].width = Cm(11.0)
    t.columns[1].width = Cm(6.5)
    left, right = t.rows[0].cells
    left.width = Cm(11.0); right.width = Cm(6.5)

    # ซ้าย: โลโก้ + ข้อมูลผู้ขาย
    logo = _STATIC / "logo-ekkasan.png"
    lp = left.paragraphs[0]; lp.paragraph_format.space_after = Pt(2)
    if logo.exists():
        try:
            lp.add_run().add_picture(str(logo), height=Cm(1.3))
        except Exception:
            pass
    _run(lp, "  Easy Ekkasan", bold=True, size=20, color=BLUE)
    _set_cell_lines(left, [
        (seller.get("name", ""), True, 15),
        (seller.get("address", ""), False, 13.5),
        (f"เลขประจำตัวผู้เสียภาษี {seller.get('tax_id','')}", False, 13.5),
        (f"โทร. {seller.get('phone','')}" + (f"  อีเมล {seller['email']}" if seller.get("email") else ""), False, 13.5),
    ])

    # ขวา: ชื่อเอกสาร + เลขที่ + วันที่
    rp = right.paragraphs[0]; rp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    rp.paragraph_format.space_after = Pt(4)
    _run(rp, title, bold=True, size=22, color=BLUE)
    _set_cell_lines(right, [
        (f"เลขที่  {doc_no}", False, 14),
        (f"วันที่  {thai_date(doc_date)}", False, 14),
    ], align="right")
    _no_borders(t)


def _set_cell_lines(cell, lines, align="left"):
    a = {"left": WD_ALIGN_PARAGRAPH.LEFT, "right": WD_ALIGN_PARAGRAPH.RIGHT,
         "center": WD_ALIGN_PARAGRAPH.CENTER}[align]
    for text, bold, size in lines:
        p = cell.add_paragraph()
        p.alignment = a
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.space_before = Pt(0)
        _run(p, text, bold=bold, size=size)


def _no_borders(table):
    tblPr = table._element.tblPr
    borders = tblPr.makeelement(qn("w:tblBorders"), {})
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        borders.append(tblPr.makeelement(qn("w:" + edge), {qn("w:val"): "none"}))
    tblPr.append(borders)


def _customer_box(doc, label, lead):
    _p(doc, "", after=4)
    box = doc.add_table(rows=1, cols=1)
    box.style = "Table Grid"
    c = box.rows[0].cells[0]
    _set_cell(c, "", size=6)
    lines = [(f"{label}  {lead.get('school_name') or '-'}", True, 14.5)]
    if lead.get("address"):
        lines.append((f"ที่อยู่  {lead['address']}", False, 13.5))
    if lead.get("tax_id"):
        lines.append((f"เลขประจำตัวผู้เสียภาษี  {lead['tax_id']}", False, 13.5))
    contact = []
    if lead.get("contact_name"):
        contact.append("ผู้ติดต่อ " + lead["contact_name"])
    if lead.get("phone"):
        contact.append("โทร. " + lead["phone"])
    if contact:
        lines.append(("  ·  ".join(contact), False, 13.5))
    _set_cell_lines(c, lines)


def _items_table(doc, lead):
    rows = _rows(lead)
    amount = sum(r[2] for r in rows)
    headers = ["ลำดับ", "รายการ", "จำนวน", "ราคาต่อหน่วย", "จำนวนเงิน (บาท)"]
    widths = [Cm(1.4), Cm(8.6), Cm(1.9), Cm(2.7), Cm(2.9)]
    table = doc.add_table(rows=1, cols=5)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for i, (h, w) in enumerate(zip(headers, widths)):
        _set_cell(table.rows[0].cells[i], h, bold=True, align="center", fill="DCE6F7")
        table.rows[0].cells[i].width = w
    for n, (desc, qty, amt) in enumerate(rows, 1):
        r = table.add_row().cells
        _set_cell(r[0], str(n), align="center")
        _set_cell(r[1], desc)
        _set_cell(r[2], qty, align="center")
        _set_cell(r[3], _fmt(amt), align="right")
        _set_cell(r[4], _fmt(amt), align="right")
        for i, w in enumerate(widths):
            r[i].width = w
    # เว้นแถวว่างให้ดูเป็นตารางจริง (รายการน้อย)
    for _ in range(max(0, 3 - len(rows))):
        e = table.add_row().cells
        for i, w in enumerate(widths):
            _set_cell(e[i], ""); e[i].width = w
    # แถวรวม
    tot = table.add_row().cells
    tot[0].merge(tot[3])
    _set_cell(tot[0], "รวมเป็นเงินทั้งสิ้น", bold=True, align="right")
    _set_cell(tot[4], _fmt(amount), bold=True, align="right")
    for i, w in enumerate(widths):
        try:
            tot[i].width = w
        except Exception:
            pass
    _p(doc, f"({bahttext(amount)})", align="center", bold=True, size=14, after=6)
    return amount


def _sign2(doc, seller, left_role, right_role, left_name=""):
    """ช่องลงนาม 2 คอลัมน์: ซ้าย=ผู้สั่งซื้อ(ลูกค้า) / ขวา=ผู้เสนอราคาหรือผู้รับเงิน(ผู้ขาย)"""
    _p(doc, "", after=16)
    t = doc.add_table(rows=1, cols=2)
    t.autofit = False
    t.columns[0].width = Cm(8.6); t.columns[1].width = Cm(8.6)
    blank_name = "(...........................................)"
    cols = [(t.rows[0].cells[0], left_role, (f"( {left_name} )" if left_name else blank_name)),
            (t.rows[0].cells[1], right_role, f"( {seller.get('signer','')} )")]
    for cell, role, name in cols:
        cell.width = Cm(8.6)
        if role == right_role and seller.get('signature_path'):
            p = cell.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(0)
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1
            from PIL import Image
            from app.services.seller_signature import clean_signature
            import io
            with Image.open(seller['signature_path']) as source:
                signature = clean_signature(source)
                scale = min(3.5 / signature.width, 1.2 / signature.height)
                width, height = signature.width * scale, signature.height * scale
            buffer = io.BytesIO()
            signature.save(buffer, 'PNG'); buffer.seek(0)
            p.add_run().add_picture(buffer, width=Cm(width), height=Cm(height))
        _set_cell_lines(cell, [
            ("ลงชื่อ ...........................................", False, 14),
            (name, False, 14),
            (role, False, 14),
        ], align="center")
    _no_borders(t)


def _finish(doc, fname):
    out_dir = get_data_dir() / "documents"
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        path = out_dir / fname
        _finish_before_save(doc)
        doc.save(str(path))
        return str(path)
    except OSError:
        import tempfile
        path = Path(tempfile.gettempdir()) / fname
        _finish_before_save(doc)
        doc.save(str(path))
        return str(path)


def _base_doc():
    doc = Document(); set_a4(doc)
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Cm(1.8)
    sec.top_margin = Cm(1.3)
    sec.bottom_margin = Cm(1.3)
    base = doc.styles["Normal"]
    base.font.name = THAI_FONT
    base.font.size = Pt(14)
    base._element.rPr.rFonts.set(qn("w:cs"), THAI_FONT)
    return doc


# ---------------- ใบเสนอราคา ----------------
def render_quotation(lead, seller, doc_no, doc_date=None) -> str:
    doc_date = doc_date or datetime.now()
    doc = _base_doc()
    _header(doc, seller, "ใบเสนอราคา", doc_no, doc_date)
    _p(doc, "", after=2)
    _customer_box(doc, "เรียน", lead)
    _p(doc, "", after=4)
    _p(doc, "มีความยินดีเสนอราคาค่าบริการ ตามรายการดังต่อไปนี้",
       align="left", after=6)
    amount = _items_table(doc, lead)
    valid = int(seller.get("quote_valid_days", 30) or 30)
    _p(doc, f"เงื่อนไข: ยืนราคา {valid} วัน นับจากวันที่ในใบเสนอราคา",
       align="left", size=13.5, after=2)
    for t in wht_lines(amount, True):
        _p(doc, t, align="left", size=13.5, after=2)
    _sign2(doc, seller, "ผู้สั่งซื้อ", "ผู้เสนอราคา", left_name=lead.get("contact_name", ""))
    return _finish(doc, _safe(f"ใบเสนอราคา_{doc_no}_{lead.get('school_name','')}") + ".docx")


# ---------------- ใบเสร็จรับเงิน ----------------
def render_receipt(lead, seller, doc_no, doc_date=None) -> str:
    doc_date = doc_date or datetime.now()
    doc = _base_doc()
    _header(doc, seller, "ใบเสร็จรับเงิน", doc_no, doc_date)
    _p(doc, "", after=2)
    _customer_box(doc, "ได้รับเงินจาก", lead)
    _p(doc, "", after=4)
    _p(doc, "ได้รับชำระเงินค่าบริการ ตามรายการดังต่อไปนี้", align="left", after=6)
    amount = _items_table(doc, lead)
    _p(doc, "การชำระเงิน: โอนเงินผ่านพร้อมเพย์/ธนาคาร ได้รับเงินไว้เป็นการถูกต้องเรียบร้อยแล้ว",
       align="left", size=13.5, after=2)
    for t in wht_lines(amount, False):
        _p(doc, t, align="left", size=13.5, after=2)
    _p(doc, "หมายเหตุ: ผู้ขายไม่ได้จดทะเบียนภาษีมูลค่าเพิ่ม จำนวนเงินข้างต้นไม่รวมภาษีมูลค่าเพิ่ม",
       align="left", size=12.5, after=2)
    _sign2(doc, seller, "ผู้สั่งซื้อ", "ผู้รับเงิน", left_name=lead.get("contact_name", ""))
    return _finish(doc, _safe(f"ใบเสร็จรับเงิน_{doc_no}_{lead.get('school_name','')}") + ".docx")


# ==================== เวอร์ชัน PDF (Pillow -> PDF, ฟอนต์ Prompt ฝังในรีโป) ====================
_FONT_DIR = _STATIC / "fonts"
_A4 = (1240, 1754)          # A4 ที่ 150 dpi
_ML = 106                   # ขอบซ้าย/ขวา ~1.8 ซม.
_MR = _A4[0] - _ML          # ขอบขวา = 1134
_INK = (15, 23, 42)
_MUT = (91, 107, 132)
_PBLUE = (29, 78, 216)
_PLINE = (208, 215, 226)
_HEADBG = (220, 230, 247)


def _pf(size, w="reg"):
    from PIL import ImageFont
    fn = {"reg": "Prompt-Regular.ttf", "med": "Prompt-Medium.ttf",
          "semi": "Prompt-SemiBold.ttf", "bold": "Prompt-Bold.ttf"}[w]
    return ImageFont.truetype(str(_FONT_DIR / fn), int(size))


def _wrap(d, text, font, max_w):
    words = (text or "").split(" ")
    lines, cur = [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if d.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur); cur = wd
    if cur:
        lines.append(cur)
    return lines or [""]


def _cx_an(cols, i, align):
    cx = {"l": cols[i] + 14, "c": (cols[i] + cols[i + 1]) // 2, "r": cols[i + 1] - 14}[align]
    an = {"l": "lm", "c": "mm", "r": "rm"}[align]
    return cx, an


def _render_sale_pdf(lead, seller, doc_no, doc_date, kind):
    from PIL import Image, ImageDraw
    is_q = (kind == "quotation")
    img = Image.new("RGB", _A4, "white")
    d = ImageDraw.Draw(img)
    y = 92

    # ---- โลโก้ + ชื่อแบรนด์ (ซ้าย) ----
    dx = _ML
    logo = _STATIC / "logo-ekkasan.png"
    if logo.exists():
        try:
            lg = Image.open(logo).convert("RGBA")
            h = 74; w = int(lg.width * h / lg.height)
            lg = lg.resize((w, h))
            img.paste(lg, (_ML, y), lg)
            dx = _ML + w + 12
        except Exception:
            dx = _ML
    d.text((dx, y + 10), "Easy Ekkasan", font=_pf(54, "bold"), fill=_PBLUE, anchor="la")

    # ---- ชื่อเอกสาร + เลขที่ + วันที่ (ขวา) ----
    d.text((_MR, y), "ใบเสนอราคา" if is_q else "ใบเสร็จรับเงิน", font=_pf(52, "bold"), fill=_PBLUE, anchor="ra")
    d.text((_MR, y + 66), "เลขที่  " + doc_no, font=_pf(28), fill=_INK, anchor="ra")
    d.text((_MR, y + 102), "วันที่  " + thai_date(doc_date), font=_pf(28), fill=_INK, anchor="ra")

    # ---- ข้อมูลผู้ขาย (ใต้โลโก้) ----
    y2 = y + 92
    email = ("  อีเมล " + seller["email"]) if seller.get("email") else ""
    seller_lines = [(seller.get("name", ""), _pf(30, "semi")),
                    (seller.get("address", ""), _pf(25)),
                    ("เลขประจำตัวผู้เสียภาษี " + str(seller.get("tax_id", "")), _pf(25)),
                    ("โทร. " + str(seller.get("phone", "")) + email, _pf(25))]
    for txt, f in seller_lines:
        d.text((_ML, y2), txt, font=f, fill=_INK, anchor="la"); y2 += 37
    y = max(y2, y + 150) + 6
    d.line([(_ML, y), (_MR, y)], fill=_PBLUE, width=3); y += 22

    # ---- กล่องข้อมูลลูกค้า ----
    label = "เรียน" if is_q else "ได้รับเงินจาก"
    cust = [(label + "  " + (lead.get("school_name") or "-"), True)]
    if lead.get("address"):
        cust.append(("ที่อยู่  " + lead["address"], False))
    if lead.get("tax_id"):
        cust.append(("เลขประจำตัวผู้เสียภาษี  " + lead["tax_id"], False))
    c2 = []
    if lead.get("contact_name"):
        c2.append("ผู้ติดต่อ " + lead["contact_name"])
    if lead.get("phone"):
        c2.append("โทร. " + lead["phone"])
    if c2:
        cust.append(("   ".join(c2), False))
    box_lines = []
    for text, hd in cust:
        for wl in _wrap(d, text, _pf(27, "semi" if hd else "reg"), _MR - _ML - 40):
            box_lines.append((wl, hd))
    box_h = 20 + len(box_lines) * 36 + 8
    d.rounded_rectangle([(_ML, y), (_MR, y + box_h)], radius=12, outline=_PLINE, width=2)
    yy = y + 16
    for wl, hd in box_lines:
        d.text((_ML + 20, yy), wl, font=_pf(27, "semi" if hd else "reg"), fill=_INK, anchor="la"); yy += 36
    y += box_h + 24

    # ---- ข้อความนำ ----
    intro = ("มีความยินดีเสนอราคาค่าบริการ ตามรายการดังต่อไปนี้" if is_q
             else "ได้รับชำระเงินค่าบริการ ตามรายการดังต่อไปนี้")
    d.text((_ML, y), intro, font=_pf(27), fill=_INK, anchor="la"); y += 46

    # ---- ตารางรายการ ----
    rows = _rows(lead)
    amount = sum(r[2] for r in rows)
    cols = [_ML, 180, 726, 858, 1000, _MR]
    heads = ["ลำดับ", "รายการ", "จำนวน", "ราคาต่อหน่วย", "จำนวนเงิน"]
    aligns = ["c", "l", "c", "r", "r"]
    cf = _pf(26)
    hh = 48
    d.rectangle([(_ML, y), (_MR, y + hh)], fill=_HEADBG)
    for i, h in enumerate(heads):
        cx, an = _cx_an(cols, i, aligns[i])
        d.text((cx, y + hh // 2), h, font=_pf(26, "semi"), fill=_INK, anchor=an)
    top = y
    y += hh
    for n, (desc, qty, amt) in enumerate(rows, 1):
        dlines = _wrap(d, desc, cf, cols[2] - cols[1] - 28)
        row_h = max(48, 20 + len(dlines) * 34)
        vals = [str(n), None, qty, _fmt(amt), _fmt(amt)]
        for i, v in enumerate(vals):
            if i == 1:
                ty = y + 14
                for dl in dlines:
                    d.text((cols[1] + 14, ty), dl, font=cf, fill=_INK, anchor="la"); ty += 34
                continue
            cx, an = _cx_an(cols, i, aligns[i])
            d.text((cx, y + row_h // 2), v, font=cf, fill=_INK, anchor=an)
        y += row_h
        if n < len(rows):
            d.line([(_ML, y), (_MR, y)], fill=_PLINE, width=1)
    trh = 50
    d.rectangle([(_ML, y), (_MR, y + trh)], fill=(241, 245, 249))
    d.text((cols[4] - 14, y + trh // 2), "รวมเป็นเงินทั้งสิ้น", font=_pf(26, "semi"), fill=_INK, anchor="rm")
    d.text((_MR - 14, y + trh // 2), _fmt(amount), font=_pf(26, "semi"), fill=_INK, anchor="rm")
    d.rectangle([(_ML, top), (_MR, y + trh)], outline=_PLINE, width=2)
    for cx in cols[1:-1]:
        d.line([(cx, top), (cx, y)], fill=_PLINE, width=1)
    d.line([(_ML, top + hh), (_MR, top + hh)], fill=_PLINE, width=1)
    d.line([(_ML, y), (_MR, y)], fill=_PLINE, width=1)
    y += trh + 10
    d.text(((_ML + _MR) // 2, y), "(" + bahttext(amount) + ")", font=_pf(27, "semi"), fill=_INK, anchor="ma"); y += 52

    # ---- เงื่อนไข / หมายเหตุ ----
    if is_q:
        valid = int(seller.get("quote_valid_days", 30) or 30)
        d.text((_ML, y), "เงื่อนไข: ยืนราคา %d วัน นับจากวันที่ในใบเสนอราคา" % valid, font=_pf(25), fill=_INK, anchor="la"); y += 44
        for t in wht_lines(amount, True):
            d.text((_ML, y), t, font=_pf(24), fill=_INK, anchor="la"); y += 38
    else:
        d.text((_ML, y), "การชำระเงิน: โอนเงินผ่านพร้อมเพย์/ธนาคาร ได้รับเงินไว้เป็นการถูกต้องเรียบร้อยแล้ว", font=_pf(25), fill=_INK, anchor="la"); y += 38
        for t in wht_lines(amount, False):
            d.text((_ML, y), t, font=_pf(24), fill=_INK, anchor="la"); y += 38
        d.text((_ML, y), "หมายเหตุ: ผู้ขายไม่ได้จดทะเบียนภาษีมูลค่าเพิ่ม จำนวนเงินข้างต้นไม่รวมภาษีมูลค่าเพิ่ม", font=_pf(23), fill=_MUT, anchor="la"); y += 44

    # ---- ลงนาม 2 คอลัมน์ ----
    y = max(y + 40, _A4[1] - 300)
    right_role = "ผู้เสนอราคา" if is_q else "ผู้รับเงิน"
    left_name = lead.get("contact_name", "")
    cxs = [_ML + (_MR - _ML) // 4, _ML + 3 * (_MR - _ML) // 4]
    names = [("( " + left_name + " )") if left_name else "(...........................................)",
             "( " + str(seller.get("signer", "")) + " )"]
    roles = ["ผู้สั่งซื้อ", right_role]
    for cx, nm, role in zip(cxs, names, roles):
        if role == right_role and seller.get('signature_path'):
            from PIL import Image
            from app.services.seller_signature import clean_signature
            with Image.open(seller['signature_path']) as source:
                signature = clean_signature(source)
            signature.thumbnail((240, 80))
            # Pillow's ascender anchor places the dotted baseline below y.
            baseline = d.textbbox((cx, y), "ลงชื่อ ...........................................", font=_pf(26), anchor="ma")[3]
            img.paste(signature, (cx + 18 - signature.width // 2, baseline - signature.height - 2), signature)
        d.text((cx, y), "ลงชื่อ ...........................................", font=_pf(26), fill=_INK, anchor="ma")
        d.text((cx, y + 46), nm, font=_pf(26), fill=_INK, anchor="ma")
        d.text((cx, y + 90), role, font=_pf(26), fill=_INK, anchor="ma")

    out_dir = get_data_dir() / "documents"; out_dir.mkdir(parents=True, exist_ok=True)
    title = "ใบเสนอราคา" if is_q else "ใบเสร็จรับเงิน"
    fname = _safe(title + "_" + doc_no + "_" + (lead.get("school_name") or "")) + ".pdf"
    try:
        path = out_dir / fname
        img.save(str(path), "PDF", resolution=150.0)
        return str(path)
    except OSError:
        import tempfile
        path = Path(tempfile.gettempdir()) / fname
        img.save(str(path), "PDF", resolution=150.0)
        return str(path)


def render_quotation_pdf(lead, seller, doc_no, doc_date=None) -> str:
    return _render_sale_pdf(lead, seller, doc_no, doc_date or datetime.now(), "quotation")


def render_receipt_pdf(lead, seller, doc_no, doc_date=None) -> str:
    return _render_sale_pdf(lead, seller, doc_no, doc_date or datetime.now(), "receipt")


def _finish_before_save(doc):
    """เว้นที่ให้เซ็น + พยายามให้จบหน้าเดียว (ดู page_fit.finish_doc)"""
    try:
        from app.services.page_fit import finish_doc
        finish_doc(doc)
    except Exception:
        pass
