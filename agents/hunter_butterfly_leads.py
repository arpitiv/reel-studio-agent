#!/usr/bin/env python3
"""
AIRA Studio OS v36.6 — Hunter Daily 30 Butterfly Leads Radar (LIVE · 0% Repeat Lock)
====================================================================================
Discovers up to 30 fresh student/beginner finance & trading questions daily across:
  1. Reddit Atom RSS + old.reddit JSON fallback (10 India + Global finance communities)
  2. StackExchange Money API (₹0, zero API key, datacenter-friendly)
  3. YouTube Data API v3 (3 India + Global beginner queries when YT_API_KEY is set)
  4. Hacker News Algolia Ask HN API (₹0, zero API key fallback)

Permanently hashes every lead in SQLite (`seen_leads`) so 0% duplicates ever reappear,
scores learner intent, drafts a topic-aware non-spammy educational reply pointing to
Butterfly 2.0 (`https://butterfly-markets.pages.dev`), and dispatches all 30 leads
in clean 5-lead batches (zero truncation) to the dedicated Friend Outreach Group
configured via `data/hunter_leads_target.json` (zero GitHub Secrets needed!).
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.rinnsal_sqlite_memory import AiraSQLiteMemory

BUTTERFLY_URL = "https://butterfly-markets.pages.dev"
LEADS_TARGET_FILE = ROOT / "data" / "hunter_leads_target.json"

HIGH_INTENT_KEYWORDS = [
    "beginner", "how to start", "stock market", "paper trading", "learn trading",
    "nifty", "options loss", "stop loss", "candlestick", "learn finance",
    "student", "swing trading", "risk management", "sip", "compounding",
    "chart pattern", "confused", "basics", "zerodha", "investing",
    "mutual fund", "index fund", "portfolio", "f&o", "demat", "etf",
    "trading", "invest", "stocks", "market", "loss", "broker", "first time",
]

REDDIT_SUBS = [
    "IndianStockMarket",
    "IndiaInvestments",
    "StartInvestIndia",
    "personalfinanceindia",
    "IndianStreetBets",
    "StockMarketIndia",
    "BeginnersInvesting",
    "investing",
    "stocks",
    "personalfinance",
]

YT_QUERIES = [
    ("stock market for beginners india how to start", "IN"),
    ("candlestick chart patterns options trading basics beginners", "IN"),
    ("how to start investing in stocks for beginners", "US"),
]

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; AIRA-Studio-Hunter/36.6; +https://butterfly-markets.pages.dev)",
    "Accept": "application/atom+xml,application/xml,application/json,text/xml;q=0.9,*/*;q=0.8",
}


def _strip_html(raw: str) -> str:
    txt = html.unescape(raw or "")
    txt = re.sub(r"<[^>]+>", " ", txt)
    return re.sub(r"\s+", " ", txt).strip()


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


def _summarize_problem(title: str, body: str) -> str:
    clean_t = re.sub(r"\s+", " ", (title or "")).strip()
    clean_b = re.sub(r"\s+", " ", (body or "")).strip()
    if clean_b and len(clean_t) < 75:
        snippet = clean_b[:110].rstrip(".,; ")
        return f"{clean_t} — {snippet}..." if len(clean_b) > 110 else f"{clean_t} — {snippet}"
    return clean_t[:150]


def _draft_educational_reply(title: str, body: str = "", academy_url: str = BUTTERFLY_URL) -> str:
    clean_t = re.sub(r"\s+", " ", (title or "")).strip()[:75]
    combined = f"{title} {body}".lower()

    if any(k in combined for k in ("option", "f&o", "loss", "stop loss", "leverage", "futures")):
        return (
            f"Good point on '{clean_t}'. Most people burn capital early because risk sizing and payoff "
            f"mechanics aren't explained visually. If you want a free, zero-ads interactive way to "
            f"understand options, risk limits, and market structure before risking real money, try Butterfly: {academy_url}"
        )
    if any(k in combined for k in ("chart", "candlestick", "pattern", "technical", "support", "resistance", "swing")):
        return (
            f"Solid question on '{clean_t}'. Static PDFs make charts harder than they need to be — seeing "
            f"how price structure and volume actually behave helps way more. You can practice real annotated "
            f"chart patterns and 136 short visual lessons free on Butterfly: {academy_url}"
        )
    if any(k in combined for k in ("sip", "mutual fund", "etf", "index", "compound", "portfolio", "long term")):
        return (
            f"Great question on '{clean_t}'. Starting with asset allocation, compounding math, and avoiding "
            f"common beginner traps beats chasing hot tips every time. If you'd like a clean, free step-by-step "
            f"visual roadmap (no upsells), check out Butterfly: {academy_url}"
        )
    return (
        f"Great question on '{clean_t}'. Most beginners struggle early because they jump into tips "
        f"before learning market structure, risk sizing, and real chart patterns. If you want a free, "
        f"zero-noise 3D interactive visual way to practice the basics (136 short lessons, no paid course), "
        f"check out Butterfly: {academy_url}"
    )


def _fetch_reddit_rss(sub: str, limit_per_sub: int = 12) -> List[Dict[str, Any]]:
    """Primary Reddit fetcher via public Atom RSS (much more reliable on GitHub Actions IPs)."""
    items: List[Dict[str, Any]] = []
    r = requests.get(f"https://www.reddit.com/r/{sub}/new/.rss", headers=HTTP_HEADERS, timeout=12)
    if r.status_code != 200 or not r.text.strip():
        return items
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(r.text)
    for entry in root.findall("atom:entry", ns)[:limit_per_sub]:
        title_el = entry.find("atom:title", ns)
        link_el = entry.find("atom:link", ns)
        content_el = entry.find("atom:content", ns)
        title = (title_el.text or "").strip() if title_el is not None else ""
        url = (link_el.attrib.get("href") or "").strip() if link_el is not None else ""
        body = _strip_html(content_el.text if content_el is not None else "")[:400]
        if not title:
            continue
        if "?" in title or _score_intent(f"{title} {body}") in ("high", "medium"):
            items.append({
                "source": f"r/{sub}",
                "title": title,
                "body": body,
                "url": url,
            })
    return items


def _fetch_reddit_json(sub: str, limit_per_sub: int = 12) -> List[Dict[str, Any]]:
    """Fallback Reddit fetcher via old.reddit.com public JSON."""
    items: List[Dict[str, Any]] = []
    r = requests.get(
        f"https://old.reddit.com/r/{sub}/new.json?limit={limit_per_sub}",
        headers=HTTP_HEADERS,
        timeout=12,
    )
    if r.status_code != 200:
        return items
    children = (r.json().get("data") or {}).get("children") or []
    for ch in children:
        d = ch.get("data") or {}
        title = str(d.get("title") or "").strip()
        body = str(d.get("selftext") or "").strip()[:400]
        permalink = str(d.get("permalink") or "").strip()
        if not title or d.get("stickied"):
            continue
        if "?" in title or _score_intent(f"{title} {body}") in ("high", "medium"):
            items.append({
                "source": f"r/{sub}",
                "title": title,
                "body": body,
                "url": f"https://reddit.com{permalink}" if permalink else "",
            })
    return items


def fetch_live_reddit_leads(limit_per_sub: int = 12) -> List[Dict[str, Any]]:
    """Fetch fresh beginner finance questions from 10 India + Global Reddit feeds (RSS primary + JSON fallback)."""
    items: List[Dict[str, Any]] = []
    for sub in REDDIT_SUBS:
        sub_items: List[Dict[str, Any]] = []
        try:
            sub_items = _fetch_reddit_rss(sub, limit_per_sub=limit_per_sub)
        except Exception:
            sub_items = []
        if not sub_items:
            try:
                sub_items = _fetch_reddit_json(sub, limit_per_sub=limit_per_sub)
            except Exception:
                sub_items = []
        items.extend(sub_items)
    return items


def fetch_live_stackexchange_leads(pagesize: int = 30) -> List[Dict[str, Any]]:
    """Fetch fresh beginner finance & investing questions from StackExchange Money (₹0, zero key, datacenter-safe)."""
    items: List[Dict[str, Any]] = []
    try:
        r = requests.get(
            "https://api.stackexchange.com/2.3/questions",
            params={
                "order": "desc",
                "sort": "creation",
                "site": "money",
                "pagesize": pagesize,
            },
            headers=HTTP_HEADERS,
            timeout=15,
        )
        if r.status_code != 200:
            return items
        for q in r.json().get("items") or []:
            title = html.unescape(str(q.get("title") or "")).strip()
            link = str(q.get("link") or "").strip()
            tags = " ".join(q.get("tags") or [])
            if not title or not link:
                continue
            items.append({
                "source": "Money.SE",
                "title": title,
                "body": f"Topics: {tags}" if tags else "",
                "url": link,
            })
    except Exception:
        return items
    return items


def fetch_live_hn_leads(hits: int = 15) -> List[Dict[str, Any]]:
    """Fetch recent Ask HN finance/investing beginner questions via Algolia API (₹0, zero key)."""
    items: List[Dict[str, Any]] = []
    try:
        r = requests.get(
            "https://hn.algolia.com/api/v1/search_by_date",
            params={
                "query": "investing stocks trading finance beginner",
                "tags": "ask_hn",
                "hitsPerPage": hits,
            },
            headers=HTTP_HEADERS,
            timeout=12,
        )
        if r.status_code != 200:
            return items
        for h in r.json().get("hits") or []:
            title = str(h.get("title") or "").strip()
            oid = str(h.get("objectID") or "").strip()
            story_text = _strip_html(str(h.get("story_text") or ""))[:300]
            if title and oid:
                items.append({
                    "source": "AskHN",
                    "title": title,
                    "body": story_text,
                    "url": f"https://news.ycombinator.com/item?id={oid}",
                })
    except Exception:
        return items
    return items


def fetch_live_youtube_leads(max_results: int = 10) -> List[Dict[str, Any]]:
    """Optionally fetch recent beginner finance YouTube discussions across 3 queries when YT_API_KEY is available."""
    api_key = os.environ.get("YT_API_KEY", "").strip()
    if not api_key:
        return []
    items: List[Dict[str, Any]] = []
    for query, region in YT_QUERIES:
        try:
            r = requests.get(
                "https://www.googleapis.com/youtube/v3/search",
                params={
                    "part": "snippet",
                    "q": query,
                    "type": "video",
                    "order": "date",
                    "maxResults": max_results,
                    "regionCode": region,
                    "key": api_key,
                },
                timeout=12,
            )
            if r.status_code != 200:
                continue
            for it in r.json().get("items") or []:
                vid = (it.get("id") or {}).get("videoId")
                sn = it.get("snippet") or {}
                title = html.unescape(str(sn.get("title") or "")).strip()
                if vid and title:
                    items.append({
                        "source": f"YouTube-{region}",
                        "title": title,
                        "body": html.unescape(str(sn.get("description") or ""))[:300],
                        "url": f"https://www.youtube.com/watch?v={vid}",
                    })
        except Exception:
            continue
    return items


def harvest_butterfly_leads(
    raw_items: List[Dict[str, Any]],
    memory: Optional[AiraSQLiteMemory] = None,
    target_limit: int = 30,
) -> Dict[str, Any]:
    """Deduplicate leads via SQLite (0% repeat), rank by intent, and mark only selected leads seen."""
    mem = memory or AiraSQLiteMemory()
    existing_hashes = set()
    try:
        with mem._conn() as con:
            existing_hashes = {row[0] for row in con.execute("SELECT lead_hash FROM seen_leads").fetchall()}
    except Exception:
        existing_hashes = set()

    fresh: List[Dict[str, Any]] = []
    seen_in_batch = set()
    duplicates_skipped = 0

    for item in raw_items:
        source = str(item.get("source", "reddit")).strip()
        title = str(item.get("title", "")).strip()
        body = str(item.get("body", "")).strip()
        url = str(item.get("url", "")).strip()
        if not title:
            continue
        lhash = _lead_hash(source, url or title, title)
        if lhash in existing_hashes or lhash in seen_in_batch:
            duplicates_skipped += 1
            continue
        seen_in_batch.add(lhash)
        intent = _score_intent(f"{title} {body}")
        fresh.append({
            "lead_hash": lhash,
            "source": source,
            "title": title,
            "problem": _summarize_problem(title, body),
            "url": url,
            "intent": intent,
            "draft_reply": _draft_educational_reply(title, body),
        })

    rank_order = {"high": 0, "medium": 1, "low": 2}
    fresh.sort(key=lambda x: rank_order.get(x["intent"], 3))
    selected = fresh[:target_limit]
    for ld in selected:
        mem.mark_lead_seen(ld["lead_hash"], ld["source"], ld["title"])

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


def resolve_leads_target(target_file: Path = LEADS_TARGET_FILE) -> Tuple[str, Optional[int], bool]:
    """
    Resolve destination Telegram chat for daily 30 leads with ZERO GitHub Secrets required.
    Priority:
      1. data/hunter_leads_target.json (`chat_id` set via `/setleads <id>` in AIRA Studio HQ)
      2. TELEGRAM_LEADS_CHAT_ID env var (optional)
      3. TELEGRAM_HQ_CHAT_ID / TELEGRAM_CHAT_ID fallback (with TG_TOPIC_DAILY_BRIEF)
    Returns (chat_id, thread_id, is_dedicated_group).
    """
    hq_id = (os.environ.get("TELEGRAM_HQ_CHAT_ID") or os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    if target_file.exists():
        try:
            cfg = json.loads(target_file.read_text(encoding="utf-8"))
            custom_id = str(cfg.get("chat_id") or "").strip()
            if custom_id and custom_id.lstrip("-").isdigit():
                raw_tid = str(cfg.get("thread_id") or "").strip()
                tid = int(raw_tid) if raw_tid.isdigit() else None
                return custom_id, tid, (custom_id != hq_id)
        except Exception:
            pass

    env_leads = os.environ.get("TELEGRAM_LEADS_CHAT_ID", "").strip()
    if env_leads:
        return env_leads, None, (env_leads != hq_id)

    topic = os.environ.get("TG_TOPIC_DAILY_BRIEF", "").strip()
    return hq_id, (int(topic) if topic.isdigit() else None), False


def dispatch_leads_to_telegram(
    result: Dict[str, Any],
    max_cards: int = 30,
    batch_size: int = 5,
    target_file: Path = LEADS_TARGET_FILE,
) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id, thread_id, is_dedicated = resolve_leads_target(target_file=target_file)
    if not token or not chat_id:
        return False
    leads = (result.get("leads") or [])[:max_cards]
    if not leads:
        return False

    total = len(leads)
    total_batches = (total + batch_size - 1) // batch_size
    any_sent = False

    for b_idx in range(total_batches):
        chunk = leads[b_idx * batch_size : (b_idx + 1) * batch_size]
        start_num = b_idx * batch_size + 1
        end_num = start_num + len(chunk) - 1

        lines = [
            f"🎯 Butterfly Daily Leads · Part {b_idx + 1}/{total_batches} (#{start_num}–#{end_num} of {total} · {result.get('high_intent_count', 0)} high-intent)",
            "",
        ]
        for offset, ld in enumerate(chunk):
            num = start_num + offset
            prob = ld.get("problem") or ld.get("title") or ""
            lines.append(f"{num}. [{ld['source']} · {ld['intent'].upper()}] {prob[:130]}")
            if ld.get("url"):
                lines.append(f"🔗 1-Tap Open: {ld['url']}")
            lines.append(f"💬 Reply: {ld['draft_reply']}")
            lines.append("")

        payload: Dict[str, Any] = {
            "chat_id": chat_id,
            "text": "\n".join(lines)[:3950],
            "disable_web_page_preview": True,
        }
        if thread_id is not None:
            payload["message_thread_id"] = int(thread_id)
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload, timeout=15)
            if r.status_code == 200:
                any_sent = True
        except Exception:
            pass
        if b_idx + 1 < total_batches:
            time.sleep(0.5)

    # If dispatched to Friend's dedicated group, send a 1-line summary ping to AIRA Studio HQ
    if any_sent and is_dedicated:
        hq_id = (os.environ.get("TELEGRAM_HQ_CHAT_ID") or os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
        if hq_id:
            hq_payload: Dict[str, Any] = {
                "chat_id": hq_id,
                "text": (
                    f"🎯 Hunter dispatched {total} fresh Butterfly leads "
                    f"({result.get('high_intent_count', 0)} high-intent, 0% repeat) "
                    f"to Friend Outreach Group ({total_batches} clean batches)."
                ),
                "disable_web_page_preview": True,
            }
            topic = os.environ.get("TG_TOPIC_DAILY_BRIEF", "").strip()
            if topic.isdigit():
                hq_payload["message_thread_id"] = int(topic)
            try:
                requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json=hq_payload, timeout=12)
            except Exception:
                pass

    return any_sent


def main() -> int:
    parser = argparse.ArgumentParser(description="Hunter Daily 30 Butterfly Leads Radar")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()

    if args.dry_run:
        sample = [
            {
                "source": "r/IndianStockMarket",
                "title": "I am a Class 11 student, how to start learning stock market basics without losing money?",
                "body": "Confused by candlestick patterns and options loss stories.",
                "url": "https://reddit.com/r/IndianStockMarket/comments/demo1",
            },
            {
                "source": "Money.SE",
                "title": "Beginner confused about SIP vs index funds and risk management?",
                "body": "Topics: investing mutual-funds beginner",
                "url": "https://money.stackexchange.com/questions/demo2",
            },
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

    raw = (
        fetch_live_reddit_leads()
        + fetch_live_stackexchange_leads()
        + fetch_live_youtube_leads()
        + fetch_live_hn_leads()
    )
    res = harvest_butterfly_leads(raw, target_limit=args.limit)
    sent = dispatch_leads_to_telegram(res, max_cards=args.limit)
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
