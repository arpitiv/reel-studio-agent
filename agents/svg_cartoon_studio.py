#!/usr/bin/env python3
"""
AIRA Studio OS v7.2 — Phase 1 Final Locked 2D Cartoon Studio (Zero-Browser, 1-3 Yr Bulletproof)
-----------------------------------------------------------------------------------------------
Pure Python Pillow + NumPy + FFmpeg raw RGB24 pipe (zero Chrome, zero external image APIs):
  - 14 Smart Story-Matched Visual Worlds (zero unrelated BREAKING REPORT / PHONE / FILE spam!)
  - Dynamic Camera Framing: Full-Stage Diagrams/Timelines (0 chars), Corner Reactors,
    Zoomed Close-Up Reactions (speed lines), and 2-Character Scenes
  - Auto-Fit Title Wrapping (zero left/right edge clipping)
  - Exact CTA Sync (dynamically extracts choice_a / choice_b or 'X or Y' from final narration)
  - Real WAV RMS lip-sync, natural blinking, 5 expressive moods, whip-pan/shake/flash cuts,
    karaoke active-word captions, and 0.28s twist BGM silence-drop + SFX
"""

import math
import os
import re
import subprocess
import wave
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
FPS = 30
SR = 44100

ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
BGM_DIR = ASSETS_DIR / "bgm"
SFX_DIR = ASSETS_DIR / "sfx"

VALID_WORLDS = (
    "stat_impact",
    "timeline_compare",
    "mechanism_diagram",
    "spotlight_closeup",
    "anime_clash",
    "cozy_room",
    "city_street",
    "bank_vault",
    "mystery_desk",
    "phone_alert",
    "night_forest",
    "campus_library",
    "world_map",
    "news_studio",
    "cta_comment",
)

BRAND_THEMES = {
    "college_romance": {
        "bgm": "bgm_romance.mp3",
        "accent": (244, 63, 94),
        "accent_soft": (253, 164, 175),
        "bg_top": (31, 18, 26),
        "bg_bot": (14, 10, 18),
        "default_sfx": "chime",
        "tag": "KAHAANI & BOOKS",
        "cast_a": {"shirt": (37, 99, 235), "hair": (28, 25, 23), "skin": (241, 194, 125), "glasses": False},
        "cast_b": {"shirt": (190, 18, 60), "hair": (41, 37, 36), "skin": (245, 203, 167), "glasses": False, "long_hair": True},
        "default_worlds": ["campus_library", "spotlight_closeup", "cozy_room", "timeline_compare", "city_street", "anime_clash"],
        "cta_word": "KABIR OR MEERA",
    },
    "what_if_host": {
        "bgm": "bgm_whatif.mp3",
        "accent": (245, 158, 11),
        "accent_soft": (253, 230, 138),
        "bg_top": (28, 23, 16),
        "bg_bot": (13, 12, 20),
        "default_sfx": "pop",
        "tag": "KYA HOTA AGAR",
        "cast_a": {"shirt": (234, 179, 8), "hair": (28, 25, 23), "skin": (241, 194, 125), "glasses": True},
        "cast_b": {"shirt": (14, 165, 233), "hair": (41, 37, 36), "skin": (224, 172, 105), "glasses": False},
        "default_worlds": ["stat_impact", "spotlight_closeup", "timeline_compare", "world_map", "mechanism_diagram", "city_street", "anime_clash"],
        "cta_word": "YES OR NO",
    },
    "interactive_thriller": {
        "bgm": "bgm_thriller.mp3",
        "accent": (239, 68, 68),
        "accent_soft": (252, 165, 165),
        "bg_top": (22, 17, 21),
        "bg_bot": (8, 9, 15),
        "default_sfx": "boom",
        "tag": "AAGE KYA HOGA",
        "cast_a": {"shirt": (120, 113, 108), "hair": (28, 25, 23), "skin": (224, 172, 105), "glasses": False},
        "cast_b": {"shirt": (30, 41, 59), "hair": (15, 23, 42), "skin": (214, 164, 119), "glasses": False},
        "default_worlds": ["night_forest", "spotlight_closeup", "mystery_desk", "stat_impact", "cozy_room", "anime_clash"],
        "cta_word": "A OR B",
    },
    "finance_visual": {
        "bgm": "bgm_finance.mp3",
        "accent": (16, 185, 129),
        "accent_soft": (110, 231, 183),
        "bg_top": (13, 26, 22),
        "bg_bot": (7, 13, 12),
        "default_sfx": "ding",
        "tag": "PAISA & DIMAG",
        "cast_a": {"shirt": (5, 150, 105), "hair": (28, 25, 23), "skin": (241, 194, 125), "glasses": True},
        "cast_b": {"shirt": (220, 38, 38), "hair": (41, 37, 36), "skin": (224, 172, 105), "glasses": False},
        "default_worlds": ["stat_impact", "bank_vault", "timeline_compare", "spotlight_closeup", "phone_alert", "anime_clash"],
        "cta_word": "SAFE OR TRAP",
    },
    "cinema_decode": {
        "bgm": "bgm_cinema.mp3",
        "accent": (168, 85, 247),
        "accent_soft": (216, 180, 254),
        "bg_top": (25, 17, 36),
        "bg_bot": (10, 8, 18),
        "default_sfx": "reveal",
        "tag": "CINEDECODE 2D",
        "cast_a": {"shirt": (109, 40, 217), "hair": (28, 25, 23), "skin": (241, 194, 125), "glasses": False},
        "cast_b": {"shirt": (15, 23, 42), "hair": (39, 39, 42), "skin": (229, 184, 135), "glasses": True},
        "default_worlds": ["spotlight_closeup", "timeline_compare", "mystery_desk", "stat_impact", "mechanism_diagram", "anime_clash"],
        "cta_word": "REAL OR GLITCH",
    },
    "engineering_cutaway": {
        "bgm": "bgm_engineering.mp3",
        "accent": (56, 189, 248),
        "accent_soft": (186, 230, 253),
        "bg_top": (12, 24, 38),
        "bg_bot": (6, 11, 20),
        "default_sfx": "whoosh",
        "tag": "HOW THE WORLD WORKS",
        "cast_a": {"shirt": (2, 132, 199), "hair": (30, 41, 59), "skin": (243, 198, 159), "glasses": True},
        "cast_b": {"shirt": (249, 115, 22), "hair": (41, 37, 36), "skin": (229, 184, 135), "glasses": False},
        "default_worlds": ["mechanism_diagram", "stat_impact", "timeline_compare", "city_street", "spotlight_closeup", "world_map"],
        "cta_word": "A OR B",
    },
}

_FONT_CACHE = {}
INK = (15, 23, 42)


def _find_font_path(bold: bool = True) -> str:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for p in candidates:
        if os.path.exists(p):
            return p
    try:
        q = "DejaVu Sans:style=Bold" if bold else "DejaVu Sans"
        res = subprocess.run(["fc-match", "-f", "%{file}", q], capture_output=True, text=True, timeout=3)
        fp = res.stdout.strip()
        if fp and os.path.exists(fp):
            return fp
    except Exception:
        pass
    return ""


def _font(size: int, bold: bool = True):
    key = (size, bold)
    if key not in _FONT_CACHE:
        p = _find_font_path(bold)
        try:
            _FONT_CACHE[key] = ImageFont.truetype(p, size) if p else ImageFont.load_default()
        except Exception:
            _FONT_CACHE[key] = ImageFont.load_default()
    return _FONT_CACHE[key]


# ---------------------------------------------------------------------------
# Audio Helpers (WAV RMS Envelope + Pro Studio BGM/SFX with Twist Silence-Drop)
# ---------------------------------------------------------------------------
def load_wav_envelope(wav_path: Path, fps: int = FPS) -> tuple:
    try:
        with wave.open(str(wav_path), "rb") as wf:
            sr, n_ch, n_frames = wf.getframerate(), wf.getnchannels(), wf.getnframes()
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


