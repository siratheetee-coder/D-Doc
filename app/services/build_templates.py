"""
build_templates.py
------------------
สร้างไฟล์ "แม่แบบ" .docx (มี placeholder ของ docxtpl) ลงในโฟลเดอร์ app/doc_templates/
ยึดข้อความ/กฎหมายตามฟอร์มจริงของโรงเรียน (โฟลเดอร์ จัดซื้อ/)

รันครั้งเดียวเพื่อสร้าง/อัปเดตแม่แบบ:
    .venv\\Scripts\\python.exe -m app.services.build_templates

ผู้ใช้ปลายทางสามารถเปิดไฟล์แม่แบบใน Word มาแก้หน้าตา/ถ้อยคำได้เอง
(ห้ามลบ {{ ... }} และ {% ... %} ที่เป็นช่องเติมข้อมูล)
"""
from pathlib import Path

from docx import Document
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_LINE_SPACING, WD_BREAK
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

from app.services.doc_page import set_a4

THAI_FONT = "TH Sarabun New"
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "doc_templates"

# ช่องว่างเหนือบรรทัด "ลงชื่อ" (pt) ไว้ให้เซ็นชื่อจริงลงไปได้
# ตัวบีบหน้า (page_fit) จะหวงช่องนี้ไว้จนถึงขั้นสุดท้าย ถ้าจำเป็นจริงจึงค่อยลด
SIGN_GAP = 30
ASSETS_DIR = TEMPLATES_DIR / "assets"
# ไฟล์รูปตราครุฑ (วางไฟล์นี้เองได้ ระบบจะฝังให้อัตโนมัติ) รองรับ .png/.jpg
KRUT_CANDIDATES = ["krut.png", "krut.jpg", "ครุฑ.png", "ครุฑ.jpg"]


def _krut_path():
    """หาไฟล์ตราครุฑในโฟลเดอร์ assets/ (คืน None ถ้าไม่มี)"""
    for name in KRUT_CANDIDATES:
        p = ASSETS_DIR / name
        if p.exists():
            return p
    return None


def _krut_and_title(doc):
    """
    หัวบันทึกข้อความตามระเบียบงานสารบรรณ:
    ตราครุฑ 1.5 ซม. ชิดซ้าย และคำว่า "บันทึกข้อความ" (29pt) อยู่กึ่งกลางระดับเดียวกัน
    ใช้ tab แบบ center ที่กึ่งกลางหน้ากระดาษ
    """
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(2)
    # tab กึ่งกลาง ~8 ซม. (กึ่งกลางพื้นที่พิมพ์บน A4 ขอบ 2.5 ซม.)
    p.paragraph_format.tab_stops.add_tab_stop(Cm(8), WD_TAB_ALIGNMENT.CENTER)
    krut = _krut_path()
    if krut:
        p.add_run().add_picture(str(krut), height=Cm(1.5))
    else:
        rk = p.add_run("[ครุฑ: วางไฟล์ doc_templates/assets/krut.png]")
        rk.font.size = Pt(9)
        rk.font.name = THAI_FONT
    p.add_run("\t")
    rt = p.add_run("บันทึกข้อความ")
    _csize(rt, 29)
    _bcs(rt, True)
    rt.font.name = THAI_FONT
    rt._element.rPr.rFonts.set(qn("w:cs"), THAI_FONT)


def _p_runs(doc, segments, *, indent=None, align=None, tab_cm=None, size=16, after=2):
    """
    ย่อหน้าที่มีหลายช่วงข้อความ (กำหนดตัวหนาแยกได้)
    segments = [(text, bold), ...]  ใช้ "\\t" เพื่อเว้นไป tab stop
    """
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(after)
    if indent is not None:
        p.paragraph_format.first_line_indent = Cm(indent)
    if tab_cm is not None:
        p.paragraph_format.tab_stops.add_tab_stop(Cm(tab_cm), WD_TAB_ALIGNMENT.LEFT)
    if align == "center":
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for text, bold in segments:
        r = p.add_run(text)
        _csize(r, size)
        _bcs(r, bold)
        r.font.name = THAI_FONT
        r._element.rPr.rFonts.set(qn("w:cs"), THAI_FONT)
    return p


def _hr(doc):
    """เส้นขีดคั่นใต้หัวเรื่องบันทึกข้อความ - ยกเลิกแล้ว (เอาออกทุก template เพื่อประหยัดพื้นที่)
    คงฟังก์ชันไว้เพื่อให้จุดที่เรียกใช้เดิมยังทำงานได้ แต่ไม่วาดเส้น/ไม่เพิ่มย่อหน้า"""
    return

LEGAL_INTRO = (
    "งานพัสดุได้ตรวจสอบแล้วเห็นควรจัด{{ proc_type }}ตามเสนอ และเพื่อให้เป็นไปตาม"
    "พระราชบัญญัติการจัดซื้อจัดจ้างและการบริหารพัสดุภาครัฐ พ.ศ. 2560 มาตรา 56 วรรคหนึ่ง (2) (ข) "
    "และระเบียบกระทรวงการคลังว่าด้วยการจัดซื้อ/จัดจ้างและบริหารพัสดุภาครัฐ พ.ศ. 2560 "
    "ข้อ 22 ข้อ 79 ข้อ 25 (5) และกฎกระทรวงวงเงินการจัดซื้อจัดจ้างพัสดุโดยวิธีเฉพาะเจาะจง "
    "วงเงินการจัดซื้อจัดจ้างที่ไม่ทำข้อตกลงเป็นหนังสือ และวงเงินการจัดซื้อจัดจ้างในการ"
    "แต่งตั้งผู้ตรวจรับพัสดุ พ.ศ. 2560 ข้อ 1 และ ข้อ 5 จึงรายงานขอ{{ proc_type }} ดังนี้"
)


def _margins(doc):
    """ตั้งระยะขอบกระดาษตามมาตรฐานหนังสือราชการไทย
    แนวตั้ง: ซ้าย 3.0 / ขวา 1.5 -> พื้นที่พิมพ์ 16.5 ซม.
    แนวนอน: ซ้าย-ขวา 1.5 -> พื้นที่พิมพ์ 26.7 ซม. (ตารางทะเบียนคุมกว้าง ไม่ต้องเผื่อขอบเย็บเล่ม)
    * ต้องคงแนวกระดาษเดิมไว้ ห้ามบังคับเป็นแนวตั้งเสมอ ไม่งั้นเอกสารแนวนอนจะกลายเป็นแนวตั้งและตารางล้น"""
    for s in doc.sections:
        land = s.orientation == WD_ORIENT.LANDSCAPE
        # A4 (ไม่ใช่ Letter ที่เป็นค่าปริยายของ python-docx)
        s.page_width, s.page_height = (Cm(29.7), Cm(21.0)) if land else (Cm(21.0), Cm(29.7))
        s.left_margin = Cm(1.5) if land else Cm(3.0)
        s.right_margin = Cm(1.5)     # แคบลงจาก 2.5 ให้พื้นที่พิมพ์กว้างขึ้น กันตารางล้น
        s.top_margin = Cm(1.5)
        s.bottom_margin = Cm(1.3)    # แคบลงจาก 2.0 ให้ตัวอักษรลงได้ในหน้าเดียว


def _font(doc):
    _margins(doc)
    style = doc.styles["Normal"]
    style.font.name = THAI_FONT
    style.font.size = Pt(16)   # มาตรฐานงานสารบรรณ: 16 pt
    # ระยะห่างบรรทัด 1.0 (single) และไม่เว้นช่องว่างท้ายย่อหน้าโดยปริยาย
    pf = style.paragraph_format
    pf.line_spacing = 1.0
    pf.line_spacing_rule = WD_LINE_SPACING.SINGLE
    pf.space_before = Pt(0)
    pf.space_after = Pt(0)
    rpr = style.element.get_or_add_rPr()
    rfonts = rpr.get_or_add_rFonts()
    for k in ("w:cs", "w:ascii", "w:hAnsi", "w:eastAsia"):
        rfonts.set(qn(k), THAI_FONT)
    # กำกับภาษาไทย (th-TH) เพื่อให้ Word ตัดคำไทยด้วยพจนานุกรม
    # -> บรรทัดเติมเต็ม ไม่เกิดการยืดช่องว่าง/อักษรเวลาจัดชิดขอบ
    lang = OxmlElement("w:lang")
    lang.set(qn("w:val"), "th-TH")
    lang.set(qn("w:bidi"), "th-TH")
    lang.set(qn("w:eastAsia"), "th-TH")
    rpr.append(lang)
    # เปิดการตัดคำแบบ complex script (ภาษาไทย)
    style.font.complex_script = True
    # สำคัญ: ภาษาไทยใช้ขนาดจาก szCs (complex script) ต้องตั้งคู่กับ sz เสมอ
    # ไม่งั้น Word จะ fallback เป็น 11pt
    _set_szcs(rpr, 16)


def _set_szcs(rpr, pt):
    """ตั้งค่า w:szCs (ขนาดฟอนต์ complex script) เป็น pt - แก้ปัญหาไทยกลายเป็น 11pt"""
    szcs = rpr.find(qn("w:szCs"))
    if szcs is None:
        szcs = OxmlElement("w:szCs")
        rpr.append(szcs)
    szcs.set(qn("w:val"), str(int(pt * 2)))   # หน่วยเป็นครึ่งพอยต์


def _csize(run, pt):
    """ตั้งขนาดฟอนต์ของ run ทั้ง sz (ปกติ) และ szCs (ภาษาไทย/complex) ให้ตรงกัน"""
    run.font.size = Pt(pt)
    _set_szcs(run._element.get_or_add_rPr(), pt)


def _bcs(run, bold):
    """ตั้งตัวหนาให้ครบทั้ง w:b (ปกติ) และ w:bCs (ภาษาไทย/complex script)
    สำคัญ: ภาษาไทยจะหนาจริงต่อเมื่อมี w:bCs ด้วย (เหมือน szCs ของขนาดฟอนต์)"""
    run.bold = bold
    rpr = run._element.get_or_add_rPr()
    el = rpr.find(qn("w:bCs"))
    if el is None:
        el = OxmlElement("w:bCs")
        rpr.append(el)
    el.set(qn("w:val"), "true" if bold else "false")


def _save_atomic(doc, out):
    """แม่แบบถูกสร้างใหม่ตอนเปิดระบบ เขียนทับแบบสลับชื่อ กันคำขอที่อ่านอยู่เจอไฟล์ครึ่ง ๆ (BadZipFile)"""
    import os, uuid
    out = Path(out)
    tmp = out.with_name(f".{uuid.uuid4().hex}.tmp.docx")
    try:
        doc.save(str(tmp))
        os.replace(tmp, out)
    finally:
        if tmp.exists():
            tmp.unlink()


def _p(doc, text="", *, align=None, bold=False, size=16, indent=None, before=0, after=2,
       line=None, underline=False):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    if line is not None:
        pf.line_spacing = line
    if indent is not None:
        pf.first_line_indent = Cm(indent)
    if align == "center":
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif align == "right":
        p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    elif align == "justify":
        # ใช้ "จัดกระจายแบบไทย" (thaiDistribute) ไม่ใช่ justify แบบอังกฤษ (both)
        # เพื่อให้กระจายระยะห่างทีละอักษรสม่ำเสมอ ไม่เกิดช่องว่างยักษ์
        p.alignment = WD_ALIGN_PARAGRAPH.THAI_JUSTIFY
    run = p.add_run(text)
    _csize(run, size)
    _bcs(run, bold)
    run.font.underline = underline or None   # หัวข้อในแบบฟอร์มราชการขีดเส้นใต้
    run.font.name = THAI_FONT
    run._element.rPr.rFonts.set(qn("w:cs"), THAI_FONT)
    return p


def _set_cell(cell, text, *, bold=False, align="left", size=14, before=0):
    cell.text = ""
    p = cell.paragraphs[0]
    p.alignment = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
                   "right": WD_ALIGN_PARAGRAPH.RIGHT}[align]
    if before:
        p.paragraph_format.space_before = Pt(before)
    r = p.add_run(text)
    r.font.name = THAI_FONT
    _csize(r, size)
    _bcs(r, bold)
    r._element.rPr.rFonts.set(qn("w:cs"), THAI_FONT)


def _repeat_header_row(row):
    """ตั้งให้แถวนี้เป็น 'หัวตาราง' ที่พิมพ์ซ้ำทุกหน้าเมื่อตารางยาวข้ามหน้า
    (แก้ปัญหารายการเยอะแล้วหัวตารางหายในหน้าถัดไป)"""
    trPr = row._tr.get_or_add_trPr()
    th = OxmlElement("w:tblHeader")
    th.set(qn("w:val"), "true")
    trPr.append(th)


def _no_split_row(row):
    """ห้ามแถวนี้ถูกตัดแบ่งครึ่งข้ามหน้า (เนื้อหาในแถวอยู่หน้าเดียวกันเสมอ)"""
    trPr = row._tr.get_or_add_trPr()
    cs = OxmlElement("w:cantSplit")
    cs.set(qn("w:val"), "true")
    trPr.append(cs)


def _no_borders(table):
    """ลบเส้นขอบตาราง (ใช้กับตารางช่องลงนามให้ดูเป็นบล็อกสะอาด ไม่มีกรอบ)"""
    tblPr = table._element.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{edge}")
        e.set(qn("w:val"), "none")
        borders.append(e)
    tblPr.append(borders)


