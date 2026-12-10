from __future__ import annotations

import re
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from app.presets import normalize_language_pair
from app.schemas import (
    FixedRuleCreate,
    FixedRuleUpdate,
    PromptProfileCreate,
    PromptProfileUpdate,
    RuleTestRequest,
)
from app.services.rule_engine import is_valid_selector, match_fixed_rules, normalize_selector

router = APIRouter(prefix="/api/rules", tags=["rules"])


def _validate_regex_if_needed(match_mode: str, pattern: str) -> None:
    if match_mode == "regex":
        try:
            re.compile(pattern)
        except re.error as exc:
            raise HTTPException(status_code=400, detail=f"正则表达式无效: {exc}") from exc


def _normalize_rule_payload(data: Dict[str, Any], require_actions: bool = True) -> Dict[str, Any]:
    raw_actions = data.get("actions")
    normalized_actions = []

    if raw_actions:
        for idx, act in enumerate(raw_actions, start=1):
            sel = normalize_selector(act.get("selector", "*"))
            if not is_valid_selector(sel):
                raise HTTPException(
                    status_code=400,
                    detail=f"第 {idx} 条轨道映射选择器无效: {act.get('selector')}（支持 a1/a2/s1/s2/a*/s*/t1/*）",
                )
            iso_lang, ietf_lang = normalize_language_pair(
                str(act.get("language") or ""),
                str(act.get("language_ietf") or ""),
            )
            if not iso_lang:
                raise HTTPException(
                    status_code=400,
                    detail=f"第 {idx} 条轨道映射 ({sel}) 缺少目标语言",
                )
            name_val = act.get("name")
            if isinstance(name_val, str):
                name_val = name_val.strip() or None
            normalized_actions.append(
                {
                    "selector": sel,
                    "language": iso_lang,
                    "language_ietf": ietf_lang,
                    "name": name_val,
                    "set_default": act.get("set_default"),
                    "set_forced": act.get("set_forced"),
                }
            )
        data["actions"] = normalized_actions
        data["target_language"] = normalized_actions[0]["language"]
        data["target_language_ietf"] = normalized_actions[0]["language_ietf"]
        data["target_name"] = normalized_actions[0]["name"]
    elif data.get("target_language") or data.get("target_language_ietf"):
        iso_lang, ietf_lang = normalize_language_pair(
            str(data.get("target_language") or ""),
            str(data.get("target_language_ietf") or ""),
        )
        data["target_language"] = iso_lang
        data["target_language_ietf"] = ietf_lang
        r_type = data.get("track_type", "all")
        default_sel = "a*" if r_type == "audio" else "s*" if r_type == "subtitles" else "*"
        data["actions"] = [
            {
                "selector": default_sel,
                "language": iso_lang,
                "language_ietf": ietf_lang,
                "name": data.get("target_name"),
                "set_default": data.get("set_default"),
                "set_forced": data.get("set_forced"),
            }
        ]
    elif require_actions:
        raise HTTPException(status_code=400, detail="请至少配置一条轨道映射（例如 a1 / s1 / s2）")

    return data


# ---------------- Fixed Rules ----------------
@router.get("/fixed")
def list_fixed_rules(request: Request) -> Dict[str, Any]:
    db = request.app.state.db
    return {"items": db.list_fixed_rules()}


@router.post("/fixed")
def create_fixed_rule(request: Request, payload: FixedRuleCreate) -> Dict[str, Any]:
    _validate_regex_if_needed(payload.match_mode, payload.pattern)
    data = _normalize_rule_payload(payload.model_dump(), require_actions=True)
    db = request.app.state.db
    return db.create_fixed_rule(data)


@router.put("/fixed/{rule_id}")
def update_fixed_rule(
    request: Request, rule_id: int, payload: FixedRuleUpdate
) -> Dict[str, Any]:
    db = request.app.state.db
    existing = db.get_fixed_rule(rule_id)
    if not existing:
        raise HTTPException(status_code=404, detail="固定规则不存在")
    updates = payload.model_dump(exclude_unset=True)
    mode = updates.get("match_mode", existing["match_mode"])
    pat = updates.get("pattern", existing["pattern"])
    _validate_regex_if_needed(mode, pat)
    if "actions" in updates or "target_language" in updates or "target_language_ietf" in updates:
        updates = _normalize_rule_payload(updates, require_actions=False)
    return db.update_fixed_rule(rule_id, updates)


@router.delete("/fixed/{rule_id}")
def delete_fixed_rule(request: Request, rule_id: int) -> Dict[str, Any]:
    db = request.app.state.db
    if not db.delete_fixed_rule(rule_id):
        raise HTTPException(status_code=404, detail="固定规则不存在")
    return {"ok": True}


@router.post("/fixed/reset-defaults")
def reset_default_fixed_rules(request: Request) -> Dict[str, Any]:
    db = request.app.state.db
    return {"items": db.reset_default_fixed_rules()}


@router.post("/fixed/test")
def test_fixed_rules(request: Request, payload: RuleTestRequest) -> Dict[str, Any]:
    db = request.app.state.db
    rules = db.list_fixed_rules(enabled_only=True)

    # 若提供多轨模拟列表，一次性返回整片各轨道 (a1/a2/s1/s2...) 命中情况
    if payload.tracks:
        track_results = []
        for t in payload.tracks:
            hit = match_fixed_rules(
                rules,
                track={
                    "type": t.track_type,
                    "type_index": t.type_index,
                    "short_ref": t.selector.lower(),
                    "number": t.number,
                    "name": t.track_name,
                    "codec": t.codec,
                },
                file_path=payload.file_path,
            )
            track_results.append(
                {
                    "selector": t.selector.lower(),
                    "track_type": t.track_type,
                    "matched": hit is not None,
                    "result": hit,
                }
            )
        any_matched = any(r["matched"] for r in track_results)
        return {"matched": any_matched, "tracks": track_results}

    # 向后兼容单轨测试
    prefix = "a" if payload.track_type == "audio" else "s"
    hit = match_fixed_rules(
        rules,
        track={
            "type": payload.track_type,
            "type_index": payload.type_index,
            "short_ref": f"{prefix}{payload.type_index}",
            "number": payload.type_index + 1,
            "name": payload.track_name,
            "codec": payload.codec,
        },
        file_path=payload.file_path,
    )
    return {"matched": hit is not None, "result": hit}


# ---------------- Prompt Profiles ----------------
@router.get("/profiles")
def list_profiles(request: Request) -> Dict[str, Any]:
    db = request.app.state.db
    return {"items": db.list_prompt_profiles()}


@router.post("/profiles")
def create_profile(request: Request, payload: PromptProfileCreate) -> Dict[str, Any]:
    db = request.app.state.db
    try:
        return db.create_prompt_profile(payload.model_dump())
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"创建预设失败（名称可能重复）: {exc}") from exc


@router.put("/profiles/{profile_id}")
def update_profile(
    request: Request, profile_id: int, payload: PromptProfileUpdate
) -> Dict[str, Any]:
    db = request.app.state.db
    updated = db.update_prompt_profile(profile_id, payload.model_dump(exclude_unset=True))
    if not updated:
        raise HTTPException(status_code=404, detail="提示词预设不存在")
    return updated


@router.delete("/profiles/{profile_id}")
def delete_profile(request: Request, profile_id: int) -> Dict[str, Any]:
    db = request.app.state.db
    if not db.delete_prompt_profile(profile_id):
        raise HTTPException(status_code=404, detail="提示词预设不存在")
    return {"ok": True}
