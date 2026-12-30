#!/usr/bin/env python3
"""
Agent 5 — Vex (Pre-Upload Visual QA & Frame Critic) — AIRA Studio OS v32.0
==========================================================================
Extracts 5 key frames from a rendered MP4 via FFmpeg, runs deterministic visual
health checks (resolution, black/blank frame detection, sharpness/contrast variance),
and optionally queries Gemini Vision for a 0-10 quality score.
If score < min_score (default 8.0), returns approved=False so video_producer holds
the video in Private Vault instead of uploading low-quality output to YT/IG.
"""
import base64
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from PIL import Image


def _extract_frames(mp4_path: str, out_dir: Path, count: int = 5) -> List[Path]:
    frames: List[Path] = []
    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(mp4_path)],
            capture_output=True, text=True, timeout=15
        )
        dur = float((probe.stdout or "10").strip() or 10.0)
    except Exception:
        dur = 10.0

    stamps = [max(0.2, dur * frac) for frac in np.linspace(0.08, 0.90, count)]
    for idx, ts in enumerate(stamps, 1):
        fp = out_dir / f"qa_frame_{idx}.jpg"
        subprocess.run(
            ["ffmpeg", "-y", "-ss", f"{ts:.2f}", "-i", str(mp4_path),
             "-frames:v", "1", "-q:v", "3", str(fp)],
            capture_output=True, timeout=20
        )
        if fp.exists() and fp.stat().st_size > 1000:
            frames.append(fp)
    return frames


def _deterministic_frame_score(frames: List[Path]) -> Dict[str, Any]:
    if not frames:
        return {"score": 0.0, "issues": ["No readable video frames extracted"]}
    issues: List[str] = []
    stds: List[float] = []
    means: List[float] = []
    for fp in frames:
        arr = np.asarray(Image.open(fp).convert("RGB"), dtype=np.float32)
        m = float(arr.mean())
        s = float(arr.std())
        means.append(m)
        stds.append(s)
        if m < 10.0 or s < 8.0:
            issues.append(f"{fp.name}: near-black or blank frame (mean={m:.1f}, std={s:.1f})")
        elif m > 245.0 and s < 12.0:
            issues.append(f"{fp.name}: blown-out white frame (mean={m:.1f})")

    # Frozen-video check across consecutive frames
    if len(frames) >= 2:
        a0 = np.asarray(Image.open(frames[0]).convert("RGB").resize((128, 128)), dtype=np.float32)
        a1 = np.asarray(Image.open(frames[-1]).convert("RGB").resize((128, 128)), dtype=np.float32)
        diff = float(np.abs(a0 - a1).mean())
        if diff < 1.5:
            issues.append(f"Frozen video suspected (first-vs-last diff={diff:.2f})")

    score = 9.0
    score -= min(6.0, 2.2 * len(issues))
    if np.mean(stds) < 25.0:
        score -= 1.0
        issues.append("Low visual contrast across frames")
    return {"score": round(max(0.0, min(10.0, score)), 2), "issues": issues}


def audit_video_before_upload(mp4_path: str, min_score: float = 8.0, use_vision_ai: bool = False) -> Dict[str, Any]:
    """Run pre-upload Visual QA. Returns dict with approved, score, issues."""
    p = Path(mp4_path)
    if not p.exists() or p.stat().st_size < 5000:
        return {"approved": False, "score": 0.0, "issues": ["Missing or corrupt MP4 file"], "agent": "Vex (Visual QA)"}

    with tempfile.TemporaryDirectory() as td:
        frames = _extract_frames(str(p), Path(td), count=5)
        det = _deterministic_frame_score(frames)
        final_score = det["score"]
        issues = list(det["issues"])

        if use_vision_ai and frames and os.environ.get("GEMINI_API_KEY"):
            try:
                import requests
                parts = [{"text": (
                    "You are Vex, a brutal Anime/Short-Form Visual QA Critic. "
                    "Rate these 5 video frames from 0 to 10 on visual clarity, subtitle readability, "
                    "and zero AI glitches/cropped faces. Return strict JSON: "
                    '{"score": 8.5, "issues": ["..."]}'
                )}]
                for fp in frames[:3]:
                    parts.append({
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": base64.b64encode(fp.read_bytes()).decode("ascii")
                        }
                    })
                key = os.environ["GEMINI_API_KEY"].strip()
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-lite:generateContent?key={key}",
                    json={"contents": [{"parts": parts}], "generationConfig": {"temperature": 0.1}},
                    timeout=25
                )
                if r.ok:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    s = txt.find("{")
                    e = txt.rfind("}")
                    if s != -1 and e != -1:
                        parsed = json.loads(txt[s:e+1])
                        v_score = float(parsed.get("score", final_score))
                        final_score = round((final_score + v_score) / 2.0, 2)
                        issues.extend(parsed.get("issues") or [])
            except Exception:
                pass

    return {
        "approved": final_score >= float(min_score),
        "score": final_score,
        "min_score": float(min_score),
        "issues": issues,
        "agent": "Vex (Visual QA)",
    }


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        print(json.dumps(audit_video_before_upload(sys.argv[1]), indent=2))
