#!/usr/bin/env python3
"""
AIRA Studio OS v34.0 — Pulse X/Twitter Autoposter
=================================================
Turns any published YouTube video or Butterfly Academy lesson into a crisp,
280-char high-signal X post or 3-tweet micro-thread:
  - Enforces YMYL finance sanitization (zero hype/guarantee claims)
  - Strict 280-character validation per post
  - Permanent SQLite dedup so the same video is never double-posted
  - Daily post cap (`max_posts_per_day=5`) to keep account organic & ban-safe
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple

from agents.monetization_shield import sanitize_ymyl_finance
from agents.rinnsal_sqlite_memory import AiraSQLiteMemory


def _post_hash(slug: str, text: str) -> str:
    return hashlib.sha256(f"x_post|{slug}|{text[:80]}".lower().encode("utf-8")).hexdigest()[:24]


def build_x_thread(
    video_title: str,
    key_insight: str,
    youtube_url: str,
    academy_url: str = "https://butterfly-markets.pages.dev",
) -> List[str]:
    """Generate a clean 3-tweet educational micro-thread (each <=280 chars)."""
    safe_title, _ = sanitize_ymyl_finance(video_title)
    safe_insight, _ = sanitize_ymyl_finance(key_insight)

    t1 = f"{safe_title.strip()}\n\nMost beginners miss the real structural reason behind this.\n\nQuick 30-sec breakdown:"
    t2 = f"Key takeaway:\n\n{safe_insight.strip()}"
    t3 = f"Full visual breakdown: {youtube_url.strip()}\n\nPractice risk-free charts & setups: {academy_url.strip()}"

    return [t[:276].rstrip() + "..." if len(t) > 280 else t for t in (t1, t2, t3)]


class PulseXAutoposter:
    def __init__(
        self,
        memory: Optional[AiraSQLiteMemory] = None,
        bearer_token: Optional[str] = None,
        max_posts_per_day: int = 5,
        transport: Optional[Callable[[str, Dict[str, str], Dict[str, Any]], Tuple[int, str]]] = None,
    ) -> None:
        self.memory = memory or AiraSQLiteMemory()
        self.bearer_token = (bearer_token if bearer_token is not None else os.environ.get("X_BEARER_TOKEN", "")).strip()
        self.max_posts_per_day = int(max_posts_per_day)
        self.transport = transport or self._default_post

    @staticmethod
    def _default_post(url: str, headers: Dict[str, str], payload: Dict[str, Any]) -> Tuple[int, str]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return int(resp.status), resp.read().decode("utf-8", errors="replace")
        except Exception as exc:
            return 599, str(exc)

    def publish_thread(self, video_slug: str, tweets: List[str]) -> Dict[str, Any]:
        today = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
        count_key = f"x_posts_{today}"
        used_today = int(self.memory.get_fact("pulse", count_key, 0) or 0)
        if used_today >= self.max_posts_per_day:
            return {"ok": False, "status": "DAILY_CAP_REACHED", "used_today": used_today}

        if not tweets:
            return {"ok": False, "status": "EMPTY_THREAD"}
        if any(len(t) > 280 for t in tweets):
            return {"ok": False, "status": "CHAR_LIMIT_EXCEEDED"}

        h = _post_hash(video_slug, tweets[0])
        if not self.memory.mark_lead_seen(h, "pulse_x", video_slug):
            return {"ok": False, "status": "DUPLICATE_BLOCKED", "slug": video_slug}

        if not self.bearer_token:
            return {"ok": False, "dry_run": True, "status": "NO_TOKEN_DRY_RUN", "tweets": tweets}

        posted_ids: List[str] = []
        reply_to: Optional[str] = None
        headers = {
            "Authorization": f"Bearer {self.bearer_token}",
            "Content-Type": "application/json",
            "User-Agent": "AIRA-Studio-Pulse/34.0",
        }
        for tw in tweets:
            payload: Dict[str, Any] = {"text": tw}
            if reply_to:
                payload["reply"] = {"in_reply_to_tweet_id": reply_to}
            status, body = self.transport("https://api.twitter.com/2/tweets", headers, payload)
            if status not in (200, 201):
                return {"ok": False, "status": f"HTTP_{status}", "posted_ids": posted_ids, "error": body[:200]}
            try:
                tid = str(json.loads(body).get("data", {}).get("id", f"tw_{len(posted_ids)+1}"))
            except Exception:
                tid = f"tw_{len(posted_ids)+1}"
            posted_ids.append(tid)
            reply_to = tid

        self.memory.set_fact("pulse", count_key, used_today + 1)
        return {
            "ok": True,
            "status": "PUBLISHED",
            "posted_ids": posted_ids,
            "used_today": used_today + 1,
            "agent": "Pulse (X Autoposter)",
        }