def _keep_next(paragraph):
    """ย่อหน้านี้ต้องอยู่หน้าเดียวกับสิ่งที่ตามมา (กันลายเซ็นหลุดไปหน้าใหม่ลำพัง)"""
    pPr = paragraph._p.get_or_add_pPr()
    if pPr.find(qn("w:keepNext")) is None:
        e = OxmlElement("w:keepNext")
        e.set(qn("w:val"), "true")
        pPr.append(e)


def _keep_tail(doc, n=3):
    """ตรึงย่อหน้าท้าย ๆ ไว้กับสิ่งที่กำลังจะต่อ (ใช้ก่อนวางบล็อกลงนาม)

    ไล่จากท้ายขึ้นมา ข้ามย่อหน้าว่างเพื่อไม่ให้ไปนับบรรทัดเว้นวรรคเป็นเนื้อหา
    """
    kept = 0
    for p in reversed(doc.paragraphs):
        _keep_next(p)
        if p.text.strip():
            kept += 1
            if kept >= n:
                break


def _sign_table(doc, columns, *, after=6, gap=True, keep=True, sign_gap=0):
    """ช่องลงนามแบบจัดคอลัมน์ด้วยตารางไร้เส้นขอบ (จัดบรรทัดตรงกันเป๊ะ)
    columns = [ [ (text, align), ... ], ... ] แต่ละคอลัมน์คือบล็อกลงนาม 1 ช่อง
    gap=False : ไม่เพิ่มบรรทัดว่างท้ายตาราง (ประหยัดพื้นที่ ให้เนื้อหาอยู่หน้าเดียว)
    keep=False: ไม่ต้องตรึงกับเนื้อหาด้านบน (กรณีตั้งใจให้ขึ้นหน้าใหม่)
    sign_gap  : ช่องว่างเหนือบรรทัด "ลงชื่อ" (pt) ไว้ให้เซ็นชื่อจริงลงไปได้

    ค่าปริยายจะตรึงบล็อกลงนามไว้กับข้อความก่อนหน้า และห้ามตัดแถวข้ามหน้า
    เพื่อไม่ให้ลายเซ็นหลุดไปอยู่คนละหน้ากับเนื้อหา
    """
    n = len(columns)
    if keep:
        _keep_tail(doc)
    table = doc.add_table(rows=1, cols=n)
    _no_borders(table)
    _no_split_row(table.rows[0])
    amap = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
            "right": WD_ALIGN_PARAGRAPH.RIGHT}
    for cell, lines in zip(table.rows[0].cells, columns):
        first = True
        for text, align in lines:
            head = first
            p = cell.paragraphs[0] if first else cell.add_paragraph()
            first = False
            p.alignment = amap[align]
            p.paragraph_format.space_after = Pt(0)
            if sign_gap and head:      # เว้นที่เซ็นเหนือบรรทัด "ลงชื่อ" บรรทัดแรกของช่อง
                p.paragraph_format.space_before = Pt(sign_gap)
            r = p.add_run(text)
            _csize(r, 16)
            r.font.name = THAI_FONT
            r._element.rPr.rFonts.set(qn("w:cs"), THAI_FONT)
    # แถวตั้ง cantSplit ไว้แล้ว บล็อกลงนามจึงอยู่ครบในหน้าเดียวเสมอ
    if gap:
        doc.add_paragraph().paragraph_format.space_after = Pt(after)
    return table


def _cell_line(cell, segments, *, first=False, after=0):
    """เพิ่มบรรทัดในเซลล์ตาราง โดยกำหนดตัวหนาแยกช่วงได้
    segments = [(text, bold), ...]"""
    p = cell.paragraphs[0] if first else cell.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(0)
    for text, bold in segments:
        r = p.add_run(text)
        _csize(r, 16)
        _bcs(r, bold)
        r.font.name = THAI_FONT
        r._element.rPr.rFonts.set(qn("w:cs"), THAI_FONT)
    return p


def _order_header_table(doc):
    """หัวใบสั่งซื้อ/จ้าง แบบ 2 คอลัมน์ (ไร้เส้น):
    ซ้าย = ข้อมูลผู้ขาย/ผู้รับจ้าง | ขวา = เลขที่/วันที่ + ข้อมูลส่วนราชการ
    จัดแนวด้วยตารางเพื่อให้ตรงกันแม้ที่อยู่ยาวหลายบรรทัด
    """
    table = doc.add_table(rows=1, cols=2)
    _no_borders(table)
    table.autofit = False
    table.allow_autofit = False
    left, right = table.rows[0].cells
    # ขยายฝั่งซ้าย (ผู้ขาย/ที่อยู่ยาว) + ดันฝั่งขวาไปทางขวาอีก (รวม 16.25 = พื้นที่พิมพ์ A4)
    left.width = Cm(10.0)
    right.width = Cm(6.25)

    # ===== ซ้าย: ผู้ขาย/ผู้รับจ้าง =====
    _cell_line(left, [("{{ vendor_label }} : ", True), ("{{ vendor_name }}", False)], first=True)
    _cell_line(left, [("ที่อยู่ : ", True), ("{{ vendor_address }}", False)])
    _cell_line(left, [("โทรศัพท์ : ", True), ("{{ vendor_phone }}", False)])
    _cell_line(left, [("เลขประจำตัวผู้เสียภาษี : ", True), ("{{ vendor_tax_id }}", False)])
    _cell_line(left, [("{%p if vendor_bank_set %}", False)])
    _cell_line(left, [("เลขที่บัญชีธนาคาร : ", True), ("{{ vendor_bank }}", False)])
    _cell_line(left, [("{%p endif %}", False)])

    # ===== ขวา: เลขที่/วันที่ + ส่วนราชการ (โรงเรียน) =====
    _cell_line(right, [("{{ order_kind }} เลขที่ : ", True), ("{{ order_no }}", False)], first=True)
    _cell_line(right, [("วันที่ : ", True), ("{{ order_date_thai }}", False)])
    _cell_line(right, [("ส่วนราชการ : ", True), ("{{ school_name }}", False)])
    _cell_line(right, [("ที่อยู่ : ", True), ("{{ school_address }}", False)])
    return table


def _attachment_table(doc):
    """ตารางรายละเอียดแนบท้าย 7 คอลัมน์ (หัวตาราง 2 ชั้น) ตามแบบฟอร์มมาตรฐาน
    ที่ | รายการ | จำนวน | หน่วย | ราคาที่สืบได้ (บาท) | [จำนวนและวงเงินที่ขอครั้งนี้: หน่วยละ | บาท]
    """
    table = doc.add_table(rows=2, cols=7)
    table.style = "Table Grid"
    r0 = table.rows[0].cells
    r1 = table.rows[1].cells
    # คอลัมน์ 0-4: ผสานสองแถวแนวตั้ง
    for i, lab in enumerate(["ที่", "รายการ", "จำนวน", "หน่วย", "ราคาที่สืบได้ (บาท)"]):
        c = r0[i].merge(r1[i])
        _set_cell(c, lab, bold=True, align="center")
    # คอลัมน์ 5-6: หัวรวม + หัวย่อย
    top = r0[5].merge(r0[6])
    _set_cell(top, "จำนวนและวงเงินที่ขอครั้งนี้", bold=True, align="center")
    _set_cell(r1[5], "หน่วยละ", bold=True, align="center")
    _set_cell(r1[6], "บาท", bold=True, align="center")
    _repeat_header_row(table.rows[0])      # หัว 2 ชั้นซ้ำทุกหน้า
    _repeat_header_row(table.rows[1])
    # loop ข้อมูล (docxtpl 3 แถว)
    _set_cell(table.add_row().cells[0], "{%tr for it in items %}")
    drow = table.add_row()
    d = drow.cells
    _no_split_row(drow)
    _set_cell(d[0], "{{ loop.index }}", align="center")
    _set_cell(d[1], "{{ it.name }}")
    _set_cell(d[2], "{{ it.qty }}", align="center")
    _set_cell(d[3], "{{ it.unit }}", align="center")
    _set_cell(d[4], "{{ it.unit_price }}", align="right")
    _set_cell(d[5], "{{ it.unit_price }}", align="right")
    _set_cell(d[6], "{{ it.amount }}", align="right")
    _set_cell(table.add_row().cells[0], "{%tr endfor %}")
    _summary_rows(table, label_cols=[0, 1, 2, 3, 4, 5], value_col=6, total_cols=7)
    # ความกว้างคงที่: ช่อง "รายการ" กว้างสุด (รวม ~16.25 ซม.)
    _fixed_cols(table, [Cm(1.0), Cm(5.6), Cm(1.4), Cm(1.4), Cm(2.2), Cm(2.1), Cm(2.55)])
    return table


def _table_indent(table, cm):
    """กำหนดระยะเยื้องซ้ายของทั้งตาราง (ให้ตารางกรรมการเยื้องเข้าเหมือนเนื้อหา)"""
    tblPr = table._element.tblPr
    ind = OxmlElement("w:tblInd")
    ind.set(qn("w:w"), str(int(Cm(cm).twips)))
    ind.set(qn("w:type"), "dxa")
    tblPr.append(ind)


def _fixed_cols(table, widths):
    """กำหนดความกว้างคอลัมน์แบบคงที่ (ไม่ให้ Word ยืด-หดเอง) ให้ช่อง 'รายการ' กว้างสุด
    widths = list ของ Cm() เรียงตามคอลัมน์ รวมไม่ควรเกิน ~16.25 ซม. (พื้นที่พิมพ์ A4)"""
    table.autofit = False
    table.allow_autofit = False
    tbl = table._element
    tblPr = tbl.tblPr
    # layout แบบคงที่ (ใช้ความกว้างจาก tblGrid ไม่คำนวณจากเนื้อหา)
    layout = tblPr.find(qn("w:tblLayout"))
    if layout is None:
        layout = OxmlElement("w:tblLayout")
        tblPr.append(layout)
    layout.set(qn("w:type"), "fixed")
    # ความกว้างรวมของตาราง
    total = sum(int(w.twips) for w in widths)
    tblW = tblPr.find(qn("w:tblW"))
    if tblW is None:
        tblW = OxmlElement("w:tblW")
        tblPr.append(tblW)
    tblW.set(qn("w:w"), str(total))
    tblW.set(qn("w:type"), "dxa")
    # grid คอลัมน์ (ตัวกำหนดความกว้างจริงภายใต้ fixed layout)
    for g in tbl.findall(qn("w:tblGrid")):
        tbl.remove(g)
    grid = OxmlElement("w:tblGrid")
    for w in widths:
        col = OxmlElement("w:gridCol")
        col.set(qn("w:w"), str(int(w.twips)))
        grid.append(col)
    tblPr.addnext(grid)
    # เผื่อ Word บางรุ่นอ่านจากความกว้างเซลล์ -> ตั้งให้แถวที่จำนวนเซลล์ตรงด้วย
    for row in table.rows:
        cells = row.cells
        if len(cells) == len(widths):
            for c, w in zip(cells, widths):
                c.width = w


def _member_table(doc, list_name, *, prefix="", member_var="m", indent=0.4):
    """ตารางรายชื่อกรรมการแบบไร้เส้นขอบ จัดเป็น 4 คอลัมน์ให้ตรงกัน:
    ลำดับ | ชื่อ | ตำแหน่ง ... | บทบาท (ประธาน/กรรมการ)
    list_name = ชื่อตัวแปร list ในแม่แบบ (เช่น 'inspect_members' / 'spec_members')
    """
    # ความกว้างรวม + ระยะเยื้อง ต้องไม่เกินพื้นที่พิมพ์ A4 (~16.25 ซม.)
    # เลขลำดับแคบ (ให้ชิดชื่อ) · คอลัมน์ตำแหน่งกว้างพอให้ "ตำแหน่ง ครูชำนาญการพิเศษ" อยู่บรรทัดเดียว
    widths = [Cm(0.85), Cm(4.8), Cm(5.6), Cm(4.5)]   # รวม 15.75 ซม.
    table = doc.add_table(rows=1, cols=4)
    _no_borders(table)
    table.autofit = False
    table.allow_autofit = False
    if indent:
        _table_indent(table, indent)

    def setw(cells):
        for c, w in zip(cells, widths):
            c.width = w

    op = table.rows[0].cells
    _set_cell(op[0], "{%%tr for %s in %s %%}" % (member_var, list_name))
    setw(op)
    # เลขลำดับกรรมการเป็น 1. 2. 3. (มีจุดท้าย) - ไม่ใช้รูปแบบ 2.1 2.2
    # มีคนเดียวไม่ต้องใส่เลขลำดับ
    num_text = (prefix + "{{ loop.index }}") if prefix else "{{ (loop.index ~ '.') if loop.length > 1 else '' }}"
    d = table.add_row().cells
    _set_cell(d[0], num_text, align="left", size=16)
    _set_cell(d[1], "{{ %s.name }}" % member_var, size=16)
    _set_cell(d[2], "ตำแหน่ง {{ %s.position }}" % member_var, size=16)
    _set_cell(d[3], "{{ %s.role }}" % member_var, size=16)
    setw(d)
    cl = table.add_row().cells
    _set_cell(cl[0], "{%tr endfor %}")
    setw(cl)
    return table


