"""AIRA Studio OS v27.0 — One-Tap 10-Episode 16:9 YouTube Manga Movie Compiler."""
import os
import json
import math
import tempfile
import subprocess
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def _load_font(size: int, bold: bool = True):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def _render_manga_card_clip(
    out_mp4: str,
    title: str,
    subtitle: str,
    kicker: str = "MANGA EDITION · FULL MOVIE",
    accent_rgb: tuple[int, int, int] = (255, 196, 54),
    duration_s: float = 2.0,
    fps: int = 30,
    W: int = 1920,
    H: int = 1080,
):
    """Renders a crisp 1920x1080 animated manga chapter/title card with silent 44.1kHz stereo audio."""
    n_frames = max(15, int(duration_s * fps))
    cmd = [
        "ffmpeg", "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
        "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
        "-t", f"{duration_s:.3f}",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
        out_mp4,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)

    f_kick = _load_font(34, True)
    f_title = _load_font(86, True)
    f_sub = _load_font(40, False)

    for fi in range(n_frames):
        tn = fi / float(max(1, n_frames - 1))
        fade_in = min(1.0, fi / 8.0)
        fade_out = min(1.0, (n_frames - 1 - fi) / 8.0)
        alpha = int(255 * min(fade_in, fade_out))

        img = Image.new("RGB", (W, H), (8, 8, 13))
        draw = ImageDraw.Draw(img, "RGBA")

        # Subtle diagonal manga speedlines in background
        for k in range(28):
            ang = (k / 28.0) * 2.0 * math.pi + tn * 0.25
            x0 = W / 2 + math.cos(ang) * 520
            y0 = H / 2 + math.sin(ang) * 300
            x1 = W / 2 + math.cos(ang) * 1250
            y1 = H / 2 + math.sin(ang) * 760
            draw.line([(x0, y0), (x1, y1)], fill=(*accent_rgb, int(36 * min(fade_in, fade_out))), width=3)

        # Crisp manga ink border
        draw.rectangle([42, 42, W - 42, H - 42], outline=(255, 255, 255, int(170 * min(fade_in, fade_out))), width=4)
        draw.rectangle([56, 56, W - 56, H - 56], outline=(*accent_rgb, int(190 * min(fade_in, fade_out))), width=2)

        # Kicker
        kb = draw.textbbox((0, 0), kicker, font=f_kick)
        draw.text(((W - (kb[2] - kb[0])) // 2, 340), kicker, font=f_kick, fill=(*accent_rgb, alpha))

        # Main Title
        tb = draw.textbbox((0, 0), title, font=f_title)
        draw.text(((W - (tb[2] - tb[0])) // 2, 420), title, font=f_title, fill=(255, 255, 255, alpha))

        # Animated accent bar
        bar_w = int(680 * min(1.0, fi / 10.0))
        draw.rectangle([(W - bar_w) // 2, 540, (W + bar_w) // 2, 548], fill=(*accent_rgb, alpha))

        # Subtitle
        if subtitle:
            sb = draw.textbbox((0, 0), subtitle, font=f_sub)
            draw.text(((W - (sb[2] - sb[0])) // 2, 588), subtitle, font=f_sub, fill=(215, 220, 232, alpha))

        proc.stdin.write(img.tobytes())

    proc.stdin.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg card render failed ({ret}) for {out_mp4}")


def _normalize_segment(src_mp4: str, dst_mp4: str, W: int = 1920, H: int = 1080, fps: int = 30):
    """Normalizes any 16:9 episode MP4 to exact 1920x1080@30fps + 44.1kHz stereo AAC for glitch-free concat."""
    cmd = [
        "ffmpeg", "-y", "-i", src_mp4,
        "-vf", f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black,fps={fps}",
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "192k",
        "-movflags", "+faststart",
        dst_mp4,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Normalize failed for {src_mp4}: {res.stderr[-300:]}")


def compile_season_movie(
    season_title: str,
    episode_paths: list[str],
    out_movie_mp4: str,
    episode_titles: list[str] | None = None,
    accent_rgb: tuple[int, int, int] = (255, 196, 54),
    include_chapter_cards: bool = True,
) -> dict:
    """
    One-Tap 16:9 YouTube Season Movie Compiler.
    Stitches all 10 (or N) 16:9 episode MP4s with Manga Intro, Chapter Cards, and Finale End Screen.
    Returns metadata including total duration and YouTube chapter timestamps!
    """
    if not episode_paths:
        raise ValueError("No 16:9 episode files provided for movie compilation.")

    out_path = Path(out_movie_mp4)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ep_titles = episode_titles or []

    def _probe_dur(p: str) -> float:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", p],
            text=True,
        ).strip()
        return float(out or 0.0)

    def _fmt_ts(sec: float) -> str:
        s = int(sec)
        return f"{s // 60:02d}:{s % 60:02d}"

    with tempfile.TemporaryDirectory() as td:
        parts: list[str] = []
        yt_chapters: list[str] = []
        cursor_s = 0.0

        # 1. Epic Intro Title Card (2.6s)
        intro_mp4 = os.path.join(td, "00_intro.mp4")
        _render_manga_card_clip(
            intro_mp4,
            title=season_title.upper()[:34],
            subtitle=f"COMPLETE {len(episode_paths)}-CHAPTER MANGA MOVIE",
            kicker="FULL SEASON · 16:9 CINEMA EDITION",
            accent_rgb=accent_rgb,
            duration_s=2.6,
        )
        parts.append(intro_mp4)
        yt_chapters.append(f"00:00 Intro — {season_title}")
        cursor_s += _probe_dur(intro_mp4)

        # 2. Each Episode + 1.4s Manga Chapter Card
        for idx, ep_src in enumerate(episode_paths, 1):
            if not os.path.exists(ep_src):
                raise FileNotFoundError(f"Episode 16:9 file missing: {ep_src}")
            ep_label = ep_titles[idx - 1] if idx - 1 < len(ep_titles) and ep_titles[idx - 1] else f"Episode {idx:02d}"
            yt_chapters.append(f"{_fmt_ts(cursor_s)} Chapter {idx:02d} — {ep_label}")

            if include_chapter_cards:
                card_mp4 = os.path.join(td, f"{idx:02d}_card.mp4")
                _render_manga_card_clip(
                    card_mp4,
                    title=f"CHAPTER {idx:02d}",
                    subtitle=ep_label[:54],
                    kicker=season_title.upper()[:38],
                    accent_rgb=accent_rgb,
                    duration_s=1.4,
                )
                parts.append(card_mp4)
                cursor_s += _probe_dur(card_mp4)

            norm_mp4 = os.path.join(td, f"{idx:02d}_ep.mp4")
            _normalize_segment(ep_src, norm_mp4)
            parts.append(norm_mp4)
            cursor_s += _probe_dur(norm_mp4)

        # 3. Season Finale End Card (3.0s)
        outro_mp4 = os.path.join(td, "99_outro.mp4")
        _render_manga_card_clip(
            outro_mp4,
            title="SEASON FINALE",
            subtitle="SUBSCRIBE FOR SEASON 2 · COMMENT YOUR FAVOURITE MOMENT",
            kicker=season_title.upper()[:38],
            accent_rgb=accent_rgb,
            duration_s=3.0,
        )
        parts.append(outro_mp4)
        cursor_s += _probe_dur(outro_mp4)

        # 4. Seamless Concat
        concat_txt = os.path.join(td, "concat.txt")
        with open(concat_txt, "w", encoding="utf-8") as f:
            for p in parts:
                f.write(f"file '{p}'\n")

        cmd = [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt,
            "-c", "copy", "-movflags", "+faststart", str(out_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"Movie concat failed: {res.stderr[-300:]}")

    final_dur = _probe_dur(str(out_path))
    return {
        "status": "ok",
        "movie_path": str(out_path),
        "episodes_compiled": len(episode_paths),
        "duration_sec": round(final_dur, 2),
        "youtube_chapters": "\n".join(yt_chapters),
    }
