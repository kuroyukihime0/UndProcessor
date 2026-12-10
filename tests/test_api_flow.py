from __future__ import annotations

import os
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import config
from app.main import create_app


def _wait_task_done(client: TestClient, task_id: str, timeout_s: float = 5.0):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        resp = client.get(f"/api/tasks/{task_id}")
        assert resp.status_code == 200
        data = resp.json()
        if data["status"] in ("completed", "failed"):
            return data
        time.sleep(0.05)
    raise AssertionError("Task did not finish in time")


def test_full_api_workflow_with_rules_ai_apply_rollback_and_hardlink(tmp_path: Path, monkeypatch):
    media_root = tmp_path / "media"
    media_root.mkdir()
    db_path = tmp_path / "test.db"

    mkv_normal = media_root / "Movie.A.mkv"
    mkv_normal.write_bytes(b"fake-mkv-normal")

    seed_file = media_root / "seed.mkv"
    mkv_hardlink = media_root / "Movie.Hardlink.mkv"
    seed_file.write_bytes(b"fake-mkv-hl")
    os.link(seed_file, mkv_hardlink)

    monkeypatch.setattr(config, "media_roots", [media_root.resolve()])

    def fake_inspect_mkv(file_path: Path):
        st = file_path.stat()
        return {
            "file_path": str(file_path),
            "file_name": file_path.name,
            "file_size": st.st_size,
            "nlink": st.st_nlink,
            "is_hardlink": st.st_nlink > 1,
            "nfo_summary": "标题: 测试电影 | 国家/地区: 日本",
            "tracks": [
                {
                    "id": 0,
                    "number": 1,
                    "uid": "1001",
                    "type": "video",
                    "codec": "HEVC",
                    "language": "und",
                    "language_ietf": "",
                    "name": "",
                    "default_track": True,
                    "forced_track": False,
                    "is_text_subtitle": False,
                    "is_und": True,
                    "extra": {},
                },
                {
                    "id": 1,
                    "number": 2,
                    "uid": "2002",
                    "type": "audio",
                    "codec": "FLAC",
                    "language": "und",
                    "language_ietf": "",
                    "name": "",
                    "default_track": True,
                    "forced_track": False,
                    "is_text_subtitle": False,
                    "is_und": True,
                    "extra": {"channels": 2},
                },
                {
                    "id": 2,
                    "number": 3,
                    "uid": "3003",
                    "type": "subtitles",
                    "codec": "SubStationAlpha",
                    "language": "und",
                    "language_ietf": "",
                    "name": "简日双语",
                    "default_track": True,
                    "forced_track": False,
                    "is_text_subtitle": True,
                    "is_und": True,
                    "extra": {},
                },
                {
                    "id": 3,
                    "number": 4,
                    "uid": "4004",
                    "type": "subtitles",
                    "codec": "SubRip/SRT",
                    "language": "und",
                    "language_ietf": "",
                    "name": "",
                    "default_track": False,
                    "forced_track": False,
                    "is_text_subtitle": True,
                    "is_und": True,
                    "extra": {},
                },
            ],
        }

    def fake_extract_sub(file_path: Path, track_id: int, codec: str, max_lines: int = 24):
        return "這是繁體中文字幕對白\n我們明天見！"

    async def fake_infer(**kwargs):
        out = {}
        for t in kwargs["target_tracks"]:
            if t["track_id"] == 1:
                out[1] = {
                    "language": "jpn",
                    "language_ietf": "ja",
                    "track_name": "日语",
                    "confidence": "medium",
                    "reason": "根据 NFO 国家日本推测为日语原声，请人工核对",
                }
            elif t["track_id"] == 3:
                out[3] = {
                    "language": "chi",
                    "language_ietf": "zh-Hant",
                    "track_name": "繁体中文",
                    "confidence": "high",
                    "reason": "抽取对白文本为繁体中文",
                }
        return out

    executed_commands = []

    def fake_execute_mkvpropedit(cmd):
        executed_commands.append(cmd)
        return True, "The changes are written to the file."

    monkeypatch.setattr("app.services.processor.inspect_mkv", fake_inspect_mkv)
    monkeypatch.setattr("app.services.processor.extract_subtitle_sample", fake_extract_sub)
    monkeypatch.setattr("app.services.processor.infer_tracks_with_openai", fake_infer)
    monkeypatch.setattr("app.services.processor.execute_mkvpropedit", fake_execute_mkvpropedit)

    app = create_app(db_path=db_path)
    client = TestClient(app)

    # 1. 健康检查与首页
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/").status_code == 200

    # 2. 更新设置并确认 API Key 脱敏返回
    s_resp = client.put(
        "/api/settings",
        json={"openai_api_key": "sk-test-1234567890abcd", "openai_model": "gpt-4o-mini"},
    )
    assert s_resp.status_code == 200
    s_data = s_resp.json()
    assert s_data["openai_api_key"] == ""
    assert s_data["openai_api_key_configured"] is True
    assert s_data["openai_api_key_masked"].startswith("sk-tes")

    # 3. 创建扫描任务（不跳过硬链接，方便验证写入阶段的硬链接保护）
    t_resp = client.post(
        "/api/tasks",
        json={
            "paths": [str(mkv_normal), str(mkv_hardlink)],
            "skip_hardlinks": False,
            "use_fixed_rules": True,
            "use_ai": True,
            "ai_audio_inference": True,
        },
    )
    assert t_resp.status_code == 200
    task_id = t_resp.json()["id"]
    detail = _wait_task_done(client, task_id)
    assert detail["status"] == "completed"
    assert detail["matched_files"] == 2
    assert detail["total_proposals"] == 6

    # 检查普通文件的 3 条提案行为：
    normal_file = next(f for f in detail["files"] if f["file_name"] == "Movie.A.mkv")
    props_by_tid = {p["track_id"]: p for p in normal_file["proposals"]}

    # Track 1 (音轨，AI 仅元数据推测) -> 不应默认勾选！
    assert props_by_tid[1]["source"] == "ai_metadata"
    assert props_by_tid[1]["approved"] is False

    # Track 2 (字幕，命中固定规则 简日双语) -> 默认勾选！
    assert props_by_tid[2]["source"] == "fixed_rule"
    assert props_by_tid[2]["proposed_language_ietf"] == "zh-Hans"
    assert props_by_tid[2]["approved"] is True

    # Track 3 (文本字幕，AI 抽样高置信度) -> 默认勾选，且保存了抽样文本！
    assert props_by_tid[3]["source"] == "ai_subtitle"
    assert props_by_tid[3]["proposed_language_ietf"] == "zh-Hant"
    assert "繁體中文" in props_by_tid[3]["sample_text"]
    assert props_by_tid[3]["approved"] is True

    # 4. 人工勾选音轨并手动微调名称
    upd = client.patch(
        f"/api/tasks/proposals/{props_by_tid[1]['id']}",
        json={"proposed_name": "日语原声", "approved": True},
    )
    assert upd.status_code == 200
    assert upd.json()["source"] == "manual"
    assert upd.json()["approved"] is True

    # 同时勾选硬链接文件的一条提案，测试默认拒绝原地写硬链接
    hl_file = next(f for f in detail["files"] if f["file_name"] == "Movie.Hardlink.mkv")
    hl_prop = hl_file["proposals"][0]
    client.patch(f"/api/tasks/proposals/{hl_prop['id']}", json={"approved": True})

    # 5. Dry-Run 预览
    dry = client.post(f"/api/tasks/{task_id}/dry-run", json={}).json()
    assert dry["total_files"] == 2

    # 6. 应用修改（break_hardlinks=False -> 普通文件写入成功，硬链接文件被保护跳过）
    apply_res = client.post(
        f"/api/tasks/{task_id}/apply",
        json={"break_hardlinks": False},
    ).json()
    assert apply_res["applied_proposals"] == 3
    assert apply_res["skipped_hardlinks"] == 1
    assert len(executed_commands) == 1
    assert "track:=2002" in executed_commands[0]
    assert "track:=3003" in executed_commands[0]
    assert "track:=4004" in executed_commands[0]

    # 7. 开启 break_hardlinks=True 后，硬链接被安全断开并执行写入
    apply_hl = client.post(
        f"/api/tasks/{task_id}/apply",
        json={"break_hardlinks": True},
    ).json()
    assert apply_hl["applied_proposals"] == 1
    assert mkv_hardlink.stat().st_nlink == 1
    assert seed_file.stat().st_nlink == 1

    # 8. 查询历史记录并测试一键回滚
    hist = client.get("/api/history").json()["items"]
    assert len(hist) == 2
    rec_normal = next(h for h in hist if h["file_name"] == "Movie.A.mkv")
    rb = client.post(f"/api/history/{rec_normal['id']}/rollback").json()
    assert rb["ok"] is True
    # 确认回滚命令把原 und 和空的 language-ietf / name 恢复回去
    rb_cmd = rb["command"]
    assert "track:=2002" in rb_cmd
    assert "language=und" in rb_cmd
    assert "--delete" in rb_cmd
    assert "language-ietf" in rb_cmd