def build_purchase_request():
    """แม่แบบ: บันทึกข้อความ รายงานขอซื้อ/จ้าง (+ รายละเอียดแนบท้าย)"""
    doc = Document(); set_a4(doc)
    _font(doc)

    # ===== ตราครุฑ (ซ้าย) + "บันทึกข้อความ" (กึ่งกลาง) =====
    _krut_and_title(doc)
    # หัวเรื่อง: label ตัวหนา ตามระเบียบงานสารบรรณ
    _p_runs(doc, [("ส่วนราชการ  ", True), ("{{ school_office }}", False)])
    _p_runs(doc, [("ที่  ", True), ("{{ memo_no }}", False),
                  ("\t", False), ("วันที่ ", True), ("{{ request_date }}", False)],
            tab_cm=7)
    _p_runs(doc, [("เรื่อง  ", True), ("รายงานขอ{{ proc_type }}{{ subject }}", False)])
    # มาตรฐานงานสารบรรณ: ไม่มีเส้นขีดทึบคั่นหัวกระดาษกับเนื้อหา
    _p_runs(doc, [("เรียน  ", True), ("{{ addressee_office }}", False)])

    # ===== เนื้อหา (บีบระยะห่าง after=0 เพื่อให้ทั้งฉบับอยู่หน้าเดียว) =====
    _p(doc,
       "ด้วย {{ department }} มีความประสงค์จะ{{ proc_type }}{{ subject }} จำนวน {{ item_count }} รายการ "
       "จาก{{ budget_source if budget_source.startswith('เงิน') else 'เงิน' ~ budget_source }} ตามโครงการ{{ project_name }} จำนวน {{ total_amount }} บาท "
       "({{ total_baht }}) รายละเอียดดังแนบ",
       align="justify", indent=1.25, after=0)
    _p(doc, LEGAL_INTRO, align="justify", indent=1.25, after=0)

    _p(doc, "1.  เหตุผลและความจำเป็นที่จะต้อง{{ proc_type }} คือ  {{ purpose }}", align="justify", indent=1.25, after=0)
    _p(doc, "2.  รายละเอียดงานที่จะ{{ proc_type }}คือ ... (รายละเอียดตามบันทึกที่แนบ)", indent=1.25, after=0)
    _p(doc, "3.  ราคากลางของ{{ obj_word }}ที่จะ{{ proc_type }} เป็นเงิน  {{ price_ref }}  บาท", indent=1.25, after=0)
    _p(doc, "4.  วงเงินที่จะ{{ proc_type }}ครั้งนี้ จำนวน {{ total_amount }} บาท ({{ total_baht }}) "
       "โดยเบิกจ่ายจาก{{ budget_source if budget_source.startswith('เงิน') else 'เงิน' ~ budget_source }} "
       "ปีงบประมาณ พ.ศ. {{ fiscal_year }}{% if project_name %} โครงการ{{ project_name }}{% endif %}",
       align="justify", indent=1.25, after=0)
    _p(doc, "5.  กำหนดส่งมอบ{{ obj_word }}ภายใน {{ delivery_days }} วัน (การนับวันนับถัดจากวันลงนาม)", indent=1.25, after=0)
    _p(doc,
       "6.  {{ proc_type }}โดยวิธี{{ method }} เนื่องจากการจัดซื้อจัดจ้างพัสดุที่มีการผลิต จำหน่าย "
       "ก่อสร้าง หรือให้บริการทั่วไป และมีวงเงินการจัดซื้อจัดจ้างครั้งหนึ่งไม่เกิน 500,000 บาท "
       "ที่กำหนดในกฎกระทรวง", align="justify", indent=1.25, after=0)
    _p(doc, "7.  หลักเกณฑ์พิจารณาการคัดเลือกข้อเสนอ โดยใช้เกณฑ์ราคา", indent=1.25, after=0)
    _p(doc,
       "8.  ข้อเสนออื่น ๆ เห็นควรแต่งตั้ง{% if inspection_mode == 'single' %}{{ inspector_name }} ตำแหน่ง "
       "{{ inspector_position }} เป็นผู้ตรวจรับ{{ obj_word }}{% else %}คณะกรรมการตรวจรับ{{ obj_word }} ตามรายชื่อท้ายบันทึกนี้{% endif %} "
       "โดยให้มีหน้าที่ตามข้อ 175 ของระเบียบกระทรวงการคลังว่าด้วยการจัดซื้อจัดจ้างและการบริหารพัสดุภาครัฐ "
       "พ.ศ. 2560 และให้ดำเนินการตรวจรับให้แล้วเสร็จโดยเร็วที่สุด", align="justify", indent=1.25, after=0)
    _p(doc, "จึงเรียนมาเพื่อโปรดพิจารณา", indent=1.25, bold=True, after=0)

    # ===== ผู้ตรวจรับ: คนเดียว (โดยอนุโลม) หรือ คณะกรรมการ =====
    _p(doc, "{%p if inspection_mode == 'single' %}")
    _p(doc,
       "อนุมัติให้แต่งตั้ง {{ inspector_name }} ตำแหน่ง {{ inspector_position }} เป็นผู้ตรวจรับ"
       "การจัด{{ proc_type }} โดยใช้บันทึกฉบับนี้แทนคำสั่งแต่งตั้งคณะกรรมการตรวจรับ โดยอนุโลม",
       align="justify", indent=1.25)
    _p(doc, "{%p else %}")
    _p(doc, "เห็นชอบในรายงานขอ{{ proc_type }} ดังกล่าวข้างต้น และอนุมัติให้แต่งตั้งคณะกรรมการตรวจรับ ดังนี้",
       align="justify", indent=1.25)
    _member_table(doc, "inspect_members")
    _p(doc, "{%p endif %}")

    # ===== ลงนาม: เจ้าหน้าที่ / หัวหน้าเจ้าหน้าที่ (จัดคอลัมน์ด้วยตารางไร้เส้น) =====
    # ใช้ gap=False + ระยะ before เล็กน้อย เพื่อประหยัดพื้นที่ให้เนื้อหาอยู่หน้าเดียว
    _sign_table(doc, [
        [("ลงชื่อ.....................................เจ้าหน้าที่", "center"),
         ("( {{ officer_name }} )", "center")],
        [("ลงชื่อ.....................................หัวหน้าเจ้าหน้าที่", "center"),
         ("( {{ head_officer_name }} )", "center")],
    ], gap=False, sign_gap=SIGN_GAP)
    # ===== เห็นชอบ/อนุมัติ โดยผู้อำนวยการ =====
    _p(doc, "(   )  เห็นชอบ        (   )  อนุมัติ", align="center", before=4)
    _p(doc, "ลงชื่อ.................................................", align="center",
       before=SIGN_GAP)
    _p(doc, "( {{ director_name }} )", align="center")
    _p(doc, "{{ director_office }}", align="center")
    # ไม่มีบรรทัด "วันที่" ใต้ชื่อ ผอ. - วันที่อยู่หัวบันทึกแล้ว (ตรงตามแบบฟอร์มจริง)
    # และบรรทัดที่ประหยัดได้ เอาไปเป็นช่องว่างให้เซ็นชื่อแทน

    # ===== รายละเอียดแนบท้าย (ขึ้นหน้าใหม่) =====
    doc.add_page_break()
    _p(doc, "รายละเอียดแนบท้ายบันทึกข้อความ ที่ {{ memo_no }} ลงวันที่ {{ request_date }}",
       align="center", bold=True)
    _p(doc, "สำหรับ{{ attach_for }} จำนวน {{ item_count }} รายการ", align="center", bold=True)
    _p(doc, "{{ school_name }}", align="center", after=4)

    # ตารางรายละเอียดแนบท้าย 7 คอลัมน์ (หัว 2 ชั้น) + แถวสรุป VAT/รวม/คำอ่าน
    _attachment_table(doc)

    _p(doc, "", after=4)
    _sign_table(doc, [
        [("ลงชื่อ.....................................เจ้าหน้าที่", "center"),
         ("( {{ officer_name }} )", "center")],
        [("ลงชื่อ.....................................หัวหน้าเจ้าหน้าที่", "center"),
         ("( {{ head_officer_name }} )", "center")],
    ], sign_gap=SIGN_GAP)

    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "รายงานขอซื้อ.docx"
    _save_atomic(doc, out)
    return out


def build_inspection():
    """
    แม่แบบ: ใบตรวจรับพัสดุ (รวมท่อน 'เสนอผลตรวจรับ + ขออนุมัติเบิกจ่าย' ตามฟอร์มจริง)
    รองรับผู้ตรวจรับคนเดียว และคณะกรรมการตรวจรับ
    หมายเหตุ: วันที่ส่งมอบ/ตรวจรับ/ใบส่งของ เป็นช่องจุดไข่ปลาให้กรอกตอนตรวจรับจริง
    """
    doc = Document(); set_a4(doc)
    _font(doc)

    _p(doc, "ใบตรวจรับ{{ obj_word }}", align="center", bold=True, size=20, after=2)
    _p(doc, "ตามระเบียบกระทรวงการคลังว่าด้วยการจัดซื้อจัดจ้างและการบริหารพัสดุภาครัฐ พ.ศ. 2560 ข้อ 175",
       align="center", bold=True, after=6)
    _p(doc, "เขียนที่ {{ school_name }}", align="right")
    _p(doc, "วันที่ {{ inspect_date_thai }}", align="right", after=6)

    _p(doc,
       "ตามที่{{ school_name }} ได้จัด{{ proc_type }}{{ subject }} จาก {{ vendor_name }} "
       "ตาม{{ order_kind }} เลขที่ {{ order_no }} ลงวันที่ {{ order_date_thai }} "
       "ครบกำหนดส่งมอบวันที่ {{ delivery_due_thai }} บัดนี้ {{ vendor_label }}ได้ส่งมอบ{{ obj_word }} "
       "ตามใบส่งของ เล่มที่ {{ delivery_note_book }} เลขที่ {{ delivery_note_no }} ลงวันที่ {{ inspect_date_thai }} "
       "{{ committee_word }}ได้ตรวจรับ{{ obj_word }}แล้ว ปรากฏว่าถูกต้องครบถ้วนตาม{{ order_kind }}ทุกประการ "
       "โดยส่งมอบเกินกำหนดจำนวน {{ overdue_days }} วัน คิดค่าปรับในอัตราร้อยละ {{ penalty_rate }} ต่อวัน เป็นเงินทั้งสิ้น {{ fine_amount }} บาท "
       "จึงออกหนังสือสำคัญฉบับนี้ให้ไว้ {{ vendor_label }}ควรได้รับเงินเป็นจำนวนเงินทั้งสิ้น "
       "{{ total_amount }} บาท ({{ total_baht }}) ตาม{{ order_kind }}",
       align="justify", indent=1.25)
    _p(doc,
       "จึงขอเสนอรายงานต่อ{{ addressee_office }} เพื่อโปรดทราบ ตามนัยข้อ 175 (4) "
       "แห่งระเบียบกระทรวงการคลังว่าด้วยการจัดซื้อจัดจ้างและการบริหารพัสดุภาครัฐ พ.ศ. 2560",
       align="justify", indent=1.25, after=6)

    # ===== ลงนามผู้ตรวจรับ (คนเดียว / คณะกรรมการ) =====
    _p(doc, "{%p if inspection_mode == 'committee' %}")
    _p(doc, "{%p for m in inspect_members %}")
    _p(doc, "(ลงชื่อ) ........................................... {{ m.role }}", align="center")
    _p(doc, "( {{ m.name }} )", align="center")
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p else %}")
    _p(doc, "(ลงชื่อ) ........................................... ผู้ตรวจรับ{{ obj_word }}", align="center")
    _p(doc, "( {{ inspector_name }} )", align="center")
    _p(doc, "{%p endif %}")

    # ===== เสนอผลการตรวจรับ + ขออนุมัติเบิกจ่าย =====
    _p(doc, "", after=6)
    _p_runs(doc, [("เรียน  ", True), ("{{ addressee_office }}", True)])
    _p(doc,
       "เพื่อโปรดทราบผลการตรวจรับ{{ obj_word }} ค่าจัด{{ proc_type }}{{ subject }} {{ committee_word }}"
       "ได้ดำเนินการตรวจรับ{{ obj_word }}ดังกล่าวเรียบร้อยแล้ว รายละเอียดตามใบตรวจรับ{{ obj_word }}ที่รายงานเสนอ "
       "และขออนุมัติเบิกจ่ายเงินให้{{ vendor_label }} เป็นเงิน {{ total_amount }} บาท ({{ total_baht }})",
       align="justify", indent=1.25, after=4)
    _p(doc, "ลงชื่อ..............................................เจ้าหน้าที่", align="center")
    _p(doc, "( {{ officer_name }} )", align="center", after=4)
    _p(doc, "ความเห็นของหัวหน้าเจ้าหน้าที่")
    _p(doc, "..............................................................................................................")
    _p(doc, "ลงชื่อ.............................................หัวหน้าเจ้าหน้าที่", align="center")
    _p(doc, "( {{ head_officer_name }} )", align="center", after=6)
    _p(doc, "คำสั่ง     (   ) ทราบ      (   ) อนุมัติ", indent=1.25)
    _p(doc, "ลงชื่อ.................................................", align="center")
    _p(doc, "( {{ director_name }} )", align="center")
    _p(doc, "{{ director_office }}", align="center")

    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "ใบตรวจรับพัสดุ.docx"
    _save_atomic(doc, out)
    return out


