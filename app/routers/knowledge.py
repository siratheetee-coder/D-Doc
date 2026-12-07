# -*- coding: utf-8 -*-
"""คลังความรู้ /knowledge - บทความสาธารณะ (ไม่ต้องล็อกอิน) สำหรับ SEO
เนื้อหาเขียนจาก /admin-console/articles ดูรูปแบบไฟล์ที่ app/services/articles.py"""
import json
import re
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse

from app.services import articles
from app.templating import templates

router = APIRouter()


def _clips() -> list:
    """คลิปสั้นจากช่อง YouTube Easy Ekkasan แก้ที่ app/content/clips.json (ใหม่สุดก่อน)"""
    try:
        return json.loads((Path(__file__).resolve().parent.parent / "content" / "clips.json").read_text(encoding="utf-8"))
    except Exception:
        return []


def _can_see_drafts(request: Request) -> bool:
    return request.session.get("role") == "superadmin"


@router.get("/knowledge", response_class=HTMLResponse)
def knowledge_list(request: Request):
    from app.routers.auth import site_url
    drafts = _can_see_drafts(request)
    return templates.TemplateResponse("knowledge_list.html", {
        "request": request, "items": articles.all_articles(include_drafts=drafts),
        "show_drafts": drafts, "site_url": site_url(), "cat_style": articles.style_of, "tabs": articles.CATEGORY_TABS,
        "clips": _clips(),
    })


_MEDIA = re.compile(r"^[a-f0-9]{16}\.(jpg|png|pdf)$")


@router.get("/knowledge/media/{name}")
def knowledge_media(name: str):
    """รูปและ PDF ที่อัปโหลดจากคอนโซล ชื่อไฟล์สุ่มโดยระบบ จึงเก็บแคชยาวได้"""
    path = articles.media_dir() / name
    if not _MEDIA.match(name or "") or not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path, headers={"Cache-Control": "public, max-age=31536000, immutable",
                                       "X-Content-Type-Options": "nosniff"})


@router.get("/knowledge/{slug}", response_class=HTMLResponse)
def knowledge_article(slug: str, request: Request):
    from app.routers.auth import site_url
    drafts = _can_see_drafts(request)
    art = articles.get(slug, include_drafts=drafts)
    if not art:      # 404 จริง (ไม่ redirect) ให้ Google รู้ว่าไม่มีหน้านี้
        return templates.TemplateResponse("knowledge_list.html", {
            "request": request, "items": articles.all_articles(include_drafts=drafts),
            "show_drafts": drafts, "site_url": site_url(), "cat_style": articles.style_of, "tabs": articles.CATEGORY_TABS, "not_found": True,
        }, status_code=404)
    return templates.TemplateResponse("knowledge_article.html", {
        "request": request, "a": art, "related": articles.related(art), "site_url": site_url(), "cat_style": articles.style_of,
    })