def _build_bgm_sfx(total_dur: float, starts: list, beats: list, style: str, voice_wav: Path, out_wav: Path):
    theme = BRAND_THEMES.get(style, BRAND_THEMES["what_if_host"])
    n = max(1, int(round(total_dur * SR)))

    res_bgm_map = {
        "romance_duo": "bgm_campus_lofi.mp3",
        "whatif_science": "bgm_tech_drive.mp3",
        "interactive_thriller": "bgm_suspense.mp3",
        "finance_smart": "bgm_finance_tension.mp3",
        "cinema_decode": "bgm_suspense.mp3",
        "engineering_world": "bgm_tech_drive.mp3",
    }
    res_bgm_p = RES_DIR / "bgm" / res_bgm_map.get(style, "bgm_tech_drive.mp3")
    bgm_src = _decode_audio_mono(res_bgm_p if res_bgm_p.exists() else (BGM_DIR / theme["bgm"]), SR)
    if len(bgm_src) > SR:
        bed = np.tile(bgm_src, int(math.ceil(n / len(bgm_src))))[:n].copy()
    else:
        bed = np.zeros(n, dtype=np.float32)

    voice_arr = _decode_audio_mono(voice_wav, SR)
    if len(voice_arr) > 0:
        v_pad = np.zeros(n, dtype=np.float32)
        m = min(n, len(voice_arr))
        v_pad[:m] = np.abs(voice_arr[:m])
        win = int(0.11 * SR)
        v_env = np.convolve(v_pad, np.ones(win, dtype=np.float32) / win, mode="same")
        speech = np.clip((v_env - 0.015) / 0.055, 0.0, 1.0)
        bed *= (0.38 - 0.20 * speech)
    else:
        bed *= 0.20

    # Dramatic 0.28s BGM silence-drop right before the 60% twist re-hook beat
    twist_idx = max(1, int(len(beats) * 0.60))
    if twist_idx < len(starts):
        drop_end = int(starts[twist_idx] * SR)
        drop_start = max(0, drop_end - int(0.28 * SR))
        bed[drop_start:drop_end] *= 0.06

    sfx_cache = {}
    sfx_cycle = ("whoosh", "pop", "ding", "reveal", "boom", "chime")

    def get_sfx(name: str) -> np.ndarray:
        k = str(name or "").strip().lower()
        if k not in ("whoosh", "pop", "boom", "heartbeat", "ding", "reveal", "riser", "chime"):
            k = theme["default_sfx"]
        if k not in sfx_cache:
            rp = RES_DIR / "sfx" / f"{k}.wav"
            sfx_cache[k] = _decode_audio_mono(rp if rp.exists() else (SFX_DIR / f"{k}.wav"), SR)
        return sfx_cache[k]

    def add_sfx(sec: float, sig: np.ndarray, gain: float = 0.48):
        if len(sig) == 0:
            return
        i0 = int(max(0.0, sec) * SR)
        if i0 >= n:
            return
        i1 = min(n, i0 + len(sig))
        bed[i0:i1] += sig[: i1 - i0] * gain

    for idx, (st, bt) in enumerate(zip(starts, beats)):
        sfx_name = str(bt.get("sfx") or "").strip().lower()
        if idx == 0:
            add_sfx(0.02, get_sfx("boom" if style in ("interactive_thriller", "cinema_decode") else "pop"), 0.56)
        elif idx == max(1, twist_idx - 1):
            add_sfx(max(0.0, st + max(0.2, (starts[twist_idx] - st) - 1.05)), get_sfx("riser"), 0.46)
        elif idx == twist_idx:
            s0 = max(0, int((st - 0.35) * SR))
            s1 = min(n, int((st + 0.04) * SR))
            if s1 > s0:
                bed[s0:s1] *= 0.04
            add_sfx(st, get_sfx("boom"), 0.72)
        else:
            add_sfx(max(0.0, st - 0.05), get_sfx("whoosh"), 0.30)
            if not sfx_name:
                sfx_name = "cash_ding" if style == "finance_smart" else ("heartbeat" if style == "interactive_thriller" else sfx_cycle[idx % len(sfx_cycle)])
            add_sfx(st, get_sfx(sfx_name), 0.38)

    fi, fo = min(n, int(0.18 * SR)), min(n, int(0.75 * SR))
    if fi > 0:
        bed[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)
    if fo > 0:
        bed[-fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)

    pcm = (np.clip(bed, -0.95, 0.95) * 32767.0).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Smart Story-Matched World & CTA Extraction (Zero Random Unrelated Rooms!)
# ---------------------------------------------------------------------------
def _infer_world(beat: dict, idx: int, total: int, prev_world: str, theme: dict) -> str:
    if idx == total - 1:
        return "cta_comment"
    explicit = str(beat.get("scene_world") or "").strip().lower()
    if explicit == "lab_machine":
        explicit = "mechanism_diagram"
    is_story_drama = theme.get("tag") in ("KAHAANI & BOOKS", "AAGE KYA HOGA")
    if is_story_drama and explicit in ("mechanism_diagram", "timeline_compare"):
        explicit = "spotlight_closeup" if prev_world != "spotlight_closeup" else "cozy_room"
    if explicit in VALID_WORLDS and explicit != "cta_comment" and explicit != prev_world:
        return explicit

    txt = f"{beat.get('narration', '')} {beat.get('callout', '')}".lower()
    # Strict context-gated triggers (phone_alert / news_studio / bank_vault ONLY when truly relevant!)
    if any(k in txt for k in ("upi", "qr", "otp", "sms", "phone", "call", "whatsapp", "notification")) and prev_world != "phone_alert":
        return "phone_alert"
    if any(k in txt for k in ("bank", "emi", "loan", "crore", "lakh", "salary", "sip", "vault", "rupee", "paisa")) and prev_world != "bank_vault":
        return "bank_vault"
    if (not is_story_drama) and any(k in txt for k in (" vs ", "versus", "compare", "1953", "1986", "before", "after", "trap", "instead", "reverse")) and prev_world != "timeline_compare":
        return "timeline_compare"
    if re.search(r"\b\d+[\d,.]*\s*(%|ton|km|sec|min|x|lakh|crore|billion|million|year)\b", txt) and prev_world != "stat_impact":
        return "stat_impact"
    if (not is_story_drama) and any(k in txt for k in ("piston", "damper", "gear", "sphere", "tunnel", "bridge", "dam", "engine", "gravity", "gasket", "watch", "machine")) and prev_world != "mechanism_diagram":
        return "mechanism_diagram"
    if any(k in txt for k in ("clue", "secret", "proof", "file", "hidden", "exposed", "detective")) and prev_world != "mystery_desk":
        return "mystery_desk"
    if any(k in txt for k in ("night", "forest", "tower", "dark", "horror", "shadow", "midnight", "knock")) and prev_world != "night_forest":
        return "night_forest"
    if any(k in txt for k in ("college", "library", "canteen", "chai", "exam", "hostel", "kabir", "meera")) and prev_world != "campus_library":
        return "campus_library"
    if any(k in txt for k in ("skyscraper", "city", "traffic", "metro", "street", "building", "road", "earthquake")) and prev_world != "city_street":
        return "city_street"
    if any(k in txt for k in ("india", "world", "earth", "global", "ocean", "cable", "moon")) and prev_world != "world_map":
        return "world_map"
    if any(k in txt for k in ("breaking", "banned", "government", "law", "media")) and prev_world != "news_studio":
        return "news_studio"

    pool = [w for w in theme.get("default_worlds", ["stat_impact", "spotlight_closeup", "timeline_compare", "mechanism_diagram", "anime_clash"]) if w != prev_world and w != "cta_comment"]
    return pool[idx % len(pool)] if pool else "spotlight_closeup"


