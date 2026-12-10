from __future__ import annotations

import os
from pathlib import Path

from app.services.mkv_service import (
    break_hardlink_safely,
    build_mkvpropedit_command,
    clean_and_sample_subtitle_text,
    is_text_subtitle_codec,
    is_und_language,
    read_nearby_nfo_summary,
)


def test_clean_and_sample_ass_removes_effects_and_drawings():
    raw_ass = """[Script Info]
Title: Test
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Comment: 0,0:00:01.00,0:00:05.00,Default,,0,0,0,,字幕组广告
Dialogue: 0,0:00:10.00,0:00:12.00,Default,,0,0,0,,{\\p1}m 0 0 l 100 0 100 100 0 100{\\p0}
Dialogue: 0,0:01:00.00,0:01:03.00,Default,,0,0,0,,{\\an8\\fs20}你好，欢迎来到新世界。\\NHello, welcome to the new world.
Dialogue: 0,0:02:00.00,0:02:03.00,Default,,0,0,0,,{\\fad(100,100)}今天天气真不错！
"""
    sample = clean_and_sample_subtitle_text(raw_ass, is_ass=True, max_lines=10)
    assert "字幕组广告" not in sample
    assert "m 0 0 l 100" not in sample
    assert "{\\an8" not in sample
    assert "你好，欢迎来到新世界。 / Hello, welcome to the new world." in sample
    assert "今天天气真不错！" in sample


def test_clean_and_sample_srt_removes_timecodes_and_html():
    raw_srt = """1
00:00:01,000 --> 00:00:03,500
<i>這是繁體中文字幕測試</i>

2
00:00:04,000 --> 00:00:06,500
<font color="#ffffff">我們出發吧！</font>
"""
    sample = clean_and_sample_subtitle_text(raw_srt, is_ass=False, max_lines=10)
    assert "-->" not in sample
    assert "<i>" not in sample
    assert "這是繁體中文字幕測試" in sample
    assert "我們出發吧！" in sample


def test_is_und_language_ietf_precedence():
    # 任意字段为 und（如 eng/und 或 Emby 常报 NULL 的 und/khk-Cyrl）均应检出
    assert is_und_language("eng", "und") is True
    assert is_und_language("und", "khk-Cyrl") is True
    assert is_und_language("und", "zh-Hans") is True
    assert is_und_language("und", "") is True
    assert is_und_language("", "") is True
    assert is_und_language("jpn", "ja") is False
    assert is_und_language("chi", "") is False
    assert is_und_language("eng", "en-US") is False


def test_is_text_subtitle_codec():
    assert is_text_subtitle_codec("SubRip/SRT", "S_TEXT/UTF8") is True
    assert is_text_subtitle_codec("SubStationAlpha", "S_TEXT/ASS") is True
    assert is_text_subtitle_codec("HDMV PGS", "S_HDMV/PGS") is False
    assert is_text_subtitle_codec("VobSub", "S_VOBSUB") is False


def test_build_mkvpropedit_command_prefers_uid():
    cmd = build_mkvpropedit_command(
        "/media/movie.mkv",
        [
            {
                "track_number": 3,
                "track_uid": "9876543210",
                "language": "chi",
                "language_ietf": "zh-Hans",
                "name": "简体中文",
            },
            {
                "track_number": 2,
                "track_uid": None,
                "language": "yue",
                "language_ietf": "yue",
                "name": "粤语",
                "default_track": True,
            },
        ],
    )
    assert "--edit" in cmd
    assert "track:=9876543210" in cmd
    assert "language=chi" in cmd
    assert "language-ietf=zh-Hans" in cmd
    assert "name=简体中文" in cmd
    assert "track:2" in cmd
    assert "flag-default=1" in cmd


def test_read_nearby_nfo_summary(tmp_path: Path):
    mkv = tmp_path / "Infernal.Affairs.2002.mkv"
    mkv.write_bytes(b"fake")
    nfo = tmp_path / "movie.nfo"
    nfo.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<movie>
  <title>无间道</title>
  <originaltitle>無間道</originaltitle>
  <year>2002</year>
  <country>香港</country>
</movie>""",
        encoding="utf-8",
    )
    summary = read_nearby_nfo_summary(mkv)
    assert "无间道" in summary
    assert "香港" in summary


def test_break_hardlink_safely_preserves_seed_inode(tmp_path: Path):
    seed = tmp_path / "seed.mkv"
    library = tmp_path / "library.mkv"
    seed.write_bytes(b"original-mkv-bytes")
    os.link(seed, library)

    assert seed.stat().st_ino == library.stat().st_ino
    assert library.stat().st_nlink == 2

    break_hardlink_safely(library)

    assert seed.stat().st_ino != library.stat().st_ino
    assert seed.stat().st_nlink == 1
    assert library.stat().st_nlink == 1
    assert library.read_bytes() == b"original-mkv-bytes"
    # 修改 library 后，seed 内容完全不受影响
    library.write_bytes(b"modified-mkv-bytes")
    assert seed.read_bytes() == b"original-mkv-bytes"
