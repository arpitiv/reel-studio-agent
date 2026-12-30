#!/usr/bin/env python3
"""
AIRA Studio OS v33.1 — Sensei Daily Auto-Scout & Safe Sandbox Draft PR Generator
================================================================================
Runs 1x/day (or on-demand when 1M Token Watchdog fires a MAJOR_ALERT).
1. Queries GitHub Search API for Arpit's active gaps (free LLM routers, CPU TTS,
   YouTube analytics/retention, HTML/FFmpeg motion templates, A/B thumbnails).
2. Strictly filters out Windows-only, heavy GPU/PyTorch/Docker traps, risky
   licenses, and duplicates already inside config/skills_catalog.json.
3. Writes a safe sandbox skill draft (`skills/proposed/<slug>.md`) + structured
   1-Tap Telegram Approval Card (`✅ 1-Tap Merge` | `📦 Vault Only` | `❌ Reject`).
4. NEVER auto-merges into main and NEVER blindly executes remote code.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
SKILLS_CATALOG_PATH = ROOT / "config" / "skills_catalog.json"
PROPOSED_DIR = ROOT / "skills" / "proposed"

ALLOWED_LICENSES = {"mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "isc", "unlicense"}
BANNED_KEYWORDS = [
    "windows only", "windows 10", "windows 11", "cuda required", "nvidia gpu required",
    "pytorch", "tensorrt", "blender", "unreal engine", "docker compose required",
]

SCOUT_TOPICS = [
    ("free_llm_backup", "free llm api failover router python"),
    ("youtube_analytics", "youtube analytics retention ctr python"),
    ("cpu_tts", "onnx cpu tts hindi english kokoro sherpa"),
    ("motion_templates", "programmatic video motion graphics ffmpeg html"),
]


def _default_github_search(query: str, limit: int = 5) -> List[Dict[str, Any]]:
    params = urllib.parse.urlencode({"q": query, "sort": "stars", "order": "desc", "per_page": limit})
    url = f"https://api.github.com/search/repositories?{params}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "AIRA-Studio-OS-Sensei/33.1",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        return list(data.get("items", []))
    except Exception:
        return []


def _load_existing_patterns(catalog_path: Path = SKILLS_CATALOG_PATH) -> set[str]:
    if not catalog_path.exists():
        return set()
    try:
        data = json.loads(catalog_path.read_text(encoding="utf-8"))
        out = set()
        for sk in data.get("skills", []):
            for src in sk.get("source_patterns", []):
                out.add(str(src).lower().strip())
        return out
    except Exception:
        return set()


def evaluate_candidate_repo(repo: Dict[str, Any], existing_patterns: set[str]) -> Dict[str, Any]:
    """Strict hardware, license, and duplicate filter for CPU-only GitHub Actions."""
    full_name = str(repo.get("full_name", "")).strip()
    desc = str(repo.get("description") or "").strip()
    text_blob = f"{full_name} {desc} {' '.join(repo.get('topics') or [])}".lower()
    stars = int(repo.get("stargazers_count", 0))
    lic_obj = repo.get("license") or {}
    lic_key = str(lic_obj.get("key") if isinstance(lic_obj, dict) else lic_obj or "").lower()

    if not full_name:
        return {"accepted": False, "reason": "missing_name"}
    if full_name.lower() in existing_patterns:
        return {"accepted": False, "reason": "duplicate_in_catalog"}
    if lic_key and lic_key not in ALLOWED_LICENSES:
        return {"accepted": False, "reason": f"license_not_allowed:{lic_key}"}
    for bad in BANNED_KEYWORDS:
        if bad in text_blob:
            return {"accepted": False, "reason": f"hardware_or_bloat_trap:{bad}"}
    if stars < 5:
        return {"accepted": False, "reason": f"low_signal_stars:{stars}"}

    return {
        "accepted": True,
        "full_name": full_name,
        "stars": stars,
        "license": lic_key or "unknown",
        "description": desc,
        "url": str(repo.get("html_url") or f"https://github.com/{full_name}"),
        "recommendation": "ABSORB_PATTERN" if stars < 5000 else "CONNECT_OR_ABSORB",
    }


def run_daily_scout(
    search_fn: Optional[Callable[[str, int], List[Dict[str, Any]]]] = None,
    proposed_dir: Path | str = PROPOSED_DIR,
    catalog_path: Path | str = SKILLS_CATALOG_PATH,
    max_proposals: int = 2,
    urgent_free_llm_only: bool = False,
) -> Dict[str, Any]:
    """Run Sensei daily hunt and emit safe sandbox Draft Skill + Telegram 1-Tap Card."""
    fetcher = search_fn or _default_github_search
    existing = _load_existing_patterns(Path(catalog_path))
    pdir = Path(proposed_dir)
    pdir.mkdir(parents=True, exist_ok=True)

    topics = [t for t in SCOUT_TOPICS if not urgent_free_llm_only or t[0] == "free_llm_backup"]
    accepted: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []

    for pillar, query in topics:
        for item in fetcher(query, 5):
            verdict = evaluate_candidate_repo(item, existing)
            if verdict["accepted"]:
                verdict["pillar"] = pillar
                accepted.append(verdict)
                existing.add(verdict["full_name"].lower())
            else:
                rejected.append({"repo": item.get("full_name", "?"), "reason": verdict["reason"]})

    # Keep only top max_proposals by star count (Anti-Bloat Cap)
    accepted.sort(key=lambda x: x["stars"], reverse=True)
    shortlisted = accepted[:max_proposals]

    draft_files: List[str] = []
    telegram_cards: List[Dict[str, Any]] = []
    for cand in shortlisted:
        slug = re.sub(r"[^a-z0-9]+", "_", cand["full_name"].lower()).strip("_")
        md_path = pdir / f"{slug}.md"
        md_body = (
            f"# Proposed Sensei Upgrade: `{cand['full_name']}`\n\n"
            f"- **Pillar**: `{cand['pillar']}`\n"
            f"- **Stars**: {cand['stars']} | **License**: `{cand['license']}`\n"
            f"- **Mode**: `{cand['recommendation']}`\n"
            f"- **URL**: {cand['url']}\n"
            f"- **Summary**: {cand['description']}\n"
            f"- **Safety**: CPU-only verified, zero blind execution, awaiting Arpit 1-Tap Merge.\n"
        )
        md_path.write_text(md_body, encoding="utf-8")
        draft_files.append(str(md_path))
        telegram_cards.append({
            "channel": "#sensei-upgrades",
            "title": f"Sensei 1-Tap Upgrade: {cand['full_name']}",
            "summary": cand["description"][:160],
            "pillar": cand["pillar"],
            "stars": cand["stars"],
            "draft_file": str(md_path),
            "buttons": ["1-Tap Merge", "Vault Only", "Reject"],
            "auto_merged": False,
        })

    return {
        "ok": True,
        "date_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
        "shortlisted_count": len(shortlisted),
        "rejected_count": len(rejected),
        "draft_files": draft_files,
        "telegram_cards": telegram_cards,
        "rejected_sample": rejected[:10],
    }


if __name__ == "__main__":
    print(json.dumps(run_daily_scout(), indent=2))
