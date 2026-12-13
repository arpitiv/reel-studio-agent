#!/usr/bin/env python3
"""
AIRA Studio OS v5.0 — Illustrated 2D Studio Compositor & Audio Engine
---------------------------------------------------------------------
Zero hardcoded recycled scenes. Every beat renders:
  1. A unique, script-matched FLUX/SDXL/Pollinations 2D illustrated background
     with smooth Ken Burns zoom/pan camera motion and brand color grading.
  2. High-craft transparent 2D character sprites (assets/characters/*.png)
     with dynamic shot framing (closeup_a, closeup_b, two_shot, host_react,
     full_visual, cta) and audio-reactive speaking energy.
  3. Real multi-layered studio BGM loops (assets/bgm/*.mp3) with smooth
     voice-driven sidechain ducking + real studio SFX hits (assets/sfx/*.wav).
  4. High-retention word-by-word karaoke captions + brand-isolated HUD & CTA.
"""

import math
import os
import subprocess
import wave
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

W, H = 1080, 1920
FPS = 30
SR = 44100

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
CHAR_DIR = ASSETS_DIR / "characters"
BGM_DIR = ASSETS_DIR / "bgm"
SFX_DIR = ASSETS_DIR / "sfx"

# ---------------------------------------------------------------------------
# Brand-Isolated Visual & Audio Profiles (Zero Cross-Brand Contamination)
# ---------------------------------------------------------------------------
BRAND_PROFILES = {
    "college_romance": {
        "sprites": ("kabir.png", "meera.png"),
        "bgm": "bgm_romance.mp3",
        "accent": (255, 118, 152, 255),
        "accent_alt": (255, 206, 128, 255),
        "bg_top": (42, 20, 48),
        "bg_bot": (18, 12, 28),
        "pill_bg": (28, 14, 34, 215),
        "default_sfx": "chime",
        "hud_prefix": "KAHAANI & BOOKS",
        "cta_prompt": "Kabir ya Meera? Comment karo!",
        "mode": "duo",
    },
    "what_if_host": {
        "sprites": ("whatif_host.png",),
        "bgm": "bgm_whatif.mp3",
        "accent": (250, 204, 21, 255),
        "accent_alt": (56, 189, 248, 255),
        "bg_top": (24, 30, 58),
        "bg_bot": (12, 16, 32),
        "pill_bg": (18, 22, 40, 220),
        "default_sfx": "pop",
        "hud_prefix": "KYA HOTA AGAR",
        "cta_prompt": "Aap kya karte? Comment mein batao!",
        "mode": "single",
    },
    "interactive_thriller": {
        "sprites": ("thriller_ranger.png",),
        "bgm": "bgm_thriller.mp3",
        "accent": (248, 113, 113, 255),
        "accent_alt": (250, 204, 21, 255),
        "bg_top": (14, 20, 32),
        "bg_bot": (6, 9, 16),
        "pill_bg": (12, 16, 26, 225),
        "default_sfx": "boom",
        "hud_prefix": "AAGE KYA HOGA",
        "cta_prompt": "A ya B? Abhi comment mein vote karo!",
        "mode": "single",
    },
    "finance_visual": {
        "sprites": ("finance_host.png",),
        "bgm": "bgm_finance.mp3",
        "accent": (52, 211, 153, 255),
        "accent_alt": (250, 204, 21, 255),
        "bg_top": (10, 34, 28),
        "bg_bot": (6, 16, 14),
        "pill_bg": (8, 24, 20, 225),
        "default_sfx": "ding",
        "hud_prefix": "PAISA & DIMAG",
        "cta_prompt": "Save karo aur smart money ke liye follow karo!",
        "mode": "single",
    },
    "cinema_decode": {
        "sprites": ("cinema_host.png",),
        "bgm": "bgm_cinema.mp3",
        "accent": (192, 132, 252, 255),
        "accent_alt": (251, 146, 60, 255),
        "bg_top": (28, 16, 46),
        "bg_bot": (10, 8, 20),
        "pill_bg": (20, 12, 34, 225),
        "default_sfx": "reveal",
        "hud_prefix": "CINEDECODE 2D",
        "cta_prompt": "Agli kaunsi movie decode karein? Comment karo!",
        "mode": "single",
    },
    "engineering_cutaway": {
        "sprites": ("engineer_host.png",),
        "bgm": "bgm_engineering.mp3",
        "accent": (56, 189, 248, 255),
        "accent_alt": (163, 230, 53, 255),
        "bg_top": (12, 28, 48),
        "bg_bot": (6, 14, 26),
        "pill_bg": (10, 22, 38, 225),
        "default_sfx": "whoosh",
        "hud_prefix": "HOW THE WORLD WORKS",
        "cta_prompt": "What machine should we decode next? Comment!",
        "mode": "single",
    },
}

