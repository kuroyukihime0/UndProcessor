from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import config
from app.main import create_app
from app.services.emby_db_service import (
    apply_path_mappings,
    inspect_emby_database_status,
    scan_emby_und_mkv,
)


def _create_mock_emby_library_db(db_dir: Path) -> Path:
    db_file = db_dir / "library.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.executescript(
        """
        CREATE TABLE MediaItems (
            Id INTEGER PRIMARY KEY,
            Path TEXT
        );
        CREATE TABLE MediaStreams2 (
            ItemId INTEGER,
            StreamIndex INTEGER,
            StreamType INTEGER,
            Codec TEXT,
            Language TEXT,
            IsExternal INTEGER DEFAULT 0,
            Title TEXT DEFAULT '',
            DisplayTitle TEXT DEFAULT ''
        );
        """
    )
    conn.executemany(
        "INSERT INTO MediaItems (Id, Path) VALUES (?, ?)",
        [
            (1, "/emby_media/Movies/Valid.Und.AudioAndSub.mkv"),
            (2, "/emby_media/Movies/Only.Flac.Audio.mkv"),
            (3, "/emby_media/Movies/Only.External.Sub.mkv"),
            (4, "/emby_media/Movies/Already.Tagged.mkv"),
            (5, "/emby_media/Movies/Missing.Local.mkv"),
            (6, "/emby_media/Movies/Some.Video.mp4"),
            (7, "/emby_media/Movies/Explicit.Und.mkv"),
        ],
    )
    conn.executemany(
        """
        INSERT INTO MediaStreams2 (ItemId, StreamIndex, StreamType, Codec, Language, IsExternal, Title)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [
            # Item 1: dts 缺语言 + ass 缺语言（都应检出）
            (1, 1, 1, "dts", None, 0, ""),
            (1, 2, 3, "ass", None, 0, "未命名"),
            # Item 2: 音轨是 flac（按脚本规则排除），字幕是 text（按脚本规则排除）-> 不应检出
            (2, 1, 1, "flac", None, 0, ""),
            (2, 2, 3, "text", None, 0, ""),
            # Item 3: 仅外挂字幕缺失语言 -> 默认排除外挂时不检出，关闭排除时检出
            (3, 1, 1, "aac", "jpn", 0, ""),
            (3, 2, 3, "subrip", None, 1, "external"),
            # Item 4: 均已标注语言 -> 不应检出
            (4, 1, 1, "ac3", "chi", 0, ""),
            (4, 2, 3, "ass", "zh-Hans", 0, ""),
            # Item 5: 本地不存在（测试不可达标记）
            (5, 1, 1, "ac3", None, 0, ""),
            # Item 6: 非 mkv（mkv_only=True 时不检出）
            (6, 1, 1, "aac", None, 0, ""),
            # Item 7: 显式 Language='und' 字幕
            (7, 1, 3, "subrip", "und", 0, ""),
        ],
    )
    conn.commit()
    conn.close()
    return db_file


def test_apply_path_mappings_prefers_longest_prefix():
    mappings = [
        {"from": "/data", "to": "/media"},
        {"from": "/data/anime", "to": "/anime"},
    ]
    assert apply_path_mappings("/data/anime/01.mkv", mappings) == "/anime/01.mkv"
    assert apply_path_mappings("/data/movies/a.mkv", mappings) == "/media/movies/a.mkv"
    assert apply_path_mappings("/other/a.mkv", mappings) == "/other/a.mkv"


def test_emby_readonly_scan_and_api(tmp_path: Path, monkeypatch):
    emby_dir = tmp_path / "emby_data"
    emby_dir.mkdir()
    db_file = _create_mock_emby_library_db(emby_dir)

    local_media = tmp_path / "media"
    movies_dir = local_media / "Movies"
    movies_dir.mkdir(parents=True)

    f1 = movies_dir / "Valid.Und.AudioAndSub.mkv"
    f1.write_bytes(b"fake-mkv-1")

    seed = tmp_path / "seed_explicit.mkv"
    f7 = movies_dir / "Explicit.Und.mkv"
    seed.write_bytes(b"fake-mkv-7")
    os.link(seed, f7)

    monkeypatch.setattr(config, "media_roots", [local_media.resolve()])

    # 1. 检测目录路径也能自动解析 library.db，且对原目录只读无写入
    before_mtime = db_file.stat().st_mtime_ns
    status = inspect_emby_database_status(str(emby_dir))
    assert status["ok"] is True
    assert status["total_mkv_in_emby"] == 6
    assert db_file.stat().st_mtime_ns == before_mtime

    # 2. 执行只读扫描 + 路径映射
    mappings = [{"from": "/emby_media", "to": str(local_media)}]
    res = scan_emby_und_mkv(
        raw_path=str(db_file),
        path_mappings=mappings,
        include_audio=True,
        include_subtitles=True,
        mkv_only=True,
        exclude_external_subtitles=True,
        include_explicit_und=True,
    )
    names = [i["file_name"] for i in res["items"]]
    assert names == [
        "Explicit.Und.mkv",
        "Missing.Local.mkv",
        "Valid.Und.AudioAndSub.mkv",
    ]
    by_name = {i["file_name"]: i for i in res["items"]}

    assert by_name["Valid.Und.AudioAndSub.mkv"]["has_und_audio"] is True
    assert by_name["Valid.Und.AudioAndSub.mkv"]["has_und_subtitle"] is True
    assert by_name["Valid.Und.AudioAndSub.mkv"]["can_process"] is True
    assert by_name["Valid.Und.AudioAndSub.mkv"]["is_hardlink"] is False

    assert by_name["Explicit.Und.mkv"]["has_und_subtitle"] is True
    assert by_name["Explicit.Und.mkv"]["can_process"] is True
    assert by_name["Explicit.Und.mkv"]["is_hardlink"] is True

    assert by_name["Missing.Local.mkv"]["exists"] is False
    assert by_name["Missing.Local.mkv"]["can_process"] is False

    # 3. 验证仅 Language IS NULL 模式（完全贴合原脚本）时，不含 Explicit.Und.mkv
    res_null_only = scan_emby_und_mkv(
        raw_path=str(db_file),
        path_mappings=mappings,
        exclude_external_subtitles=True,
        include_explicit_und=False,
    )
    assert [i["file_name"] for i in res_null_only["items"]] == [
        "Missing.Local.mkv",
        "Valid.Und.AudioAndSub.mkv",
    ]

    # 4. 通过 FastAPI 路由保存配置并拉取
    app = create_app(db_path=tmp_path / "app.db")
    client = TestClient(app)

    put_resp = client.put(
        "/api/settings",
        json={"emby_db_path": str(db_file), "emby_path_mappings": mappings},
    )
    assert put_resp.status_code == 200

    st_resp = client.get("/api/emby/status")
    assert st_resp.status_code == 200
    assert st_resp.json()["ok"] is True

    scan_resp = client.post("/api/emby/scan", json={})
    assert scan_resp.status_code == 200
    body = scan_resp.json()
    assert body["total_files"] == 3
    assert body["processable_files"] == 2
    assert body["unreachable_files"] == 1
    assert body["hardlink_files"] == 1
