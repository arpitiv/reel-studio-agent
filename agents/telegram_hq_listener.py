#!/usr/bin/env python3
"""
AIRA Studio OS v35.1 — Live Telegram 1-Tap Button & Slash-Command Listener
==========================================================================
Zero-server, ₹0/month GitHub Actions poller for Arpit's AIRA Studio HQ group.
Processes:
  1. Inline Keyboard 1-Tap callbacks: approve:<id>, vault:<id>, reject:<id>
  2. Live HQ slash commands: /status, /pause, /resume, /render <topic>, /help

Security:
  - Strictly validates chat_id == TELEGRAM_HQ_CHAT_ID (ignores all outside chats).
  - Tracks last processed Telegram update_id in data/telegram_offset.json (0% duplicates).
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OFFSET_PATH = ROOT_DIR / "data" / "telegram_offset.json"
DEFAULT_CONFIG_PATH = ROOT_DIR / "studio-config.json"
DEFAULT_HISTORY_PATH = ROOT_DIR / "data" / "history.json"
DEFAULT_APPROVED_UPGRADES_PATH = ROOT_DIR / "data" / "approved_upgrades.json"
DEFAULT_LEADS_TARGET_PATH = ROOT_DIR / "data" / "hunter_leads_target.json"

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from agents.rinnsal_sqlite_memory import AiraSQLiteMemory
from agents.telegram_hq_boardroom import TelegramHQBoardroom


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _default_tg_call(url: str, payload: Optional[Dict[str, Any]] = None) -> Tuple[int, str]:
    headers = {"Content-Type": "application/json", "User-Agent": "AIRA-Studio-OS/35.1"}
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return int(resp.status), resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace") if exc.fp else str(exc)
        return int(exc.code), body
    except Exception as exc:
        return 599, str(exc)


class TelegramHQListener:
    def __init__(
        self,
        bot_token: Optional[str] = None,
        hq_chat_id: Optional[str] = None,
        offset_path: Path | str = DEFAULT_OFFSET_PATH,
        config_path: Path | str = DEFAULT_CONFIG_PATH,
        history_path: Path | str = DEFAULT_HISTORY_PATH,
        approved_upgrades_path: Path | str = DEFAULT_APPROVED_UPGRADES_PATH,
        leads_target_path: Path | str = DEFAULT_LEADS_TARGET_PATH,
        memory: Optional[AiraSQLiteMemory] = None,
        api_call: Optional[Callable[[str, Optional[Dict[str, Any]]], Tuple[int, str]]] = None,
    ) -> None:
        self.bot_token = (bot_token if bot_token is not None else os.environ.get("TELEGRAM_BOT_TOKEN", "")).strip()
        self.hq_chat_id = str(hq_chat_id if hq_chat_id is not None else os.environ.get("TELEGRAM_HQ_CHAT_ID", "")).strip()
        self.offset_path = Path(offset_path)
        self.config_path = Path(config_path)
        self.history_path = Path(history_path)
        self.approved_upgrades_path = Path(approved_upgrades_path)
        self.leads_target_path = Path(leads_target_path)
        self.memory = memory or AiraSQLiteMemory()
        self.api_call = api_call or _default_tg_call
        self.hq = TelegramHQBoardroom(
            memory=self.memory,
            bot_token=self.bot_token,
            chat_id=self.hq_chat_id,
            transport=lambda u, p: self.api_call(u, p),
        )

    def _tg(self, method: str, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if not self.bot_token:
            return {"ok": False, "error": "missing_bot_token"}
        url = f"https://api.telegram.org/bot{self.bot_token}/{method}"
        status, body = self.api_call(url, payload)
        try:
            parsed = json.loads(body)
        except Exception:
            parsed = {"ok": False, "raw": body[:200]}
        parsed["_http_status"] = status
        return parsed

    def _reply(self, text: str, thread_id: Optional[int] = None) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "chat_id": self.hq_chat_id,
            "text": text[:3900],
            "parse_mode": "HTML",
            "disable_notification": False,
        }
        if thread_id is not None:
            payload["message_thread_id"] = int(thread_id)
        return self._tg("sendMessage", payload)

    def _handle_callback_query(self, cq: Dict[str, Any]) -> Dict[str, Any]:
        cq_id = str(cq.get("id", ""))
        data = str(cq.get("data", "")).strip()
        msg = cq.get("message") or {}
        chat_id = str((msg.get("chat") or {}).get("id", "")).strip()
        thread_id = msg.get("message_thread_id")

        if self.hq_chat_id and chat_id != self.hq_chat_id:
            return {"ignored": True, "reason": "unauthorized_chat"}

        if ":" not in data:
            self._tg("answerCallbackQuery", {"callback_query_id": cq_id, "text": "Invalid action"})
            return {"ok": False, "reason": "invalid_callback"}

        act, aid = data.split(":", 1)
        act_low = act.lower().strip()
        aid_clean = aid.strip()

        status_map = {"approve": "APPROVED", "vault": "VAULTED", "reject": "REJECTED"}
        badge_map = {"approve": "✅ APPROVED", "vault": "📦 VAULTED ONLY", "reject": "❌ REJECTED"}
        if act_low not in status_map:
            self._tg("answerCallbackQuery", {"callback_query_id": cq_id, "text": "Unknown action"})
            return {"ok": False, "reason": "unknown_action"}

        # Ensure approval record exists in SQLite (in case created on a prior ephemeral runner)
        if not self.memory.resolve_approval(aid_clean, status_map[act_low]):
            self.memory.create_approval(aid_clean, "hq", aid_clean, {"source": "telegram_callback"})
            self.memory.resolve_approval(aid_clean, status_map[act_low])

        # Persist approved upgrades / overrides cleanly to JSON for git tracking
        upgrades = _load_json(self.approved_upgrades_path, {"decisions": []})
        upgrades.setdefault("decisions", []).append(
            {
                "approval_id": aid_clean,
                "decision": status_map[act_low],
                "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
            }
        )
        upgrades["decisions"] = upgrades["decisions"][-200:]
        _save_json(self.approved_upgrades_path, upgrades)

        badge = badge_map[act_low]
        self._tg("answerCallbackQuery", {"callback_query_id": cq_id, "text": f"{badge}: {aid_clean[:30]}"})
        self._reply(
            f"<b>{badge}</b>\nID: <code>{html.escape(aid_clean)}</code>\nSaved to AIRA HQ ledger.",
            thread_id=thread_id,
        )
        return {"ok": True, "type": "callback", "action": status_map[act_low], "approval_id": aid_clean}

    def _handle_message(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        chat_id = str((msg.get("chat") or {}).get("id", "")).strip()
        thread_id = msg.get("message_thread_id")
        text = str(msg.get("text") or "").strip()

        if not text.startswith("/"):
            return {"ignored": True, "reason": "not_a_command"}

        parts = text.split(maxsplit=1)
        cmd = parts[0].lower().split("@")[0]
        arg = parts[1].strip() if len(parts) > 1 else ""

        # Safe read-only /id helper works in any group where the bot is added (zero secrets needed)
        if cmd == "/id" and chat_id:
            reply_payload: Dict[str, Any] = {
                "chat_id": chat_id,
                "text": (
                    f"<b>Group Chat ID:</b> <code>{html.escape(chat_id)}</code>\n"
                    f"To route daily 30 Butterfly leads here (without touching GitHub Secrets), "
                    f"send this inside <b>AIRA Studio HQ</b>:\n"
                    f"<code>/setleads {html.escape(chat_id)}</code>"
                ),
                "parse_mode": "HTML",
            }
            if thread_id is not None:
                reply_payload["message_thread_id"] = int(thread_id)
            self._tg("sendMessage", reply_payload)
            return {"ok": True, "type": "command", "action": "CHAT_ID", "chat_id": chat_id}

        if self.hq_chat_id and chat_id != self.hq_chat_id:
            return {"ignored": True, "reason": "unauthorized_chat"}

        if cmd == "/pause":
            cfg = _load_json(self.config_path, {})
            cfg.setdefault("global", {})["pause_all_autopilot"] = True
            _save_json(self.config_path, cfg)
            self.memory.set_fact("system", "studio_paused", True)
            self._reply("⏸️ <b>AIRA Autopilot PAUSED</b>\nZero scheduled renders/uploads until you send <code>/resume</code>.", thread_id=thread_id)
            return {"ok": True, "type": "command", "action": "PAUSED"}

        if cmd == "/resume":
            cfg = _load_json(self.config_path, {})
            cfg.setdefault("global", {})["pause_all_autopilot"] = False
            _save_json(self.config_path, cfg)
            self.memory.set_fact("system", "studio_paused", False)
            self._reply("▶️ <b>AIRA Autopilot RESUMED</b>\nScheduled 16-Agent pipeline is active again.", thread_id=thread_id)
            return {"ok": True, "type": "command", "action": "RESUMED"}

        if cmd == "/status":
            cfg = _load_json(self.config_path, {})
            paused = bool(cfg.get("global", {}).get("pause_all_autopilot", False))
            today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
            reels = _load_json(self.history_path, {"reels": []}).get("reels", [])
            todays = [r for r in reels if str(r.get("timestamp", "")).startswith(today) and r.get("title") != "FAILED_RUN"]
            pend = len(self.memory.list_approvals("PENDING"))
            qlen = len(self.memory.list_render_queue("QUEUED"))
            state_str = "⏸️ PAUSED" if paused else "🟢 LIVE AUTOPILOT"
            self._reply(
                f"<b>AIRA Studio OS v35.1 Status</b>\n"
                f"• Engine: <b>{state_str}</b>\n"
                f"• Rendered Today (UTC): <b>{len(todays)}</b>\n"
                f"• Pending Major Approvals: <b>{pend}</b>\n"
                f"• Custom Render Queue: <b>{qlen}</b>",
                thread_id=thread_id,
            )
            return {"ok": True, "type": "command", "action": "STATUS", "paused": paused}

        if cmd == "/render":
            if not arg:
                self._reply("Usage: <code>/render Why 2008 Repo Markets Froze</code>", thread_id=thread_id)
                return {"ok": False, "type": "command", "reason": "missing_topic"}
            jid = self.memory.enqueue_render(arg)
            cfg = _load_json(self.config_path, {})
            for b in cfg.get("brands", []):
                if b.get("enabled"):
                    b.setdefault("custom_topic_queue", []).insert(0, arg)
                    break
            _save_json(self.config_path, cfg)
            self._reply(f"🎬 <b>Custom Render Queued (#{jid})</b>\nTopic: {html.escape(arg)}", thread_id=thread_id)
            return {"ok": True, "type": "command", "action": "QUEUED_RENDER", "job_id": jid}

        if cmd == "/setleads":
            target_id = arg.split()[0].strip() if arg else ""
            if not target_id or not target_id.lstrip("-").isdigit():
                self._reply(
                    "Usage: <code>/setleads -1001234567890</code>\n"
                    "Tip: Add this bot to your friend's group, type <code>/id</code> there, then paste that ID here.",
                    thread_id=thread_id,
                )
                return {"ok": False, "type": "command", "reason": "invalid_leads_chat_id"}
            _save_json(
                self.leads_target_path,
                {
                    "chat_id": target_id,
                    "label": "Friend Outreach Group",
                    "updated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                },
            )
            self._reply(
                f"🎯 <b>Butterfly 30-Lead Group Linked!</b>\n"
                f"Target Chat ID: <code>{html.escape(target_id)}</code>\n"
                f"Daily 30 leads will now go directly to that group (zero GitHub Secret needed). "
                f"Use <code>/clearleads</code> anytime to reset back to HQ.",
                thread_id=thread_id,
            )
            return {"ok": True, "type": "command", "action": "SET_LEADS_TARGET", "target_chat_id": target_id}

        if cmd == "/clearleads":
            _save_json(
                self.leads_target_path,
                {
                    "chat_id": "",
                    "label": "Default HQ",
                    "updated_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
                },
            )
            self._reply("🔄 <b>Butterfly Leads Target Reset</b>\nDaily leads will route back to AIRA Studio HQ.", thread_id=thread_id)
            return {"ok": True, "type": "command", "action": "CLEAR_LEADS_TARGET"}

        if cmd == "/help":
            self._reply(
                "<b>AIRA HQ Commands</b>\n"
                "• <code>/status</code> — Live engine & today's count\n"
                "• <code>/pause</code> — Pause all scheduled autopilot runs\n"
                "• <code>/resume</code> — Resume scheduled autopilot\n"
                "• <code>/render &lt;topic&gt;</code> — Queue a custom video topic\n"
                "• <code>/setleads &lt;chat_id&gt;</code> — Route daily 30 Butterfly leads to friend's group (zero GitHub secret)\n"
                "• <code>/clearleads</code> — Reset Butterfly leads back to HQ",
                thread_id=thread_id,
            )
            return {"ok": True, "type": "command", "action": "HELP"}

        return {"ignored": True, "reason": f"unhandled_cmd:{cmd}"}

    def poll_once(self) -> Dict[str, Any]:
        if not self.bot_token or not self.hq_chat_id:
            return {"ok": False, "reason": "missing_telegram_secrets", "processed": []}

        off_state = _load_json(self.offset_path, {"last_update_id": 0})
        last_id = int(off_state.get("last_update_id", 0))
        res = self._tg(
            "getUpdates",
            {
                "offset": last_id + 1 if last_id > 0 else 0,
                "timeout": 0,
                "limit": 50,
                "allowed_updates": ["message", "callback_query"],
            },
        )
        if not res.get("ok"):
            return {"ok": False, "reason": "getUpdates_failed", "detail": res}

        updates: List[Dict[str, Any]] = res.get("result") or []
        processed: List[Dict[str, Any]] = []
        max_id = last_id

        for upd in updates:
            uid = int(upd.get("update_id", 0))
            if uid > max_id:
                max_id = uid
            if "callback_query" in upd:
                processed.append(self._handle_callback_query(upd["callback_query"]))
            elif "message" in upd:
                processed.append(self._handle_message(upd["message"]))

        if max_id > last_id:
            _save_json(
                self.offset_path,
                {"last_update_id": max_id, "updated_utc": dt.datetime.now(dt.timezone.utc).isoformat()},
            )

        return {
            "ok": True,
            "updates_fetched": len(updates),
            "last_update_id": max_id,
            "processed_count": sum(1 for p in processed if p.get("ok")),
            "processed": processed,
        }


if __name__ == "__main__":
    listener = TelegramHQListener()
    print(json.dumps(listener.poll_once(), indent=2))
