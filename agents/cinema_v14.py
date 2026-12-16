"""
AIRA Studio OS v14.0 — Full-Screen 2D Illustrated Cinema Engine (Zero-Budget Max Potential)
- 100% Full-Screen 2D Graphic-Novel Scenes (ZERO procedural MS-Paint faces, ZERO black screens)
- Strict Black-Frame & Corrupt-Image Pixel Validator (mean > 16, std > 14)
- 2-Tier Hybrid Image Engine: Live Free Providers + Automatic HF 2D Scene Vault Cache & Fallback
- 12 Rotating Visual & Editing Formats (Story-Driven, Anti-Repetition, Monetization Safe)
- 5 Procedural Cinema BGM Moods + Optional HF Vault Royalty-Free MP3 Loader + Broadcast Sidechain Ducking
- Precision Beat-Synced Procedural SFX + Whip-Pan Motion Blur + Camera Shake + Auto-Fit Karaoke Captions
"""

import os
import re
import math
import time
import wave
import random
import hashlib
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

def _vault_is_enabled(vault: Any) -> bool:
    if vault is None:
        return False
    en = getattr(vault, "enabled", False)
    return bool(en() if callable(en) else en)


import cv2
import numpy as np
from scipy.signal import butter, filtfilt
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
FPS = 30
SR = 48000

ALL_12_FORMATS = (
    "hook_stamp",
    "split_horizontal",
    "split_vertical",
    "process_path",
    "rolling_counter",
    "pillar_cards",
    "growth_chart",
    "evidence_zoom",
    "timeline_scrubber",
    "dilemma_fork",
    "book_spotlight",
    "xray_callout",
)

