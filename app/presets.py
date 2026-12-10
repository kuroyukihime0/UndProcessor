from __future__ import annotations

from typing import Any, Dict, List

# Emby 常用语言标签快捷预设（兼顾 ISO 639-2 language 与 BCP 47 language-ietf）
EMBY_LANGUAGE_PRESETS: List[Dict[str, str]] = [
    {
        "id": "zh-hans",
        "label": "简体中文 (字幕/通用)",
        "language": "chi",
        "language_ietf": "zh-Hans",
        "default_name": "简体中文",
        "category": "chinese",
    },
    {
        "id": "zh-hant",
        "label": "繁体中文 (字幕/通用)",
        "language": "chi",
        "language_ietf": "zh-Hant",
        "default_name": "繁体中文",
        "category": "chinese",
    },
    {
        "id": "zh-cn-mandarin",
        "label": "国语 / 普通话 (音轨)",
        "language": "chi",
        "language_ietf": "zh-CN",
        "default_name": "国语",
        "category": "chinese",
    },
    {
        "id": "zh-tw-mandarin",
        "label": "台湾国语 (音轨)",
        "language": "chi",
        "language_ietf": "zh-TW",
        "default_name": "台配国语",
        "category": "chinese",
    },
    {
        "id": "yue-cantonese",
        "label": "粤语 (音轨/字幕)",
        "language": "yue",
        "language_ietf": "yue",
        "default_name": "粤语",
        "category": "chinese",
    },
    {
        "id": "zh-hans-eng",
        "label": "简英双语 (字幕)",
        "language": "chi",
        "language_ietf": "zh-Hans",
        "default_name": "简英双语",
        "category": "bilingual",
    },
    {
        "id": "zh-hant-eng",
        "label": "繁英双语 (字幕)",
        "language": "chi",
        "language_ietf": "zh-Hant",
        "default_name": "繁英双语",
        "category": "bilingual",
    },
    {
        "id": "zh-hans-jpn",
        "label": "简日双语 (字幕)",
        "language": "chi",
        "language_ietf": "zh-Hans",
        "default_name": "简日双语",
        "category": "bilingual",
    },
    {
        "id": "zh-hant-jpn",
        "label": "繁日双语 (字幕)",
        "language": "chi",
        "language_ietf": "zh-Hant",
        "default_name": "繁日双语",
        "category": "bilingual",
    },
    {
        "id": "jpn",
        "label": "日语",
        "language": "jpn",
        "language_ietf": "ja",
        "default_name": "日语",
        "category": "foreign",
    },
    {
        "id": "eng",
        "label": "英语",
        "language": "eng",
        "language_ietf": "en",
        "default_name": "英语",
        "category": "foreign",
    },
    {
        "id": "kor",
        "label": "韩语",
        "language": "kor",
        "language_ietf": "ko",
        "default_name": "韩语",
        "category": "foreign",
    },
    {
        "id": "fra",
        "label": "法语",
        "language": "fre",
        "language_ietf": "fr",
        "default_name": "法语",
        "category": "foreign",
    },
    {
        "id": "deu",
        "label": "德语",
        "language": "ger",
        "language_ietf": "de",
        "default_name": "德语",
        "category": "foreign",
    },
    {
        "id": "spa",
        "label": "西班牙语",
        "language": "spa",
        "language_ietf": "es",
        "default_name": "西班牙语",
        "category": "foreign",
    },
    {
        "id": "rus",
        "label": "俄语",
        "language": "rus",
        "language_ietf": "ru",
        "default_name": "俄语",
        "category": "foreign",
    },
    {
        "id": "ita",
        "label": "意大利语",
        "language": "ita",
        "language_ietf": "it",
        "default_name": "意大利语",
        "category": "foreign",
    },
    {
        "id": "tha",
        "label": "泰语",
        "language": "tha",
        "language_ietf": "th",
        "default_name": "泰语",
        "category": "foreign",
    },
    {
        "id": "mon",
        "label": "蒙古语 (含 khk-Cyrl)",
        "language": "mon",
        "language_ietf": "mn",
        "default_name": "蒙古语",
        "category": "foreign",
    },
    {
        "id": "ara",
        "label": "阿拉伯语",
        "language": "ara",
        "language_ietf": "ar",
        "default_name": "阿拉伯语",
        "category": "foreign",
    },
    {
        "id": "may",
        "label": "马来语",
        "language": "may",
        "language_ietf": "ms",
        "default_name": "马来语",
        "category": "foreign",
    },
    {
        "id": "fil",
        "label": "菲律宾语",
        "language": "fil",
        "language_ietf": "fil",
        "default_name": "菲律宾语",
        "category": "foreign",
    },
]