def _infer_mood(beat: dict, idx: int, total: int) -> str:
    explicit = str(beat.get("mood") or beat.get("emotion") or "").strip().lower()
    if explicit in ("neutral", "shocked", "angry", "happy", "thinking"):
        return explicit
    if explicit == "scared":
        return "shocked"
    if idx == 0 or idx == max(1, int(total * 0.60)):
        return "shocked"
    if idx == total - 1:
        return "happy"
    return ("thinking", "neutral", "angry", "happy")[idx % 4]


def _extract_cta_keyword(plan: dict, beats: list, theme: dict) -> str:
    # 1. Explicit option_a / option_b on plan or last 2 beats
    last_b = beats[-1] if beats else {}
    prev_b = beats[-2] if len(beats) >= 2 else {}
    opt_a = str(last_b.get("choice_a") or prev_b.get("choice_a") or plan.get("option_a") or "").strip()
    opt_b = str(last_b.get("choice_b") or prev_b.get("choice_b") or plan.get("option_b") or "").strip()
    if opt_a and opt_b:
        return f"{opt_a[:9]} OR {opt_b[:9]}".upper()

    # 2. Extract natural "X or Y?" / "X ya Y?" from final beat narration
    last_txt = str(last_b.get("narration") or "")
    m = re.search(r"([A-Za-z0-9]{2,12})\s+(?:or|ya)\s+([A-Za-z0-9]{2,12})\??", last_txt, flags=re.I)
    if m:
        return f"{m.group(1)} OR {m.group(2)}".upper()

    # 3. Extract explicit "comment WORD" trigger
    m2 = re.search(r"comment\s+(?:karo\s+)?['\"]?([A-Za-z0-9]{2,12})['\"]?", last_txt, flags=re.I)
    if m2 and m2.group(1).lower() not in ("mein", "me", "below", "karo", "karke", "your"):
        return m2.group(1).upper()

    return theme.get("cta_word", "COMMENT")


# ---------------------------------------------------------------------------
# Pure-Python 2D Cartoon Drawing Engine (Auto-Fit Text + Dynamic Framing)
# ---------------------------------------------------------------------------
def _draw_centered_text(d: ImageDraw.ImageDraw, cx: float, cy: float, text: str, font, fill, stroke_w: int = 0, stroke_fill=INK):
    if not text:
        return
    bb = d.textbbox((0, 0), text, font=font, stroke_width=stroke_w)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    d.text((cx - tw / 2, cy - th / 2 - bb[1] / 2), text, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=stroke_fill)


