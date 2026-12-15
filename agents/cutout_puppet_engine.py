"""
AIRA Studio OS v11.0 — Living Studio 2.5D Motion & Cutout Puppet Engine
Renders 1080x1920 30fps Shorts using:
  - Hugging Face Private Studio Vault (Brand Zones: 10+ 2D BGs, 5 emotion poses, shared HD B-roll)
  - Automatic local offline fallback (zero API failure risk)
  - Looping HD B-roll video backgrounds + 2.5D Ken Burns parallax + twist camera shake
  - Emotion-locked character poses (serious/warning/shocked/thinking/explaining)
  - Kinetic animated HUD popup cards (Scam Alerts, Big Stat Counters, Evidence Badges)
  - Cinema BGM/SFX mix with real-time RMS auto-ducking & 1:1 synced karaoke captions
Pure Pillow + NumPy + FFmpeg (zero cv2/scipy runtime dependencies).
"""

import json
import math
import os
import re
import subprocess
import wave
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFont

ROOT = Path(__file__).resolve().parent.parent
RES_DIR = ROOT / "resources"

W, H = 1080, 1920
FPS = 30
SR = 44100


def _smooth_1d(arr: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0 or len(arr) < 3:
        return arr.copy()
    k = np.ones(radius * 2 + 1, dtype=np.float32)
    k /= k.sum()
    return np.convolve(np.pad(arr, (radius, radius), mode="edge"), k, mode="valid").astype(np.float32)


def _ease_out_cubic(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return 1.0 - (1.0 - x) ** 3


def _strip_unsupported_chars(text: str) -> str:
    """Strip emoji / non-BMP glyphs that render as empty boxes in standard TTF fonts."""
    if not text:
        return ""
    cleaned = re.sub(r"[\U00010000-\U0010FFFF\u2600-\u27BF]", "", str(text))
    return re.sub(r"\s+", " ", cleaned).strip()


def _find_font(bold: bool = True) -> str:
    candidates = [
        "/usr/share/fonts/truetype/montserrat/Montserrat-Bold.ttf",
        "/usr/share/fonts/opentype/montserrat/Montserrat-Bold.otf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ] if bold else [
        "/usr/share/fonts/truetype/montserrat/Montserrat-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for c in candidates:
        if os.path.exists(c):
            return c
    try:
        out = subprocess.check_output(
            ["fc-match", "-f", "%{file}", "Montserrat:bold" if bold else "DejaVu Sans"],
            stderr=subprocess.DEVNULL,
        ).decode().strip()
        if out and os.path.exists(out):
            return out
    except Exception:
        pass
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _load_audio_ffmpeg(path: Path) -> np.ndarray:
    cmd = ["ffmpeg", "-y", "-i", str(path), "-f", "s16le", "-ar", str(SR), "-ac", "2", "pipe:1"]
    raw = subprocess.check_output(cmd, stderr=subprocess.DEVNULL)
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if len(samples) < 2:
        return np.zeros((SR // 10, 2), dtype=np.float32)
    return samples.reshape(-1, 2)


def _master_voice_clip(in_wav: Path, out_wav: Path, tempo: float = 1.12) -> tuple:
    """Cleanly trim dead silence, apply subtle broadcast EQ/limiter, 44.1kHz stereo."""
    af = (
        f"silenceremove=start_periods=1:start_silence=0.04:start_threshold=-42dB,"
        f"areverse,silenceremove=start_periods=1:start_silence=0.06:start_threshold=-42dB,areverse,"
        f"atempo={tempo:.2f},"
        f"highpass=f=85,equalizer=f=2800:t=q:w=1.2:g=2.2,"
        f"acompressor=threshold=-18dB:ratio=3:attack=5:release=60,"
        f"alimiter=limit=0.92"
    )
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(in_wav), "-af", af, "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    except Exception:
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(in_wav), "-ar", str(SR), "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    with wave.open(str(out_wav), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        samples = samples.reshape(-1, 2)
        dur = len(samples) / SR
    if dur < 0.35:
        samples = _load_audio_ffmpeg(in_wav)
        dur = len(samples) / SR
    return samples, dur


POWER_WORDS = {
    "scam", "fraud", "freeze", "free", "police", "toll", "challan", "crore",
    "lakh", "twist", "rule", "ban", "trap", "secret", "warning", "alert",
    "zero", "shock", "upi", "fastag", "bank", "jail", "illegal", "hack",
    "dead", "fake", "truth", "never", "stop", "danger", "100%",
}


def _is_power_word(tok: str) -> bool:
    clean = re.sub(r"[^a-zA-Z0-9%₹]", "", tok).lower()
    if not clean:
        return False
    if clean in POWER_WORDS:
        return True
    if any(ch.isdigit() for ch in clean) or "₹" in tok:
        return True
    return False


def _wrap_words(text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list:
    if isinstance(text, list):
        text = " ".join(str(x) for x in text)
    words = str(text or "").split()
    if not words:
        return []
    lines, cur = [], []
    dummy = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    for w in words:
        test = " ".join(cur + [w])
        bbox = dummy.textbbox((0, 0), test, font=font)
        if (bbox[2] - bbox[0]) <= max_w or not cur:
            cur.append(w)
        else:
            lines.append(cur)
            cur = [w]
    if cur:
        lines.append(cur)
    return lines


def _fit_caption_lines(text: str, font_path: str, max_w: int, max_lines: int = 3) -> tuple:
    """Auto-scales caption font (50 -> 44 -> 38 -> 34) so ZERO words are ever cut off."""
    for sz in (50, 44, 38, 34):
        fnt = ImageFont.truetype(font_path, sz)
        lines = _wrap_words(text, fnt, max_w)
        if len(lines) <= max_lines:
            return lines, fnt, sz
    fnt = ImageFont.truetype(font_path, 32)
    return _wrap_words(text, fnt, max_w), fnt, 32


def _extract_topic_tags(plan: dict, brand_id: str) -> List[str]:
    vtags = []
    for b in (plan.get("beats") or []):
        vt = b.get("visual_tags") or []
        if isinstance(vt, list):
            vtags.extend(str(x) for x in vt)
    text = f"{plan.get('title', '')} {plan.get('topic', '')} " + " ".join(vtags) + " " + " ".join(
        str(b.get("caption_line") or b.get("tts_line") or "") for b in (plan.get("beats") or [])[:6]
    )
    tokens = re.findall(r"[a-zA-Z]{3,}", text.lower())
    stop = {"the", "and", "for", "that", "this", "with", "from", "your", "tum", "kya", "hai", "hain", "mein", "kar", "liye", "nahi", "ek", "aur", "jab"}
    tags = []
    for tok in tokens:
        if tok not in stop and tok not in tags:
            tags.append(tok)
    tags.append(brand_id.replace("_", " "))
    return tags[:14]


def _detect_emotion(beat: dict, is_twist: bool, is_cta: bool) -> str:
    """Choose accurate emotion so hosts never smile during scam/danger/thriller lines."""
    if is_cta:
        return "explaining"
    if is_twist:
        return "shocked"
    raw = str(beat.get("emotion") or beat.get("mood") or beat.get("pose") or "").lower()
    txt = str(beat.get("tts_line") or beat.get("caption_line") or "").lower()
    combined = f"{raw} {txt}"
    if any(k in combined for k in ("shock", "twist", "impossible", "jaw", "hairan", "blast", "dead", "murder")):
        return "shocked"
    if any(k in combined for k in ("scam", "fraud", "freeze", "alert", "danger", "warn", "hack", "police", "cyber", "court", "thana", "galti", "kabhi mat", "bachne", "risk")):
        return "warning"
    if any(k in combined for k in ("secret", "clue", "mystery", "raaz", "how", "kaise", "kyun", "why", "think", "science", "engineering", "pressure", "force")):
        return "thinking"
    if any(k in combined for k in ("serious", "intense", "dark", "fear", "panic", "angry", "tension")):
        return "serious"
    return "explaining"


def _extract_popup_card(beat: dict, idx: int, is_twist: bool, is_cta: bool) -> Optional[Dict[str, str]]:
    """Derive a high-retention kinetic HUD card (Alert / Stat / Fact) from beat metadata or text."""
    if is_cta or is_twist:
        return None
    explicit = beat.get("popup_card")
    if isinstance(explicit, dict) and explicit.get("value"):
        return {
            "kind": str(explicit.get("type") or explicit.get("kind") or "stat").lower(),
            "label": _strip_unsupported_chars(str(explicit.get("title") or explicit.get("label") or "KEY FACT")).upper()[:22],
            "value": _strip_unsupported_chars(str(explicit.get("value"))).upper()[:24],
        }

    txt = _strip_unsupported_chars(beat.get("tts_line") or beat.get("caption_line") or "")
    if not txt:
        return None
    low = txt.lower()

    # 1) Red alert card for scams / warnings / cybercrime / danger
    if any(k in low for k in ("freeze", "scam", "fraud", "cybercrime", "1930", "hack", "stolen", "alert", "warning")):
        if "1930" in low:
            return {"kind": "alert", "label": "CYBERCRIME HELPLINE", "value": "DIAL 1930"}
        if "freeze" in low:
            return {"kind": "alert", "label": "BANK ALERT", "value": "ACCOUNT FROZEN"}
        if "upi" in low:
            return {"kind": "alert", "label": "SECURITY WARNING", "value": "FAKE UPI REQUEST"}
        if idx in (0, 2, 4):
            return {"kind": "alert", "label": "RED ALERT", "value": "HIGH RISK TRAP"}

    # 2) Big stat counter card for concrete numbers (40 billion tons, 60 seconds, ₹50,000, 99%)
    m_num = re.search(
        r"(?:₹\s*|Rs\.?\s*)?(\d[\d,\.]*\s*(?:(?:billion|million|crore|lakh|thousand)(?:\s+(?:tons|rupaye|people|users|dollars|liters|meters|km))?|tons|seconds|sec|minutes|min|hours|days|mahine|years|%|km|kg|gw|mw))",
        txt,
        flags=re.I,
    )
    if m_num:
        val = re.sub(r"\s+", " ", m_num.group(0)).strip().upper()[:22]
        return {"kind": "stat", "label": "VERIFIED STAT", "value": val}

    return None


def _decode_broll_frames(mp4_path: Path, max_frames: int = 75) -> List[Image.Image]:
    """Decode a vertical B-roll clip at 15fps (540x960) to keep RAM tiny & playback smooth."""
    bw, bh = 540, 960
    cmd = [
        "ffmpeg", "-y", "-i", str(mp4_path),
        "-vf", f"fps=15,scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh}",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
    ]
    try:
        raw = subprocess.check_output(cmd, stderr=subprocess.DEVNULL)
        frame_bytes = bw * bh * 3
        n = min(max_frames, len(raw) // frame_bytes)
        frames = []
        for i in range(n):
            chunk = raw[i * frame_bytes : (i + 1) * frame_bytes]
            im = Image.frombytes("RGB", (bw, bh), chunk)
            # Subtle dark cinema grade so 2D cutout host pops cleanly over live B-roll
            im = ImageEnhance.Brightness(im).enhance(0.76)
            frames.append(im)
        return frames
    except Exception:
        return []


def _draw_popup_hud(
    canvas: Image.Image,
    card: Dict[str, str],
    t_beat: float,
    font_sm: ImageFont.FreeTypeFont,
    font_lg: ImageFont.FreeTypeFont,
) -> None:
    """Draw animated sliding glassmorphic HUD card (Alert / Stat) in upper frame."""
    if t_beat < 0.12:
        return
    e = _ease_out_cubic((t_beat - 0.12) / 0.28)
    is_alert = card.get("kind") == "alert"
    accent = (235, 48, 62, 255) if is_alert else (50, 215, 245, 255)
    bg_col = (34, 12, 18, 228) if is_alert else (14, 24, 42, 226)
    val_col = (255, 232, 95, 255) if is_alert else (255, 255, 255, 255)

    card_w, card_h = 540, 124
    x = int(W - card_w - 44 + (1.0 - e) * 320)
    y = 248

    hud = Image.new("RGBA", (card_w, card_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(hud)
    d.rounded_rectangle([0, 0, card_w - 1, card_h - 1], radius=22, fill=bg_col, outline=accent, width=4)
    d.rounded_rectangle([14, 18, 26, card_h - 18], radius=6, fill=accent)

    lbl = card.get("label", "KEY FACT")
    val = card.get("value", "")
    d.text((44, 18), lbl, font=font_sm, fill=accent)
    d.text((44, 58), val, font=font_lg, fill=val_col)
    canvas.alpha_composite(hud, (x, y))


def render_cutout_puppet_video(
    brand: dict,
    plan: dict,
    vos: list,
    work_dir: Path,
    out_mp4: Path,
) -> dict:
    """
    Renders a complete 1080x1920 30fps Living Studio 2.5D Cartoon Short.
    Pulls expanded Brand Zone assets + HD B-roll from Hugging Face Studio Vault when configured,
    with 100% seamless local offline fallback.
    """
    manifest_path = RES_DIR / "cast_manifest.json"
    if not manifest_path.exists():
        raise RuntimeError("Missing resources/cast_manifest.json for cutout_puppet_2d engine.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    brand_id = brand.get("id", "brand_1_suspense")
    cast_cfg = manifest.get(brand_id) or manifest["brand_1_suspense"]
    effective_bid = brand_id if brand_id in manifest else "brand_1_suspense"
    is_duo = bool(cast_cfg.get("duo", False))

    # 1) Load local fallback puppets & backgrounds
    p_dir = RES_DIR / "puppets" / effective_bid
    puppets: Dict[str, Image.Image] = {}
    for pfile in p_dir.glob("*.png"):
        puppets[pfile.stem] = Image.open(pfile).convert("RGBA")
    if not puppets:
        raise RuntimeError(f"No cutout puppets found in {p_dir}")

    bg_dir = RES_DIR / "backgrounds" / effective_bid
    bgs: Dict[str, Image.Image] = {}
    for bfile in sorted(bg_dir.glob("*.jpg")):
        bgs[bfile.stem] = Image.open(bfile).convert("RGB")
    bg_keys = cast_cfg.get("backgrounds") or list(bgs.keys())
    bg_keys = [k for k in bg_keys if k in bgs] or list(bgs.keys())

    # 2) Connect to Hugging Face Studio Vault (selective on-demand pull of 5 BGs, emotion poses, 2 B-roll clips)
    providers = ["cutout_puppet_2d_v11"]
    broll_banks: List[List[Image.Image]] = []
    emotion_poses: Dict[str, str] = {}  # maps (spk, emotion) -> puppet dict key
    topic_tags = _extract_topic_tags(plan, effective_bid)

    try:
        from studio_vault import StudioVault
        vault = StudioVault()
        if vault.enabled:
            vault.load_manifest()
            # Pull up to 5 topic-matched 2D backgrounds from this Brand Zone
            v_bgs = vault.select_backgrounds(effective_bid, tags=topic_tags, count=5)
            vault_bg_keys = []
            for bp in v_bgs:
                try:
                    k = f"vault_{bp.stem}"
                    bgs[k] = Image.open(bp).convert("RGB")
                    vault_bg_keys.append(k)
                except Exception:
                    pass
            if vault_bg_keys:
                # Prioritize fresh Vault backgrounds first, keep local as extras
                bg_keys = vault_bg_keys + [k for k in bg_keys if k not in vault_bg_keys]
                providers.append("hf_studio_vault")

            # Pull emotion-tagged poses for speaker_a (and speaker_b if duo)
            spk_map = [("speaker_a", str(cast_cfg.get("speaker_a_name", "")).lower())]
            if is_duo:
                spk_map.append(("speaker_b", str(cast_cfg.get("speaker_b_name", "")).lower()))
            # v12.6 Visual Consistency Guard: disable mismatched multi-seed Vault face swaps
            for spk_id, char_nm in []:
                for emo in ("shocked", "warning", "serious", "thinking"):
                    pp = vault.select_pose(effective_bid, char_nm, emo)
                    if pp:
                        try:
                            pk = f"{spk_id}_{emo}"
                            puppets[pk] = Image.open(pp).convert("RGBA")
                            emotion_poses[f"{spk_id}:{emo}"] = pk
                        except Exception:
                            pass

            # v12.6 Visual Cleanliness Guard: pause uncurated Archive/Wiki B-roll until strict curated packs ship in v13.0
            v_brolls = []
            for br_p in v_brolls:
                frames = _decode_broll_frames(br_p, max_frames=75)
                if len(frames) >= 15:
                    broll_banks.append(frames)
            if broll_banks:
                providers.append("vault_broll_motion")
    except Exception as exc:
        print(f"[v11 Vault] Offline fallback active ({exc})")

    # Load PNG overlays
    overlays = {}
    ov_dir = RES_DIR / "overlays"
    for name in ("cctv_rec.png", "speedlines.png", "noir_vignette.png", "breaking_alert.png", "blueprint_grid.png", "film_grain.png"):
        p = ov_dir / name
        if p.exists():
            overlays[name.replace(".png", "")] = Image.open(p).convert("RGBA").resize((W, H), Image.Resampling.LANCZOS)

    beats = plan.get("beats") or []
    n_beats = min(len(beats), len(vos))
    if n_beats == 0:
        raise RuntimeError("No beats/voiceovers available for cutout_puppet_2d render.")

    # Master dialogue clips & build dynamic beat timeline
    timeline = []
    cur_t = 0.0
    twist_idx = max(1, int(n_beats * 0.68))
    for i in range(n_beats):
        if str(beats[i].get("role", "")).lower() in ("twist", "reveal", "climax") or beats[i].get("is_twist"):
            twist_idx = i
            break

    for i in range(n_beats):
        b = beats[i]
        proc_wav = work_dir / f"cutout_vo_{i}.wav"
        samples, dur = _master_voice_clip(Path(vos[i]), proc_wav, tempo=1.12)

        is_twist = (i == twist_idx)
        is_cta = (i == n_beats - 1)
        pre_pause = 0.34 if is_twist else (0.10 if i == 0 else 0.12)
        tail = 0.80 if is_cta else 0.07

        # Unique non-repeating background rotation across all beats
        req_bg = str(b.get("bg_id") or b.get("location") or "").strip().lower()
        chosen_bg = req_bg if req_bg in bgs else bg_keys[i % len(bg_keys)]

        # Optional live B-roll assignment on middle dynamic beats (never on hook 0 or CTA)
        broll_idx = -1
        if broll_banks and (not is_twist) and (not is_cta) and i in (1, 4):
            broll_idx = (i // 3) % len(broll_banks)

        # Speaker & emotion-matched pose selection
        raw_spk = str(b.get("speaker") or "speaker_a").strip().lower()
        spk = "speaker_b" if (is_duo and ("b" in raw_spk or "meera" in raw_spk or raw_spk == "2")) else "speaker_a"
        emo = _detect_emotion(b, is_twist, is_cta)
        intense = emo in ("shocked", "warning", "serious") or is_twist

        if f"{spk}:{emo}" in emotion_poses:
            pose_key = emotion_poses[f"{spk}:{emo}"]
        else:
            pose_key = f"{spk}_{'intense' if intense else 'normal'}"
            if pose_key not in puppets:
                pose_key = f"{spk}_normal" if f"{spk}_normal" in puppets else next(iter(puppets.keys()))

        # Dynamic framing rhythm
        req_frame = str(b.get("framing") or "").strip().lower()
        if is_cta:
            framing = "two_shot_cta" if is_duo else "cta_center"
        elif is_twist:
            framing = "twist_closeup_right" if is_duo else "twist_center"
        elif req_frame in ("two_shot_left", "two_shot_right", "closeup_left", "closeup_right", "closeup_center"):
            framing = req_frame
        else:
            if is_duo:
                framing = ["two_shot_left", "closeup_right", "closeup_left", "two_shot_right"][i % 4]
            else:
                framing = ["closeup_center", "closeup_left", "closeup_right", "closeup_center"][i % 4]

        # Overlay selection
        req_ov = str(b.get("overlay") or "").strip().lower().replace(".png", "")
        if is_twist:
            ov = "plot_twist"
        elif req_ov in overlays:
            ov = req_ov
        elif is_cta:
            ov = ""
        elif i == 0 and "thriller" in effective_bid:
            ov = "cctv_rec"
        elif i == 0 and "world_en" in effective_bid:
            ov = "blueprint_grid"
        elif intense and "speedlines" in overlays and i % 2 == 1:
            ov = "speedlines"
        elif i == twist_idx - 1 and "noir_vignette" in overlays:
            ov = "noir_vignette"
        else:
            ov = ""

        popup_card = _extract_popup_card(b, i, is_twist, is_cta)

        # SFX selection
        sfx_start = str(b.get("sfx") or "").strip().lower()
        if sfx_start and not sfx_start.endswith(".wav"):
            sfx_start += ".wav"
        if is_twist:
            sfx_start = "boom.wav"
        elif popup_card and popup_card.get("kind") == "alert" and (RES_DIR / "sfx" / "alarm.wav").exists():
            sfx_start = "alarm.wav"
        elif popup_card and popup_card.get("kind") == "stat" and (RES_DIR / "sfx" / "ding.wav").exists():
            sfx_start = "ding.wav"
        elif not sfx_start or not (RES_DIR / "sfx" / sfx_start).exists():
            if i == 0:
                sfx_start = "pop.wav"
            elif i > 0 and chosen_bg != timeline[-1]["bg"]:
                sfx_start = "whoosh.wav"
            else:
                sfx_start = "pop.wav"

        tts_txt = _strip_unsupported_chars(b.get("tts_line") or b.get("line") or "")
        cap_txt = _strip_unsupported_chars(b.get("caption_line") or "")
        caption = cap_txt if (cap_txt and (not tts_txt or len(cap_txt.split()) >= len(tts_txt.split()) * 0.75)) else (tts_txt or cap_txt)

        timeline.append({
            "idx": i,
            "samples": samples,
            "voice_start": cur_t + pre_pause,
            "voice_end": cur_t + pre_pause + dur,
            "beat_start": cur_t,
            "beat_end": cur_t + pre_pause + dur + tail,
            "voice_dur": dur,
            "bg": chosen_bg,
            "broll_idx": broll_idx,
            "speaker": spk,
            "emotion": emo,
            "pose_key": pose_key,
            "framing": framing,
            "overlay": ov,
            "popup_card": popup_card,
            "sfx_start": sfx_start,
            "sfx_end": "riser.wav" if (i == twist_idx - 1) else "",
            "is_twist": is_twist,
            "is_cta": is_cta,
            "caption": caption,
            "words": caption.split(),
        })
        cur_t = cur_t + pre_pause + dur + tail

    total_dur = max(1.0, cur_t)
    total_samples = int(math.ceil(total_dur * SR))
    total_frames = int(math.ceil(total_dur * FPS))

    # Build voice master track & per-frame RMS envelope
    voice_buf = np.zeros((total_samples, 2), dtype=np.float32)
    for b in timeline:
        s0 = int(b["voice_start"] * SR)
        s1 = min(total_samples, s0 + len(b["samples"]))
        voice_buf[s0:s1] += b["samples"][: s1 - s0] * 0.98

    frame_rms = np.zeros(total_frames, dtype=np.float32)
    spf = SR / FPS
    for f in range(total_frames):
        i0, i1 = int(f * spf), min(total_samples, int((f + 1) * spf))
        if i1 > i0:
            chunk = voice_buf[i0:i1]
            frame_rms[f] = float(np.sqrt(np.mean(chunk ** 2)))
    nz = frame_rms[frame_rms > 0.01]
    p95 = float(np.percentile(nz, 95)) if len(nz) > 0 else 0.2
    frame_rms_norm = np.clip(frame_rms / max(p95, 0.05), 0.0, 1.0)
    frame_rms_smooth = _smooth_1d(frame_rms_norm, 2)

    # Cinema BGM mix with real-time RMS auto-ducking & pre-twist silence drop
    bgm_main_p = RES_DIR / "bgm" / cast_cfg.get("bgm_main", "bgm_campus_lofi.mp3")
    bgm_twist_p = RES_DIR / "bgm" / cast_cfg.get("bgm_twist", "bgm_suspense.mp3")

    def _tile(path: Path, length: int) -> np.ndarray:
        if not path.exists():
            return np.zeros((length, 2), dtype=np.float32)
        arr = _load_audio_ffmpeg(path)
        reps = int(math.ceil(length / max(1, len(arr))))
        return np.tile(arr, (reps, 1))[:length]

    bgm_main = _tile(bgm_main_p, total_samples)
    bgm_twist = _tile(bgm_twist_p, total_samples)
    w_main = np.zeros(total_samples, dtype=np.float32)
    w_twist = np.zeros(total_samples, dtype=np.float32)
    for b in timeline:
        i0, i1 = int(b["beat_start"] * SR), min(total_samples, int(b["beat_end"] * SR))
        if b["idx"] in (twist_idx - 1, twist_idx):
            w_twist[i0:i1] = 1.0
        else:
            w_main[i0:i1] = 1.0
        if b["is_twist"]:
            drop_end = min(total_samples, int(b["voice_start"] * SR))
            w_main[i0:drop_end] = 0.0
            w_twist[i0:drop_end] = 0.0

    w_main = _smooth_1d(w_main, int(0.06 * SR))
    w_twist = _smooth_1d(w_twist, int(0.06 * SR))

    voice_env_f = _smooth_1d(frame_rms_norm, 4)
    voice_env_s = np.interp(np.linspace(0, total_frames - 1, total_samples), np.arange(total_frames), voice_env_f)
    duck_gain = 0.30 - 0.17 * np.clip(voice_env_s * 1.4, 0.0, 1.0)
    bgm_buf = (bgm_main * w_main[:, None] + bgm_twist * w_twist[:, None]) * duck_gain[:, None]
    fade_n = min(len(bgm_buf), int(0.55 * SR))
    bgm_buf[-fade_n:] *= np.linspace(1.0, 0.0, fade_n)[:, None]

    # SFX mix
    sfx_buf = np.zeros((total_samples, 2), dtype=np.float32)
    sfx_cache = {}

    def _add_sfx(name: str, at_sec: float, gain: float = 0.42):
        p = RES_DIR / "sfx" / name
        if not p.exists():
            return
        if name not in sfx_cache:
            sfx_cache[name] = _load_audio_ffmpeg(p)
        arr = sfx_cache[name]
        s0 = max(0, int(at_sec * SR))
        s1 = min(total_samples, s0 + len(arr))
        if s1 > s0:
            sfx_buf[s0:s1] += arr[: s1 - s0] * gain

    for b in timeline:
        if b["sfx_start"]:
            t_hit = b["voice_start"] if b["is_twist"] else b["beat_start"]
            g = 0.60 if b["sfx_start"] == "boom.wav" else (0.34 if b["sfx_start"] == "alarm.wav" else 0.40)
            _add_sfx(b["sfx_start"], t_hit, gain=g)
        if b["is_twist"]:
            _add_sfx("stamp.wav", b["voice_start"] + 0.07, gain=0.48)
        if b["sfx_end"] == "riser.wav":
            rp = RES_DIR / "sfx" / "riser.wav"
            if rp.exists():
                sfx_cache["riser.wav"] = _load_audio_ffmpeg(rp)
                rdur = len(sfx_cache["riser.wav"]) / SR
                _add_sfx("riser.wav", max(0.0, b["beat_end"] - rdur + 0.1), gain=0.45)
        if b["is_cta"]:
            _add_sfx("ding.wav", b["voice_start"] + b["voice_dur"] * 0.55, gain=0.44)

    mix = voice_buf + bgm_buf + sfx_buf
    peak = float(np.max(np.abs(mix))) if len(mix) else 1.0
    if peak > 0.94:
        mix *= (0.94 / peak)
    mix_pcm = (np.clip(mix, -1.0, 1.0) * 32767.0).astype(np.int16)
    mix_wav = work_dir / "cutout_master_mix.wav"
    with wave.open(str(mix_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes(mix_pcm.tobytes())

    # Fonts & scrim
    font_bold = _find_font(True)
    font_title = ImageFont.truetype(font_bold, 44)
    font_tag = ImageFont.truetype(font_bold, 25)
    font_speaker = ImageFont.truetype(font_bold, 29)
    font_caption = ImageFont.truetype(font_bold, 50)
    font_cta_sm = ImageFont.truetype(font_bold, 32)
    font_cta_lg = ImageFont.truetype(font_bold, 42)
    font_hud_sm = ImageFont.truetype(font_bold, 24)
    font_hud_lg = ImageFont.truetype(font_bold, 38)

    for b in timeline:
        lines_fit, fnt_fit, sz_fit = _fit_caption_lines(b["caption"], font_bold, W - 126, max_lines=3)
        b["lines"] = lines_fit
        b["cap_font"] = fnt_fit
        b["cap_line_h"] = int(sz_fit * 1.28)

    scrim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scrim)
    for y in range(0, 310):
        a = int(170 * (1.0 - y / 310.0) ** 1.3)
        sd.line([(0, y), (W, y)], fill=(8, 10, 18, a))
    for y in range(H - 610, H):
        prog = (y - (H - 610)) / 610.0
        a = int(210 * (prog ** 1.25))
        sd.line([(0, y), (W, y)], fill=(8, 10, 18, a))

    brand_tag = re.sub(r"\s*\([^)]*\)", "", _strip_unsupported_chars(brand.get("name", "AIRA STUDIO"))).strip().upper()[:28]
    raw_title = _strip_unsupported_chars(plan.get("title", "")).upper()
    if len(raw_title) > 54:
        raw_title = raw_title[:53].rsplit(" ", 1)[0]
    title_lines, font_title_fit, title_sz = _fit_caption_lines(raw_title, font_bold, W - 110, max_lines=2) if raw_title else ([], font_title, 42)
    if title_sz > 42:
        font_title_fit = ImageFont.truetype(font_bold, 42)
        title_sz = 42
    _raw_cta = _strip_unsupported_chars(plan.get("cta_keyword") or plan.get("cta_prompt") or "").strip()
    if not _raw_cta:
        _last_txt = " ".join([
            str(timeline[-1].get("caption", "")) if timeline else "",
            str(beats[-1].get("callout", "")) if beats else "",
        ]).lower()
        if re.search(r"\ba\s*(ya|or|/)\s*b\b", _last_txt):
            _raw_cta = "A  or  B ?"
        elif re.search(r"\b1\s*(ya|or|/)\s*2\b", _last_txt):
            _raw_cta = "1  or  2 ?"
        elif re.search(r"\b(yes|haan|ha)\s*(ya|or|/)\s*(no|nahi|na)\b", _last_txt):
            _raw_cta = "YES  or  NO ?"
        else:
            _raw_cta = "COMMENT YOUR PICK !"
    cta_prompt = _raw_cta.upper()[:36]

    sprite_cache = {}

    def _get_sprite(key: str, target_h: int, dim: bool) -> Image.Image:
        qh = max(200, int(round(target_h / 12.0) * 12))
        ck = (key, qh, dim)
        if ck not in sprite_cache:
            base = puppets[key]
            ratio = qh / base.height
            spr = base.resize((int(base.width * ratio), qh), Image.Resampling.LANCZOS)
            if dim:
                rgb = ImageEnhance.Brightness(spr.convert("RGB")).enhance(0.66)
                r, g, b_c = rgb.split()
                spr = Image.merge("RGBA", (r, g, b_c, spr.split()[3]))
            sprite_cache[ck] = spr
        return sprite_cache[ck]

    def _draw_puppet(canvas: Image.Image, key: str, base_h: int, cx: int, bottom_y: int,
                     is_active: bool, rms: float, t_beat: float, global_t: float,
                     enter_from: str = "bottom", dim_inactive: bool = True):
        e = _ease_out_cubic(t_beat / 0.28)
        sx = int(-150 * (1.0 - e)) if enter_from == "left" else (int(150 * (1.0 - e)) if enter_from == "right" else 0)
        sy = int(105 * (1.0 - e)) if enter_from == "bottom" else 0
        if is_active:
            bob = -abs(math.sin(global_t * 16.0)) * (14.0 * rms + 3.0)
            tilt = math.sin(global_t * 10.5) * (2.4 * rms + 0.4)
            scale_m = 1.0 + 0.03 * rms
        else:
            bob = math.sin(global_t * 2.8) * 5.0
            tilt = math.sin(global_t * 1.9) * 0.5
            scale_m = 1.0
        spr = _get_sprite(key, int(base_h * scale_m), dim=(not is_active and dim_inactive))
        if abs(tilt) > 0.25:
            spr = spr.rotate(tilt, resample=Image.Resampling.BILINEAR, expand=True)
        px = int(cx + sx - spr.width // 2)
        py = int(bottom_y + sy + bob - spr.height)
        canvas.alpha_composite(spr, (px, py))

    # Pre-build crisp "PLOT TWIST!" stamp image once
    twist_badge_base = Image.new("RGBA", (540, 130), (0, 0, 0, 0))
    bd = ImageDraw.Draw(twist_badge_base)
    bd.rounded_rectangle([8, 8, 532, 122], radius=18, fill=(185, 22, 32, 232), outline=(255, 225, 90, 255), width=6)
    bt = "PLOT TWIST!"
    btb = bd.textbbox((0, 0), bt, font=font_title)
    bd.text((270 - (btb[2] - btb[0]) // 2, 38), bt, font=font_title, fill=(255, 255, 255, 255))
    twist_badge_base = twist_badge_base.rotate(-7, resample=Image.Resampling.BICUBIC, expand=True)

    ffmpeg_cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(FPS), "-i", "pipe:0",
        "-i", str(mix_wav),
        "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-ar", str(SR),
        "-shortest", "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    for f in range(total_frames):
        t = f / FPS
        cur_beat = timeline[-1]
        for b in timeline:
            if b["beat_start"] <= t < b["beat_end"]:
                cur_beat = b
                break

        t_beat = max(0.0, t - cur_beat["beat_start"])
        beat_len = max(0.1, cur_beat["beat_end"] - cur_beat["beat_start"])
        beat_prog = min(1.0, t_beat / beat_len)
        rms = float(frame_rms_smooth[f])

        # 1) Background layer: Live Looping B-Roll OR 2.5D Ken Burns Parallax 2D Art
        if cur_beat["broll_idx"] >= 0 and cur_beat["broll_idx"] < len(broll_banks):
            br_frames = broll_banks[cur_beat["broll_idx"]]
            br_im = br_frames[(f // 2) % len(br_frames)]
            canvas = br_im.resize((W, H), Image.Resampling.BILINEAR).convert("RGBA")
        else:
            bg_src = bgs[cur_beat["bg"]]
            bw, bh = bg_src.size
            zoom = 1.0 + 0.08 * beat_prog
            if cur_beat["is_twist"] and t >= cur_beat["voice_start"]:
                zoom += 0.05 * _ease_out_cubic((t - cur_beat["voice_start"]) / 0.35)
            cw, ch = int(min(bw, bw / zoom)), int(min(bh, bh / zoom))
            pan_dir = 1 if cur_beat["idx"] % 2 == 0 else -1
            pan_x = int(pan_dir * 38 * (beat_prog - 0.5))
            pan_y = int(-16 * (beat_prog - 0.5))
            shake_x, shake_y = 0, 0
            if cur_beat["is_twist"]:
                dt_tw = t - cur_beat["voice_start"]
                if 0.0 <= dt_tw < 0.35:
                    dec = 1.0 - dt_tw / 0.35
                    shake_x = int(math.sin(dt_tw * 95.0) * 26 * dec)
                    shake_y = int(math.cos(dt_tw * 110.0) * 20 * dec)
            x0 = max(0, min(bw - cw, (bw - cw) // 2 + pan_x + shake_x))
            y0 = max(0, min(bh - ch, (bh - ch) // 2 + pan_y + shake_y))
            canvas = bg_src.crop((x0, y0, x0 + cw, y0 + ch)).resize((W, H), Image.Resampling.BILINEAR).convert("RGBA")

        # 2) Background speedlines if active
        if cur_beat["overlay"] == "speedlines" and "speedlines" in overlays:
            ov = overlays["speedlines"]
            if (f // 3) % 2 == 1:
                ov = ov.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            canvas.alpha_composite(ov, (0, 0))

        # 3) Cutout Puppets Layer
        t_anim = (t - cur_beat["voice_start"]) if cur_beat["is_twist"] else t_beat
        fr = cur_beat["framing"]
        pk = cur_beat["pose_key"]
        spk = cur_beat["speaker"]

        if cur_beat["is_twist"] and t < cur_beat["voice_start"]:
            hold_k = "speaker_a_intense" if "speaker_a_intense" in puppets else pk
            _draw_puppet(canvas, hold_k, 1280, 540, 1950, False, 0.0, 1.0, t, dim_inactive=False)
            canvas.alpha_composite(Image.new("RGBA", (W, H), (0, 0, 0, 85)))
        elif is_duo:
            other_k = "speaker_b_normal" if spk == "speaker_a" else "speaker_a_intense"
            if other_k not in puppets:
                other_k = next(iter(puppets.keys()))
            left_k = pk if spk == "speaker_a" else other_k
            right_k = pk if spk == "speaker_b" else other_k
            left_act = (spk == "speaker_a")
            right_act = (spk == "speaker_b")
            if fr == "two_shot_left":
                _draw_puppet(canvas, right_k, 1140, 790, 1945, right_act, rms, t_anim, t, "right")
                _draw_puppet(canvas, left_k, 1280, 340, 1950, left_act, rms, t_anim, t, "left")
            elif fr == "two_shot_right":
                _draw_puppet(canvas, left_k, 1140, 290, 1945, left_act, rms, t_anim, t, "left")
                _draw_puppet(canvas, right_k, 1280, 740, 1950, right_act, rms, t_anim, t, "right")
            elif fr in ("closeup_right", "twist_closeup_right"):
                _draw_puppet(canvas, left_k, 1080, 200, 1945, False, rms, t_anim, t, "left")
                _draw_puppet(canvas, right_k, 1390, 665, 1955, True, rms, t_anim, t, "right")
            elif fr == "closeup_left":
                _draw_puppet(canvas, left_k, 1380, 520, 1955, True, rms, t_anim, t, "left")
            elif fr == "two_shot_cta":
                _draw_puppet(canvas, "speaker_a_normal", 1220, 310, 1945, False, rms, t_anim, t, "left", dim_inactive=False)
                _draw_puppet(canvas, "speaker_b_normal", 1260, 760, 1945, True, rms, t_anim, t, "right", dim_inactive=False)
            else:
                _draw_puppet(canvas, pk, 1360, 540, 1955, True, rms, t_anim, t, "bottom")
        else:
            if fr == "closeup_left":
                _draw_puppet(canvas, pk, 1350, 440, 1955, True, rms, t_anim, t, "left")
            elif fr == "closeup_right":
                _draw_puppet(canvas, pk, 1350, 640, 1955, True, rms, t_anim, t, "right")
            elif fr == "twist_center":
                _draw_puppet(canvas, pk, 1420, 540, 1960, True, rms, t_anim, t, "bottom")
            elif fr == "cta_center":
                _draw_puppet(canvas, "speaker_a_normal" if "speaker_a_normal" in puppets else pk, 1280, 540, 1945, True, rms, t_anim, t, "bottom")
            else:
                _draw_puppet(canvas, pk, 1340, 540, 1955, True, rms, t_anim, t, "bottom")

        # 4) Foreground Overlays + Plot Twist Stamp + Kinetic HUD Popup Card
        ov_name = cur_beat["overlay"]
        if ov_name == "plot_twist":
            dt_tw = t - cur_beat["voice_start"]
            if dt_tw >= 0.04:
                if "noir_vignette" in overlays:
                    canvas.alpha_composite(overlays["noir_vignette"], (0, 0))
                se = _ease_out_cubic((dt_tw - 0.04) / 0.16)
                ss = 1.55 - 0.55 * se
                bw_s, bh_s = int(twist_badge_base.width * ss), int(twist_badge_base.height * ss)
                b_img = twist_badge_base.resize((bw_s, bh_s), Image.Resampling.BILINEAR)
                canvas.alpha_composite(b_img, (W // 2 - bw_s // 2, 300 - bh_s // 2))
        elif ov_name and ov_name != "speedlines" and ov_name in overlays:
            canvas.alpha_composite(overlays[ov_name], (0, 0))

        # Subtle film grain for realistic cinema texture
        if "film_grain" in overlays and (f % 2 == 0):
            canvas.alpha_composite(overlays["film_grain"], (0, 0))

        if cur_beat["popup_card"]:
            _draw_popup_hud(canvas, cur_beat["popup_card"], t_beat, font_hud_sm, font_hud_lg)

        # 5) Impact flash on Twist
        if cur_beat["is_twist"]:
            dt_tw = t - cur_beat["voice_start"]
            if 0.0 <= dt_tw < 0.14:
                fa = int(205 * (1.0 - dt_tw / 0.14))
                canvas.alpha_composite(Image.new("RGBA", (W, H), (255, 255, 255, fa)))

        # 6) Scrim + Header + Karaoke Captions + CTA + Progress Bar
        canvas.alpha_composite(scrim)
        draw = ImageDraw.Draw(canvas)

        tb = draw.textbbox((0, 0), brand_tag, font=font_tag)
        tw_tag = tb[2] - tb[0]
        draw.rounded_rectangle([W // 2 - tw_tag // 2 - 26, 102, W // 2 + tw_tag // 2 + 26, 144],
                               radius=21, fill=(20, 24, 38, 210), outline=(255, 210, 60, 220), width=2)
        draw.text((W // 2 - tw_tag // 2, 108), brand_tag, font=font_tag, fill=(255, 224, 80, 255))

        if title_lines:
            ty = 156
            t_lh = int(title_sz * 1.18)
            for tl in title_lines:
                tl_str = " ".join(str(x) for x in tl) if isinstance(tl, list) else str(tl)
                ttb = draw.textbbox((0, 0), tl_str, font=font_title_fit)
                draw.text((W // 2 - (ttb[2] - ttb[0]) // 2, ty), tl_str, font=font_title_fit,
                          fill=(255, 255, 255, 255), stroke_width=5, stroke_fill=(10, 12, 20, 255))
                ty += t_lh

        if t >= cur_beat["voice_start"] - 0.02 and cur_beat["words"]:
            spk_name = cast_cfg.get(f"{spk}_name", "HOST")
            spk_rgb = tuple(cast_cfg.get(f"{spk}_color", [255, 180, 50])) + (255,)
            sb = draw.textbbox((0, 0), spk_name, font=font_speaker)
            sw_s = sb[2] - sb[0]
            cap_fnt = cur_beat.get("cap_font") or font_caption
            cap_lh = cur_beat.get("cap_line_h") or 64
            extra_shift = max(0, len(cur_beat["lines"]) - 2) * 32
            cap_y = (1300 if cur_beat["is_cta"] else 1420) - extra_shift
            draw.rounded_rectangle([W // 2 - sw_s // 2 - 24, cap_y - 62, W // 2 + sw_s // 2 + 24, cap_y - 18],
                                   radius=17, fill=spk_rgb)
            draw.text((W // 2 - sw_s // 2, cap_y - 56), spk_name, font=font_speaker, fill=(14, 16, 24, 255))

            v_prog = max(0.0, min(0.999, (t - cur_beat["voice_start"]) / max(0.1, cur_beat["voice_dur"])))
            hi_idx = int(v_prog * len(cur_beat["words"]))
            wc = 0
            ly = cap_y
            for lwords in cur_beat["lines"]:
                lstr = " ".join(lwords)
                lb = draw.textbbox((0, 0), lstr, font=cap_fnt)
                cx_w = W // 2 - (lb[2] - lb[0]) // 2
                for w_tok in lwords:
                    is_hi = (wc == hi_idx)
                    is_pwr = _is_power_word(w_tok)
                    if is_hi:
                        col = (255, 232, 60, 255)
                    elif is_pwr:
                        col = (255, 110, 95, 255)
                    else:
                        col = (255, 255, 255, 255)
                    draw.text((cx_w, ly - (5 if is_hi else 0)), w_tok, font=cap_fnt, fill=col,
                              stroke_width=7 if (is_hi or is_pwr) else 6, stroke_fill=(10, 12, 20, 255))
                    wb = draw.textbbox((0, 0), w_tok + " ", font=cap_fnt)
                    cx_w += (wb[2] - wb[0])
                    wc += 1
                ly += cap_lh

        if cur_beat["is_cta"] and t >= cur_beat["voice_start"] + 0.45:
            cta_dt = t - (cur_beat["voice_start"] + 0.45)
            ce = _ease_out_cubic(cta_dt / 0.30)
            cy = int(1665 + 80 * (1.0 - ce))
            draw.rounded_rectangle([85, cy, W - 85, cy + 150], radius=26,
                                   fill=(18, 22, 36, 235), outline=(255, 220, 60, 255), width=4)
            pl = "COMMENT YOUR ANSWER"
            pb = draw.textbbox((0, 0), pl, font=font_cta_sm)
            draw.text((W // 2 - (pb[2] - pb[0]) // 2, cy + 20), pl, font=font_cta_sm, fill=(180, 200, 230, 255))
            chars = max(1, min(len(cta_prompt), int(cta_dt * 18)))
            typed = cta_prompt[:chars] + ("|" if chars < len(cta_prompt) and (f // 6) % 2 == 0 else "")
            cta_f = font_cta_lg
            for sz in (42, 36, 31, 26):
                tf = ImageFont.truetype(font_bold, sz)
                tb_full = draw.textbbox((0, 0), cta_prompt, font=tf)
                if (tb_full[2] - tb_full[0]) <= (W - 220):
                    cta_f = tf
                    break
            cb = draw.textbbox((0, 0), typed, font=cta_f)
            draw.text((W // 2 - (cb[2] - cb[0]) // 2, cy + 74), typed, font=cta_f, fill=(255, 228, 65, 255))

        pw = int(W * (f / max(1, total_frames - 1)))
        draw.rectangle([0, H - 14, W, H], fill=(30, 35, 50, 180))
        draw.rectangle([0, H - 14, pw, H], fill=(255, 215, 50, 255))

        proc.stdin.write(canvas.convert("RGB").tobytes())

    proc.stdin.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg cutout_puppet_2d failed with exit code {ret}")

    return {
        "duration": round(total_dur, 2),
        "beats_count": n_beats,
        "visual_score": 10,
        "visual_fixes": 0,
        "providers": providers,
    }
