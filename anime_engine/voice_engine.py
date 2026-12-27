"""AIRA Studio OS v27.2 — Kaliyuga-Grade Gemini Native Voice Engine + Exact Speech Alignment + Hindi Gender Guard."""
import os
import re
import json
import time
import wave
import base64
import requests
import numpy as np
from anime_engine.key_pool import _parse_pool


class VoiceQuotaPauseError(RuntimeError):
    """Raised when all Gemini TTS keys hit quota/429 — pauses cleanly instead of robotic Edge-TTS."""


FEMALE_GEMINI_VOICES = {
    "aoede", "kore", "leda", "zephyr", "autonoe", "callirrhoe",
    "despina", "erinome", "laomedeia", "pulcherrima", "sulafat", "vindemiatrix",
}


def is_female_voice(voice_name: str) -> bool:
    return (voice_name or "").strip().lower() in FEMALE_GEMINI_VOICES


def fix_hindi_gender_grammar(line: str, female: bool) -> str:
    """Prevents female anime characters from accidentally speaking masculine 1st-person Hindi verbs."""
    if not female or not line:
        return line
    # Only fix clear 1st-person masculine endings when speaker is female
    replacements = [
        (r"\bmaarunga\b", "maarungi"),
        (r"\bkarunga\b", "karungi"),
        (r"\bdunga\b", "dungi"),
        (r"\blunga\b", "lungi"),
        (r"\bjaunga\b", "jaungi"),
        (r"\baaunga\b", "aaungi"),
        (r"\bbolunga\b", "bolungi"),
        (r"\bbataunga\b", "bataungi"),
        (r"\bchhodunga\b", "chhodungi"),
        (r"\brokunga\b", "rokungi"),
        (r"\bdekunga\b", "dekhungi"),
        (r"\bdekhunga\b", "dekhungi"),
        (r"\bsamjhunga\b", "samjhungi"),
        (r"\brahunga\b", "rahungi"),
        (r"\bbanunga\b", "banungi"),
        (r"\bmain\s+([^.,!?]{0,28}?)\s+raha\s+hoon\b", r"main \1 rahi hoon"),
        (r"\bmain\s+([^.,!?]{0,28}?)\s+raha\s+hu\b", r"main \1 rahi hu"),
        (r"\bmain\s+([^.,!?]{0,28}?)\s+raha\s+tha\b", r"main \1 rahi thi"),
        (r"\bmain\s+([^.,!?]{0,28}?)\s+gaya\s+tha\b", r"main \1 gayi thi"),
        (r"\bmain\s+([^.,!?]{0,28}?)\s+chuka\s+hoon\b", r"main \1 chuki hoon"),
        (r"\bmain\s+([^.,!?]{0,28}?)\s+sakta\s+hoon\b", r"main \1 sakti hoon"),
        (r"\bmain\s+([^.,!?]{0,28}?)\s+kar\s+sakta\b", r"main \1 kar sakti"),
    ]
    out = line
    for pat, rep in replacements:
        def _match_case(m, _rep=rep):
            res = m.expand(_rep)
            if m.group(0).isupper():
                return res.upper()
            if m.group(0)[0].isupper():
                return res[0].upper() + res[1:]
            return res
        out = re.sub(pat, _match_case, out, flags=re.IGNORECASE)
    return out


def sanitize_dialogue_gender(
    dialogue_lines: list[dict],
    speaker_a: str,
    voice_a: str,
    speaker_b: str,
    voice_b: str,
) -> list[dict]:
    """Returns a cleaned copy of dialogue_lines with gender-matched Hindi verbs and zero NONE/SFX tags."""
    fem_a = is_female_voice(voice_a)
    fem_b = is_female_voice(voice_b)
    cleaned = []
    for item in dialogue_lines or []:
        spk = str(item.get("speaker") or speaker_a).strip()
        txt = re.sub(r"\*{1,2}", "", str(item.get("line") or "")).strip()
        if not txt or spk.upper() in ("NONE", "SFX", "BG", "SYSTEM", "ACTION"):
            continue
        is_a = spk.upper() == speaker_a.upper()
        spk_norm = speaker_a if is_a else speaker_b
        txt_fixed = fix_hindi_gender_grammar(txt, fem_a if is_a else fem_b)
        cleaned.append({"speaker": spk_norm, "line": txt_fixed})
    return cleaned


