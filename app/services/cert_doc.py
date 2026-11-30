# -*- coding: utf-8 -*-
"""
cert_doc.py
-----------
ออกเกียรติบัตรจากรูปพื้นหลังที่ผู้ใช้อัปโหลด + พิมพ์ชื่อ (และข้อความเสริม) ทับตามตำแหน่งที่เลือก
ทำทีละชื่อ -> รวมเป็น PDF หลายหน้า (1 คน/หน้า) ด้วย Pillow

ฟอนต์ไทย: ใช้ Prompt (.ttf) ที่ฝังในรีโป (app/static/fonts) ใช้ได้ทั้ง Windows/Linux
"""
from pathlib import Path

from app.database import get_data_dir
from app.services.file_upload import uploads_dir

_FONT_DIR = Path(__file__).resolve().parent.parent / "static" / "fonts"


def _safe(text: str) -> str:
    from app.services.filenames import fit_name
    return fit_name(_safe_chars(text))


def _safe_chars(text: str) -> str:
    for ch in '<>:"/\\|?*\n\r\t':
        text = text.replace(ch, "_")
    return text.strip()[:60]


FONT_FILES = {"regular": "Prompt-Regular.ttf", "medium": "Prompt-Medium.ttf",
              "semi": "Prompt-SemiBold.ttf", "bold": "Prompt-Bold.ttf"}
ANCHORS = {"center": "mm", "left": "lm", "right": "rm"}


def _font(px: int, bold: bool = True, weight: str = ""):
    from PIL import ImageFont
    name = FONT_FILES.get(weight) or ("Prompt-SemiBold.ttf" if bold else "Prompt-Regular.ttf")
    return ImageFont.truetype(str(_FONT_DIR / name), max(8, int(px)))


TEMPLATE_STYLES = {
    "gold": ("#fffaf0", "#b8860b", "#7a5a00"),
    "blue": ("#f5f9ff", "#1d4ed8", "#1e3a8a"),
    "green": ("#f6fff8", "#15803d", "#14532d"),
}


def render_template_bg(style: str, school: str, activity: str, line: str = "") -> bytes:
    """แม่แบบสำเร็จ: กรอบ + ชื่อโรงเรียน + ชื่อกิจกรรม เว้นที่ว่างกลางหน้าไว้พิมพ์ชื่อ (A4 แนวนอน 150 dpi)"""
    from io import BytesIO
    from PIL import Image, ImageDraw
    bg, main, dark = TEMPLATE_STYLES.get(style, TEMPLATE_STYLES["gold"])
    W, H = 1754, 1240
    img = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(img)
    d.rectangle([36, 36, W - 37, H - 37], outline=main, width=14)
    d.rectangle([70, 70, W - 71, H - 71], outline=main, width=3)
    for cx, cy in ((70, 70), (W - 71, 70), (70, H - 71), (W - 71, H - 71)):
        d.ellipse([cx - 22, cy - 22, cx + 22, cy + 22], fill=main)
    d.text((W / 2, 200), (school or "โรงเรียน").strip()[:60], font=_font(64, weight="semi"), fill=dark, anchor="mm")
    d.text((W / 2, 330), "เกียรติบัตรฉบับนี้ให้ไว้เพื่อแสดงว่า", font=_font(44, weight="regular"), fill="#334155", anchor="mm")
    d.line([W * 0.22, 640, W * 0.78, 640], fill=main, width=3)
    d.text((W / 2, 740), (activity or "").strip()[:80], font=_font(46, weight="medium"), fill=dark, anchor="mm")
    if line.strip():
        d.text((W / 2, 830), line.strip()[:90], font=_font(36, weight="regular"), fill="#334155", anchor="mm")
    d.line([W * 0.62, 1050, W * 0.86, 1050], fill="#94a3b8", width=2)
    d.text((W * 0.74, 1090), "ผู้อำนวยการโรงเรียน", font=_font(32, weight="regular"), fill="#334155", anchor="mm")
    out = BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


def render_certificates(batch, names: list, school, numbers: list = None) -> str:
    """วาดชื่อทับรูปพื้นหลังทีละคน -> คืน path ไฟล์ PDF หลายหน้า
    numbers = list เลขที่เกียรติบัตร (เรียงตรงกับ names) ถ้าเปิดใช้เลขที่"""
    from PIL import Image, ImageDraw, ImageOps
    bg_path = uploads_dir() / (batch.bg_image or "")
    if not bg_path.exists():
        raise FileNotFoundError("ไม่พบรูปพื้นหลังเกียรติบัตร")
    base = ImageOps.exif_transpose(Image.open(bg_path)).convert("RGB")
    W, H = base.size

    name_px = max(10, int(W * float(batch.name_size or 48) / 1000))   # ขนาดชื่อ ~ %width
    sub_px = max(8, int(name_px * 0.5))
    color = batch.name_color or "#1a1a1a"
    nx = W * float(batch.name_x if batch.name_x is not None else 50) / 100.0
    ny = H * float(batch.name_y if batch.name_y is not None else 45) / 100.0
    name_font = _font(name_px, weight=getattr(batch, "name_font", "") or "semi")
    anchor = ANCHORS.get(getattr(batch, "name_align", "") or "center", "mm")
    sub_font = _font(sub_px, bold=False)
    sub_text = (batch.sub_text or "").strip()

    # เลขที่เกียรติบัตร
    cert_on = bool(getattr(batch, "cert_no_on", 0)) and numbers
    cno_px = max(8, int(W * float(getattr(batch, "cert_no_size", 26) or 26) / 1000))
    cno_font = _font(cno_px, bold=False)
    cnx = W * float(getattr(batch, "cert_no_x", None) if getattr(batch, "cert_no_x", None) is not None else 50) / 100.0
    cny = H * float(getattr(batch, "cert_no_y", None) if getattr(batch, "cert_no_y", None) is not None else 85) / 100.0

    pages = []
    for i, nm in enumerate(names):
        nm = (nm or "").strip()
        if not nm:
            continue
        img = base.copy()
        d = ImageDraw.Draw(img)
        d.text((nx, ny), nm, font=name_font, fill=color, anchor=anchor)
        if sub_text:
            d.text((nx, ny + name_px * 0.95), sub_text, font=sub_font, fill=color, anchor=anchor)
        if cert_on and i < len(numbers) and numbers[i]:
            d.text((cnx, cny), str(numbers[i]), font=cno_font, fill=color, anchor="mm")
        pages.append(img)

    if not pages:
        raise ValueError("ไม่มีรายชื่อสำหรับออกเกียรติบัตร")

    out_dir = get_data_dir() / "documents"
    out_dir.mkdir(exist_ok=True)
    out_path = out_dir / (_safe(f"เกียรติบัตร_{batch.title or batch.id}") + ".pdf")
    pages[0].save(str(out_path), "PDF", save_all=True, append_images=pages[1:], resolution=150)
    return str(out_path)