def _draw_fitted_title(d: ImageDraw.ImageDraw, title: str):
    """Auto-fits title to 960px max width (shrinks or cleanly 2-line wraps — ZERO edge clipping!)."""
    s = re.sub(r"\s+", " ", str(title or "")).strip()[:60]
    if not s:
        return
    for sz in (42, 38, 34):
        f = _font(sz, True)
        bb = d.textbbox((0, 0), s, font=f)
        if (bb[2] - bb[0]) <= 950:
            _draw_centered_text(d, W / 2, 184, s, f, (255, 255, 255))
            return
    # Clean 2-line wrap
    words = s.split()
    mid = max(1, len(words) // 2)
    l1 = " ".join(words[:mid])
    l2 = " ".join(words[mid:])
    f = _font(35, True)
    _draw_centered_text(d, W / 2, 166, l1, f, (255, 255, 255))
    _draw_centered_text(d, W / 2, 208, l2, f, (255, 255, 255))


def _draw_callout_pill(d: ImageDraw.ImageDraw, cx: float, cy: float, text: str, accent: tuple, max_w: int = 760):
    if not text:
        return
    t = text.upper()[:26]
    f = _font(32, True)
    bb = d.textbbox((0, 0), t, font=f)
    pw = min(max_w, max(280, (bb[2] - bb[0]) + 72))
    ph = 64
    x1, y1, x2, y2 = cx - pw / 2, cy - ph / 2, cx + pw / 2, cy + ph / 2
    d.rounded_rectangle([x1 + 4, y1 + 6, x2 + 4, y2 + 6], radius=20, fill=(0, 0, 0))
    d.rounded_rectangle([x1, y1, x2, y2], radius=20, fill=(15, 23, 42), outline=accent, width=4)
    _draw_centered_text(d, cx, cy, t, f, (255, 255, 255))


def _draw_character(
    d: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    scale: float,
    cast: dict,
    mood: str,
    mouth_open: float,
    blink: bool,
    gesture: float,
):
    s = scale
    shirt = cast["shirt"]
    hair = cast["hair"]
    skin = cast["skin"]
    glasses = bool(cast.get("glasses", False))
    long_hair = bool(cast.get("long_hair", False))

    d.ellipse([cx - 58 * s, cy + 78 * s, cx + 58 * s, cy + 104 * s], fill=(0, 0, 0))
    d.rounded_rectangle([cx - 28 * s, cy + 56 * s, cx - 6 * s, cy + 92 * s], radius=int(8 * s), fill=(30, 41, 59), outline=INK, width=max(2, int(3.5 * s)))
    d.rounded_rectangle([cx + 6 * s, cy + 56 * s, cx + 28 * s, cy + 92 * s], radius=int(8 * s), fill=(30, 41, 59), outline=INK, width=max(2, int(3.5 * s)))

    d.rounded_rectangle([cx - 46 * s, cy - 8 * s, cx + 46 * s, cy + 68 * s], radius=int(24 * s), fill=shirt, outline=INK, width=max(3, int(4 * s)))
    d.line([(cx, cy + 2 * s), (cx, cy + 62 * s)], fill=INK, width=max(2, int(2.5 * s)))

    l_dy = math.sin(gesture) * 14 * s
    r_dy = math.cos(gesture * 1.15) * 14 * s
    d.line([(cx - 42 * s, cy + 14 * s), (cx - 64 * s, cy + 44 * s + l_dy)], fill=INK, width=max(6, int(13 * s)))
    d.line([(cx - 42 * s, cy + 14 * s), (cx - 64 * s, cy + 44 * s + l_dy)], fill=shirt, width=max(3, int(7 * s)))
    d.ellipse([cx - 72 * s, cy + 36 * s + l_dy, cx - 54 * s, cy + 54 * s + l_dy], fill=skin, outline=INK, width=max(2, int(3 * s)))

    d.line([(cx + 42 * s, cy + 14 * s), (cx + 64 * s, cy + 44 * s + r_dy)], fill=INK, width=max(6, int(13 * s)))
    d.line([(cx + 42 * s, cy + 14 * s), (cx + 64 * s, cy + 44 * s + r_dy)], fill=shirt, width=max(3, int(7 * s)))
    d.ellipse([cx + 54 * s, cy + 36 * s + r_dy, cx + 72 * s, cy + 54 * s + r_dy], fill=skin, outline=INK, width=max(2, int(3 * s)))

    hy = cy - 58 * s
    if long_hair:
        d.rounded_rectangle([cx - 56 * s, hy - 34 * s, cx + 56 * s, hy + 68 * s], radius=int(30 * s), fill=hair, outline=INK, width=max(3, int(4 * s)))

    hr = 48 * s
    d.ellipse([cx - hr, hy - hr, cx + hr, hy + hr], fill=skin, outline=INK, width=max(3, int(4 * s)))
    d.chord([cx - hr - 2 * s, hy - hr - 4 * s, cx + hr + 2 * s, hy + hr * 0.45], start=185, end=355, fill=hair, outline=INK, width=max(3, int(4 * s)))

    ex_l, ex_r, ey = cx - 17 * s, cx + 17 * s, hy - 2 * s
    if blink:
        d.line([(ex_l - 8 * s, ey), (ex_l + 8 * s, ey)], fill=INK, width=max(3, int(3.5 * s)))
        d.line([(ex_r - 8 * s, ey), (ex_r + 8 * s, ey)], fill=INK, width=max(3, int(3.5 * s)))
    else:
        er = (9.5 if mood == "shocked" else 7.2) * s
        d.ellipse([ex_l - er, ey - er, ex_l + er, ey + er], fill=(255, 255, 255), outline=INK, width=max(2, int(2.5 * s)))
        d.ellipse([ex_r - er, ey - er, ex_r + er, ey + er], fill=(255, 255, 255), outline=INK, width=max(2, int(2.5 * s)))
        px_off = (3.5 * s) if mood == "thinking" else 0.0
        pr = 3.8 * s
        d.ellipse([ex_l - pr + px_off, ey - pr, ex_l + pr + px_off, ey + pr], fill=INK)
        d.ellipse([ex_r - pr + px_off, ey - pr, ex_r + pr + px_off, ey + pr], fill=INK)

    by = ey - 14 * s
    if mood == "angry":
        d.line([(ex_l - 9 * s, by - 4 * s), (ex_l + 9 * s, by + 4 * s)], fill=INK, width=max(3, int(4 * s)))
        d.line([(ex_r - 9 * s, by + 4 * s), (ex_r + 9 * s, by - 4 * s)], fill=INK, width=max(3, int(4 * s)))
    elif mood == "shocked":
        d.arc([ex_l - 10 * s, by - 10 * s, ex_l + 10 * s, by + 4 * s], 190, 350, fill=INK, width=max(3, int(3.5 * s)))
        d.arc([ex_r - 10 * s, by - 10 * s, ex_r + 10 * s, by + 4 * s], 190, 350, fill=INK, width=max(3, int(3.5 * s)))
    else:
        d.line([(ex_l - 8 * s, by), (ex_l + 8 * s, by)], fill=INK, width=max(2, int(3 * s)))
        d.line([(ex_r - 8 * s, by), (ex_r + 8 * s, by)], fill=INK, width=max(2, int(3 * s)))

    if glasses:
        gr = 14 * s
        d.ellipse([ex_l - gr, ey - gr, ex_l + gr, ey + gr], outline=INK, width=max(2, int(3.2 * s)))
        d.ellipse([ex_r - gr, ey - gr, ex_r + gr, ey + gr], outline=INK, width=max(2, int(3.2 * s)))
        d.line([(ex_l + gr, ey), (ex_r - gr, ey)], fill=INK, width=max(2, int(3 * s)))

    my = hy + 20 * s
    if mouth_open > 0.12:
        mh = (5.0 + 13.0 * min(1.0, mouth_open)) * s
        mw = (11.0 + 5.0 * min(1.0, mouth_open)) * s
        d.ellipse([cx - mw, my - mh * 0.45, cx + mw, my + mh * 0.65], fill=(153, 27, 27), outline=INK, width=max(2, int(3 * s)))
        d.chord([cx - mw * 0.65, my + mh * 0.05, cx + mw * 0.65, my + mh * 0.65], 0, 180, fill=(244, 63, 94))
    elif mood == "happy":
        d.arc([cx - 14 * s, my - 8 * s, cx + 14 * s, my + 12 * s], 10, 170, fill=INK, width=max(3, int(3.5 * s)))
    elif mood == "shocked":
        d.ellipse([cx - 8 * s, my - 6 * s, cx + 8 * s, my + 10 * s], fill=(153, 27, 27), outline=INK, width=max(2, int(3 * s)))
    else:
        d.line([(cx - 11 * s, my + 2 * s), (cx + 11 * s, my + 2 * s)], fill=INK, width=max(3, int(3.5 * s)))



_ART_CACHE = {}

_OVL_CACHE = {}
RES_DIR = Path(__file__).resolve().parent.parent / "resources"

def _pick_overlay(brand_id: str, bt: dict, beat_idx: int):
    bid = str(brand_id or "").lower()
    mood = str(bt.get("mood") or "").lower()
    world = str(bt.get("world") or "").lower()
    sfx = str(bt.get("sfx") or "").lower()
    if "cctv" in str(bt.get("callout") or "").lower() or world == "cctv_cam":
        name = "cctv_rec.png"
    elif "world_en" in bid:
        name = "blueprint_grid.png"
    elif "paisa" in bid:
        name = "breaking_alert.png" if beat_idx in (0, 5) else "evidence_stamp.png"
    elif "thriller" in bid:
        name = "noir_vignette.png" if beat_idx != 0 else "cctv_rec.png"
    elif "cinedecode" in bid:
        name = "film_grain.png"
    elif mood in ("shocked", "angry", "scared") or sfx == "boom" or beat_idx == 0:
        name = "speedlines.png"
    else:
        name = "noir_vignette.png"
    if name not in _OVL_CACHE:
        p = RES_DIR / "overlays" / name
        _OVL_CACHE[name] = Image.open(p).convert("RGBA") if p.exists() else None
    return _OVL_CACHE[name]


def _load_art_cached(art_path: str):
    if not art_path:
        return None
    if art_path in _ART_CACHE:
        return _ART_CACHE[art_path]
    try:
        p = Path(art_path)
        if not p.exists() or p.stat().st_size < 4000:
            _ART_CACHE[art_path] = None
            return None
        im = Image.open(p).convert("RGB")
        # Pre-fit to 1160x1180 cover so 30fps Ken Burns crop is ultra-fast
        tw, th = 1160, 1180
        iw, ih = im.size
        scale = max(tw / float(iw), th / float(ih))
        nw, nh = max(tw, int(round(iw * scale))), max(th, int(round(ih * scale)))
        im = im.resize((nw, nh), Image.Resampling.LANCZOS)
        left = (nw - tw) // 2
        top = (nh - th) // 2
        im = im.crop((left, top, left + tw, top + th))
        _ART_CACHE[art_path] = im
        return im
    except Exception:
        _ART_CACHE[art_path] = None
        return None


def _render_illustrated_stage(art_im, theme: dict, bt: dict, lt: float, bdur: float, rms: float, beat_idx: int) -> Image.Image:
    """Silky 30fps Ken Burns 2D Flat-Vector Illustration Stage + Crisp Callout + Live Lip-Sync Reactor."""
    sw, sh = 1000, 1020
    p = max(0.0, min(1.0, lt / max(0.25, bdur)))
    # Smooth alternating zoom-in / zoom-out + gentle pan
    zoom = (1.0 + 0.11 * p) if (beat_idx % 2 == 0) else (1.11 - 0.09 * p)
    cw = int(round(sw / zoom))
    ch = int(round(sh / zoom))
    iw, ih = art_im.size
    max_dx = max(0, iw - cw)
    max_dy = max(0, ih - ch)
    pan_dir = 1 if (beat_idx % 3 == 0) else (-1 if (beat_idx % 3 == 1) else 0)
    cx = int(max_dx * (0.5 + pan_dir * (p - 0.5) * 0.45))
    cy = int(max_dy * (0.46 + (p - 0.5) * 0.22))
    cx = max(0, min(max_dx, cx))
    cy = max(0, min(max_dy, cy))
    stage = art_im.crop((cx, cy, cx + cw, cy + ch)).resize((sw, sh), Image.Resampling.BILINEAR)

    # Subtle cinematic top & bottom dark gradient for crisp callout readability
    overlay = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for y in range(135):
        a = int(155 * (1.0 - y / 135.0) ** 1.3)
        od.line([(0, y), (sw, y)], fill=(8, 12, 22, a))
    for y in range(120):
        a = int(130 * (y / 120.0) ** 1.4)
        od.line([(0, sh - 120 + y), (sw, sh - 120 + y)], fill=(8, 12, 22, a))
    stage = Image.alpha_composite(stage.convert("RGBA"), overlay).convert("RGB")
    d = ImageDraw.Draw(stage)
    accent = theme["accent"]

    # Crisp story callout pill at top of stage (skip meta/empty callouts)
    callout = str(bt.get("callout") or "").strip()
    if callout and len(callout) >= 3:
        fc = _font(28, True)
        txt = callout[:34].upper()
        bb = d.textbbox((0, 0), txt, font=fc)
        pw = min(sw - 60, (bb[2] - bb[0]) + 48)
        d.rounded_rectangle([(sw - pw) / 2, 26, (sw + pw) / 2, 78], radius=26, fill=(14, 18, 28), outline=accent, width=3)
        _draw_centered_text(d, sw / 2, 52, txt, fc, (255, 255, 255))

    # Subtle live sound-reactive voice pulse ring in bottom-right corner
    pulse = int(6 + min(1.0, rms * 3.2) * 14)
    rx, ry = sw - 54, sh - 54
    d.ellipse([rx - 22 - pulse // 2, ry - 22 - pulse // 2, rx + 22 + pulse // 2, ry + 22 + pulse // 2], outline=accent, width=3)
    d.ellipse([rx - 18, ry - 18, rx + 18, ry + 18], fill=(15, 23, 42), outline=accent, width=2)
    # 3 tiny live equalizer bars inside badge
    for k, mult in enumerate((0.65, 1.0, 0.72)):
        bh = int(6 + min(1.0, rms * 3.5) * 16 * mult)
        bx = rx - 8 + k * 8
        d.rounded_rectangle([bx - 2, ry - bh // 2, bx + 2, ry + bh // 2], radius=2, fill=accent)

    return stage

def _render_stage(
    world: str,
    theme: dict,
    beat: dict,
    lt: float,
    dur: float,
    rms: float,
    cta_word: str,
) -> Image.Image:
    SW, SH = 1000, 1020
    img = Image.new("RGB", (SW, SH), (16, 22, 36))
    d = ImageDraw.Draw(img)
    accent = theme["accent"]
    accent_soft = theme["accent_soft"]
    cA = theme["cast_a"]
    cB = theme["cast_b"]
    mood = beat["mood"]
    raw_co = str(beat["callout"] or "").strip()
    if re.search(r"\b(re-?hook|twist beat|beat \d+|hook line)\b", raw_co, flags=re.I):
        raw_co = ""
    callout = raw_co or theme["tag"]
    spk = beat["speaker"]

    bob = math.sin(lt * 5.2) * 8.0
    blink = (lt % 3.4) > 3.26
    mouth_a = rms if spk != "speaker_b" else 0.0
    mouth_b = rms if spk == "speaker_b" else 0.0
    gest_a = lt * (8.0 if mouth_a > 0.15 else 2.2)
    gest_b = lt * (8.0 if mouth_b > 0.15 else 2.0)

    if world == "stat_impact":
        # Big Impact Number / Key Fact Reveal + Corner Reactor (NO center blocking!)
        d.rectangle([0, 0, SW, SH], fill=(12, 18, 30))
        for r in (190, 290, 390):
            d.ellipse([440 - r, 430 - r, 440 + r, 430 + r], outline=(24, 38, 58), width=3)
        # Animated arc gauge
        sweep = int(min(300, 40 + (lt / max(0.3, dur)) * 280))
        d.arc([180, 170, 700, 690], start=-90, end=-90 + sweep, fill=accent, width=18)
        # Big hero stat text
        big_txt = callout.upper()[:16]
        fsz = 78 if len(big_txt) <= 9 else (60 if len(big_txt) <= 13 else 48)
        _draw_centered_text(d, 440, 415, big_txt, _font(fsz, True), (250, 204, 21), stroke_w=4)
        # Sub-bar visual
        bar_w = int(min(620, 120 + (lt / max(0.3, dur)) * 500))
        d.rounded_rectangle([110, 770, 730, 815], radius=22, fill=(24, 35, 54))
        d.rounded_rectangle([110, 770, 110 + bar_w, 815], radius=22, fill=accent)
        # Character tucked in bottom-right corner reacting!
        _draw_character(d, 825, 795 + bob * 0.6, 1.45, cA, mood, mouth_a, blink, gest_a)

    elif world == "timeline_compare":
        # FULL-STAGE Visual Comparison / Before vs After (0 characters — pure clarity!)
        d.rectangle([0, 0, SW, SH], fill=(14, 18, 28))
        _draw_callout_pill(d, 500, 120, callout, accent)
        # Left card (Old / Myth / Trap)
        d.rounded_rectangle([65, 230, 465, 860], radius=30, fill=(45, 20, 28), outline=(239, 68, 68), width=6)
        _draw_centered_text(d, 265, 315, "MYTH / RISK", _font(30, True), (252, 165, 165))
        h1 = int(min(320, 80 + (lt / max(0.3, dur)) * 240))
        d.rounded_rectangle([185, 750 - h1, 345, 750], radius=16, fill=(239, 68, 68))
        _draw_centered_text(d, 265, 795, "X", _font(48, True), (252, 165, 165))
        # Animated center arrow
        ax = 485 + int(math.sin(lt * 6.0) * 8)
        d.polygon([(ax, 500), (ax + 48, 545), (ax, 590)], fill=(250, 204, 21))
        # Right card (Truth / Reality / Solution)
        d.rounded_rectangle([535, 230, 935, 860], radius=30, fill=(14, 42, 36), outline=accent, width=6)
        _draw_centered_text(d, 735, 315, "REALITY", _font(30, True), accent_soft)
        h2 = int(min(380, 120 + (lt / max(0.3, dur)) * 260))
        d.rounded_rectangle([655, 750 - h2, 815, 750], radius=16, fill=accent)
        _draw_centered_text(d, 735, 795, "OK", _font(42, True), accent_soft)

    elif world == "mechanism_diagram":
        # FULL-STAGE Animated Physics / Engineering Cutaway (0 characters — pure diagram!)
        d.rectangle([0, 0, SW, SH], fill=(10, 24, 42))
        for gx in range(80, SW, 80):
            d.line([(gx, 0), (gx, SH)], fill=(18, 46, 78), width=2)
        for gy in range(80, SH, 80):
            d.line([(0, gy), (SW, gy)], fill=(18, 46, 78), width=2)
        _draw_callout_pill(d, 500, 118, callout, accent)
        # Animated swaying counter-weight pendulum + interlocking gears!
        sway_a = math.sin(lt * 3.8) * 0.42
        px, py = 500, 240
        bx = px + math.sin(sway_a) * 320
        by = py + math.cos(sway_a) * 320
        d.line([(px, py), (bx, by)], fill=(148, 163, 184), width=12)
        d.ellipse([px - 22, py - 22, px + 22, py + 22], fill=accent_soft, outline=INK, width=4)
        # Golden counter-mass sphere
        d.ellipse([bx - 88, by - 88, bx + 88, by + 88], fill=(250, 204, 21), outline=INK, width=6)
        d.ellipse([bx - 56, by - 56, bx - 18, by - 18], fill=(254, 240, 138))
        # Side interlocking gears
        for gcx, gcy, gr, spd in ((210, 740, 105, 2.0), (790, 740, 105, -2.0)):
            d.ellipse([gcx - gr, gcy - gr, gcx + gr, gcy + gr], fill=(15, 38, 66), outline=accent, width=9)
            for k in range(8):
                a = lt * spd + k * (math.pi / 4)
                tx, ty = gcx + math.cos(a) * (gr + 10), gcy + math.sin(a) * (gr + 10)
                d.ellipse([tx - 15, ty - 15, tx + 15, ty + 15], fill=accent)
            d.ellipse([gcx - 30, gcy - 30, gcx + 30, gcy + 30], fill=(10, 24, 42), outline=accent_soft, width=4)
        # Hydraulic base bar
        d.rounded_rectangle([320, 815, 680, 885], radius=20, fill=(24, 52, 84), outline=accent, width=4)
        _draw_centered_text(d, 500, 850, "COUNTER FORCE ACTIVE", _font(26, True), accent_soft)

    elif world == "spotlight_closeup":
        # DRAMATIC ZOOMED CLOSE-UP REACTION WITH ANIME SPEED LINES!
        d.rectangle([0, 0, SW, SH], fill=(22, 16, 36))
        # Radial speed lines
        for k in range(24):
            a = (k / 24.0) * 2 * math.pi + lt * 0.6
            x1, y1 = 500 + math.cos(a) * 260, 560 + math.sin(a) * 260
            x2, y2 = 500 + math.cos(a) * 720, 560 + math.sin(a) * 720
            d.line([(x1, y1), (x2, y2)], fill=accent if k % 2 == 0 else (45, 36, 72), width=5)
        d.ellipse([180, 240, 820, 880], fill=(30, 24, 48))
        _draw_callout_pill(d, 500, 125, callout, (250, 204, 21))
        # Big close-up expressive character!
        _draw_character(d, 500, 740 + bob * 1.1, 2.75, cA if spk != "speaker_b" else cB, mood, rms, blink, lt * 9.0)

    elif world == "phone_alert":
        d.rectangle([0, 0, SW, SH], fill=(15, 23, 42))
        d.ellipse([480, 120, 960, 600], fill=(24, 38, 66))
        px1, py1, px2, py2 = 430, 110, 890, 910
        d.rounded_rectangle([px1, py1, px2, py2], radius=54, fill=(30, 41, 59), outline=(148, 163, 184), width=8)
        d.rounded_rectangle([px1 + 22, py1 + 26, px2 - 22, py2 - 26], radius=38, fill=(15, 23, 42))
        _draw_centered_text(d, 660, 245, "09:41", _font(74, True), (255, 255, 255))
        pulse = int(abs(math.sin(lt * 7.0)) * 4)
        d.rounded_rectangle([475 - pulse, 340 - pulse, 845 + pulse, 525 + pulse], radius=26, fill=(127, 29, 29), outline=(239, 68, 68), width=5)
        d.ellipse([505, 372, 535, 402], fill=(239, 68, 68))
        d.text((550, 372), "LIVE ALERT", font=_font(24, True), fill=(254, 202, 202))
        _draw_centered_text(d, 660, 455, callout[:20], _font(32, True), (255, 255, 255))
        d.rounded_rectangle([490, 575, 830, 665], radius=24, fill=accent)
        _draw_centered_text(d, 660, 620, "CHECK NOW", _font(28, True), (15, 23, 42))
        _draw_character(d, 235, 725 + bob, 1.80, cA, mood, mouth_a, blink, gest_a)

    elif world == "cozy_room":
        d.rectangle([0, 0, SW, 720], fill=(201, 155, 108))
        d.rectangle([0, 720, SW, SH], fill=(138, 90, 43))
        d.line([(0, 720), (SW, 720)], fill=INK, width=5)
        d.rounded_rectangle([70, 120, 410, 390], radius=14, fill=(234, 88, 12), outline=INK, width=6)
        d.ellipse([190, 210, 290, 310], fill=(254, 240, 138))
        d.line([(240, 120), (240, 390)], fill=INK, width=6)
        d.line([(70, 255), (410, 255)], fill=INK, width=6)
        d.line([(145, 510), (145, 725)], fill=INK, width=8)
        d.polygon([(95, 515), (195, 515), (175, 435), (115, 435)], fill=(253, 224, 71), outline=INK)
        d.rounded_rectangle([410, 580, 610, 725], radius=18, fill=(226, 207, 181), outline=INK, width=5)
        d.rounded_rectangle([770, 280, 960, 725], radius=10, fill=(120, 79, 52), outline=INK, width=5)
        _draw_callout_pill(d, 500, 165, callout, accent)
        _draw_character(d, 300, 685 + bob, 1.78, cA, mood, mouth_a, blink, gest_a)
        _draw_character(d, 715, 695 - bob * 0.7, 1.72, cB, "neutral" if spk != "speaker_b" else mood, mouth_b, blink, gest_b)

    elif world == "bank_vault":
        d.rectangle([0, 0, SW, 730], fill=(7, 46, 36))
        d.rectangle([0, 730, SW, SH], fill=(4, 28, 22))
        vcx, vcy, vr = 500, 435, 245
        d.ellipse([vcx - vr, vcy - vr, vcx + vr, vcy + vr], fill=(14, 78, 61), outline=accent, width=12)
        ang = lt * 1.6
        for k in range(4):
            a = ang + k * (math.pi / 2)
            d.line([(vcx, vcy), (vcx + math.cos(a) * 135, vcy + math.sin(a) * 135)], fill=accent_soft, width=14)
        d.ellipse([vcx - 36, vcy - 36, vcx + 36, vcy + 36], fill=accent, outline=INK, width=5)
        for cx_c, phase in ((165, 0.0), (835, 1.8)):
            cy_c = 280 + math.sin(lt * 4.0 + phase) * 26
            d.ellipse([cx_c - 48, cy_c - 48, cx_c + 48, cy_c + 48], fill=(250, 204, 21), outline=INK, width=5)
            _draw_centered_text(d, cx_c, cy_c, "Rs", _font(36, True), INK)
        _draw_callout_pill(d, 500, 115, callout, accent)
        _draw_character(d, 230, 755 + bob, 1.65, cA, mood, mouth_a, blink, gest_a)

    elif world == "mystery_desk":
        d.rectangle([0, 0, SW, SH], fill=(38, 28, 22))
        d.rounded_rectangle([75, 190, 925, 845], radius=24, fill=(231, 211, 179), outline=INK, width=6)
        d.line([(500, 190), (500, 845)], fill=(180, 154, 118), width=5)
        d.rectangle([125, 250, 455, 645], fill=(255, 255, 255), outline=INK, width=5)
        d.rectangle([148, 275, 432, 555], fill=(203, 213, 225), outline=INK, width=3)
        _draw_character(d, 290, 445, 1.15, cA, mood, mouth_a, blink, gest_a)
        _draw_centered_text(d, 290, 598, "KEY CLUE", _font(30, True), INK)
        d.text((545, 260), "EVIDENCE", font=_font(26, True), fill=(185, 28, 28))
        md_co = callout[:18].upper()
        md_fsz = 32 if len(md_co) <= 13 else (26 if len(md_co) <= 16 else 23)
        d.text((545, 322), md_co, font=_font(md_fsz, True), fill=INK)
        for ly in (395, 445, 495):
            d.rounded_rectangle([545, ly, 865, ly + 18], radius=9, fill=(180, 154, 118))
        d.rounded_rectangle([545, 575, 845, 665], radius=14, outline=(220, 38, 38), width=6)
        _draw_centered_text(d, 695, 620, "PROVEN!", _font(40, True), (220, 38, 38))
        mx = 655 + math.sin(lt * 3.0) * 65
        my = 555 + math.cos(lt * 2.4) * 38
        d.line([(mx + 62, my + 62), (mx + 145, my + 145)], fill=INK, width=20)
        d.ellipse([mx - 90, my - 90, mx + 90, my + 90], outline=INK, width=12)
        d.ellipse([mx - 78, my - 78, mx + 78, my + 78], outline=(56, 189, 248), width=4)

    elif world == "anime_clash":
        d.polygon([(0, 0), (540, 0), (460, SH), (0, SH)], fill=(109, 40, 217))
        d.polygon([(540, 0), (SW, 0), (SW, SH), (460, SH)], fill=(190, 18, 60))
        bolt = [(540, 0), (475, 330), (565, 360), (455, 690), (535, 720), (460, SH)]
        d.line(bolt, fill=(250, 204, 21), width=16)
        pulse = int(math.sin(lt * 9.0) * 6)
        d.ellipse([415 - pulse, 425 - pulse, 585 + pulse, 595 + pulse], fill=(15, 23, 42), outline=(250, 204, 21), width=10)
        _draw_centered_text(d, 500, 510, "VS", _font(64, True), (250, 204, 21))
        _draw_callout_pill(d, 500, 120, callout, (250, 204, 21))
        _draw_character(d, 250, 690 + bob, 1.85, cA, mood, mouth_a, blink, gest_a)
        _draw_character(d, 750, 690 - bob, 1.85, cB, "angry", mouth_b, blink, gest_b)

    elif world == "city_street":
        d.rectangle([0, 0, SW, 700], fill=(30, 41, 72))
        d.rectangle([0, 700, SW, SH], fill=(30, 41, 59))
        cx_cl = int((lt * 55) % 1150) - 120
        d.rounded_rectangle([cx_cl, 110, cx_cl + 210, 165], radius=28, fill=(51, 65, 99))
        for bx, bw, bh in ((40, 175, 420), (245, 210, 500), (490, 190, 390), (710, 240, 470)):
            d.rectangle([bx, 700 - bh, bx + bw, 700], fill=(15, 23, 42), outline=INK, width=4)
            for wy in range(700 - bh + 35, 670, 55):
                for wx in range(bx + 26, bx + bw - 35, 48):
                    d.rectangle([wx, wy, wx + 24, wy + 30], fill=(250, 204, 21) if (wx + wy) % 3 != 0 else (51, 65, 85))
        for rx in range(40, 980, 150):
            dx = (rx - int(lt * 120)) % 1050 - 50
            d.rounded_rectangle([dx, 845, dx + 85, 865], radius=8, fill=(250, 204, 21))
        _draw_callout_pill(d, 500, 130, callout, accent)
        _draw_character(d, 740, 735 + bob, 1.65, cA, mood, mouth_a, blink, gest_a)

    elif world == "night_forest":
        d.rectangle([0, 0, SW, SH], fill=(8, 13, 24))
        d.ellipse([720, 95, 870, 245], fill=(226, 232, 240))
        for tx in (90, 230, 380, 620, 780, 920):
            d.polygon([(tx, 340), (tx - 95, 760), (tx + 95, 760)], fill=(15, 32, 39), outline=INK)
        d.rectangle([0, 740, SW, SH], fill=(12, 22, 30))
        sway = math.sin(lt * 2.5) * 180
        d.polygon([(500, 420), (260 + sway, 950), (740 + sway, 950)], fill=(45, 55, 38))
        _draw_callout_pill(d, 500, 130, callout, (239, 68, 68))
        _draw_character(d, 310, 745 + bob, 1.75, cA, mood, mouth_a, blink, gest_a)

    elif world == "campus_library":
        d.rectangle([0, 0, SW, 730], fill=(66, 38, 28))
        d.rectangle([0, 730, SW, SH], fill=(92, 56, 38))
        for sy in (220, 360, 500):
            d.rectangle([60, sy, 940, sy + 20], fill=(45, 24, 18))
            colors = [(244, 63, 94), (59, 130, 246), (245, 158, 11), (16, 185, 129), (168, 85, 247)]
            for idx_b, bx in enumerate(range(85, 890, 48)):
                bh_b = 75 + (idx_b % 3) * 14
                d.rectangle([bx, sy - bh_b, bx + 36, sy], fill=colors[idx_b % len(colors)], outline=INK, width=2)
        _draw_callout_pill(d, 500, 125, callout, accent)
        _draw_character(d, 315, 705 + bob, 1.78, cA, mood, mouth_a, blink, gest_a)
        _draw_character(d, 695, 705 - bob * 0.7, 1.75, cB, "happy" if spk != "speaker_b" else mood, mouth_b, blink, gest_b)

    elif world == "world_map":
        d.rectangle([0, 0, SW, SH], fill=(8, 20, 38))
        for gx in range(100, SW, 100):
            d.line([(gx, 0), (gx, SH)], fill=(18, 42, 74), width=2)
        for gy in range(100, SH, 100):
            d.line([(0, gy), (SW, gy)], fill=(18, 42, 74), width=2)
        for r in (140, 240, 340):
            d.ellipse([500 - r, 500 - r, 500 + r, 500 + r], outline=accent, width=3)
        ra = lt * 2.2
        d.line([(500, 500), (500 + math.cos(ra) * 340, 500 + math.sin(ra) * 340)], fill=accent_soft, width=6)
        pr = 14 + int(abs(math.sin(lt * 6)) * 10)
        for hx, hy in ((330, 420), (680, 450), (520, 600)):
            d.ellipse([hx - pr, hy - pr, hx + pr, hy + pr], outline=(250, 204, 21), width=4)
            d.ellipse([hx - 10, hy - 10, hx + 10, hy + 10], fill=(239, 68, 68))
        _draw_callout_pill(d, 500, 125, callout, accent)

    elif world == "news_studio":
        d.rectangle([0, 0, SW, SH], fill=(15, 23, 42))
        d.rounded_rectangle([80, 110, 920, 188], radius=18, fill=(220, 38, 38))
        _draw_centered_text(d, 500, 149, "LIVE  |  SPECIAL REPORT", _font(34, True), (255, 255, 255))
        _draw_centered_text(d, 500, 300, callout[:22].upper(), _font(50, True), (250, 204, 21))
        _draw_character(d, 500, 735 + bob, 1.85, cA, mood, mouth_a, blink, gest_a)
        d.rounded_rectangle([110, 790, 890, 935], radius=24, fill=(30, 41, 59), outline=accent, width=6)
        _draw_centered_text(d, 500, 862, theme["tag"], _font(38, True), (255, 255, 255))

    else:
        # cta_comment — dynamically types the EXACT script choice!
        d.rectangle([0, 0, SW, SH], fill=(18, 16, 29))
        d.ellipse([180, 40, 820, 680], fill=(28, 36, 46))
        _draw_character(d, 500, 395 + bob, 1.65, cA, "happy", mouth_a, blink, gest_a)
        _draw_centered_text(d, 500, 565, "COMMENT BELOW", _font(36, True), (203, 213, 225))
        _draw_centered_text(d, 500, 650, cta_word[:22], _font(58 if len(cta_word) <= 15 else 46, True), (250, 204, 21))
        kw = cta_word[:20]
        typed_len = min(len(kw), int(max(0.0, lt - 0.20) / 0.11))
        typed = kw[:typed_len] + ("|" if typed_len < len(kw) else "")
        d.rounded_rectangle([90, 715, 910, 818], radius=50, fill=(15, 23, 42), outline=accent, width=5)
        d.text((140, 745), typed, font=_font(38, True), fill=(255, 255, 255))
        d.ellipse([815, 728, 891, 804], fill=accent)
        _draw_centered_text(d, 853, 766, ">", _font(44, True), (15, 23, 42))
        if typed_len >= len(kw):
            d.rounded_rectangle([265, 855, 735, 930], radius=36, fill=(16, 185, 129))
            _draw_centered_text(d, 500, 892, "VOTE RECORDED", _font(32, True), (2, 44, 34))

    return img


def _draw_karaoke_captions(d: ImageDraw.ImageDraw, text: str, progress: float, accent: tuple):
    words = [w for w in str(text or "").split() if w]
    if not words:
        return
    active_i = min(len(words) - 1, int(max(0.0, min(0.999, progress)) * len(words)))
    chunk_idx = active_i // 4
    chunk = words[chunk_idx * 4 : chunk_idx * 4 + 4]
    local_active = active_i - chunk_idx * 4

    f = _font(48, True)
    gap = 18
    widths = []
    for w in chunk:
        bb = d.textbbox((0, 0), w, font=f)
        widths.append(bb[2] - bb[0])
    total_w = sum(widths) + gap * (len(chunk) - 1)
    if total_w > 940 and len(chunk) > 2:
        lines = [(chunk[:2], widths[:2], 0), (chunk[2:], widths[2:], 2)]
        ys = [1565, 1645]
    else:
        lines = [(chunk, widths, 0)]
        ys = [1600]

    for (ln_words, ln_ws, base_i), cy in zip(lines, ys):
        lw = sum(ln_ws) + gap * (len(ln_words) - 1)
        x = (W - lw) / 2.0
        for j, (word, ww) in enumerate(zip(ln_words, ln_ws)):
            is_act = (base_i + j) == local_active
            if is_act:
                d.rounded_rectangle([x - 14, cy - 34, x + ww + 14, cy + 36], radius=14, fill=accent)
                d.text((x, cy - 26), word, font=f, fill=(10, 14, 24))
            else:
                d.text((x, cy - 26), word, font=f, fill=(255, 255, 255), stroke_width=4, stroke_fill=(0, 0, 0))
            x += ww + gap


def _build_bg_canvas(bg_top: tuple, bg_bot: tuple) -> Image.Image:
    y = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    r = (bg_top[0] * (1 - y) + bg_bot[0] * y).astype(np.uint8)
    g = (bg_top[1] * (1 - y) + bg_bot[1] * y).astype(np.uint8)
    b = (bg_top[2] * (1 - y) + bg_bot[2] * y).astype(np.uint8)
    arr = np.broadcast_to(np.stack([r, g, b], axis=2), (H, W, 3)).copy()
    return Image.fromarray(arr, mode="RGB")


def render_svg_cartoon_video(
    brand: dict,
    plan: dict,
    beats: list,
    wav_paths: list,
    work_dir: Path,
    out_mp4: Path,
) -> float:
    style = str(brand.get("motion_style") or "what_if_host").strip()
    if style not in BRAND_THEMES:
        style = "what_if_host"
    theme = BRAND_THEMES[style]
    accent = theme["accent"]

    envelopes, durs, starts = [], [], []
    t_cur = 0.0
    for wp in wav_paths:
        env, dur = load_wav_envelope(Path(wp), fps=FPS)
        envelopes.append(env)
        durs.append(dur)
        starts.append(t_cur)
        t_cur += dur
    total_dur = max(1.0, t_cur)

    v_list = work_dir / "voice_concat.txt"
    v_list.write_text("\n".join(f"file '{Path(wp).resolve()}'" for wp in wav_paths), encoding="utf-8")
    voice_full = work_dir / "voice_full.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(v_list),
         "-c:a", "pcm_s16le", "-ar", str(SR), "-ac", "1", str(voice_full)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    bgm_bed = work_dir / "studio_bgm_sfx.wav"
    _build_bgm_sfx(total_dur, starts, beats, style, voice_full, bgm_bed)

    mixed_audio = work_dir / "final_audio.m4a"
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(voice_full), "-i", str(bgm_bed),
            "-filter_complex",
            "[0:a]loudnorm=I=-14:TP=-1.5:LRA=8[v];[1:a]volume=0.90[b];[v][b]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]",
            "-map", "[a]", "-c:a", "aac", "-b:a", "160k", "-ar", str(SR), str(mixed_audio),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    norm_beats = []
    prev_world = ""
    n_b = len(beats)
    for idx, bt in enumerate(beats):
        w = _infer_world(bt, idx, n_b, prev_world, theme)
        prev_world = w
        mood = _infer_mood(bt, idx, n_b)
        norm_beats.append({
            "narration": str(bt.get("narration") or "").strip(),
            "callout": str(bt.get("callout") or "").strip(),
            "speaker": str(bt.get("speaker") or "speaker_a").strip(),
            "sfx": str(bt.get("sfx") or "").strip(),
            "choice_a": str(bt.get("choice_a") or "").strip(),
            "choice_b": str(bt.get("choice_b") or "").strip(),
            "art_path": str(bt.get("art_path") or "").strip(),
            "brand_id": str(brand.get("id") or ""),
            "world": w,
            "mood": mood,
            "badge": f"{theme['tag']} · SCENE {idx + 1}/{n_b}",
        })

    cta_word = _extract_cta_keyword(plan, norm_beats, theme)
    title = str(plan.get("hook_title") or plan.get("title") or plan.get("topic") or theme["tag"]).strip()
    twist_idx = max(1, int(n_b * 0.60))

    _ART_CACHE.clear()
    bg_base = _build_bg_canvas(theme["bg_top"], theme["bg_bot"])
    ff = subprocess.Popen(
        [
            "ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
            "-i", str(mixed_audio),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-c:a", "copy",
            str(out_mp4),
        ],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )

    total_frames = max(1, int(round(total_dur * FPS)))
    for f_idx in range(total_frames):
        t_sec = f_idx / float(FPS)
        b_idx = n_b - 1
        for i in range(n_b):
            if t_sec < starts[i] + durs[i]:
                b_idx = i
                break
        lt = max(0.0, t_sec - starts[b_idx])
        bdur = max(0.2, durs[b_idx])
        env = envelopes[b_idx]
        rms = float(env[min(len(env) - 1, int(lt * FPS))]) if len(env) else 0.0
        bt = norm_beats[b_idx]

        frame = bg_base.copy()
        d = ImageDraw.Draw(frame)

        badge = bt["badge"]
        fb = _font(24, True)
        bbb = d.textbbox((0, 0), badge, font=fb)
        bw = (bbb[2] - bbb[0]) + 54
        d.rounded_rectangle([(W - bw) / 2, 72, (W + bw) / 2, 122], radius=25, fill=(18, 28, 36), outline=accent, width=3)
        _draw_centered_text(d, W / 2, 97, badge, fb, theme["accent_soft"])

        _draw_fitted_title(d, title)

        art_im = _load_art_cached(bt.get("art_path", "")) if bt["world"] != "cta_comment" else None
        if art_im is not None:
            stage = _render_illustrated_stage(art_im, theme, bt, lt, bdur, rms, b_idx)
        else:
            stage = _render_stage(bt["world"], theme, bt, lt, bdur, rms, cta_word)
        sx, sy = 40, 265
        if lt < 0.16 and b_idx > 0:
            ease = (1.0 - lt / 0.16) ** 2
            sx += int(ease * (140 if b_idx % 2 == 0 else -140))
        if (bt["sfx"] == "boom" or b_idx == twist_idx) and lt < 0.24:
            amp = (1.0 - lt / 0.24) * 14.0
            sx += int(math.sin(lt * 75.0) * amp)
            sy += int(math.cos(lt * 65.0) * amp * 0.7)

        d.rounded_rectangle([sx - 4, sy - 4, sx + 1004, sy + 1024], radius=28, outline=accent, width=5)
        frame.paste(stage, (sx, sy))

        if b_idx == twist_idx and lt < 0.08:
            alpha = 0.28 * (1.0 - lt / 0.08)
            frame = Image.blend(frame, Image.new("RGB", (W, H), (255, 255, 255)), alpha)
            d = ImageDraw.Draw(frame)

        _draw_karaoke_captions(d, bt["narration"], lt / bdur, accent)

        tp = max(0.0, min(1.0, t_sec / max(0.1, total_dur)))
        d.rounded_rectangle([70, 1780, W - 70, 1794], radius=7, fill=(30, 41, 59))
        d.rounded_rectangle([70, 1780, 70 + int((W - 140) * tp), 1794], radius=7, fill=accent)

        ff.stdin.write(frame.tobytes())

    ff.stdin.close()
    err = ff.stderr.read().decode("utf-8", errors="ignore") if ff.stderr else ""
    ret = ff.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg v7.2 Zero-Browser 2D render failed ({ret}): {err[-350:]}")

    return round(total_dur, 2)
