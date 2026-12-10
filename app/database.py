from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from app.presets import (
    DEFAULT_FIXED_RULES,
    DEFAULT_PROMPT_PROFILES,
    DEFAULT_SETTINGS,
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Database:
    """Thread-safe SQLite data access layer using per-operation WAL connections."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        self._seed_defaults()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS fixed_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    priority INTEGER NOT NULL DEFAULT 100,
                    track_type TEXT NOT NULL DEFAULT 'all',
                    match_field TEXT NOT NULL DEFAULT 'track_name',
                    match_mode TEXT NOT NULL DEFAULT 'regex',
                    pattern TEXT NOT NULL,
                    case_sensitive INTEGER NOT NULL DEFAULT 0,
                    target_language TEXT NOT NULL,
                    target_language_ietf TEXT NOT NULL DEFAULT '',
                    target_name TEXT,
                    set_default INTEGER,
                    set_forced INTEGER,
                    actions_json TEXT NOT NULL DEFAULT '[]',
                    auto_approve INTEGER NOT NULL DEFAULT 1,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS prompt_profiles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT NOT NULL DEFAULT '',
                    prompt_text TEXT NOT NULL,
                    is_default INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    options_json TEXT NOT NULL,
                    total_files INTEGER NOT NULL DEFAULT 0,
                    processed_files INTEGER NOT NULL DEFAULT 0,
                    matched_files INTEGER NOT NULL DEFAULT 0,
                    total_proposals INTEGER NOT NULL DEFAULT 0,
                    applied_count INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT NOT NULL DEFAULT '',
                    logs_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS task_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    file_size INTEGER NOT NULL DEFAULT 0,
                    nlink INTEGER NOT NULL DEFAULT 1,
                    is_hardlink INTEGER NOT NULL DEFAULT 0,
                    nfo_summary TEXT NOT NULL DEFAULT '',
                    tracks_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'pending',
                    error_message TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS proposals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    task_file_id INTEGER NOT NULL,
                    file_path TEXT NOT NULL,
                    track_id INTEGER NOT NULL,
                    track_number INTEGER NOT NULL,
                    track_uid TEXT,
                    track_type TEXT NOT NULL,
                    track_short_ref TEXT NOT NULL DEFAULT '',
                    codec TEXT NOT NULL DEFAULT '',
                    orig_language TEXT NOT NULL DEFAULT 'und',
                    orig_language_ietf TEXT NOT NULL DEFAULT '',
                    orig_name TEXT NOT NULL DEFAULT '',
                    orig_default INTEGER NOT NULL DEFAULT 0,
                    orig_forced INTEGER NOT NULL DEFAULT 0,
                    sample_text TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'manual',
                    rule_name TEXT NOT NULL DEFAULT '',
                    confidence TEXT NOT NULL DEFAULT 'low',
                    reason TEXT NOT NULL DEFAULT '',
                    proposed_language TEXT NOT NULL DEFAULT '',
                    proposed_language_ietf TEXT NOT NULL DEFAULT '',
                    proposed_name TEXT,
                    proposed_default INTEGER,
                    proposed_forced INTEGER,
                    approved INTEGER NOT NULL DEFAULT 0,
                    apply_status TEXT NOT NULL DEFAULT 'pending',
                    apply_message TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY (task_id) REFERENCES tasks(id) ON DELETE CASCADE,
                    FOREIGN KEY (task_file_id) REFERENCES task_files(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS history_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    batch_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    command_json TEXT NOT NULL,
                    before_snapshot_json TEXT NOT NULL,
                    after_changes_json TEXT NOT NULL,
                    broke_hardlink INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'applied',
                    error_message TEXT NOT NULL DEFAULT '',
                    applied_at TEXT NOT NULL,
                    rolled_back_at TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_task_files_task ON task_files(task_id);
                CREATE INDEX IF NOT EXISTS idx_proposals_task ON proposals(task_id);
                CREATE INDEX IF NOT EXISTS idx_history_applied ON history_records(applied_at DESC);
                """
            )
            # 轻量向后兼容迁移（已有数据库平滑升级）
            rule_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(fixed_rules)").fetchall()
            }
            if "actions_json" not in rule_cols:
                conn.execute(
                    "ALTER TABLE fixed_rules ADD COLUMN actions_json TEXT NOT NULL DEFAULT '[]'"
                )
            prop_cols = {
                row["name"] for row in conn.execute("PRAGMA table_info(proposals)").fetchall()
            }
            if "track_short_ref" not in prop_cols:
                conn.execute(
                    "ALTER TABLE proposals ADD COLUMN track_short_ref TEXT NOT NULL DEFAULT ''"
                )

            # 自动修复旧版本数据库中会把“简日双语”误判成“简英双语”的内置正则，并清除内置 track_name 规则的强制改名
            conn.execute(
                """
                UPDATE fixed_rules
                SET pattern = ?, target_name = NULL
                WHERE name = '字幕轨名称含简英双语' AND pattern LIKE '%双语.*简%'
                """,
                (r"(简英|英简|中英|简体.*英|英.*简体|CHS[\s._&-]*ENG|ENG[\s._&-]*CHS|SC[\s._&-]*EN)",),
            )
            conn.execute(
                """
                UPDATE fixed_rules
                SET pattern = ?, target_name = NULL
                WHERE name = '字幕轨名称含繁英双语' AND pattern LIKE '%双语.*繁%'
                """,
                (r"(繁英|英繁|繁体.*英|繁體.*英|英.*繁体|英.*繁體|CHT[\s._&-]*ENG|ENG[\s._&-]*CHT|TC[\s._&-]*EN)",),
            )
            conn.execute(
                """
                UPDATE fixed_rules
                SET pattern = ?, target_name = NULL
                WHERE name = '字幕轨名称含简日双语' AND pattern = ?
                """,
                (
                    r"(简日|日简|简体.*日|日.*简体|CHS[\s._&-]*JAP|JAP[\s._&-]*CHS|SC[\s._&-]*JP|JP[\s._&-]*SC)",
                    r"(简日|日简|CHS[\s._&-]*JAP|JAP[\s._&-]*CHS|SC[\s._&-]*JP|JP[\s._&-]*SC)",
                ),
            )
            conn.execute(
                """
                UPDATE fixed_rules
                SET pattern = ?, target_name = NULL
                WHERE name = '字幕轨名称含繁日双语' AND pattern = ?
                """,
                (
                    r"(繁日|日繁|繁体.*日|繁體.*日|日.*繁体|日.*繁體|CHT[\s._&-]*JAP|JAP[\s._&-]*CHT|TC[\s._&-]*JP|JP[\s._&-]*TC)",
                    r"(繁日|日繁|CHT[\s._&-]*JAP|JAP[\s._&-]*CHT|TC[\s._&-]*JP|JP[\s._&-]*TC)",
                ),
            )

    def _seed_defaults(self) -> None:
        now = utc_now()
        with self.connect() as conn:
            for k, v in DEFAULT_SETTINGS.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (k, json.dumps(v, ensure_ascii=False)),
                )

            rule_count = conn.execute("SELECT COUNT(*) FROM fixed_rules").fetchone()[0]
            if rule_count == 0:
                for rule in DEFAULT_FIXED_RULES:
                    actions = rule.get("actions") or []
                    conn.execute(
                        """
                        INSERT INTO fixed_rules (
                            name, enabled, priority, track_type, match_field, match_mode,
                            pattern, case_sensitive, target_language, target_language_ietf,
                            target_name, set_default, set_forced, actions_json, auto_approve, notes,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            rule["name"],
                            int(rule["enabled"]),
                            rule["priority"],
                            rule["track_type"],
                            rule["match_field"],
                            rule["match_mode"],
                            rule["pattern"],
                            int(rule["case_sensitive"]),
                            rule.get("target_language", ""),
                            rule.get("target_language_ietf", ""),
                            rule.get("target_name"),
                            None if rule.get("set_default") is None else int(rule["set_default"]),
                            None if rule.get("set_forced") is None else int(rule["set_forced"]),
                            json.dumps(actions, ensure_ascii=False),
                            int(rule["auto_approve"]),
                            rule["notes"],
                            now,
                            now,
                        ),
                    )

            profile_count = conn.execute("SELECT COUNT(*) FROM prompt_profiles").fetchone()[0]
            if profile_count == 0:
                for prof in DEFAULT_PROMPT_PROFILES:
                    conn.execute(
                        """
                        INSERT INTO prompt_profiles (
                            name, description, prompt_text, is_default, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            prof["name"],
                            prof["description"],
                            prof["prompt_text"],
                            int(prof["is_default"]),
                            now,
                            now,
                        ),
                    )

    # ---------------- Settings ----------------
    def get_settings(self) -> Dict[str, Any]:
        result = dict(DEFAULT_SETTINGS)
        with self.connect() as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            for row in rows:
                try:
                    result[row["key"]] = json.loads(row["value"])
                except json.JSONDecodeError:
                    result[row["key"]] = row["value"]
        return result

    def update_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self.connect() as conn:
            for k, v in updates.items():
                if v is None:
                    continue
                conn.execute(
                    """
                    INSERT INTO settings (key, value) VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (k, json.dumps(v, ensure_ascii=False)),
                )
        return self.get_settings()

    # ---------------- Fixed Rules ----------------
    @staticmethod
    def _row_to_rule(row: sqlite3.Row) -> Dict[str, Any]:
        raw_actions = json.loads(row["actions_json"] or "[]")
        if not raw_actions and row["target_language"]:
            default_sel = (
                "a*"
                if row["track_type"] == "audio"
                else "s*"
                if row["track_type"] == "subtitles"
                else "*"
            )
            raw_actions = [
                {
                    "selector": default_sel,
                    "language": row["target_language"],
                    "language_ietf": row["target_language_ietf"],
                    "name": row["target_name"],
                    "set_default": None if row["set_default"] is None else bool(row["set_default"]),
                    "set_forced": None if row["set_forced"] is None else bool(row["set_forced"]),
                }
            ]
        return {
            "id": row["id"],
            "name": row["name"],
            "enabled": bool(row["enabled"]),
            "priority": row["priority"],
            "track_type": row["track_type"],
            "match_field": row["match_field"],
            "match_mode": row["match_mode"],
            "pattern": row["pattern"],
            "case_sensitive": bool(row["case_sensitive"]),
            "target_language": row["target_language"],
            "target_language_ietf": row["target_language_ietf"],
            "target_name": row["target_name"],
            "set_default": None if row["set_default"] is None else bool(row["set_default"]),
            "set_forced": None if row["set_forced"] is None else bool(row["set_forced"]),
            "actions": raw_actions,
            "auto_approve": bool(row["auto_approve"]),
            "notes": row["notes"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_fixed_rules(self, enabled_only: bool = False) -> List[Dict[str, Any]]:
        sql = "SELECT * FROM fixed_rules"
        if enabled_only:
            sql += " WHERE enabled = 1"
        sql += " ORDER BY priority ASC, id ASC"
        with self.connect() as conn:
            rows = conn.execute(sql).fetchall()
        return [self._row_to_rule(r) for r in rows]

    def get_fixed_rule(self, rule_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM fixed_rules WHERE id = ?", (rule_id,)).fetchone()
        return self._row_to_rule(row) if row else None

    def create_fixed_rule(self, data: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now()
        actions = data.get("actions") or []
        first_action = actions[0] if actions else {}
        target_lang = data.get("target_language") or first_action.get("language", "")
        target_ietf = data.get("target_language_ietf") or first_action.get("language_ietf", "")
        target_name = data.get("target_name") if data.get("target_name") is not None else first_action.get("name")
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO fixed_rules (
                    name, enabled, priority, track_type, match_field, match_mode,
                    pattern, case_sensitive, target_language, target_language_ietf,
                    target_name, set_default, set_forced, actions_json, auto_approve, notes,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["name"],
                    int(data.get("enabled", True)),
                    data.get("priority", 100),
                    data.get("track_type", "all"),
                    data.get("match_field", "file_name"),
                    data.get("match_mode", "contains"),
                    data["pattern"],
                    int(data.get("case_sensitive", False)),
                    target_lang,
                    target_ietf,
                    target_name,
                    None if data.get("set_default") is None else int(data["set_default"]),
                    None if data.get("set_forced") is None else int(data["set_forced"]),
                    json.dumps(actions, ensure_ascii=False),
                    int(data.get("auto_approve", True)),
                    data.get("notes", ""),
                    now,
                    now,
                ),
            )
            rule_id = cur.lastrowid
        return self.get_fixed_rule(int(rule_id))  # type: ignore[return-value]

    def update_fixed_rule(self, rule_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        existing = self.get_fixed_rule(rule_id)
        if not existing:
            return None
        merged = {**existing, **updates}
        actions = merged.get("actions") or []
        if "actions" in updates and actions:
            first_action = actions[0]
            merged["target_language"] = first_action.get("language", merged.get("target_language", ""))
            merged["target_language_ietf"] = first_action.get("language_ietf", merged.get("target_language_ietf", ""))
            merged["target_name"] = first_action.get("name")
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE fixed_rules SET
                    name = ?, enabled = ?, priority = ?, track_type = ?, match_field = ?,
                    match_mode = ?, pattern = ?, case_sensitive = ?, target_language = ?,
                    target_language_ietf = ?, target_name = ?, set_default = ?, set_forced = ?,
                    actions_json = ?, auto_approve = ?, notes = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    merged["name"],
                    int(merged["enabled"]),
                    merged["priority"],
                    merged["track_type"],
                    merged["match_field"],
                    merged["match_mode"],
                    merged["pattern"],
                    int(merged["case_sensitive"]),
                    merged["target_language"],
                    merged["target_language_ietf"],
                    merged["target_name"],
                    None if merged["set_default"] is None else int(merged["set_default"]),
                    None if merged["set_forced"] is None else int(merged["set_forced"]),
                    json.dumps(actions, ensure_ascii=False),
                    int(merged["auto_approve"]),
                    merged["notes"],
                    now,
                    rule_id,
                ),
            )
        return self.get_fixed_rule(rule_id)

    def delete_fixed_rule(self, rule_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM fixed_rules WHERE id = ?", (rule_id,))
            return cur.rowcount > 0

    def reset_default_fixed_rules(self) -> List[Dict[str, Any]]:
        now = utc_now()
        with self.connect() as conn:
            conn.execute("DELETE FROM fixed_rules")
            for rule in DEFAULT_FIXED_RULES:
                actions = rule.get("actions") or []
                conn.execute(
                    """
                    INSERT INTO fixed_rules (
                        name, enabled, priority, track_type, match_field, match_mode,
                        pattern, case_sensitive, target_language, target_language_ietf,
                        target_name, set_default, set_forced, actions_json, auto_approve, notes,
                        created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rule["name"],
                        int(rule["enabled"]),
                        rule["priority"],
                        rule["track_type"],
                        rule["match_field"],
                        rule["match_mode"],
                        rule["pattern"],
                        int(rule["case_sensitive"]),
                        rule.get("target_language", ""),
                        rule.get("target_language_ietf", ""),
                        rule.get("target_name"),
                        None if rule.get("set_default") is None else int(rule["set_default"]),
                        None if rule.get("set_forced") is None else int(rule["set_forced"]),
                        json.dumps(actions, ensure_ascii=False),
                        int(rule["auto_approve"]),
                        rule["notes"],
                        now,
                        now,
                    ),
                )
        return self.list_fixed_rules()

    # ---------------- Prompt Profiles ----------------
    @staticmethod
    def _row_to_profile(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "description": row["description"],
            "prompt_text": row["prompt_text"],
            "is_default": bool(row["is_default"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_prompt_profiles(self) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM prompt_profiles ORDER BY is_default DESC, id ASC"
            ).fetchall()
        return [self._row_to_profile(r) for r in rows]

    def get_prompt_profile(self, profile_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM prompt_profiles WHERE id = ?", (profile_id,)
            ).fetchone()
        return self._row_to_profile(row) if row else None

    def get_default_prompt_profile(self) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM prompt_profiles ORDER BY is_default DESC, id ASC LIMIT 1"
            ).fetchone()
        return self._row_to_profile(row) if row else None

    def create_prompt_profile(self, data: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now()
        with self.connect() as conn:
            if data.get("is_default"):
                conn.execute("UPDATE prompt_profiles SET is_default = 0")
            cur = conn.execute(
                """
                INSERT INTO prompt_profiles (name, description, prompt_text, is_default, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    data["name"],
                    data.get("description", ""),
                    data["prompt_text"],
                    int(bool(data.get("is_default", False))),
                    now,
                    now,
                ),
            )
            pid = cur.lastrowid
        return self.get_prompt_profile(int(pid))  # type: ignore[return-value]

    def update_prompt_profile(self, profile_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        existing = self.get_prompt_profile(profile_id)
        if not existing:
            return None
        merged = {**existing, **{k: v for k, v in updates.items() if v is not None}}
        now = utc_now()
        with self.connect() as conn:
            if updates.get("is_default"):
                conn.execute("UPDATE prompt_profiles SET is_default = 0")
            conn.execute(
                """
                UPDATE prompt_profiles
                SET name = ?, description = ?, prompt_text = ?, is_default = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    merged["name"],
                    merged["description"],
                    merged["prompt_text"],
                    int(bool(merged["is_default"])),
                    now,
                    profile_id,
                ),
            )
        return self.get_prompt_profile(profile_id)

    def delete_prompt_profile(self, profile_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM prompt_profiles WHERE id = ?", (profile_id,))
            return cur.rowcount > 0

    # ---------------- Tasks & Proposals ----------------
    def create_task(self, task_id: str, options: Dict[str, Any]) -> Dict[str, Any]:
        now = utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO tasks (id, status, options_json, logs_json, created_at, updated_at)
                VALUES (?, 'queued', ?, '[]', ?, ?)
                """,
                (task_id, json.dumps(options, ensure_ascii=False), now, now),
            )
        return self.get_task_summary(task_id)  # type: ignore[return-value]

    def update_task(self, task_id: str, **fields: Any) -> None:
        if not fields:
            return
        fields["updated_at"] = utc_now()
        cols = ", ".join(f"{k} = ?" for k in fields.keys())
        vals = list(fields.values()) + [task_id]
        with self.connect() as conn:
            conn.execute(f"UPDATE tasks SET {cols} WHERE id = ?", vals)

    def append_task_log(self, task_id: str, message: str, level: str = "info") -> None:
        entry = {"ts": utc_now(), "level": level, "message": message}
        with self.connect() as conn:
            row = conn.execute("SELECT logs_json FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if not row:
                return
            logs = json.loads(row["logs_json"] or "[]")
            logs.append(entry)
            if len(logs) > 300:
                logs = logs[-300:]
            conn.execute(
                "UPDATE tasks SET logs_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(logs, ensure_ascii=False), utc_now(), task_id),
            )

    def list_tasks(self, limit: int = 30) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._row_to_task_summary(r) for r in rows]

    @staticmethod
    def _row_to_task_summary(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "status": row["status"],
            "options": json.loads(row["options_json"] or "{}"),
            "total_files": row["total_files"],
            "processed_files": row["processed_files"],
            "matched_files": row["matched_files"],
            "total_proposals": row["total_proposals"],
            "applied_count": row["applied_count"],
            "error_message": row["error_message"],
            "logs": json.loads(row["logs_json"] or "[]"),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_task_summary(self, task_id: str) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        return self._row_to_task_summary(row) if row else None

    def delete_task(self, task_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
            return cur.rowcount > 0

    def add_task_file(self, task_id: str, data: Dict[str, Any]) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO task_files (
                    task_id, file_path, file_name, file_size, nlink, is_hardlink,
                    nfo_summary, tracks_json, status, error_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    data["file_path"],
                    data["file_name"],
                    data.get("file_size", 0),
                    data.get("nlink", 1),
                    int(bool(data.get("is_hardlink", False))),
                    data.get("nfo_summary", ""),
                    json.dumps(data.get("tracks", []), ensure_ascii=False),
                    data.get("status", "analyzed"),
                    data.get("error_message", ""),
                ),
            )
            return int(cur.lastrowid)

    def add_proposal(self, data: Dict[str, Any]) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO proposals (
                    task_id, task_file_id, file_path, track_id, track_number, track_uid,
                    track_type, track_short_ref, codec, orig_language, orig_language_ietf, orig_name,
                    orig_default, orig_forced, sample_text, source, rule_name, confidence,
                    reason, proposed_language, proposed_language_ietf, proposed_name,
                    proposed_default, proposed_forced, approved, apply_status, apply_message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["task_id"],
                    data["task_file_id"],
                    data["file_path"],
                    data["track_id"],
                    data["track_number"],
                    data.get("track_uid"),
                    data["track_type"],
                    data.get("track_short_ref", ""),
                    data.get("codec", ""),
                    data.get("orig_language", "und"),
                    data.get("orig_language_ietf", ""),
                    data.get("orig_name", ""),
                    int(bool(data.get("orig_default", False))),
                    int(bool(data.get("orig_forced", False))),
                    data.get("sample_text", ""),
                    data.get("source", "manual"),
                    data.get("rule_name", ""),
                    data.get("confidence", "low"),
                    data.get("reason", ""),
                    data.get("proposed_language", ""),
                    data.get("proposed_language_ietf", ""),
                    data.get("proposed_name"),
                    None if data.get("proposed_default") is None else int(bool(data["proposed_default"])),
                    None if data.get("proposed_forced") is None else int(bool(data["proposed_forced"])),
                    int(bool(data.get("approved", False))),
                    data.get("apply_status", "pending"),
                    data.get("apply_message", ""),
                ),
            )
            return int(cur.lastrowid)

    @staticmethod
    def _row_to_proposal(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "task_id": row["task_id"],
            "task_file_id": row["task_file_id"],
            "file_path": row["file_path"],
            "track_id": row["track_id"],
            "track_number": row["track_number"],
            "track_uid": row["track_uid"],
            "track_type": row["track_type"],
            "track_short_ref": row["track_short_ref"],
            "codec": row["codec"],
            "orig_language": row["orig_language"],
            "orig_language_ietf": row["orig_language_ietf"],
            "orig_name": row["orig_name"],
            "orig_default": bool(row["orig_default"]),
            "orig_forced": bool(row["orig_forced"]),
            "sample_text": row["sample_text"],
            "source": row["source"],
            "rule_name": row["rule_name"],
            "confidence": row["confidence"],
            "reason": row["reason"],
            "proposed_language": row["proposed_language"],
            "proposed_language_ietf": row["proposed_language_ietf"],
            "proposed_name": row["proposed_name"],
            "proposed_default": None if row["proposed_default"] is None else bool(row["proposed_default"]),
            "proposed_forced": None if row["proposed_forced"] is None else bool(row["proposed_forced"]),
            "approved": bool(row["approved"]),
            "apply_status": row["apply_status"],
            "apply_message": row["apply_message"],
        }

    def get_task_detail(self, task_id: str) -> Optional[Dict[str, Any]]:
        summary = self.get_task_summary(task_id)
        if not summary:
            return None
        with self.connect() as conn:
            file_rows = conn.execute(
                "SELECT * FROM task_files WHERE task_id = ? ORDER BY file_path ASC",
                (task_id,),
            ).fetchall()
            prop_rows = conn.execute(
                "SELECT * FROM proposals WHERE task_id = ? ORDER BY task_file_id ASC, track_number ASC",
                (task_id,),
            ).fetchall()

        props_by_file: Dict[int, List[Dict[str, Any]]] = {}
        for pr in prop_rows:
            item = self._row_to_proposal(pr)
            props_by_file.setdefault(item["task_file_id"], []).append(item)

        files: List[Dict[str, Any]] = []
        for fr in file_rows:
            files.append(
                {
                    "id": fr["id"],
                    "file_path": fr["file_path"],
                    "file_name": fr["file_name"],
                    "file_size": fr["file_size"],
                    "nlink": fr["nlink"],
                    "is_hardlink": bool(fr["is_hardlink"]),
                    "nfo_summary": fr["nfo_summary"],
                    "tracks": json.loads(fr["tracks_json"] or "[]"),
                    "status": fr["status"],
                    "error_message": fr["error_message"],
                    "proposals": props_by_file.get(fr["id"], []),
                }
            )
        summary["files"] = files
        return summary

    def get_proposal(self, proposal_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
        return self._row_to_proposal(row) if row else None

    def update_proposal(self, proposal_id: int, updates: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        existing = self.get_proposal(proposal_id)
        if not existing:
            return None
        merged = dict(existing)
        edited_fields = False
        for key in (
            "proposed_language",
            "proposed_language_ietf",
            "proposed_name",
            "proposed_default",
            "proposed_forced",
        ):
            if key in updates:
                merged[key] = updates[key]
                edited_fields = True
        if "approved" in updates and updates["approved"] is not None:
            merged["approved"] = bool(updates["approved"])
        if edited_fields:
            merged["source"] = "manual"
            if not merged["reason"]:
                merged["reason"] = "人工手动设置"
        if "apply_status" in updates:
            merged["apply_status"] = updates["apply_status"]
        if "apply_message" in updates:
            merged["apply_message"] = updates["apply_message"]

        with self.connect() as conn:
            conn.execute(
                """
                UPDATE proposals SET
                    proposed_language = ?, proposed_language_ietf = ?, proposed_name = ?,
                    proposed_default = ?, proposed_forced = ?, approved = ?,
                    source = ?, reason = ?, apply_status = ?, apply_message = ?
                WHERE id = ?
                """,
                (
                    merged["proposed_language"],
                    merged["proposed_language_ietf"],
                    merged["proposed_name"],
                    None if merged["proposed_default"] is None else int(bool(merged["proposed_default"])),
                    None if merged["proposed_forced"] is None else int(bool(merged["proposed_forced"])),
                    int(bool(merged["approved"])),
                    merged["source"],
                    merged["reason"],
                    merged["apply_status"],
                    merged["apply_message"],
                    proposal_id,
                ),
            )
        return self.get_proposal(proposal_id)

    def batch_approve_proposals(self, task_id: str, mode: str) -> int:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT p.id, p.confidence, p.source, p.track_type, p.proposed_language,
                       p.apply_status, tf.is_hardlink
                FROM proposals p
                JOIN task_files tf ON tf.id = p.task_file_id
                WHERE p.task_id = ?
                """,
                (task_id,),
            ).fetchall()

            updated = 0
            for r in rows:
                if r["apply_status"] == "applied":
                    continue
                has_lang = bool((r["proposed_language"] or "").strip())
                if mode == "select_all":
                    approved = 1 if has_lang else 0
                elif mode == "deselect_all":
                    approved = 0
                elif mode == "select_high_confidence":
                    # 保护策略：非固定规则命中的音轨不自动全选，提醒人工复核
                    is_audio_ai = r["track_type"] == "audio" and r["source"] != "fixed_rule"
                    approved = (
                        1
                        if (has_lang and r["confidence"] == "high" and not is_audio_ai and not r["is_hardlink"])
                        else 0
                    )
                elif mode == "select_fixed_rules":
                    approved = 1 if (has_lang and r["source"] == "fixed_rule" and not r["is_hardlink"]) else 0
                elif mode == "select_subtitles_only":
                    approved = 1 if (has_lang and r["track_type"] == "subtitles" and not r["is_hardlink"]) else 0
                else:
                    continue

                conn.execute("UPDATE proposals SET approved = ? WHERE id = ?", (approved, r["id"]))
                updated += 1
            return updated

    # ---------------- History & Rollback ----------------
    def add_history_record(self, data: Dict[str, Any]) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO history_records (
                    batch_id, task_id, file_path, file_name, command_json,
                    before_snapshot_json, after_changes_json, broke_hardlink,
                    status, error_message, applied_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data["batch_id"],
                    data["task_id"],
                    data["file_path"],
                    data["file_name"],
                    json.dumps(data["command"], ensure_ascii=False),
                    json.dumps(data["before_snapshot"], ensure_ascii=False),
                    json.dumps(data["after_changes"], ensure_ascii=False),
                    int(bool(data.get("broke_hardlink", False))),
                    data.get("status", "applied"),
                    data.get("error_message", ""),
                    utc_now(),
                ),
            )
            return int(cur.lastrowid)

    @staticmethod
    def _row_to_history(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": row["id"],
            "batch_id": row["batch_id"],
            "task_id": row["task_id"],
            "file_path": row["file_path"],
            "file_name": row["file_name"],
            "command": json.loads(row["command_json"] or "[]"),
            "before_snapshot": json.loads(row["before_snapshot_json"] or "[]"),
            "after_changes": json.loads(row["after_changes_json"] or "[]"),
            "broke_hardlink": bool(row["broke_hardlink"]),
            "status": row["status"],
            "error_message": row["error_message"],
            "applied_at": row["applied_at"],
            "rolled_back_at": row["rolled_back_at"],
        }

    def list_history(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM history_records ORDER BY applied_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [self._row_to_history(r) for r in rows]

    def get_history_record(self, record_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM history_records WHERE id = ?", (record_id,)).fetchone()
        return self._row_to_history(row) if row else None

    def mark_history_rolled_back(self, record_id: int, status: str = "rolled_back", error: str = "") -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE history_records
                SET status = ?, error_message = ?, rolled_back_at = ?
                WHERE id = ?
                """,
                (status, error, utc_now(), record_id),
            )
