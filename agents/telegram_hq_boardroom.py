#!/usr/bin/env python3
"""
AIRA Studio OS v33.2 — Telegram Supergroup Topics HQ Boardroom Gateway
======================================================================
Routes messages strictly across 4 Supergroup Topics so Arpit gets zero spam:
  - #alerts-major   (Unmuted) : ONLY major 1-tap approvals & urgent watchdog alerts
  - #daily-briefing (Unmuted) : 1 crisp daily empire summary
  - #sensei-upgrades(Unmuted) : Sensei daily Draft PR cards with 1-Tap buttons
  - #war-room-logs  (Muted)   : Minor auto-fixes, retries, quota rotations

Supports live commands (/status, /pause, /resume, /render <topic>, /approve <id>,
/reject <id>) and Inline Keyboard 1-Tap callbacks (approve:<id>, vault:<id>, reject:<id>).
"""
from __future__ import annotations

import json
import os
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from agents.rinnsal_sqlite_memory import AiraSQLiteMemory

TOPIC_ENV_MAP: Dict[str, str] = {
    "alerts-major": "TG_TOPIC_ALERTS_MAJOR",
    "daily-briefing": "TG_TOPIC_DAILY_BRIEF",
    "sensei-upgrades": "TG_TOPIC_SENSEI",
    "war-room-logs": "TG_TOPIC_WAR_ROOM",
}