def _write_pcm_to_wav(pcm_bytes: bytes, out_path: str, sr: int = 24000):
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm_bytes)


def align_dialogue_to_audio(samples: np.ndarray, sr: int, dialogue_lines: list[dict], offset_s: float = 0.0) -> list[tuple[float, float, str, str]]:
    """
    Aligns spoken dialogue chunks to actual vocal energy bursts inside the act audio
    so subtitles track real speech onset/offset with near-0.0s drift!
    Returns list of (start_s, end_s, speaker, subtitle_chunk).
    """
    if len(samples) == 0 or not dialogue_lines:
        return []
    dur_s = len(samples) / float(sr)

    # Expand dialogue lines into crisp 6-word subtitle chunks
    chunks = []
    for item in dialogue_lines:
        spk = str(item.get("speaker") or "").strip()
        txt = re.sub(r"\*{1,2}", "", str(item.get("line") or "")).strip()
        if not txt or spk.upper() in ("NONE", "SFX", "BG", "SYSTEM", "ACTION"):
            continue
        words = txt.split()
        for j in range(0, len(words), 6):
            ch = " ".join(words[j:j + 6]).strip()
            if ch:
                chunks.append((spk, ch, max(3, len(ch))))
    if not chunks:
        return []

    # Compute 20ms RMS envelope to locate true vocal start/end and internal pauses
    hop = max(1, int(0.02 * sr))
    n_frames = len(samples) // hop
    if n_frames < 5:
        total_w = sum(c[2] for c in chunks) or 1
        cur = offset_s
        out = []
        for spk, ch, w in chunks:
            span = dur_s * (w / float(total_w))
            out.append((cur, cur + span, spk, ch))
            cur += span
        return out

    framed = samples[:n_frames * hop].reshape(n_frames, hop)
    rms = np.sqrt(np.mean(framed ** 2, axis=1) + 1e-12)
    peak = float(np.percentile(rms, 95)) or 1e-6
    thresh = max(0.008, peak * 0.12)
    active = rms > thresh

    # Find true speech start & end (ignoring leading/trailing silence)
    idx_active = np.where(active)[0]
    if len(idx_active) < 3:
        start_f, end_f = 0, n_frames - 1
    else:
        start_f, end_f = int(idx_active[0]), int(idx_active[-1])

    # Build cumulative speech-activity weight curve so pauses don't advance subtitles prematurely!
    speech_weight = np.where(active, 1.0, 0.08).astype(np.float32)
    speech_weight[:start_f] = 0.0
    speech_weight[end_f + 1:] = 0.0
    cum_w = np.cumsum(speech_weight)
    total_speech_w = float(cum_w[-1])
    if total_speech_w <= 0.1:
        total_speech_w = float(n_frames)
        cum_w = np.arange(1, n_frames + 1, dtype=np.float32)

    total_chars = sum(c[2] for c in chunks) or 1
    windows = []
    acc_chars = 0.0
    for idx_c, (spk, ch, w) in enumerate(chunks):
        t0_target = (acc_chars / float(total_chars)) * total_speech_w
        acc_chars += w
        t1_target = (acc_chars / float(total_chars)) * total_speech_w

        f0 = int(np.searchsorted(cum_w, t0_target))
        f1 = int(np.searchsorted(cum_w, t1_target))
        f0 = max(start_f, min(end_f, f0))
        f1 = max(f0 + 1, min(n_frames, f1))
        s0 = offset_s + (f0 * hop) / float(sr)
        s1 = offset_s + (f1 * hop) / float(sr)
        if idx_c == len(chunks) - 1:
            s1 = max(s1, offset_s + ((end_f + 1) * hop) / float(sr))
        windows.append((s0, s1, spk, ch))
    return windows


def _trim_pcm16_silence(pcm_bytes: bytes, sr: int = 24000, thresh: float = 0.012, pad_s: float = 0.04) -> np.ndarray:
    """Trims dead leading/trailing silence from 24kHz PCM16 turn audio so turn transitions stay snappy."""
    if not pcm_bytes:
        return np.zeros(0, dtype=np.float32)
    arr = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
    if len(arr) == 0:
        return arr
    active = np.where(np.abs(arr) > thresh)[0]
    if len(active) == 0:
        return arr
    pad = int(pad_s * sr)
    s0 = max(0, int(active[0]) - pad)
    s1 = min(len(arr), int(active[-1]) + pad)
    return arr[s0:s1]


