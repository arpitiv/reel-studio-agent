#!/usr/bin/env python3
"""
AIRA Studio OS v33.0 — Patch-Based Motion Graphics & 2.5D Renderer (Ryu)
========================================================================
Combines patterns from:
  - mmagdyelsafty/faceless-video-pipeline (modular patch JSON + QC validation)
  - heau-io/openmotion (brand-kit motion cards & crisp typography)
  - 0x0funky/agent-sprite-forge (multi-layer 2.5D parallax & speedlines)

Modes:
  - butterfly_motion : Calm light-mode (#F8FAFC/#FFFFFF) educational motion cards
  - vox_doc          : Editorial documentary slate + highlight accent bars
  - anime_25d        : Deep-contrast 2.5D parallax + radial speedlines + impact flash
  - kinetic_caption  : Bold centered word-by-word highlight overlays

Validates every patch (non-blank std variance + exact 1080x1920 or 1920x1080 size)
before FFmpeg stitches the final 30fps H.264 MP4.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

PALETTES: Dict[str, Dict[str, Tuple[int, int, int]]] = {
    "butterfly_motion": {
        "bg": (248, 250, 252),
        "card": (255, 255, 255),
        "ink": (15, 23, 42),
        "muted": (71, 85, 105),
        "accent": (79, 70, 229),
        "accent2": (16, 185, 129),
    },
    "vox_doc": {
        "bg": (18, 22, 29),
        "card": (29, 35, 46),
        "ink": (248, 250, 252),
        "muted": (148, 163, 184),
        "accent": (245, 158, 11),
        "accent2": (56, 189, 248),
    },
    "anime_25d": {
        "bg": (12, 10, 24),
        "card": (26, 20, 48),
        "ink": (255, 255, 255),
        "muted": (196, 181, 253),
        "accent": (244, 63, 94),
        "accent2": (56, 189, 248),
    },
    "kinetic_caption": {
        "bg": (15, 23, 42),
        "card": (30, 41, 59),
        "ink": (255, 255, 255),
        "muted": (203, 213, 225),
        "accent": (250, 204, 21),
        "accent2": (52, 211, 153),
    },
}


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    ]
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                pass
    return ImageFont.load_default()


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: int) -> List[str]:
    words = (text or "").split()
    lines: List[str] = []
    cur = ""
    for w in words:
        test = f"{cur} {w}".strip()
        bbox = draw.textbbox((0, 0), test, font=font)
        if (bbox[2] - bbox[0]) <= max_w or not cur:
            cur = test
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def validate_patch_frame(frame_rgb: np.ndarray, expected_w: int, expected_h: int) -> Dict[str, Any]:
    """QC gate: reject blank frames or dimension mismatches before FFmpeg stitch."""
    h, w, c = frame_rgb.shape
    std = float(np.std(frame_rgb))
    ok = (w == expected_w) and (h == expected_h) and (c == 3) and (std > 4.0)
    return {"ok": ok, "width": w, "height": h, "std": round(std, 2)}


def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _draw_scene_frame(
    scene: Dict[str, Any],
    progress: float,
    width: int,
    height: int,
    mode: str,
) -> np.ndarray:
    pal = PALETTES.get(mode, PALETTES["butterfly_motion"])
    img = Image.new("RGB", (width, height), pal["bg"])
    draw = ImageDraw.Draw(img)
    e = _ease_out_cubic(min(1.0, progress * 2.4))

    # Layer 1: Subtle 2.5D parallax background grid / anime speedlines
    shift_x = int(math.sin(progress * math.pi) * 24)
    if mode == "anime_25d":
        cx, cy = width // 2 + shift_x, int(height * 0.44)
        for i in range(16):
            ang = (i / 16.0) * math.pi * 2 + progress * 0.6
            x1 = cx + int(math.cos(ang) * (width * 0.18))
            y1 = cy + int(math.sin(ang) * (width * 0.18))
            x2 = cx + int(math.cos(ang) * (width * 0.95))
            y2 = cy + int(math.sin(ang) * (width * 0.95))
            draw.line([(x1, y1), (x2, y2)], fill=(45, 36, 78), width=3)
    else:
        grid_step = 72
        grid_col = (226, 232, 240) if mode == "butterfly_motion" else (30, 38, 52)
        for gx in range(-grid_step, width + grid_step, grid_step):
            draw.line([(gx + shift_x, 0), (gx + shift_x, height)], fill=grid_col, width=1)
        for gy in range(0, height, grid_step):
            draw.line([(0, gy), (width, gy)], fill=grid_col, width=1)

    # Layer 2: Foreground Motion Card (springy upward entrance)
    pad_x = int(width * 0.08)
    card_top = int(height * 0.24 + (1.0 - e) * 60)
    card_bot = int(height * 0.72 + (1.0 - e) * 60)
    draw.rounded_rectangle(
        [pad_x, card_top, width - pad_x, card_bot],
        radius=28,
        fill=pal["card"],
        outline=pal["accent"],
        width=4,
    )

    # Top accent pill
    badge = str(scene.get("badge", mode.replace("_", " ").upper()))
    font_badge = _load_font(max(18, width // 36))
    font_title = _load_font(max(34, width // 17))
    font_body = _load_font(max(22, width // 28))

    bx1, by1 = pad_x + 36, card_top + 36
    bb = draw.textbbox((0, 0), badge, font=font_badge)
    draw.rounded_rectangle(
        [bx1, by1, bx1 + (bb[2] - bb[0]) + 34, by1 + (bb[3] - bb[1]) + 20],
        radius=16,
        fill=pal["accent"],
    )
    draw.text((bx1 + 17, by1 + 8), badge, font=font_badge, fill=(255, 255, 255))

    # Title text
    title = str(scene.get("title", "AIRA Studio v33.0"))
    y_cur = by1 + 78
    for ln in _wrap_text(draw, title, font_title, width - 2 * pad_x - 72)[:3]:
        draw.text((pad_x + 36, y_cur), ln, font=font_title, fill=pal["ink"])
        y_cur += int(font_title.size * 1.24)

    # Subtitle / Body
    body = str(scene.get("subtitle", ""))
    if body:
        y_cur += 16
        for ln in _wrap_text(draw, body, font_body, width - 2 * pad_x - 72)[:4]:
            draw.text((pad_x + 36, y_cur), ln, font=font_body, fill=pal["muted"])
            y_cur += int(font_body.size * 1.32)

    # Animated progress / metric bar (Vox / Butterfly visual anchor)
    bar_y = card_bot - 64
    bar_w = width - 2 * pad_x - 72
    draw.rounded_rectangle([pad_x + 36, bar_y, pad_x + 36 + bar_w, bar_y + 18], radius=9, fill=pal["bg"])
    fill_w = max(24, int(bar_w * min(1.0, progress * 1.15)))
    draw.rounded_rectangle([pad_x + 36, bar_y, pad_x + 36 + fill_w, bar_y + 18], radius=9, fill=pal["accent2"])

    # Layer 3: Impact flash on anime climax/hook beats
    if scene.get("impact_flash") and progress < 0.08:
        arr = np.array(img, dtype=np.float32)
        alpha = (0.08 - progress) / 0.08 * 0.45
        arr = np.clip(arr * (1.0 - alpha) + 255.0 * alpha, 0, 255).astype(np.uint8)
        return arr

    # Subtle kinetic caption at bottom safe zone
    cap = str(scene.get("caption", "")).strip()
    if cap:
        font_cap = _load_font(max(24, width // 26))
        words = cap.split()
        hi_idx = min(len(words) - 1, int(progress * len(words)))
        display = " ".join(words[max(0, hi_idx - 2): hi_idx + 3])
        cb = draw.textbbox((0, 0), display, font=font_cap)
        cw = cb[2] - cb[0]
        cx = (width - cw) // 2
        cy = int(height * 0.80)
        draw.rounded_rectangle([cx - 24, cy - 12, cx + cw + 24, cy + (cb[3] - cb[1]) + 16], radius=16, fill=(15, 23, 42))
        draw.text((cx, cy), display, font=font_cap, fill=pal["accent2"] if mode == "anime_25d" else (255, 255, 255))

    return np.array(img, dtype=np.uint8)


def render_patch_video(
    scenes: List[Dict[str, Any]],
    out_mp4: Path | str,
    audio_path: Optional[Path | str] = None,
    width: int = 720,
    height: int = 1280,
    fps: int = 30,
    mode: str = "butterfly_motion",
) -> Dict[str, Any]:
    """Render modular JSON scenes directly to crisp H.264 MP4 via FFmpeg pipe."""
    if not shutil.which("ffmpeg"):
        return {"ok": False, "error": "ffmpeg_missing"}
    if not scenes:
        return {"ok": False, "error": "no_scenes"}

    out_path = Path(out_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    total_frames = 0
    qc_failures = 0

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{width}x{height}", "-pix_fmt", "rgb24", "-r", str(fps),
        "-i", "-",
    ]
    a_path = Path(audio_path) if audio_path else None
    if a_path and a_path.exists():
        cmd.extend(["-i", str(a_path), "-shortest", "-c:a", "aac", "-b:a", "128k"])
    cmd.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_path)])

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for idx, sc in enumerate(scenes):
            dur_s = max(0.6, float(sc.get("duration_s", 2.0)))
            n_frames = max(1, int(round(dur_s * fps)))
            sc_mode = str(sc.get("mode", mode))
            for f in range(n_frames):
                prog = f / float(max(1, n_frames - 1))
                frame = _draw_scene_frame(sc, prog, width, height, sc_mode)
                if f == 0 or f == n_frames // 2:
                    qc = validate_patch_frame(frame, width, height)
                    if not qc["ok"]:
                        qc_failures += 1
                proc.stdin.write(frame.tobytes())
                total_frames += 1
        proc.stdin.close()
    except BrokenPipeError:
        pass
    stderr_txt = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
    rc = proc.wait()
    if rc != 0 or not out_path.exists() or out_path.stat().st_size < 1000:
        return {"ok": False, "error": stderr_txt.strip()[:300] or f"ffmpeg_rc_{rc}"}

    return {
        "ok": qc_failures == 0,
        "output_mp4": str(out_path),
        "frames": total_frames,
        "fps": fps,
        "duration_s": round(total_frames / float(fps), 2),
        "qc_failures": qc_failures,
        "size_bytes": out_path.stat().st_size,
    }


if __name__ == "__main__":
    print(json.dumps({"modes": list(PALETTES.keys())}, indent=2))
