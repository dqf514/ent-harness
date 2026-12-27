"""公开官网信息与经过白名单校验的桌面安装包下载。"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_db
from app.core.errors import AppError
from app.core.settings_store import get_value
from app.modules.iam.client_auth import registration_available

router = APIRouter(tags=["public-site"])


def _download_dir() -> Path:
    if settings.client_download_dir:
        return Path(settings.client_download_dir).resolve()
    return Path(__file__).resolve().parents[4] / "desktop" / "release"


def _downloads() -> list[dict]:
    manifest = _download_dir() / "downloads.json"
    if not manifest.is_file():
        return []
    try:
        payload = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    items = []
    for item in payload.get("items", []):
        filename = str(item.get("filename") or "")
        if not filename or Path(filename).name != filename or not (_download_dir() / filename).is_file():
            continue
        items.append({
            "platform": item.get("platform", "windows"),
            "arch": item.get("arch", "x64"),
            "version": str(item.get("version") or ""),
            "filename": filename,
            "size": int(item.get("size") or 0),
            "sha256": str(item.get("sha256") or ""),
            "url": f"{settings.api_prefix}/public/downloads/{filename}",
        })
    return items


@router.api_route("/public/client-updates/latest.yml", methods=["GET", "HEAD"])
async def latest_client_update() -> Response:
    path = _download_dir() / "latest.yml"
    if not path.is_file():
        raise AppError("not_found", "客户端更新清单尚未发布", 404)
    return Response(
        path.read_bytes(),
        media_type="text/yaml; charset=utf-8",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate", "X-Content-Type-Options": "nosniff"},
    )


@router.api_route("/public/client-updates/{filename}", methods=["GET", "HEAD"])
async def download_client_update_file(filename: str) -> FileResponse:
    installer = next((item for item in _downloads() if item["platform"] == "windows" and item["arch"] == "x64"), None)
    if installer is None or filename not in (installer["filename"], f"{installer['filename']}.blockmap"):
        raise AppError("not_found", "更新文件不存在或不是当前发布版本", 404)
    return FileResponse(
        _download_dir() / filename,
        filename=filename,
        media_type="application/octet-stream",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.get("/public/site")
async def public_site(db: AsyncSession = Depends(get_db)) -> dict:
    brand = await get_value(db, "brand", {})
    return {
        "product": settings.app_name,
        "company_name": brand.get("company_name") or "",
        "registration_available": await registration_available(db),
        "workspace_url": "/workspace/",
        "client_protocol": "entharness",
        "downloads": _downloads(),
    }


@router.api_route("/public/downloads/{filename}", methods=["GET", "HEAD"])
async def download_client(filename: str) -> FileResponse:
    item = next((entry for entry in _downloads() if entry["filename"] == filename), None)
    if item is None:
        raise AppError("not_found", "安装包不存在或尚未发布", 404)
    return FileResponse(
        _download_dir() / filename,
        filename=filename,
        media_type="application/octet-stream",
        headers={"X-Content-Type-Options": "nosniff"},
    )
