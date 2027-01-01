"""Podcast-grade audio enhancement, auto-editor silence cutting, and Whisper word cue builder."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any


def _run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    print(f"[AD_STUDIO AUDIO] $ {' '.join(str(c) for c in cmd)}")
    return subprocess.run(cmd, check=check, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def get_video_duration(video_path: Path) -> float:
    proc = _run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        check=True,
    )
    try:
        return max(1.0, float(proc.stdout.strip()))
    except ValueError:
        return 15.0


def trim_dead_air(input_mp4: Path, output_mp4: Path, enabled: bool = True) -> Path:
    """Slice out dead silences with auto-editor (falls back cleanly if unavailable)."""
    if not enabled:
        shutil.copy2(input_mp4, output_mp4)
        return output_mp4

    auto_editor_bin = shutil.which("auto-editor")
    if not auto_editor_bin:
        print("[AD_STUDIO AUDIO] auto-editor not found on PATH; keeping original timing.")
        shutil.copy2(input_mp4, output_mp4)
        return output_mp4

    try:
        _run(
            [
                auto_editor_bin,
                str(input_mp4),
                "--margin",
                "0.16sec",
                "--edit",
                "audio:threshold=4%",
                "--no-open",
                "--output",
                str(output_mp4),
            ],
            check=True,
        )
        if output_mp4.exists() and output_mp4.stat().st_size > 10_000:
            dur_before = get_video_duration(input_mp4)
            dur_after = get_video_duration(output_mp4)
            print(f"[AD_STUDIO AUDIO] auto-editor trimmed {dur_before:.1f}s -> {dur_after:.1f}s")
            return output_mp4
    except Exception as exc:
        print(f"[AD_STUDIO AUDIO] auto-editor fallback (keeping original): {exc}")

    shutil.copy2(input_mp4, output_mp4)
    return output_mp4


def enhance_podcast_audio(input_mp4: Path, output_wav: Path, work_dir: Path) -> Path:
    """Extract 48kHz audio, denoise via DeepFilterNet3 (if installed), and master to -14 LUFS."""
    raw_wav = work_dir / "voice_raw_48k.wav"
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(input_mp4),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(raw_wav),
        ],
        check=True,
    )

    denoised_wav = raw_wav
    used_deepfilter = False
    df_bin = shutil.which("deepFilter")
    if df_bin:
        df_out_dir = work_dir / "deepfilter_out"
        df_out_dir.mkdir(parents=True, exist_ok=True)
        try:
            _run([df_bin, str(raw_wav), "-o", str(df_out_dir)], check=True)
            candidates = list(df_out_dir.glob("*.wav"))
            if candidates and candidates[0].stat().st_size > 4096:
                denoised_wav = candidates[0]
                used_deepfilter = True
                print("[AD_STUDIO AUDIO] DeepFilterNet3 neural denoise applied.")
        except Exception as exc:
            print(f"[AD_STUDIO AUDIO] DeepFilterNet3 fallback to FFmpeg denoise: {exc}")

    # Broadcast vocal chain: clean low-end rumble, light denoise if DF skipped, warm presence EQ, -14 LUFS
    filters = ["highpass=f=85"]
    if not used_deepfilter:
        filters.append("afftdn=nf=-22")
    filters.extend(
        [
            "equalizer=f=180:t=q:w=1.2:g=1.8",
            "equalizer=f=3200:t=q:w=1.4:g=2.5",
            "acompressor=threshold=-20dB:ratio=3.0:attack=8:release=110:makeup=3",
            "loudnorm=I=-14:TP=-1.5:LRA=9",
        ]
    )
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(denoised_wav),
            "-af",
            ",".join(filters),
            "-ac",
            "2",
            "-ar",
            "48000",
            "-c:a",
            "pcm_s16le",
            str(output_wav),
        ],
        check=True,
    )
    return output_wav


def transcribe_word_timestamps(audio_wav: Path, model_size: str = "base") -> list[dict[str, Any]]:
    """Run faster-whisper on CPU (int8) to extract word-level timestamps without brittle VAD crash."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        print("[AD_STUDIO AUDIO] faster-whisper not installed; continuing without captions.", flush=True)
        return []

    try:
        print(f"[AD_STUDIO AUDIO] Loading faster-whisper ({model_size}, int8 CPU)...", flush=True)
        model = WhisperModel(model_size, device="cpu", compute_type="int8")
        segments, _info = model.transcribe(
            str(audio_wav),
            word_timestamps=True,
            vad_filter=False,
            beam_size=1,
        )
        words: list[dict[str, Any]] = []
        for seg in segments:
            if getattr(seg, "words", None):
                for w in seg.words:
                    txt = (w.word or "").strip()
                    if txt:
                        words.append(
                            {
                                "word": txt,
                                "start": round(float(w.start), 3),
                                "end": round(float(w.end), 3),
                            }
                        )
            else:
                txt = (seg.text or "").strip()
                if txt:
                    words.append(
                        {
                            "word": txt,
                            "start": round(float(seg.start), 3),
                            "end": round(float(seg.end), 3),
                        }
                    )
        print(f"[AD_STUDIO AUDIO] Transcribed {len(words)} words with timestamps.", flush=True)
        return words
    except Exception as exc:
        print(f"[AD_STUDIO AUDIO] Whisper warning (continuing render without captions): {exc}", flush=True)
        return []