class TelegramHQBoardroom:
    def __init__(
        self,
        memory: Optional[AiraSQLiteMemory] = None,
        bot_token: Optional[str] = None,
        chat_id: Optional[str] = None,
        topic_ids: Optional[Dict[str, int]] = None,
        transport: Optional[Callable[[str, Dict[str, Any]], Tuple[int, str]]] = None,
    ) -> None:
        self.memory = memory or AiraSQLiteMemory()
        self.bot_token = (bot_token if bot_token is not None else os.environ.get("TELEGRAM_BOT_TOKEN", "")).strip()
        self.chat_id = (chat_id if chat_id is not None else os.environ.get("TELEGRAM_HQ_CHAT_ID", "")).strip()
        self.topic_ids = topic_ids or self._load_topic_ids_from_env()
        self.transport = transport or self._default_post

    @staticmethod
    def _load_topic_ids_from_env() -> Dict[str, int]:
        out: Dict[str, int] = {}
        for name, env_k in TOPIC_ENV_MAP.items():
            raw = os.environ.get(env_k, "").strip()
            if raw.isdigit():
                out[name] = int(raw)
        return out

    @staticmethod
    def _default_post(url: str, payload: Dict[str, Any]) -> Tuple[int, str]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return int(resp.status), resp.read().decode("utf-8", errors="replace")
        except Exception as exc:
            return 599, str(exc)

    def send_to_topic(
        self,
        topic: str,
        text: str,
        reply_markup: Optional[Dict[str, Any]] = None,
        silent: Optional[bool] = None,
    ) -> Dict[str, Any]:
        topic_clean = topic.lstrip("#").strip().lower()
        is_silent = (topic_clean == "war-room-logs") if silent is None else bool(silent)
        payload: Dict[str, Any] = {
            "chat_id": self.chat_id,
            "text": text[:3900],
            "parse_mode": "HTML",
            "disable_notification": is_silent,
        }
        if topic_clean in self.topic_ids:
            payload["message_thread_id"] = self.topic_ids[topic_clean]
        if reply_markup:
            payload["reply_markup"] = reply_markup

        if not self.bot_token or not self.chat_id:
            return {"ok": False, "dry_run": True, "topic": topic_clean, "payload": payload}

        url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
        status, body = self.transport(url, payload)
        return {"ok": status == 200, "status": status, "topic": topic_clean, "silent": is_silent, "body": body[:200]}

    def post_major_approval_card(
        self,
        approval_id: str,
        title: str,
        summary: str,
        topic: str = "alerts-major",
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Persist approval in SQLite and send 1-Tap Inline Keyboard card."""
        self.memory.create_approval(approval_id, topic, title, payload or {"summary": summary})
        kb = {
            "inline_keyboard": [
                [
                    {"text": "✅ 1-Tap Approve", "callback_data": f"approve:{approval_id}"},
                    {"text": "📦 Vault Only", "callback_data": f"vault:{approval_id}"},
                    {"text": "❌ Reject", "callback_data": f"reject:{approval_id}"},
                ]
            ]
        }
        msg = f"<b>{title}</b>\n\n{summary}\n\nID: <code>{approval_id}</code>"
        return self.send_to_topic(topic, msg, reply_markup=kb, silent=False)

    def post_daily_briefing(self, stats: Dict[str, Any]) -> Dict[str, Any]:
        text = (
            "<b>AIRA HQ Daily Briefing</b>\n"
            f"• Videos Rendered: <b>{stats.get('rendered', 0)}</b> | Uploaded: <b>{stats.get('uploaded', 0)}</b>\n"
            f"• Council Avg Score: <b>{stats.get('avg_score', 0)}/10</b>\n"
            f"• Butterfly Fresh Leads: <b>{stats.get('leads', 0)}</b>\n"
            f"• Pending Major Approvals: <b>{len(self.memory.list_approvals('PENDING'))}</b>"
        )
        return self.send_to_topic("daily-briefing", text, silent=False)

    def log_minor_event(self, agent: str, detail: str) -> Dict[str, Any]:
        """Always muted -> #war-room-logs (never pings Arpit)."""
        return self.send_to_topic("war-room-logs", f"[{agent}] {detail}", silent=True)

    def handle_command(self, text: str) -> Dict[str, Any]:
        """Handle /status, /pause, /resume, /render <topic>, /approve <id>, /reject <id>."""
        raw = (text or "").strip()
        if not raw.startswith("/"):
            return {"ok": False, "reply": "Not a command."}
        parts = raw.split(maxsplit=1)
        cmd = parts[0].lower().split("@")[0]
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd == "/pause":
            self.memory.set_fact("system", "studio_paused", True)
            return {"ok": True, "action": "PAUSED", "reply": "Studio paused cleanly. Zero renders/uploads until /resume."}
        if cmd == "/resume":
            self.memory.set_fact("system", "studio_paused", False)
            return {"ok": True, "action": "RESUMED", "reply": "Studio resumed. Normal autopilot active."}
        if cmd == "/status":
            paused = self.memory.get_fact("system", "studio_paused", False)
            pend = len(self.memory.list_approvals("PENDING"))
            qlen = len(self.memory.list_render_queue("QUEUED"))
            return {
                "ok": True,
                "action": "STATUS",
                "paused": paused,
                "pending_approvals": pend,
                "queued_renders": qlen,
                "reply": f"Paused={paused} | Pending Approvals={pend} | Queued Renders={qlen}",
            }
        if cmd == "/render":
            if not arg:
                return {"ok": False, "reply": "Usage: /render <topic>"}
            jid = self.memory.enqueue_render(arg)
            return {"ok": True, "action": "QUEUED_RENDER", "job_id": jid, "reply": f"Queued render #{jid}: {arg}"}
        if cmd in {"/approve", "/reject", "/vault"}:
            if not arg:
                return {"ok": False, "reply": f"Usage: {cmd} <approval_id>"}
            status_map = {"/approve": "APPROVED", "/reject": "REJECTED", "/vault": "VAULTED"}
            res = self.memory.resolve_approval(arg, status_map[cmd])
            if not res:
                return {"ok": False, "reply": f"Approval ID not found: {arg}"}
            return {"ok": True, "action": status_map[cmd], "approval": res, "reply": f"{arg} -> {status_map[cmd]}"}
        return {"ok": False, "reply": f"Unknown command: {cmd}"}

    def handle_callback(self, callback_data: str) -> Dict[str, Any]:
        """Handle 1-Tap Inline Keyboard button press (approve:<id> / vault:<id> / reject:<id>)."""
        if ":" not in (callback_data or ""):
            return {"ok": False, "reply": "Invalid callback payload"}
        act, aid = callback_data.split(":", 1)
        cmd_map = {"approve": "/approve", "vault": "/vault", "reject": "/reject"}
        if act not in cmd_map:
            return {"ok": False, "reply": f"Unknown action: {act}"}
        return self.handle_command(f"{cmd_map[act]} {aid}")
