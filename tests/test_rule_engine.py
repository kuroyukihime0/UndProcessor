from __future__ import annotations

from app.presets import DEFAULT_FIXED_RULES
from app.services.rule_engine import match_fixed_rules


def test_bilingual_rule_beats_generic_simplified():
    track = {"type": "subtitles", "name": "「双语」简体中文&日语", "codec": "HDMV PGS"}
    hit = match_fixed_rules(DEFAULT_FIXED_RULES, track, "/media/Anime/Conan.mkv")
    assert hit is not None
    assert hit["rule_name"] == "字幕轨名称含简日双语"
    assert hit["proposed_language"] == "chi"
    assert hit["proposed_language_ietf"] == "zh-Hans"
    # 内置 track_name 规则默认不覆盖原有轨道名
    assert hit["proposed_name"] is None
    assert hit["confidence"] == "high"

    track_hant = {"type": "subtitles", "name": "「雙語」繁體中文&日語", "codec": "HDMV PGS"}
    hit_hant = match_fixed_rules(DEFAULT_FIXED_RULES, track_hant, "/media/Anime/Conan.mkv")
    assert hit_hant is not None
    assert hit_hant["rule_name"] == "字幕轨名称含繁日双语"
    assert hit_hant["proposed_language_ietf"] == "zh-Hant"
    assert hit_hant["proposed_name"] is None


def test_audio_cantonese_and_mandarin_rules():
    cantonese = {"type": "audio", "name": "粤语 DTS-HD", "codec": "DTS"}
    hit_yue = match_fixed_rules(DEFAULT_FIXED_RULES, cantonese, "/media/HK/InfernalAffairs.mkv")
    assert hit_yue is not None
    assert hit_yue["proposed_language"] == "yue"
    assert hit_yue["proposed_language_ietf"] == "yue"
    assert hit_yue["proposed_name"] is None

    mandarin = {"type": "audio", "name": "国语 AC3", "codec": "AC-3"}
    hit_cmn = match_fixed_rules(DEFAULT_FIXED_RULES, mandarin, "/media/HK/InfernalAffairs.mkv")
    assert hit_cmn is not None
    assert hit_cmn["proposed_language"] == "chi"
    assert hit_cmn["proposed_language_ietf"] == "zh-CN"
    assert hit_cmn["proposed_name"] is None


def test_file_path_rule_and_disabled_rule_ignored():
    rules = [
        {
            "id": 1,
            "name": "禁用规则",
            "enabled": False,
            "priority": 1,
            "track_type": "audio",
            "match_field": "file_path",
            "match_mode": "contains",
            "pattern": "Anime",
            "case_sensitive": False,
            "target_language": "eng",
            "target_language_ietf": "en",
            "target_name": "英语",
            "auto_approve": True,
        },
        {
            "id": 2,
            "name": "动漫目录默认日语",
            "enabled": True,
            "priority": 50,
            "track_type": "audio",
            "match_field": "file_path",
            "match_mode": "contains",
            "pattern": "/Anime/",
            "case_sensitive": False,
            "target_language": "jpn",
            "target_language_ietf": "ja",
            "target_name": "日语",
            "auto_approve": False,
        },
    ]
    hit = match_fixed_rules(rules, {"type": "audio", "name": "", "codec": "FLAC"}, "/media/Anime/Show/01.mkv")
    assert hit is not None
    assert hit["rule_name"] == "动漫目录默认日语"
    assert hit["proposed_language"] == "jpn"
    assert hit["auto_approve"] is False