def _summary_rows(table, *, label_cols, value_col, total_cols):
    """เติมแถวสรุปท้ายตาราง: รวมเป็นเงิน / ภาษีมูลค่าเพิ่ม / รวมเป็นเงินทั้งสิ้น + คำอ่านจำนวนเงิน
    label_cols = ดัชนีคอลัมน์ที่ใช้เขียนป้ายกำกับ (รวมกัน)
    value_col  = ดัชนีคอลัมน์ที่ใช้ใส่ตัวเลข
    total_cols = จำนวนคอลัมน์ทั้งหมด (สำหรับผสานแถวคำอ่าน)
    """
    def _label_row(text, value, *, bold=False):
        cells = table.add_row().cells
        merged = cells[label_cols[0]]
        for ci in label_cols[1:]:
            merged = merged.merge(cells[ci])
        _set_cell(merged, text, bold=True, align="center")
        _set_cell(cells[value_col], value, bold=bold, align="right")

    # แสดงรายการภาษีเฉพาะกรณีราคารวม VAT (ใช้ {%tr if%} ของ docxtpl)
    pre = table.add_row().cells
    _set_cell(pre[0], "{%tr if has_vat %}")
    _label_row("รวมเป็นเงิน", "{{ price_ex_vat }}")
    _label_row("ภาษีมูลค่าเพิ่ม", "{{ vat_amount }}")
    end = table.add_row().cells
    _set_cell(end[0], "{%tr endif %}")
    _label_row("รวมเป็นเงินทั้งสิ้น", "{{ total_amount }}", bold=True)
    # แถวคำอ่านจำนวนเงิน (ผสานทั้งแถว)
    baht = table.add_row().cells
    m = baht[0]
    for ci in range(1, total_cols):
        m = m.merge(baht[ci])
    _set_cell(m, "({{ total_baht }})", bold=True, align="center")


def _item_table(doc, var="items"):
    """ตารางรายการพัสดุแบบ loop 3 แถว + แถวสรุป VAT/รวมทั้งสิ้น/คำอ่าน (ใช้ซ้ำหลายเอกสาร)"""
    table = doc.add_table(rows=1, cols=5)
    table.style = "Table Grid"
    h = table.rows[0].cells
    _set_cell(h[0], "ลำดับ", bold=True, align="center")
    _set_cell(h[1], "รายการ", bold=True, align="center")
    _set_cell(h[2], "จำนวน/หน่วย", bold=True, align="center")
    _set_cell(h[3], "ราคาต่อหน่วย", bold=True, align="center")
    _set_cell(h[4], "จำนวนเงิน (บาท)", bold=True, align="center")
    _repeat_header_row(table.rows[0])      # หัวตารางซ้ำทุกหน้าเมื่อรายการเยอะ
    _set_cell(table.add_row().cells[0], "{%tr for it in " + var + " %}")
    drow = table.add_row()
    d = drow.cells
    _no_split_row(drow)                    # แต่ละรายการไม่ถูกตัดครึ่งข้ามหน้า
    _set_cell(d[0], "{{ loop.index }}", align="center")
    _set_cell(d[1], "{{ it.name }}")
    _set_cell(d[2], "{{ it.qty }} {{ it.unit }}", align="center")
    _set_cell(d[3], "{{ it.unit_price }}", align="right")
    _set_cell(d[4], "{{ it.amount }}", align="right")
    _set_cell(table.add_row().cells[0], "{%tr endfor %}")
    _summary_rows(table, label_cols=[0, 1, 2, 3], value_col=4, total_cols=5)
    # ความกว้างคงที่: ช่อง "รายการ" กว้างสุด (รวม ~16.25 ซม.)
    _fixed_cols(table, [Cm(1.2), Cm(7.0), Cm(2.6), Cm(2.6), Cm(2.85)])
    return table


def build_purchase_order():
    """แม่แบบ: ใบสั่งซื้อ / ใบสั่งจ้าง (ชื่อหัวเปลี่ยนตามประเภทอัตโนมัติ)
    Layout: โรงเรียน (ผู้สั่ง) ซ้าย + เลขที่/วันที่ ขวา → ผู้ขาย/รับจ้าง ด้านล่าง
    """
    doc = Document(); set_a4(doc)
    _font(doc)

    # ตราครุฑกึ่งกลาง + ชื่อเอกสาร (ตามแบบฟอร์มจริง) - ครุฑใหญ่ขึ้นให้เด่น
    _krut_center(doc, height_cm=1.6)
    _p(doc, "{{ order_kind }}", align="center", bold=True, size=20, after=6)

    # ===== หัว 2 คอลัมน์: ซ้าย=ผู้ขาย | ขวา=ส่วนราชการ (จัดแนวด้วยตารางไร้เส้น) =====
    _order_header_table(doc)

    _p(doc,
       "ตามที่ {{ vendor_name }} ผู้เสนอราคาไว้ต่อ{{ school_name }} ซึ่งได้รับราคาและตกลง"
       "{{ proc_type }} ตามรายการดังต่อไปนี้", align="justify", indent=1.25, before=6)

    _item_table(doc, "po_items")

    _p(doc, "การสั่ง{{ proc_type }} อยู่ภายใต้เงื่อนไขต่อไปนี้", indent=1.25, before=6, after=0)
    _p(doc, "1.  กำหนดส่งมอบภายใน {{ delivery_days }} วัน นับถัดจากวันที่{{ vendor_label }}ได้รับ{{ order_kind }}", indent=1.25)
    _p(doc, "2.  ครบกำหนดส่งมอบวันที่ {{ delivery_due_thai }}", indent=1.25)
    _p(doc, "3.  สถานที่ส่งมอบ {{ org_name }}", indent=1.25)
    _p(doc,
       "4.  สงวนสิทธิ์ค่าปรับกรณีส่งมอบเกินกำหนด โดยคิดค่าปรับเป็นรายวันในอัตราร้อยละ "
       "{{ penalty_rate }} ของราคาสิ่งของที่ยังไม่ได้รับมอบ", align="justify", indent=1.25)
    _p(doc,
       "5.  {{ org_name }}สงวนสิทธิ์ที่จะไม่รับมอบ ถ้าปรากฏว่าสิ่งของนั้นมีลักษณะไม่ตรงตามรายการที่ระบุไว้ใน{{ order_kind }}",
       align="justify", indent=1.25, after=0)
    _p(doc, "{%p if po_warranty %}")
    _p(doc, "6.  ระยะเวลารับประกันความชำรุดบกพร่อง {{ po_warranty }}", indent=1.25, after=0)
    _p(doc, "{%p endif %}")
    _p(doc,
       "{{ '7' if po_warranty else '6' }}.  การประเมินผลการปฏิบัติงานของผู้ประกอบการ หน่วยงานของรัฐสามารถนำผลการปฏิบัติงาน"
       "แล้วเสร็จตามสัญญาหรือข้อตกลงของคู่สัญญา เพื่อนำมาประเมินผลการปฏิบัติงานของผู้ประกอบการ",
       align="justify", indent=1.25, after=8)

    # ===== ลงนาม 2 ฝั่ง =====
    # ฝั่งผู้ขาย/รับจ้าง: ชื่อในวงเล็บ = เจ้าของร้าน (ถ้ามี) ไม่งั้นใช้ชื่อร้าน
    _sign_table(doc, [
        [("ลงชื่อ............................ผู้สั่ง{{ proc_type }}", "center"),
         ("( {{ signer_name }} )", "center"),
         ("{{ signer_position }}", "center"),
         ("วันที่ {{ order_date_thai }}", "center")],
        [("ลงชื่อ............................{{ vendor_label }}", "center"),
         ("( {{ vendor_signer }} )", "center"),   # เจ้าของร้าน/ผู้มีอำนาจ
         ("{{ vendor_name }}", "center"),           # ชื่อร้าน/บริษัท
         ("วันที่ {{ order_date_thai }}", "center")],
    ], gap=False)

    # รายการเยอะจนล้นหน้า: ใบสั่งขึ้นบรรทัดเดียว แล้วแนบรายละเอียดหน้าถัดไป (แบบที่โรงเรียนใช้กัน)
    _p(doc, "{%p if po_compact %}")
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    _p(doc, "รายละเอียดแนบท้าย{{ order_kind }} เลขที่ {{ order_no }} ลงวันที่ {{ order_date_thai }}",
       align="center", bold=True, after=0)
    _p(doc, "{{ org_name }}", align="center", after=6)
    _item_table(doc, "items")
    _p(doc, "{%p endif %}")

    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "ใบสั่งซื้อจ้าง.docx"
    _save_atomic(doc, out)
    return out


def _krut_center(doc, *, height_cm=1.5):
    """ตราครุฑกึ่งกลางด้านบน (ค่าปริยาย 1.5 ซม. ใช้กับ 'คำสั่ง'/'ประกาศ')"""
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(2)
    krut = _krut_path()
    if krut:
        p.add_run().add_picture(str(krut), height=Cm(height_cm))
    else:
        r = p.add_run("[ครุฑ]")
        r.font.size = Pt(9)
        r.font.name = THAI_FONT


def _memo_head(doc, subject_expr, memo_no_expr="{{ memo_no }}", date_expr="{{ request_date }}"):
    """หัวบันทึกข้อความมาตรฐาน (ครุฑซ้าย + บันทึกข้อความ + label ตัวหนา ไม่มีเส้นคั่น)

    จำวันที่ของหัวบันทึกไว้ให้ช่องลงนาม ผอ. ใช้ต่อ จะได้เป็นวันเดียวกันเสมอ
    (เดิมช่องลงนามใช้วันที่ใบสั่งซื้อ/จ้าง ทำให้ ผอ. ลงนามก่อนวันที่ของบันทึกเอง)
    """
    doc._head_date_expr = date_expr
    _krut_and_title(doc)
    _p_runs(doc, [("ส่วนราชการ  ", True), ("{{ school_office }}", False)])
    _p_runs(doc, [("ที่  ", True), (memo_no_expr, False),
                  ("\t", False), ("วันที่ ", True), (date_expr, False)], tab_cm=7)
    _p_runs(doc, [("เรื่อง  ", True), (subject_expr, False)])
    _p_runs(doc, [("เรียน  ", True), ("{{ addressee_office }}", False)])


def _signoff_officers(doc, *, gap=True, sign_gap=0):
    """ช่องลงนาม เจ้าหน้าที่ + หัวหน้าเจ้าหน้าที่ (2 คอลัมน์ จัดด้วยตารางไร้เส้น)
    gap=False : ไม่เว้นบรรทัดหัว/ท้าย (ใช้กับเอกสารที่ต้องบีบให้จบหน้าเดียว)
    sign_gap  : ช่องว่างเหนือบรรทัด "ลงชื่อ" (pt) ไว้ให้เซ็นชื่อจริง"""
    if gap:
        _p(doc, "", after=4)
    _sign_table(doc, [
        [("ลงชื่อ.....................................เจ้าหน้าที่", "center"),
         ("( {{ officer_name }} )", "center")],
        [("ลงชื่อ.....................................หัวหน้าเจ้าหน้าที่", "center"),
         ("( {{ head_officer_name }} )", "center")],
    ], gap=gap, sign_gap=sign_gap)


def _signoff_director(doc, *, with_approve=True, sign_space=False, sign_gap=0,
                      date_expr=None):
    """ช่องลงนามผู้อำนวยการ (กึ่งกลาง) · sign_space=True เว้นบรรทัดว่างให้เซ็นด้านบน
    sign_gap  : ช่องว่างเหนือบรรทัด "ลงชื่อ" (pt) ไว้ให้เซ็นชื่อจริง
    date_expr : วันที่ใต้ชื่อ ผอ. · ไม่ระบุ = ใช้วันเดียวกับหัวบันทึก (ค่าที่ควรเป็น)"""
    if with_approve:
        _p(doc, "(   )  เห็นชอบ        (   )  อนุมัติ", align="center", before=4)
    if sign_space:
        _p(doc, "", after=10)
    _p(doc, "(ลงชื่อ).........................................", align="center",
       before=sign_gap)
    _p(doc, "( {{ director_name }} )", align="center")
    _p(doc, "{{ director_office }}", align="center")
    head_date = date_expr or getattr(doc, "_head_date_expr", "{{ request_date }}")
    _p(doc, f"วันที่ {head_date}", align="center")


