from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("")
def list_history(request: Request, limit: int = 100) -> Dict[str, Any]:
    db = request.app.state.db
    return {"items": db.list_history(limit=limit)}


@router.post("/{record_id}/rollback")
async def rollback_record(request: Request, record_id: int) -> Dict[str, Any]:
    processor = request.app.state.processor
    try:
        return await processor.rollback_history_record(record_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="历史记录不存在")
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
