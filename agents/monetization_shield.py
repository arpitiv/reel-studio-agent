#!/usr/bin/env python3
"""
AIRA Studio OS v33.1 — YouTube Monetization Shield Gate (Zed + Vault)
=====================================================================
Hard pre-upload gate built specifically for YouTube's Inauthentic / Generic or
Repetitive Content & Altered/Synthetic Media YPP policies (2025-2026):
  1. Anti-Template Similarity Fingerprint vs. last 20 uploads on same channel
  2. Research-Backed Originality & Anti-Slop Cliché Gate
  3. Butterfly YMYL / Finance Safety Filter (rewrites advice claims -> educational)
  4. Stylized-First & Auto-Disclosure Flag (`containsSyntheticMedia`)
  5. Copyright-Safe Audio Source Verification (bundled assets or Openverse CC0/BY)
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_HISTORY_PATH = ROOT / "data" / "channel_publish_history.json"

SLOP_CLICHES = [
    "smash that bell",
    "like and subscribe",
    "what's up guys",
    "top 5 facts you didn't know",
    "number 1 will shock you",
    "subscribe for more amazing facts",
]

YMYL_RISKY_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bguaranteed\s+(returns?|profits?|income)\b", re.I), "historical risk-adjusted outcomes"),
    (re.compile(r"\b100%\s+(profit|safe|sure\s*shot)\b", re.I), "probabilistic market behavior"),
    (re.compile(r"\bbuy\s+this\s+(stock|coin|share)\s+now\b", re.I), "study how this asset behaves"),
    (re.compile(r"\bthis\s+is\s+financial\s+advice\b", re.I), "this is an educational case study"),
    (re.compile(r"\bsure\s*shot\s+(call|tip|multibagger)\b", re.I), "historical case study"),
]

SAFE_STYLIZED_MODES = {"butterfly_motion", "vox_doc", "anime_25d", "kinetic_caption", "manga_2d", "manim_chart"}


def _trigrams(text: str) -> Set[str]:
    clean = re.sub(r"[^a-z0-9\u0900-\u097f]+", " ", (text or "").lower()).strip()
    if len(clean) < 3:
        return {clean} if clean else set()
    return {clean[i : i + 3] for i in range(len(clean) - 2)}


def jaccard_similarity(a: str, b: str) -> float:
    sa, sb = _trigrams(a), _trigrams(b)
    if not sa or not sb:
        return 0.0
    return round(len(sa & sb) / float(len(sa | sb)), 4)


def sanitize_ymyl_finance(text: str) -> Tuple[str, List[str]]:
    """Detect and safely rewrite YMYL financial advice claims into educational framing."""
    found: List[str] = []
    out = text or ""
    for pat, replacement in YMYL_RISKY_PATTERNS:
        if pat.search(out):
            found.append(pat.pattern)
            out = pat.sub(replacement, out)
    return out, found


def load_channel_history(channel_id: str, history_path: Path | str = DEFAULT_HISTORY_PATH) -> List[Dict[str, Any]]:
    path = Path(history_path)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return list(data.get(channel_id, []))[-20:]
    except Exception:
        return []


def record_published_fingerprint(
    channel_id: str,
    title: str,
    script: str,
    visual_mode: str,
    history_path: Path | str = DEFAULT_HISTORY_PATH,
) -> None:
    path = Path(history_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data: Dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    items = list(data.get(channel_id, []))
    items.append({
        "title": title,
        "script_head": (script or "")[:600],
        "visual_mode": visual_mode,
        "ts_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    })
    data[channel_id] = items[-20:]
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def audit_monetization_safety(
    channel_id: str,
    title: str,
    script: str,
    visual_mode: str = "butterfly_motion",
    uses_realistic_ai_footage: bool = False,
    audio_sources: Optional[List[str]] = None,
    research_sources: Optional[List[str]] = None,
    history_path: Path | str = DEFAULT_HISTORY_PATH,
    similarity_block_threshold: float = 0.72,
) -> Dict[str, Any]:
    """Run all 5 YouTube YPP Monetization Shield checks before upload."""
    blockers: List[str] = []
    warnings: List[str] = []
    score = 10.0

    # 1. Anti-template similarity vs last 20 uploads
    history = load_channel_history(channel_id, history_path=history_path)
    max_sim = 0.0
    most_similar_title = ""
    combined_now = f"{title}\n{(script or '')[:600]}"
    for prev in history:
        prev_txt = f"{prev.get('title', '')}\n{prev.get('script_head', '')}"
        sim = jaccard_similarity(combined_now, prev_txt)
        if sim > max_sim:
            max_sim = sim
            most_similar_title = str(prev.get("title", ""))
    if max_sim >= similarity_block_threshold:
        blockers.append(
            f"Inauthentic/Repetitive risk: {max_sim:.2f} similarity with recent upload '{most_similar_title}'"
        )
        score -= 4.0
    elif max_sim >= 0.55:
        warnings.append(f"Moderate similarity ({max_sim:.2f}) with '{most_similar_title}' — diversify hook/layout")
        score -= 1.0

    # 2. Anti-slop cliche & originality density check
    low_script = (script or "").lower()
    hit_cliches = [c for c in SLOP_CLICHES if c in low_script]
    if hit_cliches:
        blockers.append(f"Mass-produced slop phrases detected: {', '.join(hit_cliches)}")
        score -= 2.5
    if len((script or "").split()) < 25:
        blockers.append("Script too thin (<25 words) — low original value risk for YPP")
        score -= 2.5
    if not research_sources:
        warnings.append("No explicit research_sources attached (attach live facts for documentary/finance niches)")
        score -= 0.5

    # 3. YMYL / Finance Safety Filter
    sanitized_script, ymyl_hits = sanitize_ymyl_finance(script)
    if ymyl_hits:
        blockers.append(
            f"YMYL Finance Policy Risk: {len(ymyl_hits)} advice/guarantee claim(s) detected (auto-sanitized draft provided)"
        )
        score -= 3.0

    # 4. Stylized-first & Altered/Synthetic Media disclosure flag
    needs_disclosure = bool(uses_realistic_ai_footage)
    if not uses_realistic_ai_footage and visual_mode not in SAFE_STYLIZED_MODES:
        warnings.append(f"Visual mode '{visual_mode}' not in stylized-safe allowlist; verify synthetic disclosure")
        score -= 0.5

    # 5. Copyright-safe audio verification
    bad_audio = []
    for src in (audio_sources or []):
        s = str(src).lower()
        if not any(tok in s for tok in ("assets/", "resources/", "openverse", "cc0", "cc-by", "kokoro", "edge_tts", "gemini_tts", "local_synth")):
            bad_audio.append(src)
    if bad_audio:
        blockers.append(f"Unverified/copyright-risk audio source(s): {', '.join(bad_audio)}")
        score -= 3.5

    final_score = round(max(0.0, min(10.0, score)), 2)
    return {
        "approved": len(blockers) == 0 and final_score >= 8.0,
        "score": final_score,
        "blockers": blockers,
        "warnings": warnings,
        "max_similarity_last20": max_sim,
        "contains_synthetic_media_flag": needs_disclosure,
        "sanitized_script": sanitized_script,
        "ymyl_rewrites_count": len(ymyl_hits),
        "agent": "Vault + Zed (Monetization Shield)",
    }
