#!/usr/bin/env python3
"""
AIRA Studio OS v6.1 — Square Comic-Cinema Engine (1548.mp4 Style)
-----------------------------------------------------------------
Pure pitch-black 1080x1920 cinema frame modeled on high-retention
editorial comic reels:
  1. Top Black Cinema Bar (0..420):
     - Subtle letter-spaced brand tag
     - Classic Serif Bold headline with 1-2 cinema-gold highlighted keywords
     - Hairline gold border above the comic panel
  2. Center 1:1 Square Comic Panel (1080x1080 at y=420..1500):
     - Native 1:1 FLUX 2D comic illustration with smooth subtle Ken Burns zoom/pan
     - Zero vertical crop/stretch, zero static pasted character stickers, zero robotic HUD
     - Optional sleek A/B voting pills on the final beat only
  3. Bottom Black Cinema Bar (1500..1920):
     - Clean, high-contrast centered word-by-word karaoke subtitles (white + cinema gold)
     - Subtle 3px gold cinema progress bar
  4. Real multi-layered studio BGM loops (assets/bgm/*.mp3) with smooth
     voice-driven sidechain ducking + real studio SFX hits (assets/sfx/*.wav).
"""

import math
import os
import re
import subprocess
import wave
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

W, H = 1080, 1920
PANEL_SIZE = 1080
PANEL_Y0 = 420
PANEL_Y1 = PANEL_Y0 + PANEL_SIZE  # 1500
FPS = 30
SR = 44100

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
BGM_DIR = ASSETS_DIR / "bgm"
SFX_DIR = ASSETS_DIR / "sfx"

GOLD = (242, 201, 76, 255)
GOLD_SOFT = (212, 168, 56, 115)
IVORY = (248, 246, 240, 255)
MUTED_TAG = (165, 162, 154, 255)

# ---------------------------------------------------------------------------
# Brand-Isolated Visual & Audio Profiles
# ---------------------------------------------------------------------------
BRAND_PROFILES = {
    "college_romance": {
        "bgm": "bgm_romance.mp3",
        "accent": (242, 201, 76, 255),
        "accent_alt": (255, 142, 170, 255),
        "bg_top": (38, 18, 42),
        "bg_bot": (14, 10, 22),
        "default_sfx": "chime",
        "hud_prefix": "KAHAANI & BOOKS",
        "cta_prompt": "Kabir ya Meera? Comment karo!",
        "mode": "duo",
    },
    "what_if_host": {
        "bgm": "bgm_whatif.mp3",
        "accent": (242, 201, 76, 255),
        "accent_alt": (56, 189, 248, 255),
        "bg_top": (20, 26, 48),
        "bg_bot": (10, 12, 24),
        "default_sfx": "pop",
        "hud_prefix": "KYA HOTA AGAR",
        "cta_prompt": "Aap kya karte? Comment mein batao!",
        "mode": "single",
    },
    "interactive_thriller": {
        "bgm": "bgm_thriller.mp3",
        "accent": (242, 201, 76, 255),
        "accent_alt": (248, 113, 113, 255),
        "bg_top": (16, 22, 34),
        "bg_bot": (6, 9, 16),
        "default_sfx": "boom",
        "hud_prefix": "AAGE KYA HOGA",
        "cta_prompt": "A ya B? Abhi comment mein vote karo!",
        "mode": "single",
    },
    "finance_visual": {
        "bgm": "bgm_finance.mp3",
        "accent": (242, 201, 76, 255),
        "accent_alt": (52, 211, 153, 255),
        "bg_top": (10, 30, 24),
        "bg_bot": (6, 14, 12),
        "default_sfx": "ding",
        "hud_prefix": "PAISA & DIMAG",
        "cta_prompt": "Save karo aur smart money ke liye follow karo!",
        "mode": "single",
    },
    "cinema_decode": {
        "bgm": "bgm_cinema.mp3",
        "accent": (242, 201, 76, 255),
        "accent_alt": (192, 132, 252, 255),
        "bg_top": (24, 14, 38),
        "bg_bot": (10, 8, 18),
        "default_sfx": "reveal",
        "hud_prefix": "CINEDECODE 2D",
        "cta_prompt": "Agli kaunsi movie decode karein? Comment karo!",
        "mode": "single",
    },
    "engineering_cutaway": {
        "bgm": "bgm_engineering.mp3",
        "accent": (242, 201, 76, 255),
        "accent_alt": (56, 189, 248, 255),
        "bg_top": (12, 24, 42),
        "bg_bot": (6, 12, 22),
        "default_sfx": "whoosh",
        "hud_prefix": "HOW THE WORLD WORKS",
        "cta_prompt": "What machine should we decode next? Comment!",
        "mode": "single",
    },
}

