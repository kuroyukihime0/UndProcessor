from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request

from app.schemas import (
    ApplyTaskRequest,
    BatchProposalApprovalRequest,
    CreateTaskRequest,
    ProposalUpdateRequest,
)

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


@router.get("")
def list_tasks(request: Request, limit: int = 30) -> Dict[str, Any]:
    db = request.app.state.db
    return {"items": db.list_tasks(limit=limit)}


@router.post("")
async def create_task(
    request: Request, payload: CreateTaskRequest, background_tasks: BackgroundTasks
) -> Dict[str, Any]:
    processor = request.app.state.processor
    opts = payload.model_dump()
    summary = processor.create_analysis_task(opts)
    background_tasks.add_task(processor.run_analysis, summary["id"], opts)
    return summary


@router.get("/{task_id}")
def get_task(request: Request, task_id: str) -> Dict[str, Any]:
    db = request.app.state.db
    detail = db.get_task_detail(task_id)
    if not detail:
        raise HTTPException(status_code=404, detail="任务不存在")
    return detail


@router.delete("/{task_id}")
def delete_task(request: Request, task_id: str) -> Dict[str, Any]:
    db = request.app.state.db
    ok = db.delete_task(task_id)
    if not ok:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {"ok": True}


@router.patch("/proposals/{proposal_id}")
def update_proposal(
    request: Request, proposal_id: int, payload: ProposalUpdateRequest
) -> Dict[str, Any]:
    db = request.app.state.db
    updates = payload.model_dump(exclude_unset=True)
    updated = db.update_proposal(proposal_id, updates)
    if not updated:
        raise HTTPException(status_code=404, detail="提案不存在")
    return updated


@router.post("/{task_id}/batch-approve")
def batch_approve(
    request: Request, task_id: str, payload: BatchProposalApprovalRequest
) -> Dict[str, Any]:
    db = request.app.state.db
    if not db.get_task_summary(task_id):
        raise HTTPException(status_code=404, detail="任务不存在")
    count = db.batch_approve_proposals(task_id, payload.mode)
    return {"ok": True, "updated": count}


@router.post("/{task_id}/dry-run")
def dry_run_task(
    request: Request, task_id: str, payload: ApplyTaskRequest
) -> Dict[str, Any]:
    processor = request.app.state.processor
    try:
        plan = processor.build_dry_run_plan(task_id, proposal_ids=payload.proposal_ids)
    except KeyError:
        raise HTTPException(status_code=404, detail="任务不存在")
    return {
        "total_files": len(plan),
        "items": [
            {
                "file_path": p["file_path"],
                "file_name": p["file_name"],
                "is_hardlink": p["is_hardlink"],
                "nlink": p["nlink"],
                "proposal_ids": p["proposal_ids"],
                "command": p["command"],
                "command_shell": p["command_shell"],
            }
            for p in plan
        ],
    }


@router.post("/{task_id}/apply")
async def apply_task(
    request: Request, task_id: str, payload: ApplyTaskRequest
) -> Dict[str, Any]:
    processor = request.app.state.processor
    try:
        result = await processor.apply_task_proposals(
            task_id=task_id,
            proposal_ids=payload.proposal_ids,
            break_hardlinks=payload.break_hardlinks,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="任务不存在")
    return result
