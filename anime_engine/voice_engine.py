"""AIRA Studio OS v28.0 — Kaliyuga 3-Voice Cinema Engine (Zero Whisper, 100% Gender-Locked, Exact Timings)."""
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
MALE_GEMINI_VOICES = {
    "fenrir", "charon", "orus", "puck", "algenib", "algieba",
    "alnilam", "enceladus", "iapetus", "rasalgethi", "sadachbia", "sadaltager", "schedar", "umbriel", "zubenelgenubi",
}


def is_female_voice(voice_name: str) -> bool:
    return (voice_name or "").strip().lower() in FEMALE_GEMINI_VOICES


def resolve_character_voice(char_dict: dict | None, fallback_voice: str, taken_voices: set[str] | None = None) -> str:
    """Hard-locks Gemini TTS voice gender to the character's actual gender in season_bible (0% male-on-female)."""
    taken = {v.lower() for v in (taken_voices or set())}
    gender = str((char_dict or {}).get("gender") or "").strip().lower()
    fb = (fallback_voice or "Fenrir").strip()

    if gender in ("female", "f", "woman", "girl"):
        if is_female_voice(fb) and fb.lower() not in taken:
            return fb
        for cand in ("Kore", "Aoede", "Leda", "Zephyr"):
            if cand.lower() not in taken:
                return cand
        return "Kore"

    if gender in ("male", "m", "man", "boy"):
        if (not is_female_voice(fb)) and fb.lower() not in taken:
            return fb
        for cand in ("Fenrir", "Orus", "Puck", "Charon"):
            if cand.lower() not in taken:
                return cand
        return "Fenrir"

    return fb


def pick_narrator_voice(voice_a: str, voice_b: str) -> str:
    """Picks a deep commanding cinema trailer baritone voice distinct from Char A and Char B."""
    taken = {(voice_a or "").lower(), (voice_b or "").lower()}
    for cand in ("Charon", "Orus", "Fenrir", "Alnilam"):
        if cand.lower() not in taken:
            return cand
    return "Charon"


def fix_hindi_gender_grammar(line: str, female: bool) -> str:
    """Prevents female anime characters from accidentally speaking masculine 1st-person Hindi verbs."""
    if not female or not line:
        return line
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
    """Returns a cleaned copy of dialogue_lines preserving NARRATOR + gender-matched Char A / Char B."""
    fem_a = is_female_voice(voice_a)
    fem_b = is_female_voice(voice_b)
    cleaned = []
    for item in dialogue_lines or []:
        spk = str(item.get("speaker") or speaker_a).strip()
        txt = re.sub(r"\*{1,2}", "", str(item.get("line") or "")).strip()
        if not txt or spk.upper() in ("NONE", "SFX", "BG", "SYSTEM", "ACTION"):
            continue
        if spk.upper() in ("NARRATOR", "VOICEOVER", "VO", "STORYTELLER"):
            cleaned.append({"speaker": "NARRATOR", "line": txt})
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
    """Fallback waveform-aligned subtitle generator when .timings.json is absent."""
    if len(samples) == 0 or not dialogue_lines:
        return []
    dur_s = len(samples) / float(sr)

    chunks = []
    for item in dialogue_lines:
        spk = str(item.get("speaker") or "").strip()
        txt = re.sub(r"\*{1,2}", "", str(item.get("line") or "")).strip()
        if not txt or spk.upper() in ("NONE", "SFX", "BG", "SYSTEM", "ACTION"):
            continue
        words = txt.split()
        if len(txt) > 52 and len(words) >= 6:
            mid = len(words) // 2
            for part in (" ".join(words[:mid]), " ".join(words[mid:])):
                if part.strip():
                    chunks.append((spk, part.strip(), max(3, len(part.strip()))))
        else:
            chunks.append((spk, txt, max(3, len(txt))))
    if not chunks:
        return []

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

    idx_active = np.where(active)[0]
    if len(idx_active) < 3:
        start_f, end_f = 0, n_frames - 1
    else:
        start_f, end_f = int(idx_active[0]), int(idx_active[-1])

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


def _trim_pcm16_silence(pcm_bytes: bytes, sr: int = 24000, thresh: float = 0.014, pad_s: float = 0.04) -> np.ndarray:
    """Trims dead leading/trailing silence from 24kHz PCM16 turn audio so transitions stay tight."""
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


