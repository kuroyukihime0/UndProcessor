from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.presets import normalize_language_pair

SELECTOR_RE = re.compile(r"^(\*|[ast]\*|[ast][1-9]\d*)$", re.IGNORECASE)


def is_valid_selector(selector: str) -> bool:
    return bool(SELECTOR_RE.match((selector or "").strip()))


def normalize_selector(selector: str) -> str:
    return (selector or "*").strip().lower()


def _match_value(text: str, pattern: str, mode: str, case_sensitive: bool) -> bool:
    if not pattern:
        return False
    flags = 0 if case_sensitive else re.IGNORECASE

    if mode == "contains":
        if case_sensitive:
            return pattern in text
        return pattern.lower() in text.lower()
    if mode == "equals":
        if case_sensitive:
            return text.strip() == pattern.strip()
        return text.strip().lower() == pattern.strip().lower()
    if mode == "regex":
        try:
            return re.search(pattern, text, flags=flags) is not None
        except re.error:
            return False
    return False


def _action_matches_track(selector: str, track: Dict[str, Any]) -> bool:
    sel = normalize_selector(selector)
    track_type = track.get("type", "")
    type_index = int(track.get("type_index") or 0)
    track_number = int(track.get("number") or 0)
    short_ref = (track.get("short_ref") or "").strip().lower()

    if not short_ref and type_index > 0:
        if track_type == "audio":
            short_ref = f"a{type_index}"
        elif track_type == "subtitles":
            short_ref = f"s{type_index}"
        elif track_type == "video":
            short_ref = f"v{type_index}"

    if sel == "*":
        return True
    if sel == "a*":
        return track_type == "audio"
    if sel == "s*":
        return track_type == "subtitles"
    if sel == "t*":
        return True

    if sel.startswith("a") and sel[1:].isdigit():
        return track_type == "audio" and (short_ref == sel or type_index == int(sel[1:]))
    if sel.startswith("s") and sel[1:].isdigit():
        return track_type == "subtitles" and (short_ref == sel or type_index == int(sel[1:]))
    if sel.startswith("t") and sel[1:].isdigit():
        return track_number == int(sel[1:])

    return False


def _extract_rule_actions(rule: Dict[str, Any]) -> List[Dict[str, Any]]:
    actions = rule.get("actions")
    if isinstance(actions, list) and len(actions) > 0:
        return actions

    target_lang = str(rule.get("target_language") or "").strip()
    target_ietf = str(rule.get("target_language_ietf") or "").strip()
    if not target_lang and not target_ietf:
        return []

    r_type = rule.get("track_type", "all")
    default_sel = "a*" if r_type == "audio" else "s*" if r_type == "subtitles" else "*"
    return [
        {
            "selector": default_sel,
            "language": target_lang,
            "language_ietf": target_ietf,
            "name": rule.get("target_name"),
            "set_default": rule.get("set_default"),
            "set_forced": rule.get("set_forced"),
        }
    ]


def ensure_track_short_refs(tracks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Ensure every track dict carries 1-based `type_index` and `short_ref` (a1, a2, s1, s2...)."""
    counters: Dict[str, int] = {}
    prefix_map = {"video": "v", "audio": "a", "subtitles": "s"}
    for t in tracks:
        ttype = t.get("type", "unknown")
        counters[ttype] = counters.get(ttype, 0) + 1
        if not t.get("type_index"):
            t["type_index"] = counters[ttype]
        if not t.get("short_ref"):
            t["short_ref"] = f"{prefix_map.get(ttype, 't')}{t['type_index']}"
    return tracks


def match_fixed_rules(
    rules: List[Dict[str, Any]],
    track: Dict[str, Any],
    file_path: str,
) -> Optional[Dict[str, Any]]:
    """
    Evaluate enabled fixed rules in priority order for a single track.

    Supports both:
    - File-level multi-track mappings (e.g., file_name contains 'XX' -> a1=zh, s1=zh-Hans, s2=zh-Hant)
    - Single-track metadata matching (e.g., track_name matches regex -> *)
    - Composing multiple filename rules (e.g., rule 1 maps a1/a2, rule 2 maps s1/s2)
    """
    track_type = track.get("type", "")
    track_name = str(track.get("name") or "")
    language_ietf = str(track.get("language_ietf") or "")
    codec = str(track.get("codec") or "")
    file_name = Path(file_path).name if file_path else ""

    sorted_rules = sorted(
        (r for r in rules if r.get("enabled", True)),
        key=lambda r: (int(r.get("priority", 100)), int(r.get("id", 0))),
    )

    for rule in sorted_rules:
        actions = _extract_rule_actions(rule)
        if not actions:
            continue

        # 仅当规则没有显式指定具体轨道选择器（如 a1/s1/s2）时，按规则级 track_type 过滤
        has_explicit_selector = any(
            normalize_selector(a.get("selector", "*")) != "*" for a in actions
        )
        r_type = rule.get("track_type", "all")
        if not has_explicit_selector and r_type != "all" and r_type != track_type:
            continue

        field = rule.get("match_field", "file_name")
        if field == "track_name":
            candidates = [track_name]
        elif field == "language_ietf":
            candidates = [language_ietf]
        elif field == "file_path":
            candidates = [file_path]
        elif field == "file_name":
            candidates = [file_name]
        elif field == "codec":
            candidates = [codec]
        elif field == "any":
            candidates = [file_name, file_path, track_name, language_ietf, codec]
        else:
            candidates = [file_name]

        mode = rule.get("match_mode", "contains")
        pattern = str(rule.get("pattern") or "")
        case_sensitive = bool(rule.get("case_sensitive", False))

        if not any(_match_value(val, pattern, mode, case_sensitive) for val in candidates if val):
            continue

        # 条件已命中，查找该规则中对应当前轨道的动作（a1 / s1 / s2 / a* / s* / tN / *）
        for act in actions:
            sel = normalize_selector(act.get("selector", "*"))
            if not _action_matches_track(sel, track):
                continue

            iso_lang, ietf_lang = normalize_language_pair(
                str(act.get("language") or ""),
                str(act.get("language_ietf") or ""),
            )
            if not iso_lang:
                continue

            return {
                "rule_id": rule.get("id"),
                "rule_name": rule.get("name", "固定规则"),
                "matched_selector": sel,
                "proposed_language": iso_lang,
                "proposed_language_ietf": ietf_lang,
                "proposed_name": act.get("name"),
                "proposed_default": act.get("set_default"),
                "proposed_forced": act.get("set_forced"),
                "auto_approve": bool(rule.get("auto_approve", True)),
                "confidence": "high",
                "reason": (
                    f"命中固定规则「{rule.get('name')}」"
                    f"(条件={field}:{mode}, 轨道映射={sel})"
                ),
            }

    return None