def test_api_filename_multi_track_rule_crud_and_sandbox(tmp_path: Path):
    app = create_app(db_path=tmp_path / "rules_multi.db")
    client = TestClient(app)

    create_resp = client.post(
        "/api/rules/fixed",
        json={
            "name": "XX字幕组多轨规则",
            "priority": 1,
            "match_field": "file_name",
            "match_mode": "contains",
            "pattern": "XX组",
            "actions": [
                {"selector": "a1", "language": "zh", "name": "国语"},
                {"selector": "s1", "language": "zh-hans", "name": "简体中文"},
                {"selector": "s2", "language": "zh-hant", "name": "繁体中文"},
            ],
        },
    )
    assert create_resp.status_code == 200
    created = create_resp.json()
    assert len(created["actions"]) == 3
    # 后端自动将 zh / zh-hans / zh-hant 规范为 mkvpropedit 合法双代码
    assert created["actions"][0]["language"] == "chi"
    assert created["actions"][0]["language_ietf"] == "zh"
    assert created["actions"][1]["language"] == "chi"
    assert created["actions"][1]["language_ietf"] == "zh-Hans"
    assert created["actions"][2]["language"] == "chi"
    assert created["actions"][2]["language_ietf"] == "zh-Hant"

    # 整片模拟测试沙盒
    test_resp = client.post(
        "/api/rules/fixed/test",
        json={
            "file_path": "/media/番剧/[XX组] 测试剧集 01.mkv",
            "tracks": [
                {"selector": "a1", "track_type": "audio", "type_index": 1, "number": 2},
                {"selector": "a2", "track_type": "audio", "type_index": 2, "number": 3},
                {"selector": "s1", "track_type": "subtitles", "type_index": 1, "number": 4},
                {"selector": "s2", "track_type": "subtitles", "type_index": 2, "number": 5},
            ],
        },
    )
    assert test_resp.status_code == 200
    body = test_resp.json()
    assert body["matched"] is True
    by_sel = {t["selector"]: t for t in body["tracks"]}
    assert by_sel["a1"]["matched"] is True
    assert by_sel["a1"]["result"]["proposed_language_ietf"] == "zh"
    assert by_sel["a2"]["matched"] is False
    assert by_sel["s1"]["matched"] is True
    assert by_sel["s1"]["result"]["proposed_language_ietf"] == "zh-Hans"
    assert by_sel["s2"]["matched"] is True
    assert by_sel["s2"]["result"]["proposed_language_ietf"] == "zh-Hant"