def build_result_report():
    """แม่แบบ: บันทึกข้อความ รายงานผลการพิจารณาและขออนุมัติสั่งซื้อ/สั่งจ้าง"""
    doc = Document(); set_a4(doc)
    _font(doc)
    _memo_head(doc,
               "รายงานผลการพิจารณาและขออนุมัติสั่ง{{ proc_type }}",
               memo_no_expr="{{ result_memo_no }}",
               date_expr="{{ result_date_thai }}")
    _p(doc,
       "ตามที่{{ school_name }} เห็นชอบรายงานขอ{{ proc_type }}{{ subject }} จำนวน "
       "{{ total_amount }} บาท ({{ total_baht }}) ตามระเบียบกระทรวงการคลังว่าด้วยการจัดซื้อจัดจ้าง"
       "และการบริหารพัสดุภาครัฐ พ.ศ. 2560 ข้อ 24 รายละเอียดดังแนบ",
       align="justify", indent=1.25)
    _p(doc,
       "ในการนี้{{ negotiator }}ได้เจรจาตกลงราคากับ {{ vendor_by }} ซึ่งมีอาชีพ{{ vendor_occupation }}แล้ว "
       "ปรากฏว่าเสนอราคาเป็นเงิน {{ total_amount }} บาท ({{ total_baht }}) ดังนั้นเพื่อให้เป็นไปตาม"
       "ระเบียบกระทรวงการคลังว่าด้วยการจัดซื้อจัดจ้างและการบริหารพัสดุภาครัฐ พ.ศ. 2560 ข้อ 79 "
       "จึงเห็นควร{{ proc_type }}จากผู้เสนอราคาดังกล่าว",
       align="justify", indent=1.25)
    _p(doc, "จึงเรียนมาเพื่อโปรดทราบและพิจารณา", indent=1.25)
    _p(doc,
       "อนุมัติให้สั่ง{{ proc_type }} จาก {{ vendor_name }} เป็น{{ vendor_label }} ในวงเงิน "
       "{{ total_amount }} บาท ({{ total_baht }}) กำหนดเวลาการส่งมอบ {{ delivery_days }} วัน",
       align="justify", indent=1.25)
    _p(doc, "ลงนามใน{{ order_kind }} ดังแนบ", indent=1.25)
    _signoff_officers(doc)
    _signoff_director(doc, with_approve=True)

    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "รายงานผลพิจารณา.docx"
    _save_atomic(doc, out)
    return out


def build_purchase_command():
    """แม่แบบ: คำสั่งแต่งตั้งคณะกรรมการซื้อหรือจ้าง (ครุฑกึ่งกลาง) - ใช้เมื่อกรอกรายชื่อ กก.ไว้เท่านั้น"""
    doc = Document(); set_a4(doc)
    _font(doc)
    _krut_center(doc, height_cm=3.0)
    _p(doc, "คำสั่ง{{ school_name }}", align="center", bold=True, size=18, after=0)
    _p(doc, "ที่ {{ purchase_cmd_no }}", align="center", bold=True, after=0)
    _p(doc, "เรื่อง แต่งตั้งคณะกรรมการ{{ proc_type }}{{ subject }} โดยวิธี{{ method }}",
       align="center", bold=True, after=0)
    _p(doc, "─────────────────────", align="center", after=6)
    _p(doc,
       "ด้วย{{ school_name }} มีความประสงค์จะ{{ proc_type }}{{ subject }} โดยวิธี{{ method }} "
       "วงเงิน {{ total_amount }} บาท ({{ total_baht }}) และเพื่อให้เป็นไปตามระเบียบกระทรวงการคลัง"
       "ว่าด้วยการจัดซื้อจัดจ้างและการบริหารพัสดุภาครัฐ พ.ศ. 2560", align="justify", indent=2.5)
    _p(doc, "จึงขอแต่งตั้งรายชื่อต่อไปนี้ เป็นคณะกรรมการ{{ proc_type }} โดยวิธี{{ method }} ดังนี้",
       indent=2.5)
    _member_table(doc, "purchase_members")
    _p(doc, "อำนาจและหน้าที่", bold=True, indent=2.5)
    _p(doc, "เจรจาตกลงราคากับผู้ประกอบการ พิจารณาคัดเลือกข้อเสนอ และรายงานผลการพิจารณา"
            "ต่อหัวหน้าหน่วยงานของรัฐ ตามระเบียบกระทรวงการคลังว่าด้วยการจัดซื้อจัดจ้าง"
            "และการบริหารพัสดุภาครัฐ พ.ศ. 2560 ข้อ 79", align="justify", indent=2.5)
    _p(doc, "ทั้งนี้ ตั้งแต่บัดนี้เป็นต้นไป", bold=True, indent=2.5, after=6)
    _p(doc, "สั่ง ณ วันที่ {{ purchase_cmd_date_official }}", align="center", indent=2.5, after=24)
    _p(doc, "( {{ director_name }} )", align="center", indent=2.5)
    _p(doc, "{{ director_office }}", align="center", indent=2.5)
    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "คำสั่งแต่งตั้งกรรมการซื้อจ้าง.docx"
    _save_atomic(doc, out)
    return out


def build_spec_command():
    """แม่แบบ: คำสั่งแต่งตั้งคณะกรรมการจัดทำขอบเขตของงานหรือรายละเอียดคุณลักษณะเฉพาะ

    ใช้เฉพาะทางคณะกรรมการ (ข้อ 21) · ทางมอบหมายบุคคลเดียวใช้บันทึกมอบหมายใบเดียวจบ
    อ้างอำนาจตาม พ.ร.บ. มาตรา 61 มาตรา 100 และระเบียบฯ ข้อ 21 ข้อ 25
    พร้อมคำสั่งมอบอำนาจของ สพฐ. (ตั้งค่าเลขที่/วันที่ได้ที่หน้าตั้งค่าโรงเรียน)
    """
    doc = Document(); set_a4(doc)
    _font(doc)
    _krut_center(doc, height_cm=3.0)
    _p(doc, "คำสั่ง{{ school_name }}", align="center", bold=True, size=18, after=0)
    _p(doc, "ที่ {{ spec_cmd_no }}", align="center", bold=True, after=0)
    _p(doc, "เรื่อง แต่งตั้งคณะกรรมการจัดทำขอบเขตของงานหรือรายละเอียดคุณลักษณะเฉพาะ",
       align="center", bold=True, after=0)
    _p(doc, "─────────────────────", align="center", after=6)
    _p(doc,
       "ด้วย {{ school_name }} จะดำเนินการ{{ proc_type }}{{ subject }} จำนวน {{ item_count }} รายการ "
       "วงเงิน {{ total_amount }} บาท ({{ total_baht }}) โดยวิธี{{ method }} {{ method_law }}",
       align="justify", indent=2.5)
    _p(doc,
       "อาศัยอำนาจตามมาตรา 61 มาตรา 100 แห่งพระราชบัญญัติการจัดซื้อจัดจ้างและการบริหารพัสดุภาครัฐ "
       "พ.ศ. 2560 และข้อ 21 ข้อ 25 แห่งระเบียบกระทรวงการคลังว่าด้วยการจัดซื้อจัดจ้าง"
       "และการบริหารพัสดุภาครัฐ พ.ศ. 2560 ซึ่งได้รับมอบอำนาจจากเลขาธิการคณะกรรมการการศึกษา"
       "ขั้นพื้นฐาน {{ delegation_ref }} เรื่อง มอบอำนาจเกี่ยวกับการจัดซื้อจัดจ้างและการบริหารพัสดุ"
       "ภาครัฐ จึงแต่งตั้งคณะกรรมการจัดทำขอบเขตของงานหรือรายละเอียดคุณลักษณะเฉพาะ ดังนี้",
       align="justify", indent=2.5)
    _p(doc, "คณะกรรมการจัดทำขอบเขตของงานหรือรายละเอียดคุณลักษณะเฉพาะ", bold=True, underline=True,
       indent=2.5, after=2)
    _member_table(doc, "spec_members")
    _p(doc, "ให้คณะกรรมการจัดทำขอบเขตของงานหรือรายละเอียดคุณลักษณะเฉพาะที่ได้รับแต่งตั้ง "
            "ดำเนินการให้เป็นไปตามระเบียบที่เกี่ยวข้องต่อไป", align="justify", indent=2.5)
    _p(doc, "สั่ง ณ วันที่ {{ spec_cmd_date_official }}", align="center", indent=2.5, before=6, after=SIGN_GAP)
    _p(doc, "(ลงชื่อ).................................................", align="center", indent=2.5)
    _p(doc, "( {{ director_name }} )", align="center", indent=2.5)
    _p(doc, "{{ director_office }}", align="center", indent=2.5)
    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "คำสั่งแต่งตั้งกรรมการคุณลักษณะ.docx"
    _save_atomic(doc, out)
    return out


def build_inspect_command():
    """แม่แบบ: คำสั่งแต่งตั้งผู้ตรวจรับ (ครุฑกึ่งกลาง)"""
    doc = Document(); set_a4(doc)
    _font(doc)
    _krut_center(doc, height_cm=3.0)
    _p(doc, "คำสั่ง{{ school_name }}", align="center", bold=True, size=18, after=0)
    _p(doc, "ที่ {{ command_no }}", align="center", bold=True, after=0)
    _p(doc, "เรื่อง แต่งตั้งผู้ตรวจรับ{{ obj_word }} {{ subject }} โดยวิธี{{ method }}",
       align="center", bold=True, after=0)
    _p(doc, "─────────────────────", align="center", after=6)

    _p(doc,
       "ด้วย{{ school_name }} มีความประสงค์จัด{{ proc_type }}{{ subject }} โดยวิธี{{ method }} "
       "และเพื่อให้เป็นไปตามระเบียบกระทรวงการคลังว่าด้วยการจัดซื้อจัดจ้างและการบริหารพัสดุภาครัฐ "
       "พ.ศ. 2560", align="justify", indent=2.5)
    _p(doc, "จึงขอแต่งตั้งรายชื่อต่อไปนี้ เป็น{{ committee_word }} โดยวิธี{{ method }} ดังนี้",
       indent=2.5)
    _member_table(doc, "inspect_members")
    _p(doc, "อำนาจและหน้าที่", bold=True, indent=2.5)
    _p(doc, "ทำการตรวจรับ{{ obj_word }}ให้เป็นไปตามเงื่อนไขของสัญญาหรือข้อตกลงนั้น",
       align="justify", indent=2.5)
    _p(doc, "ทั้งนี้ ตั้งแต่บัดนี้เป็นต้นไป", bold=True, indent=2.5, after=6)
    _p(doc, "สั่ง ณ วันที่ {{ command_date_official }}", align="center", indent=2.5, after=24)
    _p(doc, "( {{ director_name }} )", align="center", indent=2.5)
    _p(doc, "{{ director_office }}", align="center", indent=2.5)

    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "คำสั่งแต่งตั้ง.docx"
    _save_atomic(doc, out)
    return out


def build_quotation():
    """แม่แบบ: ใบเสนอราคา (จากผู้ขาย/ผู้รับจ้าง)"""
    doc = Document(); set_a4(doc)
    _font(doc)
    _p(doc, "ใบเสนอราคา", align="center", bold=True, size=20, after=4)
    _p(doc, "เลขที่ {{ quotation_no }}", align="right", after=0)
    _p(doc, "วันที่ {{ quote_date_thai }}", align="right")
    _p(doc, "เรียน  ผู้อำนวยการ{{ school_name }}")
    _p(doc,
       "ข้าพเจ้า {{ vendor_name }} อยู่บ้านเลขที่ {{ vendor_address }} โทรศัพท์ {{ vendor_phone }} "
       "เลขประจำตัวผู้เสียภาษี {{ vendor_tax_id }} เป็นผู้มีคุณสมบัติครบถ้วนตามที่กำหนด "
       "และไม่เป็นผู้ทิ้งงานของทางราชการ", align="justify", indent=1.25)
    _p(doc, "ข้าพเจ้าขอเสนอราคา รวมทั้งบริการและกำหนดเวลาส่งมอบ ดังต่อไปนี้", indent=1.25)
    _item_table(doc)
    _p(doc, "", after=4)
    _p(doc, "ซึ่งเป็นราคาสุทธิ รวมทั้งภาษีอากรอื่น และค่าใช้จ่ายทั้งปวงไว้ด้วยแล้ว {{ vat_note }}",
       align="justify", indent=1.25)
    _p(doc, "{%p if has_vat %}")
    _p(doc, "(ราคาก่อนภาษี {{ price_ex_vat }} บาท + ภาษีมูลค่าเพิ่ม {{ vat_amount }} บาท)", indent=1.25)
    _p(doc, "{%p endif %}")
    _p(doc, "คำเสนอนี้จะยืนอยู่เป็นระยะเวลา 15 วัน นับตั้งแต่วันที่ยื่นใบเสนอราคา", indent=1.25)
    _p(doc, "กำหนดส่งมอบ{{ obj_word }}ภายใน {{ delivery_days }} วันทำการ นับตั้งแต่วันที่ยื่นใบเสนอราคา", indent=1.25, after=8)
    _sign_table(doc, [
        [("ลงชื่อ..........................ผู้ต่อรองราคา", "center"),
         ("( {{ officer_name }} )", "center")],
        [("ลงชื่อ..........................ผู้เสนอราคา", "center"),
         ("( {{ vendor_signer }} )", "center"),
         ("{{ vendor_name }}", "center")],
    ])
    _p(doc, "หมายเหตุ  ผู้เสนอราคาต้องเป็นเจ้าของหรือหุ้นส่วนผู้จัดการ หรือผู้รับมอบอำนาจ", before=2)
    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "ใบเสนอราคา.docx"
    _save_atomic(doc, out)
    return out


