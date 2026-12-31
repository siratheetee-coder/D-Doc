# -*- coding: utf-8 -*-
"""ติดตั้งเว็บเป็นไอคอนบนมือถือ (PWA)

/manifest.webmanifest  ชื่อ ไอคอน และหน้าแรกของแอป
/sw.js                 แสดงหน้า "ไม่มีอินเทอร์เน็ต" เท่านั้น ไม่เก็บข้อมูลโรงเรียนไว้ในเครื่อง
/app                   หน้าแรกเมื่อแตะไอคอน พาไปหน้าที่ตรงกับบทบาท
"""
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

router = APIRouter()
_STATIC = Path(__file__).resolve().parents[1] / "static"


@router.get("/manifest.webmanifest")
def manifest():
    def icon(name, size, purpose="any"):
        return {"src": f"/static/{name}.png?v=1", "sizes": f"{size}x{size}", "type": "image/png", "purpose": purpose}
    return JSONResponse({
        "id": "/app", "start_url": "/app", "scope": "/", "display": "standalone", "lang": "th",
        "name": "Easy Ekkasan", "short_name": "Ekkasan",
        "description": "ระบบจัดการเอกสารและพัสดุสำหรับโรงเรียน",
        "background_color": "#ffffff", "theme_color": "#ffffff",
        "icons": [icon("app-icon-192", 192), icon("app-icon-512", 512),
                  icon("app-icon-maskable-512", 512, "maskable")],
    }, media_type="application/manifest+json", headers={"Cache-Control": "public, max-age=3600"})


@router.get("/sw.js")
def service_worker():
    # ต้องเสิร์ฟจากราก (ไม่ใช่ /static) จึงจะดูแลได้ทุกหน้า · no-cache ให้เครื่องผู้ใช้ได้ตัวใหม่เสมอ
    return FileResponse(_STATIC / "sw.js", media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@router.get("/app")
def app_start(request: Request):
    from app.routers.auth import _expired
    s = request.session
    if not s.get("uid") or _expired(s):
        return RedirectResponse("/login?next=/app", status_code=303)
    if s.get("role") == "superadmin":
        dest = "/admin-console"
    elif s.get("student_id"):
        dest = "/student"
    elif s.get("director") and not s.get("owner"):
        dest = "/approvals"            # ผอ./รองผอ. เจอเรื่องรออนุมัติก่อน
    else:
        dest = "/"
    return RedirectResponse(dest, status_code=303)
