"""Studio backend. Routes mount at /api/plugins/everyday-studio/ and are reached
through the desktop page's ``ctx.rest``.

The page never reads the filesystem: it asks this router, which owns the library,
the brand kit and the specimen allowlist. That is what keeps the desktop half
free of paths and lets a remote session see the same works as a local one.

Binary answers (thumbnails, specimen sheets, PNG/PDF exports) come back as JSON
with base64 data rather than as file responses: ``ctx.rest`` speaks JSON through
the app's own bridge, so a blob URL built on the page travels with the connection
in a way a relative ``/api`` URL cannot.
"""

from __future__ import annotations

import asyncio
import base64
import sys
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse

_HERE = Path(__file__).resolve().parent.parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

from studio_export import read_preview, render, resolve_chrome  # noqa: E402
from studio_specimens import read_specimen  # noqa: E402
from studio_store import Store, StudioError, open_store  # noqa: E402

router = APIRouter()
_THUMB_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def _store() -> Store:
    return open_store()


def _fail(message: str, code: int = 400, kind: str = "error") -> JSONResponse:
    return JSONResponse({"ok": False, "error": message, "code": kind}, status_code=code)


def _fail_from(exc: StudioError) -> JSONResponse:
    return _fail(str(exc), exc.status, exc.code)


def _b64(data: bytes, mime: str) -> dict:
    return {"mime": mime, "size": len(data), "data": base64.b64encode(data).decode("ascii")}


@router.get("/health")
async def health():
    store = await asyncio.to_thread(_store)
    works = await asyncio.to_thread(store.list_works)
    return {
        "ok": True,
        "works": len(works),
        "library": str(store.library_path),
        "chrome": bool(resolve_chrome()),
        "specimens": str(_HERE / "skills" / "studio" / "assets" / "style-specimens"),
    }


@router.get("/works")
async def works():
    store = await asyncio.to_thread(_store)
    listed = await asyncio.to_thread(store.list_works)
    brand_name = None
    try:
        kit = (await asyncio.to_thread(store.get_brand))["kit"]
        brand_name = kit["name"] if kit else None
    except StudioError:
        brand_name = None
    return {"ok": True, "works": listed, "brandName": brand_name, "chrome": bool(resolve_chrome())}


@router.get("/brand")
async def brand_get():
    store = await asyncio.to_thread(_store)
    try:
        result = await asyncio.to_thread(store.get_brand)
    except StudioError as exc:
        return _fail_from(exc)
    return {"ok": True, **result}


@router.post("/brand")
async def brand_save(body: Optional[dict[str, Any]] = None):
    payload = body or {}
    kit = payload.get("kit") if isinstance(payload.get("kit"), dict) else payload
    store = await asyncio.to_thread(_store)
    try:
        result = await asyncio.to_thread(store.save_brand, kit)
    except StudioError as exc:
        return _fail_from(exc)
    return {"ok": True, **result}


@router.get("/thumb")
async def thumb(name: str = ""):
    store = await asyncio.to_thread(_store)
    candidate = name.strip()
    if not candidate or "/" in candidate or "\\" in candidate or candidate.startswith("."):
        return _fail("not a thumbnail name", 404, "not_found")
    file = store.thumbs_dir / candidate
    mime = _THUMB_TYPES.get(file.suffix.lower())
    if not mime:
        return _fail("not a thumbnail type", 404, "not_found")
    try:
        info = file.lstat()
    except OSError:
        return _fail("no thumbnail", 404, "not_found")
    if file.is_symlink() or not info.st_size:
        return _fail("no thumbnail", 404, "not_found")
    try:
        data = await asyncio.to_thread(file.read_bytes)
    except OSError:
        return _fail("no thumbnail", 404, "not_found")
    return {"ok": True, **_b64(data, mime)}


@router.get("/specimen")
async def specimen(name: str = ""):
    found = await asyncio.to_thread(read_specimen, name)
    if not found:
        return _fail("no such specimen", 404, "not_found")
    data, mime = found
    return {"ok": True, **_b64(data, mime)}


@router.get("/preview")
async def preview(id: str = ""):
    store = await asyncio.to_thread(_store)
    try:
        work = await asyncio.to_thread(store.find_work, id)
        html = await asyncio.to_thread(read_preview, work)
    except StudioError as exc:
        return _fail_from(exc)
    return {"ok": True, "id": work["id"], "title": work["title"], "html": html.decode("utf-8", "replace")}


@router.get("/export")
async def export(id: str = "", format: str = ""):
    store = await asyncio.to_thread(_store)
    try:
        work = await asyncio.to_thread(store.find_work, id)
    except StudioError as exc:
        return _fail_from(exc)
    fmt = (format or "").strip().lower()
    try:
        data, filename = await asyncio.to_thread(render, work, fmt, resolve_chrome(), store.dir)
    except StudioError as exc:
        return _fail_from(exc)
    mime = "application/pdf" if fmt == "pdf" else "image/png"
    return {"ok": True, "filename": filename, **_b64(data, mime)}
