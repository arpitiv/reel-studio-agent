"""
AIRA Studio OS v13.0 — Living 2D Cartoon + Action Storyboard + Split-Screen + Process Flow Engine
100% zero-cost pure Pillow (2x supersampled vector rigs) + NumPy + FFmpeg (1080x1920, 30fps).
Zero static bobbing PNG cutouts. Zero mismatched Vault faces. Zero off-topic B-roll.

Supports 4 dynamic beat visual modes in every Short:
  1. cartoon_host  — Moving 2D Rigged Character(s) (blinking eyes, WAV RMS lip-sync, gestures, animated 2D world)
  2. action_scene  — Per-beat custom 2D flat-cartoon action scene (free CF/HF/Pollinations) + Corner PiP moving host + kinetic callout
  3. split_screen  — Pro Top/Bottom Split-Screen VS comparison with animated divider, VS badge & 2 scenes/panels
  4. process_flow  — Step-by-step animated process/math/construction flow cards with live arrows + corner PiP moving host
"""

import math
import re
import subprocess
import wave
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RES_DIR = ROOT / "resources"

W, H = 1080, 1920
FPS = 30
SR = 44100

BRAND_CAST: Dict[str, dict] = {
    "brand_1_suspense": {
        "duo": True,
        "speaker_a": {"name": "KABIR", "skin": (232, 184, 146), "hair": (36, 30, 42), "shirt": (52, 122, 96), "accent": (244, 198, 78), "gender": "m", "glasses": False, "badge": (52, 168, 126)},
        "speaker_b": {"name": "MEERA", "skin": (240, 196, 160), "hair": (44, 28, 34), "shirt": (218, 96, 76), "accent": (255, 224, 130), "gender": "f", "glasses": False, "badge": (232, 102, 82)},
        "world": "park",
        "bgm": "bgm_campus_lofi.mp3",
    },
    "brand_2_whatif": {
        "duo": False,
        "speaker_a": {"name": "ROHAN", "skin": (234, 186, 148), "hair": (34, 30, 46), "shirt": (38, 128, 178), "accent": (255, 214, 72), "gender": "m", "glasses": False, "badge": (48, 152, 214)},
        "world": "sky_lab",
        "bgm": "bgm_tech_drive.mp3",
    },
    "brand_3_thriller": {
        "duo": False,
        "speaker_a": {"name": "VIKRAM", "skin": (224, 174, 138), "hair": (26, 24, 34), "shirt": (56, 62, 76), "accent": (232, 68, 58), "gender": "m", "glasses": False, "badge": (224, 62, 54)},
        "world": "noir_city",
        "bgm": "bgm_suspense.mp3",
    },
    "brand_4_paisa": {
        "duo": False,
        "speaker_a": {"name": "DEV", "skin": (232, 184, 146), "hair": (30, 28, 38), "shirt": (36, 68, 118), "accent": (120, 224, 162), "gender": "m", "glasses": True, "badge": (42, 168, 112)},
        "world": "noir_city",
        "bgm": "bgm_finance_tension.mp3",
    },
    "brand_5_cinedecode": {
        "duo": False,
        "speaker_a": {"name": "ZOYA", "skin": (238, 192, 156), "hair": (38, 24, 34), "shirt": (152, 42, 66), "accent": (255, 206, 78), "gender": "f", "glasses": False, "badge": (198, 56, 86)},
        "world": "noir_city",
        "bgm": "bgm_suspense.mp3",
    },
    "brand_6_world_en": {
        "duo": False,
        "speaker_a": {"name": "ALEX", "skin": (236, 194, 162), "hair": (62, 46, 36), "shirt": (46, 98, 152), "accent": (98, 216, 248), "gender": "m", "glasses": False, "badge": (56, 148, 218)},
        "world": "sky_lab",
        "bgm": "bgm_tech_drive.mp3",
    },
}