def test_filename_keyword_multi_track_mapping_a1_s1_s2():
    """Verify exact user scenario: filename contains XX -> a1=zh, s1=zh-hans, s2=zh-hant."""
    rules = [
        {
            "id": 10,
            "name": "XX组压制规则",
            "enabled": True,
            "priority": 10,
            "track_type": "all",
            "match_field": "file_name",
            "match_mode": "contains",
            "pattern": "XX组",
            "case_sensitive": False,
            "actions": [
                {"selector": "a1", "language": "zh", "language_ietf": "", "name": "国语"},
                {"selector": "s1", "language": "zh-hans", "language_ietf": "", "name": "简体中文"},
                {"selector": "s2", "language": "zh-hant", "language_ietf": "", "name": "繁体中文"},
            ],
            "auto_approve": True,
        }
    ]
    fp = "/media/剧集/某作品.[XX组].1080p.mkv"

    hit_a1 = match_fixed_rules(rules, {"type": "audio", "type_index": 1, "short_ref": "a1", "number": 2, "name": ""}, fp)
    assert hit_a1 is not None
    assert hit_a1["matched_selector"] == "a1"
    # 自动规范化，避免 mkvpropedit --set language=zh 报错
    assert hit_a1["proposed_language"] == "chi"
    assert hit_a1["proposed_language_ietf"] == "zh"
    assert hit_a1["proposed_name"] == "国语"

    hit_a2 = match_fixed_rules(rules, {"type": "audio", "type_index": 2, "short_ref": "a2", "number": 3, "name": ""}, fp)
    assert hit_a2 is None

    hit_s1 = match_fixed_rules(rules, {"type": "subtitles", "type_index": 1, "short_ref": "s1", "number": 4, "name": ""}, fp)
    assert hit_s1 is not None
    assert hit_s1["proposed_language"] == "chi"
    assert hit_s1["proposed_language_ietf"] == "zh-Hans"
    assert hit_s1["proposed_name"] == "简体中文"

    hit_s2 = match_fixed_rules(rules, {"type": "subtitles", "type_index": 2, "short_ref": "s2", "number": 5, "name": ""}, fp)
    assert hit_s2 is not None
    assert hit_s2["proposed_language"] == "chi"
    assert hit_s2["proposed_language_ietf"] == "zh-Hant"
    assert hit_s2["proposed_name"] == "繁体中文"


def test_multiple_filename_rules_compose_across_tracks():
    """Rule 1 maps audio tracks (a1/a2); Rule 2 maps subtitle tracks (s1/s2)."""
    rules = [
        {
            "id": 1,
            "name": "国粤双语规则",
            "enabled": True,
            "priority": 10,
            "match_field": "file_name",
            "match_mode": "contains",
            "pattern": "国粤双语",
            "actions": [
                {"selector": "a1", "language": "chi", "language_ietf": "zh-CN", "name": "国语"},
                {"selector": "a2", "language": "yue", "language_ietf": "yue", "name": "粤语"},
            ],
        },
        {
            "id": 2,
            "name": "简繁内封规则",
            "enabled": True,
            "priority": 20,
            "match_field": "file_name",
            "match_mode": "contains",
            "pattern": "简繁",
            "actions": [
                {"selector": "s1", "language": "zh-hans", "name": "简体中文"},
                {"selector": "s2", "language": "zh-hant", "name": "繁体中文"},
            ],
        },
    ]
    fp = "/media/电影/无间道.国粤双语.简繁.mkv"

    a1 = match_fixed_rules(rules, {"type": "audio", "type_index": 1, "short_ref": "a1"}, fp)
    a2 = match_fixed_rules(rules, {"type": "audio", "type_index": 2, "short_ref": "a2"}, fp)
    s1 = match_fixed_rules(rules, {"type": "subtitles", "type_index": 1, "short_ref": "s1"}, fp)
    s2 = match_fixed_rules(rules, {"type": "subtitles", "type_index": 2, "short_ref": "s2"}, fp)

    assert a1["proposed_language_ietf"] == "zh-CN"
    assert a2["proposed_language"] == "yue"
    assert s1["proposed_language_ietf"] == "zh-Hans"
    assert s2["proposed_language_ietf"] == "zh-Hant"


def test_ietf_macrolanguage_fallback_and_language_ietf_rule_field():
    from app.presets import resolve_from_existing_ietf

    assert resolve_from_existing_ietf("khk-Cyrl") == ("mon", "mn", "蒙古语")
    assert resolve_from_existing_ietf("cmn-Hans-CN") == ("chi", "zh-Hans", "简体中文")
    assert resolve_from_existing_ietf("arb") == ("ara", "ar", "阿拉伯语")
    assert resolve_from_existing_ietf("und") is None

    rules = [
        {
            "id": 99,
            "name": "自定义 khk-Cyrl 规则",
            "enabled": True,
            "priority": 10,
            "match_field": "language_ietf",
            "match_mode": "contains",
            "pattern": "khk",
            "actions": [
                {"selector": "s*", "language": "mon", "language_ietf": "mn", "name": None},
            ],
        }
    ]
    hit = match_fixed_rules(
        rules,
        {"type": "subtitles", "type_index": 7, "short_ref": "s7", "name": "Cyrillic", "language_ietf": "khk-Cyrl"},
        "/media/Series/Lanterns.S01E02.mkv",
    )
    assert hit is not None
    assert hit["proposed_language"] == "mon"
    assert hit["proposed_language_ietf"] == "mn"
    assert hit["proposed_name"] is None
