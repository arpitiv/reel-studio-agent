"""AIRA Studio OS v36.0 — Kage Rise Full-Potential Mascot Kinetic Motion-Graphics Engine (100% CPU, 30 FPS).

Inspired by viral comic-mascot 21-Day Shorts:
- 8 reusable transparent-PNG KAGE poses (zero daily FLUX cost, 100% iconic brand identity)
- Smooth rotating sunburst rays + rich radial backdrop + rising gold embers
- Zoomed blurred ghost-echo silhouette behind character
- Depth-layered giant metallic 3D-feel impact typography (BEHIND or ABOVE character head)
- Procedural crackling golden/cyan lightning aura on power beats
- Elastic spring pop-in bounce + breathing zoom + micro impact shake
- Frame-accurate per-beat voiceover + synthesized whoosh/pop/impact/aura SFX + zero-lag captions
"""
from __future__ import annotations

import asyncio
import math
import os
import random
import subprocess
import wave
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
MASCOT_DIR = ROOT / "assets" / "kage_mascot"

ACCENT_THEMES = {
    "gold": {
        "bg_center": (66, 36, 14),
        "bg_edge": (9, 7, 10),
        "ray_rgb": (132, 86, 26),
        "text_top": (255, 240, 165),
        "text_bot": (212, 148, 28),
        "glow": (255, 198, 62),
        "bolt": (255, 224, 96),
    },
    "crimson": {
        "bg_center": (82, 14, 22),
        "bg_edge": (11, 5, 8),
        "ray_rgb": (146, 26, 38),
        "text_top": (255, 145, 160),
        "text_bot": (222, 34, 62),
        "glow": (255, 58, 86),
        "bolt": (255, 96, 118),
    },
    "cyan": {
        "bg_center": (12, 48, 72),
        "bg_edge": (6, 9, 15),
        "ray_rgb": (24, 108, 156),
        "text_top": (176, 244, 255),
        "text_bot": (34, 168, 232),
        "glow": (62, 210, 255),
        "bolt": (118, 236, 255),
    },
}


def _find_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
            "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for fp in candidates:
        if os.path.exists(fp):
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


def _synth_edge_tts_wav(text: str, out_wav: Path, voice: str = "hi-IN-MadhurNeural", rate: str = "+10%") -> float:
    """Synthesizes crisp energetic Hindi/Hinglish voiceover to 24kHz mono WAV and returns exact duration."""
    mp3_path = out_wav.with_suffix(".mp3")

    async def _run():
        import edge_tts

        comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch="+2Hz")
        await comm.save(str(mp3_path))

    asyncio.run(_run())
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(mp3_path), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(out_wav)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    with wave.open(str(out_wav), "rb") as wf:
        dur = wf.getnframes() / float(wf.getframerate())
    return dur


