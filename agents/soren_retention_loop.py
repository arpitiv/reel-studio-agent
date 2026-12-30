#!/usr/bin/env python3
"""
AIRA Studio OS v33.1 — Soren YouTube Retention Loop & 10,000-Unit Quota Guard
=============================================================================
Absorbed from pauling-ai/youtube-mcp-server + CaiqueDourado/youtube-retention-csv:
  1. Hard client-side YouTube Data API v3 quota tracker (10,000 units/day per
     GCP project; upload=1,600, search=100, write=50, read=1) with hard-stop
     before exhaustion so uploads never silently crash.
  2. Retention curve analyzer: finds exact drop-off second & emits concrete
     next-video hook/pacing directives for Kael & Ryu.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_QUOTA_PATH = ROOT / "data" / "yt_quota_state.json"

YT_QUOTA_COSTS: Dict[str, int] = {
    "upload": 1600,
    "search": 100,
    "write": 50,
    "read": 1,
}


def _today_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


class YouTubeQuotaGuard:
    """Tracks daily 10,000-unit quota per GCP project and hard-blocks overflow."""

    def __init__(self, state_path: Path | str = DEFAULT_QUOTA_PATH, daily_limit: int = 10000) -> None:
        self.state_path = Path(state_path)
        self.daily_limit = int(daily_limit)
        self.state = self._load()

    def _load(self) -> Dict[str, Any]:
        today = _today_utc()
        if self.state_path.exists():
            try:
                raw = json.loads(self.state_path.read_text(encoding="utf-8"))
                if raw.get("date") == today:
                    return raw
            except Exception:
                pass
        return {"date": today, "projects": {}}

    def _save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(self.state, indent=2), encoding="utf-8")

    def remaining(self, project_id: str = "gcp_primary") -> int:
        used = int(self.state["projects"].get(project_id, 0))
        return max(0, self.daily_limit - used)

    def can_consume(self, operation: str, project_id: str = "gcp_primary") -> bool:
        cost = YT_QUOTA_COSTS.get(operation, 1)
        return self.remaining(project_id) >= cost

    def consume(self, operation: str, project_id: str = "gcp_primary") -> Dict[str, Any]:
        cost = YT_QUOTA_COSTS.get(operation, 1)
        used = int(self.state["projects"].get(project_id, 0))
        if used + cost > self.daily_limit:
            return {
                "allowed": False,
                "project_id": project_id,
                "operation": operation,
                "cost": cost,
                "used": used,
                "remaining": max(0, self.daily_limit - used),
                "reason": "daily_quota_hard_stop",
            }
        self.state["projects"][project_id] = used + cost
        self._save()
        return {
            "allowed": True,
            "project_id": project_id,
            "operation": operation,
            "cost": cost,
            "used": used + cost,
            "remaining": self.daily_limit - (used + cost),
        }


def analyze_retention_curve(points: List[Tuple[float, float]]) -> Dict[str, Any]:
    """Identify the steepest viewer drop-off second and return actionable directives."""
    if not points or len(points) < 2:
        return {"ok": False, "error": "insufficient_points"}

    ordered = sorted((float(t), float(pct)) for t, pct in points)
    max_drop = 0.0
    drop_from_s = ordered[0][0]
    drop_to_s = ordered[1][0]

    for i in range(len(ordered) - 1):
        t0, p0 = ordered[i]
        t1, p1 = ordered[i + 1]
        drop = p0 - p1
        if drop > max_drop:
            max_drop = drop
            drop_from_s, drop_to_s = t0, t1

    avg_pct = round(sum(p for _, p in ordered) / float(len(ordered)), 2)
    directives: List[str] = []
    if drop_to_s <= 4.0 and max_drop >= 12.0:
        directives.append(
            f"HOOK FAILURE at {drop_from_s:.1f}s-{drop_to_s:.1f}s (-{max_drop:.1f}%): "
            "Kael must cut intro to <1.2s and open mid-conflict; Ryu adds crash_zoom + whoosh."
        )
    elif max_drop >= 10.0:
        directives.append(
            f"MID-VIDEO DROP at {drop_from_s:.1f}s-{drop_to_s:.1f}s (-{max_drop:.1f}%): "
            "Ryu must insert a 1.8s visual pattern interrupt / B-roll switch before this second."
        )
    else:
        directives.append("Retention curve stable — lock current hook pacing and replicate beat cadence.")

    return {
        "ok": True,
        "avg_retention_pct": avg_pct,
        "steepest_drop_pct": round(max_drop, 2),
        "drop_window_s": [drop_from_s, drop_to_s],
        "directives_for_kael_ryu": directives,
        "agent": "Soren (Retention Loop)",
    }