_FONT_CACHE = {}
_SPRITE_CACHE = {}


def _find_font(bold: bool = True, devanagari: bool = False) -> str:
    if devanagari:
        cands = [
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansDevanagari-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        ]
    elif bold:
        cands = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        ]
    else:
        cands = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    for p in cands:
        if os.path.exists(p):
            return p
    return ""


def get_font(size: int, bold: bool = True, devanagari: bool = False) -> ImageFont.FreeTypeFont:
    key = (size, bold, devanagari)
    if key not in _FONT_CACHE:
        path = _find_font(bold=bold, devanagari=devanagari)
        _FONT_CACHE[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default()
    return _FONT_CACHE[key]


def ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


def _load_sprite(filename: str) -> Image.Image:
    if filename not in _SPRITE_CACHE:
        p = CHAR_DIR / filename
        if p.exists():
            _SPRITE_CACHE[filename] = Image.open(p).convert("RGBA")
        else:
            _SPRITE_CACHE[filename] = None
    return _SPRITE_CACHE[filename]


def load_wav_envelope(wav_path: Path, fps: int = FPS) -> tuple:
    """Returns (rms_per_frame_0_to_1, duration_sec)."""
    try:
        with wave.open(str(wav_path), "rb") as wf:
            sr = wf.getframerate()
            n_ch = wf.getnchannels()
            n_frames = wf.getnframes()
            raw = wf.readframes(n_frames)
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        if n_ch > 1:
            samples = samples.reshape(-1, n_ch).mean(axis=1)
        dur = len(samples) / float(sr)
        total_f = max(1, int(round(dur * fps)))
        hop = max(1, int(sr / fps))
        env = np.zeros(total_f, dtype=np.float32)
        for i in range(total_f):
            seg = samples[i * hop : (i + 1) * hop]
            if len(seg):
                env[i] = float(np.sqrt(np.mean(seg * seg)))
        peak = float(np.percentile(env, 95)) + 1e-5
        env = np.clip(env / peak, 0.0, 1.0)
        # Smooth envelope slightly for natural character motion
        if len(env) >= 3:
            env = np.convolve(env, [0.25, 0.5, 0.25], mode="same")
        return env, dur
    except Exception:
        return np.zeros(90, dtype=np.float32), 3.0


def _decode_audio_mono(path: Path, sr: int = SR) -> np.ndarray:
    """Decodes any mp3/wav to float32 mono array at SR via ffmpeg."""
    if not path or not path.exists():
        return np.zeros(0, dtype=np.float32)
    try:
        proc = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
            capture_output=True, check=True,
        )
        return np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    except Exception:
        return np.zeros(0, dtype=np.float32)


