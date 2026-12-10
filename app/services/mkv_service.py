from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.config import config
from app.presets import normalize_language_pair

TEXT_SUBTITLE_CODEC_HINTS = (
    "subrip",
    "srt",
    "substation",
    "ass",
    "ssa",
    "webvtt",
    "vtt",
    "utf8",
    "utf-8",
    "s_text/",
)

ASS_TAG_RE = re.compile(r"\{[^}]*\}")
HTML_TAG_RE = re.compile(r"<[^>]+>")
TIMECODE_RE = re.compile(r"\d{1,2}:\d{2}:\d{2}[.,]\d{2,3}\s*-->\s*\d{1,2}:\d{2}:\d{2}[.,]\d{2,3}")
ASS_DRAWING_RE = re.compile(r"\\p[1-9]")


def is_text_subtitle_codec(codec: str, codec_id: str = "") -> bool:
    combined = f"{codec} {codec_id}".lower()
    if any(k in combined for k in ("pgs", "vobsub", "hdmv", "dvd", "s_image", "bitmap")):
        return False
    return any(hint in combined for hint in TEXT_SUBTITLE_CODEC_HINTS)


def is_und_language(language: str, language_ietf: str = "") -> bool:
    """
    Determine whether a Matroska track has an undetermined/missing language
    in EITHER the legacy ISO 639-2 `language` field (which Emby/ffprobe often reads,
    e.g. `und/khk-Cyrl`) OR the BCP 47 `language_ietf` field (e.g. `eng/und`).
    """
    lang = (language or "").strip().lower()
    ietf = (language_ietf or "").strip().lower()
    if lang in ("", "und", "unknown", "none"):
        return True
    if ietf in ("und", "unknown", "none"):
        return True
    return False


