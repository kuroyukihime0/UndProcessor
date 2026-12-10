from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

import httpx

SYSTEM_BASE_PROMPT = """你是一位精通 MKVToolNix、ISO 639-2、BCP 47 (IETF) 以及 Emby 媒体库整理的影音元数据专家。
你的任务是根据提供的 MKV 文件路径、同目录 NFO 信息、所有轨道上下文、文本字幕抽样内容，以及用户提供的补充规则，准确判断未标记语言（und）的音轨或字幕轨的真实语言与推荐轨道名称。

严格输出要求：
1. 必须仅输出一个合法的 JSON 对象，不要包含任何 Markdown 代码块包裹或多余解释文字。
2. JSON 结构必须严格符合：
{
  "decisions": [
    {
      "track_id": 2,
      "language": "chi",
      "language_ietf": "zh-Hans",
      "track_name": "简体中文",
      "confidence": "high",
      "reason": "简明中文判断依据"
    }
  ]
}
3. 字段约束：
   - track_id: 整数，必须严格对应输入待判定列表中的 track_id。
   - language: 标准 3 字母 ISO 639-2 代码（如 chi, yue, jpn, eng, kor, fre, ger, spa, rus, und）。
   - language_ietf: 标准 BCP 47 标签（如 zh-Hans, zh-Hant, zh-CN, zh-TW, yue, ja, en, ko）。
   - track_name: 简洁清爽的轨道显示名（适配 Emby），如果无法判断可留空字符串 ""。
   - confidence: 只能是 "high" | "medium" | "low" 之一。
   - reason: 1-2 句简体中文说明依据。
4. 特别注意：本系统不抽取音频流。对音轨做判断时只能依据文件名、目录名、NFO 信息、轨道原名与上下文推测；若存在明显歧义（例如多条无名音轨无法确认国/粤顺序），必须给出 "low" 置信度并在 reason 中明确提醒人工复核。"""


def _normalize_base_url(base_url: str) -> str:
    url = (base_url or "").strip().rstrip("/")
    if not url:
        return "https://api.openai.com/v1"
    if url.endswith("/chat/completions"):
        return url[: -len("/chat/completions")]
    return url


def _extract_json_object(content: str) -> Dict[str, Any]:
    text = (content or "").strip()
    if not text:
        raise ValueError("AI 返回了空内容")

    # 剥离可能存在的 ```json ... ``` 包裹
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()

    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    # 兜底：截取首尾大括号之间的内容
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, dict):
            return parsed

    raise ValueError(f"无法从 AI 响应解析有效 JSON: {text[:300]}")


def build_user_prompt(
    file_path: str,
    file_name: str,
    nfo_summary: str,
    all_tracks: List[Dict[str, Any]],
    target_tracks: List[Dict[str, Any]],
    global_prompt: str = "",
    profile_prompt: str = "",
    task_hint: str = "",
) -> str:
    sections: List[str] = []

    if global_prompt.strip():
        sections.append(f"【用户全局补充规则】\n{global_prompt.strip()}")
    if profile_prompt.strip():
        sections.append(f"【当前媒体库场景规则】\n{profile_prompt.strip()}")
    if task_hint.strip():
        sections.append(f"【本次任务临时提示】\n{task_hint.strip()}")

    context_lines = [
        f"- 文件名: {file_name}",
        f"- 完整路径: {file_path}",
    ]
    if nfo_summary.strip():
        context_lines.append(f"- 同目录 NFO 摘要: {nfo_summary.strip()}")

    track_overview = []
    for t in all_tracks:
        track_overview.append(
            {
                "track_id": t["id"],
                "number": t["number"],
                "type": t["type"],
                "codec": t["codec"],
                "language": t["language"],
                "language_ietf": t["language_ietf"],
                "name": t["name"],
                "default": t["default_track"],
                "forced": t["forced_track"],
                "extra": t.get("extra", {}),
            }
        )

    target_payload = []
    for item in target_tracks:
        entry: Dict[str, Any] = {
            "track_id": item["track_id"],
            "number": item["track_number"],
            "type": item["track_type"],
            "codec": item["codec"],
            "orig_language": item["orig_language"],
            "orig_language_ietf": item["orig_language_ietf"],
            "orig_name": item["orig_name"],
        }
        if item.get("sample_text"):
            entry["subtitle_dialogue_sample"] = item["sample_text"]
        else:
            entry["note"] = (
                "未抽取音频（仅凭元数据与规则推测）"
                if item["track_type"] == "audio"
                else "图形字幕或无文本样本（仅凭元数据与规则推测）"
            )
        target_payload.append(entry)

    sections.append("【媒体文件上下文】\n" + "\n".join(context_lines))
    sections.append(
        "【该 MKV 全部轨道概览（供上下文参考）】\n"
        + json.dumps(track_overview, ensure_ascii=False, indent=2)
    )
    sections.append(
        "【需要你判定的目标轨道列表】\n"
        + json.dumps(target_payload, ensure_ascii=False, indent=2)
    )
    sections.append("请仅针对【需要你判定的目标轨道列表】返回 decisions JSON 对象。")

    return "\n\n".join(sections)


