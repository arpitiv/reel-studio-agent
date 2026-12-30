#!/usr/bin/env python3
"""
AIRA Studio OS v33.2 — Dispatcher Multi-Project YouTube Quota Rotator
=====================================================================
Solves the 10,000-unit/day (~6 uploads/day) per-GCP-project YouTube API ceiling:
  1. Rotates silently across multiple configured GCP projects (gcp_1 -> gcp_2 -> ...)
     using Soren's hard-stop YouTubeQuotaGuard.
  2. Enforces minimum staggered upload spacing per channel (default 45 min) to
     avoid spam-burst flags.
  3. If all projects hit daily quota, queues overflow safely for next UTC day.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from agents.soren_retention_loop import DEFAULT_QUOTA_PATH, YouTubeQuotaGuard

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCHEDULE_PATH = ROOT / "data" / "dispatcher_schedule.json"


class MultiProjectYTDispatcher:
    def __init__(
        self,
        project_ids: Optional[List[str]] = None,
        quota_path: Path | str = DEFAULT_QUOTA_PATH,
        schedule_path: Path | str = DEFAULT_SCHEDULE_PATH,
        min_gap_minutes: int = 45,
    ) -> None:
        self.project_ids = project_ids or ["gcp_project_1", "gcp_project_2", "gcp_project_3"]
        self.quota = YouTubeQuotaGuard(state_path=quota_path, daily_limit=10000)
        self.schedule_path = Path(schedule_path)
        self.min_gap_minutes = int(min_gap_minutes)
        self.schedule = self._load_schedule()

    def _load_schedule(self) -> Dict[str, Any]:
        if self.schedule_path.exists():
            try:
                return json.loads(self.schedule_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {"last_upload_utc": {}, "overflow_queue": []}

    def _save_schedule(self) -> None:
        self.schedule_path.parent.mkdir(parents=True, exist_ok=True)
        self.schedule_path.write_text(json.dumps(self.schedule, indent=2), encoding="utf-8")

    def allocate_upload_slot(
        self,
        channel_id: str,
        video_id_slug: str,
        now_utc: Optional[dt.datetime] = None,
    ) -> Dict[str, Any]:
        """Pick a GCP project with >=1600 units remaining & enforce per-channel spacing."""
        now = now_utc or dt.datetime.now(dt.timezone.utc)

        # 1. Per-channel anti-spam stagger check
        last_iso = self.schedule["last_upload_utc"].get(channel_id)
        if last_iso:
            last_dt = dt.datetime.fromisoformat(last_iso)
            gap_min = (now - last_dt).total_seconds() / 60.0
            if gap_min < self.min_gap_minutes:
                wait_min = round(self.min_gap_minutes - gap_min, 1)
                return {
                    "allocated": False,
                    "status": "DEFERRED_STAGGER",
                    "channel_id": channel_id,
                    "wait_minutes": wait_min,
                    "reason": f"Anti-spam stagger: wait {wait_min}m before next upload on {channel_id}",
                }

        # 2. Rotate silently across GCP projects
        for pid in self.project_ids:
            if self.quota.can_consume("upload", pid):
                res = self.quota.consume("upload", pid)
                if res["allowed"]:
                    self.schedule["last_upload_utc"][channel_id] = now.isoformat()
                    self._save_schedule()
                    return {
                        "allocated": True,
                        "status": "DISPATCH_READY",
                        "project_id": pid,
                        "channel_id": channel_id,
                        "video_slug": video_id_slug,
                        "project_remaining_units": res["remaining"],
                        "rotated_from_primary": pid != self.project_ids[0],
                    }

        # 3. All projects exhausted -> queue for next UTC day cleanly
        self.schedule["overflow_queue"].append({
            "channel_id": channel_id,
            "video_slug": video_id_slug,
            "queued_at_utc": now.isoformat(),
        })
        self._save_schedule()
        return {
            "allocated": False,
            "status": "QUEUED_NEXT_DAY",
            "channel_id": channel_id,
            "video_slug": video_id_slug,
            "overflow_count": len(self.schedule["overflow_queue"]),
        }