def check_mkvtoolnix_status() -> Dict[str, Any]:
    """Check availability and versions of mkvmerge, mkvextract, mkvpropedit."""
    tools = {
        "mkvmerge": config.mkvmerge_bin,
        "mkvextract": config.mkvextract_bin,
        "mkvpropedit": config.mkvpropedit_bin,
    }
    status: Dict[str, Any] = {}
    all_ok = True
    for name, binary in tools.items():
        try:
            proc = subprocess.run(
                [binary, "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if proc.returncode == 0:
                first_line = (proc.stdout or proc.stderr or "").strip().splitlines()
                status[name] = {
                    "available": True,
                    "version": first_line[0] if first_line else "ok",
                }
            else:
                all_ok = False
                status[name] = {
                    "available": False,
                    "version": (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip(),
                }
        except FileNotFoundError:
            all_ok = False
            status[name] = {"available": False, "version": f"未找到可执行文件: {binary}"}
        except Exception as exc:
            all_ok = False
            status[name] = {"available": False, "version": str(exc)}
    return {"all_available": all_ok, "tools": status}


def inspect_mkv(file_path: Path) -> Dict[str, Any]:
    """Run `mkvmerge -J <file>` and parse tracks + file stat metadata."""
    proc = subprocess.run(
        [config.mkvmerge_bin, "-J", str(file_path)],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    # mkvmerge 约定：0=成功，1=有警告但仍输出合法 JSON，2=致命错误
    if proc.returncode not in (0, 1) or not (proc.stdout or "").strip():
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"mkvmerge 解析失败 (exit {proc.returncode}): {err}")

    data = json.loads(proc.stdout)
    tracks: List[Dict[str, Any]] = []
    type_counters: Dict[str, int] = {}
    prefix_map = {"video": "v", "audio": "a", "subtitles": "s"}
    for raw in data.get("tracks", []):
        props = raw.get("properties", {}) or {}
        track_type = raw.get("type", "unknown")
        type_counters[track_type] = type_counters.get(track_type, 0) + 1
        type_index = type_counters[track_type]
        short_prefix = prefix_map.get(track_type, "t")
        short_ref = f"{short_prefix}{type_index}"
        codec = raw.get("codec", "")
        codec_id = str(props.get("codec_id", ""))
        language = str(props.get("language", "und") or "und")
        language_ietf = str(props.get("language_ietf", "") or "")
        track_name = str(props.get("track_name", "") or "")
        uid_val = props.get("uid")
        uid_str = str(uid_val) if uid_val is not None else None
        number = int(props.get("number") or (int(raw.get("id", 0)) + 1))

        extra: Dict[str, Any] = {}
        if props.get("audio_channels"):
            extra["channels"] = props.get("audio_channels")
        if props.get("audio_sampling_frequency"):
            extra["sample_rate"] = props.get("audio_sampling_frequency")
        if props.get("pixel_dimensions"):
            extra["resolution"] = props.get("pixel_dimensions")
        if codec_id:
            extra["codec_id"] = codec_id

        tracks.append(
            {
                "id": int(raw.get("id", 0)),
                "number": number,
                "uid": uid_str,
                "type": track_type,
                "type_index": type_index,
                "short_ref": short_ref,
                "codec": codec,
                "language": language,
                "language_ietf": language_ietf,
                "name": track_name,
                "default_track": bool(props.get("default_track", False)),
                "forced_track": bool(props.get("forced_track", False)),
                "is_text_subtitle": track_type == "subtitles"
                and is_text_subtitle_codec(codec, codec_id),
                "is_und": is_und_language(language, language_ietf),
                "extra": extra,
            }
        )

    st = file_path.stat()
    return {
        "file_path": str(file_path),
        "file_name": file_path.name,
        "file_size": st.st_size,
        "nlink": st.st_nlink,
        "is_hardlink": st.st_nlink > 1,
        "tracks": tracks,
        "nfo_summary": read_nearby_nfo_summary(file_path),
    }


def read_nearby_nfo_summary(file_path: Path) -> str:
    """Read concise metadata from Emby/Kodi NFO files beside the MKV (if present)."""
    candidates = [
        file_path.with_suffix(".nfo"),
        file_path.parent / "movie.nfo",
        file_path.parent / "tvshow.nfo",
        file_path.parent.parent / "tvshow.nfo",
    ]
    nfo_file: Optional[Path] = None
    for cand in candidates:
        try:
            if cand.is_file() and cand.stat().st_size < 512 * 1024:
                nfo_file = cand
                break
        except OSError:
            continue

    if not nfo_file:
        return ""

    try:
        raw_text = nfo_file.read_text(encoding="utf-8", errors="ignore")
        root = ET.fromstring(raw_text)
    except Exception:
        return ""

    fields: List[str] = []
    for tag, label in (
        ("title", "标题"),
        ("originaltitle", "原名"),
        ("year", "年份"),
        ("country", "国家/地区"),
        ("studio", "出品方"),
        ("genre", "类型"),
    ):
        values = [
            (el.text or "").strip()
            for el in root.findall(tag)
            if el.text and el.text.strip()
        ]
        if values:
            dedup = list(dict.fromkeys(values))[:4]
            fields.append(f"{label}: {', '.join(dedup)}")

    return " | ".join(fields)


def clean_and_sample_subtitle_text(raw_text: str, is_ass: bool, max_lines: int = 24) -> str:
    """Clean ASS/SRT/VTT raw subtitle text and uniformly sample dialogue lines."""
    lines: List[str] = []
    seen = set()

    for raw_line in raw_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        if is_ass:
            if not line.startswith("Dialogue:"):
                continue
            parts = line.split(",", 9)
            if len(parts) < 10:
                continue
            text = parts[9]
            if ASS_DRAWING_RE.search(text):
                continue
            text = ASS_TAG_RE.sub("", text)
            text = text.replace("\\N", " / ").replace("\\n", " / ").replace("\\h", " ")
        else:
            if line.isdigit() or line.upper().startswith("WEBVTT") or line.startswith("NOTE"):
                continue
            if TIMECODE_RE.search(line):
                continue
            text = HTML_TAG_RE.sub("", line)
            text = ASS_TAG_RE.sub("", text)

        text = re.sub(r"\s+", " ", text).strip()
        if len(text) < 2:
            continue
        # 过滤纯符号/纯数字时间噪点
        if not re.search(r"[\w\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", text):
            continue
        if text in seen:
            continue
        seen.add(text)
        lines.append(text[:160])

    if not lines:
        return ""

    total = len(lines)
    if total <= max_lines:
        sampled = lines
    else:
        # 跳过开头 12%（字幕组片头/OP）和末尾 10%（ED）
        start_idx = int(total * 0.12)
        end_idx = max(start_idx + max_lines, int(total * 0.90))
        window = lines[start_idx:end_idx] or lines
        if len(window) <= max_lines:
            sampled = window
        else:
            step = (len(window) - 1) / float(max_lines - 1)
            sampled = [window[round(i * step)] for i in range(max_lines)]

    result = "\n".join(sampled)
    return result[:1800]


def extract_subtitle_sample(
    file_path: Path, track_id: int, codec: str, max_lines: int = 24
) -> str:
    """Use `mkvextract` to extract a text subtitle track to a temp file and sample dialogue."""
    is_ass = any(k in codec.lower() for k in ("ass", "ssa", "substation"))
    suffix = ".ass" if is_ass else ".srt"
    with tempfile.TemporaryDirectory(prefix="undproc_sub_") as tmpdir:
        out_path = Path(tmpdir) / f"track_{track_id}{suffix}"
        proc = subprocess.run(
            [
                config.mkvextract_bin,
                "tracks",
                str(file_path),
                f"{track_id}:{out_path}",
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode != 0 or not out_path.is_file():
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"mkvextract 抽取字幕轨 #{track_id} 失败: {err}")

        raw_bytes = out_path.read_bytes()
        text = None
        for enc in ("utf-8-sig", "utf-8", "utf-16", "gb18030", "big5"):
            try:
                text = raw_bytes.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw_bytes.decode("utf-8", errors="ignore")

        return clean_and_sample_subtitle_text(text, is_ass=is_ass, max_lines=max_lines)


def build_track_selector(track_uid: Optional[str], track_number: int) -> str:
    """Prefer exact UID selector `track:=<uid>` to prevent editing wrong track."""
    if track_uid and str(track_uid).strip().isdigit():
        return f"track:={str(track_uid).strip()}"
    return f"track:{track_number}"


def build_mkvpropedit_command(file_path: str, track_edits: List[Dict[str, Any]]) -> List[str]:
    """Build deterministic `mkvpropedit` argv list for one or more track edits."""
    cmd: List[str] = [config.mkvpropedit_bin, file_path]
    for edit in track_edits:
        selector = build_track_selector(edit.get("track_uid"), int(edit["track_number"]))
        args: List[str] = []

        raw_lang = (edit.get("language") or "").strip()
        raw_ietf = (edit.get("language_ietf") or "").strip()
        lang, lang_ietf = normalize_language_pair(raw_lang, raw_ietf)
        if edit.get("delete_language_ietf"):
            lang_ietf = ""
        if lang:
            args.extend(["--set", f"language={lang}"])
        if lang_ietf:
            args.extend(["--set", f"language-ietf={lang_ietf}"])
        elif edit.get("delete_language_ietf"):
            args.extend(["--delete", "language-ietf"])

        if "name" in edit and edit["name"] is not None:
            name_val = str(edit["name"])
            if name_val == "" and edit.get("delete_empty_name"):
                args.extend(["--delete", "name"])
            elif name_val != "":
                args.extend(["--set", f"name={name_val}"])

        if edit.get("default_track") is not None:
            args.extend(["--set", f"flag-default={'1' if edit['default_track'] else '0'}"])
        if edit.get("forced_track") is not None:
            args.extend(["--set", f"flag-forced={'1' if edit['forced_track'] else '0'}"])

        if args:
            cmd.extend(["--edit", selector])
            cmd.extend(args)

    return cmd


def break_hardlink_safely(file_path: Path) -> None:
    """Copy a hardlinked file to a new inode and atomically replace path so original PT seed stays untouched."""
    parent = file_path.parent
    fd, tmp_name = tempfile.mkstemp(prefix=f".{file_path.name}.", suffix=".undtmp", dir=str(parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        shutil.copy2(file_path, tmp_path)
        os.replace(tmp_path, file_path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def execute_mkvpropedit(cmd: List[str]) -> Tuple[bool, str]:
    """Execute mkvpropedit command and return (success, output_message)."""
    if len(cmd) <= 2:
        return False, "没有需要执行的轨道变更参数"
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    output = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    output = output.strip()
    if proc.returncode == 0:
        return True, output or "执行成功"
    return False, output or f"mkvpropedit 返回错误码 {proc.returncode}"


def collect_mkv_files(paths: List[str], recursive: bool = True) -> List[Path]:
    """Collect allowed MKV files from selected files/directories."""
    collected: List[Path] = []
    seen = set()

    for raw in paths:
        p = Path(raw).resolve()
        if not config.is_path_allowed(p):
            raise PermissionError(f"路径不在允许的媒体目录内: {raw}")
        if not p.exists():
            continue

        if p.is_file():
            if p.suffix.lower() == ".mkv" and str(p) not in seen:
                seen.add(str(p))
                collected.append(p)
        elif p.is_dir():
            iterator = p.rglob("*") if recursive else p.iterdir()
            for child in iterator:
                try:
                    if child.is_file() and child.suffix.lower() == ".mkv":
                        resolved = child.resolve()
                        if config.is_path_allowed(resolved) and str(resolved) not in seen:
                            seen.add(str(resolved))
                            collected.append(resolved)
                except OSError:
                    continue

    collected.sort(key=lambda x: str(x).lower())
    return collected
