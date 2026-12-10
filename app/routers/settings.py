from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from app.presets import EMBY_LANGUAGE_PRESETS
from app.schemas import SettingsUpdate, TestOpenAIRequest
from app.services.ai_service import list_openai_models, test_openai_connection

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def get_settings(request: Request) -> Dict[str, Any]:
    db = request.app.state.db
    data = db.get_settings()
    key = data.get("openai_api_key", "")
    masked = ""
    if key:
        masked = f"{key[:6]}...{key[-4:]}" if len(key) > 12 else "****"
    return {
        **data,
        "openai_api_key": "",
        "openai_api_key_configured": bool(key),
        "openai_api_key_masked": masked,
    }


@router.put("")
def update_settings(request: Request, payload: SettingsUpdate) -> Dict[str, Any]:
    db = request.app.state.db
    updates = payload.model_dump(exclude_unset=True)
    # 若前端未修改 API Key（空字符串），保留原密钥；若传 "__CLEAR__" 则清空
    if "openai_api_key" in updates:
        val = (updates["openai_api_key"] or "").strip()
        if val == "":
            updates.pop("openai_api_key")
        elif val == "__CLEAR__":
            updates["openai_api_key"] = ""
    db.update_settings(updates)
    return get_settings(request)


@router.get("/languages")
def get_language_presets() -> Dict[str, Any]:
    return {"items": EMBY_LANGUAGE_PRESETS}


@router.post("/test-openai")
async def test_openai(request: Request, payload: TestOpenAIRequest) -> Dict[str, Any]:
    db = request.app.state.db
    saved = db.get_settings()
    base_url = payload.openai_base_url or saved["openai_base_url"]
    api_key = (
        payload.openai_api_key
        if payload.openai_api_key
        else saved.get("openai_api_key", "")
    )
    model = payload.openai_model or saved["openai_model"]
    timeout = float(payload.openai_timeout or saved.get("openai_timeout", 20))
    try:
        return await test_openai_connection(base_url, api_key, model, timeout=min(timeout, 30.0))
    except Exception as exc:
        return {"ok": False, "status_code": 0, "message": str(exc)}


@router.post("/models")
async def fetch_openai_models(request: Request, payload: TestOpenAIRequest) -> Dict[str, Any]:
    db = request.app.state.db
    saved = db.get_settings()
    base_url = payload.openai_base_url or saved["openai_base_url"]
    api_key = (
        payload.openai_api_key
        if payload.openai_api_key
        else saved.get("openai_api_key", "")
    )
    try:
        models = await list_openai_models(base_url, api_key)
        return {"items": models}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
