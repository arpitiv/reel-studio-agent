#!/usr/bin/env python3
"""
AIRA Studio OS v33.2 — Zero-Dependency SQLite Memory & State Store (Echo / AIRA)
================================================================================
Inspired by ellmos-ai/rinnsal (pure Python stdlib SQLite memory + task queue).
Stores:
  - facts             : key-value runtime state (e.g., studio_paused, active_mode)
  - lessons           : permanent Zed Fault-Finder lessons so mistakes never repeat
  - pending_approvals : 1-Tap Telegram approval queue (PENDING/APPROVED/VAULTED/REJECTED)
  - render_queue      : /render <topic> jobs from Telegram HQ
  - seen_leads        : permanent hash table for Hunter 0% repeat Butterfly leads
"""
from __future__ import annotations

import datetime as dt
import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / "data" / "aira_hq_memory.db"


def _now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


class AiraSQLiteMemory:
    def __init__(self, db_path: Path | str = DEFAULT_DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _conn(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path))
        con.row_factory = sqlite3.Row
        return con

    def _init_schema(self) -> None:
        with self._conn() as con:
            con.executescript(
                """
                CREATE TABLE IF NOT EXISTS facts (
                    scope TEXT NOT NULL,
                    key TEXT NOT NULL,
                    value TEXT NOT NULL,
                    updated_utc TEXT NOT NULL,
                    PRIMARY KEY (scope, key)
                );
                CREATE TABLE IF NOT EXISTS lessons (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    agent TEXT NOT NULL,
                    fault TEXT NOT NULL,
                    fix TEXT NOT NULL,
                    severity TEXT NOT NULL DEFAULT 'medium',
                    created_utc TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pending_approvals (
                    approval_id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    title TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'PENDING',
                    created_utc TEXT NOT NULL,
                    updated_utc TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS render_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    topic TEXT NOT NULL,
                    channel_id TEXT NOT NULL DEFAULT 'default_yt',
                    status TEXT NOT NULL DEFAULT 'QUEUED',
                    created_utc TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS seen_leads (
                    lead_hash TEXT PRIMARY KEY,
                    source TEXT NOT NULL,
                    title TEXT NOT NULL,
                    created_utc TEXT NOT NULL
                );
                """
            )

    def set_fact(self, scope: str, key: str, value: Any) -> None:
        val_str = json.dumps(value) if not isinstance(value, str) else value
        with self._conn() as con:
            con.execute(
                "INSERT INTO facts(scope, key, value, updated_utc) VALUES(?,?,?,?) "
                "ON CONFLICT(scope, key) DO UPDATE SET value=excluded.value, updated_utc=excluded.updated_utc",
                (scope, key, val_str, _now_utc()),
            )

    def get_fact(self, scope: str, key: str, default: Any = None) -> Any:
        with self._conn() as con:
            row = con.execute("SELECT value FROM facts WHERE scope=? AND key=?", (scope, key)).fetchone()
        if not row:
            return default
        raw = row["value"]
        try:
            return json.loads(raw)
        except Exception:
            return raw

    def add_lesson(self, agent: str, fault: str, fix: str, severity: str = "medium") -> int:
        with self._conn() as con:
            cur = con.execute(
                "INSERT INTO lessons(agent, fault, fix, severity, created_utc) VALUES(?,?,?,?,?)",
                (agent, fault, fix, severity, _now_utc()),
            )
            return int(cur.lastrowid or 0)

    def recent_lessons(self, limit: int = 8) -> List[Dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute(
                "SELECT id, agent, fault, fix, severity, created_utc FROM lessons ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def brief_context(self, max_lessons: int = 6) -> str:
        """Compact rolling memory string (70% token saver for prompts)."""
        paused = self.get_fact("system", "studio_paused", False)
        pending = len(self.list_approvals(status="PENDING"))
        lines = [f"Studio Paused: {paused} | Pending Major Approvals: {pending}"]
        for ls in self.recent_lessons(max_lessons):
            lines.append(f"- [{ls['agent']}] {ls['fault']} -> FIX: {ls['fix']}")
        return "\n".join(lines)

    def create_approval(self, approval_id: str, topic: str, title: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        now = _now_utc()
        with self._conn() as con:
            con.execute(
                "INSERT OR REPLACE INTO pending_approvals(approval_id, topic, title, payload_json, status, created_utc, updated_utc) "
                "VALUES(?,?,?,?, 'PENDING', ?, ?)",
                (approval_id, topic, title, json.dumps(payload, ensure_ascii=False), now, now),
            )
        return {"approval_id": approval_id, "topic": topic, "title": title, "status": "PENDING"}

    def resolve_approval(self, approval_id: str, new_status: str) -> Optional[Dict[str, Any]]:
        st = new_status.upper()
        if st not in {"APPROVED", "VAULTED", "REJECTED"}:
            return None
        with self._conn() as con:
            cur = con.execute(
                "UPDATE pending_approvals SET status=?, updated_utc=? WHERE approval_id=?",
                (st, _now_utc(), approval_id),
            )
            if cur.rowcount == 0:
                return None
            row = con.execute("SELECT * FROM pending_approvals WHERE approval_id=?", (approval_id,)).fetchone()
        return dict(row) if row else None

    def list_approvals(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._conn() as con:
            if status:
                rows = con.execute(
                    "SELECT * FROM pending_approvals WHERE status=? ORDER BY created_utc DESC", (status,)
                ).fetchall()
            else:
                rows = con.execute("SELECT * FROM pending_approvals ORDER BY created_utc DESC").fetchall()
        return [dict(r) for r in rows]

    def enqueue_render(self, topic: str, channel_id: str = "default_yt") -> int:
        with self._conn() as con:
            cur = con.execute(
                "INSERT INTO render_queue(topic, channel_id, status, created_utc) VALUES(?, ?, 'QUEUED', ?)",
                (topic.strip(), channel_id, _now_utc()),
            )
            return int(cur.lastrowid or 0)

    def list_render_queue(self, status: str = "QUEUED") -> List[Dict[str, Any]]:
        with self._conn() as con:
            rows = con.execute(
                "SELECT * FROM render_queue WHERE status=? ORDER BY id ASC", (status,)
            ).fetchall()
        return [dict(r) for r in rows]

    def mark_lead_seen(self, lead_hash: str, source: str, title: str) -> bool:
        """Return True if brand-new lead; False if already seen (0% repeat lock)."""
        with self._conn() as con:
            try:
                con.execute(
                    "INSERT INTO seen_leads(lead_hash, source, title, created_utc) VALUES(?,?,?,?)",
                    (lead_hash, source, title[:200], _now_utc()),
                )
                return True
            except sqlite3.IntegrityError:
                return False
