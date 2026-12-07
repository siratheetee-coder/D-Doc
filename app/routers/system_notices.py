from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from app.services.notice_media import image_path

router = APIRouter()


@router.get("/notice-media/{name}")
def notice_image(name: str):
    path = image_path(name)
    if path is None:
        raise HTTPException(404)
    return FileResponse(path, media_type="image/webp", headers={
        "Cache-Control": "public, max-age=31536000, immutable",
        "X-Content-Type-Options": "nosniff",
    })
