"""2-Speaker Hinglish Anime Dub Engine (Gemini Multi-Speaker TTS Pool + edge-tts Fallback)."""
import os
import wave
import time
import base64
import asyncio
import subprocess
import requests
from anime_engine.key_pool import GEMINI_POOL


def _write_pcm_to_wav(pcm_bytes: bytes, out_path: str, sr: int = 24000):
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm_bytes)


def _try_gemini_two_speaker_tts(dialogue_lines: list[dict], speaker_a: str, voice_a: str, speaker_b: str, voice_b: str, out_wav: str) -> bool:
    script = "\n".join(f"{item['speaker']}: {item['line']}" for item in dialogue_lines if item.get("line"))
    prompt_text = (
        "Perform this intense Hindi-English anime dialogue with cinematic emotion, crisp pacing, and dramatic tension:\n\n"
        + script
    )
    tts_models = ["gemini-2.5-flash-preview-tts", "gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]

    for pos, key in GEMINI_POOL.iter_keys():
        for model in tts_models:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            payload = {
                "contents": [{"parts": [{"text": prompt_text}]}],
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
            try:
                r = requests.post(url, json=payload, timeout=90)
                if r.status_code == 200:
                    parts = r.json()["candidates"][0]["content"]["parts"]
                    for part in parts:
                        inline = part.get("inlineData") or part.get("inline_data")
                        if inline and inline.get("data"):
                            raw = base64.b64decode(inline["data"])
                            mime = inline.get("mimeType", "") or inline.get("mime_type", "")
                            if "wav" in mime:
                                with open(out_wav, "wb") as f:
                                    f.write(raw)
                            else:
                                _write_pcm_to_wav(raw, out_wav, sr=24000)
                            print(f"[TTS] Gemini[{pos}]/{model} OK -> {out_wav}")
                            return True
                if r.status_code in (429, 503):
                    GEMINI_POOL.advance(pos)
                    time.sleep(1.2)
                    continue
                if r.status_code == 404:
                    continue
            except Exception as exc:
                print(f"[TTS] Gemini[{pos}]/{model} err: {exc}")
    return False


async def _edge_tts_dialogue(dialogue_lines: list[dict], speaker_a: str, edge_a: str, edge_b: str, out_wav: str):
    import edge_tts

    tmp_dir = os.path.dirname(out_wav)
    seg_files = []
    for i, item in enumerate(dialogue_lines):
        txt = (item.get("line") or "").strip()
        if not txt:
            continue
        voice = edge_a if item.get("speaker") == speaker_a else edge_b
        mp3_p = os.path.join(tmp_dir, f"_seg_{os.path.basename(out_wav)}_{i}.mp3")
        comm = edge_tts.Communicate(txt, voice=voice, rate="+6%")
        await comm.save(mp3_p)
        seg_files.append(mp3_p)

    list_txt = os.path.join(tmp_dir, f"_concat_{os.path.basename(out_wav)}.txt")
    with open(list_txt, "w", encoding="utf-8") as f:
        for p in seg_files:
            f.write(f"file '{p}'\n")
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_txt, "-ac", "1", "-ar", "24000", out_wav],
        check=True,
        stderr=subprocess.DEVNULL,
    )
    for p in seg_files + [list_txt]:
        if os.path.exists(p):
            os.remove(p)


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
    """Generates a 2-speaker Hinglish act WAV using Gemini TTS Pool, with edge-tts free fallback."""
    os.makedirs(os.path.dirname(out_wav), exist_ok=True)
    if GEMINI_POOL.has_keys():
        if _try_gemini_two_speaker_tts(dialogue_lines, speaker_a, voice_a, speaker_b, voice_b, out_wav):
            return out_wav
    print(f"[TTS] Using edge-tts 2-speaker fallback -> {out_wav}")
    asyncio.run(_edge_tts_dialogue(dialogue_lines, speaker_a, edge_a, edge_b, out_wav))
    return out_wav
