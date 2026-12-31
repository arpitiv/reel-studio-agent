#!/usr/bin/env python3
"""
AIRA Studio OS v33.2 — Monetizer Funnel & Vault Brand DNA Engine
================================================================
Generates YouTube-safe pinned comments & description CTAs with structured UTM
parameters feeding Butterfly Academy, while enforcing zero-hype educational
framing (no YMYL guarantee claims).
"""
from __future__ import annotations

import re
import urllib.parse
from typing import Any, Dict

from agents.monetization_shield import sanitize_ymyl_finance

BRAND_DNA: Dict[str, Dict[str, str]] = {
    "butterfly_academy": {
        "base_url": "https://butterfly-markets.pages.dev",
        "tone": "calm_educational",
        "disclaimer": "Educational market breakdown only — not financial advice.",
    },
    "butterfly_crashes": {
        "base_url": "https://butterfly-markets.pages.dev",
        "tone": "documentary_analytical",
        "disclaimer": "Historical market case study for educational purposes only.",
    },
    "kuro_anime": {
        "base_url": "https://youtube.com/@learnwithButterfly",
        "tone": "cinematic_story",
        "disclaimer": "Original fictional anime series by AIRA Studio.",
    },
}


def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (text or "video").lower()).strip("_")[:48] or "video"


def build_funnel_cta(
    brand_key: str,
    channel_id: str,
    video_title: str,
    lesson_hook: str = "Practice this exact market pattern free with interactive charts",
) -> Dict[str, Any]:
    """Return YPP-safe UTM link, pinned comment, and description footer."""
    dna = BRAND_DNA.get(brand_key, BRAND_DNA["butterfly_academy"])
    slug = _slugify(video_title)
    utm = urllib.parse.urlencode({
        "utm_source": "youtube",
        "utm_medium": "pinned_cta",
        "utm_campaign": _slugify(channel_id),
        "utm_content": slug,
    })
    tracked_url = f"{dna['base_url']}?{utm}"
    safe_hook, ymyl_hits = sanitize_ymyl_finance(lesson_hook)

    pinned_comment = f"{safe_hook} -> {tracked_url}\n\n({dna['disclaimer']})"
    description_block = (
        f"Learn step-by-step: {tracked_url}\n"
        f"Note: {dna['disclaimer']}"
    )
    return {
        "ok": True,
        "brand_key": brand_key,
        "tracked_url": tracked_url,
        "pinned_comment": pinned_comment,
        "description_block": description_block,
        "ymyl_sanitized_count": len(ymyl_hits),
        "agent": "Monetizer + Vault",
    }
