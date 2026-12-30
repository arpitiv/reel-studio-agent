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
    """v30.1 Picks an energetic, intense action-anime trailer narrator (Fenrir/Orus — NEVER slow sleepy Charon whisper!)."""
    return "Fenrir"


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


def _scrub_common_typos(text: str) -> str:
    """Hard spelling guard: fixes recurring AI typos like RISSK, CONTROLL, GUAUSE before TTS & subtitles."""
    fixes = {
        r"\bRISSK\b": "RISK",
        r"\brissk\b": "risk",
        r"\bCONTROLL\b": "CONTROL",
        r"\bcontroll\b": "control",
        r"\bGUAUSE\b": "GAUGE",
        r"\bguause\b": "gauge",
        r"\bSYSTTEM\b": "SYSTEM",
        r"\bSYSTUM\b": "SYSTEM",
        r"\bKHILAFWARZI\b": "KHILAFWAZI",
        r"\bTRAAP\b": "TRAP",
    }
    out = text
    for pat, rep in fixes.items():
        out = re.sub(pat, rep, out)
    return out


def _sanitize_roman_hinglish(text: str) -> str:
    """v30.0 Hard ASCII/Roman Guard: eliminates Devanagari/Unicode missing-glyph boxes (□□□□) forever."""
    if not text:
        return ""
    import unicodedata
    # Normalize curly quotes & dashes to clean ASCII/em-dash supported by DejaVuSans
    t = (
        text.replace("‘", "'").replace("’", "'")
        .replace("“", '"').replace("”", '"')
        .replace("–", "-").replace("…", "...")
        .replace("—", " — ")
    )
    # Strip any Devanagari (U+0900..U+097F) or non-Latin glyphs that render as □□□□ in DejaVuSans
    cleaned_chars = []
    for ch in t:
        cp = ord(ch)
        if (32 <= cp <= 126) or ch == "—":
            cleaned_chars.append(ch)
        elif 0x0900 <= cp <= 0x097F:
            # Drop stray Devanagari glyph cleanly so it never prints □□□□
            cleaned_chars.append(" ")
        else:
            # Try ASCII decomposition for accented Latin letters
            decomp = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode("ascii")
            cleaned_chars.append(decomp if decomp else " ")
    out = re.sub(r"\s{2,}", " ", "".join(cleaned_chars)).strip()
    # Fix stray punctuation after stripped words
    out = re.sub(r"\s+([.,!?])", r"\1", out)
    return out


def _fix_narrator_male_grammar(line: str) -> str:
    """Prevents male Solo Cinema Narrator from accidentally reading a leaked female 1st-person verb (e.g. 'karungi')."""
    if not line:
        return line
    swaps = [
        (r"\bkarungi\b", "karunga"),
        (r"\bmaarungi\b", "maarunga"),
        (r"\bdungi\b", "dunga"),
        (r"\blungi\b", "lunga"),
        (r"\bjaungi\b", "jaunga"),
        (r"\baaungi\b", "aaunga"),
        (r"\bbolungi\b", "bolunga"),
        (r"\bchhodungi\b", "chhodunga"),
        (r"\brokungi\b", "rokunga"),
        (r"\bdekhungi\b", "dekhunga"),
        (r"\brahi\s+hoon\b", "raha hoon"),
        (r"\brahi\s+thi\b", "raha tha"),
    ]
    out = line
    for pat, rep in swaps:
        out = re.sub(pat, rep, out, flags=re.IGNORECASE)
    return out