def _ease_out(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _strip_emoji(text) -> str:
    if isinstance(text, list):
        text = " ".join(str(x) for x in text)
    cleaned = re.sub(r"[\U00010000-\U0010FFFF\u2600-\u27BF]", "", str(text or ""))
    return re.sub(r"\s+", " ", cleaned).strip()


def _find_font() -> str:
    for p in (
        "/usr/share/fonts/truetype/montserrat/Montserrat-Bold.ttf",
        "/usr/share/fonts/opentype/montserrat/Montserrat-Bold.otf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if Path(p).exists():
            return p
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _wrap_text(text: str, font: ImageFont.FreeTypeFont, max_w: int) -> List[List[str]]:
    words = _strip_emoji(text).split()
    if not words:
        return []
    tmp = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    lines, cur = [], []
    for w in words:
        cand = " ".join(cur + [w])
        if cur and tmp.textbbox((0, 0), cand, font=font)[2] > max_w:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def _fit_lines(text: str, font_path: str, max_w: int, max_lines: int = 3, sizes=(48, 42, 36, 32)) -> Tuple[List[List[str]], ImageFont.FreeTypeFont, int]:
    for sz in sizes:
        fnt = ImageFont.truetype(font_path, sz)
        lines = _wrap_text(text, fnt, max_w)
        if len(lines) <= max_lines:
            return lines, fnt, sz
    fnt = ImageFont.truetype(font_path, sizes[-1])
    return _wrap_text(text, fnt, max_w)[:max_lines], fnt, sizes[-1]


def _load_wav(path: Path, work_dir: Path, tempo: float = 1.0) -> Tuple[np.ndarray, float]:
    out = work_dir / f"v13_{path.stem}_{int(tempo*100)}.wav"
    cmd = ["ffmpeg", "-y", "-i", str(path)]
    if abs(tempo - 1.0) > 0.01:
        cmd += ["-af", f"atempo={tempo:.3f},highpass=f=85,dynaudnorm=f=150:g=15"]
    cmd += ["-ar", str(SR), "-ac", "2", "-sample_fmt", "s16", str(out)]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with wave.open(str(out), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    arr = (np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0).reshape(-1, 2)
    return arr, len(arr) / SR


def _get_blink(t: float, phase: float) -> float:
    cyc = (t + phase) % 3.15
    if cyc < 0.08:
        return cyc / 0.08
    if cyc < 0.16:
        return 1.0 - (cyc - 0.08) / 0.08
    return 0.0


# ---------------------------------------------------------------------------
# 1. RIGGED 2D VECTOR CARTOON CHARACTER (2x Supersampled, Blinking, Lip-Sync)
# ---------------------------------------------------------------------------
def draw_rigged_character(
    spec: dict,
    mood: str,
    mouth_open: float,
    blink: float,
    t: float,
    speaking: bool,
    gesture: str = "idle",
    gaze_dir: int = 0,  # -1 left, 0 center, +1 right
) -> Image.Image:
    S = 2
    cw, ch = 460 * S, 640 * S
    im = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    cx = cw // 2
    outline = (30, 22, 36, 255)
    lw = 4 * S

    skin = spec["skin"] + (255,)
    skin_sh = tuple(max(0, c - 26) for c in spec["skin"]) + (255,)
    hair = spec["hair"] + (255,)
    shirt = spec["shirt"] + (255,)
    shirt_sh = tuple(max(0, c - 24) for c in spec["shirt"]) + (255,)
    accent = spec["accent"] + (255,)
    is_f = spec.get("gender") == "f"
    has_glasses = bool(spec.get("glasses", False))

    breath = math.sin(t * 2.8 + (1.4 if is_f else 0.0)) * 4 * S
    talk_bob = -abs(math.sin(t * 14.0)) * (8 * S * mouth_open) if speaking else 0.0
    head_nod = math.sin(t * 9.0) * (5 * S * mouth_open) if speaking else math.sin(t * 2.1) * 2 * S

    torso_top = int(340 * S + breath + talk_bob * 0.4)
    head_cy = int(218 * S + breath * 1.1 + talk_bob + head_nod)
    head_cx = cx + int(math.sin(t * 3.5) * 4 * S if speaking else 0)

    # Back hair for female characters
    if is_f:
        sway = int(math.sin(t * 2.4) * 7 * S)
        d.polygon(
            [(head_cx - 96 * S, head_cy - 10 * S), (head_cx + 96 * S, head_cy - 10 * S),
             (head_cx + 118 * S + sway, torso_top + 148 * S), (head_cx - 118 * S + sway, torso_top + 148 * S)],
            fill=hair,
        )
        d.ellipse([head_cx - 110 * S, head_cy - 108 * S, head_cx + 110 * S, head_cy + 100 * S], fill=hair, outline=outline, width=lw)

    # Torso
    d.rounded_rectangle([cx - 102 * S, torso_top, cx + 102 * S, ch - 10 * S], radius=58 * S, fill=shirt, outline=outline, width=lw)
    d.pieslice([cx - 102 * S, torso_top, cx + 102 * S, torso_top + 260 * S], start=330, end=85, fill=shirt_sh)

    # Collar details
    if has_glasses:  # Dev blazer + crisp collar
        d.polygon([(cx - 42 * S, torso_top + 2 * S), (cx + 42 * S, torso_top + 2 * S), (cx, torso_top + 96 * S)], fill=(235, 244, 255, 255), outline=outline, width=lw)
        d.polygon([(cx - 10 * S, torso_top + 28 * S), (cx + 10 * S, torso_top + 28 * S), (cx + 14 * S, torso_top + 96 * S), (cx - 14 * S, torso_top + 96 * S)], fill=accent)
    elif is_f:
        d.polygon([(cx - 38 * S, torso_top + 2 * S), (cx + 38 * S, torso_top + 2 * S), (cx, torso_top + 68 * S)], fill=(252, 242, 224, 255), outline=outline, width=lw)
    else:
        d.arc([cx - 52 * S, torso_top - 10 * S, cx + 52 * S, torso_top + 52 * S], 0, 180, fill=outline, width=lw)
        d.line([(cx - 22 * S, torso_top + 22 * S), (cx - 26 * S, torso_top + 94 * S)], fill=accent, width=5 * S)
        d.line([(cx + 22 * S, torso_top + 22 * S), (cx + 26 * S, torso_top + 94 * S)], fill=accent, width=5 * S)

    # Neck
    d.rounded_rectangle([head_cx - 24 * S, head_cy + 70 * S, head_cx + 24 * S, torso_top + 26 * S], radius=12 * S, fill=skin_sh, outline=outline, width=lw)

    # Arms & Gestures
    def _arm(side: int, deg: float, prop: str = ""):
        sx = cx + side * 88 * S
        sy = torso_top + 52 * S
        r1 = math.radians(deg)
        ex, ey = sx + int(math.cos(r1) * 76 * S), sy + int(math.sin(r1) * 76 * S)
        r2 = r1 - side * math.radians(52 if speaking else 24)
        hx, hy = ex + int(math.cos(r2) * 70 * S), ey + int(math.sin(r2) * 70 * S)
        d.line([(sx, sy), (ex, ey)], fill=outline, width=38 * S)
        d.line([(sx, sy), (ex, ey)], fill=shirt, width=30 * S)
        d.line([(ex, ey), (hx, hy)], fill=outline, width=32 * S)
        d.line([(ex, ey), (hx, hy)], fill=shirt, width=24 * S)
        d.ellipse([hx - 20 * S, hy - 20 * S, hx + 20 * S, hy + 20 * S], fill=skin, outline=outline, width=lw)
        if prop == "book":
            d.rounded_rectangle([hx - 40 * S, hy - 66 * S, hx + 40 * S, hy + 18 * S], radius=8 * S, fill=(252, 212, 64, 255), outline=outline, width=lw)
            d.rectangle([hx - 28 * S, hy - 50 * S, hx + 28 * S, hy - 36 * S], fill=(28, 34, 52, 255))

    wg = math.sin(t * 7.5) * 16 if speaking else math.sin(t * 2.2) * 4
    if gesture == "shrug":
        _arm(-1, 145 + wg)
        _arm(1, 35 - wg)
    elif gesture == "book_point":
        _arm(-1, 130 + wg * 0.5, prop="book")
        _arm(1, -35 + wg * 0.8)
    elif gesture == "point_up":
        _arm(-1, 118 + wg * 0.3)
        _arm(1, -50 + wg * 0.7)
    else:
        _arm(-1, 112 + wg * 0.3)
        _arm(1, 68 - wg * 0.3)

    # Ears + Head
    d.ellipse([head_cx - 102 * S, head_cy - 14 * S, head_cx - 72 * S, head_cy + 26 * S], fill=skin_sh, outline=outline, width=lw)
    d.ellipse([head_cx + 72 * S, head_cy - 14 * S, head_cx + 102 * S, head_cy + 26 * S], fill=skin_sh, outline=outline, width=lw)
    d.ellipse([head_cx - 88 * S, head_cy - 98 * S, head_cx + 88 * S, head_cy + 94 * S], fill=skin, outline=outline, width=lw)

    # Opaque warm peach blush (clean on RGBA!)
    d.ellipse([head_cx - 64 * S, head_cy + 16 * S, head_cx - 34 * S, head_cy + 34 * S], fill=(238, 162, 144, 255))
    d.ellipse([head_cx + 34 * S, head_cy + 16 * S, head_cx + 64 * S, head_cy + 34 * S], fill=(238, 162, 144, 255))

    # Front hair
    if is_f:
        d.chord([head_cx - 94 * S, head_cy - 112 * S, head_cx + 94 * S, head_cy + 16 * S], 180, 360, fill=hair, outline=outline, width=lw)
        d.polygon([(head_cx - 90 * S, head_cy - 28 * S), (head_cx - 10 * S, head_cy - 54 * S),
                   (head_cx + 88 * S, head_cy - 16 * S), (head_cx + 78 * S, head_cy - 98 * S), (head_cx - 82 * S, head_cy - 98 * S)], fill=hair)
    else:
        d.chord([head_cx - 94 * S, head_cy - 116 * S, head_cx + 94 * S, head_cy + 22 * S], 185, 355, fill=hair, outline=outline, width=lw)
        d.polygon([(head_cx - 84 * S, head_cy - 44 * S), (head_cx - 32 * S, head_cy - 86 * S),
                   (head_cx + 14 * S, head_cy - 42 * S), (head_cx + 58 * S, head_cy - 78 * S),
                   (head_cx + 88 * S, head_cy - 34 * S), (head_cx + 76 * S, head_cy - 108 * S), (head_cx - 72 * S, head_cy - 112 * S)], fill=hair)

    # Eyes (blinking + gaze)
    eye_y = head_cy - 8 * S
    eye_dx = 34 * S
    gx = gaze_dir * 6 * S
    eye_h = max(3 * S, int(19 * S * (1.0 - blink)))
    for sx in (-1, 1):
        ex = head_cx + sx * eye_dx
        if blink > 0.82:
            d.arc([ex - 16 * S, eye_y - 8 * S, ex + 16 * S, eye_y + 10 * S], 10, 170, fill=outline, width=lw)
        else:
            d.ellipse([ex - 16 * S, eye_y - eye_h, ex + 16 * S, eye_y + eye_h], fill=(255, 255, 255, 255), outline=outline, width=3 * S)
            pr = min(9 * S, max(3 * S, eye_h - 3 * S))
            d.ellipse([ex + gx - pr, eye_y - pr, ex + gx + pr, eye_y + pr], fill=(32, 24, 38, 255))
            if eye_h > 10 * S:
                d.ellipse([ex + gx - 3 * S, eye_y - 6 * S, ex + gx + 3 * S, eye_y], fill=(255, 255, 255, 255))

    # Smart Glasses (Dev)
    if has_glasses:
        for sx in (-1, 1):
            ex = head_cx + sx * eye_dx
            d.ellipse([ex - 26 * S, eye_y - 24 * S, ex + 26 * S, eye_y + 24 * S], outline=outline, width=4 * S)
        d.line([(head_cx - 8 * S, eye_y), (head_cx + 8 * S, eye_y)], fill=outline, width=4 * S)

    # Expressive Eyebrows
    brow_y = eye_y - 30 * S
    m_low = (mood or "").lower()
    for sx in (-1, 1):
        ex = head_cx + sx * eye_dx
        if any(k in m_low for k in ("angry", "frustrat", "warn", "intense", "serious")):
            yi, yo = brow_y + 7 * S, brow_y - 6 * S
        elif any(k in m_low for k in ("shock", "surpris", "twist", "happy")):
            yi, yo = brow_y - 9 * S, brow_y - 4 * S
        else:
            yi, yo = brow_y - 2 * S, brow_y - 2 * S
        d.line([(ex - 18 * S, yo if sx == -1 else yi), (ex + 18 * S, yi if sx == -1 else yo)], fill=outline, width=5 * S)

    # Nose
    d.arc([head_cx - 6 * S, head_cy + 4 * S, head_cx + 8 * S, head_cy + 20 * S], 280, 100, fill=skin_sh, width=3 * S)

    # Real WAV RMS Lip-Sync Mouth
    my = head_cy + 44 * S
    if mouth_open < 0.14:
        if any(k in m_low for k in ("shock", "warn", "frustrat", "angry")):
            d.arc([head_cx - 18 * S, my, head_cx + 18 * S, my + 16 * S], 195, 345, fill=outline, width=4 * S)
        else:
            d.arc([head_cx - 22 * S, my - 10 * S, head_cx + 22 * S, my + 18 * S], 15, 165, fill=outline, width=4 * S)
    else:
        mw = int((18 + 14 * mouth_open) * S)
        mh = int((8 + 18 * mouth_open) * S)
        d.ellipse([head_cx - mw, my - mh // 2, head_cx + mw, my + mh], fill=(138, 36, 52, 255), outline=outline, width=3 * S)
        if mh > 12 * S:
            d.chord([head_cx - mw + 4 * S, my - mh // 2, head_cx + mw - 4 * S, my + 6 * S], 180, 360, fill=(255, 255, 255, 255))
        if mh > 15 * S:
            d.chord([head_cx - mw // 2, my + 2 * S, head_cx + mw // 2, my + mh], 0, 180, fill=(235, 118, 126, 255))

    return im.resize((460, 640), Image.Resampling.LANCZOS)


# ---------------------------------------------------------------------------
# 2. ANIMATED 2D WORLDS + ACTION SCENE + SPLIT SCREEN + PROCESS FLOW
# ---------------------------------------------------------------------------
def _make_gradient_bg(top_c, mid_c, bot_c) -> Image.Image:
    ys = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    sky = np.zeros((H, W, 3), dtype=np.uint8)
    for c in range(3):
        u = top_c[c] * (1.0 - np.clip(ys * 2.0, 0, 1)) + mid_c[c] * np.clip(ys * 2.0, 0, 1)
        lo = mid_c[c] * (1.0 - np.clip((ys - 0.5) * 2.0, 0, 1)) + bot_c[c] * np.clip((ys - 0.5) * 2.0, 0, 1)
        sky[:, :, c] = np.clip(np.where(ys < 0.5, u, lo), 0, 255).astype(np.uint8)
    return Image.fromarray(sky, "RGB").convert("RGBA")


def render_animated_world(world_type: str, t: float, golden: bool = False) -> Image.Image:
    if world_type == "park":
        im = _make_gradient_bg((44, 34, 86), (222, 112, 82), (252, 206, 120)) if golden else _make_gradient_bg((36, 78, 138), (110, 172, 218), (242, 214, 170))
        d = ImageDraw.Draw(im)
        sy = 540 if golden else 440
        sr = int(105 + math.sin(t * 2.0) * 6)
        d.ellipse([W // 2 - sr * 2, sy - sr * 2, W // 2 + sr * 2, sy + sr * 2], fill=(255, 224, 132, 46))
        d.ellipse([W // 2 - sr, sy - sr, W // 2 + sr, sy + sr], fill=(255, 238, 175, 220))
        for cx0, cy0, sc, spd in [(180, 360, 1.0, 22), (760, 470, 0.85, 16), (480, 310, 0.72, 28)]:
            cx = int((cx0 + t * spd) % (W + 320)) - 160
            r = int(54 * sc)
            col = (255, 235, 210, 180) if golden else (255, 255, 255, 195)
            d.ellipse([cx - r * 2, cy0 - r, cx, cy0 + r], fill=col)
            d.ellipse([cx - r, cy0 - int(r * 1.4), cx + r, cy0 + r], fill=col)
            d.ellipse([cx, cy0 - int(r * 0.9), cx + r * 2, cy0 + r], fill=col)
        d.ellipse([-260, 840, 920, 1480], fill=(66, 62, 102, 255) if golden else (74, 128, 120, 255))
        d.ellipse([240, 880, 1420, 1520], fill=(44, 48, 76, 255) if golden else (48, 96, 86, 255))
        sway = math.sin(t * 2.3) * 14
        for tx, ty, sc in [(110, 960, 1.05), (960, 980, 1.15)]:
            d.rectangle([tx - 18, ty, tx + 18, ty + 320], fill=(78, 52, 42, 255))
            d.ellipse([tx - int(125 * sc) + sway, ty - int(145 * sc), tx + int(125 * sc) + sway, ty + int(75 * sc)], fill=(98, 68, 72, 255) if golden else (58, 92, 68, 255))
        d.rectangle([0, 1140, W, H], fill=(34, 38, 56, 255) if golden else (38, 76, 66, 255))
        return im

    if world_type == "sky_lab":
        im = _make_gradient_bg((14, 24, 52), (24, 54, 96), (18, 28, 48))
        d = ImageDraw.Draw(im)
        off = int((t * 26) % 72)
        for x in range(-72, W + 72, 72):
            d.line([(x + off, 0), (x + off, H)], fill=(86, 188, 255, 24), width=2)
        for y in range(-72, H + 72, 72):
            d.line([(0, y + off), (W, y + off)], fill=(86, 188, 255, 24), width=2)
        for i in range(12):
            px = int((i * 117 + t * 24) % W)
            py = int(280 + (i * 149) % 1050 + math.sin(t * 2.2 + i) * 18)
            d.ellipse([px - 5, py - 5, px + 5, py + 5], fill=(120, 224, 255, 120))
        return im

    # noir_city (Finance / Thriller / Rise & Fall)
    im = _make_gradient_bg((14, 18, 36), (30, 36, 68), (18, 22, 34))
    d = ImageDraw.Draw(im)
    # Moon + glowing skyline + blinking city windows
    d.ellipse([780, 290, 910, 420], fill=(248, 232, 188, 210))
    bldgs = [(0, 680, 150), (140, 560, 165), (295, 720, 145), (430, 510, 180), (600, 640, 150), (740, 540, 175), (905, 660, 180)]
    for bi, (bx, by, bw) in enumerate(bldgs):
        d.rectangle([bx, by, bx + bw, 1320], fill=(20, 26, 46, 255), outline=(42, 54, 86, 255), width=2)
        for wy in range(by + 30, 1220, 48):
            for wx in range(bx + 20, bx + bw - 24, 38):
                lit = ((wx + wy + bi + int(t * 0.6)) % 5) == 0
                if lit:
                    d.rectangle([wx, wy, wx + 18, wy + 24], fill=(255, 218, 112, 175))
    d.rectangle([0, 1180, W, H], fill=(14, 18, 30, 255))
    return im


def _fit_cover(img: Image.Image, tw: int, th: int, zoom: float = 1.0, pan_x: float = 0.0) -> Image.Image:
    ir = img.width / max(1, img.height)
    tr = tw / max(1, th)
    if ir > tr:
        nh = int(th * zoom)
        nw = int(nh * ir)
    else:
        nw = int(tw * zoom)
        nh = int(nw / ir)
    res = img.resize((max(tw, nw), max(th, nh)), Image.Resampling.BILINEAR)
    cx = (res.width - tw) // 2 + int(pan_x)
    cy = (res.height - th) // 2
    cx = max(0, min(res.width - tw, cx))
    cy = max(0, min(res.height - th, cy))
    return res.crop((cx, cy, cx + tw, cy + th))


def _draw_pip_host(canvas: Image.Image, char_img: Image.Image, badge_rgb: tuple, x: int = 815, y: int = 1045, size: int = 215):
    # Circular cartoon host PiP reacting in top-right corner!
    crop = char_img.crop((60, 10, 400, 350)).resize((size, size), Image.Resampling.BILINEAR)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, size, size], fill=255)
    bg = Image.new("RGBA", (size + 14, size + 14), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bg)
    bd.ellipse([0, 0, size + 13, size + 13], fill=(18, 22, 36, 235), outline=badge_rgb + (255,), width=6)
    bg.paste(crop, (7, 7), mask)
    canvas.alpha_composite(bg, (x, y))


def render_process_flow_frame(steps: List[str], stat_badge: str, t_beat: float, dur: float, font_path: str, world_type: str, t_global: float) -> Image.Image:
    canvas = render_animated_world(world_type, t_global)
    d = ImageDraw.Draw(canvas)
    f_num = ImageFont.truetype(font_path, 34)
    f_step = ImageFont.truetype(font_path, 40)
    f_stat = ImageFont.truetype(font_path, 52)

    clean_steps = [_strip_emoji(s).upper()[:42] for s in (steps or []) if _strip_emoji(s)][:3]
    if not clean_steps:
        clean_steps = ["STEP 1 · REAL PROCESS", "STEP 2 · HIDDEN CATCH", "STEP 3 · FINAL RESULT"]

    # Optional big top stat pill
    if stat_badge:
        st = _strip_emoji(stat_badge).upper()[:28]
        e0 = _ease_out(t_beat / 0.28)
        sy = int(310 + 40 * (1.0 - e0))
        sb = d.textbbox((0, 0), st, font=f_stat)
        sw = min(W - 140, (sb[2] - sb[0]) + 84)
        d.rounded_rectangle([W // 2 - sw // 2, sy, W // 2 + sw // 2, sy + 96], radius=24, fill=(210, 38, 48, 235), outline=(255, 224, 92, 255), width=4)
        d.text((W // 2 - (sb[2] - sb[0]) // 2, sy + 18), st, font=f_stat, fill=(255, 255, 255, 255))

    y0 = 460
    card_h = 185
    gap = 62
    for idx, stxt in enumerate(clean_steps):
        appear_t = idx * max(0.35, min(0.85, dur / (len(clean_steps) + 0.8)))
        if t_beat < appear_t:
            continue
        e = _ease_out((t_beat - appear_t) / 0.30)
        ox = int(-140 * (1.0 - e)) if idx % 2 == 0 else int(140 * (1.0 - e))
        cy = y0 + idx * (card_h + gap)
        is_last = (idx == len(clean_steps) - 1)
        outline_c = (255, 214, 72, 255) if is_last else (96, 212, 255, 240)
        d.rounded_rectangle([84 + ox, cy, W - 84 + ox, cy + card_h], radius=28, fill=(16, 22, 38, 232), outline=outline_c, width=4)
        # Number circle
        d.ellipse([114 + ox, cy + 48, 198 + ox, cy + 132], fill=outline_c)
        d.text((146 + ox, cy + 70), str(idx + 1), font=f_num, fill=(14, 18, 28, 255))
        # Wrapped step label
        lines, sf, ssz = _fit_lines(stxt, font_path, W - 340, max_lines=2, sizes=(38, 34, 30))
        ly = cy + (card_h - len(lines) * int(ssz * 1.25)) // 2
        for ln in lines:
            d.text((226 + ox, ly), " ".join(ln), font=sf, fill=(255, 255, 255, 255))
            ly += int(ssz * 1.25)

        # Animated arrow to next step
        if idx < len(clean_steps) - 1 and t_beat >= appear_t + 0.25:
            ay0 = cy + card_h + 6
            ay1 = cy + card_h + gap - 10
            d.line([(W // 2, ay0), (W // 2, ay1)], fill=(255, 218, 82, 255), width=8)
            d.polygon([(W // 2 - 18, ay1 - 14), (W // 2 + 18, ay1 - 14), (W // 2, ay1 + 4)], fill=(255, 218, 82, 255))

    return canvas


def render_split_screen_frame(
    top_img: Optional[Image.Image],
    bot_img: Optional[Image.Image],
    top_label: str,
    bot_label: str,
    t_beat: float,
    dur: float,
    font_path: str,
) -> Image.Image:
    canvas = Image.new("RGBA", (W, H), (14, 18, 30, 255))
    mid_y = H // 2 - 40
    z = 1.0 + 0.08 * min(1.0, t_beat / max(0.1, dur))

    if top_img is not None:
        t_crop = _fit_cover(top_img, W, mid_y, zoom=z).convert("RGBA")
        canvas.alpha_composite(t_crop, (0, 0))
    else:
        d0 = ImageDraw.Draw(canvas)
        d0.rectangle([0, 0, W, mid_y], fill=(22, 68, 58, 255))

    if bot_img is not None:
        b_crop = _fit_cover(bot_img, W, H - mid_y, zoom=z).convert("RGBA")
        canvas.alpha_composite(b_crop, (0, mid_y))
    else:
        d0 = ImageDraw.Draw(canvas)
        d0.rectangle([0, mid_y, W, H], fill=(82, 28, 38, 255))

    d = ImageDraw.Draw(canvas)
    # Glowing center divider + VS badge
    d.rectangle([0, mid_y - 7, W, mid_y + 7], fill=(255, 216, 72, 255))
    e = _ease_out(t_beat / 0.25)
    vr = int(52 * (0.6 + 0.4 * e))
    d.ellipse([W // 2 - vr, mid_y - vr, W // 2 + vr, mid_y + vr], fill=(214, 38, 48, 255), outline=(255, 224, 92, 255), width=6)
    f_vs = ImageFont.truetype(font_path, 40)
    vb = d.textbbox((0, 0), "VS", font=f_vs)
    d.text((W // 2 - (vb[2] - vb[0]) // 2, mid_y - (vb[3] - vb[1]) // 2 - 4), "VS", font=f_vs, fill=(255, 255, 255, 255))

    f_lbl = ImageFont.truetype(font_path, 38)
    for txt, py, col in [(_strip_emoji(top_label or "OPTION A").upper()[:26], 395, (42, 168, 112, 235)),
                         (_strip_emoji(bot_label or "OPTION B").upper()[:26], mid_y + 62, (214, 46, 56, 235))]:
        lb = d.textbbox((0, 0), txt, font=f_lbl)
        lw = (lb[2] - lb[0]) + 56
        d.rounded_rectangle([W // 2 - lw // 2, py, W // 2 + lw // 2, py + 70], radius=20, fill=col, outline=(255, 255, 255, 230), width=3)
        d.text((W // 2 - (lb[2] - lb[0]) // 2, py + 12), txt, font=f_lbl, fill=(255, 255, 255, 255))

    return canvas


# ---------------------------------------------------------------------------
# 3. MAIN ENTRY POINT: render_living_cartoon_v13
# ---------------------------------------------------------------------------
def render_living_cartoon_v13(
    brand: dict,
    config: dict,
    plan: dict,
    vos: list,
    work_dir: Path,
    out_mp4: Path,
    enable_ai_scenes: bool = True,
) -> dict:
    bid = str(brand.get("id") or "brand_1_suspense")
    cast = BRAND_CAST.get(bid) or BRAND_CAST["brand_1_suspense"]
    is_duo = bool(cast.get("duo", False))
    world_type = cast.get("world", "noir_city")

    beats = plan.get("beats") or []
    n_beats = min(len(beats), len(vos))
    if n_beats == 0:
        raise RuntimeError("No beats/voiceovers available for living_cartoon_v13.")

    font_path = _find_font()
    fallback_order = config.get("global", {}).get("image_fallback_order", ["cloudflare", "huggingface", "pollinations"])
    style_lock = (
        "Vibrant modern 2D flat-vector cartoon illustration, bold clean dark outlines, expressive characters, "
        "Kurzgesagt and Indian animated storytime aesthetic, cinematic lighting, NO text, NO letters, NO watermarks"
    )

    # Optional AI scene generator helper (lazy import so offline tests never break)
    gen_fn = None
    if enable_ai_scenes:
        try:
            from video_producer import generate_image_with_fallback
            gen_fn = generate_image_with_fallback
        except Exception:
            gen_fn = None

    # Build beat timeline + assign visual_modes dynamically if LLM omitted them
    timeline = []
    cur_t = 0.0
    twist_idx = max(1, int(n_beats * 0.65))
    for i in range(n_beats):
        if str(beats[i].get("role", "")).lower() in ("twist", "reveal", "climax") or beats[i].get("is_twist"):
            twist_idx = i
            break

    base_seed = abs(hash(str(plan.get("title") or bid))) % 900000 + 1000
    ai_imgs_ok = 0

    for i in range(n_beats):
        b = beats[i]
        samples, dur = _load_wav(Path(vos[i]), work_dir, tempo=1.10)
        is_twist = (i == twist_idx)
        is_cta = (i == n_beats - 1)
        pre = 0.28 if is_twist else (0.10 if i == 0 else 0.12)
        tail = 0.78 if is_cta else 0.07
        v_start = cur_t + pre
        v_end = v_start + dur
        b_end = v_end + tail

        # Per-frame RMS lip-sync envelope
        hop = max(1, int(SR / FPS))
        mono = np.mean(np.abs(samples), axis=1)
        nf = max(1, int(math.ceil(dur * FPS)))
        rms = np.zeros(nf, dtype=np.float32)
        for k in range(nf):
            seg = mono[k * hop : (k + 1) * hop]
            rms[k] = float(np.sqrt(np.mean(seg ** 2))) if len(seg) else 0.0
        p95 = float(np.percentile(rms, 95)) if len(rms) else 1.0
        if p95 > 1e-4:
            rms = np.clip(rms / p95, 0.0, 1.0)

        cap_raw = _strip_emoji(b.get("caption_line") or b.get("line") or b.get("tts_line") or "")
        v_mode = str(b.get("visual_mode") or "").strip().lower()
        if v_mode not in ("cartoon_host", "action_scene", "split_screen", "process_flow"):
            # Smart default choreography: Hook=host, CTA=host, middle alternates action_scene/process_flow/split_screen!
            if i == 0 or is_cta:
                v_mode = "cartoon_host"
            elif bid == "brand_6_world_en":
                v_mode = "process_flow" if (i % 2 == 1) else "action_scene"
            elif is_twist:
                v_mode = "action_scene"
            elif i == max(2, n_beats - 2):
                v_mode = "split_screen"
            elif i % 2 == 1:
                v_mode = "action_scene"
            else:
                v_mode = "process_flow"

        # Generate custom 2D cartoon action image(s) when needed
        scene_img = None
        top_img, bot_img = None, None
        v_action = _strip_emoji(b.get("visual_action") or b.get("image_prompt") or cap_raw)

        if v_mode == "action_scene" and gen_fn is not None:
            img_p = work_dir / f"v13_action_{i}.jpg"
            try:
                prov = gen_fn(prompt=v_action, out_path=img_p, fallback_order=fallback_order, seed=base_seed + i * 19, art_style=style_lock, aspect="9:16")
                if prov and img_p.exists() and img_p.stat().st_size > 4000:
                    scene_img = Image.open(img_p).convert("RGB")
                    ai_imgs_ok += 1
            except Exception as exc:
                print(f"[v13 Action Scene Fallback] Beat {i+1}: {str(exc)[:90]}")
            if scene_img is None:
                # Graceful fallback to animated process_flow (never crashes!)
                v_mode = "process_flow"

        if v_mode == "split_screen" and gen_fn is not None:
            st_p = _strip_emoji(b.get("split_top") or f"Positive smart choice for {plan.get('title', '')}")
            sb_p = _strip_emoji(b.get("split_bottom") or f"Costly mistake trap for {plan.get('title', '')}")
            for side_nm, prm in (("top", st_p), ("bot", sb_p)):
                sp = work_dir / f"v13_split_{i}_{side_nm}.jpg"
                try:
                    prov = gen_fn(prompt=prm, out_path=sp, fallback_order=fallback_order, seed=base_seed + i * 31 + (1 if side_nm == "top" else 2), art_style=style_lock, aspect="1:1")
                    if prov and sp.exists() and sp.stat().st_size > 4000:
                        im_loaded = Image.open(sp).convert("RGB")
                        if side_nm == "top":
                            top_img = im_loaded
                        else:
                            bot_img = im_loaded
                        ai_imgs_ok += 1
                except Exception:
                    pass

        steps = b.get("process_steps") if isinstance(b.get("process_steps"), list) else []
        if not steps and v_mode == "process_flow":
            # Auto-split caption into crisp 2-3 visual steps
            parts = [p.strip() for p in re.split(r"[—–,:-]+", cap_raw) if len(p.strip()) >= 5]
            steps = parts[:3] if len(parts) >= 2 else [cap_raw[:38], _strip_emoji(b.get("callout") or "KEY TAKEAWAY")]

        sfx_nm = str(b.get("sfx") or "").strip().lower()
        if not sfx_nm:
            sfx_nm = "boom" if is_twist else ("ding" if is_cta else ("whoosh" if v_mode != "cartoon_host" else "pop"))
        if not sfx_nm.endswith(".wav"):
            sfx_nm += ".wav"

        timeline.append({
            "idx": i,
            "samples": samples,
            "beat_start": cur_t,
            "voice_start": v_start,
            "voice_end": v_end,
            "beat_end": b_end,
            "voice_dur": dur,
            "rms": rms,
            "speaker": str(b.get("speaker") or "speaker_a"),
            "mood": str(b.get("emotion") or b.get("mood") or "explaining"),
            "visual_mode": v_mode,
            "scene_img": scene_img,
            "top_img": top_img,
            "bot_img": bot_img,
            "split_top_lbl": _strip_emoji(b.get("split_top") or "SMART MOVE"),
            "split_bot_lbl": _strip_emoji(b.get("split_bottom") or "HIDDEN TRAP"),
            "process_steps": steps,
            "callout": _strip_emoji(b.get("callout") or b.get("hud_header") or ""),
            "caption": cap_raw,
            "words": cap_raw.split(),
            "is_twist": is_twist,
            "is_cta": is_cta,
            "sfx": sfx_nm,
        })
        cur_t = b_end

    total_dur = cur_t
    total_samples = int(math.ceil(total_dur * SR))

    # Master Cinema Audio Mix (Voice + Auto-Ducked BGM + SFX)
    voice_buf = np.zeros((total_samples, 2), dtype=np.float32)
    for b in timeline:
        s0 = int(b["voice_start"] * SR)
        s1 = min(total_samples, s0 + len(b["samples"]))
        voice_buf[s0:s1] += b["samples"][: s1 - s0] * 0.96

    bgm_buf = np.zeros((total_samples, 2), dtype=np.float32)
    bgm_p = RES_DIR / "bgm" / cast.get("bgm", "bgm_suspense.mp3")
    if bgm_p.exists():
        bgm_raw, _ = _load_wav(bgm_p, work_dir, tempo=1.0)
        reps = int(math.ceil(total_samples / max(1, len(bgm_raw))))
        bgm_buf = np.tile(bgm_raw, (reps, 1))[:total_samples] * 0.16
        env = np.mean(np.abs(voice_buf), axis=1)
        win = int(SR * 0.08)
        env_s = np.convolve(env, np.ones(win, dtype=np.float32) / win, mode="same")
        bgm_buf *= np.clip(1.0 - env_s * 5.0, 0.34, 1.0)[:, None]

    sfx_buf = np.zeros((total_samples, 2), dtype=np.float32)
    sfx_cache: Dict[str, np.ndarray] = {}
    for b in timeline:
        sp = RES_DIR / "sfx" / b["sfx"]
        if sp.exists():
            if b["sfx"] not in sfx_cache:
                sfx_cache[b["sfx"]], _ = _load_wav(sp, work_dir, tempo=1.0)
            sa = sfx_cache[b["sfx"]]
            s0 = int((b["voice_start"] if b["is_twist"] else b["beat_start"]) * SR)
            s1 = min(total_samples, s0 + len(sa))
            if s1 > s0:
                sfx_buf[s0:s1] += sa[: s1 - s0] * (0.55 if b["is_twist"] else 0.36)

    mix = voice_buf + bgm_buf + sfx_buf
    pk = float(np.max(np.abs(mix))) if len(mix) else 1.0
    if pk > 0.94:
        mix *= 0.94 / pk
    mix_wav = work_dir / "v13_master_mix.wav"
    with wave.open(str(mix_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes())

    # Scrim, Fonts, Title & Dynamic CTA
    scrim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scrim)
    for y in range(0, 295):
        sd.line([(0, y), (W, y)], fill=(8, 10, 18, int(175 * (1.0 - y / 295.0) ** 1.3)))
    for y in range(H - 600, H):
        sd.line([(0, y), (W, y)], fill=(8, 10, 18, int(218 * ((y - (H - 600)) / 600.0) ** 1.25)))

    font_tag = ImageFont.truetype(font_path, 25)
    font_spk = ImageFont.truetype(font_path, 28)
    font_cta_sm = ImageFont.truetype(font_path, 28)
    font_cta_lg = ImageFont.truetype(font_path, 40)
    font_callout = ImageFont.truetype(font_path, 34)

    brand_tag = re.sub(r"\s*\([^)]*\)", "", _strip_emoji(brand.get("name", "AIRA STUDIO"))).strip().upper()[:28]
    raw_title = _strip_emoji(plan.get("title", "")).upper()
    if len(raw_title) > 54:
        raw_title = raw_title[:53].rsplit(" ", 1)[0]
    title_lines, font_title_fit, title_sz = _fit_lines(raw_title, font_path, W - 110, max_lines=2, sizes=(42, 38, 34)) if raw_title else ([], font_tag, 38)

    raw_cta = _strip_emoji(plan.get("cta_keyword") or plan.get("cta_prompt") or "").strip()
    if not raw_cta:
        last_txt = (timeline[-1]["caption"] + " " + timeline[-1]["callout"]).lower()
        if re.search(r"\ba\s*(ya|or|/)\s*b\b", last_txt):
            raw_cta = "A  or  B ?"
        elif re.search(r"\b1\s*(ya|or|/)\s*2\b", last_txt):
            raw_cta = "1  or  2 ?"
        elif re.search(r"\b(yes|haan|ha)\s*(ya|or|/)\s*(no|nahi|na)\b", last_txt):
            raw_cta = "YES  or  NO ?"
        else:
            raw_cta = "COMMENT YOUR PICK !"
    cta_prompt = raw_cta.upper()[:34]

    for b in timeline:
        b["cap_lines"], b["cap_font"], b["cap_sz"] = _fit_lines(b["caption"], font_path, W - 120, max_lines=3, sizes=(48, 42, 36, 32))

    # Pre-build PLOT TWIST stamp
    twist_badge = Image.new("RGBA", (540, 128), (0, 0, 0, 0))
    bd = ImageDraw.Draw(twist_badge)
    bd.rounded_rectangle([8, 8, 532, 120], radius=18, fill=(195, 24, 34, 238), outline=(255, 224, 90, 255), width=6)
    f_tw = ImageFont.truetype(font_path, 44)
    tbw = bd.textbbox((0, 0), "PLOT TWIST!", font=f_tw)
    bd.text((270 - (tbw[2] - tbw[0]) // 2, 36), "PLOT TWIST!", font=f_tw, fill=(255, 255, 255, 255))
    twist_badge = twist_badge.rotate(-6, resample=Image.Resampling.BICUBIC, expand=True)

    # Stream 30fps RGB frames directly into FFmpeg
    total_frames = int(math.ceil(total_dur * FPS))
    ff = subprocess.Popen(
        [
            "ffmpeg", "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS), "-i", "-",
            "-i", str(mix_wav),
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
            str(out_mp4),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    for f in range(total_frames):
        t = f / FPS
        cur = timeline[-1]
        for b in timeline:
            if b["beat_start"] <= t < b["beat_end"]:
                cur = b
                break

        t_beat = t - cur["beat_start"]
        b_dur = max(0.1, cur["beat_end"] - cur["beat_start"])
        if cur["voice_start"] <= t < cur["voice_end"]:
            rf = min(len(cur["rms"]) - 1, int((t - cur["voice_start"]) * FPS))
            rms_v = float(cur["rms"][rf])
        else:
            rms_v = 0.0

        active_spk = cur["speaker"] if (is_duo and cur["speaker"] == "speaker_b") else "speaker_a"
        spk_spec = cast[active_spk]
        v_mode = cur["visual_mode"]

        # 1) Render Beat Visual Mode
        if v_mode == "action_scene" and cur["scene_img"] is not None:
            z = 1.0 + 0.10 * min(1.0, t_beat / b_dur)
            pan = math.sin(t_beat * 1.4) * 18.0
            if cur["is_twist"] and t_beat < 0.35:
                pan += math.sin(t_beat * 55.0) * 18.0
            canvas = _fit_cover(cur["scene_img"], W, H, zoom=z, pan_x=pan).convert("RGBA")
            # Corner PiP Moving 2D Cartoon Host reacting live!
            pip_char = draw_rigged_character(spk_spec, cur["mood"], rms_v, _get_blink(t, 0.5), t, rms_v > 0.05, gesture="point_up")
            _draw_pip_host(canvas, pip_char, spk_spec["badge"])
        elif v_mode == "split_screen":
            canvas = render_split_screen_frame(cur["top_img"], cur["bot_img"], cur["split_top_lbl"], cur["split_bot_lbl"], t_beat, b_dur, font_path)
        elif v_mode == "process_flow":
            canvas = render_process_flow_frame(cur["process_steps"], cur["callout"], t_beat, b_dur, font_path, world_type, t)
            pip_char = draw_rigged_character(spk_spec, cur["mood"], rms_v, _get_blink(t, 0.8), t, rms_v > 0.05, gesture="point_up")
            _draw_pip_host(canvas, pip_char, spk_spec["badge"])
        else:
            # Living 2D Rigged Cartoon Host(s) in Animated World!
            canvas = render_animated_world(world_type, t, golden=cur["is_cta"])
            ent = _ease_out(t_beat / 0.32) if (cur["idx"] == 0 or cur["is_cta"]) else 1.0
            if is_duo:
                a_img = draw_rigged_character(cast["speaker_a"], cur["mood"] if active_spk == "speaker_a" else "listening",
                                              rms_v if active_spk == "speaker_a" else 0.0, _get_blink(t, 0.3), t, active_spk == "speaker_a" and rms_v > 0.05,
                                              gesture="shrug" if cur["idx"] == 0 else "point_up", gaze_dir=1)
                b_img = draw_rigged_character(cast["speaker_b"], cur["mood"] if active_spk == "speaker_b" else "listening",
                                              rms_v if active_spk == "speaker_b" else 0.0, _get_blink(t, 1.8), t, active_spk == "speaker_b" and rms_v > 0.05,
                                              gesture="book_point" if active_spk == "speaker_b" else "idle", gaze_dir=-1)
                sa = 1.24 if active_spk == "speaker_a" else 1.14
                sb = 1.24 if active_spk == "speaker_b" else 1.14
                a_s = a_img.resize((int(460 * sa), int(640 * sa)), Image.Resampling.BILINEAR)
                b_s = b_img.resize((int(460 * sb), int(640 * sb)), Image.Resampling.BILINEAR)
                ax, ay = int(285 - 110 * (1.0 - ent) - a_s.width // 2), 1530 - a_s.height
                bx, by = int(795 + 110 * (1.0 - ent) - b_s.width // 2), 1530 - b_s.height
                if active_spk == "speaker_a":
                    canvas.alpha_composite(b_s, (bx, by))
                    canvas.alpha_composite(a_s, (ax, ay))
                else:
                    canvas.alpha_composite(a_s, (ax, ay))
                    canvas.alpha_composite(b_s, (bx, by))
            else:
                gest = "point_up" if cur["idx"] > 0 else "shrug"
                h_img = draw_rigged_character(spk_spec, cur["mood"], rms_v, _get_blink(t, 0.5), t, rms_v > 0.05, gesture=gest)
                h_s = h_img.resize((int(460 * 1.48), int(640 * 1.48)), Image.Resampling.BILINEAR)
                canvas.alpha_composite(h_s, (W // 2 - h_s.width // 2, int(1560 + 95 * (1.0 - ent) - h_s.height)))

        # 2) Twist Flash + Stamp + Whip-cut flash
        if cur["is_twist"] and t >= cur["voice_start"]:
            dt_tw = t - cur["voice_start"]
            if dt_tw < 0.14:
                fa = int(190 * (1.0 - dt_tw / 0.14))
                canvas.alpha_composite(Image.new("RGBA", (W, H), (255, 255, 255, fa)))
            se = _ease_out(dt_tw / 0.18)
            ss = 1.45 - 0.45 * se
            bw_s, bh_s = int(twist_badge.width * ss), int(twist_badge.height * ss)
            canvas.alpha_composite(twist_badge.resize((bw_s, bh_s), Image.Resampling.BILINEAR), (W // 2 - bw_s // 2, 270 - bh_s // 2))
        elif cur["idx"] > 0 and t_beat < 0.10:
            fa = int(110 * (1.0 - t_beat / 0.10))
            canvas.alpha_composite(Image.new("RGBA", (W, H), (255, 255, 255, fa)))

        # 3) Scrim + Header + 2-line Auto-Fit Title
        canvas.alpha_composite(scrim)
        draw = ImageDraw.Draw(canvas)

        tb = draw.textbbox((0, 0), brand_tag, font=font_tag)
        tw = tb[2] - tb[0]
        draw.rounded_rectangle([W // 2 - tw // 2 - 24, 96, W // 2 + tw // 2 + 24, 138], radius=21, fill=(20, 24, 38, 215), outline=(255, 216, 72, 235), width=2)
        draw.text((W // 2 - tw // 2, 102), brand_tag, font=font_tag, fill=(255, 224, 86, 255))

        ty = 152
        for tl in title_lines:
            tl_s = " ".join(tl)
            ttb = draw.textbbox((0, 0), tl_s, font=font_title_fit)
            draw.text((W // 2 - (ttb[2] - ttb[0]) // 2, ty), tl_s, font=font_title_fit, fill=(255, 255, 255, 255), stroke_width=5, stroke_fill=(10, 12, 20, 255))
            ty += int(title_sz * 1.18)

        # Optional floating callout pill on action_scene
        if v_mode == "action_scene" and cur["callout"]:
            c_txt = cur["callout"].upper()[:30]
            cb = draw.textbbox((0, 0), c_txt, font=font_callout)
            cw_p = (cb[2] - cb[0]) + 48
            draw.rounded_rectangle([54, 290, 54 + cw_p, 354], radius=18, fill=(18, 24, 42, 225), outline=(255, 214, 72, 245), width=3)
            draw.text((78, 302), c_txt, font=font_callout, fill=(255, 224, 92, 255))

        # 4) Speaker Pill + Karaoke Captions
        spk_nm = spk_spec["name"]
        sb = draw.textbbox((0, 0), spk_nm, font=font_spk)
        sw = sb[2] - sb[0]
        cap_top = 1355 if not cur["is_cta"] else 1310
        draw.rounded_rectangle([W // 2 - sw // 2 - 22, cap_top - 52, W // 2 + sw // 2 + 22, cap_top - 12], radius=16, fill=spk_spec["badge"] + (242,))
        draw.text((W // 2 - sw // 2, cap_top - 47), spk_nm, font=font_spk, fill=(255, 255, 255, 255))

        n_words = max(1, len(cur["words"]))
        w_prog = max(0.0, min(1.0, (t - cur["voice_start"]) / max(0.1, cur["voice_dur"])))
        active_w = int(w_prog * n_words)

        w_idx = 0
        ly = cap_top
        cap_lh = int(cur["cap_sz"] * 1.26)
        for line_w in cur["cap_lines"]:
            l_str = " ".join(line_w)
            lb = draw.textbbox((0, 0), l_str, font=cur["cap_font"])
            lx = W // 2 - (lb[2] - lb[0]) // 2
            for w in line_w:
                is_num = any(ch.isdigit() for ch in w) or w.strip(".,!?").upper() in ("FREE", "TRAP", "TWIST", "GST", "SYSTEM", "1%", "37X", "NEVER", "SECRET")
                if w_idx == active_w:
                    fc = (255, 224, 72, 255)
                elif is_num:
                    fc = (255, 108, 92, 255)
                else:
                    fc = (255, 255, 255, 255)
                draw.text((lx, ly), w, font=cur["cap_font"], fill=fc, stroke_width=5, stroke_fill=(10, 12, 20, 255))
                lx += draw.textbbox((0, 0), w + " ", font=cur["cap_font"])[2]
                w_idx += 1
            ly += cap_lh

        # 5) Dynamic CTA Box
        if cur["is_cta"] and t >= cur["voice_start"] + 0.45:
            ce = _ease_out((t - (cur["voice_start"] + 0.45)) / 0.30)
            cy = int(1660 + 80 * (1.0 - ce))
            draw.rounded_rectangle([85, cy, W - 85, cy + 148], radius=26, fill=(18, 22, 36, 238), outline=(255, 220, 60, 255), width=4)
            pl = "COMMENT YOUR ANSWER"
            pb = draw.textbbox((0, 0), pl, font=font_cta_sm)
            draw.text((W // 2 - (pb[2] - pb[0]) // 2, cy + 20), pl, font=font_cta_sm, fill=(180, 204, 234, 255))
            cb_l = draw.textbbox((0, 0), cta_prompt, font=font_cta_lg)
            draw.text((W // 2 - (cb_l[2] - cb_l[0]) // 2, cy + 68), cta_prompt, font=font_cta_lg, fill=(255, 226, 82, 255))

        # Golden Progress Bar
        draw.rectangle([0, H - 12, int(W * (t / max(0.1, total_dur))), H], fill=(255, 214, 68, 255))
        ff.stdin.write(canvas.convert("RGB").tobytes())

    ff.stdin.close()
    ff.wait()
    if ff.returncode != 0:
        raise RuntimeError(f"FFmpeg encode failed with code {ff.returncode}")

    return {
        "duration": round(total_dur, 2),
        "duration_sec": round(total_dur, 2),
        "beats_count": n_beats,
        "cuts": n_beats,
        "visual_score": 10,
        "visual_fixes": 0,
        "ai_action_scenes": ai_imgs_ok,
        "providers": ["living_cartoon_v13", "rigged_2d_lipsync", "split_screen_process"],
        "providers_used": ["living_cartoon_v13"],
        "draft_only": False,
    }