def build_studio_bgm_sfx_bed(
    total_dur: float,
    starts: list,
    beats: list,
    style: str,
    voice_wav_path: Path,
    out_wav: Path,
):
    """
    Mixes real brand-isolated studio BGM loop (with smooth sidechain voice ducking)
    and real studio SFX hits at beat transitions.
    """
    prof = BRAND_PROFILES.get(style, BRAND_PROFILES["what_if_host"])
    n = max(1, int(round(total_dur * SR)))

    # 1. Load & tile real BGM track
    bgm_src = _decode_audio_mono(BGM_DIR / prof["bgm"], SR)
    if len(bgm_src) > SR:
        reps = int(math.ceil(n / len(bgm_src)))
        bed = np.tile(bgm_src, reps)[:n].copy()
    else:
        bed = np.zeros(n, dtype=np.float32)

    # 2. Smooth sidechain voice ducking based on actual narration WAV
    voice_arr = _decode_audio_mono(voice_wav_path, SR)
    if len(voice_arr) > 0:
        v_pad = np.zeros(n, dtype=np.float32)
        m = min(n, len(voice_arr))
        v_pad[:m] = np.abs(voice_arr[:m])
        # Compute 120ms smoothed speech presence envelope
        win = int(0.12 * SR)
        kernel = np.ones(win, dtype=np.float32) / win
        v_env = np.convolve(v_pad, kernel, mode="same")
        speech_active = np.clip((v_env - 0.015) / 0.055, 0.0, 1.0)
        # Duck BGM cleanly to 0.14 during speech, swell gently to 0.30 in gaps
        duck_gain = 0.30 - 0.16 * speech_active
        bed *= duck_gain
    else:
        bed *= 0.18

    # 3. Mix real SFX hits at beat transitions
    sfx_cache = {}
    def get_sfx(name: str) -> np.ndarray:
        key = str(name or "").strip().lower()
        if key not in ("whoosh", "pop", "boom", "heartbeat", "ding", "reveal", "riser", "chime"):
            key = prof["default_sfx"]
        if key not in sfx_cache:
            sfx_cache[key] = _decode_audio_mono(SFX_DIR / f"{key}.wav", SR)
        return sfx_cache[key]

    def add_sfx(start_sec: float, sig: np.ndarray, gain: float = 0.42):
        if len(sig) == 0:
            return
        i0 = int(max(0.0, start_sec) * SR)
        if i0 >= n:
            return
        i1 = min(n, i0 + len(sig))
        bed[i0:i1] += sig[: i1 - i0] * gain

    for idx, (st, bt) in enumerate(zip(starts, beats)):
        sfx_name = str(bt.get("sfx") or "").strip().lower()
        if idx == 0:
            # Pattern-interrupt opening hit
            open_sfx = "boom" if style in ("interactive_thriller", "cinema_decode") else ("chime" if style == "college_romance" else "pop")
            add_sfx(0.02, get_sfx(open_sfx), 0.48)
        else:
            if not sfx_name:
                sfx_name = "whoosh" if idx % 2 == 1 else prof["default_sfx"]
            add_sfx(st, get_sfx(sfx_name), 0.36)

    # Smooth fade-in (0.2s) and fade-out (0.8s)
    fi = min(n, int(0.2 * SR))
    fo = min(n, int(0.8 * SR))
    if fi > 0:
        bed[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo > 0:
        bed[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)

    bed = np.clip(bed, -0.95, 0.95)
    pcm = (bed * 32767.0).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Background Preparation (FLUX Illustrated Worlds + Smooth Ken Burns)
# ---------------------------------------------------------------------------
def _make_atmospheric_fallback(style: str, seed_idx: int = 0) -> Image.Image:
    """Clean, brand-isolated atmospheric gradient backdrop (NEVER watchtower/padlock)."""
    prof = BRAND_PROFILES.get(style, BRAND_PROFILES["what_if_host"])
    top = np.array(prof["bg_top"], dtype=np.float32)
    bot = np.array(prof["bg_bot"], dtype=np.float32)
    ys = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    grad = top * (1.0 - ys) + bot * ys
    arr = np.broadcast_to(grad[:, None, :], (H, W, 3)).astype(np.uint8).copy()
    im = Image.fromarray(arr, mode="RGB").convert("RGBA")
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    ac = prof["accent"]
    # Soft ambient bokeh circles in brand palette
    for k in range(6):
        cx = int((180 + (k * 217 + seed_idx * 131) % 740))
        cy = int((240 + (k * 313 + seed_idx * 97) % 1200))
        rad = 110 + (k % 3) * 65
        od.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(ac[0], ac[1], ac[2], 26))
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=60))
    im = Image.alpha_composite(im, overlay).convert("RGB")
    return im


def _prepare_bg_canvas(bg_path: Path, style: str, beat_idx: int) -> Image.Image:
    """Loads a beat's FLUX/SDXL illustrated image and upscales slightly for Ken Burns room."""
    target_w, target_h = int(W * 1.14), int(H * 1.14)
    if bg_path and Path(bg_path).exists():
        try:
            im = Image.open(bg_path).convert("RGB")
            # Cover-fit to 1.14x canvas
            scale = max(target_w / im.width, target_h / im.height)
            nw, nh = int(round(im.width * scale)), int(round(im.height * scale))
            im = im.resize((nw, nh), Image.Resampling.LANCZOS)
            x0 = (nw - target_w) // 2
            y0 = (nh - target_h) // 2
            im = im.crop((x0, y0, x0 + target_w, y0 + target_h))
            # Subtle contrast/color polish so text & character pop
            im = ImageEnhance.Contrast(im).enhance(1.06)
            return im
        except Exception:
            pass
    base = _make_atmospheric_fallback(style, beat_idx)
    return base.resize((target_w, target_h), Image.Resampling.BILINEAR)


