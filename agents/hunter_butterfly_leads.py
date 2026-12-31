#!/usr/bin/env python3
"""
AIRA Studio OS v36.4 — Hunter Daily Butterfly Leads Radar (LIVE · 0% Repeat Lock)
=================================================================================
Discovers fresh student/beginner finance & trading questions across Indian Reddit
communities (+ YouTube comments if YT_API_KEY is set), permanently hashes every
lead in SQLite (`seen_leads`) so 0% duplicates ever reappear, scores learner
intent, drafts a genuine non-spammy educational reply pointing to Butterfly 2.0
(`https://butterfly-markets.pages.dev`), and dispatches top cards to Telegram HQ.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.rinnsal_sqlite_memory import AiraSQLiteMemory

BUTTERFLY_URL = "https://butterfly-markets.pages.dev"

HIGH_INTENT_KEYWORDS = [
    "beginner", "how to start", "stock market", "paper trading", "learn trading",
    "nifty", "options loss", "stop loss", "candlestick", "learn finance",
    "student", "swing trading", "risk management", "sip", "compounding",
    "chart pattern", "confused", "basics", "zerodha", "investing",
]

REDDIT_SUBS = [
    "IndianStockMarket",
    "IndiaInvestments",
    "StartInvestIndia",
    "personalfinanceindia",
]


def _lead_hash(source: str, url_or_id: str, title: str) -> str:
    norm = re.sub(r"\s+", " ", f"{source}|{url_or_id}|{title}".lower()).strip()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24]


def _score_intent(text: str) -> str:
    low = (text or "").lower()
    hits = sum(1 for kw in HIGH_INTENT_KEYWORDS if kw in low)
    if hits >= 2:
        return "high"
    if hits == 1:
        return "medium"
    return "low"


def _draft_educational_reply(title: str, academy_url: str = BUTTERFLY_URL) -> str:
    clean_t = re.sub(r"\s+", " ", (title or "")).strip()[:75]
    return (
        f"Great question on '{clean_t}'. Most beginners struggle early because they jump into tips "
        f"before learning market structure, risk sizing, and real chart patterns. If you want a free, "
        f"zero-noise 3D interactive visual way to practice the basics (136 short lessons, no paid course), "
        f"check out Butterfly: {academy_url}"
    )


def fetch_live_reddit_leads(limit_per_sub: int = 8) -> List[Dict[str, Any]]:
    """Fetch fresh beginner finance questions from Indian Reddit feeds (₹0 public JSON)."""
    headers = {"User-Agent": "AIRA-Studio-Hunter/36.4 (educational-research)"}
    items: List[Dict[str, Any]] = []
    for sub in REDDIT_SUBS:
        try:
            r = requests.get(
                f"https://www.reddit.com/r/{sub}/new.json?limit={limit_per_sub}",
                headers=headers,
                timeout=12,
            )
            if r.status_code != 200:
                continue
            children = (r.json().get("data") or {}).get("children") or []
            for ch in children:
                d = ch.get("data") or {}
                title = str(d.get("title") or "").strip()
                body = str(d.get("selftext") or "").strip()[:400]
                permalink = str(d.get("permalink") or "").strip()
                if not title or d.get("stickied"):
                    continue
                # Prioritize questions or beginner-help posts
                if "?" in title or _score_intent(f"{title} {body}") in ("high", "medium"):
                    items.append({
                        "source": f"r/{sub}",
                        "title": title,
                        "body": body,
                        "url": f"https://reddit.com{permalink}" if permalink else "",
                    })
        except Exception:
            continue
    return items


def fetch_live_youtube_leads(max_results: int = 6) -> List[Dict[str, Any]]:
    """Optionally fetch recent beginner finance YouTube discussions when YT_API_KEY is available."""
    api_key = os.environ.get("YT_API_KEY", "").strip()
    if not api_key:
        return []
    items: List[Dict[str, Any]] = []
    try:
        r = requests.get(
            "https://www.googleapis.com/youtube/v3/search",
            params={
                "part": "snippet",
                "q": "stock market for beginners india how to start",
                "type": "video",
                "order": "date",
                "maxResults": max_results,
                "regionCode": "IN",
                "key": api_key,
            },
            timeout=12,
        )
        if r.status_code != 200:
            return []
        for it in r.json().get("items") or []:
            vid = (it.get("id") or {}).get("videoId")
            sn = it.get("snippet") or {}
            title = str(sn.get("title") or "").strip()
            if vid and title:
                items.append({
                    "source": "youtube",
                    "title": title,
                    "body": str(sn.get("description") or "")[:300],
                    "url": f"https://www.youtube.com/watch?v={vid}",
                })
    except Exception:
        return []
    return items


def harvest_butterfly_leads(
    raw_items: List[Dict[str, Any]],
    memory: Optional[AiraSQLiteMemory] = None,
    target_limit: int = 10,
) -> Dict[str, Any]:
    """Deduplicate leads via SQLite (0% repeat), rank by intent, and draft helpful replies."""
    mem = memory or AiraSQLiteMemory()
    fresh: List[Dict[str, Any]] = []
    duplicates_skipped = 0

    for item in raw_items:
        source = str(item.get("source", "reddit")).strip()
        title = str(item.get("title", "")).strip()
        body = str(item.get("body", "")).strip()
        url = str(item.get("url", "")).strip()
        if not title:
            continue
        lhash = _lead_hash(source, url or title, title)
        if not mem.mark_lead_seen(lhash, source, title):
            duplicates_skipped += 1
            continue
        intent = _score_intent(f"{title} {body}")
        fresh.append({
            "lead_hash": lhash,
            "source": source,
            "title": title,
            "url": url,
            "intent": intent,
            "draft_reply": _draft_educational_reply(title),
        })

    rank_order = {"high": 0, "medium": 1, "low": 2}
    fresh.sort(key=lambda x: rank_order.get(x["intent"], 3))
    selected = fresh[:target_limit]

    try:
        mem.set_fact("hunter", "leads_today", len(selected))
    except Exception:
        pass

    return {
        "ok": True,
        "fresh_count": len(selected),
        "duplicates_skipped": duplicates_skipped,
        "high_intent_count": sum(1 for x in selected if x["intent"] == "high"),
        "leads": selected,
        "agent": "Hunter (Butterfly Leads)",
    }


def dispatch_leads_to_telegram(result: Dict[str, Any], max_cards: int = 6) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = (os.environ.get("TELEGRAM_HQ_CHAT_ID") or os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    if not token or not chat_id:
        return False
    leads = result.get("leads") or []
    if not leads:
        return False

    lines = [
        f"🎯 Hunter Daily Butterfly Leads ({len(leads)} fresh · {result.get('high_intent_count', 0)} high-intent · 0% repeat)",
        "",
    ]
    for idx, ld in enumerate(leads[:max_cards], 1):
        lines.append(f"{idx}. [{ld['source']} · {ld['intent'].upper()}] {ld['title'][:90]}")
        if ld.get("url"):
            lines.append(f"🔗 {ld['url']}")
        lines.append(f"💬 Reply: {ld['draft_reply']}")
        lines.append("")

    payload: Dict[str, Any] = {
        "chat_id": chat_id,
        "text": "\n".join(lines)[:3950],
        "disable_web_page_preview": True,
    }
    topic = os.environ.get("TG_TOPIC_DAILY_BRIEF", "").strip()
    if topic.isdigit():
        payload["message_thread_id"] = int(topic)
    try:
        r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload, timeout=15)
        return r.status_code == 200
    except Exception:
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Hunter Daily Butterfly Leads Radar")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=8)
    args = parser.parse_args()

    if args.dry_run:
        sample = [
            {
                "source": "r/IndianStockMarket",
                "title": "I am a Class 11 student, how to start learning stock market basics without losing money?",
                "body": "Confused by candlestick patterns and options loss stories.",
                "url": "https://reddit.com/r/IndianStockMarket/comments/demo1",
            }
        ]
        res = harvest_butterfly_leads(sample, target_limit=args.limit)
        print(json.dumps({
            "ok": res["ok"],
            "mode": "dry_run",
            "fresh_count": res["fresh_count"],
            "high_intent_count": res["high_intent_count"],
            "sample_url_ok": BUTTERFLY_URL in (res["leads"][0]["draft_reply"] if res["leads"] else BUTTERFLY_URL),
        }))
        return 0

    raw = fetch_live_reddit_leads() + fetch_live_youtube_leads()
    res = harvest_butterfly_leads(raw, target_limit=args.limit)
    sent = dispatch_leads_to_telegram(res)
    print(json.dumps({
        "ok": res["ok"],
        "fetched": len(raw),
        "fresh_count": res["fresh_count"],
        "high_intent_count": res["high_intent_count"],
        "telegram_sent": sent,
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
