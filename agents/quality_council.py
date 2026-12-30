#!/usr/bin/env python3
"""
AIRA Studio OS v33.1 — Zed Chief Fault-Finder & All-Agent /10 Quality Council
=============================================================================
Every specialist rates the candidate video out of 10:
  - Kael  (Story / Hook / Anti-Cliché)
  - Lyra  (Audio / Multi-Voice / LUFS)
  - Ryu   (Pacing / Beat-Snap / Motion)
  - Vex   (Visual Contact-Sheet QA)
  - Nova  (Packaging / Title CTR / Humanizer)
  - Vault (YouTube Monetization Shield — hard veto on YPP blockers)

Zed aggregates scores. If weighted average < 8.5/10 OR any specialist < 7.5 OR
Monetization Shield fails, Zed writes an exact Fault + Fix Ticket and runs up
to `max_retries=2` silent auto-fixes. If still failing after 2 retries, upload
is BLOCKED and a MAJOR_ALERT payload is returned for Telegram #alerts-major.
"""
from __future__ import annotations

import copy
import datetime as dt
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from agents.monetization_shield import DEFAULT_HISTORY_PATH, audit_monetization_safety


def _score_kael(pkg: Dict[str, Any]) -> Dict[str, Any]:
    script = str(pkg.get("script", ""))
    words = script.split()
    issues: List[str] = []
    score = 9.5
    if len(words) < 30:
        issues.append("Script too short (<30 words) for strong narrative arc")
        score -= 2.5
    first_line = (script.splitlines() or [""])[0].strip()
    if len(first_line.split()) > 22:
        issues.append("Opening hook exceeds 22 words — tighten for 3-second hold")
        score -= 1.0
    if "in this video we will" in script.lower() or "welcome back to" in script.lower():
        issues.append("Slow generic intro detected — start mid-action")
        score -= 2.0
    return {"agent": "Kael", "score": round(max(0.0, score), 2), "issues": issues}


def _score_lyra(pkg: Dict[str, Any]) -> Dict[str, Any]:
    audio = pkg.get("audio_meta", {}) or {}
    issues: List[str] = []
    score = 9.4
    if not audio.get("ok", True):
        issues.append("Audio render failed or missing")
        score -= 5.0
    lufs = float(audio.get("target_lufs", -14.0))
    if abs(lufs - (-14.0)) > 2.5:
        issues.append(f"Loudness off YouTube -14 LUFS target (got {lufs})")
        score -= 1.5
    return {"agent": "Lyra", "score": round(max(0.0, score), 2), "issues": issues}


def _score_ryu(pkg: Dict[str, Any]) -> Dict[str, Any]:
    shots = pkg.get("beat_plan", []) or []
    issues: List[str] = []
    score = 9.3
    if len(shots) < 2:
        issues.append("Fewer than 2 visual beats — slideshow risk")
        score -= 2.5
    return {"agent": "Ryu", "score": round(max(0.0, score), 2), "issues": issues}


def _score_vex(pkg: Dict[str, Any]) -> Dict[str, Any]:
    qa = pkg.get("visual_qa", {}) or {}
    score = float(qa.get("score", 9.0))
    issues = list(qa.get("issues", []))
    return {"agent": "Vex", "score": round(max(0.0, min(10.0, score)), 2), "issues": issues}


def _score_nova(pkg: Dict[str, Any]) -> Dict[str, Any]:
    title = str(pkg.get("title", "")).strip()
    issues: List[str] = []
    score = 9.2
    if len(title) < 12 or len(title) > 78:
        issues.append(f"Title length {len(title)} outside optimal 12-78 char YouTube CTR window")
        score -= 1.8
    if title.isupper():
        issues.append("ALL CAPS title hurts organic trust/CTR")
        score -= 1.2
    return {"agent": "Nova", "score": round(max(0.0, score), 2), "issues": issues}


