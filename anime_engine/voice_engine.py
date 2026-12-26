"""Anime Cinema Voice Engine v2.7 — Strict Gemini Native Multi-Speaker Expressive TTS."""
import os
import wave
import base64
import requests
from anime_engine.key_pool import _parse_pool


class VoiceQuotaPauseError(RuntimeError):
    """Raised when all Gemini TTS keys hit quota/429 — pauses cleanly instead of robotic Edge-TTS."""


def _write_pcm_to_wav(pcm_bytes: bytes, out_path: str, sr: int = 24000):
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm_bytes)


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
    script_lines = []
    for item in dialogue_lines:
        spk = (item.get("speaker") or speaker_a).strip()
        txt = (item.get("line") or "").strip()
        if not txt:
            continue
        spk_norm = speaker_a if spk.upper() == speaker_a.upper() else speaker_b
        script_lines.append(f"{spk_norm}: {txt}")

    if not script_lines:
        return False

    prompt = (
        "Perform this intense Hindi-English (Hinglish) anime drama scene with raw, human-like emotional acting. "
        "Vary pitch, whisper on secrets, crack with betrayal, raise intensity on shocks, and add natural micro-pauses. "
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
                    data = r.json()
                    parts = data["candidates"][0]["content"]["parts"]
                    for part in parts:
                        inline = part.get("inlineData") or {}
                        b64 = inline.get("data")
                        if b64:
                            _write_pcm_to_wav(base64.b64decode(b64), out_wav, sr=24000)
                            print(f"[Voice] Gemini Native Multi-Speaker TTS OK ({model})")
                            return True
                elif r.status_code in (400, 404):
                    break
            except Exception as e:
                print(f"[Voice] Gemini TTS attempt error ({model}): {e}")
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