def build_caption_chunks(words: list[dict[str, Any]], max_words: int = 4) -> list[dict[str, Any]]:
    """Group word timestamps into crisp 3-4 word viral caption chunks."""
    if not words:
        return []
    chunks: list[dict[str, Any]] = []
    buf: list[dict[str, Any]] = []
    for w in words:
        buf.append(w)
        ends_sentence = w["word"].endswith((".", "?", "!", "।"))
        if len(buf) >= max_words or ends_sentence:
            chunks.append(
                {
                    "text": " ".join(x["word"] for x in buf),
                    "start": buf[0]["start"],
                    "end": max(buf[-1]["end"], buf[0]["start"] + 0.35),
                    "words": list(buf),
                }
            )
            buf = []
    if buf:
        chunks.append(
            {
                "text": " ".join(x["word"] for x in buf),
                "start": buf[0]["start"],
                "end": max(buf[-1]["end"], buf[0]["start"] + 0.35),
                "words": list(buf),
            }
        )
    return chunks


def build_scene_plan(
    duration_sec: float,
    words: list[dict[str, Any]],
    mode: str,
    cta_keyword: str,
    headline_override: str = "",
) -> dict[str, Any]:
    """Generate clean beat timings for Remotion (host glide, 3D iPhone showcase, headlines, CTA)."""
    chunks = build_caption_chunks(words, max_words=4)
    full_text = " ".join(w["word"] for w in words).lower()

    if headline_override.strip():
        hook_headline = headline_override.strip()
    elif "99%" in full_text or "student" in full_text or "zero" in full_text:
        hook_headline = "99% Students Still Stuck at Zero"
    elif mode == "sister_reel":
        hook_headline = "Stop Scrolling. Build Real Skills."
    else:
        hook_headline = "Learn Real Markets. ₹0 Cost."

    # Anchor Butterfly showcase beat when "butterfly" is spoken, or at 38% duration
    showcase_start = round(duration_sec * 0.38, 2)
    for w in words:
        if "butterfly" in w["word"].lower():
            showcase_start = max(2.5, round(w["start"] - 0.25, 2))
            break

    cta_start = max(showcase_start + 3.0, round(duration_sec - 4.2, 2))
    if cta_start >= duration_sec - 1.5:
        cta_start = max(1.0, round(duration_sec * 0.78, 2))

    return {
        "mode": mode,
        "durationSec": round(duration_sec, 3),
        "fps": 30,
        "hookHeadline": hook_headline,
        "ctaKeyword": cta_keyword.strip() or "Butterfly",
        "beats": {
            "hookEndSec": min(round(duration_sec * 0.26, 2), showcase_start),
            "showcaseStartSec": showcase_start,
            "featureStartSec": round((showcase_start + cta_start) / 2.0, 2),
            "ctaStartSec": cta_start,
        },
        "captions": chunks,
    }


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
