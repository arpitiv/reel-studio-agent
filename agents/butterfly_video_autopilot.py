#!/usr/bin/env python3
"""
Butterfly Academy & Trading Shorts — Zero-Touch Autopilot (v40.0 / Studio v23.2)
=================================================================================
- Phase 1 (Auto): Completes all 48 Butterfly Learn Academy lessons (T1_L0_1..T3_L11_3)
  at 2 lessons/day in dark-mode animated chart style (~0.9 MB 720p MP4 each).
- Phase 2 (Auto-Switch after Lesson 48): Automatically switches to 1 fresh daily
  Trading Short forever into the separate `shorts` bucket (never mixed with `lessons`).
- Hosting: Publishes directly to public HF CloudFront CDN (`<owner>/butterfly-academy-cdn`)
  updating `butterfly_videos.json` live so Butterfly PWA updates with zero redeploys.
- Social Distribution: Auto-publishes to YouTube Shorts + Instagram Reels via
  existing `publishers.py` (uses BUTTERFLY_* secrets if set, else BRAND_4_* Paisa & Dimag IN).
"""

import argparse
import datetime
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))

CURRICULUM_PATH = ROOT / "data" / "butterfly_curriculum_48.json"
BGM_PATH = ROOT / "assets" / "bgm" / "bgm_brand_4_paisa.mp3"
W, H, FPS = 720, 1280, 24


def _find_font(size: int, mono: bool = False) -> ImageFont.FreeTypeFont:
    cands = (
        [
            "/usr/share/fonts/truetype/remy-style-packs/RobotoMono-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        ]
        if mono
        else [
            "/usr/share/fonts/truetype/remy-style-packs/SpaceGrotesk-Bold.ttf",
            "/usr/share/fonts/truetype/remy-style-packs/PlusJakartaSans-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        ]
    )
    for p in cands:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _get_gemini_keys() -> List[str]:
    out = []
    for k in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"):
        v = os.environ.get(k, "").strip()
        if v and v not in out:
            out.append(v)
    return out


def _call_gemini_json(prompt: str) -> Dict[str, Any]:
    keys = _get_gemini_keys()
    models = ["gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-2.5-flash"]
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json"},
    }
    for key in keys:
        for model in models:
            try:
                r = requests.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                    json=payload,
                    timeout=35,
                )
                if r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                    txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.S).strip()
                    return json.loads(txt)
            except Exception:
                continue
    return {}


def _synthesize_hinglish_voice(script: str, out_wav: Path) -> float:
    """Uses edge-tts (hi-IN-MadhurNeural, ₹0 unlimited) with clean fallback to silent bed if offline."""
    mp3_tmp = out_wav.with_suffix(".tts.mp3")
    try:
        subprocess.run(
            [
                sys.executable, "-m", "edge_tts",
                "--voice", "hi-IN-MadhurNeural",
                "--rate", "+6%",
                "--text", script,
                "--write-media", str(mp3_tmp),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            timeout=60,
        )
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(mp3_tmp), "-ar", "44100", "-ac", "1", str(out_wav)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        dur = float(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(out_wav)]
            ).decode().strip()
        )
        return max(12.0, min(58.0, dur))
    except Exception as exc:
        print(f"[BUTTERFLY TTS WARN] edge-tts unavailable ({exc}); generating 24s audio bed")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", "24", str(out_wav)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return 24.0


