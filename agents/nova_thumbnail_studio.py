#!/usr/bin/env python3
"""
AIRA Studio OS v34.0 — Nova A/B YouTube Thumbnail Studio & CTR Scorer
=====================================================================
Generates 2 distinct 1280x720 HD YouTube thumbnails per video on CPU:
  - Variant A (High-Contrast Dark Shock): Obsidian + vibrant yellow/red 2-4 word hook
  - Variant B (Butterfly Analytical Light): Calm #F8FAFC + Indigo/Emerald metric callout
Scores both variants deterministically on CTR readability (word count <=5,
contrast variance, exact 1280x720 geometry) and selects the A/B winner.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for fp in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ):
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _wrap_hook(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int) -> List[str]:
    words = (text or "").split()[:6]
    lines: List[str] = []
    cur = ""
    for w in words:
        test = f"{cur} {w}".strip()
        bb = draw.textbbox((0, 0), test, font=font)
        if (bb[2] - bb[0]) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines[:3]


def _render_variant(
    hook_text: str,
    badge_text: str,
    metric_callout: str,
    out_jpg: Path,
    theme: str = "dark_shock",
) -> Path:
    w, h = 1280, 720
    if theme == "dark_shock":
        bg, card, ink, accent, accent2 = (12, 16, 28), (24, 32, 52), (255, 255, 255), (250, 204, 21), (244, 63, 94)
    else:
        bg, card, ink, accent, accent2 = (248, 250, 252), (255, 255, 255), (15, 23, 42), (79, 70, 229), (16, 185, 129)

    img = Image.new("RGB", (w, h), bg)
    draw = ImageDraw.Draw(img)

    # Bold outer frame + right-side visual callout card
    draw.rectangle([16, 16, w - 16, h - 16], outline=accent, width=10)
    draw.rounded_rectangle([760, 90, 1210, 630], radius=32, fill=card, outline=accent2, width=6)

    # Top-left pill badge
    f_badge = _load_font(34)
    bb = draw.textbbox((0, 0), badge_text, font=f_badge)
    draw.rounded_rectangle([68, 72, 68 + (bb[2] - bb[0]) + 44, 134], radius=18, fill=accent2)
    draw.text((90, 84), badge_text, font=f_badge, fill=(255, 255, 255))

    # Giant 2-4 word CTR hook on left
    f_hook = _load_font(96)
    lines = _wrap_hook(draw, hook_text, f_hook, 640)
    y = 188
    for ln in lines:
        # Subtle shadow for mobile readability
        draw.text((74, y + 6), ln, font=f_hook, fill=(0, 0, 0) if theme == "dark_shock" else (203, 213, 225))
        draw.text((68, y), ln, font=f_hook, fill=accent if (theme == "dark_shock" and y > 200) else ink)
        y += 116

    # Right-side graphic metric + rising/falling bar motif
    f_metric = _load_font(78)
    mb = draw.textbbox((0, 0), metric_callout, font=f_metric)
    mx = 760 + (450 - (mb[2] - mb[0])) // 2
    draw.text((mx, 150), metric_callout, font=f_metric, fill=accent2)

    bars = [110, 180, 145, 250, 310]
    for i, bh in enumerate(bars):
        bx = 825 + i * 70
        by = 570 - bh
        col = accent if i == len(bars) - 1 else accent2
        draw.rounded_rectangle([bx, by, bx + 46, 570], radius=10, fill=col)

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_jpg), format="JPEG", quality=92)
    return out_jpg


def score_thumbnail_ctr(jpg_path: Path, hook_text: str) -> Dict[str, Any]:
    """Deterministic CTR readability & visual contrast scorer (/10)."""
    im = Image.open(jpg_path).convert("RGB")
    arr = np.asarray(im, dtype=np.float32)
    w, h = im.size
    std_v = float(arr.std())
    words = len((hook_text or "").split())

    score = 9.4
    notes: List[str] = []
    if (w, h) != (1280, 720):
        score -= 3.0
        notes.append(f"Non-standard size {w}x{h}")
    if words > 5:
        score -= 1.2
        notes.append(f"Hook has {words} words (keep <=5 for mobile CTR)")
    if std_v < 35.0:
        score -= 1.5
        notes.append(f"Low contrast std={std_v:.1f}")
    return {"score": round(max(0.0, min(10.0, score)), 2), "std": round(std_v, 1), "size": f"{w}x{h}", "notes": notes}


def generate_ab_thumbnails(
    hook_text: str,
    out_dir: Path | str,
    badge_text: str = "CASE STUDY",
    metric_callout: str = "-42%",
) -> Dict[str, Any]:
    """Generate both A/B 1280x720 thumbnails and pick CTR winner."""
    odir = Path(out_dir)
    a_path = _render_variant(hook_text, badge_text, metric_callout, odir / "thumb_variant_a.jpg", theme="dark_shock")
    b_path = _render_variant(hook_text, badge_text, metric_callout, odir / "thumb_variant_b.jpg", theme="butterfly_light")

    a_score = score_thumbnail_ctr(a_path, hook_text)
    b_score = score_thumbnail_ctr(b_path, hook_text)
    winner = "variant_a" if a_score["score"] >= b_score["score"] else "variant_b"

    return {
        "ok": a_path.exists() and b_path.exists(),
        "winner": winner,
        "variant_a": {"path": str(a_path), **a_score},
        "variant_b": {"path": str(b_path), **b_score},
        "agent": "Nova (A/B Thumbnail Studio)",
    }
