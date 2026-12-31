"""AIRA Studio OS v36.3 — Real-Benefit 6-Hourly Autonomous Agent Council (Echo + Soren + Zed 0.5-Gap + AIRA Judgement).

Every 6 hours (₹0 on GitHub Actions):
1. Echo (Memory Archivist): Audits last 14 days in history.json & SQLite memory to flag repeat topics & recurring faults.
2. Soren (Data Lead): Computes per-brand script quality, visual scores, and duration/views signals.
3. Zed (Ruthless 0.5-Gap Critic): Even on 9.5/10 outputs, pinpoints the exact missing 0.5 gap and concrete fix.
4. AIRA (Chief of Staff): Issues final verdict -> writes machine-readable rules to data/council_directives.json
   (read directly by Kael in story_room.py on the next render!) and posts a crisp summary to Telegram HQ.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "agents") not in sys.path:
    sys.path.insert(0, str(ROOT / "agents"))

HISTORY_PATH = ROOT / "data" / "history.json"
DIRECTIVES_PATH = ROOT / "data" / "council_directives.json"
CONFIG_PATH = ROOT / "studio-config.json"

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "your", "into", "about",
    "mein", "aur", "hai", "hain", "nahi", "kya", "kaise", "kyun", "par", "liye",
    "tum", "aap", "ek", "ko", "ki", "ka", "ke", "se", "pe", "jo", "toh", "bhi",
    "shorts", "short", "story", "video", "part", "day", "rule", "secret",
}


def _load_json(path: Path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def _extract_keywords(text: str) -> list[str]:
    words = re.findall(r"[a-zA-Z]{4,}", (text or "").lower())
    return [w for w in words if w not in STOPWORDS]


def run_echo_memory_audit(reels: list[dict]) -> dict:
    """Echo: Detects repeated topics/keywords per brand over the last 25 reels so Kael NEVER repeats."""
    by_brand: dict[str, list[dict]] = collections.defaultdict(list)
    for r in reels[-60:]:
        bid = str(r.get("brand_id") or "")
        if bid:
            by_brand[bid].append(r)

    brand_repeats: dict[str, list[str]] = {}
    recent_titles: dict[str, list[str]] = {}
    for bid, items in by_brand.items():
        recent = items[-12:]
        recent_titles[bid] = [str(x.get("title") or x.get("topic") or "")[:64] for x in recent[-5:]]
        kw_counts = collections.Counter()
        for it in recent:
            seen = set(_extract_keywords(f"{it.get('title', '')} {it.get('topic', '')}"))
            for kw in seen:
                kw_counts[kw] += 1
        # Flag any keyword appearing 2+ times in last 12 uploads (catches "gusse" repeating!)
        banned = [kw for kw, cnt in kw_counts.most_common(8) if cnt >= 2]
        # Also include top keywords from the very last 2 uploads so consecutive days never overlap
        for it in recent[-2:]:
            for kw in _extract_keywords(str(it.get("title") or ""))[:3]:
                if kw not in banned:
                    banned.append(kw)
        brand_repeats[bid] = banned[:10]

    # Log to SQLite memory if available
    try:
        from rinnsal_sqlite_memory import log_event
        log_event("echo_council_audit", json.dumps({"brands_audited": len(by_brand), "repeats": brand_repeats}))
    except Exception:
        pass

    return {"brand_banned_keywords": brand_repeats, "recent_titles": recent_titles}


def run_soren_data_audit(reels: list[dict], config: dict) -> dict:
    """Soren: Computes per-brand quality, duration sweet-spot (30-45s), and low-score alerts."""
    enabled_ids = {b["id"]: b.get("name", b["id"]) for b in config.get("brands", []) if b.get("enabled")}
    stats = {}
    for bid, bname in enabled_ids.items():
        items = [r for r in reels[-80:] if r.get("brand_id") == bid][-10:]
        if not items:
            stats[bid] = {"name": bname, "count": 0, "avg_script": 0.0, "avg_dur": 0.0, "low_script_count": 0}
            continue
        q_scores = [float(r.get("quality_score") or 0) for r in items]
        durs = [float(r.get("duration") or 0) for r in items if r.get("duration")]
        stats[bid] = {
            "name": bname,
            "count": len(items),
            "avg_script": round(sum(q_scores) / max(1, len(q_scores)), 2),
            "avg_dur": round(sum(durs) / max(1, len(durs)), 1) if durs else 0.0,
            "low_script_count": sum(1 for q in q_scores if q < 7.0),
        }
    return stats


def run_zed_half_point_critique(echo_data: dict, soren_stats: dict, use_llm: bool = True) -> dict:
    """Zed: Ruthless 0.5-Gap Fault-Finder — finds exact missing 0.5 even on 9.5/10 outputs."""
    deterministic_findings = []
    for bid, st in soren_stats.items():
        banned = echo_data["brand_banned_keywords"].get(bid, [])
        if st["low_script_count"] > 0:
            deterministic_findings.append(
                f"{st['name']}: {st['low_script_count']} weak scripts (<7/10) detected — enforce punchy 2s cold-viewer hook & zero generic filler."
            )
        if banned:
            deterministic_findings.append(
                f"{st['name']}: Repeat theme risk ({', '.join(banned[:4])}) — ban these keywords on next 3 uploads."
            )
        if st["avg_dur"] and (st["avg_dur"] < 25 or st["avg_dur"] > 58):
            deterministic_findings.append(
                f"{st['name']}: Avg duration {st['avg_dur']}s outside 30-45s Shorts retention sweet spot — tighten pacing."
            )
    if not deterministic_findings:
        deterministic_findings.append(
            "All active channels healthy (9.5/10 baseline) — 0.5-gap target: sharpen first 1.5s visual pattern interrupt & end-question comment trigger."
        )

    zed_summary = deterministic_findings[0]
    actionable_rules = [
        "Open frame 0:00-0:02 with an immediate tension/curiosity visual + spoken hook (zero slow intro).",
        "Keep Shorts tightly paced inside 30-45s with hard visual cuts every 2.5-3.5s.",
        "Never reuse any Echo-banned keyword or theme from the last 12 uploads.",
    ]

    if use_llm:
        try:
            from llm_failover_router import call_llm_json
            sys_p = (
                "You are Zed, ruthless 0.5-Gap Fault-Finder of AIRA Studio OS. "
                "Even if a channel scores 9.5/10, find the exact missing 0.5 gap preventing 100K+ Shorts views. "
                "Return STRICT JSON: {\"gap_verdict\": \"1 crisp sentence\", \"rules\": [\"rule1\", \"rule2\", \"rule3\"]}"
            )
            usr_p = (
                f"Soren Stats: {json.dumps(soren_stats)}\n"
                f"Echo Repeat Risks: {json.dumps(echo_data['brand_banned_keywords'])}\n"
                f"Deterministic Flags: {json.dumps(deterministic_findings)}"
            )
            res = call_llm_json(sys_p, usr_p, max_tokens=450)
            if isinstance(res, dict) and res.get("gap_verdict"):
                zed_summary = str(res["gap_verdict"]).strip()[:220]
                if isinstance(res.get("rules"), list) and len(res["rules"]) >= 2:
                    actionable_rules = [str(x).strip()[:160] for x in res["rules"][:4]]
        except Exception as exc:
            print(f"[ZED COUNCIL] LLM offline/skipped ({exc}); using deterministic 0.5-gap audit.")

    return {
        "gap_verdict": zed_summary,
        "findings": deterministic_findings[:6],
        "rules": actionable_rules,
    }


def run_council_session(dry_run: bool = False, send_telegram: bool = True) -> dict:
    """Runs full Echo -> Soren -> Zed -> AIRA Council debate and persists data/council_directives.json."""
    config = _load_json(CONFIG_PATH, {"brands": []})
    history = _load_json(HISTORY_PATH, {"reels": []})
    reels = history.get("reels") or []

    echo_data = run_echo_memory_audit(reels)
    soren_stats = run_soren_data_audit(reels, config)
    zed_out = run_zed_half_point_critique(echo_data, soren_stats, use_llm=(not dry_run))

    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
    directives = {
        "version": "36.3",
        "updated_at": now_iso,
        "participants": ["Echo (Memory)", "Soren (Data)", "Zed (0.5-Gap)", "AIRA (Judgement)"],
        "aira_verdict": zed_out["gap_verdict"],
        "global_rules": zed_out["rules"],
        "findings": zed_out["findings"],
        "brand_banned_keywords": echo_data["brand_banned_keywords"],
        "soren_snapshot": soren_stats,
    }
    DIRECTIVES_PATH.parent.mkdir(parents=True, exist_ok=True)
    DIRECTIVES_PATH.write_text(json.dumps(directives, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[AIRA COUNCIL v36.3] Saved directives -> {DIRECTIVES_PATH} ({len(zed_out['rules'])} rules)")

    if send_telegram and not dry_run:
        try:
            from telegram_hq_boardroom import post_to_topic
            lines = [
                "🏛️ *AIRA 6-Hourly Agent Council Verdict (v36.3)*",
                f"• *Zed 0.5-Gap:* {zed_out['gap_verdict']}",
                f"• *Echo Memory Lock:* {sum(len(v) for v in echo_data['brand_banned_keywords'].values())} repeat keywords blocked",
                "• *AIRA Next-Run Directives:*",
            ] + [f"  {i+1}. {r}" for i, r in enumerate(zed_out["rules"][:3])]
            post_to_topic("daily-briefing", "\n".join(lines))
        except Exception as exc:
            print(f"[AIRA COUNCIL] Telegram notify skipped: {exc}")

    return directives


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Run offline deterministic council test without Telegram/LLM")
    parser.add_argument("--no-telegram", action="store_true", help="Skip Telegram post")
    args = parser.parse_args()
    out = run_council_session(dry_run=args.dry_run, send_telegram=not args.no_telegram)
    print(json.dumps({"aira_verdict": out["aira_verdict"], "rules": out["global_rules"]}, indent=2))


if __name__ == "__main__":
    main()