def _candles_for_pattern(pat: str) -> List[Tuple[float, float, float, float]]:
    p = (pat or "uptrend").lower()
    if "trap" in p or "fomo" in p or "fake" in p:
        return [
            (100, 112, 96, 110), (110, 124, 108, 121), (121, 134, 118, 131), (131, 146, 128, 143),
            (143, 152, 138, 148), (148, 168, 144, 164), (164, 174, 150, 152), (152, 156, 132, 135),
            (135, 140, 118, 122), (122, 126, 104, 108), (108, 114, 92, 96), (96, 104, 88, 92),
            (92, 102, 86, 98), (98, 114, 95, 111), (111, 126, 108, 122), (122, 136, 118, 132),
        ]
    if "fall" in p or "loss" in p or "crash" in p:
        return [
            (172, 178, 162, 165), (165, 168, 150, 154), (154, 160, 140, 143), (143, 148, 126, 130),
            (130, 138, 122, 135), (135, 140, 116, 119), (119, 124, 102, 105), (105, 112, 94, 98),
            (98, 106, 90, 95), (95, 104, 88, 102), (102, 116, 98, 114), (114, 128, 110, 125),
            (125, 138, 121, 135), (135, 148, 131, 144), (144, 158, 140, 154), (154, 166, 150, 162),
        ]
    # Default: clean institutional liquidity sweep & uptrend
    return [
        (145, 154, 134, 138), (138, 142, 124, 128), (128, 135, 116, 120), (120, 126, 110, 116),
        (116, 128, 112, 124), (124, 130, 114, 118), (118, 123, 109, 114), (114, 124, 110, 120),
        (120, 125, 111, 115), (115, 120, 92, 117), (117, 134, 114, 131), (131, 148, 128, 144),
        (144, 160, 140, 156), (156, 172, 152, 168), (168, 182, 164, 178), (178, 194, 174, 190),
    ]


