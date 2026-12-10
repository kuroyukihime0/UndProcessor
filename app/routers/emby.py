from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from app.schemas import EmbyScanRequest
from app.services.emby_db_service import (
    inspect_emby_database_status,
    scan_emby_und_mkv,
)

router = APIRouter(prefix="/api/emby", tags=["emby"])


@router.get("/status")
async def get_emby_db_status(
    request: Request, db_path: Optional[str] = Query(default=None)
) -> Dict[str, Any]:
    db = request.app.state.db
    saved = db.get_settings()
    target_path = (db_path if db_path is not None else saved.get("emby_db_path", "")) or ""
    return await asyncio.to_thread(inspect_emby_database_status, target_path)


@router.post("/scan")
async def scan_emby_database(
    request: Request, payload: EmbyScanRequest
) -> Dict[str, Any]:
    db = request.app.state.db
    saved = db.get_settings()

    target_path = (
        payload.db_path if payload.db_path is not None else saved.get("emby_db_path", "")
    )
    mappings = (
        payload.path_mappings
        if payload.path_mappings is not None
        else saved.get("emby_path_mappings", [])
    )
    exclude_ext = (
        payload.exclude_external_subtitles
        if payload.exclude_external_subtitles is not None
        else bool(saved.get("emby_exclude_external_subtitles", True))
    )
    include_und = (
        payload.include_explicit_und
        if payload.include_explicit_und is not None
        else bool(saved.get("emby_include_explicit_und", True))
    )

    try:
        return await asyncio.to_thread(
            scan_emby_und_mkv,
            raw_path=str(target_path or ""),
            path_mappings=mappings,
            include_audio=payload.include_audio,
            include_subtitles=payload.include_subtitles,
            mkv_only=payload.mkv_only,
            exclude_external_subtitles=exclude_ext,
            include_explicit_und=include_und,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"查询 Emby 数据库失败: {exc}") from exc
