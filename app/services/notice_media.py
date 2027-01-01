"""Shared announcement images and a ready-to-use onboarding announcement."""
import io
import re
import secrets
from pathlib import Path

IMAGE_MAX = 5 * 1024 * 1024
PROMO = {
    "kind": "promo",
    "title": "🎁 ซื้อแพ็กเกจครบทุกงาน รับฟรี! บริการช่วยตั้งค่าข้อมูลเริ่มต้น",
    "items": "ทีมงานช่วยนำเข้านักเรียน ครู ครุภัณฑ์ ยอดเงิน และตารางเรียนให้ เริ่มใช้ได้ทันทีไม่ต้องคีย์เอง",
    "note": "",
    "display_mode": "popup",
    "image_url": "/static/images/announcements/setup-onboarding.png",
    "cta_label": "ดูแพ็กเกจ",
    "cta_href": "/support?setup=new#setup-service",
}


def media_dir() -> Path:
    from app import accounts
    return accounts.get_data_dir() / "notice-media"


def image_path(name: str) -> Path | None:
    if not re.fullmatch(r"[a-f0-9]{32}\.webp", name or ""):
        return None
    path = media_dir() / name
    return path if path.is_file() else None


def save_image(data: bytes, box=(1200, 900)) -> str:
    from PIL import Image, ImageOps, UnidentifiedImageError
    if not data or len(data) > IMAGE_MAX:
        raise ValueError("ใช้รูปขนาดไม่เกิน 5 MB")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ("JPEG", "PNG", "WEBP") or im.width * im.height > 20_000_000:
                raise ValueError("ใช้รูป JPG, PNG หรือ WebP ขนาดไม่เกิน 20 ล้านพิกเซล")
            im.verify()
        with Image.open(io.BytesIO(data)) as raw:
            im = ImageOps.exif_transpose(raw).convert("RGBA")
            im.thumbnail(box)
            directory = media_dir()
            directory.mkdir(parents=True, exist_ok=True)
            name = secrets.token_hex(16) + ".webp"
            im.save(directory / name, "WEBP", quality=88, method=4)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("เปิดรูปไม่ได้ กรุณาใช้ไฟล์ JPG, PNG หรือ WebP") from exc
    return "/notice-media/" + name


def email_image(url: str) -> bytes | None:
    """รูปประกาศแบบ JPEG สำหรับฝังในอีเมล (Outlook เปิด WebP ไม่ได้) · ไม่มีรูปหรือเปิดไม่ได้ = None"""
    from PIL import Image
    if (url or "").startswith("/notice-media/"):
        path = image_path(url.rsplit("/", 1)[-1])
    elif url == PROMO["image_url"]:
        path = Path(__file__).resolve().parents[1] / url.lstrip("/")
    else:
        path = None
    if path is None:
        return None
    try:
        with Image.open(path) as raw:
            im = raw.convert("RGBA")
        im.thumbnail((1200, 1600))
        page = Image.new("RGB", im.size, "white")
        page.paste(im, mask=im.getchannel("A"))
        out = io.BytesIO()
        page.save(out, "JPEG", quality=85, optimize=True)
        return out.getvalue()
    except OSError:
        return None


def safe_link(value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if not value.startswith("/") or value.startswith("//") or "\\" in value or any(ord(c) < 32 for c in value):
        raise ValueError("ลิงก์ปุ่มต้องเป็นหน้าในระบบ เช่น /checkout")
    return value[:300]
