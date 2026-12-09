"""แบนเนอร์เลื่อนหน้าภาพรวมโรงเรียน (ใช้ร่วมทุกโรงเรียน)
เก็บรายการที่ <data>/home_banners.json ภาพเก็บด้วย notice_media (เสิร์ฟที่ /notice-media/)"""
import json
from pathlib import Path

_SAMPLE = Path(__file__).resolve().parent.parent / "content" / "home_banners.json"


def _path() -> Path:
    from app import accounts
    return accounts.get_data_dir() / "home_banners.json"


def has_saved() -> bool:
    return _path().is_file()


def load() -> list[dict]:
    src = _path() if has_saved() else _SAMPLE
    try:
        items = json.loads(src.read_text(encoding="utf-8"))
    except Exception:
        return []
    out = []
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        href = (it.get("href") or "").strip()
        if not href.startswith("/") or href.startswith("//"):
            href = ""
        out.append({"img": (it.get("img") or "").strip(), "href": href,
                    "alt": (it.get("alt") or "").strip(), "on": it.get("on", True) is not False})
    return out


def save(items: list[dict]) -> None:
    p = _path()
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(p)
