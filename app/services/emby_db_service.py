from __future__ import annotations

import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.config import config


def resolve_emby_db_file(raw_path: str) -> Path:
    """Resolve either a direct library.db file path or the Emby data directory containing library.db."""
    cleaned = (raw_path or "").strip()
    if not cleaned:
        raise ValueError("请先配置 Emby 数据库路径（如 /emby-data/library.db）")
    p = Path(cleaned)
    if p.is_dir():
        return p / "library.db"
    return p


def _copy_db_snapshot(db_file: Path, tmp_dir: Path) -> Path:
    """
    Copy library.db (plus -wal / -shm if present) into a temporary directory so we
    never lock or modify the live Emby database, and still work cleanly on `:ro` Docker mounts.
    """
    if not db_file.is_file():
        raise FileNotFoundError(f"未找到 Emby 数据库文件: {db_file}")

    dest_db = tmp_dir / db_file.name
    shutil.copy2(db_file, dest_db)

    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{db_file}{suffix}")
        if sidecar.is_file():
            try:
                shutil.copy2(sidecar, tmp_dir / sidecar.name)
            except OSError:
                # 极少数只读或竞态场景允许忽略 sidecar 复制失败
                pass
    return dest_db


def apply_path_mappings(emby_path: str, mappings: List[Dict[str, str]]) -> str:
    """Map Emby internal path prefix to UndProcessor container path (longest prefix first)."""
    if not emby_path or not mappings:
        return emby_path

    normalized_rules: List[Tuple[str, str]] = []
    for m in mappings:
        src = str(m.get("from") or m.get("source_prefix") or "").strip().rstrip("/")
        dst = str(m.get("to") or m.get("target_prefix") or "").strip().rstrip("/")
        if src and dst:
            normalized_rules.append((src, dst))

    normalized_rules.sort(key=lambda pair: len(pair[0]), reverse=True)

    for src, dst in normalized_rules:
        if emby_path == src:
            return dst
        if emby_path.startswith(src + "/"):
            return dst + emby_path[len(src) :]
    return emby_path