# 常见简写 / BCP 47 到 (ISO 639-2, BCP 47) 的自动规范化映射
# 避免 mkvpropedit --set language=zh-hans（非法 3 字母码）导致写入报错
LANGUAGE_NORMALIZATION_MAP: Dict[str, tuple[str, str]] = {
    "zh": ("chi", "zh"),
    "zho": ("chi", "zh"),
    "chi": ("chi", "zh"),
    "zh-hans": ("chi", "zh-Hans"),
    "zh-cn": ("chi", "zh-CN"),
    "zh-sg": ("chi", "zh-SG"),
    "chs": ("chi", "zh-Hans"),
    "sc": ("chi", "zh-Hans"),
    "zh-hant": ("chi", "zh-Hant"),
    "zh-tw": ("chi", "zh-TW"),
    "zh-hk": ("chi", "zh-HK"),
    "cht": ("chi", "zh-Hant"),
    "tc": ("chi", "zh-Hant"),
    "cmn": ("chi", "zh-CN"),
    "yue": ("yue", "yue"),
    "zh-yue": ("yue", "yue"),
    "ja": ("jpn", "ja"),
    "jp": ("jpn", "ja"),
    "jpn": ("jpn", "ja"),
    "en": ("eng", "en"),
    "eng": ("eng", "en"),
    "en-us": ("eng", "en-US"),
    "en-gb": ("eng", "en-GB"),
    "ko": ("kor", "ko"),
    "kor": ("kor", "ko"),
    "fr": ("fre", "fr"),
    "fra": ("fre", "fr"),
    "fre": ("fre", "fr"),
    "de": ("ger", "de"),
    "deu": ("ger", "de"),
    "ger": ("ger", "de"),
    "es": ("spa", "es"),
    "spa": ("spa", "es"),
    "ru": ("rus", "ru"),
    "rus": ("rus", "ru"),
    "it": ("ita", "it"),
    "ita": ("ita", "it"),
    "th": ("tha", "th"),
    "tha": ("tha", "th"),
    "mn": ("mon", "mn"),
    "mon": ("mon", "mn"),
    "khk": ("mon", "mn"),
    "khk-cyrl": ("mon", "mn"),
    "mvf": ("mon", "mn"),
    "ar": ("ara", "ar"),
    "ara": ("ara", "ar"),
    "arb": ("ara", "ar"),
    "arz": ("ara", "ar"),
    "ms": ("may", "ms"),
    "may": ("may", "ms"),
    "msa": ("may", "ms"),
    "zsm": ("may", "ms"),
    "fa": ("per", "fa"),
    "per": ("per", "fa"),
    "fas": ("per", "fa"),
    "pes": ("per", "fa"),
    "prs": ("per", "fa"),
    "sw": ("swa", "sw"),
    "swa": ("swa", "sw"),
    "swh": ("swa", "sw"),
    "lv": ("lav", "lv"),
    "lav": ("lav", "lv"),
    "lvs": ("lav", "lv"),
    "et": ("est", "et"),
    "est": ("est", "et"),
    "ekk": ("est", "et"),
    "fil": ("fil", "fil"),
    "tl": ("tgl", "tl"),
    "tgl": ("tgl", "tl"),
    "nb": ("nob", "nb"),
    "nob": ("nob", "nb"),
    "nn": ("nno", "nn"),
    "nno": ("nno", "nn"),
    "und": ("und", ""),
}


# 流媒体 WEB-DL 常见「旧 language=und 但已有准确 language_ietf」自动补全为 Emby 兼容双代码
IETF_FALLBACK_DISPLAY_NAMES: Dict[str, str] = {
    "mon": "蒙古语",
    "chi": "中文",
    "yue": "粤语",
    "ara": "阿拉伯语",
    "may": "马来语",
    "per": "波斯语",
    "swa": "斯瓦希里语",
    "lav": "拉脱维亚语",
    "est": "爱沙尼亚语",
    "fil": "菲律宾语",
    "tgl": "他加禄语",
    "jpn": "日语",
    "eng": "英语",
    "kor": "韩语",
    "fre": "法语",
    "ger": "德语",
    "spa": "西班牙语",
    "rus": "俄语",
    "ita": "意大利语",
    "tha": "泰语",
    "nob": "挪威语",
    "nno": "挪威语",
}


