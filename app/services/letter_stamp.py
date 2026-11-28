"""ประทับตรารับ + เกษียณหนังสือ ลงบนไฟล์หนังสือรับ (PDF หรือรูป) คืนเป็น PDF ใหม่
ไฟล์ต้นฉบับไม่ถูกแก้ สร้างใหม่ทุกครั้งที่ดาวน์โหลด

- ตรารับ (มุมขวาบน หน้าแรก): ชื่อโรงเรียน เลขรับ วันที่ เวลา
- เกษียณ (ที่ว่างล่างสุดของหน้าแรก ถ้าไม่พอขึ้นแผ่นเกษียณต่อท้าย):
  ธุรการเสนอ + ลายเซ็น และ ข้อสั่งการ ผอ. + ลายเซ็น + วันที่
"""
from __future__ import annotations

from html import escape
from pathlib import Path

import fitz  # PyMuPDF

from app.thai_utils import thai_date

_FONT_DIR = Path(__file__).resolve().parents[2] / "deploy" / "fonts"
_CSS = f"""
@font-face {{ font-family: sb; src: url("THSarabunNew.ttf"); }}
@font-face {{ font-family: sb; font-weight: bold; src: url("THSarabunNew Bold.ttf"); }}
* {{ font-family: sb; color: #1f3a93; line-height: 1.12; }}
p {{ margin: 0; }}
.c {{ text-align: center; }}
"""
_BLUE = (0.12, 0.23, 0.58)
_BOX_W = 230          # กว้างกล่องเกษียณ (pt)
_SIG_H = 26


def _html(page, rect, body: str, size: float = 14):
    page.insert_htmlbox(rect, f'<div style="font-size:{size}pt">{body}</div>', css=_CSS,
                        archive=fitz.Archive(str(_FONT_DIR)))


def _open(src: Path) -> fitz.Document:
    if src.suffix.lower() == ".pdf":
        return fitz.open(str(src))
    img = fitz.open(str(src))                       # รูป -> PDF หน้า A4 (ย่อให้พอดี)
    pdf = fitz.open()
    page = pdf.new_page(width=595, height=842)
    page.insert_image(page.rect + (20, 20, -20, -20), stream=src.read_bytes(), keep_proportion=True)
    img.close()
    return pdf


def _free_bottom(page) -> float:
    """y ล่างสุดที่มีเนื้อหา (ข้อความ/รูป) ในหน้า"""
    y = 0.0
    for b in page.get_text("blocks"):
        y = max(y, b[3])
    for info in page.get_image_info():
        r = fitz.Rect(info["bbox"])
        if r.height < page.rect.height * 0.9:       # ไม่นับรูปสแกนเต็มหน้า
            y = max(y, r.y1)
    for d in page.get_drawings():
        y = max(y, d["rect"].y1) if d["rect"].height < 50 else y
    return y


def _sign_block(name: str, sig: Path | None, when, label: str = "") -> tuple[str, Path | None]:
    lines = []
    if sig is None:
        lines.append('<p class="c">ลงชื่อ ......................................</p>')
    lines.append(f'<p class="c">({escape(name)})</p>' if name else "")
    if label:
        lines.append(f'<p class="c">{escape(label)}</p>')
    if when:
        lines.append(f'<p class="c">{thai_date(when)}</p>')
    return "".join(lines), sig


def _sig_path(fn: str) -> Path | None:
    if not fn:
        return None
    from app.services.signature import signatures_dir
    p = signatures_dir() / Path(fn).name
    return p if p.exists() else None


def _draw_section(page, x: float, y: float, title: str, text: str, name: str, sig_fn: str,
                  when, label: str) -> float:
    """วาดข้อความ + ลายเซ็น 1 ช่วง คืน y ถัดไป"""
    w = _BOX_W
    body = f'<p><b>{escape(title)}</b></p><p>{escape(text).replace(chr(10), "<br>")}</p>'
    r = fitz.Rect(x, y, x + w, y + 400)
    spare, _ = page.insert_htmlbox(r, f'<div style="font-size:16pt">{body}</div>', css=_CSS,
                                   archive=fitz.Archive(str(_FONT_DIR)))
    y = y + (400 - spare if spare >= 0 else 60) + 2
    sig = _sig_path(sig_fn)
    if sig:
        page.insert_image(fitz.Rect(x + w / 2 - 55, y, x + w / 2 + 55, y + _SIG_H),
                          filename=str(sig), keep_proportion=True)
        y += _SIG_H
    tail, _ = _sign_block(name, sig, when, label)
    r = fitz.Rect(x, y, x + w, y + 200)
    spare, _ = page.insert_htmlbox(r, f'<div style="font-size:16pt">{tail}</div>', css=_CSS,
                                   archive=fitz.Archive(str(_FONT_DIR)))
    return y + (200 - spare if spare >= 0 else 40) + 8


def _sections(r):
    out = []
    if r.route_note:
        out.append(("เรียน ผู้อำนวยการโรงเรียน", r.route_note, r.route_by or "", r.route_sig or "",
                    r.route_at, "เจ้าหน้าที่ธุรการ"))
    if r.director_order and r.director_name:
        out.append(("ข้อสั่งการ", r.director_order, r.director_name, r.director_sig or "",
                    r.director_at, "ผู้อำนวยการโรงเรียน"))
    return out


def _measure(sections) -> float:
    """ประมาณความสูงที่ต้องใช้ (วาดลงหน้าว่างชั่วคราว)"""
    tmp = fitz.open()
    pg = tmp.new_page(width=595, height=3000)
    y = 0.0
    for s in sections:
        y = _draw_section(pg, 0, y, *s)
    tmp.close()
    return y


def stamp_letter(src: Path, r, school_name: str = "") -> bytes:
    doc = _open(src)
    page = doc[0]
    W, H = page.rect.width, page.rect.height
    page.clean_contents()
    if page.rotation:
        page.set_rotation(0)

    # ---------- ตรารับ มุมขวาบน ----------
    if r.recv_no or r.recv_date:
        box = fitz.Rect(W - 190, 14, W - 18, 84)
        page.draw_rect(box, color=_BLUE, width=1.1, fill=(1, 1, 1), fill_opacity=0.92)
        rd = r.recv_date
        body = (f'<p class="c"><b>{escape(school_name or "โรงเรียน")}</b></p>'
                f'<p>เลขรับ {r.recv_no or "-"}</p>'
                f'<p>วันที่ {thai_date(rd) if rd else "-"}</p>'
                f'<p>เวลา {rd.strftime("%H.%M") + " น." if rd and (rd.hour or rd.minute) else "-"}</p>')
        _html(page, box + (6, 2, -4, 0), body, 14)

    # ---------- เกษียณ ----------
    secs = _sections(r)
    if secs:
        need = _measure(secs) + 12
        x = W - _BOX_W - 36
        y = max(_free_bottom(page) + 10, H * 0.45)
        if y + need > H - 18:                       # ที่ไม่พอ: แผ่นเกษียณต่อท้ายหน้าแรก
            page = doc.new_page(pno=1, width=W, height=H)
            _html(page, fitz.Rect(40, 40, W - 40, 80),
                  f'<p class="c"><b>แผ่นเกษียณหนังสือ</b></p>'
                  f'<p class="c">เลขรับ {r.recv_no or "-"} เรื่อง {escape(r.subject or "-")}</p>', 15)
            y = 100
        for s in secs:
            y = _draw_section(page, x, y, *s)
    data = doc.tobytes(garbage=3, deflate=True)
    doc.close()
    return data
