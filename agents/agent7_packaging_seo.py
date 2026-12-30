#!/usr/bin/env python3
"""
Agent 7 — Nova (SEO, Viral Packaging, Thumbnail Prompts & Humanizer) — v32.0
============================================================================
Strips generic AI writing clichés (Humanizer pass), generates curiosity-gap
titles + searchable tags, and creates 3-word high-CTR thumbnail specs.
"""
import re
from typing import Any, Dict, List

AI_CLICHES = [
    r"\bin today'?s fast-paced world\b",
    r"\bdelve into\b",
    r"\bunlock the secret(s)?\b",
    r"\bgame[- ]changer\b",
    r"\bjourney into\b",
    r"\bit'?s important to note\b",
    r"\blet'?s dive in\b",
]


def humanize_copy(text: str) -> str:
    """Remove telltale robotic AI phrases and tighten whitespace."""
    out = (text or "").strip()
    for pat in AI_CLICHES:
        out = re.sub(pat, "", out, flags=re.I)
    out = re.sub(r"\s{2,}", " ", out).strip(" ,.-")
    return out


def build_packaging_bundle(topic: str, niche: str = "anime", lang: str = "hinglish") -> Dict[str, Any]:
    clean_topic = humanize_copy(topic)[:72] or "Untold Turning Point"
    if niche == "butterfly":
        titles = [
            f"Why {clean_topic} Shocked Every Investor",
            f"The Real Math Behind {clean_topic}",
            f"{clean_topic}: What 95% Retail Traders Miss",
        ]
        thumb_words = "3-WORD BOLD: CRASH / TRUTH / MATH"
        tags = ["stock market india", "investing for students", "butterfly markets", "finance explained", clean_topic.lower()]
    else:
        titles = [
            f"{clean_topic} — 1 Second Changed Everything",
            f"Nobody Survived {clean_topic}",
            f"{clean_topic} | Dark Anime Story",
        ]
        thumb_words = "3-WORD BOLD: NO MERCY / AWAKENED"
        tags = ["anime shorts", "hindi anime", "manhwa explained", "dark anime", clean_topic.lower()]

    return {
        "agent": "Nova (SEO & Packaging)",
        "primary_title": titles[0][:95],
        "alt_titles": titles[1:],
        "thumbnail_hook": thumb_words,
        "tags": tags[:8],
        "humanized": True,
    }