def _open_readonly_sqlite(snapshot_db: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{snapshot_db}?mode=ro", uri=True, timeout=15.0)
    conn.row_factory = sqlite3.Row
    return conn


def inspect_emby_database_status(raw_path: str) -> Dict[str, Any]:
    """Verify that the configured Emby library.db exists, is readable, and has expected tables."""
    try:
        db_file = resolve_emby_db_file(raw_path)
    except ValueError as exc:
        return {"ok": False, "db_file": raw_path, "message": str(exc)}

    if not db_file.is_file():
        return {
            "ok": False,
            "db_file": str(db_file),
            "message": f"未找到数据库文件: {db_file}（请确认已在 Docker 中挂载 Emby data 目录）",
        }

    st = db_file.stat()
    wal_exists = Path(f"{db_file}-wal").is_file()

    try:
        with tempfile.TemporaryDirectory(prefix="undproc_emby_chk_") as tmp:
            snap = _copy_db_snapshot(db_file, Path(tmp))
            conn = _open_readonly_sqlite(snap)
            try:
                tables = {
                    row["name"]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                has_items = "MediaItems" in tables
                has_streams = "MediaStreams2" in tables
                if not (has_items and has_streams):
                    return {
                        "ok": False,
                        "db_file": str(db_file),
                        "message": "数据库缺少 MediaItems 或 MediaStreams2 表，可能不是有效的 Emby library.db",
                    }
                mkv_count = conn.execute(
                    "SELECT COUNT(*) FROM main.MediaItems WHERE Path IS NOT NULL AND LOWER(Path) LIKE '%.mkv'"
                ).fetchone()[0]
            finally:
                conn.close()
    except Exception as exc:
        return {
            "ok": False,
            "db_file": str(db_file),
            "message": f"只读读取 Emby 数据库失败: {exc}",
        }

    return {
        "ok": True,
        "db_file": str(db_file),
        "file_size": st.st_size,
        "modified_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
        "wal_detected": wal_exists,
        "total_mkv_in_emby": int(mkv_count),
        "message": f"只读连接成功（Emby 媒体库内共记录 {mkv_count} 个 MKV 文件）",
    }


def scan_emby_und_mkv(
    raw_path: str,
    path_mappings: Optional[List[Dict[str, str]]] = None,
    include_audio: bool = True,
    include_subtitles: bool = True,
    mkv_only: bool = True,
    exclude_external_subtitles: bool = True,
    include_explicit_und: bool = True,
) -> Dict[str, Any]:
    """
    Query Emby's library.db (via read-only snapshot) for MKV files containing
    audio (StreamType=1) and/or subtitle (StreamType=3) streams with missing/und language.

    Matches reference query rules:
      - Audio: StreamType = 1 AND Codec NOT IN ('mp3', 'lrc', 'flac') AND Language IS NULL (or 'und')
      - Subtitle: StreamType = 3 AND Codec NOT IN ('text', 'lrc') AND Language IS NULL (or 'und')
    """
    db_file = resolve_emby_db_file(raw_path)
    mappings = path_mappings or []

    lang_condition = (
        "(ms.Language IS NULL OR TRIM(ms.Language) = '' OR LOWER(TRIM(ms.Language)) = 'und')"
        if include_explicit_und
        else "ms.Language IS NULL"
    )
    path_filter = "AND LOWER(mi.Path) LIKE '%.mkv'" if mkv_only else ""

    items_by_path: Dict[str, Dict[str, Any]] = {}

    with tempfile.TemporaryDirectory(prefix="undproc_emby_scan_") as tmp:
        snap = _copy_db_snapshot(db_file, Path(tmp))
        conn = _open_readonly_sqlite(snap)
        try:
            ms_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(MediaStreams2)").fetchall()
            }
            has_stream_index = "StreamIndex" in ms_cols
            has_is_external = "IsExternal" in ms_cols
            has_title = "Title" in ms_cols
            has_display_title = "DisplayTitle" in ms_cols

            select_cols = [
                "mi.Id AS item_id",
                "mi.Path AS file_path",
                "ms.StreamType AS stream_type",
                "ms.Codec AS codec",
                "ms.Language AS language",
                "ms.StreamIndex AS stream_index" if has_stream_index else "NULL AS stream_index",
                "ms.IsExternal AS is_external" if has_is_external else "0 AS is_external",
                "ms.Title AS title" if has_title else "'' AS title",
                "ms.DisplayTitle AS display_title" if has_display_title else "'' AS display_title",
            ]
            select_clause = ", ".join(select_cols)

            def _record_rows(rows: List[sqlite3.Row], kind: str) -> None:
                for row in rows:
                    emby_p = str(row["file_path"] or "").strip()
                    if not emby_p:
                        continue
                    entry = items_by_path.get(emby_p)
                    if not entry:
                        mapped_p = apply_path_mappings(emby_p, mappings)
                        local_path = Path(mapped_p)
                        allowed = False
                        exists = False
                        nlink = 1
                        file_size = 0
                        try:
                            allowed = config.is_path_allowed(local_path)
                            if local_path.is_file():
                                exists = True
                                st = local_path.stat()
                                nlink = st.st_nlink
                                file_size = st.st_size
                        except OSError:
                            pass

                        entry = {
                            "emby_path": emby_p,
                            "local_path": str(local_path),
                            "file_name": Path(emby_p).name,
                            "exists": exists,
                            "allowed": allowed,
                            "can_process": exists and allowed,
                            "file_size": file_size,
                            "nlink": nlink,
                            "is_hardlink": nlink > 1,
                            "has_und_audio": False,
                            "has_und_subtitle": False,
                            "audio_streams": [],
                            "subtitle_streams": [],
                        }
                        items_by_path[emby_p] = entry

                    stream_info = {
                        "stream_index": row["stream_index"],
                        "codec": row["codec"] or "",
                        "language": row["language"] if row["language"] is not None else "NULL",
                        "title": row["title"] or row["display_title"] or "",
                        "is_external": bool(row["is_external"]),
                    }
                    if kind == "audio":
                        entry["has_und_audio"] = True
                        entry["audio_streams"].append(stream_info)
                    else:
                        entry["has_und_subtitle"] = True
                        entry["subtitle_streams"].append(stream_info)

            if include_audio:
                audio_sql = f"""
                    SELECT {select_clause}
                    FROM main.MediaItems mi
                    JOIN main.MediaStreams2 ms ON mi.Id = ms.ItemId
                    WHERE mi.Path IS NOT NULL
                      {path_filter}
                      AND ms.StreamType = 1
                      AND (ms.Codec IS NULL OR LOWER(ms.Codec) NOT IN ('mp3', 'lrc', 'flac'))
                      AND {lang_condition}
                    ORDER BY mi.Path ASC
                """
                _record_rows(conn.execute(audio_sql).fetchall(), "audio")

            if include_subtitles:
                ext_filter = (
                    "AND (ms.IsExternal IS NULL OR ms.IsExternal = 0)"
                    if (exclude_external_subtitles and has_is_external)
                    else ""
                )
                sub_sql = f"""
                    SELECT {select_clause}
                    FROM main.MediaItems mi
                    JOIN main.MediaStreams2 ms ON mi.Id = ms.ItemId
                    WHERE mi.Path IS NOT NULL
                      {path_filter}
                      AND ms.StreamType = 3
                      AND (ms.Codec IS NULL OR LOWER(ms.Codec) NOT IN ('text', 'lrc'))
                      {ext_filter}
                      AND {lang_condition}
                    ORDER BY mi.Path ASC
                """
                _record_rows(conn.execute(sub_sql).fetchall(), "subtitles")
        finally:
            conn.close()

    items = sorted(items_by_path.values(), key=lambda x: x["emby_path"].lower())
    audio_file_count = sum(1 for i in items if i["has_und_audio"])
    sub_file_count = sum(1 for i in items if i["has_und_subtitle"])
    processable_count = sum(1 for i in items if i["can_process"])
    hardlink_count = sum(1 for i in items if i["is_hardlink"])
    unreachable_count = len(items) - processable_count

    return {
        "db_file": str(db_file),
        "total_files": len(items),
        "audio_files": audio_file_count,
        "subtitle_files": sub_file_count,
        "processable_files": processable_count,
        "unreachable_files": unreachable_count,
        "hardlink_files": hardlink_count,
        "items": items,
    }
