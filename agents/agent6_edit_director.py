#!/usr/bin/env python3
"""
Agent 6 — Ryu (AI Edit Director & Beat-Locked Pacing Engine) — AIRA Studio OS v33.0
===================================================================================
Builds a 1.5s-2.2s Split-Beat Pacing Plan JSON from audio/script timings and
optionally snaps cut points directly to real detected audio beats from
agents/beat_audio_engine.py (earshot + beat-sync-video pattern).
"""
from typing import Any, Dict, List, Optional


def _snap_to_nearest_beat(t: float, beats: Optional[List[float]], max_shift_s: float = 0.28) -> float:
    if not beats:
        return round(t, 2)
    nearest = min(beats, key=lambda b: abs(b - t))
    if abs(nearest - t) <= max_shift_s:
        return round(float(nearest), 2)
    return round(t, 2)


def build_split_beat_plan(
    duration_s: float,
    panel_count: int,
    mode: str = "anime",
    beat_timestamps: Optional[List[float]] = None,
) -> List[Dict[str, Any]]:
    """Return shot-by-shot camera choreography with 1.5s-2.2s beat-snapped interrupts."""
    total = max(3.0, float(duration_s or 30.0))
    n_panels = max(1, int(panel_count or 1))
    seg = total / n_panels
    plan: List[Dict[str, Any]] = []

    moves_anime = ["whip_zoom_in", "eye_snap_cut", "diagonal_pan_l", "crash_zoom", "impact_hold", "slow_push_in"]
    moves_butterfly = ["chart_reveal", "metric_pop", "clean_push", "callout_zoom", "split_compare"]
    moves = moves_butterfly if mode == "butterfly" else moves_anime

    t = 0.0
    for idx in range(n_panels):
        is_hook = idx == 0
        is_climax = idx == n_panels - 1
        end_t = total if is_climax else _snap_to_nearest_beat(t + seg, beat_timestamps)
        if end_t <= t + 0.4:
            end_t = round(min(total, t + seg), 2)

        span = end_t - t
        # Split any panel longer than 2.4s into two visual beats (wide -> snap close-up)
        if span > 2.4:
            mid = _snap_to_nearest_beat(t + span * 0.55, beat_timestamps)
            if mid <= t + 0.4 or mid >= end_t - 0.4:
                mid = round(t + span * 0.55, 2)
            plan.append({
                "panel_idx": idx,
                "start_s": round(t, 2),
                "end_s": round(mid, 2),
                "camera": "crash_zoom" if is_hook else moves[idx % len(moves)],
                "impact_flash": is_hook or is_climax,
                "sfx_cue": "whoosh_sharp" if is_hook else "subtle_riser",
                "beat_snapped": bool(beat_timestamps),
            })
            plan.append({
                "panel_idx": idx,
                "start_s": round(mid, 2),
                "end_s": round(end_t, 2),
                "camera": "eye_snap_cut",
                "impact_flash": is_climax,
                "sfx_cue": "bass_hit" if is_climax else "cut_tick",
                "beat_snapped": bool(beat_timestamps),
            })
        else:
            plan.append({
                "panel_idx": idx,
                "start_s": round(t, 2),
                "end_s": round(end_t, 2),
                "camera": "crash_zoom" if (is_hook or is_climax) else moves[idx % len(moves)],
                "impact_flash": is_hook or is_climax,
                "sfx_cue": "bass_hit" if is_climax else "cut_tick",
                "beat_snapped": bool(beat_timestamps),
            })
        t = end_t
    return plan