def resolve_from_existing_ietf(orig_ietf: str) -> tuple[str, str, str] | None:
    """
    When a track has `language=und` but already carries a valid BCP 47 `language_ietf`
    (e.g. `khk-Cyrl`, `cmn-Hans`, `zsm`, `arb`), map it to Emby-compatible
    (iso639_2, bcp47, display_name).
    """
    raw = (orig_ietf or "").strip()
    if not raw:
        return None
    low = raw.lower().replace("_", "-")
    if low in ("und", "unknown", "none"):
        return None

    # 精确命中（如 khk-cyrl, zh-hans, zh-hant）
    if low in LANGUAGE_NORMALIZATION_MAP:
        iso3, ietf = LANGUAGE_NORMALIZATION_MAP[low]
        if iso3 != "und":
            return iso3, ietf, IETF_FALLBACK_DISPLAY_NAMES.get(iso3, "")

    # 按主语言子标签命中（如 khk-Latn -> khk -> mon/mn, cmn-Hans-CN -> cmn -> chi/zh-Hans）
    parts = low.split("-")
    base = parts[0]
    if base == "cmn":
        if "hant" in parts or "tw" in parts or "hk" in parts:
            return "chi", "zh-Hant", "繁体中文"
        if "hans" in parts or "cn" in parts or "sg" in parts:
            return "chi", "zh-Hans", "简体中文"
        return "chi", "zh-CN", "国语"
    if base in LANGUAGE_NORMALIZATION_MAP:
        iso3, ietf = LANGUAGE_NORMALIZATION_MAP[base]
        if iso3 != "und":
            return iso3, ietf, IETF_FALLBACK_DISPLAY_NAMES.get(iso3, "")

    return None


def normalize_language_pair(language: str, language_ietf: str = "") -> tuple[str, str]:
    """
    Normalize user-provided language inputs (e.g. 'zh', 'zh-hans', 'zh-hant')
    into mkvpropedit-safe (ISO 639-2 3-letter `language`, BCP 47 `language_ietf`).
    """
    raw_lang = (language or "").strip()
    raw_ietf = (language_ietf or "").strip()

    key_lang = raw_lang.lower().replace("_", "-")
    key_ietf = raw_ietf.lower().replace("_", "-")

    # 若主语言栏填的是 zh / zh-hans / zh-hant / ja / en 等非 3 字母码，自动拆分
    if key_lang in LANGUAGE_NORMALIZATION_MAP:
        iso3, default_ietf = LANGUAGE_NORMALIZATION_MAP[key_lang]
        final_ietf = raw_ietf or default_ietf
        if key_ietf in LANGUAGE_NORMALIZATION_MAP:
            _, norm_ietf = LANGUAGE_NORMALIZATION_MAP[key_ietf]
            final_ietf = norm_ietf or final_ietf
        return iso3, final_ietf

    # 若主语言为空但填了 IETF
    if not raw_lang and key_ietf in LANGUAGE_NORMALIZATION_MAP:
        return LANGUAGE_NORMALIZATION_MAP[key_ietf]

    # 处理带子标签的 BCP 47（如 zh-Hans-CN, en-AU）填到 language 栏的情况
    if "-" in key_lang:
        base = key_lang.split("-", 1)[0]
        if base in LANGUAGE_NORMALIZATION_MAP:
            iso3, _ = LANGUAGE_NORMALIZATION_MAP[base]
            return iso3, raw_ietf or raw_lang

    # 常规 3 字母 ISO 代码 + 可选 IETF 大小写规范化
    if key_ietf in LANGUAGE_NORMALIZATION_MAP:
        _, norm_ietf = LANGUAGE_NORMALIZATION_MAP[key_ietf]
        return raw_lang.lower(), norm_ietf

    return raw_lang.lower(), raw_ietf