def build_winner_announcement():
    """แม่แบบ: ประกาศผู้ชนะการเสนอราคา (ครุฑกึ่งกลาง ตามแบบประกาศราชการ)"""
    doc = Document(); set_a4(doc)
    _font(doc)
    _krut_center(doc, height_cm=3.0)
    _p(doc, "ประกาศ{{ school_name }}", align="center", bold=True, size=18, after=0)
    # ไม่ได้กรอกเลขที่ประกาศ = ไม่มีบรรทัด "ที่" เลย (หลายโรงเรียนไม่ลงเลขประกาศผู้ชนะ)
    _p(doc, "{%p if winner_no_set %}")
    _p(doc, "ที่ {{ winner_no }}", align="center", after=0)
    _p(doc, "{%p endif %}")
    _p(doc, "เรื่อง ประกาศผู้ชนะการเสนอราคา {{ proc_type }}{{ subject }} โดยวิธี{{ method }}",
       align="center", bold=True, after=0)
    _p(doc, "─────────────────────", align="center", after=6)
    _p(doc,
       "ตามที่{{ school_name }} ได้{{ proc_type }}{{ subject }} โดยวิธี{{ method }} "
       "การประกาศผู้ได้รับการคัดเลือกโดยวิธี{{ method }} นั้น", align="justify", indent=2.5)
    _p(doc,
       "{{ proc_type }}{{ subject }} จำนวน {{ item_count }} รายการ ผู้เสนอราคาที่ชนะการเสนอราคา "
       "ได้แก่ {{ vendor_name }} โดยเสนอราคาต่ำสุด เป็นจำนวนเงินทั้งสิ้น {{ total_amount }} บาท "
       "({{ total_baht }})", align="justify", indent=2.5)
    _p(doc, "รวมภาษีมูลค่าเพิ่มและภาษีอื่น ค่าขนส่ง ค่าจดทะเบียน และค่าใช้จ่ายอื่น ๆ ทั้งปวง",
       align="justify", indent=2.5, after=8)
    _p(doc, "ประกาศ ณ วันที่ {{ winner_date_thai }}", align="center", indent=2.5, after=12)
    _p(doc, "(ลงชื่อ).........................................", align="center", indent=2.5)
    _p(doc, "( {{ director_name }} )", align="center", indent=2.5)
    _p(doc, "{{ director_office }}", align="center", indent=2.5)
    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "ประกาศผู้ชนะ.docx"
    _save_atomic(doc, out)
    return out


def build_spec_committee():
    """แม่แบบ: บันทึกข้อความ แต่งตั้งผู้จัดทำร่างขอบเขตของงานหรือรายละเอียดคุณลักษณะเฉพาะ

    ระเบียบกระทรวงการคลังฯ พ.ศ. 2560 ส่วนที่ 2 ข้อ 21 ให้เลือกได้ 2 ทาง
    แต่งตั้งคณะกรรมการ หรือ มอบหมายเจ้าหน้าที่/บุคคลใดบุคคลหนึ่ง
    แม่แบบเดียวสลับข้อความตาม spec_mode จึงไม่ต้องมีเอกสารแยกอีกใบ
    """
    doc = Document(); set_a4(doc)
    _font(doc)
    _memo_head(doc, "แต่งตั้งผู้จัดทำร่างขอบเขตของงานหรือรายละเอียดคุณลักษณะเฉพาะ",
               memo_no_expr="{{ spec_memo_no }}", date_expr="{{ spec_date_thai }}")

    _p(doc, "ความเดิม", bold=True, underline=True, indent=1.25, after=0)
    _p(doc,
       "ตามที่ {{ school_name }} ได้รับอนุมัติจัดสรรงบประมาณประจำปีงบประมาณ พ.ศ. {{ fiscal_year }} "
       "งบ{{ budget_source }} ตามโครงการ{{ project_name }} จำนวน {{ total_amount }} บาท "
       "({{ total_baht }}) ให้ดำเนินการ{{ proc_type }}{{ subject }} จำนวน {{ item_count }} รายการ "
       "(รายละเอียดตามบันทึกข้อความที่แนบมาพร้อมนี้) นั้น", align="justify", indent=1.25)

    _p(doc, "ข้อพิจารณา", bold=True, underline=True, indent=1.25, after=0)
    _p(doc,
       "เพื่อให้เป็นไปตามระเบียบกระทรวงการคลังว่าด้วยการจัดซื้อจัดจ้างและการบริหารพัสดุภาครัฐ "
       "พ.ศ. 2560 ส่วนที่ 2 ข้อ 21 ซึ่งกำหนดให้หัวหน้าหน่วยงานของรัฐแต่งตั้งคณะกรรมการ "
       "หรือมอบหมายเจ้าหน้าที่หรือบุคคลใดบุคคลหนึ่ง รับผิดชอบจัดทำร่างขอบเขตของงาน"
       "หรือรายละเอียดคุณลักษณะเฉพาะของ{{ obj_word }}ที่จะ{{ proc_type }}", align="justify", indent=1.25)

    _p(doc, "{%p if spec_mode == 'single' %}")
    _p(doc, "จึงเห็นควรมอบหมาย {{ spec_drafter_name }} ตำแหน่ง {{ spec_drafter_position }} "
            "เป็นผู้จัดทำร่างขอบเขตของงานหรือรายละเอียดคุณลักษณะเฉพาะของ{{ obj_word }} "
            "และกำหนดราคากลาง โดยใช้บันทึกฉบับนี้เป็นหลักฐานการมอบหมายตามข้อ 21",
       align="justify", indent=1.25)
    _p(doc, "{%p else %}")
    _p(doc, "จึงเห็นควรแต่งตั้งคณะกรรมการจัดทำขอบเขตของงานหรือรายละเอียดคุณลักษณะเฉพาะ "
            "และกำหนดราคากลาง ประกอบด้วย", align="justify", indent=1.25)
    _member_table(doc, "spec_members")
    _p(doc, "{%p endif %}")

    _p(doc, "จึงเรียนมาเพื่อโปรดพิจารณา", indent=1.25)
    _signoff_officers(doc, sign_gap=SIGN_GAP)
    _p(doc, "ทราบ / อนุมัติ", align="center", bold=True, before=4)
    _p(doc, "(ลงชื่อ).................................................", align="center",
       before=SIGN_GAP)
    _p(doc, "( {{ director_name }} )", align="center")
    _p(doc, "ตำแหน่ง {{ director_office }}", align="center")
    _p(doc, "วันที่ {{ spec_date_thai }}", align="center")
    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "แต่งตั้งคุณลักษณะ.docx"
    _save_atomic(doc, out)
    return out


# คุณสมบัติผู้ยื่นข้อเสนอ - ข้อความมาตรฐานที่ใช้กันทุกหน่วยงาน (ไม่ต้องให้ครูพิมพ์เอง)
BIDDER_QUALIFICATIONS = [
    "มีความสามารถตามกฎหมาย",
    "ไม่เป็นบุคคลล้มละลาย",
    "ไม่อยู่ระหว่างเลิกกิจการ",
    "ไม่เป็นบุคคลซึ่งอยู่ระหว่างถูกระงับการยื่นข้อเสนอหรือทำสัญญากับหน่วยงานของรัฐไว้ชั่วคราว "
    "เนื่องจากเป็นผู้ไม่ผ่านเกณฑ์การประเมินผลการปฏิบัติงานของผู้ประกอบการตามระเบียบที่รัฐมนตรี"
    "ว่าการกระทรวงการคลังกำหนดตามที่ประกาศเผยแพร่ในระบบเครือข่ายสารสนเทศของกรมบัญชีกลาง",
    "ไม่เป็นบุคคลซึ่งถูกระบุชื่อไว้ในบัญชีรายชื่อผู้ทิ้งงานและได้แจ้งเวียนชื่อให้เป็นผู้ทิ้งงาน"
    "ของหน่วยงานของรัฐในระบบเครือข่ายสารสนเทศของกรมบัญชีกลาง ซึ่งรวมถึงนิติบุคคลที่ผู้ทิ้งงาน"
    "เป็นหุ้นส่วนผู้จัดการ กรรมการผู้จัดการ ผู้บริหาร ผู้มีอำนาจในการดำเนินงานในกิจการของนิติบุคคลนั้นด้วย",
    "มีคุณสมบัติและไม่มีลักษณะต้องห้ามตามที่คณะกรรมการนโยบายการจัดซื้อจัดจ้างและการบริหารพัสดุ"
    "ภาครัฐกำหนดในราชกิจจานุเบกษา",
    "เป็นบุคคลธรรมดาหรือนิติบุคคล ผู้มีอาชีพขาย{{ obj_word }} หรืออาชีพรับจ้างงานดังกล่าว",
    "ไม่เป็นผู้ได้รับเอกสิทธิ์หรือความคุ้มกัน ซึ่งอาจปฏิเสธไม่ยอมขึ้นศาลไทย เว้นแต่รัฐบาลของผู้ยื่น"
    "ข้อเสนอได้มีคำสั่งให้สละเอกสิทธิ์และความคุ้มกันเช่นว่านั้น",
]


def _tor_item_table(doc):
    """ตารางข้อ 4 ของ TOR: ลำดับ/รายการ/จำนวน/หน่วยนับ/คุณลักษณะเฉพาะ/ราคาต่อหน่วย/ราคารวม

    กว้างรวม 16.5 ซม. เท่าความกว้างพิมพ์ได้ของ A4 ตามที่ใช้ทั้งระบบ
    """
    head = ["ลำดับที่", "รายการ", "จำนวน", "หน่วยนับ", "คุณลักษณะเฉพาะ", "ราคาต่อหน่วย", "ราคารวม"]
    table = doc.add_table(rows=1, cols=len(head))
    table.style = "Table Grid"
    for i, text in enumerate(head):
        _set_cell(table.rows[0].cells[i], text, align="center", bold=True)
    _repeat_header_row(table.rows[0])
    # แถวคำสั่งวนลูปต้องอยู่แถวของมันเอง (รูปแบบเดียวกับตารางอื่นในระบบ)
    _set_cell(table.add_row().cells[0], "{%tr for it in items %}")
    drow = table.add_row()
    d = drow.cells
    _no_split_row(drow)
    _set_cell(d[0], "{{ loop.index }}", align="center")
    _set_cell(d[1], "{{ it.name }}")
    _set_cell(d[2], "{{ it.quantity }}", align="center")
    _set_cell(d[3], "{{ it.unit }}", align="center")
    _set_cell(d[4], "{{ it.spec }}")
    _set_cell(d[5], "{{ it.unit_price }}", align="right")
    _set_cell(d[6], "{{ it.amount }}", align="right")
    _set_cell(table.add_row().cells[0], "{%tr endfor %}")
    _summary_rows(table, label_cols=[0, 1, 2, 3, 4, 5], value_col=6, total_cols=7)
    _fixed_cols(table, [Cm(1.3), Cm(3.6), Cm(1.4), Cm(1.5), Cm(5.0), Cm(1.8), Cm(1.9)])
    return table