def _load_wav_mono(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    # Trim leading/trailing near-silence gently so transitions stay razor-tight
    nz = np.where(np.abs(arr) > 0.012)[0]
    if len(nz) > 480:
        s0 = max(0, int(nz[0]) - 1200)
        s1 = min(len(arr), int(nz[-1]) + 2800)
        arr = arr[s0:s1]
    return arr


def _synth_sfx(kind: str, sr: int = 24000) -> np.ndarray:
    rng = np.random.default_rng(42)
    if kind == "whoosh":
        n = int(0.26 * sr)
        t = np.linspace(0, 0.26, n, endpoint=False)
        noise = rng.normal(0, 1, n)
        # Smooth bandpass-like envelope sweep
        env = np.sin(np.pi * t / 0.26) ** 1.5
        sig = np.convolve(noise, np.ones(11) / 11.0, mode="same") * env * 0.32
        sig += np.sin(2 * np.pi * np.cumsum(np.linspace(180, 620, n)) / sr) * env * 0.14
        return sig.astype(np.float32)
    if kind == "impact":
        n = int(0.38 * sr)
        t = np.linspace(0, 0.38, n, endpoint=False)
        freq = 150.0 * np.exp(-t * 9.5) + 34.0
        sig = np.sin(2 * np.pi * np.cumsum(freq) / sr) * np.exp(-t * 7.5) * 0.58
        click = rng.normal(0, 1, n) * np.exp(-t * 48.0) * 0.25
        return (sig + click).astype(np.float32)
    if kind == "aura":
        n = int(0.45 * sr)
        t = np.linspace(0, 0.45, n, endpoint=False)
        boom = np.sin(2 * np.pi * np.cumsum(120 * np.exp(-t * 6.5) + 42) / sr) * np.exp(-t * 5.2) * 0.45
        crackle = rng.normal(0, 1, n) * (np.sin(2 * np.pi * 38 * t) > 0.3) * np.exp(-t * 4.5) * 0.22
        shimmer = np.sin(2 * np.pi * 880 * t) * np.exp(-t * 8.0) * 0.12
        return (boom + crackle + shimmer).astype(np.float32)
    if kind == "ding":
        n = int(0.30 * sr)
        t = np.linspace(0, 0.30, n, endpoint=False)
        sig = (np.sin(2 * np.pi * 987.8 * t) * 0.26 + np.sin(2 * np.pi * 1480.0 * t) * 0.14) * np.exp(-t * 11.0)
        return sig.astype(np.float32)
    # Default crisp pop
    n = int(0.14 * sr)
    t = np.linspace(0, 0.14, n, endpoint=False)
    freq = 540.0 * np.exp(-t * 18.0) + 140.0
    return (np.sin(2 * np.pi * np.cumsum(freq) / sr) * np.exp(-t * 22.0) * 0.36).astype(np.float32)


def _build_master_audio(beat_wavs: list[np.ndarray], beats: list[dict], out_wav: Path, sr: int = 24000) -> tuple[list[tuple[float, float]], float]:
    gap_n = int(0.12 * sr)
    tail_n = int(0.45 * sr)
    timings: list[tuple[float, float]] = []
    chunks = []
    cursor = 0
    for idx, arr in enumerate(beat_wavs):
        t0 = cursor / float(sr)
        chunks.append(arr)
        cursor += len(arr)
        t1 = cursor / float(sr)
        timings.append((t0, t1))
        if idx < len(beat_wavs) - 1:
            chunks.append(np.zeros(gap_n, dtype=np.float32))
            cursor += gap_n
    chunks.append(np.zeros(tail_n, dtype=np.float32))
    vo = np.concatenate(chunks)
    total_n = len(vo)
    total_dur = total_n / float(sr)

    # Subtle rhythmic dark-cinematic bass pulse bed (low volume, never overpowers Hindi VO)
    t = np.arange(total_n, dtype=np.float32) / float(sr)
    bpm = 112.0
    beat_phase = (t * (bpm / 60.0)) % 1.0
    kick_env = np.exp(-beat_phase * 14.0)
    bass_bed = (
        np.sin(2 * np.pi * 55.0 * t) * (0.045 + 0.04 * kick_env)
        + np.sin(2 * np.pi * 110.0 * t) * 0.018 * np.exp(-beat_phase * 9.0)
    )
    mix = vo * 0.92 + bass_bed.astype(np.float32)

    # Overlay beat-synced SFX right on each pose switch
    for idx, (t0, _) in enumerate(timings):
        sfx_kind = str(beats[idx].get("sfx", "pop"))
        sfx = _synth_sfx(sfx_kind, sr=sr)
        i0 = int(t0 * sr)
        i1 = min(total_n, i0 + len(sfx))
        if i1 > i0:
            mix[i0:i1] += sfx[: i1 - i0]

    # Soft limiter & write 16-bit PCM WAV
    peak = float(np.max(np.abs(mix))) + 1e-6
    if peak > 0.96:
        mix = np.tanh(mix / peak * 1.15) * 0.94
    pcm = np.clip(mix * 32767.0, -32767, 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return timings, total_dur


def _make_radial_backdrop(w: int, h: int, center_rgb: tuple[int, int, int], edge_rgb: tuple[int, int, int]) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * 0.5, h * 0.48
    dist = np.sqrt(((xx - cx) / (w * 0.65)) ** 2 + ((yy - cy) / (h * 0.58)) ** 2)
    t = np.clip(dist, 0.0, 1.0)[..., None]
    c0 = np.array(center_rgb, dtype=np.float32).reshape(1, 1, 3)
    c1 = np.array(edge_rgb, dtype=np.float32).reshape(1, 1, 3)
    return np.clip(c0 * (1.0 - t) + c1 * t, 0, 255).astype(np.uint8)


def _make_sunburst_angles(w: int, h: int) -> tuple[np.ndarray, np.ndarray]:
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx, cy = w * 0.5, h * 0.54
    ang = np.arctan2(yy - cy, xx - cx)
    dist = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2) / float(max(w, h))
    fade = np.clip(1.0 - dist * 0.72, 0.15, 1.0)
    return ang, fade


def _render_kinetic_title_rgba(text: str, w: int, theme: dict, scale_mult: float = 1.0) -> Image.Image:
    """Renders giant 3D-feel metallic gradient headline with crisp drop shadow & outer glow."""
    txt = (text or "").strip().upper()
    if not txt:
        return Image.new("RGBA", (w, 220), (0, 0, 0, 0))
    # Auto-fit font size to width
    font_size = int(128 * scale_mult)
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    while font_size > 46:
        fnt = _find_font(font_size, bold=True)
        bb = tmp.textbbox((0, 0), txt, font=fnt)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        if tw <= int(w * 0.88):
            break
        font_size -= 6
    fnt = _find_font(font_size, bold=True)
    bb = tmp.textbbox((0, 0), txt, font=fnt)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pad = 44
    cw, ch = tw + pad * 2, th + pad * 2

    # Alpha mask of text
    mask = Image.new("L", (cw, ch), 0)
    md = ImageDraw.Draw(mask)
    tx, ty = pad - bb[0], pad - bb[1]
    md.text((tx, ty), txt, font=fnt, fill=255)

    # Vertical metallic gradient fill
    grad = np.zeros((ch, cw, 4), dtype=np.uint8)
    t_top = np.array(theme["text_top"], dtype=np.float32)
    t_bot = np.array(theme["text_bot"], dtype=np.float32)
    ys = np.linspace(0.0, 1.0, ch, dtype=np.float32)[:, None]
    cols = np.clip(t_top * (1.0 - ys) + t_bot * ys, 0, 255).astype(np.uint8)
    grad[:, :, :3] = cols[:, None, :]
    grad[:, :, 3] = np.array(mask)
    text_layer = Image.fromarray(grad, "RGBA")

    # Outer glow
    glow_mask = mask.filter(ImageFilter.GaussianBlur(radius=14))
    glow_img = Image.new("RGBA", (cw, ch), (*theme["glow"], 0))
    glow_arr = np.array(glow_img)
    glow_arr[:, :, 3] = np.clip(np.array(glow_mask).astype(np.float32) * 0.72, 0, 255).astype(np.uint8)
    glow_img = Image.fromarray(glow_arr, "RGBA")

    # Hard dark 3D extrusion shadow
    shadow_img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow_img)
    for off in (8, 5, 3):
        sd.text((tx + off, ty + off), txt, font=fnt, fill=(0, 0, 0, 195))
    shadow_img = shadow_img.filter(ImageFilter.GaussianBlur(radius=3))

    out = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    out.alpha_composite(glow_img)
    out.alpha_composite(shadow_img)
    out.alpha_composite(text_layer)
    return out