async def infer_tracks_with_openai(
    settings: Dict[str, Any],
    file_path: str,
    file_name: str,
    nfo_summary: str,
    all_tracks: List[Dict[str, Any]],
    target_tracks: List[Dict[str, Any]],
    profile_prompt: str = "",
    task_hint: str = "",
) -> Dict[int, Dict[str, Any]]:
    """Call OpenAI-compatible /chat/completions API and return map of track_id -> decision."""
    api_key = (settings.get("openai_api_key") or "").strip()
    base_url = _normalize_base_url(settings.get("openai_base_url", ""))
    model = (settings.get("openai_model") or "gpt-4o-mini").strip()
    temperature = float(settings.get("openai_temperature", 0.1))
    timeout = float(settings.get("openai_timeout", 60))

    if not api_key and "localhost" not in base_url and "127.0.0.1" not in base_url:
        raise RuntimeError("尚未配置 OpenAI API Key，请在「系统设置」中填写")

    user_prompt = build_user_prompt(
        file_path=file_path,
        file_name=file_name,
        nfo_summary=nfo_summary,
        all_tracks=all_tracks,
        target_tracks=target_tracks,
        global_prompt=str(settings.get("global_prompt") or ""),
        profile_prompt=profile_prompt,
        task_hint=task_hint,
    )

    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    payload: Dict[str, Any] = {
        "model": model,
        "temperature": temperature,
        "messages": [
            {"role": "system", "content": SYSTEM_BASE_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    }

    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(f"{base_url}/chat/completions", headers=headers, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"AI 接口请求失败 ({resp.status_code}): {resp.text[:300]}")
        body = resp.json()

    choices = body.get("choices") or []
    if not choices:
        raise RuntimeError("AI 接口未返回 choices 字段")
    content = (choices[0].get("message") or {}).get("content", "")
    parsed = _extract_json_object(content)

    decisions_map: Dict[int, Dict[str, Any]] = {}
    raw_list = parsed.get("decisions")
    if not isinstance(raw_list, list):
        raise ValueError("AI 响应 JSON 缺少 decisions 数组")

    for item in raw_list:
        if not isinstance(item, dict) or "track_id" not in item:
            continue
        try:
            tid = int(item["track_id"])
        except (TypeError, ValueError):
            continue
        conf = str(item.get("confidence", "low")).strip().lower()
        if conf not in ("high", "medium", "low"):
            conf = "low"
        decisions_map[tid] = {
            "language": str(item.get("language") or "").strip().lower(),
            "language_ietf": str(item.get("language_ietf") or "").strip(),
            "track_name": str(item.get("track_name") or "").strip(),
            "confidence": conf,
            "reason": str(item.get("reason") or "AI 推理判断").strip(),
        }

    return decisions_map


async def test_openai_connection(
    base_url: str,
    api_key: str,
    model: str,
    timeout: float = 20.0,
) -> Dict[str, Any]:
    """Verify OpenAI-compatible API connectivity with a tiny chat completion."""
    url = _normalize_base_url(base_url)
    headers = {"Content-Type": "application/json"}
    if api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    payload = {
        "model": model.strip(),
        "temperature": 0,
        "max_tokens": 16,
        "messages": [
            {"role": "user", "content": "Reply with OK only."},
        ],
    }

    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.post(f"{url}/chat/completions", headers=headers, json=payload)
        if resp.status_code >= 400:
            return {
                "ok": False,
                "status_code": resp.status_code,
                "message": f"请求失败 ({resp.status_code}): {resp.text[:300]}",
            }
        data = resp.json()
        reply = (((data.get("choices") or [{}])[0]).get("message") or {}).get("content", "")
        return {
            "ok": True,
            "status_code": resp.status_code,
            "message": f"连接成功，模型响应: {str(reply).strip()[:60]}",
        }


async def list_openai_models(base_url: str, api_key: str, timeout: float = 15.0) -> List[str]:
    """Fetch available model IDs from /models endpoint."""
    url = _normalize_base_url(base_url)
    headers = {}
    if api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"
    async with httpx.AsyncClient(timeout=timeout) as client:
        resp = await client.get(f"{url}/models", headers=headers)
        if resp.status_code >= 400:
            raise RuntimeError(f"拉取模型列表失败 ({resp.status_code}): {resp.text[:250]}")
        data = resp.json()
        models = [str(m.get("id")) for m in (data.get("data") or []) if m.get("id")]
        models.sort()
        return models
