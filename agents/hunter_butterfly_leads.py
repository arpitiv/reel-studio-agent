#!/usr/bin/env python3
"""
AIRA Studio OS v33.2 — Hunter Daily Butterfly Leads Radar (0% Repeat Lock)
==========================================================================
Discovers student/beginner finance & trading questions across YouTube/Reddit/X
feeds, permanently hashes every lead in SQLite (`seen_leads`) so 0% duplicates
ever reappear, scores buyer/learner intent, and drafts a genuinely helpful
educational reply with Butterfly Academy link.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any, Callable, Dict, List, Optional

from agents.rinnsal_sqlite_memory import AiraSQLiteMemory

HIGH_INTENT_KEYWORDS = [
    "beginner trading", "how to start stock market", "paper trading",
    "nifty", "options loss", "stop loss", "candlestick", "learn finance",
    "student investing", "swing trading", "risk management",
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


def _draft_educational_reply(title: str, academy_url: str = "https://butterflyacademy.in") -> str:
    return (
        f"Great question on '{title[:70]}'. Most beginners lose early because they skip position sizing "
        f"and liquidity traps before risking real money. Practice risk-free setups first and walk through "
        f"the visual step-by-step modules at {academy_url} (built specifically for students & new learners)."
    )


def harvest_butterfly_leads(
    raw_items: List[Dict[str, Any]],
    memory: Optional[AiraSQLiteMemory] = None,
    target_limit: int = 25,
) -> Dict[str, Any]:
    """Deduplicate leads via SQLite (0% repeat), rank by intent, and draft helpful replies."""
    mem = memory or AiraSQLiteMemory()
    fresh: List[Dict[str, Any]] = []
    duplicates_skipped = 0

    for item in raw_items:
        source = str(item.get("source", "reddit")).strip().lower()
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

    return {
        "ok": True,
        "fresh_count": len(selected),
        "duplicates_skipped": duplicates_skipped,
        "high_intent_count": sum(1 for x in selected if x["intent"] == "high"),
        "leads": selected,
        "agent": "Hunter (Butterfly Leads)",
    }
