#!/usr/bin/env python3
"""
AIRA Studio OS v33.0 — Beat-Sync Audio & Legal SFX Mastering Engine
===================================================================
Inspired by Leonxlnx/earshot (audio waveform ears), MiLLeForest/beat-sync-video
(local numpy/ffmpeg beat locking), and Openverse API (800M+ CC SFX/BGM shield).

Features:
  1. Pure local numpy/wave onset & beat detector (`detect_beats`)
  2. Openverse Creative Commons search client with safe local fallback
  3. FFmpeg mastering mix: voice + SFX cues + -18dB sidechain BGM ducking + -14 LUFS
"""
from __future__ import annotations

import json
import shutil
import subprocess
import urllib.parse
import urllib.request
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
LOCAL_SFX_DIR = ROOT_DIR / "assets" / "sfx"
LOCAL_BGM_DIR = ROOT_DIR / "assets" / "bgm"


def detect_beats(
    wav_path: Path | str,
    window_ms: int = 50,
    min_gap_s: float = 0.45,
    energy_ratio: float = 1.45,
) -> List[float]:
    """Detect energy peaks (beats / speech onsets) purely via numpy + wave."""
    path = Path(wav_path)
    if not path.exists():
        return []
    try:
        with wave.open(str(path), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            raw = wf.readframes(wf.getnframes())
    except Exception:
        return []
    if not raw or sr <= 0:
        return []

    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    if ch > 1:
        samples = samples.reshape(-1, ch).mean(axis=1)
    if samples.size == 0:
        return []

    hop = max(1, int(sr * (window_ms / 1000.0)))
    n_win = samples.size // hop
    if n_win < 3:
        return [0.0]

    frames = samples[: n_win * hop].reshape(n_win, hop)
    rms = np.sqrt(np.mean(frames * frames, axis=1) + 1e-8)
    baseline = float(np.median(rms)) + 1e-6
    threshold = max(baseline * energy_ratio, float(np.max(rms)) * 0.35)

    peaks: List[float] = []
    last_t = -min_gap_s
    for i in range(1, n_win - 1):
        val = float(rms[i])
        if val >= threshold and val >= float(rms[i - 1]) and val >= float(rms[i + 1]):
            t_s = round((i * hop) / float(sr), 3)
            if t_s - last_t >= min_gap_s:
                peaks.append(t_s)
                last_t = t_s
    return peaks


def search_openverse_audio(query: str, max_results: int = 5, timeout_s: int = 10) -> List[Dict[str, Any]]:
    """Query Openverse API strictly for CC0 / CC-BY legal audio (never fails render)."""
    params = urllib.parse.urlencode({
        "q": query,
        "license": "cc0,by",
        "page_size": max(1, min(10, max_results)),
    })
    url = f"https://api.openverse.org/v1/audio/?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": "AIRA-Studio-OS/33.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        out = []
        for item in data.get("results", []):
            out.append({
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "license": item.get("license", ""),
                "duration_ms": item.get("duration", 0),
                "creator": item.get("creator", ""),
            })
        return out
    except Exception:
        return []


def resolve_local_sfx(cue_name: str) -> Optional[Path]:
    """Map semantic SFX cue to bundled local WAV in assets/sfx/."""
    aliases = {
        "whoosh_sharp": "whoosh.wav",
        "subtle_riser": "riser.wav",
        "bass_hit": "boom.wav",
        "cut_tick": "pop.wav",
        "reveal": "reveal.wav",
        "ding": "ding.wav",
        "chime": "chime.wav",
        "heartbeat": "heartbeat.wav",
        "slash": "kaliyuga_slash.wav",
    }
    target = aliases.get(cue_name, f"{cue_name}.wav")
    candidate = LOCAL_SFX_DIR / target
    if candidate.exists():
        return candidate
    fallback = LOCAL_SFX_DIR / "pop.wav"
    return fallback if fallback.exists() else None


def mix_voice_bgm_sfx(
    voice_wav: Path | str,
    out_wav: Path | str,
    bgm_path: Optional[Path | str] = None,
    sfx_cues: Optional[List[Dict[str, Any]]] = None,
    bgm_gain_db: float = -18.0,
    target_lufs: float = -14.0,
) -> Dict[str, Any]:
    """Master voice + ducked BGM + beat-aligned SFX to YouTube -14 LUFS."""
    if not shutil.which("ffmpeg"):
        return {"ok": False, "error": "ffmpeg_missing"}

    v_path = Path(voice_wav)
    o_path = Path(out_wav)
    o_path.parent.mkdir(parents=True, exist_ok=True)
    if not v_path.exists():
        return {"ok": False, "error": "voice_wav_missing"}

    with wave.open(str(v_path), "rb") as wf:
        voice_dur = wf.getnframes() / float(wf.getframerate() or 24000)

    bgm_file = Path(bgm_path) if bgm_path else None
    has_bgm = bool(bgm_file and bgm_file.exists())

    inputs = ["-i", str(v_path)]
    if has_bgm:
        filter_parts = ["[0:a]aresample=44100,aformat=channel_layouts=stereo,asplit=2[voice][voice_sc]"]
    else:
        filter_parts = ["[0:a]aresample=44100,aformat=channel_layouts=stereo[voice]"]
    mix_labels = ["[voice]"]
    idx = 1

    # Optional BGM with gentle ducking via sidechaincompress
    if has_bgm:
        inputs.extend(["-stream_loop", "-1", "-i", str(bgm_file)])
        filter_parts.append(
            f"[{idx}:a]atrim=0:{voice_dur:.3f},aresample=44100,"
            f"aformat=channel_layouts=stereo,volume={bgm_gain_db}dB[bgm_raw]"
        )
        filter_parts.append(
            "[bgm_raw][voice_sc]sidechaincompress=threshold=0.04:ratio=6:attack=25:release=220[bgm_duck]"
        )
        mix_labels.append("[bgm_duck]")
        idx += 1

    # Optional beat-aligned SFX hits
    applied_sfx = 0
    for cue in (sfx_cues or [])[:12]:
        sfx_file = resolve_local_sfx(str(cue.get("sfx_cue", "")))
        if not sfx_file:
            continue
        delay_ms = max(0, int(float(cue.get("start_s", 0.0)) * 1000))
        inputs.extend(["-i", str(sfx_file)])
        label = f"sfx{idx}"
        filter_parts.append(
            f"[{idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume=-8dB,"
            f"adelay={delay_ms}|{delay_ms}[{label}]"
        )
        mix_labels.append(f"[{label}]")
        idx += 1
        applied_sfx += 1

    n_mix = len(mix_labels)
    filter_parts.append(
        f"{''.join(mix_labels)}amix=inputs={n_mix}:duration=first:dropout_transition=0,"
        f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11[out]"
    )

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        *inputs,
        "-filter_complex", ";".join(filter_parts),
        "-map", "[out]",
        "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
        str(o_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not o_path.exists():
        return {"ok": False, "error": res.stderr.strip()[:300] or "ffmpeg_mix_failed"}

    return {
        "ok": True,
        "output_wav": str(o_path),
        "duration_s": round(voice_dur, 3),
        "bgm_used": str(bgm_file) if (bgm_file and bgm_file.exists()) else None,
        "sfx_applied": applied_sfx,
        "target_lufs": target_lufs,
    }


if __name__ == "__main__":
    print("Bundled SFX files:", sorted(p.name for p in LOCAL_SFX_DIR.glob("*.wav")))
