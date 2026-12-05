"""ดูตัวอย่างไฟล์ Word จากลิงก์ดาวน์โหลด (GET) ที่มีอยู่แล้วในหน้า โดยไม่ต้องเขียน route แยกทุกงาน

doc-preview.js: ลิงก์ .docx ในกล่อง data-dp-auto ได้ปุ่มรูปตาอัตโนมัติ
เรียก route เดิมภายในแอปด้วยคุกกี้ของผู้ใช้เอง สิทธิ์และ middleware เดิมคุมให้ครบ
"""
from urllib.parse import urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

router = APIRouter()
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _safe(u: str) -> str:
    s = urlsplit(u or "")
    if s.scheme or s.netloc or not (u or "").startswith("/") or u.startswith("//") \
            or u.startswith("/doc-preview/"):
        return ""
    return u


async def _asgi_get(request: Request, u: str):
    """เรียก route ภายในแอปเดียวกันแบบ GET ด้วยคุกกี้ของผู้ใช้ (ไม่พึ่ง httpx)"""
    s = urlsplit(u)
    hdrs = [(b"host", (request.headers.get("host") or "internal").encode()),
            (b"cookie", request.headers.get("cookie", "").encode()),
            (b"user-agent", b"ddoc-preview")]
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET",
             "scheme": request.url.scheme, "path": s.path, "raw_path": s.path.encode(),
             "query_string": s.query.encode(), "root_path": "", "headers": hdrs,
             "client": request.scope.get("client"), "server": request.scope.get("server")}
    out = {"status": 500, "headers": [], "body": bytearray()}
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"] = msg["status"]
            out["headers"] = msg.get("headers", [])
        elif msg["type"] == "http.response.body":
            out["body"] += msg.get("body", b"")

    await request.app(scope, receive, send)
    ctype = next((v.decode("latin-1") for k, v in out["headers"] if k.lower() == b"content-type"), "")
    return out["status"], ctype, bytes(out["body"])


@router.get("/doc-preview/link")
async def link_preview(request: Request, u: str = "", doc: str = "", label: str = ""):
    u = _safe(u)
    if not u:
        return JSONResponse({"ok": False, "msg": "ไม่พบเอกสารนี้", "docs": []})
    if not doc:
        return JSONResponse({"docs": [{"key": "1", "label": label or "ตัวอย่างเอกสาร", "file": u}]})
    from app.services import doc_preview as dp
    from app.tenancy import current_school_id
    if not dp.available():
        return JSONResponse({"ok": False, "msg": "เซิร์ฟเวอร์ยังไม่พร้อมแสดงตัวอย่าง ดาวน์โหลดไปเปิดแทน"})
    tid = current_school_id.get()
    try:
        status, ctype, body = await _asgi_get(request, u)
        if status != 200 or DOCX not in ctype:
            detail = ""
            try:
                import json as _json
                detail = str(_json.loads(body).get("detail") or "")
            except Exception:
                pass
            if detail:
                return JSONResponse({"ok": False, "msg": "ยังออกเอกสารนี้ไม่ได้: " + detail})
            return JSONResponse({"ok": False, "msg": "ยังออกเอกสารนี้ไม่ได้ ลองกดดาวน์โหลดเพื่อดูข้อความแจ้ง"})
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "preview.docx"
            p.write_bytes(body)
            m = await run_in_threadpool(dp.build, p, tid)
    except (dp.PreviewBusy, dp.PreviewFailed) as e:
        return JSONResponse({"ok": False, "msg": str(e)})
    except Exception:
        return JSONResponse({"ok": False, "msg": "สร้างตัวอย่างไม่สำเร็จ ดาวน์โหลดไปเปิดแทน"})
    return JSONResponse({"ok": True, "total": m["total"], "cut": m["cut"],
                         "pages": [f"/approvals/preview/{m['key']}/{i}.png" for i in range(1, m["pages"] + 1)]})