def build_tor():
    """แม่แบบ: ขอบเขตของงานหรือรายละเอียดคุณลักษณะเฉพาะของพัสดุ (TOR)

    10 หัวข้อตามแบบฟอร์มที่หน่วยงานการศึกษาใช้จริง
    ท้ายเอกสารสลับระหว่าง "ผู้ได้รับมอบหมาย" กับ "คณะกรรมการ" ตามข้อ 21
    """
    doc = Document(); set_a4(doc)
    _font(doc)
    _p(doc, "ขอบเขตของงานหรือรายละเอียดคุณลักษณะเฉพาะของ{{ obj_word }} (Terms of Reference : TOR)",
       align="center", bold=True, size=17, after=0)
    _p(doc, "{{ proc_word }}{{ subject }} จำนวน {{ item_count }} รายการ",
       align="center", bold=True, after=0)
    _p(doc, "{{ school_name }}", align="center", bold=True, after=8)

    _p(doc, "1. ความเป็นมา", bold=True, underline=True, after=0)
    _p(doc, "ด้วย {{ school_name }} มีความประสงค์จะดำเนินการ{{ proc_type }}{{ subject }} "
            "{% if project_name %}ภายใต้โครงการ{{ project_name }} {% endif %}"
            "ประจำปีงบประมาณ พ.ศ. {{ fiscal_year }} โดยมีเหตุผลและความจำเป็น คือ {{ purpose }} "
            "เพื่อให้การดำเนินงานเป็นไปตามวัตถุประสงค์และได้{{ obj_word }}ที่เหมาะสมกับการใช้งาน "
            "จึงจัดทำขอบเขตของงานหรือรายละเอียดคุณลักษณะเฉพาะฉบับนี้ เพื่อกำหนดรายการ "
            "จำนวน คุณลักษณะ เงื่อนไขการส่งมอบ และการรับประกันให้ชัดเจน "
            "สำหรับใช้ประกอบการเสนอราคาและการตรวจรับต่อไป", align="justify", indent=1.25, after=0)
    _p(doc, "{%p if project_name %}")
    _p(doc, "ชื่อโครงการ  โครงการ{{ project_name }}", indent=1.25, after=0)
    _p(doc, "{%p endif %}")
    _p(doc, "เงินงบประมาณ  {{ total_amount }} บาท ({{ total_baht }})", indent=1.25, after=0)
    _p(doc, "ราคากลาง  {{ price_ref }} บาท ({{ price_ref_baht }})", indent=1.25)

    _p(doc, "2. วัตถุประสงค์", bold=True, underline=True, after=0)
    _p(doc, "{{ objective }}", align="justify", indent=1.25)

    _p(doc, "3. คุณสมบัติผู้ยื่นข้อเสนอ", bold=True, underline=True, after=0)
    for i, text in enumerate(BIDDER_QUALIFICATIONS, start=1):
        _p(doc, f"{i}. {text}", align="justify", indent=1.25, after=0)

    _p(doc, "4. รายละเอียดคุณลักษณะเฉพาะหรือขอบเขตของงาน", bold=True, underline=True, before=6, after=2)
    _tor_item_table(doc)
    _p(doc, "", after=2)

    _p(doc, "5. การเสนอราคา และกำหนดส่งมอบ", bold=True, underline=True, after=0)
    _p(doc, "1. ราคาที่เสนอจะต้องกำหนดยืนราคาไม่น้อยกว่า {{ quote_valid_days }} วัน "
            "นับแต่วันเสนอราคาโดยภายในกำหนดยืนราคา ผู้ยื่นข้อเสนอต้องรับผิดชอบราคาที่ตนได้เสนอไว้ "
            "และจะถอนการเสนอราคามิได้", align="justify", indent=1.25, after=0)
    _p(doc, "2. กำหนดการส่งมอบ{{ obj_word }} หรือกำหนดให้งานแล้วเสร็จ ไม่เกิน {{ delivery_days }} วัน "
            "นับถัดจากวันลงนามใน{{ order_kind }} หรือวันที่ได้รับหนังสือแจ้งให้ส่งมอบ{{ obj_word }} "
            "หรือวันที่ได้รับหนังสือแจ้งให้เริ่มทำงาน", align="justify", indent=1.25)

    _p(doc, "6. เกณฑ์การพิจารณาผลการยื่นข้อเสนอ", bold=True, underline=True, after=0)
    _p(doc, "ในการพิจารณาผลการยื่นข้อเสนอครั้งนี้ {{ school_name }} จะพิจารณาตัดสินโดยใช้"
            "เกณฑ์ราคา โดยพิจารณาจากราคารวม{% if item_count > 1 %} หรือราคาต่อรายการ{% endif %}", align="justify", indent=1.25)

    _p(doc, "7. งบประมาณในการดำเนินการ", bold=True, underline=True, after=0)
    _p(doc, "ในการ{{ proc_type }}ครั้งนี้ ใช้งบประมาณจาก{{ budget_source if budget_source.startswith('เงิน') else 'เงิน' ~ budget_source }} จำนวนเงิน "
            "{{ total_amount }} บาท ({{ total_baht }})", align="justify", indent=1.25)

    _p(doc, "8. อัตราค่าปรับ", bold=True, underline=True, after=0)
    _p(doc, "{%p if proc_type == 'จ้าง' %}")
    _p(doc, "งานจ้างให้คิดค่าปรับเป็นรายวันเป็นจำนวนเงินตายตัวในอัตราร้อยละ {{ penalty_rate }} "
            "ของราคางานจ้างนั้น แต่จะต้องไม่ต่ำกว่าวันละ 100.00 บาท", align="justify", indent=1.25)
    _p(doc, "{%p else %}")
    _p(doc, "งานซื้อให้คิดค่าปรับในอัตราร้อยละ {{ penalty_rate }} ต่อวัน "
            "ของราคา{{ obj_word }}ที่ยังไม่ได้รับมอบ", align="justify", indent=1.25)
    _p(doc, "{%p endif %}")

    _p(doc, "9. การรับประกันความชำรุดบกพร่อง", bold=True, underline=True, after=0)
    _p(doc, "ระยะเวลารับประกันความชำรุดบกพร่อง ไม่น้อยกว่า {{ warranty_text }} "
            "นับถัดจากวันที่ {{ school_name }} ได้รับมอบ โดย{{ vendor_label }}ต้องรีบจัดการ"
            "ซ่อมแซมแก้ไขให้ใช้การได้ดีดังเดิมภายใน {{ fix_days }} วัน "
            "นับถัดจากวันที่ได้รับแจ้งความชำรุดบกพร่อง", align="justify", indent=1.25)

    _p(doc, "10. หน่วยงานที่รับผิดชอบ", bold=True, underline=True, after=0)
    _p(doc, "{{ school_name }}", indent=1.25, after=SIGN_GAP)

    # ===== ลงนามผู้จัดทำร่าง: มอบหมายคนเดียว หรือ คณะกรรมการ (ข้อ 21) =====
    _p(doc, "{%p if spec_mode == 'single' %}")
    _p(doc, "(ลงชื่อ).................................................", align="center")
    _p(doc, "( {{ spec_drafter_name }} )", align="center")
    _p(doc, "ผู้จัดทำร่างขอบเขตของงาน", align="center")
    _p(doc, "{%p else %}")
    _p(doc, "{%p for m in spec_members %}")
    _p(doc, "(ลงชื่อ).................................................", align="center")
    _p(doc, "( {{ m.name }} )", align="center")
    _p(doc, "{{ m.role }}", align="center", after=SIGN_GAP)
    _p(doc, "{%p endfor %}")
    _p(doc, "{%p endif %}")
    # หัวหน้าหน่วยงานของรัฐให้ความเห็นชอบขอบเขตของงาน (ระเบียบฯ ข้อ 21)
    # เว้นระยะให้ชัดว่าช่องติ๊กเป็นของ ผอ. ไม่ใช่ของผู้จัดทำร่าง
    _p(doc, "", after=14)
    _signoff_director(doc, with_approve=True, sign_gap=SIGN_GAP)
    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "TOR.docx"
    _save_atomic(doc, out)
    return out


def build_delivery_note():
    """แม่แบบ: ใบส่งของ (งานซื้อ) / ใบส่งมอบงาน (งานจ้าง) + แจ้งหนี้ขอเบิกเงิน

    หัวเอกสารและถ้อยคำสลับตามประเภทงาน เรียกใบส่งมอบงานกับงานซื้อไม่ถูก
    และผู้ขายเป็นคน "ขาย" ให้โรงเรียน ไม่ใช่ "รับซื้อ" จากโรงเรียน
    """
    doc = Document(); set_a4(doc)
    _font(doc)
    _p(doc, "{{ delivery_title }}", align="center", bold=True, size=20, after=4)
    _p(doc, "เขียนที่ {{ school_name }}", align="right")
    _p(doc, "วันที่ {{ delivery_date_thai }}", align="right", after=4)
    _p(doc, "เรื่อง  {{ delivery_subject }}")
    _p(doc, "เรียน  {{ addressee_office }}")
    _p(doc,
       "ตามที่{{ school_name }} ได้ตกลงให้ข้าพเจ้า {{ vendor_name }} "
       "{{ vendor_occupation }}{{ subject }} "
       "โดยวิธี{{ method }} ตาม{{ order_kind }} เลขที่ {{ order_no }} ลงวันที่ {{ order_date_thai }} "
       "ในวงเงิน {{ total_amount }} บาท ({{ total_baht }}) นั้น", align="justify", indent=1.25)
    _p(doc,
       "บัดนี้ ข้าพเจ้าได้ปฏิบัติตาม{{ order_kind }} เสร็จเรียบร้อยแล้ว จึงขอ{{ deliver_obj }} "
       "เพื่อตรวจรับและขอเบิกจ่ายเงิน จำนวน {{ total_amount }} บาท ({{ total_baht }})",
       align="justify", indent=1.25, after=8)
    _p(doc, "ขอแสดงความนับถือ", align="center")
    _p(doc, "(ลงชื่อ).........................................", align="center")
    _p(doc, "( {{ vendor_signer }} )", align="center")
    _p(doc, "{{ vendor_name }}", align="center")
    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "ใบส่งมอบงาน.docx"
    _save_atomic(doc, out)
    return out


def _finance_table(doc):
    """ตารางสรุปการจ่ายเงิน (ไร้เส้น) จัดคอลัมน์ให้ตรงกัน:
    ป้ายกำกับ (ซ้าย) | จำนวนเงิน (ชิดขวา) | หน่วย/คำอ่าน (ซ้าย)
    """
    lines = [
        ("มูลค่าสินค้าหรือบริการ", "{{ goods_value }}", "บาท"),
        ("บวก ภาษีมูลค่าเพิ่ม", "{{ vat_value }}", "บาท"),
        ("จำนวนเงินที่ขอเบิกทั้งสิ้น", "{{ total_amount }}", "บาท"),
        ("หัก ภาษีเงินได้", "{{ wht_amount }}", "บาท"),
        ("หัก ค่าปรับ", "{{ fine_amount }}", "บาท"),
        ("คงเหลือจ่ายจริง เป็นเงิน", "{{ net_pay }}", "บาท  ({{ net_pay_baht }})"),
    ]
    table = doc.add_table(rows=len(lines), cols=3)
    _no_borders(table)
    table.autofit = False
    table.allow_autofit = False
    _table_indent(table, 0.8)
    # คอลัมน์คำอ่านกว้างขึ้น (8.45) กัน "(...บาทถ้วน)" ตกบรรทัด · รวม 15.45 + เยื้อง 0.8 = 16.25
    widths = [Cm(5.0), Cm(2.0), Cm(8.45)]
    for i, (label, amount, unit) in enumerate(lines):
        cells = table.rows[i].cells
        last = (i == len(lines) - 1)        # แถวสุดท้าย (คงเหลือจ่ายจริง) ตัวหนา + คำอ่านย่อลงกันตกบรรทัด
        usize = 14 if last else 16
        _set_cell(cells[0], label, bold=last, align="left", size=16)
        _set_cell(cells[1], amount, bold=last, align="right", size=16)
        _set_cell(cells[2], unit, bold=last, align="left", size=usize)
        for c, w in zip(cells, widths):
            c.width = w
    return table


def _shrink_body_font(doc, target=14, lo=15, hi=18):
    """ลดขนาดฟอนต์เนื้อความจาก 16 -> target ทั้งเอกสาร (รวมในตาราง)
    เว้นหัวเรื่องใหญ่ (>18 เช่น 'บันทึกข้อความ' 29pt) และหมายเหตุเล็ก (<15) ไว้"""
    def _fix(par):
        for r in par.runs:
            sz = r.font.size
            if sz is not None and Pt(lo) <= sz <= Pt(hi):
                _csize(r, target)
    for p in doc.paragraphs:
        _fix(p)
    for t in doc.tables:
        for row in t.rows:
            for c in row.cells:
                for p in c.paragraphs:
                    _fix(p)


def build_disbursement():
    """แม่แบบ: บันทึกข้อความ รายงานผลการตรวจรับพัสดุและอนุมัติเบิกจ่ายเงิน
    (รวมความเห็นเจ้าหน้าที่การเงิน + รายละเอียดการคำนวณเงินที่จ่ายจริง)"""
    doc = Document(); set_a4(doc)
    _font(doc)
    _memo_head(doc, "รายงานผลการตรวจรับ{{ obj_word }}และอนุมัติเบิกจ่ายเงิน",
               memo_no_expr="{{ inspect_memo_no }}",
               date_expr="{{ inspect_date_thai }}")
    _p(doc,
       "ตามที่{{ school_name }} ได้จัด{{ proc_type }}{{ subject }} โดยมี {{ vendor_name }} เป็น{{ vendor_label }} "
       "ตาม{{ order_kind }}เลขที่ {{ order_no }} ลงวันที่ {{ order_date_thai }} ครบกำหนดส่งมอบวันที่ "
       "{{ delivery_due_thai }} รวมเป็นเงิน {{ total_amount }} บาท ({{ total_baht }}) นั้น",
       align="justify", indent=1.25)
    _p(doc,
       "บัดนี้ {{ vendor_label }}ได้ส่งมอบ{{ obj_word }}เสร็จเรียบร้อยแล้ว ตามใบส่งของ/ใบกำกับภาษี/ใบเสร็จรับเงิน "
       "เล่มที่ {{ delivery_note_book }} เลขที่ {{ delivery_note_no }} ลงวันที่ {{ inspect_date_thai }} "
       "และ{{ committee_word }}ได้ทำการตรวจรับ{{ obj_word }}เมื่อวันที่ {{ inspect_date_thai }} "
       "ไว้เป็นการถูกต้องครบถ้วนดังหลักฐานที่แนบ",
       align="justify", indent=1.25)
    _p(doc,
       "จึงเรียนมาเพื่อทราบผลการตรวจรับ{{ obj_word }} ตามนัยข้อ 175 (4) แห่งระเบียบกระทรวงการคลังว่าด้วยการจัดซื้อ"
       "จัดจ้างและการบริหารพัสดุภาครัฐ พ.ศ. 2560", align="justify", indent=1.25)
    _signoff_officers(doc, gap=False, sign_gap=SIGN_GAP)

    # ===== ความเห็นของเจ้าหน้าที่การเงิน + รายละเอียดการจ่าย =====
    _p(doc, "ความเห็นของเจ้าหน้าที่การเงิน", bold=True, indent=1.25, before=4)
    _p(doc, "ขออนุมัติจ่ายเงินให้แก่ {{ vendor_name }} รายละเอียดดังนี้", indent=1.25, after=2)
    # ตารางไร้เส้น 3 คอลัมน์ (ป้ายกำกับ | จำนวนเงินชิดขวา | หน่วย/คำอ่าน) จัดแนวตรงกันทุกแถว
    _finance_table(doc)
    # บีบช่องว่างให้เอกสารจบหน้าเดียว (เดิมลายเซ็น ผอ. หลุดไปหน้า 2)
    _p(doc, "", after=4)
    _sign_table(doc, [
        [("ลงชื่อ.....................................เจ้าหน้าที่การเงิน", "center"),
         ("( {{ finance_officer_name }} )", "center")],
    ], gap=False, sign_gap=SIGN_GAP)
    _signoff_director(doc, with_approve=True, sign_space=False, sign_gap=SIGN_GAP)
    # คงเนื้อความ 16 pt ตามระเบียบงานสารบรรณ ส่วนการทำให้จบหน้าเดียว
    # เป็นหน้าที่ของ page_fit ตอนออกเอกสาร (บีบช่องไฟ/ระยะบรรทัด ไม่ลดขนาดตัวอักษร)
    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "รายงานเบิกจ่าย.docx"
    _save_atomic(doc, out)
    return out


