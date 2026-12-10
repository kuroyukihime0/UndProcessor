from __future__ import annotations

import asyncio
import shlex
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.config import config
from app.database import Database
from app.presets import resolve_from_existing_ietf
from app.services.ai_service import infer_tracks_with_openai
from app.services.mkv_service import (
    break_hardlink_safely,
    build_mkvpropedit_command,
    collect_mkv_files,
    execute_mkvpropedit,
    extract_subtitle_sample,
    inspect_mkv,
)
from app.services.rule_engine import ensure_track_short_refs, match_fixed_rules


class TaskProcessor:
    """Orchestrates scanning, fixed rules, text-subtitle sampling, AI inference, applying, and rollback."""

    def __init__(self, db: Database) -> None:
        self.db = db
        self._running_tasks: Dict[str, asyncio.Task[Any]] = {}

    def create_analysis_task(self, options: Dict[str, Any]) -> Dict[str, Any]:
        task_id = uuid.uuid4().hex[:12]
        return self.db.create_task(task_id, options)

    def start_analysis_task(self, options: Dict[str, Any]) -> Dict[str, Any]:
        summary = self.create_analysis_task(options)
        task_id = summary["id"]
        bg = asyncio.create_task(self.run_analysis(task_id, options))
        self._running_tasks[task_id] = bg
        bg.add_done_callback(lambda _: self._running_tasks.pop(task_id, None))
        return summary

    async def run_analysis(self, task_id: str, options: Dict[str, Any]) -> None:
        self.db.update_task(task_id, status="running")
        self.db.append_task_log(task_id, "开始扫描指定路径中的 MKV 文件...")

        try:
            mkv_files = await asyncio.to_thread(
                collect_mkv_files,
                options.get("paths", []),
                bool(options.get("recursive", True)),
            )
        except Exception as exc:
            self.db.update_task(task_id, status="failed", error_message=str(exc))
            self.db.append_task_log(task_id, f"扫描失败: {exc}", level="error")
            return

        total_files = len(mkv_files)
        self.db.update_task(task_id, total_files=total_files)
        self.db.append_task_log(task_id, f"共发现 {total_files} 个 MKV 文件，准备逐个分析。")

        if total_files == 0:
            self.db.update_task(task_id, status="completed")
            self.db.append_task_log(task_id, "未找到任何 MKV 文件。", level="warning")
            return

        settings = self.db.get_settings()
        fixed_rules = self.db.list_fixed_rules(enabled_only=True) if options.get("use_fixed_rules", True) else []

        profile_prompt = ""
        profile_id = options.get("profile_id")
        if profile_id is not None:
            prof = self.db.get_prompt_profile(int(profile_id))
            if prof:
                profile_prompt = prof["prompt_text"]
        else:
            prof = self.db.get_default_prompt_profile()
            if prof:
                profile_prompt = prof["prompt_text"]

        concurrency = max(1, min(10, int(settings.get("max_concurrency", config.max_workers))))
        sem = asyncio.Semaphore(concurrency)
        counters = {"processed": 0, "matched_files": 0, "proposals": 0}
        lock = asyncio.Lock()

        async def handle_one(file_path: Path) -> None:
            async with sem:
                try:
                    file_proposals = await self._analyze_single_file(
                        task_id=task_id,
                        file_path=file_path,
                        options=options,
                        settings=settings,
                        fixed_rules=fixed_rules,
                        profile_prompt=profile_prompt,
                    )
                except Exception as exc:
                    self.db.append_task_log(
                        task_id,
                        f"分析失败 [{file_path.name}]: {exc}",
                        level="error",
                    )
                    self.db.add_task_file(
                        task_id,
                        {
                            "file_path": str(file_path),
                            "file_name": file_path.name,
                            "status": "error",
                            "error_message": str(exc),
                        },
                    )
                    file_proposals = 0

                async with lock:
                    counters["processed"] += 1
                    if file_proposals > 0:
                        counters["matched_files"] += 1
                        counters["proposals"] += file_proposals
                    self.db.update_task(
                        task_id,
                        processed_files=counters["processed"],
                        matched_files=counters["matched_files"],
                        total_proposals=counters["proposals"],
                    )

        await asyncio.gather(*(handle_one(p) for p in mkv_files))
        self.db.update_task(task_id, status="completed")
        self.db.append_task_log(
            task_id,
            f"分析完成：扫描 {total_files} 个文件，匹配 {counters['matched_files']} 个文件，生成 {counters['proposals']} 条待审核提案。",
        )

    async def _analyze_single_file(
        self,
        task_id: str,
        file_path: Path,
        options: Dict[str, Any],
        settings: Dict[str, Any],
        fixed_rules: List[Dict[str, Any]],
        profile_prompt: str,
    ) -> int:
        info = await asyncio.to_thread(inspect_mkv, file_path)
        tracks = ensure_track_short_refs(info["tracks"])

        und_only = bool(options.get("und_only", True))
        include_audio = bool(options.get("include_audio", True))
        include_subtitles = bool(options.get("include_subtitles", True))
        skip_hardlinks = bool(options.get("skip_hardlinks", True))

        candidate_tracks: List[Dict[str, Any]] = []
        for t in tracks:
            if t["type"] == "audio" and not include_audio:
                continue
            if t["type"] == "subtitles" and not include_subtitles:
                continue
            if t["type"] not in ("audio", "subtitles"):
                continue
            if und_only and not t["is_und"]:
                continue
            candidate_tracks.append(t)

        if not candidate_tracks:
            track_desc = ", ".join(
                f"{t.get('short_ref', t['type'])}[{t['language']}/{t['language_ietf'] or '-'}]"
                for t in tracks
                if t["type"] in ("audio", "subtitles")
            )
            self.db.append_task_log(
                task_id,
                f"跳过 [{file_path.name}]：无符合条件的轨道（实际音/字轨道：{track_desc or '无'}）",
                level="info",
            )
            return 0

        if info["is_hardlink"] and skip_hardlinks:
            self.db.append_task_log(
                task_id,
                f"检测到硬链接文件（nlink={info['nlink']}），已按保护策略跳过: {file_path.name}",
                level="warning",
            )
            self.db.add_task_file(
                task_id,
                {
                    **info,
                    "status": "skipped_hardlink",
                    "error_message": f"检测到硬链接 (nlink={info['nlink']})，为保护 PT 做种已自动跳过",
                },
            )
            return 0

        task_file_id = self.db.add_task_file(task_id, {**info, "status": "analyzed"})

        use_fixed_rules = bool(options.get("use_fixed_rules", True))
        use_ai = bool(options.get("use_ai", True))
        extract_text_subs = bool(options.get("extract_text_subtitles", True))
        ai_audio_inference = options.get("ai_audio_inference")
        if ai_audio_inference is None:
            ai_audio_inference = bool(settings.get("allow_ai_audio_inference", True))
        preserve_existing_name = bool(settings.get("preserve_existing_track_name", True))
        max_sub_lines = int(settings.get("subtitle_sample_lines", 24))

        pending_proposals: List[Dict[str, Any]] = []
        ai_targets: List[Dict[str, Any]] = []

        for t in candidate_tracks:
            base_prop: Dict[str, Any] = {
                "task_id": task_id,
                "task_file_id": task_file_id,
                "file_path": str(file_path),
                "track_id": t["id"],
                "track_number": t["number"],
                "track_uid": t.get("uid"),
                "track_type": t["type"],
                "track_short_ref": t.get("short_ref", ""),
                "codec": t["codec"],
                "orig_language": t["language"],
                "orig_language_ietf": t["language_ietf"],
                "orig_name": t["name"],
                "orig_default": t["default_track"],
                "orig_forced": t["forced_track"],
                "sample_text": "",
                "source": "unmatched",
                "rule_name": "",
                "confidence": "low",
                "reason": "",
                "proposed_language": "",
                "proposed_language_ietf": "",
                "proposed_name": None,
                "proposed_default": None,
                "proposed_forced": None,
                "approved": False,
            }

            # 1) 优先匹配固定规则（零 Token、确定性最高）
            rule_hit = (
                match_fixed_rules(fixed_rules, t, str(file_path))
                if use_fixed_rules and fixed_rules
                else None
            )
            if rule_hit:
                has_orig_name = bool((t.get("name") or "").strip())
                final_name = (
                    None
                    if (preserve_existing_name and has_orig_name)
                    else rule_hit["proposed_name"]
                )
                base_prop.update(
                    {
                        "source": "fixed_rule",
                        "rule_name": rule_hit["rule_name"],
                        "confidence": rule_hit["confidence"],
                        "reason": rule_hit["reason"],
                        "proposed_language": rule_hit["proposed_language"],
                        "proposed_language_ietf": rule_hit["proposed_language_ietf"],
                        "proposed_name": final_name,
                        "proposed_default": rule_hit["proposed_default"],
                        "proposed_forced": rule_hit["proposed_forced"],
                        "approved": bool(rule_hit["auto_approve"]) and not info["is_hardlink"],
                    }
                )
                pending_proposals.append(base_prop)
                continue

            # 1.5) 内置 BCP 47 / ISO 639-3 宏语言自动补全（如原轨道已是 und / khk-Cyrl -> mon / mn）
            ietf_fallback = (
                resolve_from_existing_ietf(t.get("language_ietf", ""))
                if use_fixed_rules
                else None
            )
            if ietf_fallback:
                iso3, norm_ietf, disp_name = ietf_fallback
                has_orig_name = bool((t.get("name") or "").strip())
                base_prop.update(
                    {
                        "source": "fixed_rule",
                        "rule_name": "内置 IETF 宏语言补全",
                        "confidence": "high",
                        "reason": f"原轨道已带 IETF 标签「{t.get('language_ietf')}」，自动映射为 Emby 兼容代码 {iso3}/{norm_ietf}",
                        "proposed_language": iso3,
                        "proposed_language_ietf": norm_ietf,
                        "proposed_name": None if (preserve_existing_name and has_orig_name) else (disp_name or None),
                        "approved": not info["is_hardlink"],
                    }
                )
                pending_proposals.append(base_prop)
                continue

            # 2) 未命中固定规则：若是文本字幕，按配置抽取对话样本（绝对不抽音频）
            if t["type"] == "subtitles" and t.get("is_text_subtitle") and extract_text_subs:
                try:
                    sample = await asyncio.to_thread(
                        extract_subtitle_sample,
                        file_path,
                        t["id"],
                        t["codec"],
                        max_sub_lines,
                    )
                    base_prop["sample_text"] = sample
                except Exception as exc:
                    self.db.append_task_log(
                        task_id,
                        f"字幕轨 #{t['number']} 抽样失败 [{file_path.name}]: {exc}",
                        level="warning",
                    )

            # 3) 判断是否交给 AI 推理
            should_use_ai_for_track = use_ai and (
                t["type"] == "subtitles" or (t["type"] == "audio" and bool(ai_audio_inference))
            )
            if should_use_ai_for_track:
                ai_targets.append(base_prop)
            else:
                if t["type"] == "audio":
                    base_prop["reason"] = "未命中固定规则（已禁用音轨 AI 推测），请人工确认语言"
                else:
                    base_prop["reason"] = "未命中固定规则且未启用 AI 推理，请人工确认语言"
            pending_proposals.append(base_prop)

        # 4) 同一文件内待 AI 推理的轨道合并为一次 API 请求，兼顾上下文与成本
        if ai_targets:
            try:
                decisions = await infer_tracks_with_openai(
                    settings=settings,
                    file_path=str(file_path),
                    file_name=file_path.name,
                    nfo_summary=info.get("nfo_summary", ""),
                    all_tracks=tracks,
                    target_tracks=ai_targets,
                    profile_prompt=profile_prompt,
                    task_hint=str(options.get("task_hint") or ""),
                )
                for prop in ai_targets:
                    dec = decisions.get(prop["track_id"])
                    if not dec:
                        prop["reason"] = "AI 响应未返回该轨道决策，请人工确认"
                        continue
                    has_sub_sample = bool(prop["sample_text"])
                    has_orig_name = bool((prop.get("orig_name") or "").strip())
                    prop["source"] = "ai_subtitle" if has_sub_sample else "ai_metadata"
                    prop["proposed_language"] = dec["language"]
                    prop["proposed_language_ietf"] = dec["language_ietf"]
                    prop["proposed_name"] = (
                        None
                        if (preserve_existing_name and has_orig_name)
                        else (dec["track_name"] or None)
                    )
                    prop["confidence"] = dec["confidence"]
                    prop["reason"] = dec["reason"]
                    # 安全保护：音轨未听音仅元数据推测时，绝不默认自动勾选；文本字幕高置信度默认勾选
                    if prop["track_type"] == "subtitles" and has_sub_sample and dec["confidence"] == "high" and not info["is_hardlink"]:
                        prop["approved"] = True
                    else:
                        prop["approved"] = False
            except Exception as exc:
                self.db.append_task_log(
                    task_id,
                    f"AI 推理失败 [{file_path.name}]: {exc}",
                    level="error",
                )
                for prop in ai_targets:
                    prop["reason"] = f"AI 推理失败（{exc}），请人工选择"

        for prop in pending_proposals:
            self.db.add_proposal(prop)

        self.db.append_task_log(
            task_id,
            f"已分析 [{file_path.name}]：发现 {len(pending_proposals)} 条待处理轨道。",
        )
        return len(pending_proposals)

    def build_dry_run_plan(
        self, task_id: str, proposal_ids: Optional[List[int]] = None
    ) -> List[Dict[str, Any]]:
        """Generate exact mkvpropedit command preview grouped by MKV file."""
        detail = self.db.get_task_detail(task_id)
        if not detail:
            raise KeyError("任务不存在")

        id_filter = set(proposal_ids) if proposal_ids is not None else None
        plan: List[Dict[str, Any]] = []

        for f in detail["files"]:
            selected = []
            for p in f["proposals"]:
                if p["apply_status"] == "applied":
                    continue
                if id_filter is not None:
                    if p["id"] not in id_filter:
                        continue
                elif not p["approved"]:
                    continue
                if not (p["proposed_language"] or "").strip():
                    continue
                selected.append(p)

            if not selected:
                continue

            edits = [
                {
                    "proposal_id": p["id"],
                    "track_number": p["track_number"],
                    "track_uid": p["track_uid"],
                    "track_type": p["track_type"],
                    "language": p["proposed_language"],
                    "language_ietf": p["proposed_language_ietf"],
                    "name": p["proposed_name"],
                    "default_track": p["proposed_default"],
                    "forced_track": p["proposed_forced"],
                }
                for p in selected
            ]
            cmd = build_mkvpropedit_command(f["file_path"], edits)
            plan.append(
                {
                    "task_file_id": f["id"],
                    "file_path": f["file_path"],
                    "file_name": f["file_name"],
                    "is_hardlink": f["is_hardlink"],
                    "nlink": f["nlink"],
                    "proposal_ids": [p["id"] for p in selected],
                    "proposals": selected,
                    "edits": edits,
                    "command": cmd,
                    "command_shell": shlex.join(cmd),
                }
            )
        return plan

    async def apply_task_proposals(
        self,
        task_id: str,
        proposal_ids: Optional[List[int]] = None,
        break_hardlinks: bool = False,
    ) -> Dict[str, Any]:
        """Execute mkvpropedit on approved proposals and store rollback snapshots in SQLite."""
        plan = self.build_dry_run_plan(task_id, proposal_ids=proposal_ids)
        batch_id = uuid.uuid4().hex[:10]
        results: List[Dict[str, Any]] = []
        applied_proposals = 0
        failed_files = 0
        skipped_hardlinks = 0

        for item in plan:
            file_path = Path(item["file_path"])
            if not config.is_path_allowed(file_path):
                msg = "路径超出允许范围，拒绝写入"
                failed_files += 1
                for pid in item["proposal_ids"]:
                    self.db.update_proposal(pid, {"apply_status": "failed", "apply_message": msg})
                results.append({"file_path": item["file_path"], "status": "failed", "message": msg})
                continue

            if not file_path.is_file():
                msg = "文件不存在或已被移动"
                failed_files += 1
                for pid in item["proposal_ids"]:
                    self.db.update_proposal(pid, {"apply_status": "failed", "apply_message": msg})
                results.append({"file_path": item["file_path"], "status": "failed", "message": msg})
                continue

            # 执行前再次实时检查硬链接，防止扫描后状态变化
            st = file_path.stat()
            broke_hl = False
            if st.st_nlink > 1:
                if not break_hardlinks:
                    msg = f"检测到硬链接 (nlink={st.st_nlink})，未勾选「打破硬链接」已拒绝原地修改"
                    skipped_hardlinks += 1
                    for pid in item["proposal_ids"]:
                        self.db.update_proposal(pid, {"apply_status": "skipped", "apply_message": msg})
                    results.append({"file_path": item["file_path"], "status": "skipped", "message": msg})
                    continue
                try:
                    await asyncio.to_thread(break_hardlink_safely, file_path)
                    broke_hl = True
                except Exception as exc:
                    msg = f"打破硬链接复制失败: {exc}"
                    failed_files += 1
                    for pid in item["proposal_ids"]:
                        self.db.update_proposal(pid, {"apply_status": "failed", "apply_message": msg})
                    results.append({"file_path": item["file_path"], "status": "failed", "message": msg})
                    continue

            # 记录精确变更前快照（用于一键回滚）
            before_snapshot = [
                {
                    "track_number": p["track_number"],
                    "track_uid": p["track_uid"],
                    "track_type": p["track_type"],
                    "language": p["orig_language"],
                    "language_ietf": p["orig_language_ietf"],
                    "name": p["orig_name"],
                    "default_track": p["orig_default"],
                    "forced_track": p["orig_forced"],
                }
                for p in item["proposals"]
            ]

            ok, output = await asyncio.to_thread(execute_mkvpropedit, item["command"])
            status = "applied" if ok else "failed"
            self.db.add_history_record(
                {
                    "batch_id": batch_id,
                    "task_id": task_id,
                    "file_path": item["file_path"],
                    "file_name": item["file_name"],
                    "command": item["command"],
                    "before_snapshot": before_snapshot,
                    "after_changes": item["edits"],
                    "broke_hardlink": broke_hl,
                    "status": status,
                    "error_message": "" if ok else output,
                }
            )

            for pid in item["proposal_ids"]:
                self.db.update_proposal(
                    pid,
                    {
                        "apply_status": status,
                        "apply_message": output if not ok else ("已打破硬链接并修改成功" if broke_hl else "修改成功"),
                    },
                )

            if ok:
                applied_proposals += len(item["proposal_ids"])
                self.db.append_task_log(
                    task_id,
                    f"已成功写入 {len(item['proposal_ids'])} 条轨道标签: {item['file_name']}",
                )
            else:
                failed_files += 1
                self.db.append_task_log(
                    task_id,
                    f"写入失败 [{item['file_name']}]: {output}",
                    level="error",
                )

            results.append(
                {
                    "file_path": item["file_path"],
                    "file_name": item["file_name"],
                    "status": status,
                    "broke_hardlink": broke_hl,
                    "message": output,
                }
            )

        summary = self.db.get_task_summary(task_id)
        if summary:
            self.db.update_task(task_id, applied_count=summary["applied_count"] + applied_proposals)

        return {
            "batch_id": batch_id,
            "total_files": len(plan),
            "applied_proposals": applied_proposals,
            "failed_files": failed_files,
            "skipped_hardlinks": skipped_hardlinks,
            "results": results,
        }

    async def rollback_history_record(self, record_id: int) -> Dict[str, Any]:
        """Restore original track metadata from a saved history snapshot."""
        rec = self.db.get_history_record(record_id)
        if not rec:
            raise KeyError("历史记录不存在")
        if rec["status"] == "rolled_back":
            return {"ok": True, "message": "该记录此前已回滚"}

        file_path = Path(rec["file_path"])
        if not config.is_path_allowed(file_path):
            raise PermissionError("目标路径不在允许的媒体目录内")
        if not file_path.is_file():
            raise FileNotFoundError(f"目标文件不存在: {rec['file_path']}")

        restore_edits: List[Dict[str, Any]] = []
        for snap in rec["before_snapshot"]:
            edit: Dict[str, Any] = {
                "track_number": snap["track_number"],
                "track_uid": snap.get("track_uid"),
                "language": snap.get("language") or "und",
                "language_ietf": snap.get("language_ietf") or "",
                "delete_language_ietf": not bool(snap.get("language_ietf")),
                "name": snap.get("name", ""),
                "delete_empty_name": not bool(snap.get("name")),
                "default_track": snap.get("default_track"),
                "forced_track": snap.get("forced_track"),
            }
            restore_edits.append(edit)

        cmd = build_mkvpropedit_command(str(file_path), restore_edits)
        ok, output = await asyncio.to_thread(execute_mkvpropedit, cmd)
        if ok:
            self.db.mark_history_rolled_back(record_id, status="rolled_back", error="")
            return {"ok": True, "command": cmd, "message": output or "已成功回滚至修改前状态"}

        self.db.mark_history_rolled_back(record_id, status="rollback_failed", error=output)
        return {"ok": False, "command": cmd, "message": output}