def render_butterfly_dark_video(
    title: str,
    subtitle_tag: str,
    badge_label: str,
    pat: str,
    summary_pts: List[str],
    script_text: str,
    out_mp4: Path,
    work_dir: Path,
) -> float:
    """Renders a crisp ~0.9 MB 720x1280 dark-mode animated Butterfly Academy/Shorts video."""
    work_dir.mkdir(parents=True, exist_ok=True)
    vo_wav = work_dir / "vo.wav"
    audio_dur = _synthesize_hinglish_voice(script_text, vo_wav)
    total_dur = audio_dur + 1.2
    total_frames = int(math.ceil(total_dur * FPS))

    f_brand = _find_font(22, mono=False)
    f_mono = _find_font(17, mono=True)
    f_title = _find_font(36, mono=False)
    f_sub = _find_font(29, mono=False)
    f_rule = _find_font(21, mono=False)

    # Pre-build obsidian background + subtle grid
    y = np.linspace(0, 1, H)[:, None]
    x = np.linspace(0, 1, W)[None, :]
    r = (6 + 5 * y + 8 * np.exp(-((x - 0.5) ** 2 / 0.25 + (y - 0.35) ** 2 / 0.20))).clip(0, 255)
    g = (9 + 8 * y + 18 * np.exp(-((x - 0.5) ** 2 / 0.25 + (y - 0.35) ** 2 / 0.20))).clip(0, 255)
    b = (15 + 12 * y + 22 * np.exp(-((x - 0.5) ** 2 / 0.25 + (y - 0.35) ** 2 / 0.20))).clip(0, 255)
    base = Image.fromarray(np.stack([r, g, b], axis=-1).astype(np.uint8), "RGB").convert("RGBA")
    grid = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(grid)
    for gx in range(36, W, 64):
        gd.line([(gx, 0), (gx, H)], fill=(255, 255, 255, 11), width=1)
    for gy in range(36, H, 64):
        gd.line([(0, gy), (W, gy)], fill=(255, 255, 255, 11), width=1)
    base_bg = Image.alpha_composite(base, grid)

    candles = _candles_for_pattern(pat)
    pmin = min(c[2] for c in candles) - 10
    pmax = max(c[1] for c in candles) + 12

    # Split narration into clean timed subtitle chunks
    raw_sents = [s.strip() for s in re.split(r"(?<=[.?!।])\s+", script_text.strip()) if s.strip()]
    chunks: List[str] = []
    for s in raw_sents:
        words = s.split()
        for k in range(0, len(words), 9):
            chunks.append(" ".join(words[k : k + 9]))
    if not chunks:
        chunks = [title]
    chunk_dur = audio_dur / max(1, len(chunks))

    def p2y(val: float, py0: int, py1: int) -> int:
        return int(py1 - ((val - pmin) / max(1.0, pmax - pmin)) * (py1 - py0))

    def ease(v: float) -> float:
        v = max(0.0, min(1.0, v))
        return 1.0 - (1.0 - v) ** 3

    # Build FFmpeg command (voice + ducked BGM if present)
    if BGM_PATH.exists():
        cmd = [
            "ffmpeg", "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS), "-i", "-",
            "-i", str(vo_wav),
            "-stream_loop", "-1", "-i", str(BGM_PATH),
            "-filter_complex",
            f"[1:a]aresample=44100,volume=1.18[vo];"
            f"[2:a]aresample=44100,equalizer=f=2400:width_type=o:width=1.4:g=-3.8,volume=0.14,afade=t=out:st={max(0.5, total_dur-1.1):.2f}:d=1.1[bg];"
            f"[vo][bg]amix=inputs=2:duration=first:dropout_transition=2,dynaudnorm=f=150:g=11[aout]",
            "-map", "0:v:0", "-map", "[aout]",
            "-t", f"{total_dur:.2f}",
            "-c:v", "libx264", "-preset", "fast", "-crf", "23", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart",
            str(out_mp4),
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-f", "rawvideo", "-vcodec", "rawvideo", "-s", f"{W}x{H}", "-pix_fmt", "rgb24", "-r", str(FPS), "-i", "-",
            "-i", str(vo_wav),
            "-map", "0:v:0", "-map", "1:a:0",
            "-t", f"{total_dur:.2f}",
            "-c:v", "libx264", "-preset", "fast", "-crf", "23", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-movflags", "+faststart",
            str(out_mp4),
        ]

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    rule1 = (summary_pts[0] if len(summary_pts) > 0 else "Always verify structure & volume before entry.")[:56]
    rule2 = (summary_pts[1] if len(summary_pts) > 1 else "Protect capital with strict 1:2 Stop-Loss math.")[:56]

    for f in range(total_frames):
        t = f / FPS
        im = base_bg.copy()
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)

        # Progress bar
        d.rectangle([0, 0, W, 6], fill=(255, 255, 255, 24))
        d.rectangle([0, 0, int(W * min(1.0, t / total_dur)), 6], fill=(16, 185, 129, 255))

        # Top header pill
        d.rounded_rectangle([36, 40, W - 36, 104], radius=20, fill=(14, 21, 33, 225), outline=(255, 255, 255, 32), width=2)
        pulse = 0.55 + 0.45 * math.sin(t * 6.0)
        d.ellipse([56, 64, 72, 80], fill=(16, 215, 140, int(145 + 110 * pulse)))
        d.text((86, 59), "BUTTERFLY ACADEMY", font=f_brand, fill=(245, 248, 252, 255))
        bw = d.textlength(badge_label[:18], font=f_mono)
        d.rounded_rectangle([W - 56 - bw - 22, 54, W - 52, 90], radius=12, fill=(16, 185, 129, 34), outline=(16, 185, 129, 130), width=1)
        d.text((W - 56 - bw - 11, 62), badge_label[:18], font=f_mono, fill=(52, 211, 153, 255))

        # Title block (wrapped up to 2 lines)
        t_words, t_lines, cur = title.upper().split(), [], []
        for w in t_words:
            if d.textlength(" ".join(cur + [w]), font=f_title) <= W - 84:
                cur.append(w)
            else:
                if cur:
                    t_lines.append(" ".join(cur))
                cur = [w]
        if cur:
            t_lines.append(" ".join(cur))
        for ti, tl in enumerate(t_lines[:2]):
            d.text((42, 126 + ti * 42), tl, font=f_title, fill=(248, 250, 252, 255))
        d.text((44, 214), subtitle_tag[:44].upper(), font=f_mono, fill=(52, 211, 153, 255))

        # Chart card
        cx0, cy0, cx1, cy1 = 36, 252, W - 36, 875
        d.rounded_rectangle([cx0, cy0, cx1, cy1], radius=26, fill=(11, 17, 27, 235), outline=(255, 255, 255, 30), width=2)
        d.text((cx0 + 24, cy0 + 18), "PRICE ACTION  ·  SIMULATED CHART", font=f_mono, fill=(148, 163, 184, 255))
        d.line([(cx0 + 20, cy0 + 48), (cx1 - 20, cy0 + 48)], fill=(255, 255, 255, 20), width=1)
        px0, py0, px1, py1 = cx0 + 28, cy0 + 70, cx1 - 32, cy1 - 135
        for gi in range(5):
            gy = int(py0 + gi * (py1 - py0) / 4)
            d.line([(px0, gy), (px1, gy)], fill=(255, 255, 255, 16), width=1)

        im = Image.alpha_composite(im, ov)

        # Translucent zone layer
        zones = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        zd = ImageDraw.Draw(zones)
        if t >= total_dur * 0.20:
            zp = ease((t - total_dur * 0.20) / 0.6)
            mid_v = (pmin + pmax) * 0.42
            zy1, zy2 = p2y(mid_v + 6, py0, py1), p2y(mid_v - 6, py0, py1)
            zd.rectangle([px0, zy1, px1, zy2], fill=(16, 185, 129, int(44 * zp)))
            zd.line([(px0, zy1), (px1, zy1)], fill=(52, 211, 153, int(170 * zp)), width=2)
        im = Image.alpha_composite(im, zones)

        # Candles + Summary Strip + Subtitle Card
        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        fd = ImageDraw.Draw(fg)
        vis_float = 2.0 + (min(t, total_dur * 0.82) / max(1.0, total_dur * 0.82)) * (len(candles) - 2.0)
        n_full = min(len(candles), int(vis_float))
        frac = vis_float - n_full
        step_x = (px1 - px0 - 16) / len(candles)
        cw = max(12, int(step_x * 0.58))

        for idx in range(min(len(candles), n_full + 1)):
            o, hi, lo, cl = candles[idx]
            anim = 1.0 if idx < n_full else ease(frac)
            if anim <= 0.02:
                continue
            cur_cl = o + (cl - o) * anim
            cur_hi = max(o, cur_cl) + (hi - max(o, cl)) * anim
            cur_lo = min(o, cur_cl) - (min(o, cl) - lo) * anim
            cx_c = int(px0 + 12 + idx * step_x + step_x / 2)
            col = (16, 215, 140, 255) if cur_cl >= o else (244, 63, 94, 255)
            fd.line([(cx_c, p2y(cur_hi, py0, py1)), (cx_c, p2y(cur_lo, py0, py1))], fill=col, width=3)
            bt, bb = min(p2y(o, py0, py1), p2y(cur_cl, py0, py1)), max(p2y(o, py0, py1), p2y(cur_cl, py0, py1))
            fd.rounded_rectangle([cx_c - cw // 2, bt, cx_c + cw // 2, max(bt + 4, bb)], radius=3, fill=col)

        # Takeaway summary strip inside chart card (appears in final 35%)
        if t >= total_dur * 0.62:
            bp = ease((t - total_dur * 0.62) / 0.5)
            rx0, ry0, rx1, ry1 = cx0 + 20, cy1 - 114, cx1 - 20, cy1 - 16
            fd.rounded_rectangle([rx0, ry0, rx1, ry1], radius=16, fill=(12, 20, 34, int(242 * bp)), outline=(16, 185, 129, int(190 * bp)), width=2)
            fd.ellipse([rx0 + 16, ry0 + 16, rx0 + 36, ry0 + 36], fill=(16, 185, 129, int(230 * bp)))
            fd.text((rx0 + 48, ry0 + 15), rule1, font=f_rule, fill=(226, 232, 240, int(255 * bp)))
            fd.ellipse([rx0 + 16, ry0 + 54, rx0 + 36, ry0 + 74], fill=(56, 189, 248, int(230 * bp)))
            fd.text((rx0 + 48, ry0 + 53), rule2, font=f_rule, fill=(186, 230, 253, int(255 * bp)))

        # Bottom glass subtitle card
        sx0, sy0, sx1, sy1 = 36, 912, W - 36, 1135
        fd.rounded_rectangle([sx0, sy0, sx1, sy1], radius=26, fill=(14, 21, 33, 230), outline=(255, 255, 255, 36), width=2)
        for bi in range(11):
            bh = int(6 + 10 * abs(math.sin(t * 9.0 + bi * 0.7)))
            bx = W // 2 + (bi - 5) * 14
            fd.rounded_rectangle([bx - 2, sy0 + 26 - bh // 2, bx + 2, sy0 + 26 + bh // 2], radius=2, fill=(52, 211, 153, 195))

        c_idx = min(len(chunks) - 1, int(t / max(0.2, chunk_dur)))
        s_words, s_lines, cur = chunks[c_idx].split(), [], []
        for w in s_words:
            if fd.textlength(" ".join(cur + [w]), font=f_sub) <= W - 124:
                cur.append(w)
            else:
                if cur:
                    s_lines.append(" ".join(cur))
                cur = [w]
        if cur:
            s_lines.append(" ".join(cur))
        start_y = sy0 + 122 - (len(s_lines) * 40) // 2
        for li, sl in enumerate(s_lines[:3]):
            tw = fd.textlength(sl, font=f_sub)
            fd.text(((W - tw) / 2, start_y + li * 40), sl, font=f_sub, fill=(241, 245, 249, 255))

        ftxt = "BUTTERFLY · LEARN & PRACTICE DAILY"
        fw = fd.textlength(ftxt, font=f_mono)
        fd.text(((W - fw) / 2, 1172), ftxt, font=f_mono, fill=(100, 116, 139, 255))

        im = Image.alpha_composite(im, fg).convert("RGB")
        proc.stdin.write(im.tobytes())

    proc.stdin.close()
    stderr = proc.stderr.read().decode("utf-8", errors="ignore")
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg failed: {stderr[-300:]}")
    return round(total_dur, 1)


def _get_hf_client_and_repo():
    token = (os.environ.get("HF_TOKEN") or os.environ.get("HF_API_TOKEN") or "").strip()
    if not token:
        return None, ""
    from huggingface_hub import HfApi
    api = HfApi(token=token)
    vault_repo = (os.environ.get("HF_VAULT_REPO") or "").strip()
    owner = vault_repo.split("/", 1)[0].strip() if "/" in vault_repo else (api.whoami() or {}).get("name", "").strip()
    if not owner:
        return None, ""
    repo_id = f"{owner}/butterfly-academy-cdn"
    api.create_repo(repo_id=repo_id, repo_type="dataset", private=False, exist_ok=True)
    return api, repo_id


def _load_remote_catalog(repo_id: str) -> Dict[str, Any]:
    if not repo_id:
        return {"version": "40.0", "lessons": {}, "shorts": [], "updated_at": ""}
    url = f"https://huggingface.co/datasets/{repo_id}/resolve/main/butterfly_videos.json"
    try:
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            d = r.json()
            if isinstance(d, dict):
                d.setdefault("lessons", {})
                d.setdefault("shorts", [])
                return d
    except Exception:
        pass
    return {"version": "40.0", "lessons": {}, "shorts": [], "updated_at": ""}


def _publish_social(mp4_path: Path, public_url: str, title: str, summary_pts: List[str], is_lesson: bool) -> Dict[str, Any]:
    res = {}
    caption = f"{title}\n\n" + "\n".join(f"• {p}" for p in summary_pts[:3]) + "\n\nEducational only (not SEBI advice). Learn free on Butterfly.\n#trading #stockmarketindia #priceaction #tradingpsychology #nifty50 #butterflyapp #shorts"
    tags = ["trading", "stockmarketindia", "priceaction", "tradingpsychology", "nifty50", "riskmanagement", "shorts"]
    try:
        from publishers import publish_instagram_via_make, publish_youtube_short
        yt_ref = (os.environ.get("BUTTERFLY_YT_REFRESH_TOKEN") or os.environ.get("BRAND_4_YT_REFRESH_TOKEN") or "").strip()
        yt_cid = os.environ.get("YT_CLIENT_ID", "").strip()
        yt_sec = os.environ.get("YT_CLIENT_SECRET", "").strip()
        if yt_ref and yt_cid and yt_sec:
            try:
                res["youtube"] = publish_youtube_short(str(mp4_path), title[:95], caption, tags, yt_cid, yt_sec, yt_ref, category_id="27")
            except Exception as e:
                res["youtube"] = {"status": "error", "error": str(e)[:180]}
        ig_uid = (os.environ.get("BUTTERFLY_IG_USER_ID") or os.environ.get("BRAND_4_IG_USER_ID") or "").strip()
        mk_url = os.environ.get("MAKE_IG_WEBHOOK_URL", "").strip()
        if ig_uid and mk_url and public_url:
            try:
                res["instagram"] = publish_instagram_via_make(public_url, caption, ig_uid, mk_url, brand_id="brand_4_paisa", title=title[:95])
            except Exception as e:
                res["instagram"] = {"status": "error", "error": str(e)[:180]}
    except Exception as exc:
        res["warn"] = str(exc)[:180]
    return res


def run_autopilot(max_lessons: int = 2, dry_run: bool = False) -> None:
    # V32_BUTTERFLY_SWITCH_GATE: Respect 1-Tap Studio Master Control switches
    _cfg_p = ROOT / "studio-config.json"
    if _cfg_p.exists():
        try:
            _g = json.loads(_cfg_p.read_text(encoding="utf-8")).get("global", {})
            if _g.get("pause_all_autopilot", False):
                print("[PAUSE ALL ACTIVE] Butterfly autopilot halted by Studio Master Control.")
                return
            if not _g.get("butterfly_academy_enabled", True) and not dry_run:
                print("[BUTTERFLY ACADEMY OFF] Production paused via 1-Tap Studio Master Control.")
                return
            if _g.get("trial_mode", False) or os.environ.get("TRIAL_MODE", "").strip().lower() in ("1", "true", "yes"):
                dry_run = True
                print("[TRIAL MODE ACTIVE] Butterfly running in dry_run (0 YT/IG uploads).")
        except Exception as _ce:
            print(f"[Butterfly Config Warn] {_ce}")
    curriculum = json.loads(CURRICULUM_PATH.read_text(encoding="utf-8"))
    all_lessons = curriculum.get("lessons", [])
    api, repo_id = (None, "") if dry_run else _get_hf_client_and_repo()
    catalog = _load_remote_catalog(repo_id)

    pending = [ls for ls in all_lessons if ls["id"] not in catalog.get("lessons", {})]
    today_str = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=5, minutes=30))).strftime("%d %b %Y")

    with tempfile.TemporaryDirectory() as td:
        wd = Path(td)
        if pending:
            batch = pending[:max(1, max_lessons)]
            print(f"[BUTTERFLY AUTOPILOT — PHASE 1 ACADEMY] {len(pending)}/{len(all_lessons)} lessons pending; rendering {len(batch)} today.")
            for ls in batch:
                pts = ls.get("summary_pts") or []
                ai = _call_gemini_json(
                    f"Write a crisp 65-word Indian Hinglish educational trading narration script for Butterfly Academy Lesson '{ls['title']}'. "
                    f"Key points: {'; '.join(pts)}. Strictly educational, zero buy/sell tips. Return JSON: {{\"script\": \"...\"}}"
                )
                script = str(ai.get("script") or f"{ls['title']}. {' '.join(pts)}").strip()
                fname = f"lesson_{ls['seq']:02d}_{ls['id']}.mp4"
                out_mp4 = wd / fname
                dur = render_butterfly_dark_video(
                    title=ls["title"],
                    subtitle_tag=f"{ls['level_name']} · {ls['level_title']}",
                    badge_label=f"LESSON {ls['seq']:02d}/48",
                    pat=ls.get("pat", "uptrend"),
                    summary_pts=pts,
                    script_text=script,
                    out_mp4=out_mp4,
                    work_dir=wd / ls["id"],
                )
                print(f"[RENDERED] {fname} ({dur}s, {out_mp4.stat().st_size/1024/1024:.2f} MB)")
                if not dry_run and api and repo_id:
                    remote_p = f"videos/{fname}"
                    api.upload_file(path_or_fileobj=str(out_mp4), path_in_repo=remote_p, repo_id=repo_id, repo_type="dataset", commit_message=f"Add Butterfly {ls['id']}")
                    pub_url = f"https://huggingface.co/datasets/{repo_id}/resolve/main/{remote_p}"
                    pub_res = _publish_social(out_mp4, pub_url, f"Lesson {ls['seq']}: {ls['title']}", pts, is_lesson=True)
                    catalog["lessons"][ls["id"]] = {
                        "id": ls["id"],
                        "seq": ls["seq"],
                        "type": "lesson",
                        "title": ls["title"],
                        "video_url": pub_url,
                        "duration": dur,
                        "summary_pts": pts,
                        "date": today_str,
                        "publish": pub_res,
                    }
        else:
            print("[BUTTERFLY AUTOPILOT — PHASE 2 INFINITE SHORTS] All 48 Academy lessons complete! Generating 1 fresh Trading Short.")
            past_titles = [s.get("title", "") for s in catalog.get("shorts", [])[-40:]]
            ai = _call_gemini_json(
                "Generate 1 fresh, high-retention educational Trading Truth / Market Trap / Psychology Short for Indian traders (NOT SEBI advice, zero buy/sell tips). "
                f"Avoid these recent titles: {past_titles}. "
                'Return strict JSON: {"title": "crisp 5-7 word title", "tag": "2-word category like PRICE ACTION or RISK MATH", "pat": "uptrend|breakout_trap|falling_knife", "summary_pts": ["bullet 1", "bullet 2"], "script": "crisp 65-word Hinglish narration"}'
            )
            title = str(ai.get("title") or "Why 90% Retail Traders Exit Too Early").strip()
            tag = str(ai.get("tag") or "TRADING TRUTH").strip()
            pts = ai.get("summary_pts") or ["Wait for structure confirmation.", "Risk max 1-2% per trade."]
            script = str(ai.get("script") or f"{title}. {' '.join(pts)}").strip()
            sid = f"short_{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d_%H%M')}"
            fname = f"{sid}.mp4"
            out_mp4 = wd / fname
            dur = render_butterfly_dark_video(
                title=title,
                subtitle_tag=f"BUTTERFLY SHORTS · {tag}",
                badge_label=tag[:16],
                pat=str(ai.get("pat") or "uptrend"),
                summary_pts=pts,
                script_text=script,
                out_mp4=out_mp4,
                work_dir=wd / sid,
            )
            print(f"[RENDERED SHORT] {fname} ({dur}s, {out_mp4.stat().st_size/1024/1024:.2f} MB)")
            if not dry_run and api and repo_id:
                remote_p = f"videos/{fname}"
                api.upload_file(path_or_fileobj=str(out_mp4), path_in_repo=remote_p, repo_id=repo_id, repo_type="dataset", commit_message=f"Add Butterfly Short {sid}")
                pub_url = f"https://huggingface.co/datasets/{repo_id}/resolve/main/{remote_p}"
                pub_res = _publish_social(out_mp4, pub_url, title, pts, is_lesson=False)
                catalog["shorts"].insert(0, {
                    "id": sid,
                    "type": "short",
                    "title": title,
                    "tag": tag,
                    "video_url": pub_url,
                    "duration": dur,
                    "summary_pts": pts,
                    "date": today_str,
                    "publish": pub_res,
                })
                catalog["shorts"] = catalog["shorts"][:250]

        if not dry_run and api and repo_id:
            catalog["updated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
            cat_file = wd / "butterfly_videos.json"
            cat_file.write_text(json.dumps(catalog, indent=2, ensure_ascii=False), encoding="utf-8")
            api.upload_file(path_or_fileobj=str(cat_file), path_in_repo="butterfly_videos.json", repo_id=repo_id, repo_type="dataset", commit_message="Update butterfly_videos.json catalog")
            print(f"[LIVE CDN UPDATED] Lessons: {len(catalog['lessons'])}/48 · Shorts: {len(catalog['shorts'])}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-lessons", type=int, default=2)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    run_autopilot(max_lessons=args.max_lessons, dry_run=args.dry_run)