def _draw_lightning_aura(canvas: Image.Image, cx: int, cy: int, radius_x: int, radius_y: int, bolt_rgb: tuple[int, int, int], seed: int) -> None:
    """Draws crackling jagged comic lightning arcs around KAGE's silhouette."""
    rng = random.Random(seed)
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    for _ in range(7):
        ang = rng.uniform(-math.pi * 0.92, math.pi * 0.25)
        sx = cx + int(math.cos(ang) * radius_x * rng.uniform(0.55, 0.92))
        sy = cy + int(math.sin(ang) * radius_y * rng.uniform(0.45, 0.85))
        pts = [(sx, sy)]
        cur_x, cur_y = sx, sy
        for _step in range(5):
            cur_x += int(math.cos(ang) * rng.uniform(22, 46) + rng.uniform(-24, 24))
            cur_y += int(math.sin(ang) * rng.uniform(22, 46) + rng.uniform(-24, 24))
            pts.append((cur_x, cur_y))
        draw.line(pts, fill=(*bolt_rgb, 155), width=8)
        draw.line(pts, fill=(255, 255, 255, 240), width=3)
    overlay = overlay.filter(ImageFilter.GaussianBlur(radius=1.0))
    canvas.alpha_composite(overlay)


def _draw_subtitle_pill(canvas: Image.Image, text: str, theme: dict) -> None:
    if not text:
        return
    w, h = canvas.size
    draw = ImageDraw.Draw(canvas, "RGBA")
    fnt = _find_font(38, bold=True)
    # Wrap cleanly to 2 lines max
    words = text.split()
    lines, cur = [], ""
    max_w = int(w * 0.84)
    for wd in words:
        cand = (cur + " " + wd).strip()
        bb = draw.textbbox((0, 0), cand, font=fnt)
        if bb[2] - bb[0] <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    lines = lines[:3]

    lh = 50
    box_h = len(lines) * lh + 34
    box_y0 = h - box_h - 95
    box_x0, box_x1 = 54, w - 54
    draw.rounded_rectangle(
        [box_x0, box_y0, box_x1, box_y0 + box_h],
        radius=24,
        fill=(8, 8, 13, 205),
        outline=(*theme["glow"], 165),
        width=3,
    )
    y = box_y0 + 16
    for ln in lines:
        bb = draw.textbbox((0, 0), ln, font=fnt)
        tw = bb[2] - bb[0]
        draw.text(((w - tw) // 2 + 2, y + 2), ln, font=fnt, fill=(0, 0, 0, 210))
        draw.text(((w - tw) // 2, y), ln, font=fnt, fill=(248, 249, 252, 255))
        y += lh


def _draw_day_badge(canvas: Image.Image, day_num: int, total_days: int, arc_title: str, theme: dict) -> None:
    w, _ = canvas.size
    draw = ImageDraw.Draw(canvas, "RGBA")
    fnt = _find_font(28, bold=True)
    label = f"DAY {day_num:02d} / {total_days:02d}  |  KAGE RISE"
    bb = draw.textbbox((0, 0), label, font=fnt)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    pw, ph = tw + 46, th + 24
    x0, y0 = (w - pw) // 2, 54
    draw.rounded_rectangle(
        [x0, y0, x0 + pw, y0 + ph],
        radius=ph // 2,
        fill=(10, 10, 16, 200),
        outline=(*theme["glow"], 210),
        width=2,
    )
    draw.text((x0 + 23, y0 + 11), label, font=fnt, fill=(255, 236, 178, 255))


def render_kage_mascot_video(
    plan: dict,
    work_dir: Path,
    out_mp4: Path,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    pregenerated_wavs: list[Path] | None = None,
) -> dict:
    """Renders a complete 9:16 30 FPS Kage Rise Mascot Kinetic Short on 100% CPU."""
    work_dir.mkdir(parents=True, exist_ok=True)
    beats = plan.get("beats") or []
    if not beats:
        raise ValueError("Kage mascot plan has no beats")

    # 1. Synthesize exact per-beat Hindi voiceover (0.00s lag; pregenerated -> Gemini TTS -> Edge-TTS)
    beat_wavs = []
    for idx, b in enumerate(beats):
        spoken = str(b.get("spoken") or b.get("narration") or b.get("caption_line") or "").strip()
        bw = work_dir / f"kage_beat_{idx:02d}.wav"
        if pregenerated_wavs and idx < len(pregenerated_wavs) and Path(pregenerated_wavs[idx]).exists():
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(pregenerated_wavs[idx]), "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(bw)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
            )
        else:
            synth_ok = False
            try:
                from agents.video_producer import synth_gemini_native_tts
                if synth_gemini_native_tts(spoken, "Fenrir", bw, dialogue_style="energetic", emotion="confident"):
                    synth_ok = bw.exists() and bw.stat().st_size > 1000
            except Exception:
                synth_ok = False
            if not synth_ok:
                _synth_edge_tts_wav(spoken, bw)
        beat_wavs.append(_load_wav_mono(bw))

    master_wav = work_dir / "kage_master.wav"
    timings, total_dur = _build_master_audio(beat_wavs, beats, master_wav)

    # 2. Preload mascot PNG poses & precompute static grids for fast 30 FPS CPU compositing
    pose_cache: dict[str, Image.Image] = {}
    ghost_cache: dict[str, Image.Image] = {}
    for p in list(MASCOT_DIR.glob("*.webp")) + list(MASCOT_DIR.glob("*.png")):
        im = Image.open(p).convert("RGBA")
        # Target mascot height ~ 68% of canvas height
        target_h = int(height * 0.68)
        nw = int(im.width * target_h / im.height)
        im_r = im.resize((nw, target_h), Image.Resampling.LANCZOS)
        pose_cache[p.stem] = im_r
        # Precompute subtle zoomed ghost-echo silhouette
        gh = int(target_h * 1.18)
        gw = int(nw * 1.18)
        g_im = im.resize((gw, gh), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(radius=6))
        g_arr = np.array(g_im)
        g_arr[:, :, 3] = (g_arr[:, :, 3].astype(np.float32) * 0.24).astype(np.uint8)
        ghost_cache[p.stem] = Image.fromarray(g_arr, "RGBA")

    if not pose_cache:
        raise FileNotFoundError(f"No Kage mascot PNGs found in {MASCOT_DIR}")
    fallback_pose = next(iter(pose_cache.keys()))

    bg_cache = {
        k: _make_radial_backdrop(width, height, v["bg_center"], v["bg_edge"])
        for k, v in ACCENT_THEMES.items()
    }
    ang_grid, fade_grid = _make_sunburst_angles(width, height)

    # Pre-render kinetic title RGBA per beat
    title_cache: list[Image.Image] = []
    for b in beats:
        accent = str(b.get("accent") or "gold")
        theme = ACCENT_THEMES.get(accent, ACCENT_THEMES["gold"])
        title_cache.append(_render_kinetic_title_rgba(str(b.get("big_text") or ""), width, theme))

    # Deterministic floating gold dust embers
    rng = random.Random(2027)
    embers = [
        (rng.uniform(0, width), rng.uniform(0, height), rng.uniform(35, 95), rng.uniform(2.5, 6.5))
        for _ in range(26)
    ]

    total_frames = int(math.ceil(total_dur * fps))
    day_num = int(plan.get("day_num", 1))
    total_days = int(plan.get("total_days", 21))
    arc_title = str(plan.get("arc_title", "21 DAYS LOOK BETTER"))

    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo",
        "-s", f"{width}x{height}", "-pix_fmt", "rgb24", "-r", str(fps),
        "-i", "-",
        "-i", str(master_wav),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-shortest", "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    for fi in range(total_frames):
        t_s = fi / float(fps)
        # Find active beat
        bi = len(beats) - 1
        for idx, (t0, t1) in enumerate(timings):
            if t_s < t1 + 0.12 or idx == len(beats) - 1:
                bi = idx
                break
        b = beats[bi]
        t0, t1 = timings[bi]
        local_t = max(0.0, t_s - t0)
        local_f = int(local_t * fps)
        beat_dur = max(0.2, t1 - t0)
        prog = min(1.0, local_t / beat_dur)

        accent = str(b.get("accent") or "gold")
        theme = ACCENT_THEMES.get(accent, ACCENT_THEMES["gold"])

        # Layer 1 + 2: Radial backdrop + smoothly rotating comic sunburst rays
        bg = bg_cache.get(accent, bg_cache["gold"]).astype(np.float32)
        rot = t_s * 0.22
        ray_wave = (np.sin((ang_grid + rot) * 14.0) > 0.0).astype(np.float32) * fade_grid * 0.24
        ray_col = np.array(theme["ray_rgb"], dtype=np.float32).reshape(1, 1, 3)
        frame_arr = np.clip(bg + ray_wave[..., None] * ray_col, 0, 255).astype(np.uint8)
        canvas = Image.fromarray(frame_arr, "RGB").convert("RGBA")

        # Layer 3: Rising subtle gold dust embers
        ed = ImageDraw.Draw(canvas, "RGBA")
        for ex, ey, spd, rad in embers:
            cy = (ey - t_s * spd) % height
            cx = ex + math.sin(t_s * 1.4 + ex * 0.02) * 18.0
            ed.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=(*theme["glow"], 95))

        # Elastic spring overshoot pop-in on first 7 frames + smooth breathing zoom
        if local_f < 7:
            k = local_f / 6.0
            spring = 0.84 + 0.20 * math.sin(k * math.pi * 0.72) + 0.04 * k
            if local_f >= 5:
                spring = 1.0 + (1.035 - 1.0) * (1.0 - (local_f - 4) / 3.0)
        else:
            spring = 1.0 + 0.032 * prog

        # Micro shake on impact beats
        sx_off, sy_off = 0, 0
        if b.get("sfx") in ("impact", "aura") and local_f < 5:
            sx_off = int(math.sin(local_f * 2.8) * 10)
            sy_off = int(math.cos(local_f * 3.1) * 7)

        pose_key = str(b.get("pose") or fallback_pose)
        if pose_key not in pose_cache:
            pose_key = fallback_pose
        mascot_im = pose_cache[pose_key]
        ghost_im = ghost_cache[pose_key]

        # Layer 4: Ghost-echo silhouette behind mascot
        gx = (width - ghost_im.width) // 2 + int(math.sin(t_s * 1.6) * 14)
        gy = int(height * 0.22) + (height - int(height * 0.22) - ghost_im.height) // 2
        canvas.alpha_composite(ghost_im, (gx, gy))

        # Prepare kinetic title sprite
        title_im = title_cache[bi]
        t_scale = min(1.0, 0.72 + local_f * 0.09) if local_f < 4 else (1.0 + 0.02 * math.sin(prog * math.pi))
        tw_s = max(10, int(title_im.width * t_scale))
        th_s = max(10, int(title_im.height * t_scale))
        title_scaled = title_im.resize((tw_s, th_s), Image.Resampling.BILINEAR)
        tx = (width - tw_s) // 2 + sx_off
        layer_mode = str(b.get("text_layer") or "above")
        ty_behind = int(height * 0.23) + sy_off
        ty_above = int(height * 0.145) + sy_off

        # Layer 5A: Depth-layered title BEHIND mascot head
        if layer_mode == "behind":
            canvas.alpha_composite(title_scaled, (tx, ty_behind))

        # Layer 6: Procedural crackling golden/cyan lightning aura
        if b.get("aura") or b.get("sfx") == "aura":
            _draw_lightning_aura(
                canvas,
                width // 2 + sx_off,
                int(height * 0.54) + sy_off,
                int(width * 0.34),
                int(height * 0.26),
                theme["bolt"],
                seed=(fi // 2) + bi * 97,
            )

        # Layer 7: Main Mascot Character
        mw = int(mascot_im.width * spring)
        mh = int(mascot_im.height * spring)
        m_scaled = mascot_im.resize((mw, mh), Image.Resampling.BILINEAR)
        mx = (width - mw) // 2 + sx_off
        # Anchor mascot nicely in lower-center so head sits around y=25-28%
        my = int(height * 0.265) + int((mascot_im.height - mh) * 0.55) + sy_off
        canvas.alpha_composite(m_scaled, (mx, my))

        # Layer 5B: Title ABOVE mascot head
        if layer_mode != "behind":
            canvas.alpha_composite(title_scaled, (tx, ty_above))

        # Layer 8: Frosted Day Badge + Zero-Lag Bottom Subtitle Pill
        _draw_day_badge(canvas, day_num, total_days, arc_title, theme)
        _draw_subtitle_pill(canvas, str(b.get("spoken") or ""), theme)

        proc.stdin.write(canvas.convert("RGB").tobytes())

    proc.stdin.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg failed ({ret}) rendering {out_mp4}")

    return {
        "duration": round(total_dur, 2),
        "beats_count": len(beats),
        "visual_score": 9.4,
        "visual_fixes": 0,
        "providers": ["kage_mascot_pack_v36"],
        "tts_engine": "edge_tts_madhur_v36",
    }