# 默认固定规则（按 priority 升序执行，命中即直接给出建议，不消耗 AI Token）
DEFAULT_FIXED_RULES: List[Dict[str, Any]] = [
    {
        "name": "示例：按文件名关键词批量指定 a1 / s1 / s2（默认关闭，可按需修改启用）",
        "enabled": False,
        "priority": 5,
        "track_type": "all",
        "match_field": "file_name",
        "match_mode": "contains",
        "pattern": "示例关键词",
        "case_sensitive": False,
        "target_language": "chi",
        "target_language_ietf": "zh-CN",
        "target_name": "国语",
        "actions": [
            {
                "selector": "a1",
                "language": "chi",
                "language_ietf": "zh-CN",
                "name": "国语",
                "set_default": None,
                "set_forced": None,
            },
            {
                "selector": "s1",
                "language": "chi",
                "language_ietf": "zh-Hans",
                "name": "简体中文",
                "set_default": None,
                "set_forced": None,
            },
            {
                "selector": "s2",
                "language": "chi",
                "language_ietf": "zh-Hant",
                "name": "繁体中文",
                "set_default": None,
                "set_forced": None,
            },
        ],
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "文件名包含指定关键词时，直接分别映射 a1(第1音轨)、s1(第1字幕)、s2(第2字幕)",
    },
    {
        "name": "字幕轨名称含简日双语",
        "enabled": True,
        "priority": 10,
        "track_type": "subtitles",
        "match_field": "track_name",
        "match_mode": "regex",
        "pattern": r"(简日|日简|简体.*日|日.*简体|CHS[\s._&-]*JAP|JAP[\s._&-]*CHS|SC[\s._&-]*JP|JP[\s._&-]*SC)",
        "case_sensitive": False,
        "target_language": "chi",
        "target_language_ietf": "zh-Hans",
        "target_name": None,
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "命中原轨道简日双语标识，仅补语言标签，保留原轨道名",
    },
    {
        "name": "字幕轨名称含繁日双语",
        "enabled": True,
        "priority": 15,
        "track_type": "subtitles",
        "match_field": "track_name",
        "match_mode": "regex",
        "pattern": r"(繁日|日繁|繁体.*日|繁體.*日|日.*繁体|日.*繁體|CHT[\s._&-]*JAP|JAP[\s._&-]*CHT|TC[\s._&-]*JP|JP[\s._&-]*TC)",
        "case_sensitive": False,
        "target_language": "chi",
        "target_language_ietf": "zh-Hant",
        "target_name": None,
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "命中原轨道繁日双语标识，仅补语言标签，保留原轨道名",
    },
    {
        "name": "字幕轨名称含简英双语",
        "enabled": True,
        "priority": 20,
        "track_type": "subtitles",
        "match_field": "track_name",
        "match_mode": "regex",
        "pattern": r"(简英|英简|中英|简体.*英|英.*简体|CHS[\s._&-]*ENG|ENG[\s._&-]*CHS|SC[\s._&-]*EN)",
        "case_sensitive": False,
        "target_language": "chi",
        "target_language_ietf": "zh-Hans",
        "target_name": None,
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "命中原轨道简英/中英双语标识，仅补语言标签，保留原轨道名",
    },
    {
        "name": "字幕轨名称含繁英双语",
        "enabled": True,
        "priority": 25,
        "track_type": "subtitles",
        "match_field": "track_name",
        "match_mode": "regex",
        "pattern": r"(繁英|英繁|繁体.*英|繁體.*英|英.*繁体|英.*繁體|CHT[\s._&-]*ENG|ENG[\s._&-]*CHT|TC[\s._&-]*EN)",
        "case_sensitive": False,
        "target_language": "chi",
        "target_language_ietf": "zh-Hant",
        "target_name": None,
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "命中原轨道繁英双语标识，仅补语言标签，保留原轨道名",
    },
    {
        "name": "字幕轨名称含简体标识 (CHS/SC/简)",
        "enabled": True,
        "priority": 30,
        "track_type": "subtitles",
        "match_field": "track_name",
        "match_mode": "regex",
        "pattern": r"(简体|简中|zh[-_]?hans|zh[-_]?cn|\bchs\b|\bsc\b|\bgb\b|simplified)",
        "case_sensitive": False,
        "target_language": "chi",
        "target_language_ietf": "zh-Hans",
        "target_name": None,
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "通过轨道名直接判定简体中文，保留原轨道名",
    },
    {
        "name": "字幕轨名称含繁体标识 (CHT/TC/繁)",
        "enabled": True,
        "priority": 35,
        "track_type": "subtitles",
        "match_field": "track_name",
        "match_mode": "regex",
        "pattern": r"(繁体|繁體|繁中|正體|zh[-_]?hant|zh[-_]?tw|zh[-_]?hk|\bcht\b|\btc\b|\bbig5\b|traditional)",
        "case_sensitive": False,
        "target_language": "chi",
        "target_language_ietf": "zh-Hant",
        "target_name": None,
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "通过轨道名直接判定繁体中文，保留原轨道名",
    },
    {
        "name": "音轨名称含粤语标识",
        "enabled": True,
        "priority": 40,
        "track_type": "audio",
        "match_field": "track_name",
        "match_mode": "regex",
        "pattern": r"(粤语|粵語|粤配|粵配|港粤|cantonese|\byue\b|\bhk\b)",
        "case_sensitive": False,
        "target_language": "yue",
        "target_language_ietf": "yue",
        "target_name": None,
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "音轨标题已标明粤语，保留原轨道名",
    },
    {
        "name": "音轨名称含国语/普通话标识",
        "enabled": True,
        "priority": 45,
        "track_type": "audio",
        "match_field": "track_name",
        "match_mode": "regex",
        "pattern": r"(国语|國語|普通话|普通話|国配|國配|mandarin|\bcmn\b)",
        "case_sensitive": False,
        "target_language": "chi",
        "target_language_ietf": "zh-CN",
        "target_name": None,
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "音轨标题已标明国语，保留原轨道名",
    },
    {
        "name": "音轨名称含台配标识",
        "enabled": True,
        "priority": 48,
        "track_type": "audio",
        "match_field": "track_name",
        "match_mode": "regex",
        "pattern": r"(台配|台语|台湾国语|台灣國語|taiwan)",
        "case_sensitive": False,
        "target_language": "chi",
        "target_language_ietf": "zh-TW",
        "target_name": None,
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "音轨标题已标明台配，保留原轨道名",
    },
    {
        "name": "轨道名称含日语标识",
        "enabled": True,
        "priority": 50,
        "track_type": "all",
        "match_field": "track_name",
        "match_mode": "regex",
        "pattern": r"(日语|日語|日配|日本語|japanese|\bjpn\b|\bja\b)",
        "case_sensitive": False,
        "target_language": "jpn",
        "target_language_ietf": "ja",
        "target_name": None,
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "轨道名明确标注日语，保留原轨道名",
    },
    {
        "name": "轨道名称含英语标识",
        "enabled": True,
        "priority": 55,
        "track_type": "all",
        "match_field": "track_name",
        "match_mode": "regex",
        "pattern": r"(英语|英語|英文|英配|english|\beng\b)",
        "case_sensitive": False,
        "target_language": "eng",
        "target_language_ietf": "en",
        "target_name": None,
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "轨道名明确标注英语，保留原轨道名",
    },
    {
        "name": "轨道名称含韩语标识",
        "enabled": True,
        "priority": 60,
        "track_type": "all",
        "match_field": "track_name",
        "match_mode": "regex",
        "pattern": r"(韩语|韓語|韩配|한국어|korean|\bkor\b)",
        "case_sensitive": False,
        "target_language": "kor",
        "target_language_ietf": "ko",
        "target_name": None,
        "set_default": None,
        "set_forced": None,
        "auto_approve": True,
        "notes": "轨道名明确标注韩语，保留原轨道名",
    },
]

