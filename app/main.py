from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import config
from app.database import Database
from app.routers import emby, filesystem, history, rules, settings, tasks
from app.services.processor import TaskProcessor

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(db_path: Path | None = None) -> FastAPI:
    app = FastAPI(
        title="UndProcessor",
        description="群晖 DSM / Emby MKV 语言标签修复工具（固定规则 + OpenAI 文本字幕推理 + 人工审核 + 回滚）",
        version="1.0.0",
    )

    db = Database(db_path or config.db_path)
    processor = TaskProcessor(db)
    app.state.db = db
    app.state.processor = processor

    app.include_router(filesystem.router)
    app.include_router(emby.router)
    app.include_router(tasks.router)
    app.include_router(rules.router)
    app.include_router(history.router)
    app.include_router(settings.router)

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/", include_in_schema=False)
    def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    return app


app = create_app()