# ---------------------------------------------------------------------------
# FONT RESOLUTION (Works on both Sandbox & GitHub Actions Ubuntu Runners)
# ---------------------------------------------------------------------------
def _find_font(candidates: List[str], fallback: str = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf") -> str:
    for p in candidates:
        if p and os.path.exists(p):
            return p
    return fallback


FONT_CAPTION = _find_font([
    "/usr/share/fonts/truetype/remy-style-packs/ArchivoBlack-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
])
FONT_IMPACT = _find_font([
    "/usr/share/fonts/truetype/remy-style-packs/Anton-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansCondensed-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
])
FONT_UI = _find_font([
    "/usr/share/fonts/truetype/remy-style-packs/DMSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
])


def _load_font(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, max(12, int(size)))
    except Exception:
        return ImageFont.load_default()


def _hex_to_rgb(hex_str: str, default=(255, 212, 59)) -> Tuple[int, int, int]:
    s = str(hex_str or "").strip().lstrip("#")
    if len(s) == 6:
        try:
            return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
        except Exception:
            pass
    return default


def _strip_emoji(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"[\U00010000-\U0010ffff]", "", s)
    s = s.replace("₹", "Rs. ")
    s = re.sub(r"\s+", " ", s).strip()
    return s


# ---------------------------------------------------------------------------
# STRICT BLACK-FRAME / CORRUPT-IMAGE VALIDATOR
# ---------------------------------------------------------------------------
def is_valid_cinema_image(img: Optional[Image.Image]) -> bool:
    if img is None:
        return False
    try:
        w, h = img.size
        if w < 320 or h < 320:
            return False
        arr = np.asarray(img.convert("RGB"), dtype=np.float32)
        gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
        mean_luma = float(np.mean(gray))
        std_luma = float(np.std(gray))
        # Reject solid black, near-black, pure white, or flat error banners
        if mean_luma < 16.0 or mean_luma > 246.0 or std_luma < 14.0:
            return False
        # Also verify center 60% isn't completely black
        cy0, cy1 = int(h * 0.2), int(h * 0.8)
        cx0, cx1 = int(w * 0.2), int(w * 0.8)
        c_mean = float(np.mean(gray[cy0:cy1, cx0:cx1]))
        if c_mean < 14.0:
            return False
        return True
    except Exception:
        return False


def make_cinema_gradient_fallback(accent: Tuple[int, int, int], seed: int = 1) -> np.ndarray:
    """Rich atmospheric multi-stop cinema backdrop — guaranteed NEVER black even offline."""
    rng = np.random.default_rng(seed)
    y = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    r_c = np.sqrt((x - 0.5) ** 2 + (y - 0.35) ** 2)
    glow = np.clip(1.0 - r_c * 1.25, 0.0, 1.0) ** 1.8

    base = np.zeros((H, W, 3), dtype=np.float32)
    base[:, :, 0] = 16 + 24 * (1 - y) + accent[0] * 0.32 * glow
    base[:, :, 1] = 22 + 28 * (1 - y) + accent[1] * 0.32 * glow
    base[:, :, 2] = 36 + 38 * (1 - y) + accent[2] * 0.32 * glow

    # Subtle diagonal volumetric light bands
    diag = np.sin((x * 4.5 + y * 2.2) * np.pi) * 0.5 + 0.5
    base += (diag[:, :, None] ** 3) * np.array(accent, dtype=np.float32) * 0.10
    noise = rng.normal(0, 2.2, (H, W, 3)).astype(np.float32)
    return np.clip(base + noise, 0, 255).astype(np.uint8)


def _crop_clean_rgb(img: Image.Image) -> np.ndarray:
    im = img.convert("RGB")
    iw, ih = im.size
    # Trim 3% right/bottom edge to remove any tiny provider corner marks cleanly
    im = im.crop((0, 0, int(iw * 0.97), int(ih * 0.97)))
    return np.asarray(im, dtype=np.uint8)


# ---------------------------------------------------------------------------
# 2-TIER HYBRID IMAGE ENGINE (Live Free APIs + HF 2D Scene Vault Cache)
# ---------------------------------------------------------------------------
def _fetch_or_generate_scene(
    prompt: str,
    art_style: str,
    aspect: str,
    out_path: Path,
    gen_fn: Any,
    fallback_order: List[str],
    seed: int,
    vault: Any,
    brand_id: str,
    accent: Tuple[int, int, int],
    prefer_vault: bool = False,
) -> Tuple[np.ndarray, str]:
    """
    Returns (rgb_numpy_array, source_tag).
    Guaranteed to return a bright, validated cinema frame (ZERO black screens).
    """
    full_prompt = (
        f"{art_style}. {prompt}. "
        "Clean sharp 2D anime graphic-novel illustration, rich cinematic lighting, "
        "expressive depth, no text, no readable words, no logos, no watermark."
    )

    def _try_vault() -> Optional[np.ndarray]:
        if not _vault_is_enabled(vault):
            return None
        try:
            manifest = vault.load_manifest()
            scenes_zone = manifest.get("zones", {}).get("scenes_2d", {})
            pool = list(scenes_zone.get(brand_id, [])) + list(scenes_zone.get("shared", []))
            if not pool:
                return None
            q_words = set(re.findall(r"[a-z0-9]{3,}", prompt.lower()))
            scored = []
            for item in pool:
                itags = set(str(t).lower() for t in item.get("tags", []))
                score = len(q_words & itags)
                scored.append((score, random.random(), item))
            scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
            for _, _, cand in scored[:3]:
                vp = cand.get("vault_path")
                if not vp:
                    continue
                local_p = vault.download_asset(vp)
                if local_p and local_p.exists():
                    im = Image.open(local_p)
                    if is_valid_cinema_image(im):
                        return _crop_clean_rgb(im)
        except Exception as exc:
            print(f"[v14 Vault Fallback Warn] {str(exc)[:80]}")
        return None

    if prefer_vault:
        v_arr = _try_vault()
        if v_arr is not None:
            return v_arr, "hf_vault"

    if gen_fn is not None:
        try:
            prov = gen_fn(
                prompt=full_prompt,
                out_path=out_path,
                fallback_order=fallback_order,
                seed=seed,
                art_style=art_style,
                aspect=aspect,
            )
            if prov and out_path.exists() and out_path.stat().st_size > 4000:
                im = Image.open(out_path)
                if is_valid_cinema_image(im):
                    # Auto-cache clean 2D scenes into HF Vault staging!
                    if _vault_is_enabled(vault):
                        try:
                            h_id = hashlib.md5(f"{brand_id}:{prompt}:{seed}".encode()).hexdigest()[:12]
                            v_rel = f"scenes_2d/{brand_id}/{h_id}.jpg"
                            if not vault.has_entry("scenes_2d", brand_id, h_id):
                                stage_dir = getattr(vault, "staging_dir", None)
                                if stage_dir:
                                    dst = Path(stage_dir) / v_rel
                                    dst.parent.mkdir(parents=True, exist_ok=True)
                                    im.convert("RGB").save(dst, "JPEG", quality=90)
                                    tags = list(set(re.findall(r"[a-z0-9]{3,}", prompt.lower())))[:10]
                                    vault.register_entry("scenes_2d", brand_id, {
                                        "id": h_id,
                                        "vault_path": v_rel,
                                        "tags": tags,
                                        "aspect": aspect,
                                        "provider": str(prov),
                                    })
                        except Exception:
                            pass
                    return _crop_clean_rgb(im), f"live:{prov}"
                else:
                    print(f"[v14 Validator] Rejected dark/corrupt frame from {prov} for '{prompt[:40]}'")
        except Exception as exc:
            print(f"[v14 Live Gen Warn] {str(exc)[:90]}")

    # Tier 2: Curated HF 2D Scene Vault
    v_arr = _try_vault()
    if v_arr is not None:
        return v_arr, "hf_vault"

    # Tier 3: Never-Black Cinema Atmospheric Backdrop
    return make_cinema_gradient_fallback(accent, seed=seed), "cinema_backdrop"


# ---------------------------------------------------------------------------
# AUDIO MASTERING + 5 PROCEDURAL CINEMA BGM MOODS + VAULT MP3 + SFX ENGINE
# ---------------------------------------------------------------------------
def _master_voice_segment(in_wav: Path, out_wav: Path, tempo: float = 1.10) -> np.ndarray:
    af = (
        f"silenceremove=start_periods=1:start_duration=0.02:start_threshold=-42dB:"
        f"stop_periods=-1:stop_duration=0.25:stop_threshold=-42dB,"
        f"atempo={tempo:.2f},"
        f"highpass=f=85,"
        f"equalizer=f=2800:t=q:w=1.4:g=2.6,"
        f"equalizer=f=180:t=q:w=1.2:g=1.6,"
        f"acompressor=threshold=-16dB:ratio=3.0:attack=8:release=110:makeup=2.2,"
        f"alimiter=limit=0.92"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(in_wav), "-af", af, "-ar", str(SR), "-ac", "1", str(out_wav)],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with wave.open(str(out_wav), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    nz = np.where(np.abs(arr) > 0.012)[0]
    if len(nz) > 0:
        s = max(0, nz[0] - int(0.03 * SR))
        e = min(len(arr), nz[-1] + int(0.05 * SR))
        arr = arr[s:e]
    return arr if len(arr) > int(0.2 * SR) else np.zeros(int(1.2 * SR), dtype=np.float32)


def _synth_sub_boom(dur: float = 1.0) -> np.ndarray:
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    freq = 125.0 * np.exp(-t * 4.8) + 34.0
    phase = 2 * np.pi * np.cumsum(freq) / SR
    env = np.exp(-t * 3.2) * np.minimum(1.0, t / 0.008)
    sub = np.sin(phase) * env * 0.85
    punch = np.random.randn(len(t)) * np.exp(-t * 38.0) * 0.32
    b, a = butter(2, 420 / (SR / 2), btype="low")
    punch = filtfilt(b, a, punch)
    sig = np.tanh((sub + punch) * 1.35) * 0.85
    return np.stack([sig, sig], axis=1).astype(np.float32)


def _synth_whip_whoosh(dur: float = 0.32, pan_dir: float = 1.0) -> np.ndarray:
    n = int(SR * dur)
    t = np.linspace(0, dur, n, endpoint=False)
    noise = np.random.randn(n)
    b1, a1 = butter(2, [350 / (SR / 2), 2600 / (SR / 2)], btype="band")
    b2, a2 = butter(2, [120 / (SR / 2), 700 / (SR / 2)], btype="band")
    env = np.sin(np.pi * (t / dur)) ** 1.6
    sig = (filtfilt(b1, a1, noise) * 0.55 + filtfilt(b2, a2, noise) * 0.45) * env * 1.25
    pan = np.linspace(0.25, 0.75, n) if pan_dir > 0 else np.linspace(0.75, 0.25, n)
    return np.stack([sig * np.cos(pan * np.pi / 2), sig * np.sin(pan * np.pi / 2)], axis=1).astype(np.float32)


def _synth_chaching(dur: float = 0.60) -> np.ndarray:
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    bell = np.zeros_like(t)
    for i, f in enumerate((1568.0, 2093.0, 3136.0, 4186.0)):
        bell += np.sin(2 * np.pi * f * t) * np.exp(-t * (5.5 + i * 2.2)) * (0.34 / (i + 1))
    click = np.random.randn(len(t)) * np.exp(-t * 90.0) * 0.32
    sig = (bell + click) * 0.72
    return np.stack([sig, sig * 0.92], axis=1).astype(np.float32)


def _synth_pop(dur: float = 0.14, f0: float = 320.0, f1: float = 820.0) -> np.ndarray:
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    freq = f0 + (f1 - f0) * (1 - np.exp(-t * 28.0))
    sig = np.sin(2 * np.pi * np.cumsum(freq) / SR) * np.exp(-t * 22.0) * 0.40
    return np.stack([sig, sig], axis=1).astype(np.float32)


def _synth_tick(dur: float = 0.06, pitch: float = 1480.0) -> np.ndarray:
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    sig = (np.sin(2 * np.pi * pitch * t) + 0.45 * np.sin(2 * np.pi * pitch * 1.8 * t)) * np.exp(-t * 55.0)
    return np.stack([sig * 0.30, sig * 0.26], axis=1).astype(np.float32)


def _synth_riser(dur: float = 0.90) -> np.ndarray:
    t = np.linspace(0, dur, int(SR * dur), endpoint=False)
    noise = np.random.randn(len(t))
    b, a = butter(2, [400 / (SR / 2), 3600 / (SR / 2)], btype="band")
    freq = 150.0 * (2.5 ** (t / dur))
    tone = np.sin(2 * np.pi * np.cumsum(freq) / SR)
    sig = (filtfilt(b, a, noise) * 0.28 + tone * 0.24) * ((t / dur) ** 2.2) * 0.62
    return np.stack([sig, sig], axis=1).astype(np.float32)


def _load_vault_bgm_if_available(vault: Any, mood: str, total_dur: float, work_dir: Path) -> Optional[np.ndarray]:
    """Optional Tier-1 Royalty-Free MP3 loader from HF Vault (vault/bgm/<mood>/)."""
    if not _vault_is_enabled(vault):
        return None
    try:
        manifest = vault.load_manifest()
        bgm_zone = manifest.get("zones", {}).get("bgm", {})
        pool = list(bgm_zone.get(mood, [])) + list(bgm_zone.get("default", []))
        if not pool:
            return None
        chosen = random.choice(pool)
        local_p = vault.download_asset(chosen.get("vault_path", ""))
        if not local_p or not local_p.exists():
            return None
        wav_p = work_dir / "vault_bgm_48k.wav"
        subprocess.run(
            [
                "ffmpeg", "-y", "-stream_loop", "-1", "-i", str(local_p),
                "-t", f"{total_dur:.3f}", "-ar", str(SR), "-ac", "2", str(wav_p),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        with wave.open(str(wav_p), "rb") as wf:
            raw = wf.readframes(wf.getnframes())
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32).reshape(-1, 2) / 32768.0
        n = int(math.ceil(total_dur * SR))
        if len(arr) < n:
            pad = np.zeros((n - len(arr), 2), dtype=np.float32)
            arr = np.vstack([arr, pad])
        return arr[:n]
    except Exception:
        return None


def _synth_bgm_by_mood(mood: str, total_dur: float, cta_start: float) -> np.ndarray:
    """5 distinct zero-copyright procedural cinema BGM moods."""
    n = int(math.ceil(total_dur * SR))
    bgm_l = np.zeros(n, dtype=np.float32)
    bgm_r = np.zeros(n, dtype=np.float32)

    mood_cfg = {
        "investigative": (114.0, [
            (73.42, [293.66, 349.23, 440.00]),
            (58.27, [233.08, 293.66, 349.23]),
            (87.31, [261.63, 349.23, 440.00]),
            (65.41, [261.63, 329.63, 392.00]),
        ], 1650.0, 0.14),
        "stoic_piano": (86.0, [
            (65.41, [261.63, 329.63, 392.00, 493.88]),
            (55.00, [220.00, 261.63, 329.63, 392.00]),
            (87.31, [261.63, 349.23, 440.00]),
            (73.42, [293.66, 349.23, 440.00]),
        ], 1400.0, 0.10),
        "dark_thriller": (122.0, [
            (65.41, [261.63, 311.13, 392.00]),
            (61.74, [246.94, 311.13, 369.99]),
            (58.27, [233.08, 293.66, 349.23]),
            (65.41, [261.63, 311.13, 392.00]),
        ], 1300.0, 0.16),
        "epic_doc": (102.0, [
            (73.42, [293.66, 349.23, 440.00, 587.33]),
            (58.27, [233.08, 293.66, 466.16]),
            (65.41, [261.63, 329.63, 392.00, 523.25]),
            (82.41, [329.63, 392.00, 493.88]),
        ], 1750.0, 0.12),
        "tech_pulse": (118.0, [
            (82.41, [329.63, 392.00, 493.88]),
            (73.42, [293.66, 369.99, 440.00]),
            (65.41, [261.63, 329.63, 392.00]),
            (73.42, [293.66, 369.99, 440.00]),
        ], 1850.0, 0.15),
    }
    bpm, chords, lp_hz, pluck_gain = mood_cfg.get(mood, mood_cfg["investigative"])
    uplift = (73.42, [293.66, 369.99, 440.00, 587.33])

    beat_len = 60.0 / bpm
    bar_len = beat_len * 4.0
    step_len = beat_len / 2.0

    for bi in range(int(math.ceil(total_dur / bar_len))):
        s_t = bi * bar_len
        e_t = min(total_dur, (bi + 1) * bar_len)
        s_i, e_i = int(s_t * SR), int(e_t * SR)
        if e_i <= s_i:
            continue
        lt = np.linspace(0, (e_i - s_i) / SR, e_i - s_i, endpoint=False)
        bass_f, notes = uplift if s_t >= cta_start - 0.4 else chords[bi % len(chords)]
        env = np.minimum(1.0, lt / 0.22) * np.minimum(1.0, ((e_i - s_i) / SR - lt) / 0.22)
        bass = (np.sin(2 * np.pi * bass_f * lt) + 0.24 * np.sin(4 * np.pi * bass_f * lt)) * env * 0.25
        bgm_l[s_i:e_i] += bass
        bgm_r[s_i:e_i] += bass
        pl = np.zeros_like(lt)
        pr = np.zeros_like(lt)
        for nf in notes:
            pl += np.sin(2 * np.pi * (nf * 0.998) * lt) * 0.05
            pr += np.sin(2 * np.pi * (nf * 1.002) * lt) * 0.05
        bgm_l[s_i:e_i] += pl * env
        bgm_r[s_i:e_i] += pr * env

    for si in range(int(total_dur / step_len)):
        st = si * step_len
        if st < 0.30:
            continue
        s_i = int(st * SR)
        dp = min(0.22, total_dur - st)
        if dp < 0.03:
            continue
        nl = int(dp * SR)
        lt = np.linspace(0, dp, nl, endpoint=False)
        _, notes = uplift if st >= cta_start - 0.4 else chords[int(st / bar_len) % len(chords)]
        nf = notes[si % len(notes)]
        acc = 1.0 if (si % 4 == 0) else (0.65 if (si % 2 == 0) else 0.36)
        plk = (np.sin(2 * np.pi * nf * lt) + 0.28 * np.sin(4 * np.pi * nf * lt)) * np.exp(-lt * 15.0) * pluck_gain * acc
        pan = 0.38 if (si % 2 == 0) else 0.62
        bgm_l[s_i:s_i + nl] += plk * pan
        bgm_r[s_i:s_i + nl] += plk * (1.0 - pan)

    b, a = butter(2, lp_hz / (SR / 2), btype="low")
    bgm_l = filtfilt(b, a, bgm_l)
    bgm_r = filtfilt(b, a, bgm_r)
    return np.stack([bgm_l, bgm_r], axis=1).astype(np.float32)


def _mix_sfx(buf: np.ndarray, sfx: np.ndarray, start_sec: float, gain: float = 1.0) -> None:
    s = int(start_sec * SR)
    if s < 0:
        sfx = sfx[-s:]
        s = 0
    e = min(len(buf), s + len(sfx))
    if e > s:
        buf[s:e] += sfx[:e - s] * gain


# ---------------------------------------------------------------------------
# CAMERA, EASING & MOTION GRAPHICS PRIMITIVES
# ---------------------------------------------------------------------------
def _ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _ease_in_out_sine(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 0.5 - 0.5 * math.cos(math.pi * x)


def _ease_out_back(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 + 2.70158 * ((x - 1.0) ** 3) + 1.70158 * ((x - 1.0) ** 2)


def _camera_crop(img_np: np.ndarray, tw: int, th: int, scale: float, px: float = 0.0, py: float = 0.0, sx: int = 0, sy: int = 0) -> np.ndarray:
    ih, iw = img_np.shape[:2]
    bs = max(tw / iw, th / ih) * scale
    cw = max(16, min(iw, int(tw / bs)))
    ch = max(16, min(ih, int(th / bs)))
    cx = int(iw * (0.5 + px)) + sx
    cy = int(ih * (0.5 + py)) + sy
    x1 = max(0, min(iw - cw, cx - cw // 2))
    y1 = max(0, min(ih - ch, cy - ch // 2))
    return cv2.resize(img_np[y1:y1 + ch, x1:x1 + cw], (tw, th), interpolation=cv2.INTER_LINEAR)


def _whip_blur(frame: np.ndarray, strength: int) -> np.ndarray:
    if strength < 3:
        return frame
    k = int(strength) | 1
    kernel = np.zeros((k, k), dtype=np.float32)
    kernel[k // 2, :] = 1.0 / k
    return cv2.filter2D(frame, -1, kernel)


def _glass_pill(d: ImageDraw.ImageDraw, box: Tuple[float, float, float, float], fill, border=None, radius: int = 22, width: int = 3):
    d.rounded_rectangle(box, radius=radius, fill=fill, outline=border, width=width)


def _build_vignette() -> np.ndarray:
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    top_f = np.clip((0.16 - y) / 0.16, 0.0, 1.0) ** 1.5 * 0.55
    bot_f = np.clip((y - 0.64) / 0.36, 0.0, 1.0) ** 1.4 * 0.78
    a = np.clip(top_f + bot_f, 0.0, 0.82)
    return np.repeat(a, W, axis=1)[:, :, None]


def _build_karaoke_chunks(text: str, start_t: float, end_t: float) -> List[Dict[str, Any]]:
    words = [w for w in _strip_emoji(text).split() if w]
    if not words:
        return []
    weights = [max(2.0, len(w.strip(".,!?")) + (2.5 if w.endswith((".", "!", "?", "...")) else 0.0)) for w in words]
    tot = sum(weights)
    dur = max(0.1, end_t - start_t)
    spans = []
    cur = start_t
    for w, wt in zip(words, weights):
        wd = dur * (wt / tot)
        spans.append((w, cur, cur + wd))
        cur += wd
    chunks = []
    for i in range(0, len(spans), 3):
        grp = spans[i:i + 3]
        chunks.append({"words": grp, "start": grp[0][1], "end": grp[-1][2]})
    return chunks


# ---------------------------------------------------------------------------
# MAIN ENTRY POINT: render_cinema_v14
# ---------------------------------------------------------------------------
def render_cinema_v14(
    brand: Dict[str, Any],
    config: Dict[str, Any],
    plan: Dict[str, Any],
    vos: List[Path],
    work_dir: Path,
    out_mp4: Path,
) -> Dict[str, Any]:
    beats = plan.get("beats") or []
    if not beats or not vos:
        raise RuntimeError("No beats/voiceovers available for cinema_v14.")

    work_dir = Path(work_dir)
    out_mp4 = Path(out_mp4)
    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    brand_id = str(brand.get("id") or "brand_1")
    brand_badge = _strip_emoji(brand.get("short_name") or brand.get("name") or "AIRA STUDIO").upper()[:20]
    accent = _hex_to_rgb(brand.get("accent_hex") or "#FFD43B")
    art_style = str(
        brand.get("art_style")
        or "High-end 2D anime graphic-novel illustration, clean sharp lineart, rich cinematic lighting"
    )
    bgm_mood = str(brand.get("bgm_mood") or "investigative").strip().lower()
    preferred_formats = list(brand.get("preferred_formats") or ALL_12_FORMATS)
    fallback_order = config.get("global", {}).get("image_fallback_order", ["cloudflare", "huggingface", "pollinations"])

    # Import real multi-provider 2D image generator from video_producer.py
    gen_fn = None
    try:
        from video_producer import generate_image_with_fallback
        gen_fn = generate_image_with_fallback
    except Exception as exc:
        print(f"[v14 CRITICAL WARN] Could not import generate_image_with_fallback: {exc}")
        gen_fn = None

    vault = None
    try:
        from studio_vault import StudioVault
        vault = StudioVault()
    except Exception:
        vault = None

    # 1. MASTER VOICEOVERS & BUILD TIMELINE
    gap_sec = 0.13
    cursor = 0.16
    beat_timings = []
    for i, (b, vo_p) in enumerate(zip(beats, vos)):
        clean_wav = work_dir / f"v14_vo_{i}.wav"
        arr = _master_voice_segment(Path(vo_p), clean_wav, tempo=1.10)
        dur = len(arr) / SR
        beat_timings.append({"start": cursor, "end": cursor + dur, "dur": dur, "arr": arr})
        cursor += dur + gap_sec

    total_dur = cursor + 0.60
    n_total = int(math.ceil(total_dur * SR))
    voice_mono = np.zeros(n_total, dtype=np.float32)
    for bt in beat_timings:
        s = int(bt["start"] * SR)
        e = min(n_total, s + len(bt["arr"]))
        voice_mono[s:e] += bt["arr"][:e - s]

    # 2. PREPARE BEAT FORMATS (12-FORMAT ROTATION) & FETCH/GENERATE 2D SCENES
    base_seed = int(hashlib.md5(f"{brand_id}:{plan.get('title', '')}".encode()).hexdigest()[:8], 16) % 999999
    n_beats = len(beat_timings)
    beat_meta = []
    sources_used = []

    for i in range(n_beats):
        b = beats[i]
        is_hook = (i == 0)
        is_cta = (i == n_beats - 1) or (str(b.get("role") or "").lower() == "cta")
        is_twist = ("twist" in str(b.get("role") or "").lower()) or ("climax" in str(b.get("role") or "").lower()) or (i == max(1, n_beats - 2))

        fmt = str(b.get("visual_mode") or "").strip().lower()
        if fmt not in ALL_12_FORMATS:
            if is_hook:
                fmt = "hook_stamp"
            elif is_cta:
                fmt = "book_spotlight" if "book" in brand_id else "hook_stamp"
            else:
                fmt = preferred_formats[(i + (base_seed % len(preferred_formats))) % len(preferred_formats)]

        cap_text = _strip_emoji(b.get("caption_line") or b.get("line") or b.get("tts_line") or "")
        v_prompt = _strip_emoji(b.get("visual_action") or b.get("image_prompt") or cap_text)

        # Fetch 2D illustrated frame(s) with zero-black-frame guarantee
        scene_data: Dict[str, Any] = {}
        if fmt in ("split_horizontal", "split_vertical"):
            asp = "16:9" if fmt == "split_horizontal" else "9:16"
            top_p = _strip_emoji(b.get("split_top") or f"Bright winning side of {v_prompt}")
            bot_p = _strip_emoji(b.get("split_bottom") or f"Dark trap side of {v_prompt}")
            img_a, src_a = _fetch_or_generate_scene(
                top_p, art_style, asp, work_dir / f"v14_b{i}_a.jpg",
                gen_fn, fallback_order, base_seed + i * 31 + 1, vault, brand_id, accent,
            )
            time.sleep(0.35)
            img_b, src_b = _fetch_or_generate_scene(
                bot_p, art_style, asp, work_dir / f"v14_b{i}_b.jpg",
                gen_fn, fallback_order, base_seed + i * 31 + 2, vault, brand_id, accent,
            )
            scene_data = {"img_a": img_a, "img_b": img_b}
            sources_used.extend([src_a, src_b])
        else:
            img_m, src_m = _fetch_or_generate_scene(
                v_prompt, art_style, "9:16", work_dir / f"v14_b{i}_main.jpg",
                gen_fn, fallback_order, base_seed + i * 19, vault, brand_id, accent,
            )
            scene_data = {"main": img_m}
            sources_used.append(src_m)
            time.sleep(0.35)

        steps = b.get("process_steps") if isinstance(b.get("process_steps"), list) else []
        steps = [_strip_emoji(s)[:28].upper() for s in steps if str(s).strip()][:3]
        if not steps:
            parts = [p.strip() for p in re.split(r"[—–,:-]+", cap_text) if len(p.strip()) >= 4]
            steps = [p[:26].upper() for p in parts[:3]] or ["STEP 1", "STEP 2", "RESULT"]

        callout = _strip_emoji(b.get("callout") or "").upper()[:24]
        if not callout:
            nums = re.findall(r"(?:Rs\.?\s*[\d,]+|\d+%|\d+X|\d+\s*(?:MIN|SEC|DAYS|YEARS))", cap_text, re.I)
            callout = nums[0].upper() if nums else ("SECRET TRAP" if is_hook else ("KEY TRUTH" if is_twist else brand_badge))

        beat_meta.append({
            "idx": i,
            "fmt": fmt,
            "is_hook": is_hook,
            "is_cta": is_cta,
            "is_twist": is_twist,
            "cap_text": cap_text,
            "callout": callout,
            "split_top": _strip_emoji(b.get("split_top") or "SMART SIDE").upper()[:24],
            "split_bottom": _strip_emoji(b.get("split_bottom") or "HIDDEN TRAP").upper()[:24],
            "steps": steps,
            "cta_text": _strip_emoji(plan.get("cta_prompt") or "COMMENT: YES YA NO?").upper()[:28],
            "counter_start": int(b.get("counter_start") or 100),
            "counter_end": int(b.get("counter_end") or 3200),
            "counter_unit": _strip_emoji(b.get("counter_unit") or "Rs. "),
            "timeline_points": [_strip_emoji(x).upper()[:12] for x in (b.get("timeline_points") or ["START", "PEAK", "NOW"])][:3],
            "scene": scene_data,
            "chunks": _build_karaoke_chunks(cap_text, beat_timings[i]["start"], beat_timings[i]["end"]),
        })

    # Flush newly cached 2D scenes to HF Vault if any were staged
    if _vault_is_enabled(vault):
        try:
            vault.flush_staging(commit_message=f"v14 auto-cache 2D cinema scenes ({brand_id})")
        except Exception:
            pass

    # 3. BUILD CINEMA AUDIO MIX (SIDECHAIN-DUCKED BGM + BEAT-SYNCED SFX)
    win = int(0.08 * SR)
    v_env = np.convolve(np.abs(voice_mono), np.ones(win, dtype=np.float32) / win, mode="same")
    duck = np.clip(1.0 - (v_env / 0.11) * 0.58, 0.36, 1.0)

    bgm = _load_vault_bgm_if_available(vault, bgm_mood, total_dur, work_dir)
    if bgm is None:
        bgm = _synth_bgm_by_mood(bgm_mood, total_dur, beat_timings[-1]["start"])
    bgm[:, 0] *= duck * 0.34
    bgm[:, 1] *= duck * 0.34

    sfx_bus = np.zeros((n_total, 2), dtype=np.float32)
    _mix_sfx(sfx_bus, _synth_sub_boom(1.0), 0.02, gain=0.65)
    for i in range(1, n_beats):
        _mix_sfx(sfx_bus, _synth_whip_whoosh(0.30, 1.0 if i % 2 else -1.0), beat_timings[i]["start"] - 0.15, gain=0.50)
        bm = beat_meta[i]
        if bm["is_twist"] or bm["fmt"] == "rolling_counter":
            _mix_sfx(sfx_bus, _synth_riser(0.75), beat_timings[i]["start"] - 0.75, gain=0.38)
            _mix_sfx(sfx_bus, _synth_sub_boom(0.80), beat_timings[i]["start"], gain=0.55)
            _mix_sfx(sfx_bus, _synth_chaching(0.55), beat_timings[i]["start"] + 0.85, gain=0.42)
        elif bm["fmt"] in ("split_horizontal", "split_vertical", "dilemma_fork"):
            _mix_sfx(sfx_bus, _synth_pop(0.14, 340, 940), beat_timings[i]["start"] + 0.15, gain=0.40)
        elif bm["fmt"] in ("process_path", "timeline_scrubber"):
            _mix_sfx(sfx_bus, _synth_tick(0.06, 1480), beat_timings[i]["start"] + 0.45, gain=0.26)
            _mix_sfx(sfx_bus, _synth_tick(0.06, 1780), beat_timings[i]["start"] + 1.35, gain=0.26)
        elif bm["is_cta"]:
            _mix_sfx(sfx_bus, _synth_pop(0.15, 420, 980), beat_timings[i]["end"] - 1.8, gain=0.42)

    fade_n = min(n_total, int(0.60 * SR))
    fade = np.linspace(1.0, 0.0, fade_n)
    bgm[-fade_n:, 0] *= fade
    bgm[-fade_n:, 1] *= fade

    master = np.zeros((n_total, 2), dtype=np.float32)
    master[:, 0] = voice_mono * 0.92 + bgm[:, 0] + sfx_bus[:, 0]
    master[:, 1] = voice_mono * 0.92 + bgm[:, 1] + sfx_bus[:, 1]
    master = np.tanh(master * 1.06) * 0.94
    master_wav = work_dir / "v14_master_audio.wav"
    with wave.open(str(master_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(np.clip(master * 32767.0, -32768, 32767).astype(np.int16).tobytes())

    # 4. COMPOSITE 1080x1920 30FPS CINEMA VIDEO
    f_cap = _load_font(FONT_CAPTION, 64)
    f_cap_hi = _load_font(FONT_CAPTION, 72)
    f_brand = _load_font(FONT_UI, 30)
    f_badge = _load_font(FONT_UI, 34)
    f_badge_sm = _load_font(FONT_UI, 26)
    f_big_num = _load_font(FONT_IMPACT, 100)
    f_med_num = _load_font(FONT_IMPACT, 62)
    f_cta = _load_font(FONT_CAPTION, 44)

    vignette = _build_vignette()
    rng = np.random.default_rng(base_seed)
    n_motes = 24
    mx0 = rng.uniform(0, W, n_motes)
    my0 = rng.uniform(0, H, n_motes)
    mvy = rng.uniform(18, 52, n_motes)
    mr0 = rng.uniform(3, 7, n_motes)
    mph = rng.uniform(0, 2 * math.pi, n_motes)

    intervals = []
    for i, bt in enumerate(beat_timings):
        s = 0.0 if i == 0 else (beat_timings[i - 1]["end"] + bt["start"]) / 2.0
        e = total_dur if i == n_beats - 1 else (bt["end"] + beat_timings[i + 1]["start"]) / 2.0
        intervals.append((s, e))

    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS),
        "-i", "-",
        "-i", str(master_wav),
        "-c:v", "libx264", "-preset", "medium", "-crf", "24",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
        "-shortest",
        str(out_mp4),
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    total_frames = int(math.ceil(total_dur * FPS))

    for fidx in range(total_frames):
        t = fidx / FPS
        bi = n_beats - 1
        for i, (s, e) in enumerate(intervals):
            if s <= t < e:
                bi = i
                break

        bm = beat_meta[bi]
        s_t, e_t = intervals[bi]
        local_t = t - s_t
        prog = max(0.0, min(1.0, local_t / max(0.01, e_t - s_t)))
        ep = _ease_in_out_sine(prog)
        fmt = bm["fmt"]

        sx = sy = 0
        if (bm["is_hook"] or bm["is_twist"]) and local_t < 0.38:
            amp = int(24 * (1.0 - local_t / 0.38))
            sx = int(math.sin(local_t * 68.0) * amp)
            sy = int(math.cos(local_t * 54.0) * amp)

        # Base cinema layer
        if fmt == "split_horizontal":
            hh = H // 2
            top_f = _camera_crop(bm["scene"]["img_a"], W, hh, 1.04 + 0.10 * ep, -0.03 + 0.06 * ep, 0.0)
            bot_f = _camera_crop(bm["scene"]["img_b"], W, H - hh, 1.14 - 0.10 * ep, 0.03 - 0.06 * ep, 0.0)
            frame = np.vstack([top_f, bot_f])
        elif fmt == "split_vertical":
            hw = W // 2
            left_f = _camera_crop(bm["scene"]["img_a"], hw, H, 1.05 + 0.10 * ep, 0.0, -0.02 + 0.04 * ep)
            right_f = _camera_crop(bm["scene"]["img_b"], W - hw, H, 1.15 - 0.10 * ep, 0.0, 0.02 - 0.04 * ep)
            frame = np.hstack([left_f, right_f])
        else:
            sc0, sc1 = (1.16, 1.06) if bm["is_cta"] else (1.06, 1.19)
            sc = sc0 + (sc1 - sc0) * ep
            px = (0.015 if bi % 2 else -0.015) * ep
            frame = _camera_crop(bm["scene"]["main"], W, H, sc, px, -0.01 * ep, sx, sy)

        # Whip-pan motion blur on beat cuts
        if bi > 0 and local_t < 0.11:
            frame = _whip_blur(frame, int(26 * (1.0 - local_t / 0.11)))
        elif bi < n_beats - 1 and (e_t - t) < 0.09:
            frame = _whip_blur(frame, int(22 * (1.0 - (e_t - t) / 0.09)))

        # Climax exposure flash
        if bm["is_twist"] and local_t < 0.14:
            fa = (1.0 - local_t / 0.14) * 0.68
            frame = np.clip(frame.astype(np.float32) * (1.0 - fa) + 255.0 * fa, 0, 255).astype(np.uint8)

        frame = (frame.astype(np.float32) * (1.0 - vignette)).astype(np.uint8)
        pil_img = Image.fromarray(frame, mode="RGB").convert("RGBA")
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)

        # Floating atmospheric motes
        for mi in range(n_motes):
            mx = (mx0[mi] + math.sin(t * 0.9 + mph[mi]) * 22) % W
            my = (my0[mi] - t * mvy[mi]) % H
            mr = mr0[mi]
            ma = int(65 * (0.5 + 0.5 * math.sin(t * 2.4 + mph[mi])))
            d.ellipse((mx - mr, my - mr, mx + mr, my + mr), fill=(*accent, ma))

        # Top progress bar & brand pill
        d.rectangle((0, 0, W, 10), fill=(255, 255, 255, 38))
        d.rectangle((0, 0, int(W * (t / total_dur)), 10), fill=(*accent, 240))
        bw_brand = max(290, int(d.textlength(brand_badge, font=f_brand)) + 96)
        _glass_pill(d, (50, 46, 50 + bw_brand, 104), (12, 18, 28, 178), (*accent, 180), radius=29, width=2)
        d.ellipse((70, 65, 90, 85), fill=(*accent, 255))
        d.text((104, 57), brand_badge, font=f_brand, fill=(255, 255, 255, 245))

        # --- 12-FORMAT MOTION GRAPHICS LAYER ---
        if fmt == "hook_stamp" and not bm["is_cta"]:
            sp = _ease_out_back(min(1.0, max(0.0, (local_t - 0.30) / 0.40)))
            if sp > 0.05:
                cx, cy = 740, 280
                bw, bh = int(460 * sp), int(146 * sp)
                _glass_pill(d, (cx - bw // 2, cy - bh // 2, cx + bw // 2, cy + bh // 2), (175, 24, 24, 225), (*accent, 255), radius=24, width=4)
                if sp > 0.65:
                    c_txt = bm["callout"]
                    raw_cw = d.textlength(c_txt, font=f_med_num)
                    c_sf = min(1.0, (bw - 44) / max(1.0, raw_cw))
                    f_hook_fit = f_med_num if c_sf >= 0.99 else _load_font(FONT_IMPACT, max(28, int(62 * c_sf)))
                    tw = d.textlength(c_txt, font=f_hook_fit)
                    d.text((cx - tw / 2, cy - int(34 * c_sf)), c_txt, font=f_hook_fit, fill=(255, 255, 255, 255))

        elif fmt == "split_horizontal":
            wipe = _ease_out_cubic(min(1.0, local_t / 0.42))
            cy = H // 2
            hw_l = int((W // 2) * wipe)
            d.rectangle((W // 2 - hw_l, cy - 8, W // 2 + hw_l, cy + 8), fill=(*accent, 90))
            d.rectangle((W // 2 - hw_l, cy - 3, W // 2 + hw_l, cy + 3), fill=(*accent, 255))
            vs_s = _ease_out_back(min(1.0, max(0.0, (local_t - 0.14) / 0.32)))
            if vs_s > 0.05:
                r = int(48 * vs_s)
                d.ellipse((W // 2 - r, cy - r, W // 2 + r, cy + r), fill=(15, 23, 42, 245), outline=(*accent, 255), width=4)
                if vs_s > 0.6:
                    d.text((W // 2 - 24, cy - 22), "VS", font=f_badge, fill=(*accent, 255))
            _glass_pill(d, (50, 136, 630, 206), (146, 64, 14, 225), (*accent, 255), radius=18, width=3)
            d.text((76, 152), bm["split_top"], font=f_badge, fill=(255, 255, 255, 255))
            _glass_pill(d, (50, cy + 44, 630, cy + 114), (15, 118, 110, 225), (94, 234, 212, 255), radius=18, width=3)
            d.text((76, cy + 60), bm["split_bottom"], font=f_badge, fill=(255, 255, 255, 255))

        elif fmt == "split_vertical":
            wipe = _ease_out_cubic(min(1.0, local_t / 0.42))
            cx = W // 2
            hh_l = int((H // 2) * wipe)
            d.rectangle((cx - 4, H // 2 - hh_l, cx + 4, H // 2 + hh_l), fill=(*accent, 255))
            _glass_pill(d, (36, 142, cx - 24, 212), (15, 118, 110, 225), (*accent, 255), radius=18, width=3)
            d.text((58, 158), bm["split_top"][:16], font=f_badge_sm, fill=(255, 255, 255, 255))
            _glass_pill(d, (cx + 24, 142, W - 36, 212), (185, 28, 28, 225), (*accent, 255), radius=18, width=3)
            d.text((cx + 46, 158), bm["split_bottom"][:16], font=f_badge_sm, fill=(255, 255, 255, 255))

        elif fmt == "process_path":
            pts = [(260, 1280), (470, 1120), (340, 930), (680, 760), (540, 440)]
            pp = _ease_out_cubic(min(1.0, max(0.0, (local_t - 0.25) / 2.2)))
            drawn = pp * (len(pts) - 1)
            for si in range(len(pts) - 1):
                sf = max(0.0, min(1.0, drawn - si))
                if sf <= 0:
                    break
                p0, p1 = pts[si], pts[si + 1]
                px1 = p0[0] + (p1[0] - p0[0]) * sf
                py1 = p0[1] + (p1[1] - p0[1]) * sf
                d.line([p0, (px1, py1)], fill=(*accent, 125), width=20)
                d.line([p0, (px1, py1)], fill=(255, 255, 255, 245), width=7)
                if sf < 1.0 or si == len(pts) - 2:
                    rp = 16 + 5 * math.sin(t * 9)
                    d.ellipse((px1 - rp, py1 - rp, px1 + rp, py1 + rp), fill=(*accent, 250))
            for idx_s, (lbl, pos) in enumerate(zip(bm["steps"][:3], [(120, 1255), (560, 735), (380, 340)])):
                if pp >= idx_s * 0.35:
                    _glass_pill(d, (pos[0], pos[1], pos[0] + 380, pos[1] + 66), (12, 20, 36, 225), (*accent, 240), radius=16, width=3)
                    d.text((pos[0] + 22, pos[1] + 16), lbl[:20], font=f_badge_sm, fill=(255, 255, 255, 255))

        elif fmt == "rolling_counter":
            rp = _ease_out_cubic(min(1.0, max(0.0, (local_t - 0.25) / 2.2)))
            val = int(bm["counter_start"] + (bm["counter_end"] - bm["counter_start"]) * rp)
            _glass_pill(d, (64, 150, 1016, 385), (15, 12, 20, 225), (255, 77, 77, 255), radius=28, width=4)
            d.text((104, 174), bm["callout"], font=f_badge_sm, fill=(255, 140, 140, 255))
            d.text((104, 212), f"{bm['counter_unit']}{val:,}", font=f_big_num, fill=(255, 255, 255, 255))
            bx0, by0, bx1, by1 = 620, 240, 965, 288
            d.rounded_rectangle((bx0, by0, bx1, by1), radius=14, fill=(60, 20, 25, 220))
            d.rounded_rectangle((bx0, by0, bx0 + max(24, int((bx1 - bx0) * rp)), by1), radius=14, fill=(239, 68, 68, 255))

        elif fmt == "pillar_cards":
            for ci, st_lbl in enumerate(bm["steps"][:3]):
                cp = _ease_out_cubic(min(1.0, max(0.0, (local_t - (0.20 + ci * 0.55)) / 0.45)))
                if cp > 0.02:
                    y0 = 210 + ci * 145
                    x0 = int(60 - (1.0 - cp) * 320)
                    _glass_pill(d, (x0, y0, x0 + 960, y0 + 114), (12, 18, 30, 220), (*accent, 235), radius=22, width=3)
                    d.text((x0 + 32, y0 + 26), f"0{ci + 1}", font=f_med_num, fill=(*accent, 255))
                    d.text((x0 + 128, y0 + 38), st_lbl[:26], font=f_badge, fill=(255, 255, 255, 255))

        elif fmt == "growth_chart":
            gp = _ease_out_cubic(min(1.0, max(0.0, (local_t - 0.25) / 2.2)))
            _glass_pill(d, (70, 170, 1010, 520), (10, 16, 28, 215), (*accent, 220), radius=26, width=3)
            d.text((110, 194), bm["callout"], font=f_badge, fill=(*accent, 255))
            pts_c = []
            for k in range(28):
                fk = (k / 27.0) * gp
                gx = 120 + fk * 830
                gy = 470 - (fk ** 2.1) * 210
                pts_c.append((gx, gy))
            if len(pts_c) >= 2:
                d.line(pts_c, fill=(*accent, 255), width=10)
                ex, ey = pts_c[-1]
                d.ellipse((ex - 14, ey - 14, ex + 14, ey + 14), fill=(255, 255, 255, 255), outline=(*accent, 255), width=4)

        elif fmt == "evidence_zoom":
            ep_in = _ease_out_cubic(min(1.0, local_t / 0.45))
            _glass_pill(d, (80, 170, 1000, 355), (18, 16, 24, 228), (239, 68, 68, 240), radius=22, width=4)
            d.text((118, 194), "VERIFIED EVIDENCE", font=f_badge_sm, fill=(255, 110, 110, 255))
            d.text((118, 240), bm["callout"], font=f_med_num, fill=(255, 255, 255, 255))
            d.rectangle((118, 318, 118 + int(820 * ep_in), 328), fill=(239, 68, 68, 255))

        elif fmt == "timeline_scrubber":
            tp = _ease_out_cubic(min(1.0, max(0.0, (local_t - 0.20) / 2.2)))
            _glass_pill(d, (64, 155, 1016, 315), (12, 18, 32, 222), (*accent, 230), radius=24, width=3)
            d.line([(130, 235), (950, 235)], fill=(255, 255, 255, 70), width=8)
            d.line([(130, 235), (130 + int(820 * tp), 235)], fill=(*accent, 255), width=8)
            for ti, lbl in enumerate(bm["timeline_points"]):
                tx = 130 + ti * 410
                active_node = tp >= (ti * 0.45)
                d.ellipse((tx - 16, 219, tx + 16, 251), fill=(*accent, 255) if active_node else (70, 80, 100, 220))
                d.text((tx - 48, 260), lbl[:10], font=f_badge_sm, fill=(255, 255, 255, 255))

        elif fmt == "dilemma_fork":
            dp = _ease_out_back(min(1.0, max(0.0, (local_t - 0.25) / 0.42)))
            if dp > 0.05:
                _glass_pill(d, (54, 165, 518, 310), (15, 118, 110, 228), (94, 234, 212, 255), radius=22, width=4)
                d.text((84, 186), "OPTION A", font=f_badge_sm, fill=(94, 234, 212, 255))
                d.text((84, 228), bm["split_top"][:15], font=f_badge, fill=(255, 255, 255, 255))
                _glass_pill(d, (562, 165, 1026, 310), (185, 28, 28, 228), (255, 212, 59, 255), radius=22, width=4)
                d.text((592, 186), "OPTION B", font=f_badge_sm, fill=(255, 212, 59, 255))
                d.text((592, 228), bm["split_bottom"][:15], font=f_badge, fill=(255, 255, 255, 255))

        elif fmt == "book_spotlight":
            bp = _ease_out_cubic(min(1.0, local_t / 0.45))
            _glass_pill(d, (76, 160, 1004, 340), (18, 20, 32, 225), (*accent, 235), radius=26, width=3)
            d.rectangle((106, 190, 118, 190 + int(120 * bp)), fill=(*accent, 255))
            d.text((146, 194), "MENTAL MODEL", font=f_badge_sm, fill=(*accent, 255))
            d.text((146, 238), bm["callout"], font=f_med_num, fill=(255, 255, 255, 255))

        elif fmt == "xray_callout":
            xp = _ease_out_cubic(min(1.0, max(0.0, (local_t - 0.20) / 1.4)))
            for xi, (lbl, target, box_pos) in enumerate(zip(
                bm["steps"][:2], [(420, 660), (660, 960)], [(80, 220), (540, 360)]
            )):
                if xp >= xi * 0.4:
                    d.line([target, (box_pos[0] + 180, box_pos[1] + 36)], fill=(*accent, 230), width=5)
                    d.ellipse((target[0] - 12, target[1] - 12, target[0] + 12, target[1] + 12), fill=(*accent, 255))
                    _glass_pill(d, (box_pos[0], box_pos[1], box_pos[0] + 440, box_pos[1] + 72), (10, 22, 40, 230), (*accent, 245), radius=18, width=3)
                    d.text((box_pos[0] + 24, box_pos[1] + 18), lbl[:19], font=f_badge_sm, fill=(255, 255, 255, 255))

        # Final CTA bouncing pill
        if bm["is_cta"]:
            cta_show = beat_timings[bi]["end"] - 2.2
            if t >= cta_show:
                cp = _ease_out_back(min(1.0, (t - cta_show) / 0.42))
                sc_c = cp * (1.0 + 0.024 * math.sin(t * 7.5))
                cw, ch = int(840 * sc_c), int(118 * sc_c)
                cx, cy = W // 2, 1715
                _glass_pill(d, (cx - cw // 2, cy - ch // 2, cx + cw // 2, cy + ch // 2), (*accent, 250), (255, 255, 255, 255), radius=59, width=4)
                if cp > 0.65:
                    tw = d.textlength(bm["cta_text"], font=f_cta)
                    d.text((cx - tw / 2, cy - 26), bm["cta_text"], font=f_cta, fill=(15, 23, 42, 255))

        # --- AUTO-FIT WORD-BY-WORD KARAOKE CAPTIONS (Safe Zone y=1480) ---
        active_chunk = None
        for ch in bm["chunks"]:
            if ch["start"] <= t <= ch["end"] + 0.12:
                active_chunk = ch
                break
        if active_chunk:
            winfo = active_chunk["words"]
            sp_w = 20
            raw_w = sum(d.textlength(wt.upper(), font=f_cap_hi) for wt, _, _ in winfo) + sp_w * (len(winfo) - 1)
            sf = min(1.0, 900.0 / max(1.0, raw_w))
            l_cap = f_cap if sf >= 0.99 else _load_font(FONT_CAPTION, max(40, int(64 * sf)))
            l_hi = f_cap_hi if sf >= 0.99 else _load_font(FONT_CAPTION, max(46, int(72 * sf)))
            widths = []
            for wt, ws, we in winfo:
                act = (ws <= t <= we + 0.05)
                fn = l_hi if act else l_cap
                widths.append((d.textlength(wt.upper(), font=fn), fn, act))
            tot_w = sum(x[0] for x in widths) + sp_w * (len(winfo) - 1)

            cap_y = 1485
            bw_c = min(W - 60, tot_w + 76)
            _glass_pill(d, (W // 2 - bw_c / 2, cap_y - 22, W // 2 + bw_c / 2, cap_y + 104), (8, 12, 20, 180), (255, 255, 255, 45), radius=26, width=2)
            cur_x = W // 2 - tot_w / 2
            for (wt, _, _), (ww, fn, act) in zip(winfo, widths):
                d.text(
                    (cur_x, cap_y - (6 if act else 0)),
                    wt.upper(),
                    font=fn,
                    fill=(*accent, 255) if act else (255, 255, 255, 245),
                    stroke_width=7,
                    stroke_fill=(0, 0, 0, 255),
                )
                cur_x += ww + sp_w

        out_np = np.asarray(Image.alpha_composite(pil_img, ov).convert("RGB"), dtype=np.uint8)
        proc.stdin.write(out_np.tobytes())

    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"cinema_v14 FFmpeg render failed (code={proc.returncode})")

    ai_ok = sum(1 for s in sources_used if str(s).startswith("live:") or s == "hf_vault")
    print(f"[v14.1 SUMMARY] duration={total_dur:.2f}s | ai_2d_scenes={ai_ok}/{len(sources_used)} | sources={sources_used}")
    return {
        "engine": "cinema_v14",
        "duration": round(total_dur, 2),
        "duration_sec": round(total_dur, 2),
        "beats_count": n_beats,
        "cuts": n_beats,
        "visual_score": 10 if ai_ok > 0 else 7,
        "visual_fixes": 0,
        "ai_action_scenes": ai_ok,
        "formats_used": [bm["fmt"] for bm in beat_meta],
        "bgm_mood": bgm_mood,
        "scene_sources": sources_used,
        "providers": ["cinema_v14", "12_format_engine", "sidechain_bgm_sfx"],
        "providers_used": ["cinema_v14"],
        "draft_only": False,
    }