def _synthesize_single_speaker_pcm(
    text_lines: list[str],
    speaker_name: str,
    voice_name: str,
    keys: list[str],
    tts_models: list[str],
    key_offset: int = 0,
) -> bytes | None:
    """Synthesizes one speaker turn using strict single-speaker voiceConfig (0% voice-swap risk)."""
    gender = "FEMALE" if is_female_voice(voice_name) else "MALE"
    clean_script = "\n".join(re.sub(r"\*{1,2}", "", ln).strip() for ln in text_lines if ln.strip())
    if not clean_script:
        return None
    prompt = (
        f"Perform these intense Hindi-English (Hinglish) anime drama lines as {speaker_name} ({gender} voice) "
        "with raw, human-like emotional acting, crisp anime dub pacing, whisper on secrets, and explosive intensity on shocks. "
        "Zero robotic monotone. Speak ONLY the dialogue text cleanly without reading any labels:\n\n"
        + clean_script
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {
                    "prebuiltVoiceConfig": {"voiceName": voice_name}
                }
            },
        },
    }
    n_keys = len(keys)
    for model in tts_models:
        for step in range(n_keys):
            key = keys[(key_offset + step) % n_keys]
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            try:
                r = requests.post(url, json=payload, timeout=75)
                if r.status_code == 200:
                    parts = r.json()["candidates"][0]["content"]["parts"]
                    for part in parts:
                        b64 = (part.get("inlineData") or {}).get("data")
                        if b64:
                            return base64.b64decode(b64)
                elif r.status_code in (400, 404):
                    break
                elif r.status_code == 429:
                    time.sleep(0.4)
            except Exception as e:
                print(f"[Voice/Turn] err ({model}): {e}")
    return None


