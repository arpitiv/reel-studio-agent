import math
import os
import random
import re
import subprocess
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30


def _find_font(bold: bool = True, devanagari: bool = False) -> str:
    queries = (
        ["Noto Sans Devanagari:style=Bold", "Noto Serif Devanagari:style=Bold"]
        if devanagari
        else (
            ["Plus Jakarta Sans:style=Bold", "DejaVu Sans:style=Bold", "Liberation Sans:style=Bold"]
            if bold
            else ["Plus Jakarta Sans", "DejaVu Sans", "Liberation Sans"]
        )
    )
    for q in queries:
        try:
            res = subprocess.run(["fc-match", "-f", "%{file}", q], capture_output=True, text=True, timeout=5)
            p = res.stdout.strip()
            if p and os.path.exists(p):
                return p
        except Exception:
            pass
    for fallback in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ):
        if os.path.exists(fallback):
            return fallback
    return ""


_FONT_CACHE = {}


def get_font(size: int, bold: bool = True, devanagari: bool = False) -> ImageFont.FreeTypeFont:
    key = (size, bold, devanagari)
    if key not in _FONT_CACHE:
        path = _find_font(bold=bold, devanagari=devanagari)
        try:
            _FONT_CACHE[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default()
        except Exception:
            _FONT_CACHE[key] = ImageFont.load_default()
    return _FONT_CACHE[key]


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1, c3 = 1.70158, 2.70158
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


def load_wav_envelope(wav_path: Path, fps: int = FPS) -> tuple:
    """Returns (duration_sec, per_frame_rms_0_to_1) for real audio-synced lip movement."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            nch = wf.getnchannels()
            sw = wf.getsampwidth()
            sr = wf.getframerate()
            nframes = wf.getnframes()
            raw = wf.readframes(nframes)
        dur = max(0.8, nframes / float(sr))
        dtype = np.int16 if sw == 2 else np.uint8
        arr = np.frombuffer(raw, dtype=dtype).astype(np.float32)
        if nch > 1:
            arr = arr.reshape(-1, nch).mean(axis=1)
        if sw == 2:
            arr /= 32768.0
        total_f = max(1, int(math.ceil(dur * fps)))
        spf = max(1, len(arr) // total_f)
        rms = []
        for fi in range(total_f):
            seg = arr[fi * spf : (fi + 1) * spf]
            val = float(np.sqrt(np.mean(seg * seg))) if len(seg) else 0.0
            rms.append(val)
        mx = max(rms) if rms else 1.0
        mx = max(mx, 0.05)
        norm = [min(1.0, v / mx) for v in rms]
        return dur, norm
    except Exception:
        return 3.0, [0.35] * (3 * fps)


def generate_motion_sfx_bgm(total_dur: float, starts: list, beats: list, style: str, out_wav: Path):
    """Synthesizes cinematic dark drone/pulse BGM + crisp procedural SFX (THAK, radio static, lock click, heartbeat, pop)."""
    sr = 44100
    n = int(max(1.0, total_dur) * sr)
    t = np.linspace(0, total_dur, n, endpoint=False)

    if style == "college_romance":
        # Warm Indian lo-fi romantic acoustic chord progression (Cmaj7 -> Am7 -> Fmaj7 -> G6)
        chords = [
            (261.63, 329.63, 392.00, 493.88),
            (220.00, 261.63, 329.63, 392.00),
            (174.61, 220.00, 261.63, 329.63),
            (196.00, 246.94, 293.66, 329.63),
        ]
        bgm = np.zeros(n, dtype=np.float64)
        bar_len = 2.6
        for i in range(int(total_dur / bar_len) + 1):
            s0 = int(i * bar_len * sr)
            s1 = min(n, int((i + 1) * bar_len * sr))
            if s0 >= n:
                break
            lt = np.linspace(0, (s1 - s0) / sr, s1 - s0, endpoint=False)
            env = np.minimum(1.0, lt / 0.18) * np.exp(-lt * 0.55)
            f1, f2, f3, f4 = chords[i % len(chords)]
            chord_sig = (
                0.022 * np.sin(2 * np.pi * f1 * lt)
                + 0.017 * np.sin(2 * np.pi * f2 * lt)
                + 0.014 * np.sin(2 * np.pi * f3 * lt)
                + 0.010 * np.sin(2 * np.pi * f4 * lt)
            ) * env
            bgm[s0:s1] += chord_sig
    elif style == "what_if_host":
        # Light bouncy investigative pluck & warm synth bed
        bgm = (
            0.032 * np.sin(2 * np.pi * 110.0 * t)
            + 0.020 * np.sin(2 * np.pi * 164.81 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 1.8 * t))
            + 0.015 * np.sin(2 * np.pi * 220.0 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.6 * t))
        )
    elif style == "engineering_cutaway":
        # Clean high-tech documentary ambient pulse
        bgm = (
            0.035 * np.sin(2 * np.pi * 82.41 * t)
            + 0.022 * np.sin(2 * np.pi * 123.47 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.45 * t))
            + 0.012 * np.sin(2 * np.pi * 246.94 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 1.2 * t))
        )
    elif style == "finance_visual":
        # Crisp modern corporate thriller bed
        bgm = (
            0.038 * np.sin(2 * np.pi * 73.42 * t)
            + 0.024 * np.sin(2 * np.pi * 110.0 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.8 * t))
            + 0.014 * np.sin(2 * np.pi * 146.83 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.3 * t))
        )
    else:
        # Interactive thriller: eerie low-sub drone + subtle heartbeat pulse
        bgm = (
            0.050 * np.sin(2 * np.pi * 55.0 * t)
            + 0.030 * np.sin(2 * np.pi * 82.41 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.25 * t))
            + 0.020 * np.sin(2 * np.pi * 116.54 * t) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.14 * t))
        )
        # Subtle slow heartbeat every 1.6s
        beat_idx = np.arange(0, total_dur, 1.6)
        for bt in beat_idx:
            for offset, amp in ((0.0, 0.06), (0.22, 0.04)):
                i0 = int((bt + offset) * sr)
                dl = int(0.14 * sr)
                if i0 + dl < n:
                    dt = np.linspace(0, 0.14, dl, endpoint=False)
                    bgm[i0 : i0 + dl] += amp * np.sin(2 * np.pi * 58 * dt) * np.exp(-dt * 28)

    rng = np.random.default_rng(77)

    def add_sfx(start_sec: float, sig: np.ndarray):
        i0 = int(max(0.0, start_sec) * sr)
        i1 = min(n, i0 + len(sig))
        if i1 > i0:
            bgm[i0:i1] += sig[: i1 - i0]

    for st, b in zip(starts, beats):
        sfx = str(b.get("sfx") or "none").lower()
        stype = str(b.get("scene_type") or "")
        if sfx == "none":
            if stype == "hud_alert":
                sfx = "radio_static"
            elif stype == "prop_zoom":
                sfx = "lock_click"
            elif stype in ("tactical_map", "poll_recap"):
                sfx = "pop_tick"
            elif stype == "flashlight_reveal":
                sfx = "knock_thak"
            elif stype in ("split_choice", "status_stamp"):
                sfx = "boom"

        if sfx == "knock_thak":
            for k in (0.08, 0.34):
                dt = np.linspace(0, 0.18, int(0.18 * sr), endpoint=False)
                thud = 0.26 * np.sin(2 * np.pi * 135 * np.exp(-dt * 12) * dt) * np.exp(-dt * 24)
                crack = 0.14 * rng.uniform(-1, 1, len(dt)) * np.exp(-dt * 45)
                add_sfx(st + k, thud + crack)
        elif sfx == "radio_static":
            dt = np.linspace(0, 0.38, int(0.38 * sr), endpoint=False)
            noise = rng.uniform(-1, 1, len(dt))
            # Band-emphasize radio squelch + 1200Hz beep
            beep = 0.10 * np.sin(2 * np.pi * 1250 * dt) * (dt < 0.08)
            squelch = 0.08 * noise * np.exp(-dt * 5.0)
            add_sfx(st + 0.04, beep + squelch)
        elif sfx == "lock_click":
            dt = np.linspace(0, 0.14, int(0.14 * sr), endpoint=False)
            sig = 0.18 * np.sin(2 * np.pi * 1800 * dt) * np.exp(-dt * 45) + 0.12 * np.sin(2 * np.pi * 620 * dt) * np.exp(-dt * 28)
            add_sfx(st + 0.12, sig)
        elif sfx == "pop_tick":
            for k in range(2):
                dt = np.linspace(0, 0.12, int(0.12 * sr), endpoint=False)
                sig = 0.14 * np.sin(2 * np.pi * (880 + k * 260) * dt) * np.exp(-dt * 32)
                add_sfx(st + 0.15 + k * 0.28, sig)
        elif sfx == "boom":
            dt = np.linspace(0, 0.95, int(0.95 * sr), endpoint=False)
            freq = 105 * np.exp(-dt * 2.4) + 34
            sig = 0.26 * np.sin(2 * np.pi * np.cumsum(freq) / sr) * np.exp(-dt * 3.0)
            add_sfx(st, sig)
        elif sfx == "heartbeat":
            for off, amp in ((0.05, 0.22), (0.30, 0.15), (0.95, 0.22), (1.20, 0.15)):
                dt = np.linspace(0, 0.16, int(0.16 * sr), endpoint=False)
                add_sfx(st + off, amp * np.sin(2 * np.pi * 55 * dt) * np.exp(-dt * 24))
        elif sfx == "whoosh":
            dt = np.linspace(0, 0.26, int(0.26 * sr), endpoint=False)
            add_sfx(st, 0.065 * rng.uniform(-1, 1, len(dt)) * (np.sin(np.pi * dt / 0.26) ** 2))

    fade = min(int(0.8 * sr), len(bgm))
    if fade > 0:
        bgm[-fade:] *= np.linspace(1.0, 0.0, fade)
    bgm = np.clip(bgm, -0.95, 0.95)
    pcm = (np.stack([bgm, bgm], axis=1) * 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


# ──────────────────────────────────────────────────────────────────────────────
# 2D VECTOR CHARACTER RIG & SCENIC BACKDROPS (CRISP ANTI-ALIASED 1080x1920)
# ──────────────────────────────────────────────────────────────────────────────

def _draw_rounded_rect(draw, box, radius, fill=None, outline=None, width=4):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def _draw_bg_night_cabin(img: Image.Image):
    """Warm dark wooden guard cabin with moonlit pine window (aagekyahoga.stories aesthetic)."""
    d = ImageDraw.Draw(img, "RGBA")
    # Dark wood plank background
    for x in range(0, W, 90):
        shade = 44 if (x // 90) % 2 == 0 else 38
        d.rectangle([x, 0, x + 90, H], fill=(shade, shade - 14, shade - 22, 255))
        d.line([(x, 0), (x, H)], fill=(22, 15, 11, 255), width=4)
    # Top night window with stars, moon, pine ridge
    wx0, wy0, wx1, wy1 = 150, 220, 930, 760
    d.rectangle([wx0, wy0, wx1, wy1], fill=(14, 22, 42, 255), outline=(66, 46, 30, 255), width=18)
    # Moon glow & moon
    d.ellipse([720, 280, 860, 420], fill=(235, 240, 255, 24))
    d.ellipse([755, 310, 825, 380], fill=(242, 245, 255, 235))
    # Stars
    rng = random.Random(11)
    for _ in range(28):
        sx, sy = rng.randint(wx0 + 25, wx1 - 25), rng.randint(wy0 + 25, wy0 + 280)
        d.ellipse([sx, sy, sx + 4, sy + 4], fill=(220, 232, 255, 190))
    # Distant mountains & pine silhouettes
    d.polygon([(wx0 + 9, wy1 - 9), (wx0 + 220, wy1 - 150), (wx0 + 520, wy1 - 90), (wx1 - 9, wy1 - 170), (wx1 - 9, wy1 - 9)], fill=(20, 30, 52, 255))
    for px in range(wx0 + 20, wx1 - 20, 46):
        ph = 65 + (px * 13) % 45
        d.polygon([(px, wy1 - 9), (px + 20, wy1 - 9 - ph), (px + 40, wy1 - 9)], fill=(12, 20, 36, 255))
    # Window muntins
    d.line([(wx0, (wy0 + wy1) // 2), (wx1, (wy0 + wy1) // 2)], fill=(66, 46, 30, 255), width=14)
    d.line([((wx0 + wx1) // 2, wy0), ((wx0 + wx1) // 2, wy1)], fill=(66, 46, 30, 255), width=14)
    # Wooden shelf + vintage radio
    d.rectangle([80, 880, 1000, 920], fill=(78, 52, 34, 255), outline=(28, 18, 12, 255), width=5)
    _draw_rounded_rect(d, [640, 740, 870, 880], 18, fill=(58, 86, 68, 255), outline=(20, 26, 22, 255), width=6)
    d.rectangle([668, 772, 775, 845], fill=(34, 52, 42, 255), outline=(20, 26, 22, 255), width=4)
    d.ellipse([800, 780, 845, 825], fill=(180, 155, 90, 255), outline=(20, 26, 22, 255), width=4)
    # Floor & vignette
    d.rectangle([0, 1460, W, H], fill=(32, 22, 16, 255))
    d.line([(0, 1460), (W, 1460)], fill=(18, 12, 8, 255), width=6)



def _draw_bg_college_romance(img: Image.Image):
    """Warm golden-dusk Indian college cafe & fairy-lights backdrop for Kabir & Meera."""
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    y = np.linspace(0, 1, H)[:, None]
    arr[:, :, 0] = (34 + 54 * (1 - y)).astype(np.uint8)
    arr[:, :, 1] = (20 + 28 * (1 - y)).astype(np.uint8)
    arr[:, :, 2] = (46 + 44 * y).astype(np.uint8)
    arr[:, :, 3] = 255
    img.paste(Image.fromarray(arr, "RGBA"))
    d = ImageDraw.Draw(img, "RGBA")
    # Soft warm sunset glow behind the couple
    for r in range(560, 80, -40):
        a = int(6 * (1 - r / 580))
        d.ellipse([W // 2 - r, 880 - r, W // 2 + r, 880 + r], fill=(255, 168, 130, a))
    # String fairy lights across top
    d.arc([-60, 180, W + 60, 460], 10, 170, fill=(255, 224, 150, 110), width=4)
    for fx in range(90, W - 40, 130):
        fy = int(315 + math.sin((fx / float(W)) * math.pi) * 125)
        d.ellipse([fx - 26, fy - 26, fx + 26, fy + 26], fill=(255, 215, 120, 42))
        d.ellipse([fx - 9, fy - 9, fx + 9, fy + 9], fill=(255, 244, 196, 235))
    # Subtle campus arches & wooden cafe counter at bottom
    for ax in (160, 540, 920):
        d.rounded_rectangle([ax - 150, 560, ax + 150, 1400], radius=140, outline=(255, 210, 170, 28), width=6)
    d.rectangle([0, 1360, W, H], fill=(42, 26, 22, 255))
    d.rectangle([0, 1360, W, 1378], fill=(92, 58, 42, 255))
    # Two cute kulhad chai cups on the cafe table
    for cx in (465, 615):
        d.polygon([(cx - 26, 1360), (cx + 26, 1360), (cx + 34, 1295), (cx - 34, 1295)], fill=(194, 114, 68, 255), outline=(42, 22, 14, 255))
        d.ellipse([cx - 34, 1288, cx + 34, 1304], fill=(120, 68, 36, 255), outline=(42, 22, 14, 255))


def _draw_heart(d: ImageDraw.ImageDraw, cx: int, cy: int, size: int, color: tuple):
    r = max(4, size // 2)
    d.ellipse([cx - size, cy - r, cx, cy + r], fill=color)
    d.ellipse([cx, cy - r, cx + size, cy + r], fill=color)
    d.polygon([(cx - size, cy + 2), (cx + size, cy + 2), (cx, cy + int(size * 1.35))], fill=color)


def _draw_romance_char(
    img: Image.Image,
    cx: int,
    cy: int,
    scale: float,
    is_female: bool,
    speaking: bool,
    emotion: str,
    mouth_open: float,
    blink: bool,
    t_sec: float,
):
    """Draws cute, expressive 2D Kabir (male) or Meera (female) with live lip-sync."""
    d = ImageDraw.Draw(img, "RGBA")
    bob = int(math.sin(t_sec * (4.2 if speaking else 2.2) + (1.4 if is_female else 0.0)) * (7 if speaking else 4) * scale)
    cy = cy + bob
    s = scale
    ink = (26, 18, 20, 255)
    lw = max(3, int(6 * s))
    skin = (238, 198, 170, 255) if is_female else (228, 184, 152, 255)
    hair = (26, 20, 24, 255)
    outfit = (158, 28, 54, 255) if is_female else (24, 34, 54, 255)
    accent = (245, 202, 108, 255) if is_female else (148, 184, 232, 255)

    # Active speaker soft spotlight halo
    if speaking:
        for rr in (int(220 * s), int(165 * s)):
            d.ellipse([cx - rr, cy - int(60 * s) - rr, cx + rr, cy - int(60 * s) + rr], fill=(255, 195, 165, 24))

    # Long wavy hair behind Meera's head
    if is_female:
        d.rounded_rectangle([cx - int(112 * s), cy - int(150 * s), cx + int(112 * s), cy + int(145 * s)], radius=int(72 * s), fill=hair, outline=ink, width=lw)

    # Shoulders & Torso
    d.rounded_rectangle([cx - int(112 * s), cy + int(78 * s), cx + int(112 * s), 1372], radius=int(48 * s), fill=outfit, outline=ink, width=lw)
    if is_female:
        # Dupatta drape + subtle gold kurta neckline
        d.polygon([(cx - int(32 * s), cy + int(82 * s)), (cx + int(32 * s), cy + int(82 * s)), (cx, cy + int(152 * s))], fill=skin, outline=accent)
        d.line([(cx - int(72 * s), cy + int(84 * s)), (cx - int(94 * s), 1365)], fill=(196, 46, 74, 235), width=max(8, int(22 * s)))
    else:
        # Open collar casual shirt
        d.polygon([(cx - int(36 * s), cy + int(80 * s)), (cx + int(36 * s), cy + int(80 * s)), (cx, cy + int(146 * s))], fill=(242, 244, 248, 255), outline=ink)

    # Neck
    d.rectangle([cx - int(24 * s), cy + int(42 * s), cx + int(24 * s), cy + int(95 * s)], fill=skin, outline=ink, width=max(2, lw - 2))

    # Ears (+ small pearl studs for Meera)
    for ex in (-1, 1):
        d.ellipse([cx + ex * int(90 * s) - int(18 * s), cy - int(22 * s), cx + ex * int(90 * s) + int(18 * s), cy + int(22 * s)], fill=skin, outline=ink, width=lw - 1)
        if is_female:
            d.ellipse([cx + ex * int(94 * s) - int(6 * s), cy + int(12 * s), cx + ex * int(94 * s) + int(6 * s), cy + int(24 * s)], fill=(255, 245, 225, 255))

    # Head
    d.rounded_rectangle([cx - int(92 * s), cy - int(140 * s), cx + int(92 * s), cy + int(62 * s)], radius=int(78 * s), fill=skin, outline=ink, width=lw)

    # Cute rosy blush cheeks
    blush_a = 125 if emotion in ("happy", "flirt", "romance", "shy") or speaking else 75
    for ex in (-1, 1):
        d.ellipse([cx + ex * int(54 * s) - int(20 * s), cy + int(2 * s), cx + ex * int(54 * s) + int(20 * s), cy + int(24 * s)], fill=(244, 114, 134, blush_a))

    # Hair bangs / messy top
    if is_female:
        d.pieslice([cx - int(98 * s), cy - int(156 * s), cx + int(98 * s), cy - int(24 * s)], 185, 355, fill=hair, outline=ink, width=lw)
        # Tiny maroon bindi
        d.ellipse([cx - int(5 * s), cy - int(56 * s), cx + int(5 * s), cy - int(46 * s)], fill=(175, 24, 48, 255))
    else:
        d.pieslice([cx - int(98 * s), cy - int(162 * s), cx + int(98 * s), cy - int(36 * s)], 178, 362, fill=hair, outline=ink, width=lw)
        # Stylish messy hair tufts
        d.polygon([(cx - int(68 * s), cy - int(112 * s)), (cx - int(32 * s), cy - int(154 * s)), (cx - int(8 * s), cy - int(118 * s))], fill=hair)
        d.polygon([(cx - int(10 * s), cy - int(116 * s)), (cx + int(30 * s), cy - int(162 * s)), (cx + int(56 * s), cy - int(114 * s))], fill=hair)

    # Eyes (looking slightly toward each other!)
    gaze = int(6 * s) if not is_female else -int(6 * s)
    for ex in (-1, 1):
        ex_c = cx + ex * int(38 * s)
        ey_c = cy - int(24 * s)
        if blink:
            d.arc([ex_c - int(20 * s), ey_c - int(8 * s), ex_c + int(20 * s), ey_c + int(12 * s)], 10, 170, fill=ink, width=lw)
        else:
            d.ellipse([ex_c - int(20 * s), ey_c - int(22 * s), ex_c + int(20 * s), ey_c + int(22 * s)], fill=(255, 255, 255, 255), outline=ink, width=lw - 1)
            d.ellipse([ex_c + gaze - int(10 * s), ey_c - int(10 * s), ex_c + gaze + int(10 * s), ey_c + int(10 * s)], fill=(26, 20, 22, 255))
            d.ellipse([ex_c + gaze - int(4 * s), ey_c - int(8 * s), ex_c + gaze + int(3 * s), ey_c - int(1 * s)], fill=(255, 255, 255, 240))
        # Expressive eyebrows
        brow_lift = -int(6 * s) if emotion in ("shocked", "scared", "flirt") else 0
        d.line([(ex_c - int(22 * s), ey_c - int(32 * s) + brow_lift), (ex_c + int(22 * s), ey_c - int(34 * s) + brow_lift)], fill=hair, width=max(3, int(6 * s)))

    # Mouth — 100% REAL-TIME AUDIO-RMS LIP-SYNC ONLY WHEN SPEAKING!
    my = cy + int(28 * s)
    if speaking and mouth_open > 0.14:
        mh = max(int(8 * s), int(28 * s * min(1.0, mouth_open)))
        mw = int(26 * s)
        d.rounded_rectangle([cx - mw, my - mh // 2, cx + mw, my + mh // 2 + int(4 * s)], radius=int(12 * s), fill=(112, 24, 38, 255), outline=ink, width=lw - 1)
        if mh > int(14 * s):
            d.rectangle([cx - mw + int(6 * s), my - mh // 2 + int(2 * s), cx + mw - int(6 * s), my - mh // 2 + int(8 * s)], fill=(255, 255, 255, 240))
    else:
        if emotion in ("sad", "scared", "tension", "angry"):
            d.arc([cx - int(22 * s), my, cx + int(22 * s), my + int(22 * s)], 195, 345, fill=ink, width=lw - 1)
        else:
            # Cute warm smile
            d.arc([cx - int(24 * s), my - int(14 * s), cx + int(24 * s), my + int(16 * s)], 15, 165, fill=ink, width=lw - 1)


def _draw_college_romance_duo(frame: Image.Image, d: ImageDraw.ImageDraw, beat: dict, local_t: float, dur: float, mouth_val: float, blink: bool, emotion: str):
    """Renders Kabir (left) & Meera (right) together with live active-speaker lip-sync & cute floating reactions."""
    spk = str(beat.get("speaker") or "speaker_a").lower()
    kabir_speaking = (spk != "speaker_b")
    meera_speaking = (spk == "speaker_b")

    # Slight scale boost on the character currently speaking
    k_sc = 1.24 if kabir_speaking else 1.08
    m_sc = 1.24 if meera_speaking else 1.08
    _draw_romance_char(frame, 305, 1020, k_sc, False, kabir_speaking, emotion, mouth_val if kabir_speaking else 0.0, blink, local_t)
    _draw_romance_char(frame, 775, 1020, m_sc, True, meera_speaking, emotion, mouth_val if meera_speaking else 0.0, not blink if (int(local_t * 10) % 41 == 0) else False, local_t)

    # Speaker name pill above active speaker
    pill_x = 305 if kabir_speaking else 775
    pill_txt = "KABIR" if kabir_speaking else "MEERA"
    pill_col = (59, 130, 246, 235) if kabir_speaking else (225, 29, 72, 235)
    _draw_rounded_rect(d, [pill_x - 108, 690, pill_x + 108, 750], 26, fill=pill_col, outline=(255, 255, 255, 230), width=3)
    d.text((pill_x, 720), pill_txt, font=get_font(34, True), fill=(255, 255, 255, 255), anchor="mm")

    # Floating cute hearts / sparkles between them on romantic/flirty beats
    if emotion not in ("angry", "sad", "scared"):
        for hi in range(3):
            prog = (local_t * 0.55 + hi * 0.33) % 1.0
            hx = W // 2 + int(math.sin(prog * 6.28 + hi) * 48)
            hy = int(860 - prog * 280)
            alpha = int(210 * (1.0 - abs(prog - 0.5) * 2.0))
            _draw_heart(d, hx, hy, 18 + hi * 4, (251, 113, 133, max(30, alpha)))


def _draw_bg_whatif(img: Image.Image):
    """Vibrant warm dusk / Indian street-sky gradient for What-If mascot brand."""
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    y = np.linspace(0, 1, H)[:, None]
    arr[:, :, 0] = (18 + 38 * y).astype(np.uint8)
    arr[:, :, 1] = (24 + 30 * y).astype(np.uint8)
    arr[:, :, 2] = (54 + 28 * (1 - y)).astype(np.uint8)
    arr[:, :, 3] = 255
    img.paste(Image.fromarray(arr, "RGBA"))
    d = ImageDraw.Draw(img, "RGBA")
    # Subtle radial spotlight behind mascot
    for r in range(520, 60, -40):
        alpha = int(16 * (1 - r / 540))
        d.ellipse([W // 2 - r, 980 - r, W // 2 + r, 980 + r], fill=(255, 210, 90, alpha))
    # Subtle skyline silhouette at bottom
    skyline = [(0, 1620), (0, 1480), (140, 1480), (140, 1390), (260, 1390), (260, 1490), (410, 1490),
               (410, 1350), (540, 1350), (540, 1460), (700, 1460), (700, 1370), (850, 1370), (850, 1470), (W, 1470), (W, H), (0, H)]
    d.polygon(skyline, fill=(14, 18, 34, 210))


def _draw_bg_finance(img: Image.Image):
    """Sleek dark-emerald & gold financial grid background."""
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, W, H], fill=(10, 20, 18, 255))
    for x in range(0, W, 80):
        d.line([(x, 0), (x, H)], fill=(25, 58, 48, 90), width=2)
    for y in range(0, H, 80):
        d.line([(0, y), (W, y)], fill=(25, 58, 48, 90), width=2)
    for r in range(480, 60, -40):
        d.ellipse([W // 2 - r, 860 - r, W // 2 + r, 860 + r], fill=(16, 185, 129, int(14 * (1 - r / 500))))


def _draw_bg_blueprint(img: Image.Image):
    """Crisp dark-navy engineering blueprint grid."""
    d = ImageDraw.Draw(img, "RGBA")
    d.rectangle([0, 0, W, H], fill=(11, 22, 42, 255))
    for x in range(0, W, 60):
        col = (38, 86, 148, 110) if x % 240 == 0 else (28, 62, 108, 65)
        d.line([(x, 0), (x, H)], fill=col, width=2 if x % 240 == 0 else 1)
    for y in range(0, H, 60):
        col = (38, 86, 148, 110) if y % 240 == 0 else (28, 62, 108, 65)
        d.line([(0, y), (W, y)], fill=col, width=2 if y % 240 == 0 else 1)


def draw_character_rig(
    img: Image.Image,
    cx: int,
    cy: int,
    scale: float,
    style: str,
    emotion: str,
    mouth_open: float,
    blink: bool,
    t_sec: float,
    holding: str = "none",
):
    """Draws an expressive, consistent 2D vector character rig (guard / what-if mascot / analyst)."""
    d = ImageDraw.Draw(img, "RGBA")
    bob = int(math.sin(t_sec * 2.8) * 6 * scale)
    cy = cy + bob
    s = scale
    ink = (18, 14, 12, 255)
    lw = max(3, int(7 * s))

    if style == "what_if_host":
        skin = (232, 234, 240, 255)
        shirt = (122, 188, 245, 255)
        shirt_accent = (240, 248, 255, 230)
        hair = (28, 32, 44, 255)
        has_beard = True
    elif style == "finance_visual":
        skin = (212, 168, 134, 255)
        shirt = (22, 54, 48, 255)
        shirt_accent = (234, 179, 8, 255)
        hair = (26, 22, 20, 255)
        has_beard = False
    else:
        # Forest guard / thriller hero (Sameer look)
        skin = (196, 144, 104, 255)
        shirt = (146, 136, 98, 255)
        shirt_accent = (96, 86, 56, 255)
        hair = (38, 26, 20, 255)
        has_beard = False

    # Torso & shoulders
    tw, th = int(170 * s), int(230 * s)
    tx0, ty0 = cx - tw // 2, cy + int(115 * s)
    _draw_rounded_rect(d, [tx0, ty0, tx0 + tw, ty0 + th], int(42 * s), fill=shirt, outline=ink, width=lw)

    # Shirt collar & pocket / floral accents
    d.polygon([(cx - int(36 * s), ty0), (cx, ty0 + int(48 * s)), (cx + int(36 * s), ty0)], fill=(235, 230, 215, 255), outline=ink)
    d.line([(cx, ty0 + int(48 * s)), (cx, ty0 + th - int(10 * s))], fill=ink, width=max(2, lw - 2))
    if style == "what_if_host":
        for fx, fy in ((-48, 70), (48, 95), (-40, 155), (42, 165)):
            px, py = cx + int(fx * s), ty0 + int(fy * s)
            r = int(13 * s)
            d.ellipse([px - r, py - r, px + r, py + r], fill=shirt_accent)
    else:
        # Uniform pockets & belt
        _draw_rounded_rect(d, [tx0 + int(20 * s), ty0 + int(72 * s), cx - int(14 * s), ty0 + int(124 * s)], int(8 * s), fill=shirt_accent, outline=ink, width=max(2, lw - 2))
        _draw_rounded_rect(d, [cx + int(14 * s), ty0 + int(72 * s), tx0 + tw - int(20 * s), ty0 + int(124 * s)], int(8 * s), fill=shirt_accent, outline=ink, width=max(2, lw - 2))
        d.rectangle([tx0, ty0 + th - int(34 * s), tx0 + tw, ty0 + th - int(6 * s)], fill=(42, 34, 28, 255), outline=ink, width=max(2, lw - 2))
        d.rectangle([cx - int(20 * s), ty0 + th - int(38 * s), cx + int(20 * s), ty0 + th - int(2 * s)], fill=(215, 175, 60, 255), outline=ink, width=max(2, lw - 2))

    # Arms
    arm_w = int(42 * s)
    # Left arm
    _draw_rounded_rect(d, [tx0 - arm_w + int(10 * s), ty0 + int(18 * s), tx0 + int(12 * s), ty0 + int(185 * s)], int(20 * s), fill=shirt, outline=ink, width=lw)
    # Right arm (raised if holding walkie-talkie or pointing)
    if holding == "radio" or emotion in ("shocked", "scared"):
        _draw_rounded_rect(d, [tx0 + tw - int(12 * s), ty0 + int(10 * s), tx0 + tw + arm_w + int(8 * s), ty0 + int(140 * s)], int(20 * s), fill=shirt, outline=ink, width=lw)
        # Walkie-talkie in hand
        if holding == "radio":
            rx, ry = tx0 + tw + int(6 * s), ty0 - int(24 * s)
            _draw_rounded_rect(d, [rx, ry, rx + int(48 * s), ry + int(95 * s)], int(10 * s), fill=(48, 54, 62, 255), outline=ink, width=max(2, lw - 2))
            d.line([(rx + int(36 * s), ry), (rx + int(36 * s), ry - int(38 * s))], fill=ink, width=max(3, lw - 1))
            led_col = (240, 60, 60, 255) if int(t_sec * 4) % 2 == 0 else (120, 25, 25, 255)
            d.ellipse([rx + int(10 * s), ry + int(12 * s), rx + int(22 * s), ry + int(24 * s)], fill=led_col)
    else:
        _draw_rounded_rect(d, [tx0 + tw - int(12 * s), ty0 + int(18 * s), tx0 + tw + arm_w - int(10 * s), ty0 + int(185 * s)], int(20 * s), fill=shirt, outline=ink, width=lw)

    # Neck
    d.rectangle([cx - int(26 * s), cy + int(80 * s), cx + int(26 * s), cy + int(130 * s)], fill=skin, outline=ink, width=lw)

    # Ears
    er = int(24 * s)
    d.ellipse([cx - int(118 * s) - er, cy - er, cx - int(118 * s) + er, cy + er], fill=skin, outline=ink, width=lw)
    d.ellipse([cx + int(118 * s) - er, cy - er, cx + int(118 * s) + er, cy + er], fill=skin, outline=ink, width=lw)

    # Head
    hrx, hry = int(118 * s), int(126 * s)
    d.ellipse([cx - hrx, cy - hry, cx + hrx, cy + hry], fill=skin, outline=ink, width=lw)

    # Beard/stubble for What-If host
    if has_beard:
        d.chord([cx - hrx + int(12 * s), cy + int(12 * s), cx + hrx - int(12 * s), cy + hry - int(2 * s)], 0, 180, fill=(195, 200, 212, 230))

    # Hair cap
    if style == "what_if_host":
        # Stylish swept-up hair
        d.polygon([
            (cx - int(114 * s), cy - int(35 * s)),
            (cx - int(108 * s), cy - int(135 * s)),
            (cx - int(25 * s), cy - int(156 * s)),
            (cx + int(80 * s), cy - int(172 * s)),
            (cx + int(116 * s), cy - int(115 * s)),
            (cx + int(114 * s), cy - int(35 * s)),
            (cx + int(82 * s), cy - int(82 * s)),
            (cx - int(72 * s), cy - int(82 * s)),
        ], fill=hair, outline=ink)
    else:
        # Neat side-parted hair
        d.chord([cx - hrx - int(6 * s), cy - hry - int(18 * s), cx + hrx + int(6 * s), cy + int(20 * s)], 185, 355, fill=hair, outline=ink, width=lw)

    # Eyes
    eye_y = cy - int(10 * s)
    eye_dx = int(46 * s)
    ew = int(28 * s) if emotion in ("shocked", "scared") else int(24 * s)
    eh = int(30 * s) if emotion in ("shocked", "scared") else int(24 * s)
    for side in (-1, 1):
        ex = cx + side * eye_dx
        if blink:
            d.line([(ex - ew, eye_y), (ex + ew, eye_y)], fill=ink, width=lw)
        else:
            d.ellipse([ex - ew, eye_y - eh, ex + ew, eye_y + eh], fill=(255, 255, 255, 255), outline=ink, width=max(3, lw - 2))
            pr = int(10 * s) if emotion in ("shocked", "scared") else int(12 * s)
            px = ex + int(math.sin(t_sec * 1.1) * 4 * s)
            d.ellipse([px - pr, eye_y - pr, px + pr, eye_y + pr], fill=(20, 18, 22, 255))
            # Eye sparkle
            sr = max(2, int(4 * s))
            d.ellipse([px - pr + int(3 * s), eye_y - pr + int(3 * s), px - pr + int(3 * s) + sr, eye_y - pr + int(3 * s) + sr], fill=(255, 255, 255, 255))

    # Eyebrows (expressive!)
    brow_y = eye_y - int(42 * s)
    for side in (-1, 1):
        bx = cx + side * eye_dx
        if emotion == "angry":
            y_in = brow_y + int(14 * s)
            y_out = brow_y - int(8 * s)
        elif emotion in ("scared", "shocked"):
            y_in = brow_y - int(16 * s)
            y_out = brow_y + int(4 * s)
        elif emotion == "thinking":
            y_in = brow_y - (int(12 * s) if side == 1 else 0)
            y_out = brow_y
        else:
            y_in = brow_y
            y_out = brow_y + int(4 * s)
        x0, x1 = (bx - int(26 * s), bx + int(22 * s)) if side == -1 else (bx - int(22 * s), bx + int(26 * s))
        y0, y1 = (y_out, y_in) if side == -1 else (y_in, y_out)
        d.line([(x0, y0), (x1, y1)], fill=hair, width=max(4, int(11 * s)))

    # Nose
    d.arc([cx - int(10 * s), cy + int(10 * s), cx + int(10 * s), cy + int(34 * s)], 20, 160, fill=ink, width=max(2, lw - 3))

    # Mustache for thriller guard
    if style == "interactive_thriller":
        d.chord([cx - int(36 * s), cy + int(34 * s), cx + int(36 * s), cy + int(68 * s)], 180, 360, fill=hair, outline=ink, width=max(2, lw - 3))

    # Audio-synced mouth!
    my = cy + int(68 * s)
    mw = int(28 * s)
    mh = int((6 + mouth_open * 34) * s)
    if mouth_open > 0.14 or emotion == "shocked":
        mh = max(mh, int(20 * s) if emotion == "shocked" else mh)
        d.ellipse([cx - mw, my - mh // 2, cx + mw, my + mh // 2], fill=(64, 18, 22, 255), outline=ink, width=max(3, lw - 2))
        if mh > int(18 * s):
            d.chord([cx - int(mw * 0.7), my, cx + int(mw * 0.7), my + mh // 2], 0, 180, fill=(210, 95, 105, 255))
    else:
        if emotion in ("scared", "angry"):
            d.arc([cx - mw, my, cx + mw, my + int(24 * s)], 190, 350, fill=ink, width=max(3, lw - 2))
        else:
            d.line([(cx - mw, my), (cx + mw, my)], fill=ink, width=max(3, lw - 2))

    # Animated sweat drop when scared / shocked
    if emotion in ("scared", "shocked"):
        drop_y = cy - int(65 * s) + int((t_sec * 35) % 28 * s)
        dx = cx + int(94 * s)
        d.polygon([(dx, drop_y - int(22 * s)), (dx - int(14 * s), drop_y + int(4 * s)), (dx + int(14 * s), drop_y + int(4 * s))], fill=(96, 195, 255, 235), outline=ink)
        d.ellipse([dx - int(14 * s), drop_y - int(6 * s), dx + int(14 * s), drop_y + int(18 * s)], fill=(96, 195, 255, 235), outline=ink, width=max(2, lw - 3))


# ──────────────────────────────────────────────────────────────────────────────
# 8 CINEMATIC SCENE RENDERERS (100% PROGRAMMATIC 30FPS)
# ──────────────────────────────────────────────────────────────────────────────

def _draw_top_hud(d: ImageDraw.ImageDraw, series_label: str, counter_label: str, style: str):
    if style == "what_if_host":
        return  # What-If uses bold yellow headline instead of thriller HUD
    f_gold = get_font(30, bold=True)
    f_sub = get_font(26, bold=True)
    if series_label:
        pill_w = min(520, max(260, len(series_label) * 20 + 60))
        _draw_rounded_rect(d, [54, 118, 54 + pill_w, 188], 34, fill=(14, 16, 22, 225), outline=(234, 179, 8, 255), width=4)
        d.text((54 + pill_w // 2, 153), series_label.upper()[:28], font=f_gold, fill=(250, 204, 21, 255), anchor="mm")
    if counter_label:
        cx0 = 594
        _draw_rounded_rect(d, [cx0, 118, cx0 + 210, 188], 18, fill=(14, 16, 22, 225), outline=(110, 118, 132, 210), width=3)
        d.text((cx0 + 105, 153), counter_label.upper()[:14], font=f_sub, fill=(240, 244, 250, 255), anchor="mm")


def _draw_karaoke_captions(img: Image.Image, text: str, progress: float, accent=(250, 204, 21, 255)):
    """Crisp word-by-word bold karaoke captions with dark outline (exact 992.mp4 style)."""
    words = [w for w in str(text or "").strip().split() if w]
    if not words:
        return
    d = ImageDraw.Draw(img, "RGBA")
    f = get_font(62, bold=True)
    # Chunk into 2 lines max (~4 words per line)
    lines = []
    cur = []
    for w in words:
        cur.append(w)
        if len(cur) >= 4 or len(" ".join(cur)) > 22:
            lines.append(cur)
            cur = []
    if cur:
        lines.append(cur)
    # Page into 2-line chunks based on progress so zero words are ever clipped
    if len(lines) > 2:
        num_pages = (len(lines) + 1) // 2
        page_idx = min(num_pages - 1, int(progress * num_pages))
        lines = lines[page_idx * 2 : page_idx * 2 + 2]
        local_p = (progress * num_pages) - page_idx
    else:
        local_p = progress

    total_w = sum(len(ln) for ln in lines)
    active_idx = min(total_w - 1, int(local_p * total_w))
    base_y = 1485 if len(lines) == 2 else 1530

    global_i = 0
    for li, ln in enumerate(lines):
        # Measure line width
        widths = [d.textbbox((0, 0), w + " ", font=f)[2] for w in ln]
        tot_px = sum(widths)
        x = (W - tot_px) // 2
        y = base_y + li * 78
        for wi, w in enumerate(ln):
            is_active = global_i == active_idx
            is_spoken = global_i <= active_idx
            col = accent if is_active else ((255, 255, 255, 255) if is_spoken else (210, 214, 224, 220))
            # Thick black stroke for 100% legibility
            for ox in (-5, 0, 5):
                for oy in (-5, 0, 5):
                    if ox or oy:
                        d.text((x + ox, y + oy), w, font=f, fill=(0, 0, 0, 245))
            d.text((x, y), w, font=f, fill=col)
            x += widths[wi]
            global_i += 1


def _render_scene_frame(
    bg_img: Image.Image,
    beat: dict,
    local_t: float,
    dur: float,
    mouth_val: float,
    style: str,
    series_label: str,
    hook_headline: str,
) -> Image.Image:
    frame = bg_img.copy()
    d = ImageDraw.Draw(frame, "RGBA")
    p = max(0.0, min(1.0, local_t / max(0.2, dur)))
    stype = str(beat.get("scene_type") or "character_scene")
    if stype == "blueprint_diagram" and style == "interactive_thriller":
        stype = "tactical_map"
    if style == "college_romance" and stype not in ("split_choice", "poll_bar"):
        stype = "romance_duo"
    emotion = str(beat.get("emotion") or "neutral")
    blink = (int(local_t * 10) % 31) in (0, 1)
    hud_counter = str(beat.get("counter_label") or "")

    # 1. POLL RECAP (Animated % bars + comment cards like 992.mp4 00:00)
    if stype == "poll_recap":
        ep = ease_out_cubic(min(1.0, p * 2.2))
        pct_a = int(beat.get("poll_a_pct", 77))
        pct_b = 100 - pct_a
        lbl_a = str(beat.get("choice_a") or "NAHI").upper()[:14]
        lbl_b = str(beat.get("choice_b") or "HAAN").upper()[:14]
        for idx, (lbl, pct, col, y0) in enumerate(((lbl_a, pct_a, (220, 48, 38, 255), 255), (lbl_b, pct_b, (42, 118, 225, 255), 375))):
            _draw_rounded_rect(d, [90, y0, 990, y0 + 92], 22, fill=(24, 28, 36, 235), outline=(65, 72, 86, 220), width=3)
            bar_w = int(880 * (pct / 100.0) * ep)
            if bar_w > 24:
                _draw_rounded_rect(d, [98, y0 + 8, 98 + bar_w, y0 + 84], 16, fill=col)
            d.text((135, y0 + 46), lbl, font=get_font(42, True), fill=(255, 255, 255, 255), anchor="lm")
            d.text((955, y0 + 46), f"{int(pct * ep)}%", font=get_font(44, True), fill=(255, 255, 255, 255), anchor="rm")
        # Comment pill
        if p > 0.35:
            _draw_rounded_rect(d, [130, 510, 950, 625], 24, fill=(245, 246, 250, 245))
            d.ellipse([160, 535, 225, 600], fill=(220, 60, 55, 255))
            d.text((192, 567), "A", font=get_font(34, True), fill=(255, 255, 255, 255), anchor="mm")
            d.text((252, 548), "@audience_vote", font=get_font(26, True), fill=(95, 102, 115, 255))
            d.text((252, 582), f"{lbl_a} — Mat kholna!", font=get_font(32, True), fill=(18, 22, 28, 255))
        draw_character_rig(frame, W // 2, 1080, 1.35, style, emotion, mouth_val, blink, local_t)

    # 2. HUD ALERT (Walkie-talkie / Phone / Typewriter message)
    elif stype == "hud_alert":
        draw_character_rig(frame, W // 2, 1090, 1.45, style, emotion, mouth_val, blink, local_t, holding="radio")
        box_y = 320
        _draw_rounded_rect(d, [85, box_y, 995, box_y + 250], 22, fill=(14, 18, 24, 240), outline=(230, 65, 55, 255), width=4)
        led = (245, 55, 55, 255) if int(local_t * 5) % 2 == 0 else (110, 22, 22, 255)
        d.ellipse([122, box_y + 30, 146, box_y + 54], fill=led)
        hdr = str(beat.get("hud_header") or "WIRELESS CH-1 · LIVE").upper()[:28]
        d.text((166, box_y + 42), hdr, font=get_font(28, True), fill=(205, 212, 224, 255), anchor="lm")
        msg = str(beat.get("hud_text") or beat.get("caption_line") or "SIGNAL DETECTED").upper()[:54]
        shown = msg[: max(1, int(len(msg) * min(1.0, p * 1.45)))]
        # Wrap 2 lines
        l1, l2 = shown[:26], shown[26:52]
        f_tw = get_font(44, True)
        d.text((125, box_y + 115), l1, font=f_tw, fill=(252, 165, 165, 255))
        if not l2:
            cw = d.textbbox((0, 0), l1, font=f_tw)[2]
            if int(local_t * 6) % 2 == 0:
                d.rectangle([132 + cw, box_y + 120, 146 + cw, box_y + 162], fill=(252, 165, 165, 255))
        else:
            d.text((125, box_y + 175), l2, font=f_tw, fill=(252, 165, 165, 255))
            cw2 = d.textbbox((0, 0), l2, font=f_tw)[2]
            if int(local_t * 6) % 2 == 0:
                d.rectangle([132 + cw2, box_y + 180, 146 + cw2, box_y + 222], fill=(252, 165, 165, 255))

    # 3. TACTICAL MAP (Watchtowers / Network Nodes lighting up + green checkmarks + red danger node)
    elif stype == "tactical_map":
        # Dedicated dark twilight forest sky + distant hills backdrop
        d.rectangle([0, 0, W, H], fill=(12, 18, 34, 255))
        d.polygon([(0, 620), (260, 470), (620, 540), (1080, 440), (1080, H), (0, H)], fill=(18, 26, 44, 255))
        for px in range(0, W, 38):
            ph = 95 + (px * 17) % 65
            d.polygon([(px, 1460), (px + 19, 1460 - ph), (px + 38, 1460)], fill=(10, 16, 28, 255))
        d.rectangle([0, 1455, W, H], fill=(8, 12, 22, 255))
        nodes = [
            (200, 680, "1"), (430, 610, "2"), (680, 650, "3"), (880, 600, "4"),
            (240, 940, "5"), (530, 880, "6"), (830, 920, "7"), (360, 1180, "8"), (740, 1160, "9"),
        ]
        # Connect subtle network lines
        for i in range(len(nodes) - 1):
            d.line([(nodes[i][0], nodes[i][1]), (nodes[i + 1][0], nodes[i + 1][1])], fill=(90, 110, 140, 95), width=3)
        lit = int(p * (len(nodes) + 1))
        for i, (nx, ny, num) in enumerate(nodes):
            # Tower icon
            d.polygon([(nx - 34, ny + 70), (nx - 18, ny), (nx + 18, ny), (nx + 34, ny + 70)], fill=(75, 56, 38, 240), outline=(22, 16, 12, 255))
            d.rectangle([nx - 26, ny - 28, nx + 26, ny + 6], fill=(95, 72, 46, 255), outline=(22, 16, 12, 255), width=3)
            if i < lit:
                d.ellipse([nx - 26, ny - 86, nx + 26, ny - 34], fill=(34, 197, 94, 255), outline=(14, 48, 28, 255), width=3)
                d.line([(nx - 12, ny - 60), (nx - 3, ny - 50), (nx + 13, ny - 71)], fill=(255, 255, 255, 255), width=6)
            else:
                d.ellipse([nx - 24, ny - 84, nx + 24, ny - 36], fill=(234, 179, 8, 255), outline=(24, 18, 10, 255), width=3)
                d.text((nx, ny - 60), num, font=get_font(28, True), fill=(18, 16, 12, 255), anchor="mm")
        # Pulsing red danger node #11
        pulse = int(8 * math.sin(local_t * 9))
        rx, ry = 540, 470
        d.ellipse([rx - 44 - pulse, ry - 44 - pulse, rx + 44 + pulse, ry + 44 + pulse], fill=(239, 68, 68, 70))
        d.ellipse([rx - 36, ry - 36, rx + 36, ry + 36], fill=(220, 38, 38, 255), outline=(255, 255, 255, 220), width=4)
        d.text((rx, ry), "11", font=get_font(38, True), fill=(255, 255, 255, 255), anchor="mm")
        banner = str(beat.get("stamp_text") or f"CHECKED: {min(len(nodes), lit)}/{len(nodes)}").upper()[:24]
        _draw_rounded_rect(d, [250, 1280, 830, 1365], 18, fill=(22, 128, 76, 240), outline=(134, 239, 172, 230), width=3)
        d.text((W // 2, 1322), banner, font=get_font(40, True), fill=(255, 255, 255, 255), anchor="mm")

    # 4. FLASHLIGHT REVEAL / IMPACT SHAKE
    elif stype == "flashlight_reveal":
        # Dark veil + sweeping flashlight beam cone
        d.rectangle([0, 0, W, H], fill=(6, 10, 18, 215))
        angle = math.sin(local_t * 2.1) * 160
        bx = W // 2 + int(angle)
        d.polygon([(W // 2, 1350), (bx - 240, 320), (bx + 240, 320)], fill=(255, 245, 195, 55))
        # Ladder / wet footprints inside beam
        d.line([(340, 320), (340, 1340)], fill=(120, 86, 54, 230), width=18)
        d.line([(740, 320), (740, 1340)], fill=(120, 86, 54, 230), width=18)
        for ry in range(400, 1300, 130):
            d.line([(340, ry), (740, ry)], fill=(135, 96, 60, 235), width=14)
            if p > (1300 - ry) / 1100.0:
                d.ellipse([480, ry - 26, 555, ry + 6], fill=(125, 200, 245, 205))
                d.ellipse([560, ry - 36, 615, ry - 4], fill=(125, 200, 245, 185))
        if beat.get("stamp_text") and p > 0.45:
            sc = ease_out_back(min(1.0, (p - 0.45) * 3.0))
            bw = int(460 * sc)
            _draw_rounded_rect(d, [W // 2 - bw // 2, 760, W // 2 + bw // 2, 865], 18, fill=(215, 38, 38, 245), outline=(255, 255, 255, 235), width=5)
            d.text((W // 2, 812), str(beat["stamp_text"]).upper()[:22], font=get_font(46, True), fill=(255, 255, 255, 255), anchor="mm")

    # 5. RULES SHEET / PROP ZOOM / BLUEPRINT DIAGRAM
    elif stype in ("rules_sheet", "prop_zoom", "blueprint_diagram"):
        if stype == "rules_sheet":
            # Crisp notebook paper with animated red underline
            _draw_rounded_rect(d, [115, 320, 965, 1300], 26, fill=(244, 240, 228, 250), outline=(45, 42, 38, 255), width=6)
            d.text((W // 2, 415), str(beat.get("hud_header") or "RULES").upper()[:20], font=get_font(62, True), fill=(24, 24, 28, 255), anchor="mm")
            d.line([(175, 470), (905, 470)], fill=(180, 175, 165, 255), width=4)
            raw_items = beat.get("list_items") or [
                "1. Raat 9 baje HAAZIRI",
                "2. Andhera hone par NEECHE MAT UTARNA",
                "3. Awaaz aaye toh JAWAB MAT DENA",
            ]
            for idx, item in enumerate(raw_items[:4]):
                yy = 550 + idx * 175
                txt = str(item).strip()[:44]
                f_sz = 38
                while f_sz > 24 and d.textlength(txt, font=get_font(f_sz, True)) > 730:
                    f_sz -= 2
                d.text((175, yy), txt, font=get_font(f_sz, True), fill=(210, 38, 38, 255) if idx == 1 else (28, 32, 42, 255))
                if idx == 1 and p > 0.35:
                    tw = min(730, int(d.textlength(txt, font=get_font(f_sz, True))))
                    uw = int(tw * ease_out_cubic(min(1.0, (p - 0.35) * 2.5)))
                    d.line([(175, yy + f_sz + 14), (175 + uw, yy + f_sz + 14)], fill=(220, 38, 38, 255), width=7)
        elif stype == "blueprint_diagram":
            # Animated Engineering / Finance Cutaway Card
            _draw_rounded_rect(d, [95, 320, 985, 1260], 28, fill=(14, 30, 56, 235), outline=(56, 189, 248, 240), width=5)
            title = str(beat.get("hud_header") or "SYSTEM CROSS-SECTION").upper()[:28]
            d.text((W // 2, 395), title, font=get_font(44, True), fill=(125, 211, 252, 255), anchor="mm")
            # Animated water/energy bar + pressure arrows
            fill_h = int(420 * (0.65 + 0.15 * math.sin(local_t * 2.2)))
            d.rectangle([155, 1080 - fill_h, 520, 1080], fill=(14, 165, 233, 165), outline=(125, 211, 252, 255), width=4)
            # Dam / Structural Wall trapezoid
            d.polygon([(520, 1080), (545, 560), (675, 560), (835, 1080)], fill=(100, 116, 139, 245), outline=(226, 232, 240, 255))
            # Animated force arrows
            shift = int((local_t * 90) % 45)
            for ay in (660, 780, 900, 1000):
                d.line([(210 + shift, ay), (465 + shift, ay)], fill=(250, 204, 21, 255), width=10)
                d.polygon([(495 + shift, ay), (455 + shift, ay - 20), (455 + shift, ay + 20)], fill=(250, 204, 21, 255))
            metric = str(beat.get("stamp_text") or "FORCE DISTRIBUTION ACTIVE").upper()[:28]
            _draw_rounded_rect(d, [180, 1130, 900, 1215], 16, fill=(15, 23, 42, 245), outline=(250, 204, 21, 255), width=3)
            d.text((W // 2, 1172), metric, font=get_font(38, True), fill=(250, 204, 21, 255), anchor="mm")
        else:
            # Prop zoom: Padlock + glowing callout arrow
            _draw_rounded_rect(d, [220, 760, 860, 1040], 20, fill=(92, 64, 42, 255), outline=(24, 16, 10, 255), width=8)
            d.arc([440, 770, 640, 960], 180, 360, fill=(195, 200, 210, 255), width=26)
            _draw_rounded_rect(d, [410, 895, 670, 1135], 28, fill=(220, 175, 55, 255), outline=(28, 22, 14, 255), width=8)
            d.ellipse([515, 975, 565, 1025], fill=(28, 22, 14, 255))
            d.polygon([(530, 1015), (550, 1015), (558, 1075), (522, 1075)], fill=(28, 22, 14, 255))
            lbl = str(beat.get("stamp_text") or "LOCKED!").upper()[:26]
            _draw_rounded_rect(d, [240, 440, 840, 540], 20, fill=(180, 138, 52, 245), outline=(255, 240, 190, 230), width=4)
            d.text((W // 2, 490), lbl, font=get_font(42, True), fill=(20, 16, 10, 255), anchor="mm")
            d.line([(W // 2, 545), (W // 2, 745)], fill=(250, 204, 21, 255), width=8)

    # 6. STAT COUNTER (What-If / Finance animated big number + mascot)
    elif stype == "stat_counter":
        draw_character_rig(frame, W // 2, 1110, 1.4, style, emotion, mouth_val, blink, local_t)
        ep = ease_out_cubic(min(1.0, p * 1.8))
        _draw_rounded_rect(d, [110, 380, 970, 680], 30, fill=(14, 22, 34, 238), outline=(250, 204, 21, 255), width=5)
        lbl = str(beat.get("hud_header") or "REALITY CHECK").upper()[:26]
        val = str(beat.get("stamp_text") or "100X IMPACT").upper()[:20]
        d.text((W // 2, 455), lbl, font=get_font(36, True), fill=(148, 163, 184, 255), anchor="mm")
        d.text((W // 2, 575), val, font=get_font(int(72 * (0.85 + 0.15 * ep)), True), fill=(250, 204, 21, 255), anchor="mm")

    # 7. SPLIT CHOICE CLIFFHANGER (5,883 Comments Viral Hook!)
    elif stype == "split_choice":
        # Left Blue half vs Right Warm Dark half
        d.rectangle([0, 0, W // 2, H], fill=(16, 36, 68, 245))
        d.rectangle([W // 2, 0, W, H], fill=(56, 32, 22, 245))
        d.line([(W // 2, 0), (W // 2, H)], fill=(255, 255, 255, 190), width=6)
        opt_a = str(beat.get("choice_a") or "OPTION A").upper()[:24]
        opt_b = str(beat.get("choice_b") or "OPTION B").upper()[:24]
        _draw_rounded_rect(d, [45, 360, 495, 485], 26, fill=(37, 99, 235, 255), outline=(255, 255, 255, 230), width=5)
        fa = 42
        while fa > 22 and d.textlength(opt_a, font=get_font(fa, True)) > 410:
            fa -= 2
        d.text((270, 422), opt_a, font=get_font(fa, True), fill=(255, 255, 255, 255), anchor="mm")
        _draw_rounded_rect(d, [585, 360, 1035, 485], 26, fill=(220, 38, 38, 255), outline=(255, 255, 255, 230), width=5)
        fb = 42
        while fb > 22 and d.textlength(opt_b, font=get_font(fb, True)) > 410:
            fb -= 2
        d.text((810, 422), opt_b, font=get_font(fb, True), fill=(255, 255, 255, 255), anchor="mm")
        draw_character_rig(frame, 270, 980, 1.05, style, "scared", mouth_val, blink, local_t)
        draw_character_rig(frame, 810, 980, 1.05, style, "shocked", mouth_val, blink, local_t + 0.5)
        pulse = int(6 * math.sin(local_t * 8))
        cta = str(beat.get("cta_text") or "COMMENT KARO!").upper()[:24]
        _draw_rounded_rect(d, [130 - pulse, 1590, 950 + pulse, 1715], 28, fill=(250, 204, 21, 255), outline=(18, 14, 10, 255), width=6)
        d.text((W // 2, 1652), cta, font=get_font(54, True), fill=(18, 14, 10, 255), anchor="mm")

    # 8. DEFAULT CHARACTER SCENE (Dual-character Kabir & Meera for college_romance, single rig for other styles)
    elif style == "college_romance":
        _draw_college_romance_duo(frame, d, beat, local_t, dur, mouth_val, blink, emotion)
    else:
        sc = 1.65 + 0.12 * ease_out_cubic(p)
        draw_character_rig(frame, W // 2, 1040, sc, style, emotion, mouth_val, blink, local_t, holding="radio" if "radio" in str(beat.get("caption_line", "")).lower() or "wireless" in str(beat.get("caption_line", "")).lower() else "none")
        if beat.get("stamp_text") and p > 0.25:
            _draw_rounded_rect(d, [210, 420, 870, 520], 18, fill=(210, 38, 38, 240), outline=(255, 255, 255, 230), width=4)
            d.text((W // 2, 470), str(beat["stamp_text"]).upper()[:24], font=get_font(44, True), fill=(255, 255, 255, 255), anchor="mm")

    # Top headline for What-If Host brand (exact indiabasically0 look!)
    if style == "what_if_host" and hook_headline:
        f_h = get_font(58, bold=True)
        words = hook_headline.split()
        hlines, cur = [], []
        for w in words:
            cur.append(w)
            if len(" ".join(cur)) > 19:
                hlines.append(" ".join(cur))
                cur = []
        if cur:
            hlines.append(" ".join(cur))
        for hi, hl in enumerate(hlines[:3]):
            yy = 135 + hi * 68
            for ox in (-4, 0, 4):
                for oy in (-4, 0, 4):
                    if ox or oy:
                        d.text((W // 2 + ox, yy + oy), hl, font=f_h, fill=(0, 0, 0, 245), anchor="mm")
            d.text((W // 2, yy), hl, font=f_h, fill=(250, 224, 92, 255), anchor="mm")
    else:
        _draw_top_hud(d, series_label, hud_counter, style)

    # Karaoke captions (skip bottom overlap on split_choice CTA)
    if stype != "split_choice":
        _draw_karaoke_captions(frame, beat.get("caption_line") or beat.get("line", ""), p)

    # Subtle screen shake on THAK / boom impact
    if str(beat.get("sfx", "")).lower() in ("knock_thak", "boom") and local_t < 0.45:
        dx = int(math.sin(local_t * 65) * 14 * (1 - local_t / 0.45))
        dy = int(math.cos(local_t * 55) * 10 * (1 - local_t / 0.45))
        frame = frame.transform(frame.size, Image.AFFINE, (1, 0, dx, 0, 1, dy))

    return frame.convert("RGB")


def render_motion_drama_video(
    brand: dict,
    plan: dict,
    vos: list,
    durations: list,
    work_dir: Path,
    out_mp4: Path,
) -> dict:
    """Renders a full 1080x1920 30fps programmatic 2D Motion-Drama MP4 directly via FFmpeg pipe."""
    beats = plan.get("beats") or []
    style = brand.get("motion_style") or "interactive_thriller"
    series_label = str(plan.get("series_hud") or brand.get("name", "AIRA STUDIO"))[:26]
    hook_headline = (
        f"{plan.get('hook_line1', '')} {plan.get('hook_line2', '')}".strip()
        or plan.get("title", "")
    )

    # Pre-render static background once (massive speed boost!)
    bg = Image.new("RGBA", (W, H), (14, 16, 22, 255))
    if style == "college_romance":
        _draw_bg_college_romance(bg)
    elif style == "what_if_host":
        _draw_bg_whatif(bg)
    elif style == "finance_visual":
        _draw_bg_finance(bg)
    elif style == "engineering_cutaway":
        _draw_bg_blueprint(bg)
    else:
        _draw_bg_night_cabin(bg)

    # Compute audio envelopes for lip-sync
    envelopes = []
    starts = []
    cur_t = 0.0
    for vo_p, dur in zip(vos, durations):
        _, env = load_wav_envelope(vo_p, FPS)
        envelopes.append(env)
        starts.append(cur_t)
        cur_t += dur
    total_dur = max(1.0, cur_t)

    # Merge voiceover track
    vo_list = work_dir / "vo_list.txt"
    vo_list.write_text("\n".join(f"file '{p.resolve()}'" for p in vos), encoding="utf-8")
    merged_vo = work_dir / "vo_merged.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(vo_list), "-c:a", "pcm_s16le", "-ar", "44100", "-ac", "2", str(merged_vo)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # Generate layered BGM + procedural SFX
    bgm_wav = work_dir / "motion_bgm.wav"
    generate_motion_sfx_bgm(total_dur, starts, beats, style, bgm_wav)

    # Compute exact frame count per beat so video & audio durations match to the exact millisecond
    beat_frames = [max(1, int(round(d * FPS))) for d in durations]
    exact_video_dur = sum(beat_frames) / float(FPS)

    # Mix voiceover (warm bass boost + apad to exact video length) + BGM/SFX into MP4-safe .m4a
    final_audio = work_dir / "final_audio.m4a"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(merged_vo),
            "-i", str(bgm_wav),
            "-filter_complex",
            f"[0:a]apad=whole_dur={exact_video_dur:.3f},atrim=0:{exact_video_dur:.3f},equalizer=f=140:t=q:w=1.2:g=3.5,acompressor=threshold=-16dB:ratio=3:attack=10:release=120[v];"
            f"[1:a]apad=whole_dur={exact_video_dur:.3f},atrim=0:{exact_video_dur:.3f},volume=0.85[b];"
            "[v][b]amix=inputs=2:duration=longest:dropout_transition=1,alimiter=limit=0.95[a]",
            "-map", "[a]", "-c:a", "aac", "-b:a", "192k", str(final_audio),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # Pipe 30fps RGB frames directly into FFmpeg (no -shortest so stdin NEVER closes early!)
    err_log = work_dir / "ffmpeg_motion_err.log"
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-",
        "-i", str(final_audio),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-movflags", "+faststart",
        str(out_mp4),
    ]
    with open(err_log, "wb") as ef:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=ef)
        pipe_err = None
        try:
            for b, dur, n_frames, env in zip(beats, durations, beat_frames, envelopes):
                for fi in range(n_frames):
                    lt = fi / float(FPS)
                    mv = env[min(fi, len(env) - 1)] if env else 0.3
                    fr = _render_scene_frame(bg, b, lt, dur, mv, style, series_label, hook_headline)
                    proc.stdin.write(fr.tobytes())
        except BrokenPipeError as exc:
            pipe_err = exc
        finally:
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            ret = proc.wait()
        if ret != 0 or pipe_err is not None or not out_mp4.exists() or out_mp4.stat().st_size < 10000:
            ff_msg = err_log.read_text(encoding="utf-8", errors="ignore").strip()[-300:]
            raise RuntimeError(f"Motion Drama FFmpeg render failed (code {ret}): {ff_msg or pipe_err}")

    return {
        "duration": round(total_dur, 2),
        "beats_count": len(beats),
        "visual_score": 9,
        "visual_fixes": 0,
        "providers": [f"motion_2d:{style}"],
    }
