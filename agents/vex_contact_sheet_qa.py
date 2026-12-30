#!/usr/bin/env python3
"""
AIRA Studio OS v33.1 — Vex 3x3 Contact-Sheet Visual QA (Zero API Choke)
=======================================================================
Extracts 9 evenly spaced keyframes from a rendered MP4 via FFmpeg, runs local
CPU health checks (blank/black frames, blown-out white frames, frozen-frame
ratio, sharpness/contrast), and stitches all 9 frames into ONE 3x3 JPEG
contact sheet so Vision LLM uses 1 single API call instead of 30-60!
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from PIL import Image, ImageDraw


def _probe_duration(mp4_path: Path) -> float:
    try:
        res = subprocess.run(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(mp4_path),
            ],
            capture_output=True, text=True, timeout=15,
        )
        return max(0.5, float((res.stdout or "4.0").strip() or 4.0))
    except Exception:
        return 4.0


def build_contact_sheet_and_audit(
    mp4_path: Path | str,
    contact_sheet_out: Optional[Path | str] = None,
    grid_cols: int = 3,
    grid_rows: int = 3,
    min_score: float = 8.0,
) -> Dict[str, Any]:
    """Extract 9 frames -> local CPU QA -> save single 3x3 JPEG contact sheet."""
    p = Path(mp4_path)
    if not p.exists() or p.stat().st_size < 5000:
        return {"approved": False, "score": 0.0, "issues": ["Missing or corrupt MP4"], "contact_sheet": None}

    n_frames = grid_cols * grid_rows
    dur = _probe_duration(p)
    stamps = [round(max(0.05, dur * frac), 3) for frac in np.linspace(0.05, 0.94, n_frames)]

    frames: List[Image.Image] = []
    issues: List[str] = []
    stds: List[float] = []

    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        for idx, ts in enumerate(stamps, 1):
            fp = tdir / f"f_{idx:02d}.jpg"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{ts:.3f}", "-i", str(p),
                    "-frames:v", "1", "-q:v", "3", str(fp),
                ],
                capture_output=True, timeout=20,
            )
            if fp.exists() and fp.stat().st_size > 500:
                img = Image.open(fp).convert("RGB")
                arr = np.asarray(img, dtype=np.float32)
                mean_v, std_v = float(arr.mean()), float(arr.std())
                stds.append(std_v)
                if mean_v < 8.0 or std_v < 6.0:
                    issues.append(f"Frame #{idx} ({ts:.2f}s): near-blank/black (mean={mean_v:.1f}, std={std_v:.1f})")
                elif mean_v > 246.0 and std_v < 10.0:
                    issues.append(f"Frame #{idx} ({ts:.2f}s): blown-out white (mean={mean_v:.1f})")
                frames.append(img)

    if not frames:
        return {"approved": False, "score": 0.0, "issues": ["Zero frames extracted"], "contact_sheet": None}

    # Frozen frame ratio check across consecutive keyframes
    frozen_pairs = 0
    for i in range(len(frames) - 1):
        a = np.asarray(frames[i].resize((96, 96)), dtype=np.float32)
        b = np.asarray(frames[i + 1].resize((96, 96)), dtype=np.float32)
        if float(np.abs(a - b).mean()) < 1.0:
            frozen_pairs += 1
    if frozen_pairs >= max(2, len(frames) // 2):
        issues.append(f"Static/frozen video detected ({frozen_pairs}/{len(frames)-1} identical consecutive keyframes)")

    # Build 3x3 JPEG contact sheet
    sheet_path: Optional[Path] = None
    if contact_sheet_out:
        sheet_path = Path(contact_sheet_out)
        sheet_path.parent.mkdir(parents=True, exist_ok=True)
        tw, th = 270, 480
        if frames[0].width > frames[0].height:
            tw, th = 480, 270
        sheet = Image.new("RGB", (tw * grid_cols, th * grid_rows), (15, 23, 42))
        draw = ImageDraw.Draw(sheet)
        for idx, im in enumerate(frames[:n_frames]):
            r, c = divmod(idx, grid_cols)
            thumb = im.resize((tw, th), Image.Resampling.LANCZOS)
            sheet.paste(thumb, (c * tw, r * th))
            draw.rectangle([c * tw + 6, r * th + 6, c * tw + 96, r * th + 30], fill=(15, 23, 42))
            draw.text((c * tw + 12, r * th + 12), f"#{idx+1} {stamps[idx]:.1f}s", fill=(255, 255, 255))
        sheet.save(str(sheet_path), format="JPEG", quality=85)

    score = 9.4 - min(6.5, 2.0 * len(issues))
    if stds and float(np.mean(stds)) < 20.0:
        score -= 1.0
        issues.append("Low visual contrast across keyframes")
    score = round(max(0.0, min(10.0, score)), 2)

    return {
        "approved": score >= float(min_score) and len(issues) == 0,
        "score": score,
        "frames_checked": len(frames),
        "frozen_pairs": frozen_pairs,
        "issues": issues,
        "contact_sheet": str(sheet_path) if sheet_path else None,
        "vision_api_calls_needed": 1,
        "agent": "Vex (Contact-Sheet QA)",
    }