def _default_auto_fixer(pkg: Dict[str, Any], tickets: List[Dict[str, Any]], shield_res: Dict[str, Any]) -> Dict[str, Any]:
    """Deterministic minor auto-fixer for YMYL phrases, slow intros, and long titles."""
    fixed = copy.deepcopy(pkg)
    if shield_res.get("ymyl_rewrites_count", 0) > 0:
        fixed["script"] = shield_res["sanitized_script"]
    # Strip slow generic intros
    fixed["script"] = str(fixed.get("script", "")).replace("Welcome back to my channel.", "").strip()
    title = str(fixed.get("title", "")).strip()
    if len(title) > 78:
        fixed["title"] = title[:74].rstrip() + "..."
    return fixed


def evaluate_with_quality_council(
    package: Dict[str, Any],
    min_avg_score: float = 8.5,
    min_single_score: float = 7.5,
    max_retries: int = 2,
    fixer_fn: Optional[Callable[[Dict[str, Any], List[Dict[str, Any]], Dict[str, Any]], Dict[str, Any]]] = None,
    history_path: Path | str = DEFAULT_HISTORY_PATH,
) -> Dict[str, Any]:
    """Run All-Agent /10 Council + Zed Fault-Finder with max 2 silent auto-retries."""
    current = copy.deepcopy(package)
    fixer = fixer_fn or _default_auto_fixer
    attempt_logs: List[Dict[str, Any]] = []

    for attempt in range(max_retries + 1):
        shield = audit_monetization_safety(
            channel_id=str(current.get("channel_id", "default_yt")),
            title=str(current.get("title", "")),
            script=str(current.get("script", "")),
            visual_mode=str(current.get("visual_mode", "butterfly_motion")),
            uses_realistic_ai_footage=bool(current.get("uses_realistic_ai_footage", False)),
            audio_sources=current.get("audio_sources") or ["assets/bgm/default.mp3", "edge_tts"],
            research_sources=current.get("research_sources"),
            history_path=history_path,
        )
        ratings = [
            _score_kael(current),
            _score_lyra(current),
            _score_ryu(current),
            _score_vex(current),
            _score_nova(current),
            {
                "agent": "Vault",
                "score": shield["score"],
                "issues": shield["blockers"] + shield["warnings"],
            },
        ]
        avg_score = round(sum(r["score"] for r in ratings) / float(len(ratings)), 2)
        min_seen = min(r["score"] for r in ratings)

        tickets: List[Dict[str, Any]] = []
        for r in ratings:
            if r["issues"] or r["score"] < min_single_score:
                tickets.append({
                    "target_agent": r["agent"],
                    "score": r["score"],
                    "exact_faults": r["issues"] or [f"Score {r['score']} below {min_single_score} floor"],
                    "exact_fix_action": f"Auto-revise {r['agent']} output and re-run gate",
                })

        approved = shield["approved"] and avg_score >= min_avg_score and min_seen >= min_single_score
        attempt_logs.append({
            "attempt": attempt,
            "avg_score": avg_score,
            "min_score": min_seen,
            "shield_approved": shield["approved"],
            "approved": approved,
            "ratings": ratings,
            "tickets": tickets,
        })

        if approved:
            return {
                "approved": True,
                "action": "UPLOAD_READY",
                "avg_score": avg_score,
                "retries_used": attempt,
                "final_package": current,
                "contains_synthetic_media_flag": shield["contains_synthetic_media_flag"],
                "attempt_logs": attempt_logs,
                "major_alert": None,
            }

        if attempt < max_retries:
            current = fixer(current, tickets, shield)

    # Failed even after max_retries -> BLOCK upload + emit MAJOR_ALERT
    last = attempt_logs[-1]
    return {
        "approved": False,
        "action": "BLOCK_UPLOAD_HOLD_IN_DRAFTS",
        "avg_score": last["avg_score"],
        "retries_used": max_retries,
        "final_package": current,
        "attempt_logs": attempt_logs,
        "major_alert": {
            "severity": "MAJOR_ALERT",
            "reason": f"Quality Council blocked upload after {max_retries} retries (avg={last['avg_score']}/10)",
            "tickets": last["tickets"],
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        },
    }