_SIGN_STARTS = ("ลงชื่อ", "(ลงชื่อ", "ลงนาม")


def glue_signatures(path) -> int:
    """ตรึงบล็อกลงนามไว้กับเนื้อหาด้านบน เพื่อไม่ให้ลายเซ็นหลุดไปอยู่คนละหน้า

    หลายแม่แบบเขียนช่องลงนามเป็นย่อหน้าธรรมดาเรียงกัน (ไม่ใช่ตารางลงนาม)
    จึงตามไปตั้ง keepNext ให้ทั้งบล็อก + ย่อหน้าก่อนหน้าอีก 2 ย่อหน้า ทีเดียวตอนสร้างแม่แบบ
    คืนค่าจำนวนย่อหน้าที่ตั้งให้ (ไว้ตรวจว่าทำงานจริง)
    """
    doc = Document(str(path))
    ps = doc.paragraphs
    marks = set()
    def starts_block(p) -> bool:
        text = (p.text or "").strip()
        if text.startswith(_SIGN_STARTS):
            return True
        # บางแม่แบบไม่มีบรรทัด "ลงชื่อ" แต่ขึ้นต้นด้วยชื่อในวงเล็บ เช่น "( {{ director_name }} )"
        return (p.alignment == WD_ALIGN_PARAGRAPH.CENTER
                and text.startswith("(") and text.endswith(")") and len(text) < 60)

    for i, p in enumerate(ps):
        if not starts_block(p):
            continue
        if i and starts_block(ps[i - 1]):
            continue                      # อยู่กลางบล็อกเดิมอยู่แล้ว
        # บล็อกลงนาม = ย่อหน้าตั้งแต่ "ลงชื่อ" ไปจนจบชุด (ชื่อในวงเล็บ/ตำแหน่ง/วันที่)
        j = i
        while j + 1 < len(ps) and ps[j + 1].text.strip() and len(ps[j + 1].text.strip()) < 90                 and not ps[j + 1].text.strip().startswith(_SIGN_STARTS):
            j += 1
        marks.update(range(max(0, i - 2), j))     # ย่อหน้าสุดท้ายของบล็อกไม่ต้องตรึงต่อ
    for i in sorted(marks):
        _keep_next(ps[i])
    if marks:
        _save_atomic(doc, path)
    return len(marks)


def space_signatures(path, gap=SIGN_GAP) -> int:
    """เว้นที่ให้เซ็นเหนือทุกช่องลงนามของแม่แบบ (ดู page_fit.add_sign_space)

    หลายแม่แบบเขียนช่องลงนามเป็นย่อหน้าธรรมดา จึงตามมาใส่ช่องว่างให้ทีเดียว
    ตอนสร้างแม่แบบ แทนการไล่แก้ทีละใบ
    """
    # คำอ่านจำนวนเงินในวงเล็บไม่นับเป็นช่องลงนาม (แก้ 2026-11-05 ช่องคำอ่านราคาเคยเว้นว่างเกิน)
    from app.services.page_fit import add_sign_space
    doc = Document(str(path))
    n = add_sign_space(doc, gap)
    if n:
        _save_atomic(doc, path)
    return n



def build_budget_memo():
    """แม่แบบ: บันทึกขอใช้งบประมาณ (เอกสารต้นเรื่อง) ตามแบบที่โรงเรียนใช้จริง

    หน้า 1 บันทึกข้อความ + ข้อ 1-5 งบโครงการ + ข้อ 6 กรรมการตรวจรับ + ความเห็นเจ้าหน้าที่คุมงบ + คำสั่ง ผอ.
    หน้า 2 รายละเอียดรายการขอให้จัดซื้อ/จัดจ้าง (ตาราง) + หมายเหตุ
    ไม่มีเลขบัตรประชาชนกรรมการ (เจ้าของสั่ง PDPA)
    """
    doc = Document(); set_a4(doc)
    _font(doc)
    _memo_head(doc, "ขออนุมัติใช้งบประมาณ เพื่อดำเนินงานตามโครงการ/กิจกรรม",
               memo_no_expr="{{ budget_memo_no }}", date_expr="{{ request_date }}")
    _p(doc, "ด้วย ข้าพเจ้า {{ bm_owner }}  กลุ่มสาระ/กลุ่มงาน {{ department_text }}", indent=1.25, before=4, after=0)
    _p(doc, "ขออนุมัติใช้งบประมาณ เพื่อดำเนินงานตามโครงการ/กิจกรรม {{ bm_project }}"
            "{% if bm_activity_date %} ในวันที่ {{ bm_activity_date }}{% endif %}", align="justify", after=0)
    _p(doc, "เป็นเงิน {{ bm_total }} บาท ({{ bm_total_baht }}) เพื่อเป็นค่าใช้จ่าย ดังนี้", after=0)
    _p(doc, "{%p for ln in bm_lines %}")
    _p(doc, "{%p if ln.sub %}")
    _p(doc, "{{ ln.text }}", indent=2.25, after=0)
    _p(doc, "{%p else %}")
    _p(doc, "{{ ln.text }}", indent=1.25, after=0)
    _p(doc, "{%p endif %}")
    _p(doc, "{%p endfor %}")

    # ข้อ 1-5 งบโครงการ (ซ้าย) + ลงชื่อผู้รับผิดชอบ (ขวา)
    _sign_table(doc, [
        [("1. จำนวนเงินที่ได้รับอนุมัติ   {{ bm_approved }}  บาท", "left"),
         ("2. จำนวนเงินที่ขอใช้ไปแล้ว   {{ bm_used }}  บาท", "left"),
         ("3. เงินคงเหลือ   {{ bm_left }}  บาท", "left"),
         ("4. ขออนุมัติครั้งนี้   {{ bm_total }}  บาท", "left"),
         ("5. เงินคงเหลือยกไป   {{ bm_carry }}  บาท", "left")],
        [("", "center"),
         ("ลงชื่อ.....................................", "center"),
         ("( {{ bm_owner }} )", "center"),
         ("ผู้รับผิดชอบโครงการ/กิจกรรม", "center")],
    ], gap=False)
    _p(doc, "6. เสนอชื่อกรรมการตรวจรับพัสดุ / ตรวจงานจ้าง  "
            "{% for m in bm_inspectors %}6.{{ loop.index }} {{ m }}{% if not loop.last %}   {% endif %}{% endfor %}",
       before=2, after=2)

    _p(doc, "ความเห็นของเจ้าหน้าที่ควบคุมงบประมาณ", bold=True, after=0)
    _sign_table(doc, [
        [("☐ มีงบประมาณเพียงพอ", "left"), ("☐ มีงบประมาณไม่เพียงพอ", "left")],
        [("ลงชื่อ.....................................", "center"),
         ("( {{ finance_officer_text }} )", "center")],
    ], gap=False)
    _p(doc, "คำสั่ง", bold=True, before=4, after=0)
    _sign_table(doc, [
        [("☐ อนุมัติ และดำเนินการ", "left"),
         ("      มอบ ☐ งานการเงิน  ☐ งานพัสดุ", "left"),
         ("☐ ไม่อนุมัติ", "left"),
         ("☐ ให้ใช้งบประมาณเพิ่มเติมจาก ............................", "left")],
        [("ลงชื่อ.....................................", "center"),
         ("( {{ director_name }} )", "center"),
         ("{{ director_office }}", "center"),
         ("วันที่ ...................................", "center")],
    ], gap=False)
    _p(doc, "หมายเหตุ  1. กรณีจัดซื้อ/จัดจ้าง ให้ระบุรายการด้านหลัง", size=14, before=4, after=0)
    _p(doc, "               2. แนบสำเนาเอกสารต้นเรื่อง เช่น โครงการ/กิจกรรม ฯลฯ", size=14, after=0)

    # ===== หน้า 2: รายละเอียดรายการขอให้จัดซื้อ/จัดจ้าง =====
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    _p(doc, "รายละเอียดรายการขอให้จัดซื้อ / จัดจ้าง", align="center", bold=True, after=6)
    head = ["ที่", "รายการ", "จำนวนหน่วย", "ราคาต่อหน่วย", "รวมเป็นเงิน", "หมายเหตุ"]
    table = doc.add_table(rows=1, cols=len(head))
    table.style = "Table Grid"
    for i, text in enumerate(head):
        _set_cell(table.rows[0].cells[i], text, align="center", bold=True)
    _repeat_header_row(table.rows[0])
    _set_cell(table.add_row().cells[0], "{%tr for it in items %}")
    drow = table.add_row()
    d = drow.cells
    _no_split_row(drow)
    _set_cell(d[0], "{{ loop.index }}", align="center")
    _set_cell(d[1], "{{ it.name }}")
    _set_cell(d[2], "{{ it.quantity }} {{ it.unit }}", align="center")
    _set_cell(d[3], "{{ it.unit_price }}", align="right")
    _set_cell(d[4], "{{ it.amount }}", align="right")
    _set_cell(d[5], "{{ it.cost_type }}", align="center")
    _set_cell(table.add_row().cells[0], "{%tr endfor %}")
    tot = table.add_row().cells
    _set_cell(tot[1], "รวม", align="center", bold=True)
    _set_cell(tot[4], "{{ total_amount }}", align="right", bold=True)
    _fixed_cols(table, [Cm(1.0), Cm(6.6), Cm(2.4), Cm(2.2), Cm(2.3), Cm(2.0)])
    _p(doc, "", after=6)
    for t in ["หมายเหตุ  1. กรณีใช้งบประมาณ ต่ำ หรือสูงกว่า ที่ได้รับอนุมัติ ให้แจ้งผู้ควบคุมงบประมาณทราบด้วย",
              "               2. เจ้าหน้าที่ควบคุมงบประมาณ ดำเนินการ เพิ่ม / ลด ยอด ในทะเบียนคุมเงินงบประมาณให้เป็นปัจจุบันด้วย",
              "               3. เอกสารชุดนี้ ถือเป็นเอกสารต้นเรื่อง"]:
        _p(doc, t, size=14, after=0)

    TEMPLATES_DIR.mkdir(exist_ok=True)
    out = TEMPLATES_DIR / "บันทึกขอใช้งบประมาณ.docx"
    _save_atomic(doc, out)
    return out

def build_all():
    TEMPLATES_DIR.mkdir(exist_ok=True)
    built = [build_purchase_request(), build_inspection(), build_purchase_order(),
             build_result_report(), build_inspect_command(),
             build_quotation(), build_winner_announcement(), build_spec_committee(),
             build_purchase_command(), build_spec_command(),
             build_tor(), build_delivery_note(), build_disbursement(), build_budget_memo()]
    for path in built:
        try:
            glue_signatures(path)
            space_signatures(path)
        except Exception:
            pass      # แม่แบบยังใช้ได้ แค่ไม่ได้ตรึง/เว้นที่ลายเซ็น
    return built


def ensure_templates(force: bool = False) -> bool:
    """สร้างแม่แบบเอกสารพัสดุถ้ายังไม่มี หรือเก่ากว่าไฟล์โค้ดนี้ (build_templates.py)
    แม่แบบ .docx ไม่ได้ track ใน git จึงต้องสร้างใหม่ทุกครั้งที่โค้ดแม่แบบ/ตัวแปรเปลี่ยน
    (กัน 'stale template -> jinja UndefinedError -> 500' หลัง deploy). Idempotent + ปลอดภัย"""
    try:
        from app.services.render import TEMPLATE_FILES
        src_mtime = Path(__file__).resolve().stat().st_mtime
        outs = {TEMPLATES_DIR / fn for fn in TEMPLATE_FILES.values()}
        need = force or any((not o.exists()) or o.stat().st_mtime < src_mtime for o in outs)
        if need:
            build_all()
        return need
    except Exception as e:
        # อย่าให้ startup ล้มเพราะสร้างแม่แบบไม่ได้ แต่ต้องแจ้งเจ้าของ ไม่งั้นระบบใช้แม่แบบเก่าต่อเงียบ ๆ
        # (เคยเกิดจริง: โค้ดแม่แบบผิด -> แม่แบบไม่ถูกสร้างใหม่ -> เอกสารออกแบบเก่าโดยไม่มีใครรู้)
        print("[templates] สร้างแม่แบบเอกสารไม่สำเร็จ:", e)
        try:
            from app.services.error_alert import report_background
            report_background("สร้างแม่แบบเอกสารพัสดุ (build_templates)", e)
        except Exception:
            pass
        return False


if __name__ == "__main__":
    for f in build_all():
        print("สร้างแม่แบบ:", f.name)