# 默认 AI 补充提示词场景预设（针对 Emby 播放器优化）
DEFAULT_PROMPT_PROFILES: List[Dict[str, Any]] = [
    {
        "name": "Emby 通用中文媒体库（默认）",
        "is_default": True,
        "description": "面向 Emby 播放器的通用语言标签规范，兼顾中文简繁区分、国粤音轨区分及双语字幕命名。",
        "prompt_text": """请遵循以下 Emby 播放器最佳实践规则：
1. 中文简体字幕：language="chi", language_ietf="zh-Hans", track_name="简体中文"（若是简英双语填"简英双语"，简日双语填"简日双语"）。
2. 中文繁体字幕：language="chi", language_ietf="zh-Hant", track_name="繁体中文"（若是繁英双语填"繁英双语"，繁日双语填"繁日双语"）。
3. 国语/普通话音轨：language="chi", language_ietf="zh-CN", track_name="国语"。
4. 粤语音轨：language="yue", language_ietf="yue", track_name="粤语"。
5. 其他常见语种：日语(jpn / ja / 日语)、英语(eng / en / 英语)、韩语(kor / ko / 韩语)。
6. 如果文本字幕样本里同时包含中文和外文（如中英、中日），语言标签以中文为准（zh-Hans 或 zh-Hant），在 track_name 中写明双语类型。
7. 对于没有音频采样的音轨，只能依据文件名、目录结构、NFO 国家/原名与轨道上下文谨慎推测；若无法确定（例如多条无名音轨无法区分哪条是国语哪条是粤语），请明确给出 low 置信度并在 reason 中提醒人工核对。""",
    },
    {
        "name": "Emby 动漫番剧库",
        "is_default": False,
        "description": "适用于日本动画/番剧，优先结合字幕组命名习惯与文本样本区分简繁/双语。",
        "prompt_text": """本批媒体为动漫番剧，请额外遵守：
1. 若只有一条 und 音轨且作品来源/NFO 为日本动画，大概率为日语原声（jpn / ja / 日语），置信度可标 medium，提醒人工复核。
2. 字幕轨重点依据抽取的对白文本判断：简体+日文双行 -> 简日双语 (chi / zh-Hans)；繁体+日文双行 -> 繁日双语 (chi / zh-Hant)；纯简体 -> 简体中文 (chi / zh-Hans)；纯繁体 -> 繁体中文 (chi / zh-Hant)。
3. 如轨道名或样本明显属于特效/屏幕字/OPED 歌词轨，在 track_name 中可保留简洁说明（如“简体中文（特效）”）。""",
    },
    {
        "name": "Emby 港片 / 华语电影库",
        "is_default": False,
        "description": "适用于香港电影及华语片，谨慎处理国粤双语和繁简字幕。",
        "prompt_text": """本批媒体为华语/香港电影，请额外遵守：
1. 文件名若含“国粤双语”或“粤国双语”且存在两条未标注音轨，请勿盲目断言顺序，优先依据文件名中语种先后顺序或编码/声道线索给出建议，但将 confidence 设为 low 或 medium，并在 reason 中明确提示人工试听确认哪条是粤语、哪条是国语。
2. 香港原版片源的单条 und 音轨通常为粤语（yue / yue / 粤语）；内地片源通常为国语（chi / zh-CN / 国语）。
3. 简体字幕标 chi / zh-Hans / 简体中文；繁体字幕标 chi / zh-Hant / 繁体中文。""",
    },
    {
        "name": "Emby 欧美电影与美剧库",
        "is_default": False,
        "description": "适用于欧美剧集/电影，侧重英配与中英双语字幕识别。",
        "prompt_text": """本批媒体为欧美影视作品，请额外遵守：
1. 欧美片源的单条 und 音轨通常为英语（eng / en / 英语），结合 NFO 制片国家确认，置信度标 medium 供人工快速确认。
2. 文本字幕若含简体中文+英文双语对白，标 chi / zh-Hans / 简英双语；繁体+英文标 chi / zh-Hant / 繁英双语；纯英文字幕标 eng / en / 英语。""",
    },
]

DEFAULT_GLOBAL_RULES_PROMPT = """补充全局偏好：
- 仅在有明确依据时修改轨道名称；若原轨道名已包含有意义的附加信息（如“导评”、“特效”、“CC”），可在新轨道名中适当保留。
- 严格输出有效的 ISO 639-2（3字母）和 BCP 47 语言代码，不要编造非标准代码。"""

DEFAULT_SETTINGS: Dict[str, Any] = {
    "openai_base_url": "https://api.openai.com/v1",
    "openai_api_key": "",
    "openai_model": "gpt-4o-mini",
    "openai_temperature": 0.1,
    "openai_timeout": 60,
    "max_concurrency": 3,
    "global_prompt": DEFAULT_GLOBAL_RULES_PROMPT,
    "allow_ai_audio_inference": True,
    "preserve_existing_track_name": True,
    "subtitle_sample_lines": 24,
    "skip_hardlinks_default": True,
    "emby_db_path": "/emby-data/library.db",
    "emby_path_mappings": [],
    "emby_exclude_external_subtitles": True,
    "emby_include_explicit_und": True,
}
