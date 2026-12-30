"""AIRA Studio OS v36.0 — Path 1 Pro Hybrid Anime Code-VFX Engine (100% CPU-Native).

Adds crisp procedural Sakuga effects over FLUX anime keyframes:
- Falling cinematic rain streaks (dark/moody scenes)
- Procedural branching lightning bolts (climax/shock beats)
- Glowing sword-slash crescent arcs + spark bursts (action/slash transitions)
- True 2-frame high-contrast B&W Manga Impact Frame on peak hits
"""
from __future__ import annotations

import math
import random

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps


def apply_bw_manga_impact_frame(img: Image.Image, invert: bool = False) -> Image.Image:
    """True 2-frame B&W high-contrast Sakuga manga impact flash (zero color, razor-sharp ink threshold)."""
    gray = ImageOps.grayscale(img)
    arr = np.array(gray, dtype=np.uint8)
    bw = np.where(arr > 122, 255, 0).astype(np.uint8)
    if invert:
        bw = 255 - bw
    return Image.fromarray(np.stack([bw, bw, bw], axis=-1), "RGB")


def overlay_cinematic_rain(img: Image.Image, frame_idx: int, intensity: float = 0.42) -> Image.Image:
    """Adds angled falling rain streaks deterministically per frame (zero external assets)."""
    if intensity <= 0.01:
        return img
    w, h = img.size
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    count = int(42 * min(1.5, intensity * 2.0))
    alpha = int(min(180, 120 * intensity))
    for i in range(count):
        seed_x = (i * 173 + frame_idx * 19) % (w + 180) - 90
        seed_y = (i * 251 + frame_idx * 68) % (h + 220) - 110
        length = 34 + (i % 4) * 14
        dx = -int(length * 0.22)
        draw.line([(seed_x, seed_y), (seed_x + dx, seed_y + length)], fill=(195, 222, 255, alpha), width=2)
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    return out.convert("RGB")


def overlay_lightning_bolt(img: Image.Image, seed: int, accent_rgb: tuple[int, int, int] = (120, 215, 255)) -> Image.Image:
    """Renders a jagged procedural branching lightning bolt across the upper-to-mid frame."""
    w, h = img.size
    rng = random.Random(seed)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    x = rng.randint(int(w * 0.22), int(w * 0.78))
    y = 0
    pts = [(x, y)]
    while y < int(h * 0.65):
        x += rng.randint(-42, 42)
        y += rng.randint(45, 95)
        pts.append((max(10, min(w - 10, x)), y))
    draw.line(pts, fill=(*accent_rgb, 170), width=12)
    draw.line(pts, fill=(255, 255, 255, 245), width=4)
    # 1 branch fork
    if len(pts) >= 4:
        bx, by = pts[len(pts) // 2]
        bpts = [(bx, by), (bx + rng.randint(-90, 90), by + 70), (bx + rng.randint(-120, 120), by + 150)]
        draw.line(bpts, fill=(*accent_rgb, 130), width=6)
        draw.line(bpts, fill=(255, 255, 255, 210), width=2)
    layer = layer.filter(ImageFilter.GaussianBlur(radius=1.2))
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    return out.convert("RGB")


def overlay_sword_slash_and_sparks(
    img: Image.Image,
    local_frame: int,
    accent_rgb: tuple[int, int, int] = (255, 205, 72),
    seed: int = 7,
) -> Image.Image:
    """Renders a glowing diagonal sword-slash arc + radial spark bursts on cut/action frames (0..5)."""
    if local_frame < 0 or local_frame > 5:
        return img
    w, h = img.size
    fade = max(0.0, 1.0 - local_frame / 5.5)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    # Diagonal luminous slash arc
    p0 = (int(w * 0.08), int(h * 0.68))
    p1 = (int(w * 0.92), int(h * 0.28))
    draw.line([p0, p1], fill=(*accent_rgb, int(200 * fade)), width=max(4, int(22 * fade)))
    draw.line([p0, p1], fill=(255, 255, 255, int(245 * fade)), width=max(2, int(8 * fade)))
    # Radial sparks exploding from center of slash
    rng = random.Random(seed + local_frame * 13)
    cx, cy = w // 2, int(h * 0.48)
    for _ in range(18):
        ang = rng.uniform(0, math.tau)
        r0 = rng.uniform(18, 95) + local_frame * 26
        r1 = r0 + rng.uniform(22, 65)
        x0, y0 = cx + int(math.cos(ang) * r0), cy + int(math.sin(ang) * r0)
        x1, y1 = cx + int(math.cos(ang) * r1), cy + int(math.sin(ang) * r1)
        draw.line([(x0, y0), (x1, y1)], fill=(*accent_rgb, int(220 * fade)), width=3)
    layer = layer.filter(ImageFilter.GaussianBlur(radius=0.8))
    out = img.convert("RGBA")
    out.alpha_composite(layer)
    return out.convert("RGB")
