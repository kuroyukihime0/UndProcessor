from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from app.config import config
from app.services.mkv_service import check_mkvtoolnix_status, inspect_mkv
from app.services.rule_engine import ensure_track_short_refs

router = APIRouter(prefix="/api/fs", tags=["filesystem"])


@router.get("/system")
def get_system_status() -> Dict[str, Any]:
    roots = [
        {
            "path": str(r),
            "exists": r.exists(),
            "is_dir": r.is_dir(),
        }
        for r in config.media_roots
    ]
    return {
        "media_roots": roots,
        "mkvtoolnix": check_mkvtoolnix_status(),
    }


@router.get("/browse")
def browse_directory(path: Optional[str] = Query(default=None)) -> Dict[str, Any]:
    if not path:
        return {
            "current_path": "",
            "parent_path": None,
            "is_root_list": True,
            "entries": [
                {
                    "name": r.name or str(r),
                    "path": str(r),
                    "is_dir": True,
                    "exists": r.exists(),
                    "size": 0,
                    "nlink": 1,
                }
                for r in config.media_roots
            ],
        }

    target = Path(path).resolve()
    if not config.is_path_allowed(target):
        raise HTTPException(status_code=403, detail="无权访问挂载媒体目录之外的路径")
    if not target.exists() or not target.is_dir():
        raise HTTPException(status_code=404, detail=f"目录不存在: {path}")

    parent: Optional[str] = None
    if target not in config.media_roots:
        candidate_parent = target.parent.resolve()
        if config.is_path_allowed(candidate_parent):
            parent = str(candidate_parent)

    dirs: List[Dict[str, Any]] = []
    files: List[Dict[str, Any]] = []
    try:
        for child in sorted(target.iterdir(), key=lambda x: x.name.lower()):
            if child.name.startswith(".") or child.name == "@eaDir":
                continue
            try:
                st = child.stat()
            except OSError:
                continue
            if child.is_dir():
                dirs.append(
                    {
                        "name": child.name,
                        "path": str(child.resolve()),
                        "is_dir": True,
                        "size": 0,
                        "nlink": 1,
                    }
                )
            elif child.is_file() and child.suffix.lower() == ".mkv":
                files.append(
                    {
                        "name": child.name,
                        "path": str(child.resolve()),
                        "is_dir": False,
                        "size": st.st_size,
                        "nlink": st.st_nlink,
                        "is_hardlink": st.st_nlink > 1,
                    }
                )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=f"无权限读取目录: {exc}") from exc

    return {
        "current_path": str(target),
        "parent_path": parent,
        "is_root_list": False,
        "entries": dirs + files,
    }


@router.get("/inspect")
def inspect_single_file(path: str = Query(...)) -> Dict[str, Any]:
    target = Path(path).resolve()
    if not config.is_path_allowed(target):
        raise HTTPException(status_code=403, detail="无权访问挂载媒体目录之外的路径")
    if not target.is_file() or target.suffix.lower() != ".mkv":
        raise HTTPException(status_code=404, detail=f"MKV 文件不存在: {path}")
    try:
        info = inspect_mkv(target)
        info["tracks"] = ensure_track_short_refs(info["tracks"])
        return info
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