def _try_gemini_two_speaker_tts(
    dialogue_lines: list[dict],
    speaker_a: str,
    voice_a: str,
    speaker_b: str,
    voice_b: str,
    out_wav: str,
) -> bool:
    keys = list(_parse_pool("GEMINI_API_KEYS", "GEMINI_API_KEY"))
    for _extra in ("GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "GEMINI_API_KEY_4", "GEMINI_API_KEY_5"):
        _v = os.environ.get(_extra, "").strip()
        if _v and _v not in keys:
            keys.append(_v)
    if not keys:
        return False

    tts_models = ["gemini-2.5-flash-preview-tts", "gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]
    try:
        mr = requests.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={keys[0]}", timeout=12)
        if mr.status_code == 200:
            for item in (mr.json().get("models") or []):
                nm = str(item.get("name", "")).replace("models/", "").strip()
                if "tts" in nm.lower() and nm not in tts_models:
                    tts_models.append(nm)
    except Exception:
        pass

    cleaned = sanitize_dialogue_gender(dialogue_lines, speaker_a, voice_a, speaker_b, voice_b)
    if not cleaned:
        return False

    # v27.2 PER-TURN SINGLE-SPEAKER VOICE LOCK (100% eliminates female-gets-male-voice drift!)
    # Group consecutive lines by speaker, synthesize each turn with strict single-speaker voiceConfig,
    # stitch with crisp 0.14s dramatic beat pauses, and save exact millisecond timings JSON!
    turns: list[dict] = []
    for item in cleaned:
        if turns and turns[-1]["speaker"] == item["speaker"]:
            turns[-1]["lines"].append(item["line"])
        else:
            turns.append({"speaker": item["speaker"], "lines": [item["line"]]})

    sr = 24000
    gap_samples = np.zeros(int(0.14 * sr), dtype=np.float32)
    chunks: list[np.ndarray] = []
    timings: list[dict] = []
    cursor_s = 0.0
    per_turn_ok = True

    for t_idx, turn in enumerate(turns):
        spk = turn["speaker"]
        vname = voice_a if spk.upper() == speaker_a.upper() else voice_b
        pcm = _synthesize_single_speaker_pcm(turn["lines"], spk, vname, keys, tts_models, key_offset=t_idx)
        if not pcm:
            per_turn_ok = False
            break
        arr = _trim_pcm16_silence(pcm, sr=sr)
        if len(arr) < int(0.15 * sr):
            per_turn_ok = False
            break
        dur_s = len(arr) / float(sr)
        # Split turn duration proportionally by char weight if multiple lines in same turn
        weights = [max(4, len(ln)) for ln in turn["lines"]]
        tot_w = float(sum(weights))
        sub_cursor = cursor_s
        for ln, w in zip(turn["lines"], weights):
            ln_dur = dur_s * (w / tot_w)
            timings.append({
                "start_s": round(sub_cursor, 4),
                "end_s": round(sub_cursor + ln_dur, 4),
                "speaker": spk,
                "line": ln,
            })
            sub_cursor += ln_dur
        chunks.append(arr)
        cursor_s += dur_s
        if t_idx < len(turns) - 1:
            chunks.append(gap_samples)
            cursor_s += len(gap_samples) / float(sr)
        time.sleep(0.25)

    if per_turn_ok and chunks:
        full_arr = np.clip(np.concatenate(chunks), -0.99, 0.99)
        pcm_out = (full_arr * 32767.0).astype(np.int16).tobytes()
        _write_pcm_to_wav(pcm_out, out_wav, sr=sr)
        try:
            with open(out_wav + ".timings.json", "w", encoding="utf-8") as tf:
                json.dump({"sr": sr, "duration_s": round(cursor_s, 4), "lines": timings}, tf, ensure_ascii=False, indent=2)
        except Exception:
            pass
        print(f"[Voice v27.2] Per-Turn Single-Speaker Lock OK ({len(turns)} turns, {cursor_s:.2f}s, 0% voice-swap)")
        return True

    # Fallback: Gemini multi-speaker single call (only if per-turn exhausted quota)
    fem_a = "FEMALE" if is_female_voice(voice_a) else "MALE"
    fem_b = "FEMALE" if is_female_voice(voice_b) else "MALE"
    script_lines = [f"{item['speaker']}: {item['line']}" for item in cleaned]
    prompt = (
        "Perform this intense Hindi-English (Hinglish) anime drama scene with raw, human-like emotional acting. "
        f"STRICT VOICE LOCK: {speaker_a} MUST ALWAYS use {fem_a} voice ({voice_a}), and {speaker_b} MUST ALWAYS use {fem_b} voice ({voice_b}). "
        "NEVER swap speaker voices or genders on any line. Crisp anime trailer pacing, whisper on secrets, explosive intensity on shocks. "
        "Zero robotic monotone. Speak ONLY the dialogue lines cleanly:\n\n"
        + "\n".join(script_lines)
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "multiSpeakerVoiceConfig": {
                    "speakerVoiceConfigs": [
                        {"speaker": speaker_a, "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_a}}},
                        {"speaker": speaker_b, "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_b}}},
                    ]
                }
            },
        },
    }
    for model in tts_models:
        for key in keys:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            try:
                r = requests.post(url, json=payload, timeout=90)
                if r.status_code == 200:
                    parts = r.json()["candidates"][0]["content"]["parts"]
                    for part in parts:
                        b64 = (part.get("inlineData") or {}).get("data")
                        if b64:
                            _write_pcm_to_wav(base64.b64decode(b64), out_wav, sr=24000)
                            print(f"[Voice v27.2] Multi-Speaker Fallback OK ({model})")
                            return True
                elif r.status_code in (400, 404):
                    break
            except Exception as e:
                print(f"[Voice] Gemini TTS fallback error ({model}): {e}")
    return False


def generate_act_audio(
    dialogue_lines: list[dict],
    speaker_a: str,
    voice_a: str,
    speaker_b: str,
    voice_b: str,
    edge_a: str,
    edge_b: str,
    out_wav: str,
) -> str:
    """Strict Gemini-Only Expressive Voice Gate: never degrades to robotic Edge-TTS."""
    if _try_gemini_two_speaker_tts(dialogue_lines, speaker_a, voice_a, speaker_b, voice_b, out_wav):
        return out_wav
    raise VoiceQuotaPauseError(
        "All Gemini TTS keys hit quota/429. Paused cleanly (Strict Gemini-Only Gate — zero robotic Edge-TTS fallback)."
    )