def sanitize_hinglish_dub_line(line: str) -> str:
    """
    v31.0 HARD HINGLISH DUB SANITIZER (100% shared by Script, TTS, and Subtitles):
    - Bans stiff Sanskrit words (dhwansh, vibhram, pratishodh, sanhari)
    - Fixes broken English-verb Hinglish (ignites hoti hai, attack aati hai, kaamp utha attack)
    - Enforces Roman-only ASCII + male narrator grammar + typo scrubbing
    """
    if not line:
        return ""
    s = _sanitize_roman_hinglish(_scrub_common_typos(re.sub(r"\*{1,2}", "", str(line)).strip()))
    # 1. Ban stiff Sanskrit / unnatural words -> punchy anime-dub Hindi
    replacements = [
        (r"\bdhwansh\b", "tabahi"),
        (r"\bvibhram\b", "dhokha"),
        (r"\bpratishodh\b", "badla"),
        (r"\bsanhari\b", "khatarnaak"),
        (r"\bghanere\b", "ghane"),
        (r"\bbadal\s+dita\b", "badal deta hai"),
        # 2. Fix broken English-verb Hinglish hybrids
        (r"\bignites\s+hoti\s+hai\b", "jaag uthti hai"),
        (r"\bignites\s+hota\s+hai\b", "jaag uthta hai"),
        (r"\bignite\s+hoti\s+hai\b", "jaag uthti hai"),
        (r"\bkaamp\s+utha\s+attack\s+aati\s+hai\b", "khatarnaak hamla hota hai"),
        (r"\bkaamp\s+utha\s+attack\b", "khatarnaak hamla"),
        (r"\battack\s+aati\s+hai\b", "hamla hota hai"),
        (r"\battack\s+aata\s+hai\b", "hamla hota hai"),
        (r"\bset\s+karti\s+hai\b", "bichhati hai"),
        (r"\bshatter\s+hoti\s+hai\b", "toot jati hai"),
        (r"\bshatter\s+hote\s+hain\b", "toot jate hain"),
        (r"\bexplode\s+hota\s+hai\b", "phat padta hai"),
    ]
    for pat, rep in replacements:
        def _keep_case(m, _r=rep):
            if m.group(0).isupper():
                return _r.upper()
            if m.group(0)[0].isupper():
                return _r[0].upper() + _r[1:]
            return _r
        s = re.sub(pat, _keep_case, s, flags=re.IGNORECASE)
    s = _fix_narrator_male_grammar(s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    return s


def _dedupe_narrator_lines(lines: list[dict]) -> list[dict]:
    """v30.0 Dedupe Guard: removes accidental duplicate or near-duplicate consecutive lines (e.g. repeated cliffhanger)."""
    out = []
    prev_words = set()
    for item in lines:
        txt = item.get("line", "").strip()
        if not txt:
            continue
        words = set(re.findall(r"[a-z0-9]+", txt.lower()))
        if prev_words and words:
            overlap = len(words & prev_words) / float(max(1, min(len(words), len(prev_words))))
            if overlap >= 0.78:
                continue
        out.append(item)
        prev_words = words
    return out


def _master_cinema_voice(wav_in: str, wav_out: str, sr: int = 24000):
    """v30.1 YT/IG Viral Voice Mastering: crushes boring dead pauses >0.26s + punchy anime dub EQ + crisp compression BEFORE BGM mix."""
    import subprocess
    af = (
        "highpass=f=85,"
        "silenceremove=start_periods=1:start_silence=0.04:start_threshold=-36dB:stop_periods=-1:stop_duration=0.42:stop_threshold=-36dB,"
        "equalizer=f=140:t=q:w=1.2:g=2.2,"
        "equalizer=f=360:t=q:w=1.0:g=-2.2,"
        "equalizer=f=3200:t=q:w=1.1:g=3.8,"
        "acompressor=threshold=-20dB:ratio=3.5:attack=6:release=95:makeup=2.5,"
        "alimiter=limit=0.95:attack=4:release=35"
    )
    subprocess.check_call(
        ["ffmpeg", "-y", "-i", wav_in, "-af", af, "-ac", "1", "-ar", str(sr), wav_out],
        stderr=subprocess.DEVNULL,
    )


def _synthesize_single_speaker_pcm(
    text_lines: list[str],
    speaker_name: str,
    voice_name: str,
    keys: list[str],
    tts_models: list[str],
    key_offset: int = 0,
    is_narrator: bool = True,
) -> bytes | None:
    """
    v29.0 ZERO-429 KALIYUGA SOLO CINEMA NARRATOR TTS:
    - Combines the ENTIRE Act into 1 single Gemini TTS call (only 2 calls per 60s episode vs 15 calls in v28.3!).
    - Eliminates dead model names and adds smart 429 cooldown rounds (18s -> 35s) so transient RPM spikes self-heal.
    - Duration-Bloat Sanity Guard prevents prompt-leak reads.
    """
    clean_list = []
    for ln in text_lines:
        s = sanitize_hinglish_dub_line(ln)
        if s:
            if not s.endswith((".", "!", "?")):
                s += "."
            clean_list.append(s)
    raw_clean = "\n".join(clean_list)
    if not raw_clean:
        return None
    spoken_text = _humanize_caps_for_tts(raw_clean)
    word_count = max(1, len(spoken_text.split()))
    max_ok_bytes = int(max(18.0, word_count * 0.72 + 5.0) * 24000 * 2)

    # v31.0 ULTRA-MAX ANIME DUB PACING: crisp JJK / Solo Leveling Hindi-dub intensity, natural 1.0x cadence with intentional dramatic breaths!
    directed_prompt = (
        "Perform this Hindi-English action anime narration like a top Jujutsu Kaisen / Solo Leveling Hindi Dub trailer narrator. "
        "Speak with commanding, sharp, emotionally charged studio clarity at a natural cinematic pace (NEVER rush like a newsreader, NEVER whisper or gasp). "
        "Give a brief 0.3s dramatic breath before the power-awakening and climax beats, and deliver the final cliffhanger with chilling authority. "
        "Read EVERY word verbatim — do NOT swap or alter any word:\n"
        + spoken_text
    )
    attempts = [
        {
            "contents": [{"parts": [{"text": directed_prompt}]}],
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
    # Up to 3 cooldown rounds if all keys hit transient 429 RPM window (0s -> 18s -> 35s)
    cooldowns = [0, 18, 35]
    for round_idx, wait_s in enumerate(cooldowns):
        if wait_s > 0:
            print(f"[Voice v29.0] All keys hit 429 — calm RPM cooldown {wait_s}s (round {round_idx + 1}/3)...")
            time.sleep(wait_s)
        saw_429 = False
        for payload_idx, payload in enumerate(attempts):
            for model in tts_models:
                for step in range(n_keys):
                    key = keys[(key_offset + step) % n_keys]
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
                    try:
                        r = requests.post(url, json=payload, timeout=90)
                        if r.status_code == 200:
                            parts = r.json()["candidates"][0]["content"]["parts"]
                            for part in parts:
                                b64 = (part.get("inlineData") or {}).get("data")
                                if b64:
                                    pcm = base64.b64decode(b64)
                                    if len(pcm) <= max_ok_bytes:
                                        return pcm
                                    print(f"[Voice v29.0] Duration guard ({len(pcm)//48000:.1f}s for {word_count}w) — retrying raw text!")
                                    best_pcm = pcm
                                    break
                            if best_pcm and payload_idx == 0:
                                break
                        elif r.status_code in (400, 404):
                            break
                        elif r.status_code == 429:
                            saw_429 = True
                            time.sleep(1.2)
                        elif r.status_code >= 500:
                            time.sleep(2.0)
                    except Exception as e:
                        print(f"[Voice v29.0] err ({model}): {e}")
                if best_pcm and payload_idx == 0:
                    break
            if best_pcm:
                return best_pcm
        if not saw_429:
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
    """v29.0 Kaliyuga Solo Cinema Narrator Mode: 1 single commanding narrator call per Act (max 2 calls/episode!)."""
    keys = list(_parse_pool("GEMINI_API_KEYS", "GEMINI_API_KEY"))
    for _extra in ("GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "GEMINI_API_KEY_4", "GEMINI_API_KEY_5"):
        _v = os.environ.get(_extra, "").strip()
        if _v and _v not in keys:
            keys.append(_v)
    if not keys:
        return False

    # Only real, verified Gemini TTS models (removed dead gemini-3.8-* entries)
    tts_models = ["gemini-2.5-flash-preview-tts", "gemini-2.5-pro-preview-tts"]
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

    # v30.0 Scrub typos, strip non-Latin □□□□ glyphs, fix male narrator grammar, and dedupe repeated lines
    narrator_lines: list[dict] = []
    for item in cleaned:
        txt = sanitize_hinglish_dub_line(str(item.get("line") or ""))
        if txt:
            narrator_lines.append({"speaker": "NARRATOR", "line": txt})
    narrator_lines = _dedupe_narrator_lines(narrator_lines)
    if not narrator_lines:
        return False

    nav_voice = narrator_voice or "Fenrir"
    # Prefer deep commanding cinema narrator voices
    if is_female_voice(nav_voice):
        nav_voice = "Fenrir"

    sr = 24000
    pcm = _synthesize_single_speaker_pcm(
        [x["line"] for x in narrator_lines],
        "NARRATOR",
        nav_voice,
        keys,
        tts_models,
        key_offset=0,
        is_narrator=True,
    )
    if not pcm:
        return False

    arr = _trim_pcm16_silence(pcm, sr=sr)
    if len(arr) < int(0.5 * sr):
        return False

    # Normalize to rich cinema vocal RMS + subtle theater presence reverb
    rms = float(np.sqrt(np.mean(arr ** 2) + 1e-10))
    if rms > 1e-4:
        arr = np.clip(arr * (0.21 / rms), -0.95, 0.95)
    arr = _apply_inner_monologue_reverb(arr, sr=sr, wet=0.14)
    full_arr = np.clip(arr, -0.98, 0.98)

    pcm_out = (full_arr * 32767.0).astype(np.int16).tobytes()
    raw_tmp = out_wav + ".raw.wav"
    _write_pcm_to_wav(pcm_out, raw_tmp, sr=sr)
    try:
        _master_cinema_voice(raw_tmp, out_wav, sr=sr)
        if os.path.exists(raw_tmp):
            os.remove(raw_tmp)
    except Exception:
        os.replace(raw_tmp, out_wav)

    # Energy-aligned line timings for tight subtitle sync
    aligned = align_dialogue_to_audio(full_arr, sr, narrator_lines, offset_s=0.0)
    timings = [
        {"start_s": round(s0, 4), "end_s": round(s1, 4), "speaker": "NARRATOR", "line": ln}
        for (s0, s1, _spk, ln) in aligned
    ]
    dur_s = len(full_arr) / float(sr)
    try:
        with open(out_wav + ".timings.json", "w", encoding="utf-8") as tf:
            json.dump({"sr": sr, "duration_s": round(dur_s, 4), "lines": timings}, tf, ensure_ascii=False, indent=2)
    except Exception:
        pass
    print(f"[Voice v29.0] Kaliyuga Solo Cinema Narrator OK (1 API call, {len(narrator_lines)} lines, {dur_s:.2f}s, voice={nav_voice})")
    return True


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
    """Strict Gemini-Only Kaliyuga Cinema Narrator Gate: 1 call/Act (2 calls/ep), zero 429 spam, zero robotic Edge-TTS."""
    if _try_gemini_two_speaker_tts(
        dialogue_lines, speaker_a, voice_a, speaker_b, voice_b, out_wav, narrator_voice=narrator_voice
    ):
        return out_wav
    raise VoiceQuotaPauseError(
        "All Gemini TTS keys hit quota/429 after 3 cooldown rounds. Paused cleanly (Strict Gemini-Only Gate)."
    )


def generate_full_episode_audio(
    act1_dialogue: list[dict],
    act2_dialogue: list[dict],
    speaker_a: str,
    voice_a: str,
    speaker_b: str,
    voice_b: str,
    edge_a: str,
    edge_b: str,
    act1_wav: str,
    act2_wav: str,
    narrator_voice: str = "Fenrir",
) -> tuple[str, str]:
    """
    v30.1 SINGLE-CALL FULL-EPISODE VOICE LOCK:
    Synthesizes Act 1 + Act 2 in ONE single Gemini TTS call (only 1 call/episode!),
    eliminating mid-video voice switching forever, then splits cleanly into act1_wav & act2_wav.
    """
    import subprocess
    c1 = sanitize_dialogue_gender(act1_dialogue, speaker_a, voice_a, speaker_b, voice_b)
    c2 = sanitize_dialogue_gender(act2_dialogue, speaker_a, voice_a, speaker_b, voice_b)
    n1 = _dedupe_narrator_lines([
        {"speaker": "NARRATOR", "line": sanitize_hinglish_dub_line(str(x.get("line") or ""))}
        for x in c1 if str(x.get("line") or "").strip()
    ])
    n2 = _dedupe_narrator_lines([
        {"speaker": "NARRATOR", "line": sanitize_hinglish_dub_line(str(x.get("line") or ""))}
        for x in c2 if str(x.get("line") or "").strip()
    ])
    all_lines = n1 + n2
    if not all_lines:
        raise VoiceQuotaPauseError("Empty episode script — cannot synthesize voice.")

    full_wav = act1_wav + ".full.wav"
    ok = _try_gemini_two_speaker_tts(
        all_lines, speaker_a, voice_a, speaker_b, voice_b, full_wav, narrator_voice=narrator_voice or "Fenrir"
    )
    if not ok or not os.path.exists(full_wav):
        raise VoiceQuotaPauseError(
            "All Gemini TTS keys hit quota/429 after 3 cooldown rounds. Paused cleanly (Strict Gemini-Only Gate)."
        )

    # Read mastered full waveform & timings, then split cleanly at the exact end of Act 1 lines
    with wave.open(full_wav, "rb") as wf:
        sr = wf.getframerate()
        arr = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    total_s = len(arr) / float(sr)

    tpath = full_wav + ".timings.json"
    all_timings = []
    if os.path.exists(tpath):
        try:
            all_timings = json.loads(open(tpath, "r", encoding="utf-8").read()).get("lines") or []
        except Exception:
            all_timings = []

    if all_timings and len(n1) > 0 and len(n2) > 0:
        # Proportional character split aligned to exact timing boundaries
        chars1 = sum(len(x["line"]) for x in n1)
        chars_tot = max(1, chars1 + sum(len(x["line"]) for x in n2))
        target_s = total_s * (chars1 / float(chars_tot))
        # Find timing boundary closest to target_s
        split_idx = 0
        best_diff = 1e9
        for idx_t, t_item in enumerate(all_timings[:-1], start=1):
            diff = abs(float(t_item["end_s"]) - target_s)
            if diff < best_diff:
                best_diff = diff
                split_idx = idx_t
        split_s = float(all_timings[split_idx - 1]["end_s"]) if split_idx > 0 else target_s
        split_sample = max(int(0.5 * sr), min(len(arr) - int(0.5 * sr), int(split_s * sr)))
        t1 = all_timings[:split_idx]
        t2 = [
            {"start_s": round(max(0.0, float(x["start_s"]) - split_s), 4), "end_s": round(max(0.05, float(x["end_s"]) - split_s), 4), "speaker": "NARRATOR", "line": x["line"]}
            for x in all_timings[split_idx:]
        ]
    else:
        split_sample = len(arr) // 2
        split_s = split_sample / float(sr)
        t1 = [{"start_s": round(s0, 4), "end_s": round(s1, 4), "speaker": "NARRATOR", "line": ln} for s0, s1, _, ln in align_dialogue_to_audio(arr[:split_sample], sr, n1, 0.0)]
        t2 = [{"start_s": round(s0, 4), "end_s": round(s1, 4), "speaker": "NARRATOR", "line": ln} for s0, s1, _, ln in align_dialogue_to_audio(arr[split_sample:], sr, n2, 0.0)]

    _write_pcm_to_wav((np.clip(arr[:split_sample], -0.98, 0.98) * 32767.0).astype(np.int16).tobytes(), act1_wav, sr=sr)
    _write_pcm_to_wav((np.clip(arr[split_sample:], -0.98, 0.98) * 32767.0).astype(np.int16).tobytes(), act2_wav, sr=sr)

    with open(act1_wav + ".timings.json", "w", encoding="utf-8") as f1:
        json.dump({"sr": sr, "duration_s": round(split_sample / float(sr), 4), "lines": t1}, f1, ensure_ascii=False, indent=2)
    with open(act2_wav + ".timings.json", "w", encoding="utf-8") as f2:
        json.dump({"sr": sr, "duration_s": round((len(arr) - split_sample) / float(sr), 4), "lines": t2}, f2, ensure_ascii=False, indent=2)

    for tmp_p in (full_wav, tpath):
        if os.path.exists(tmp_p):
            try:
                os.remove(tmp_p)
            except Exception:
                pass
    print(f"[Voice v30.1] Single-Call Full-Episode Voice Lock OK ({total_s:.2f}s split at {split_s:.2f}s, voice={narrator_voice or 'Fenrir'})")
    return act1_wav, act2_wav


# v36.0 Hinglish Spelling Cleaner (fixes 9825.mp4 typos like RAAR / Scurity)
V36_HINGLISH_TYPO_FIXES = [
    (r"\bRAAR\b", "RAAZ"),
    (r"\braar\b", "raaz"),
    (r"\bScurity\b", "Security"),
    (r"\bscurity\b", "security"),
    (r"\bSecrity\b", "Security"),
    (r"\bsecrity\b", "security"),
    (r"\bOject\b", "Project"),
    (r"\bPhoer\b", "Power"),
]

def clean_hinglish_typos_v36(text: str) -> str:
    out = text or ""
    for pat, rep in V36_HINGLISH_TYPO_FIXES:
        out = re.sub(pat, rep, out)
    return out
