#!/usr/bin/env python3
"""
AIRA Studio OS v33.0 — CPU-Fast Multi-Voice Character TTS Engine (Lyra)
=======================================================================
Supports multi-character scripts tagged as:
  [Narrator] Aaj ki kahani ek aise trader ki hai...
  [Kuro] Ruk... ye trap hai!
  [Rival] Too late.

Per-speaker 3-tier CPU-fast fallback chain (zero paid API required):
  1. sherpa-onnx / Kokoro-82M (if local ONNX model is installed — native hi/en/ja)
  2. edge-tts (zero-key neural voices with per-character pitch/rate control)
  3. gTTS -> FFmpeg PCM fallback (guarantees render pipeline never stalls)

Outputs a stitched, normalized 24kHz mono WAV + exact per-line timing JSON so
Ryu (Edit Director) & Kinetic Captions lock frame-perfectly to every speaker.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

VOICE_PROFILES: Dict[str, Dict[str, str]] = {
    "narrator_hi": {
        "kokoro": "hm_omega",
        "edge": "hi-IN-MadhurNeural",
        "rate": "+4%",
        "pitch": "-2Hz",
        "gtts_lang": "hi",
    },
    "narrator_en": {
        "kokoro": "am_adam",
        "edge": "en-US-AndrewNeural",
        "rate": "+3%",
        "pitch": "+0Hz",
        "gtts_lang": "en",
    },
    "kuro": {
        "kokoro": "hm_psi",
        "edge": "hi-IN-MadhurNeural",
        "rate": "+8%",
        "pitch": "-6Hz",
        "gtts_lang": "hi",
    },
    "rival": {
        "kokoro": "bm_george",
        "edge": "en-IN-PrabhatNeural",
        "rate": "+6%",
        "pitch": "-4Hz",
        "gtts_lang": "en",
    },
    "aira": {
        "kokoro": "hf_alpha",
        "edge": "hi-IN-SwaraNeural",
        "rate": "+5%",
        "pitch": "+2Hz",
        "gtts_lang": "hi",
    },
    "mentor": {
        "kokoro": "bm_lewis",
        "edge": "en-IN-PrabhatNeural",
        "rate": "-2%",
        "pitch": "-8Hz",
        "gtts_lang": "en",
    },
}

TAG_RE = re.compile(r"^\s*\[([A-Za-z0-9_\-\s]{1,24})\]\s*(.+?)\s*$")


def parse_dialogue_script(script_text: str, default_speaker: str = "narrator_hi") -> List[Dict[str, str]]:
    """Parse [Speaker] dialogue lines into structured turn list."""
    turns: List[Dict[str, str]] = []
    for raw_line in (script_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = TAG_RE.match(line)
        if match:
            speaker = match.group(1).strip().lower().replace(" ", "_")
            text = match.group(2).strip()
        else:
            speaker = default_speaker
            text = line
        if text:
            turns.append({"speaker": speaker, "text": text})
    return turns


def resolve_voice_profile(speaker: str, lang_hint: str = "hi") -> Dict[str, str]:
    key = (speaker or "").strip().lower()
    if key in VOICE_PROFILES:
        return VOICE_PROFILES[key]
    if "narrator" in key:
        return VOICE_PROFILES["narrator_en" if lang_hint == "en" else "narrator_hi"]
    # Deterministic fallback across distinct voices so unknown characters still sound different
    keys = ["kuro", "aira", "rival", "mentor", "narrator_hi", "narrator_en"]
    return VOICE_PROFILES[keys[abs(hash(key)) % len(keys)]]


def _get_wav_duration_s(path: Path) -> float:
    try:
        with wave.open(str(path), "rb") as wf:
            frames = wf.getnframes()
            rate = wf.getframerate()
            return round(frames / float(rate), 3) if rate else 0.0
    except Exception:
        return 0.0


def _convert_to_wav_24k(src: Path, dst: Path) -> bool:
    if not shutil.which("ffmpeg"):
        return False
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(src),
        "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
        str(dst),
    ]
    res = subprocess.run(cmd, capture_output=True)
    return res.returncode == 0 and dst.exists() and dst.stat().st_size > 100


def _synth_tone_placeholder(text: str, dst_wav: Path, freq_hz: float = 220.0) -> bool:
    """Offline fallback WAV synthesizer (only used if zero TTS backends exist)."""
    words = max(1, len(text.split()))
    dur_s = max(0.8, min(5.0, words * 0.34))
    if not shutil.which("ffmpeg"):
        return False
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"sine=frequency={freq_hz}:duration={dur_s:.2f}",
        "-af", "volume=0.06,afade=t=in:d=0.08,afade=t=out:st={:.2f}:d=0.12".format(max(0.05, dur_s - 0.12)),
        "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
        str(dst_wav),
    ]
    res = subprocess.run(cmd, capture_output=True)
    return res.returncode == 0 and dst_wav.exists()


def _try_sherpa_kokoro(text: str, profile: Dict[str, str], dst_wav: Path) -> bool:
    """Tier 1: Local Sherpa-ONNX / Kokoro-82M (CPU-fast offline neural TTS)."""
    model_dir = os.environ.get("KOKORO_MODEL_DIR", "").strip()
    if not model_dir or not Path(model_dir).exists():
        return False
    try:
        import sherpa_onnx  # type: ignore
    except ImportError:
        return False
    # Expects model.onnx, voices.bin, tokens.txt, espeak-ng-data in model_dir
    mdir = Path(model_dir)
    if not (mdir / "model.onnx").exists() or not (mdir / "tokens.txt").exists():
        return False
    try:
        cfg = sherpa_onnx.OfflineTtsConfig(
            model=sherpa_onnx.OfflineTtsModelConfig(
                kokoro=sherpa_onnx.OfflineTtsKokoroModelConfig(
                    model=str(mdir / "model.onnx"),
                    voices=str(mdir / "voices.bin"),
                    tokens=str(mdir / "tokens.txt"),
                    data_dir=str(mdir / "espeak-ng-data"),
                ),
                num_threads=2,
            )
        )
        tts = sherpa_onnx.OfflineTts(cfg)
        audio = tts.generate(text, sid=0, speed=1.0)
        import numpy as np  # type: ignore
        pcm = (np.clip(audio.samples, -1.0, 1.0) * 32767.0).astype(np.int16)
        tmp_wav = dst_wav.with_suffix(".raw_k.wav")
        with wave.open(str(tmp_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(int(audio.sample_rate))
            wf.writeframes(pcm.tobytes())
        ok = _convert_to_wav_24k(tmp_wav, dst_wav)
        tmp_wav.unlink(missing_ok=True)
        return ok
    except Exception:
        return False


def _try_edge_tts(text: str, profile: Dict[str, str], dst_wav: Path) -> bool:
    """Tier 2: Zero-key Edge-TTS neural synthesis."""
    try:
        import edge_tts  # type: ignore
    except ImportError:
        return False
    tmp_mp3 = dst_wav.with_suffix(".edge.mp3")

    async def _run() -> None:
        comm = edge_tts.Communicate(
            text=text,
            voice=profile["edge"],
            rate=profile.get("rate", "+0%"),
            pitch=profile.get("pitch", "+0Hz"),
        )
        await comm.save(str(tmp_mp3))

    try:
        asyncio.run(_run())
        ok = tmp_mp3.exists() and tmp_mp3.stat().st_size > 200 and _convert_to_wav_24k(tmp_mp3, dst_wav)
        tmp_mp3.unlink(missing_ok=True)
        return ok
    except Exception:
        tmp_mp3.unlink(missing_ok=True)
        return False


def _try_gtts(text: str, profile: Dict[str, str], dst_wav: Path) -> bool:
    """Tier 3: gTTS fallback."""
    try:
        from gtts import gTTS  # type: ignore
    except ImportError:
        return False
    tmp_mp3 = dst_wav.with_suffix(".gtts.mp3")
    try:
        gTTS(text=text, lang=profile.get("gtts_lang", "hi")).save(str(tmp_mp3))
        ok = tmp_mp3.exists() and tmp_mp3.stat().st_size > 200 and _convert_to_wav_24k(tmp_mp3, dst_wav)
        tmp_mp3.unlink(missing_ok=True)
        return ok
    except Exception:
        tmp_mp3.unlink(missing_ok=True)
        return False


def synthesize_multivoice_script(
    script_text: str,
    out_wav: Path | str,
    work_dir: Optional[Path | str] = None,
    lang_hint: str = "hi",
    gap_ms: int = 180,
    allow_tone_fallback: bool = True,
) -> Dict[str, Any]:
    """Synthesize a multi-character script into one stitched WAV + exact turn timeline."""
    out_path = Path(out_wav)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wdir = Path(work_dir) if work_dir else out_path.parent / "_tts_turns"
    wdir.mkdir(parents=True, exist_ok=True)

    turns = parse_dialogue_script(script_text, default_speaker="narrator_en" if lang_hint == "en" else "narrator_hi")
    if not turns:
        return {"ok": False, "error": "empty_script", "turns": []}

    timeline: List[Dict[str, Any]] = []
    silence_frames = int(24000 * (max(0, gap_ms) / 1000.0))
    all_pcm = bytearray()
    t_cursor = 0.0

    for idx, turn in enumerate(turns):
        speaker = turn["speaker"]
        text = turn["text"]
        profile = resolve_voice_profile(speaker, lang_hint=lang_hint)
        turn_wav = wdir / f"turn_{idx:03d}_{speaker}.wav"

        backend = None
        if _try_sherpa_kokoro(text, profile, turn_wav):
            backend = "sherpa_kokoro"
        elif _try_edge_tts(text, profile, turn_wav):
            backend = "edge_tts"
        elif _try_gtts(text, profile, turn_wav):
            backend = "gtts"
        elif allow_tone_fallback and _synth_tone_placeholder(
            text, turn_wav, freq_hz=190.0 + (idx % 4) * 55.0
        ):
            backend = "offline_tone_stub"

        if not backend or not turn_wav.exists():
            return {"ok": False, "error": f"tts_failed_turn_{idx}", "speaker": speaker}

        dur_s = _get_wav_duration_s(turn_wav)
        with wave.open(str(turn_wav), "rb") as wf:
            all_pcm.extend(wf.readframes(wf.getnframes()))
        timeline.append({
            "idx": idx,
            "speaker": speaker,
            "voice": profile["edge"] if backend == "edge_tts" else profile["kokoro"],
            "backend": backend,
            "text": text,
            "start_s": round(t_cursor, 3),
            "end_s": round(t_cursor + dur_s, 3),
            "duration_s": dur_s,
        })
        t_cursor += dur_s
        if idx < len(turns) - 1 and silence_frames > 0:
            all_pcm.extend(b"\x00\x00" * silence_frames)
            t_cursor += gap_ms / 1000.0

    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(bytes(all_pcm))

    return {
        "ok": True,
        "output_wav": str(out_path),
        "total_duration_s": round(t_cursor, 3),
        "turn_count": len(timeline),
        "timeline": timeline,
    }


if __name__ == "__main__":
    sample = "[Narrator] Ek second rukho.\n[Kuro] Ye level breakout nahi, trap hai!"
    print(json.dumps(parse_dialogue_script(sample), indent=2))