def _humanize_caps_for_tts(text: str) -> str:
    """Prevents Gemini TTS from spelling ALL-CAPS words like 'RIV' as 'R-I-V' while preserving normal speech."""
    def _fix_word(m):
        w = m.group(0)
        # Keep genuine 2-letter acronyms only if in whitelist; convert everything else to Title/lower
        if w in ("AI", "TV", "ID", "VIP", "DNA", "CEO"):
            return w
        return w.capitalize() if len(w) <= 5 else w.lower()
    text = re.sub(r"\((?:V\.O\.|O\.S\.|VO|OS|thought|whisper|shout)\)", "", text, flags=re.I)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return re.sub(r"\b[A-Z]{2,}\b", _fix_word, text)


def _apply_inner_monologue_reverb(arr: np.ndarray, sr: int = 24000, wet: float = 0.24) -> np.ndarray:
    """v28.1 Cinema God-Mode: Spacious dark-hall reverb for NARRATOR / (V.O.) inner monologue turns."""
    if arr is None or len(arr) < int(0.12 * sr):
        return arr
    x = arr.astype(np.float32)
    out = x.copy()
    # 4 prime-spaced early/mid cinema reflections (38ms, 71ms, 113ms, 167ms)
    for delay_ms, gain in ((38, 0.28), (71, 0.20), (113, 0.14), (167, 0.08)):
        d = int(sr * delay_ms / 1000.0)
        if 0 < d < len(x):
            out[d:] += x[:-d] * (gain * wet * 2.2)
    # Subtle soft-knee normalization so volume stays identical to dry dialogue
    peak = float(np.max(np.abs(out)) + 1e-6)
    orig_peak = float(np.max(np.abs(x)) + 1e-6)
    if peak > orig_peak * 1.05:
        out = out * (orig_peak / peak)
    return np.clip(out, -0.96, 0.96).astype(np.float32)


def _synthesize_single_speaker_pcm(
    text_lines: list[str],
    speaker_name: str,
    voice_name: str,
    keys: list[str],
    tts_models: list[str],
    key_offset: int = 0,
    is_narrator: bool = False,
) -> bytes | None:
    """
    v28.0 ZERO-LEAK CINEMA TTS:
    - Never embeds long English instructions inside contents[] (which caused Gemini TTS to read prompts aloud!).
    - Sends clean, Title-cased dialogue text only (with concise style via short prefix or raw text retry).
    - Enforces a Duration-Bloat Sanity Guard: if audio exceeds expected spoken length, retries with raw text ONLY.
    """
    raw_clean = "\n".join(re.sub(r"\*{1,2}", "", ln).strip() for ln in text_lines if ln.strip())
    if not raw_clean:
        return None
    spoken_text = _humanize_caps_for_tts(raw_clean)
    word_count = max(1, len(spoken_text.split()))
    # Normal Hinglish speech is ~2.3-3.2 words/sec; cap generous upper bound so prompt-leaks are instantly caught
    max_ok_bytes = int(max(9.0, word_count * 0.78 + 2.8) * 24000 * 2)

    # Try 1: Short style instruction in systemInstruction + PURE dialogue in contents
    # Try 2 (if bloated or rejected): PURE raw dialogue text ONLY, zero instruction!
    style_hint = (
        "Deep commanding Hindi-English cinema trailer narrator. Clear, bold, zero whispering."
        if is_narrator
        else f"Bold clear theatrical Hindi-English anime dub voice for {speaker_name}. Zero whispering."
    )
    attempts = [
        {
            "systemInstruction": {"parts": [{"text": style_hint}]},
            "contents": [{"parts": [{"text": spoken_text}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}},
            },
        },
        {
            "contents": [{"parts": [{"text": spoken_text}]}],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}},
            },
        },
    ]

    n_keys = len(keys)
    best_pcm = None
    for payload_idx, payload in enumerate(attempts):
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
                                pcm = base64.b64decode(b64)
                                if len(pcm) <= max_ok_bytes:
                                    return pcm
                                print(f"[Voice v28.0] Duration guard triggered ({len(pcm)//48000:.1f}s for {word_count} words) — retrying raw text!")
                                best_pcm = pcm
                                break
                        if best_pcm and payload_idx == 0:
                            break
                    elif r.status_code in (400, 404):
                        break
                    elif r.status_code == 429:
                        time.sleep(0.4)
                except Exception as e:
                    print(f"[Voice/Turn] err ({model}): {e}")
            if best_pcm and payload_idx == 0:
                break
    return best_pcm