_FONT_CACHE = {}
_PANEL_VIGNETTE = None

_STOP_WORDS = {
    "the", "a", "an", "of", "in", "on", "at", "to", "for", "and", "or", "is", "are",
    "was", "were", "be", "with", "that", "this", "it", "from", "by", "as", "if",
    "kya", "hota", "agar", "ek", "ka", "ki", "ke", "mein", "me", "se", "ko", "aur",
    "par", "per", "ne", "hai", "hain", "tha", "thi", "the", "ye", "yeh", "wo", "woh",
    "sirf", "din", "saal", "bhar", "ep", "part", "episode", "story", "why", "how", "what",
}


def _find_font(bold: bool = True, devanagari: bool = False, serif: bool = False) -> str:
    if devanagari:
        cands = [
            "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf",
            "/usr/share/fonts/opentype/noto/NotoSansDevanagari-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        ]
    elif serif:
        cands = [
            "/usr/share/fonts/truetype/noto/NotoSerif-Bold.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSerif-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        ]
    elif bold:
        cands = [
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        ]
    else:
        cands = [
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    for p in cands:
        if os.path.exists(p):
            return p
    return ""


def get_font(size: int, bold: bool = True, devanagari: bool = False, serif: bool = False) -> ImageFont.FreeTypeFont:
    key = (size, bold, devanagari, serif)
    if key not in _FONT_CACHE:
        path = _find_font(bold=bold, devanagari=devanagari, serif=serif)
        _FONT_CACHE[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default()
    return _FONT_CACHE[key]


def ease_out_back(t: float) -> float:
    t = max(0.0, min(1.0, t))
    c1 = 1.70158
    c3 = c1 + 1.0
    return 1.0 + c3 * ((t - 1.0) ** 3) + c1 * ((t - 1.0) ** 2)


# ---------------------------------------------------------------------------
# Audio Envelope & Studio BGM + SFX Engine
# ---------------------------------------------------------------------------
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
        if len(env) >= 3:
            env = np.convolve(env, [0.25, 0.5, 0.25], mode="same")
        return env, dur
    except Exception:
        return np.zeros(90, dtype=np.float32), 3.0


def _decode_audio_mono(path: Path, sr: int = SR) -> np.ndarray:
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
    """Mixes real brand-isolated studio BGM loop (sidechain-ducked) + studio SFX hits."""
    prof = BRAND_PROFILES.get(style, BRAND_PROFILES["what_if_host"])
    n = max(1, int(round(total_dur * SR)))

    bgm_src = _decode_audio_mono(BGM_DIR / prof["bgm"], SR)
    if len(bgm_src) > SR:
        reps = int(math.ceil(n / len(bgm_src)))
        bed = np.tile(bgm_src, reps)[:n].copy()
    else:
        bed = np.zeros(n, dtype=np.float32)

    voice_arr = _decode_audio_mono(voice_wav_path, SR)
    if len(voice_arr) > 0:
        v_pad = np.zeros(n, dtype=np.float32)
        m = min(n, len(voice_arr))
        v_pad[:m] = np.abs(voice_arr[:m])
        win = int(0.12 * SR)
        kernel = np.ones(win, dtype=np.float32) / win
        v_env = np.convolve(v_pad, kernel, mode="same")
        speech_active = np.clip((v_env - 0.015) / 0.055, 0.0, 1.0)
        duck_gain = 0.42 - 0.20 * speech_active
        bed *= duck_gain
    else:
        bed *= 0.18

    sfx_cache = {}

    def get_sfx(name: str) -> np.ndarray:
        key = str(name or "").strip().lower()
        if key not in ("whoosh", "pop", "boom", "heartbeat", "ding", "reveal", "riser", "chime"):
            key = prof["default_sfx"]
        if key not in sfx_cache:
            sfx_cache[key] = _decode_audio_mono(SFX_DIR / f"{key}.wav", SR)
        return sfx_cache[key]

    def add_sfx(start_sec: float, sig: np.ndarray, gain: float = 0.40):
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
            open_sfx = "boom" if style in ("interactive_thriller", "cinema_decode") else ("chime" if style == "college_romance" else "pop")
            add_sfx(0.02, get_sfx(open_sfx), 0.58)
        else:
            if not sfx_name:
                sfx_name = "whoosh" if idx % 2 == 1 else prof["default_sfx"]
            add_sfx(st, get_sfx(sfx_name), 0.46)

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
# 1:1 Square Comic Panel Preparation & Subtle Ken Burns
# ---------------------------------------------------------------------------
def _make_square_fallback(style: str, seed_idx: int = 0) -> Image.Image:
    """Clean atmospheric 1:1 square fallback if an image API fails."""
    prof = BRAND_PROFILES.get(style, BRAND_PROFILES["what_if_host"])
    sz = PANEL_SIZE
    top = np.array(prof["bg_top"], dtype=np.float32)
    bot = np.array(prof["bg_bot"], dtype=np.float32)
    ys = np.linspace(0.0, 1.0, sz, dtype=np.float32)[:, None]
    grad = top * (1.0 - ys) + bot * ys
    arr = np.broadcast_to(grad[:, None, :], (sz, sz, 3)).astype(np.uint8).copy()
    im = Image.fromarray(arr, mode="RGB").convert("RGBA")
    overlay = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    ac = prof["accent"]
    for k in range(5):
        cx = int((160 + (k * 211 + seed_idx * 127) % 760))
        cy = int((160 + (k * 277 + seed_idx * 97) % 760))
        rad = 110 + (k % 3) * 60
        od.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(ac[0], ac[1], ac[2], 24))
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=55))
    return Image.alpha_composite(im, overlay).convert("RGB")


def _prepare_square_panel(bg_path: Path, style: str, beat_idx: int) -> Image.Image:
    """Loads a beat's 1:1 FLUX comic panel and scales to 1.12x square for Ken Burns room."""
    target = int(round(PANEL_SIZE * 1.12))  # 1210x1210
    if bg_path and Path(bg_path).exists():
        try:
            im = Image.open(bg_path).convert("RGB")
            # Center-crop to 1:1 square cleanly without distortion
            side = min(im.width, im.height)
            x0 = (im.width - side) // 2
            y0 = (im.height - side) // 2
            im = im.crop((x0, y0, x0 + side, y0 + side))
            im = im.resize((target, target), Image.Resampling.LANCZOS)
            im = ImageEnhance.Contrast(im).enhance(1.06)
            im = ImageEnhance.Color(im).enhance(1.04)
            return im
        except Exception:
            pass
    base = _make_square_fallback(style, beat_idx)
    return base.resize((target, target), Image.Resampling.BILINEAR)


def _apply_square_ken_burns(panel_large: Image.Image, progress: float, beat_idx: int, local_t: float = 0.5) -> Image.Image:
    """Cinema-edited Ken Burns + crisp 0.24s beat-synced punch-zoom snap-in."""
    lw, lh = panel_large.size
    # Beat-synced punch-zoom on first 0.24s of every cut (1.07 -> 1.00 ease-out)
    snap_t = max(0.0, min(1.0, local_t / 0.24))
    punch = 0.075 * ((1.0 - snap_t) ** 3)
    direction = beat_idx % 4
    if direction == 0:
        z = 1.01 + 0.07 * progress + punch
        px, py = 0.50 + 0.025 * (progress - 0.5), 0.50
    elif direction == 1:
        z = 1.08 - 0.06 * progress + punch
        px, py = 0.50 - 0.025 * (progress - 0.5), 0.50
    elif direction == 2:
        z = 1.02 + 0.05 * progress + punch
        px, py = 0.485 + 0.03 * progress, 0.49 + 0.02 * progress
    else:
        z = 1.07 - 0.05 * progress + punch
        px, py = 0.515 - 0.03 * progress, 0.51 - 0.02 * progress

    side = min(lw, lh, int(round(lw / z)))
    cx = int(round(lw * px))
    cy = int(round(lh * py))
    x0 = max(0, min(lw - side, cx - side // 2))
    y0 = max(0, min(lh - side, cy - side // 2))
    crop = panel_large.crop((x0, y0, x0 + side, y0 + side))
    return crop.resize((PANEL_SIZE, PANEL_SIZE), Image.Resampling.BILINEAR)


def _build_panel_vignette() -> Image.Image:
    """Ultra-subtle dark edge vignette around the 1080x1080 square comic panel."""
    sz = PANEL_SIZE
    xs = np.linspace(-1.0, 1.0, sz, dtype=np.float32)
    ys = np.linspace(-1.0, 1.0, sz, dtype=np.float32)
    xv, yv = np.meshgrid(xs, ys)
    edge = np.maximum(np.abs(xv), np.abs(yv))
    alpha = np.clip((edge - 0.86) / 0.14, 0.0, 1.0) ** 1.7 * 135.0
    arr = np.zeros((sz, sz, 4), dtype=np.uint8)
    arr[:, :, 3] = alpha.astype(np.uint8)
    return Image.fromarray(arr, mode="RGBA")


# ---------------------------------------------------------------------------
# Top Editorial Serif Header (1548.mp4 Style — Pre-rendered Once Per Reel)
# ---------------------------------------------------------------------------
def _clean_headline_title(raw_title: str, fallback: str) -> str:
    txt = str(raw_title or "").strip()
    txt = re.sub(r"#\w+", "", txt).strip()
    txt = re.sub(r"\s+", " ", txt)
    if len(txt) > 54:
        # Trim cleanly at word boundary
        cut = txt[:54].rsplit(" ", 1)[0].rstrip(":,-–—")
        txt = cut if len(cut) >= 12 else txt[:54]
    return txt or fallback


def _pick_gold_indices(words: list) -> set:
    """Picks 1-2 dramatic keywords to highlight in cinema gold (preferring quoted or longest noun)."""
    if not words:
        return set()
    # 1. Quoted phrase gets priority (e.g., The "Matrix" Theory)
    quoted = [i for i, w in enumerate(words) if '"' in w or "'" in w or "“" in w or "”" in w]
    if quoted:
        return set(quoted[:2])
    # 2. Otherwise pick the single punchiest non-stopword (longest word)
    scored = []
    for i, w in enumerate(words):
        clean = re.sub(r"[^a-zA-Z0-9\u0900-\u097f]", "", w).lower()
        if len(clean) >= 3 and clean not in _STOP_WORDS:
            # Slight bonus for words near center/end of headline
            scored.append((len(clean) + (1.5 if i > 0 else 0.0), i))
    if not scored:
        return {len(words) - 1}
    scored.sort(reverse=True)
    return {scored[0][1]}


def _build_top_cinema_header(title: str, brand_tag: str, accent: tuple) -> Image.Image:
    """Renders the static 1080x420 top black cinema bar with Serif title + gold keyword."""
    header = Image.new("RGB", (W, PANEL_Y0), (0, 0, 0))
    d = ImageDraw.Draw(header)

    # 1. Subtle brand eyebrow tag
    tag_txt = "  ".join(list(brand_tag.upper()[:24])) if len(brand_tag) <= 16 else brand_tag.upper()[:28]
    f_tag = get_font(22, bold=True, serif=False)
    tw = d.textbbox((0, 0), tag_txt, font=f_tag)[2]
    d.text(((W - tw) // 2, 108), tag_txt, font=f_tag, fill=MUTED_TAG[:3])

    # 2. Classic Serif Bold Headline (auto-fit 1-2 lines cleanly)
    clean_title = _clean_headline_title(title, brand_tag)
    has_deva = any("\u0900" <= ch <= "\u097f" for ch in clean_title)
    words = clean_title.split()
    gold_idxs = _pick_gold_indices(words)

    chosen_font = None
    chosen_lines = None
    for sz in (64, 58, 52, 46):
        f_title = get_font(sz, bold=True, devanagari=has_deva, serif=not has_deva)
        sp_w = d.textbbox((0, 0), " ", font=f_title)[2]
        lines, cur, cur_w = [], [], 0
        for idx, w in enumerate(words):
            ww = d.textbbox((0, 0), w, font=f_title)[2]
            if cur and cur_w + sp_w + ww > 940:
                lines.append(cur)
                cur = [(idx, w, ww)]
                cur_w = ww
            else:
                cur.append((idx, w, ww))
                cur_w += (sp_w if cur_w else 0) + ww
        if cur:
            lines.append(cur)
        if len(lines) <= 2 or sz == 46:
            chosen_font = f_title
            chosen_lines = lines[:2]
            break

    sp_w = d.textbbox((0, 0), " ", font=chosen_font)[2]
    line_h = int(chosen_font.size * 1.24)
    total_h = len(chosen_lines) * line_h
    # Center vertically in the title zone (y = 152 .. 388)
    y = 152 + (236 - total_h) // 2

    gold_rgb = accent[:3]
    ivory_rgb = IVORY[:3]
    for ln in chosen_lines:
        lw = sum(x[2] for x in ln) + sp_w * (len(ln) - 1)
        x = (W - lw) // 2
        for idx, w, ww in ln:
            fill = gold_rgb if idx in gold_idxs else ivory_rgb
            d.text((x, y), w, font=chosen_font, fill=fill)
            x += ww + sp_w
        y += line_h

    # 3. Hairline subtle gold border right above the 1:1 comic panel
    d.line([(54, PANEL_Y0 - 2), (W - 54, PANEL_Y0 - 2)], fill=(95, 78, 34), width=2)
    return header


# ---------------------------------------------------------------------------
# Bottom Cinema Subtitles & Optional Final-Beat Voting Pills
# ---------------------------------------------------------------------------
def _draw_cinema_subtitles(
    frame: Image.Image,
    text: str,
    progress: float,
    total_progress: float,
    accent: tuple,
):
    """Clean, high-contrast centered subtitles in the bottom black bar (y=1500..1920)."""
    d = ImageDraw.Draw(frame)
    # Hairline gold rule below the 1:1 square panel
    d.line([(54, PANEL_Y1 + 2), (W - 54, PANEL_Y1 + 2)], fill=(95, 78, 34), width=2)

    words = [w for w in str(text or "").strip().split() if w]
    if words:
        has_deva = any("\u0900" <= ch <= "\u097f" for ch in text)
        font = get_font(50, bold=True, devanagari=has_deva, serif=False)

        active_idx = min(len(words) - 1, int(progress * len(words)))
        chunk_size = 5
        chunk_id = active_idx // chunk_size
        c_start = chunk_id * chunk_size
        c_words = words[c_start : c_start + chunk_size]
        rel_active = active_idx - c_start

        lines, cur, cur_w = [], [], 0
        sp_w = d.textbbox((0, 0), " ", font=font)[2]
        for i, w in enumerate(c_words):
            ww = d.textbbox((0, 0), w, font=font)[2]
            if cur and cur_w + sp_w + ww > 900:
                lines.append(cur)
                cur = [(i, w, ww)]
                cur_w = ww
            else:
                cur.append((i, w, ww))
                cur_w += (sp_w if cur_w else 0) + ww
        if cur:
            lines.append(cur)

        line_h = 66
        total_h = len(lines) * line_h
        # Center nicely in the top-middle of the bottom bar (above YT/IG UI icons)
        y = 1540 + (220 - total_h) // 2
        gold_rgb = accent[:3]

        for ln in lines:
            lw = sum(x[2] for x in ln) + sp_w * (len(ln) - 1)
            x = (W - lw) // 2
            for idx_in_chunk, w, ww in ln:
                fill = gold_rgb if idx_in_chunk == rel_active else (248, 248, 246)
                d.text((x, y), w, font=font, fill=fill)
                x += ww + sp_w
            y += line_h

    # Subtle 3px cinema progress bar near bottom
    bar_x0, bar_x1, bar_y = 84, W - 84, 1848
    d.rounded_rectangle([bar_x0, bar_y, bar_x1, bar_y + 4], radius=2, fill=(38, 38, 42))
    fill_x = bar_x0 + int((bar_x1 - bar_x0) * max(0.0, min(1.0, total_progress)))
    if fill_x > bar_x0 + 2:
        d.rounded_rectangle([bar_x0, bar_y, fill_x, bar_y + 4], radius=2, fill=accent[:3])


def _draw_end_vote_overlay(frame: Image.Image, beat: dict, plan: dict, style: str, local_t: float):
    """Sleek dark-gold A/B voting pills inside the bottom of the square panel on the final beat."""
    opt_a = str(beat.get("option_a") or plan.get("option_a") or "").strip()
    opt_b = str(beat.get("option_b") or plan.get("option_b") or "").strip()
    if style not in ("interactive_thriller", "college_romance") or not (opt_a or opt_b):
        return

    prof = BRAND_PROFILES.get(style, BRAND_PROFILES["what_if_host"])
    ac = prof["accent"]
    ac2 = prof["accent_alt"]
    pop = ease_out_back(min(1.0, local_t / 0.30))

    oa = (opt_a or ("KABIR" if style == "college_romance" else "OPTION A")).upper()[:30]
    ob = (opt_b or ("MEERA" if style == "college_romance" else "OPTION B")).upper()[:30]

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    f_opt = get_font(34, bold=True)
    y_base = int(1268 + (1.0 - pop) * 28)

    od.rounded_rectangle([72, y_base, W - 72, y_base + 78], radius=18, fill=(8, 10, 14, 224), outline=ac, width=3)
    od.text((104, y_base + 20), f"A:  {oa}", font=f_opt, fill=(255, 255, 255, 255))

    od.rounded_rectangle([72, y_base + 94, W - 72, y_base + 172], radius=18, fill=(8, 10, 14, 224), outline=ac2, width=3)
    od.text((104, y_base + 114), f"B:  {ob}", font=f_opt, fill=(255, 255, 255, 255))

    rgba = frame.convert("RGBA")
    rgba.alpha_composite(overlay)
    frame.paste(rgba.convert("RGB"))


def _render_frame(
    top_header: Image.Image,
    panel_large: Image.Image,
    beat: dict,
    plan: dict,
    beat_idx: int,
    total_beats: int,
    local_t: float,
    dur: float,
    total_progress: float,
    style: str,
    prev_panel_large: Image.Image = None,
) -> Image.Image:
    """v6.2 Cinema-Edited Square Comic Frame (1548.mp4 style + punch-zoom + crossfade)."""
    global _PANEL_VIGNETTE
    if _PANEL_VIGNETTE is None:
        _PANEL_VIGNETTE = _build_panel_vignette()

    prof = BRAND_PROFILES.get(style, BRAND_PROFILES["what_if_host"])
    progress = max(0.0, min(1.0, local_t / max(0.15, dur)))

    # 1. Pure black 1080x1920 cinema canvas
    frame = Image.new("RGB", (W, H), (0, 0, 0))

    # 2. Paste pre-rendered Serif top cinema header
    frame.paste(top_header, (0, 0))

    # 3. Render 1080x1080 1:1 Square Comic Panel with punch-zoom + 0.22s smooth crossfade
    sq_rgb = _apply_square_ken_burns(panel_large, progress, beat_idx, local_t=local_t)
    if prev_panel_large is not None and beat_idx > 0 and local_t < 0.22:
        alpha = max(0.0, min(1.0, local_t / 0.22))
        prev_rgb = _apply_square_ken_burns(prev_panel_large, 1.0, beat_idx - 1, local_t=1.0)
        sq_rgb = Image.blend(prev_rgb, sq_rgb, alpha)
    sq = sq_rgb.convert("RGBA")
    sq.alpha_composite(_PANEL_VIGNETTE)
    frame.paste(sq.convert("RGB"), (0, PANEL_Y0))

    # 4. Final beat interactive A/B voting pills (only when applicable)
    if beat_idx == total_beats - 1:
        _draw_end_vote_overlay(frame, beat, plan, style, local_t)

    # 5. Clean bottom bar subtitles + subtle progress line
    _draw_cinema_subtitles(frame, beat.get("narration", ""), progress, total_progress, prof["accent"])

    return frame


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
    Renders a full 1080x1920 30fps v6.1 Square Comic-Cinema short with real BGM+SFX
    and pipes raw RGB frames cleanly to FFmpeg.
    """
    style = str(brand.get("motion_style") or "what_if_host").strip()
    if style not in BRAND_PROFILES:
        style = "what_if_host"
    prof = BRAND_PROFILES[style]
    brand_tag = str(plan.get("series_label") or prof["hud_prefix"]).strip()
    headline = str(plan.get("hook_title") or plan.get("title") or plan.get("topic") or brand.get("name") or brand_tag).strip()

    # 1. Load per-beat audio envelopes & exact durations
    envelopes, durs, starts = [], [], []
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
            "[0:a]highpass=f=80,acompressor=threshold=-18dB:ratio=2.6:attack=12:release=140,loudnorm=I=-14:TP=-1.5:LRA=8[v];[1:a]volume=0.82[b];[v][b]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
            "-map", "[a]", "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
            str(mixed_audio),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    # 4. Pre-render static Serif top header once + prepare per-beat 1:1 square comic panels
    top_header = _build_top_cinema_header(headline, brand_tag, prof["accent"])
    square_panels = []
    for idx in range(len(beats)):
        bp = beat_bg_paths[idx] if (beat_bg_paths and idx < len(beat_bg_paths)) else None
        square_panels.append(_prepare_square_panel(bp, style, idx))

    # 5. Stream frames to FFmpeg
    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-",
        "-i", str(mixed_audio),
        "-c:v", "libx264", "-preset", "medium", "-crf", "19",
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
            total_progress = t_sec / max(0.1, total_dur)

            img = _render_frame(
                top_header,
                square_panels[b_idx],
                beats[b_idx],
                plan,
                b_idx,
                n_beats,
                local_t,
                durs[b_idx],
                total_progress,
                style,
                prev_panel_large=(square_panels[b_idx - 1] if b_idx > 0 else None),
            )
            proc.stdin.write(img.tobytes())
    finally:
        if proc.stdin:
            proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="ignore") if proc.stderr else ""
        ret = proc.wait()
        if ret != 0:
            raise RuntimeError(f"FFmpeg v6.1 Square Comic-Cinema render failed (code {ret}): {stderr_out[-400:]}")

    return round(total_dur, 2)