def _apply_ken_burns(bg_large: Image.Image, progress: float, beat_idx: int) -> Image.Image:
    """Smooth zoom-in / zoom-out + gentle pan."""
    lw, lh = bg_large.size
    direction = beat_idx % 4
    if direction == 0:
        z = 1.0 + 0.08 * progress
        px = 0.5 + 0.03 * (progress - 0.5)
    elif direction == 1:
        z = 1.08 - 0.07 * progress
        px = 0.5 - 0.03 * (progress - 0.5)
    elif direction == 2:
        z = 1.02 + 0.06 * progress
        px = 0.48 + 0.04 * progress
    else:
        z = 1.06 - 0.05 * progress
        px = 0.52 - 0.04 * progress

    cw = int(round(lw / z))
    ch = int(round(lh / z))
    # Keep 9:16 aspect
    if cw / ch > W / H:
        cw = int(round(ch * W / H))
    else:
        ch = int(round(cw * H / W))
    cw = min(cw, lw)
    ch = min(ch, lh)
    cx = int(round(lw * px))
    cy = int(round(lh * 0.5))
    x0 = max(0, min(lw - cw, cx - cw // 2))
    y0 = max(0, min(lh - ch, cy - ch // 2))
    crop = bg_large.crop((x0, y0, x0 + cw, y0 + ch))
    return crop.resize((W, H), Image.Resampling.BILINEAR)


def _build_vignette_mask() -> Image.Image:
    """Reusable dark top+bottom cinematic gradient for crisp HUD & caption legibility."""
    arr = np.zeros((H, W, 4), dtype=np.uint8)
    ys = np.linspace(0.0, 1.0, H, dtype=np.float32)
    # Top shadow for HUD + bottom shadow for captions
    top_a = np.clip((0.18 - ys) / 0.18, 0.0, 1.0) ** 1.6 * 175.0
    bot_a = np.clip((ys - 0.58) / 0.42, 0.0, 1.0) ** 1.35 * 225.0
    alpha = np.clip(np.maximum(top_a, bot_a), 0, 230).astype(np.uint8)
    arr[:, :, 3] = alpha[:, None]
    return Image.fromarray(arr, mode="RGBA")


_VIGNETTE = None


# ---------------------------------------------------------------------------
# Sprite Placement & Dynamic Shot Composition
# ---------------------------------------------------------------------------
def _paste_sprite(
    canvas: Image.Image,
    sprite: Image.Image,
    cx: int,
    bottom_y: int,
    height_px: int,
    brightness: float = 1.0,
    glow_color: tuple = None,
    flip_x: bool = False,
):
    if sprite is None:
        return
    sp = sprite.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if flip_x else sprite
    ratio = height_px / float(sp.height)
    nw = max(10, int(round(sp.width * ratio)))
    nh = max(10, int(round(height_px)))
    sp_r = sp.resize((nw, nh), Image.Resampling.BILINEAR)
    if abs(brightness - 1.0) > 0.02:
        rgb = sp_r.convert("RGB")
        rgb = ImageEnhance.Brightness(rgb).enhance(brightness)
        r, g, b = rgb.split()
        sp_r = Image.merge("RGBA", (r, g, b, sp_r.getchannel("A")))

    x0 = int(round(cx - nw / 2))
    y0 = int(round(bottom_y - nh))

    if glow_color is not None:
        # Subtle soft halo behind active speaker
        glow = Image.new("RGBA", (nw + 40, nh + 40), (0, 0, 0, 0))
        a = sp_r.getchannel("A")
        colored = Image.new("RGBA", (nw, nh), (glow_color[0], glow_color[1], glow_color[2], 125))
        glow.paste(colored, (20, 20), a)
        glow = glow.filter(ImageFilter.GaussianBlur(radius=14))
        canvas.alpha_composite(glow, dest=(x0 - 20, y0 - 20))

    # Safe paste handling negative offsets
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    layer.paste(sp_r, (x0, y0), sp_r)
    canvas.alpha_composite(layer)


def _draw_top_hud(frame: Image.Image, series_label: str, counter_label: str, style: str):
    prof = BRAND_PROFILES.get(style, BRAND_PROFILES["what_if_host"])
    d = ImageDraw.Draw(frame)
    ac = prof["accent"]
    pill_bg = prof["pill_bg"]
    f_lbl = get_font(30, bold=True)
    f_cnt = get_font(28, bold=True)

    s_txt = (series_label or prof["hud_prefix"]).upper()[:28]
    c_txt = (counter_label or "").upper()[:18]

    sw = d.textbbox((0, 0), s_txt, font=f_lbl)[2] + 44
    d.rounded_rectangle([54, 72, 54 + sw, 134], radius=31, fill=pill_bg, outline=ac, width=3)
    d.text((76, 86), s_txt, font=f_lbl, fill=ac)

    if c_txt:
        cw = d.textbbox((0, 0), c_txt, font=f_cnt)[2] + 38
        x1 = min(W - 54, 54 + sw + 18 + cw)
        x0 = x1 - cw
        d.rounded_rectangle([x0, 72, x1, 134], radius=31, fill=(14, 18, 28, 210), outline=(220, 228, 240, 150), width=2)
        d.text((x0 + 19, 87), c_txt, font=f_cnt, fill=(242, 246, 255, 255))


def _draw_callout_card(frame: Image.Image, text: str, style: str, local_t: float):
    """Floating glassmorphic stat/hook badge for key visual beats."""
    clean = str(text or "").strip()
    if not clean:
        return
    prof = BRAND_PROFILES.get(style, BRAND_PROFILES["what_if_host"])
    ac = prof["accent"]
    pop = ease_out_back(min(1.0, local_t / 0.28))
    d = ImageDraw.Draw(frame)
    font = get_font(44, bold=True)
    # Wrap max 2 lines
    words = clean.upper().split()
    lines, cur = [], ""
    for w in words:
        cand = (cur + " " + w).strip()
        if d.textbbox((0, 0), cand, font=font)[2] <= 840:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:2]

    max_w = max(d.textbbox((0, 0), ln, font=font)[2] for ln in lines)
    box_w = min(940, max_w + 76)
    box_h = 34 + len(lines) * 58
    cy = int(265 - (1.0 - pop) * 35)
    x0 = (W - box_w) // 2
    y0 = cy - box_h // 2

    d.rounded_rectangle(
        [x0, y0, x0 + box_w, y0 + box_h],
        radius=26,
        fill=(10, 14, 24, 218),
        outline=ac,
        width=4,
    )
    ty = y0 + 18
    for ln in lines:
        lw = d.textbbox((0, 0), ln, font=font)[2]
        d.text(((W - lw) // 2, ty), ln, font=font, fill=(255, 255, 255, 255))
        ty += 58


def _draw_karaoke_captions(frame: Image.Image, text: str, progress: float, accent: tuple):
    """High-retention bottom word-by-word highlighted captions in safe zone."""
    words = [w for w in str(text or "").strip().split() if w]
    if not words:
        return
    d = ImageDraw.Draw(frame)
    has_deva = any("\u0900" <= ch <= "\u097f" for ch in text)
    font = get_font(54, bold=True, devanagari=has_deva)

    active_idx = min(len(words) - 1, int(progress * len(words)))
    # Show 4-6 word chunk around active word so captions stay punchy & readable
    chunk_size = 5
    chunk_id = active_idx // chunk_size
    c_start = chunk_id * chunk_size
    c_words = words[c_start : c_start + chunk_size]
    rel_active = active_idx - c_start

    # Wrap chunk into max 2 lines
    lines = []
    cur = []
    cur_w = 0
    sp_w = d.textbbox((0, 0), " ", font=font)[2]
    for i, w in enumerate(c_words):
        ww = d.textbbox((0, 0), w, font=font)[2]
        if cur and cur_w + sp_w + ww > 880:
            lines.append(cur)
            cur = [(i, w, ww)]
            cur_w = ww
        else:
            cur.append((i, w, ww))
            cur_w += (sp_w if cur_w else 0) + ww
    if cur:
        lines.append(cur)

    line_h = 72
    total_h = len(lines) * line_h
    base_y = 1485 - total_h // 2

    # Soft dark backdrop pill behind caption block
    max_line_w = max(sum(x[2] for x in ln) + sp_w * (len(ln) - 1) for ln in lines)
    pad_x, pad_y = 34, 20
    bx0 = max(48, (W - max_line_w) // 2 - pad_x)
    bx1 = min(W - 48, (W + max_line_w) // 2 + pad_x)
    d.rounded_rectangle(
        [bx0, base_y - pad_y, bx1, base_y + total_h + pad_y - 6],
        radius=24,
        fill=(8, 10, 18, 178),
    )

    y = base_y
    for ln in lines:
        lw = sum(x[2] for x in ln) + sp_w * (len(ln) - 1)
        x = (W - lw) // 2
        for idx_in_chunk, w, ww in ln:
            fill = accent if idx_in_chunk == rel_active else (255, 255, 255, 255)
            d.text((x, y), w, font=font, fill=fill, stroke_width=5, stroke_fill=(0, 0, 0, 255))
            x += ww + sp_w
        y += line_h


def _draw_end_cta_overlay(frame: Image.Image, beat: dict, plan: dict, style: str, local_t: float):
    """Brand-isolated end-screen CTA / interactive A-vs-B voting card."""
    prof = BRAND_PROFILES.get(style, BRAND_PROFILES["what_if_host"])
    d = ImageDraw.Draw(frame)
    ac = prof["accent"]
    ac2 = prof["accent_alt"]
    pop = ease_out_back(min(1.0, local_t / 0.32))

    opt_a = str(beat.get("option_a") or plan.get("option_a") or "").strip()
    opt_b = str(beat.get("option_b") or plan.get("option_b") or "").strip()

    if style in ("interactive_thriller", "college_romance") and (opt_a or opt_b):
        oa = (opt_a or ("KABIR" if style == "college_romance" else "OPTION A")).upper()[:28]
        ob = (opt_b or ("MEERA" if style == "college_romance" else "OPTION B")).upper()[:28]
        f_opt = get_font(36, bold=True)
        y_base = int(275 - (1.0 - pop) * 30)
        # Option A pill
        d.rounded_rectangle([80, y_base, W - 80, y_base + 88], radius=22, fill=(14, 20, 34, 232), outline=ac, width=4)
        d.text((112, y_base + 23), f"A:  {oa}", font=f_opt, fill=(255, 255, 255, 255))
        # Option B pill
        d.rounded_rectangle([80, y_base + 108, W - 80, y_base + 196], radius=22, fill=(14, 20, 34, 232), outline=ac2, width=4)
        d.text((112, y_base + 131), f"B:  {ob}", font=f_opt, fill=(255, 255, 255, 255))
    else:
        cta_txt = str(beat.get("callout") or prof["cta_prompt"]).strip()
        _draw_callout_card(frame, cta_txt, style, local_t)


def _decide_shot(beat: dict, beat_idx: int, total_beats: int, style: str, narrator_mode: str) -> str:
    """Guarantees rich visual variety (never 40s of one static shot)."""
    req = str(beat.get("shot") or "").strip().lower()
    is_last = beat_idx == total_beats - 1

    if style == "college_romance" or narrator_mode == "duo":
        if is_last:
            return "cta_duo"
        if req in ("closeup_a", "closeup_b", "two_shot", "full_visual"):
            return req
        spk = str(beat.get("speaker") or "speaker_a").lower()
        if beat_idx == 0:
            return "two_shot"
        if beat_idx % 4 == 2:
            return "full_visual"
        if beat_idx % 3 == 0:
            return "two_shot"
        return "closeup_b" if spk == "speaker_b" else "closeup_a"

    # Single-host brands: alternate dynamic full-screen FLUX worlds & illustrated host reactions
    if is_last:
        return "cta_single"
    if beat_idx == 0:
        return "hook_host"
    if req in ("full_visual", "host_react", "hook_host"):
        return req
    # 60%+ full_visual beats so viewer sees fresh topic illustrations every 3-4 seconds!
    return "host_react" if (beat_idx % 3 == 0) else "full_visual"


def _render_frame(
    bg_large: Image.Image,
    beat: dict,
    plan: dict,
    beat_idx: int,
    total_beats: int,
    local_t: float,
    dur: float,
    audio_rms: float,
    style: str,
    narrator_mode: str,
    series_label: str,
) -> Image.Image:
    global _VIGNETTE
    if _VIGNETTE is None:
        _VIGNETTE = _build_vignette_mask()

    prof = BRAND_PROFILES.get(style, BRAND_PROFILES["what_if_host"])
    progress = max(0.0, min(1.0, local_t / max(0.15, dur)))

    # 1. Background with smooth Ken Burns camera motion
    bg_frame = _apply_ken_burns(bg_large, progress, beat_idx).convert("RGBA")
    bg_frame.alpha_composite(_VIGNETTE)

    shot = _decide_shot(beat, beat_idx, total_beats, style, narrator_mode)
    # Subtle natural breathing + audio-reactive speaking energy
    breath = math.sin(local_t * 2.4) * 5.0
    speak_bob = -audio_rms * 14.0
    speak_scale = 1.0 + audio_rms * 0.032
    slide_in = ease_out_cubic(min(1.0, local_t / 0.26))
    entry_y_off = int((1.0 - slide_in) * 65)

    # 2. Composite high-craft illustrated character sprite(s) based on shot
    if shot in ("closeup_a", "closeup_b", "two_shot", "cta_duo"):
        sp_a = _load_sprite(prof["sprites"][0])
        sp_b = _load_sprite(prof["sprites"][1]) if len(prof["sprites"]) > 1 else sp_a
        spk = str(beat.get("speaker") or "speaker_a").lower()

        if shot == "closeup_a":
            h_px = int(1260 * speak_scale)
            _paste_sprite(
                bg_frame, sp_a, cx=540, bottom_y=1928 + int(breath + speak_bob) + entry_y_off,
                height_px=h_px, brightness=1.04, glow_color=prof["accent_alt"],
            )
        elif shot == "closeup_b":
            h_px = int(1260 * speak_scale)
            _paste_sprite(
                bg_frame, sp_b, cx=540, bottom_y=1928 + int(breath + speak_bob) + entry_y_off,
                height_px=h_px, brightness=1.04, glow_color=prof["accent"],
            )
        else:
            # Two-shot / CTA duo: both Kabir & Meera on screen, active speaker highlighted
            a_active = (spk != "speaker_b") or (shot == "cta_duo")
            b_active = (spk == "speaker_b") or (shot == "cta_duo")
            ha = int(1060 * (speak_scale if a_active else 0.95))
            hb = int(1060 * (speak_scale if b_active else 0.95))
            ba = 1.04 if a_active else 0.76
            bb = 1.04 if b_active else 0.76
            ya = 1928 + int(breath + (speak_bob if a_active else 0)) + entry_y_off
            yb = 1928 + int(-breath + (speak_bob if b_active else 0)) + entry_y_off
            _paste_sprite(bg_frame, sp_a, cx=300, bottom_y=ya, height_px=ha, brightness=ba,
                          glow_color=prof["accent_alt"] if a_active else None)
            _paste_sprite(bg_frame, sp_b, cx=780, bottom_y=yb, height_px=hb, brightness=bb,
                          glow_color=prof["accent"] if b_active else None)

    elif shot in ("hook_host", "host_react", "cta_single"):
        sp = _load_sprite(prof["sprites"][0])
        if shot == "hook_host":
            h_px = int(1180 * speak_scale)
            _paste_sprite(
                bg_frame, sp, cx=540, bottom_y=1928 + int(breath + speak_bob) + entry_y_off,
                height_px=h_px, brightness=1.03, glow_color=prof["accent"],
            )
        elif shot == "cta_single":
            h_px = int(1120 * speak_scale)
            _paste_sprite(
                bg_frame, sp, cx=540, bottom_y=1928 + int(breath + speak_bob) + entry_y_off,
                height_px=h_px, brightness=1.03, glow_color=prof["accent"],
            )
        else:
            # host_react: lower-center-right so illustrated background shines on top & left
            h_px = int(1060 * speak_scale)
            _paste_sprite(
                bg_frame, sp, cx=640, bottom_y=1928 + int(breath + speak_bob) + entry_y_off,
                height_px=h_px, brightness=1.03, glow_color=prof["accent"],
            )

    # 3. Top HUD + Callout / Hook Banner / End CTA
    counter_lbl = str(beat.get("counter_label") or f"SCENE {beat_idx + 1}/{total_beats}").strip()
    _draw_top_hud(bg_frame, series_label, counter_lbl, style)

    if shot in ("cta_duo", "cta_single"):
        _draw_end_cta_overlay(bg_frame, beat, plan, style, local_t)
    elif beat_idx == 0:
        hook_txt = str(plan.get("hook_text") or beat.get("callout") or "").strip()
        if hook_txt:
            _draw_callout_card(bg_frame, hook_txt, style, local_t)
    elif beat.get("callout"):
        _draw_callout_card(bg_frame, beat.get("callout"), style, local_t)

    # 4. Word-by-word karaoke captions
    _draw_karaoke_captions(bg_frame, beat.get("narration", ""), progress, prof["accent"])

    return bg_frame.convert("RGB")


def render_motion_drama_video(
    brand: dict,
    plan: dict,
    beats: list,
    wav_paths: list,
    beat_bg_paths: list,
    work_dir: Path,
    out_mp4: Path,
) -> float:
    """
    Renders a full 1080x1920 30fps studio illustrated 2D short with real BGM+SFX
    and pipes raw RGB frames cleanly to FFmpeg.
    """
    style = str(brand.get("motion_style") or "what_if_host").strip()
    if style not in BRAND_PROFILES:
        style = "what_if_host"
    narrator_mode = str(brand.get("narrator_mode") or "single").strip().lower()
    series_label = str(plan.get("series_label") or brand.get("name") or BRAND_PROFILES[style]["hud_prefix"]).strip()

    # 1. Load per-beat audio envelopes & exact durations
    envelopes = []
    durs = []
    starts = []
    t_cur = 0.0
    for wp in wav_paths:
        env, dur = load_wav_envelope(Path(wp), fps=FPS)
        envelopes.append(env)
        durs.append(dur)
        starts.append(t_cur)
        t_cur += dur
    total_dur = max(1.0, t_cur)

    # 2. Concatenate voiceover WAVs cleanly
    voice_list = work_dir / "voice_concat.txt"
    voice_list.write_text("\n".join(f"file '{Path(wp).resolve()}'" for wp in wav_paths), encoding="utf-8")
    voice_full = work_dir / "voice_full.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(voice_list),
         "-c:a", "pcm_s16le", "-ar", str(SR), "-ac", "1", str(voice_full)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    # 3. Build voice-ducked real studio BGM + SFX bed & mix with voice
    bgm_bed = work_dir / "studio_bgm_sfx.wav"
    build_studio_bgm_sfx_bed(total_dur, starts, beats, style, voice_full, bgm_bed)

    mixed_audio = work_dir / "final_audio.m4a"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(voice_full),
            "-i", str(bgm_bed),
            "-filter_complex",
            "[0:a]loudnorm=I=-15:TP=-1.5:LRA=8[v];[1:a]volume=0.88[b];[v][b]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
            "-map", "[a]", "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
            str(mixed_audio),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    # 4. Prepare per-beat FLUX illustrated background canvases (100% unique per beat!)
    bg_canvases = []
    for idx in range(len(beats)):
        bp = beat_bg_paths[idx] if (beat_bg_paths and idx < len(beat_bg_paths)) else None
        bg_canvases.append(_prepare_bg_canvas(bp, style, idx))

    # 5. Stream frames to FFmpeg
    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-",
        "-i", str(mixed_audio),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-c:a", "copy",
        str(out_mp4),
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    total_frames = max(1, int(round(total_dur * FPS)))
    n_beats = len(beats)
    try:
        for f_idx in range(total_frames):
            t_sec = f_idx / float(FPS)
            b_idx = n_beats - 1
            for i in range(n_beats):
                if t_sec < starts[i] + durs[i]:
                    b_idx = i
                    break
            local_t = max(0.0, t_sec - starts[b_idx])
            env = envelopes[b_idx]
            e_i = min(len(env) - 1, int(local_t * FPS))
            rms = float(env[e_i]) if len(env) else 0.0

            img = _render_frame(
                bg_canvases[b_idx],
                beats[b_idx],
                plan,
                b_idx,
                n_beats,
                local_t,
                durs[b_idx],
                rms,
                style,
                narrator_mode,
                series_label,
            )
            proc.stdin.write(img.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg v5.0 render failed (code {ret}): {stderr_out[-400:]}")

    return round(total_dur, 2)