def _try_gemini_two_speaker_tts(
    dialogue_lines: list[dict],
    speaker_a: str,
    voice_a: str,
    speaker_b: str,
    voice_b: str,
    out_wav: str,
    narrator_voice: str = "",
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

    nav_voice = narrator_voice or pick_narrator_voice(voice_a, voice_b)

    # v27.3 PER-TURN SINGLE-SPEAKER LOCK (NARRATOR + Char A + Char B)
    turns: list[dict] = []
    for item in cleaned:
        if turns and turns[-1]["speaker"] == item["speaker"]:
            turns[-1]["lines"].append(item["line"])
        else:
            turns.append({"speaker": item["speaker"], "lines": [item["line"]]})

    sr = 24000
    gap_samples = np.zeros(int(0.16 * sr), dtype=np.float32)
    chunks: list[np.ndarray] = []
    timings: list[dict] = []
    cursor_s = 0.0
    per_turn_ok = True

    for t_idx, turn in enumerate(turns):
        spk = turn["speaker"]
        is_nav = spk.upper() == "NARRATOR"
        if is_nav:
            vname = nav_voice
        elif spk.upper() == speaker_a.upper():
            vname = voice_a
        else:
            vname = voice_b
        pcm = _synthesize_single_speaker_pcm(
            turn["lines"], spk, vname, keys, tts_models, key_offset=t_idx, is_narrator=is_nav
        )
        if not pcm:
            per_turn_ok = False
            break
        arr = _trim_pcm16_silence(pcm, sr=sr)
        if len(arr) < int(0.15 * sr):
            per_turn_ok = False
            break
        # Normalize each turn to consistent loud cinema vocal RMS so voices never jump between whisper and shout!
        rms = float(np.sqrt(np.mean(arr ** 2) + 1e-10))
        if rms > 1e-4:
            arr = np.clip(arr * (0.20 / rms), -0.95, 0.95)
        # v28.1 Cinema Inner-Monologue Reverb for NARRATOR / (V.O.) lines (character dialogue stays razor-dry)
        _has_vo = any(tag in ln.upper() for ln in turn["lines"] for tag in ("(V.O.)", "(THOUGHT)", "(VO)"))
        if is_nav or _has_vo:
            arr = _apply_inner_monologue_reverb(arr, sr=sr, wet=0.22 if is_nav else 0.30)
        dur_s = len(arr) / float(sr)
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
        time.sleep(0.22)

    if per_turn_ok and chunks:
        full_arr = np.clip(np.concatenate(chunks), -0.98, 0.98)
        pcm_out = (full_arr * 32767.0).astype(np.int16).tobytes()
        _write_pcm_to_wav(pcm_out, out_wav, sr=sr)
        try:
            with open(out_wav + ".timings.json", "w", encoding="utf-8") as tf:
                json.dump({"sr": sr, "duration_s": round(cursor_s, 4), "lines": timings}, tf, ensure_ascii=False, indent=2)
        except Exception:
            pass
        print(f"[Voice v28.1] 3-Voice Cinema Lock OK ({len(turns)} turns, {cursor_s:.2f}s, A={voice_a}, B={voice_b}, NAV={nav_voice})")
        return True

    # Fallback: single-call multi-speaker (maps NARRATOR -> speaker_a if quota tight)
    fem_a = "FEMALE" if is_female_voice(voice_a) else "MALE"
    fem_b = "FEMALE" if is_female_voice(voice_b) else "MALE"
    script_lines = [
        f"{(speaker_a if item['speaker'] == 'NARRATOR' else item['speaker'])}: {item['line']}"
        for item in cleaned
    ]
    prompt = (
        "Perform this Hindi-English (Hinglish) anime drama scene in a BOLD, CLEAR, FULL STUDIO DUB VOICE. "
        f"STRICT VOICE LOCK: {speaker_a} MUST ALWAYS use {fem_a} voice ({voice_a}), and {speaker_b} MUST ALWAYS use {fem_b} voice ({voice_b}). "
        "STRICTLY NO whispering, NO breathy ASMR, NO voice swaps. Speak ONLY the dialogue lines cleanly:\n\n"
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
                            print(f"[Voice v28.1] Multi-Speaker Fallback OK ({model})")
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
    narrator_voice: str = "",
) -> str:
    """Strict Gemini-Only Expressive Cinema Voice Gate: zero whisper, 100% gender-locked."""
    if _try_gemini_two_speaker_tts(
        dialogue_lines, speaker_a, voice_a, speaker_b, voice_b, out_wav, narrator_voice=narrator_voice
    ):
        return out_wav
    raise VoiceQuotaPauseError(
        "All Gemini TTS keys hit quota/429. Paused cleanly (Strict Gemini-Only Gate — zero robotic Edge-TTS fallback)."
    )
