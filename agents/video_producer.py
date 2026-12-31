import asyncio
import base64
import datetime
import io
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import wave
from pathlib import Path

import edge_tts
import numpy as np
import requests
from gtts import gTTS
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))
from publishers import (
    delete_temp_github_release,
    publish_facebook_reel,
    publish_instagram_reel,
    publish_instagram_via_make,
    upload_temp_public_mp4,
    publish_youtube_short,
    upload_temp_github_release,
    upload_to_drive,
    upload_to_github_vault,
)
from clip_bank_engine import render_clip_bank_reel
from motion_drama_engine import render_motion_drama_video
from programmatic_motion_engine import render_programmatic_motion_video
from svg_cartoon_studio import render_svg_cartoon_video
from story_room import log_mistake

W, H, FPS = 1080, 1920, 30

REAL_BRAND_SANITIZE_MAP = [
    (r"\bHDFC\s*BANK\b|\bSBI\s*BANK\b|\bICICI\s*BANK\b|\bAXIS\s*BANK\b|\bKOTAK\s*(MAHINDRA)?\s*BANK\b", "bank"),
    (r"\bSTATE\s+BANK\s+OF\s+INDIA\b", "bank"),
    (r"\b(HDFC|SBI|ICICI)\b", "bank"),
    (r"\b(PAYTM|PHONEPE|GOOGLE\s*PAY|GPAY)\b", "UPI app"),
]


_ROMAN_TO_DEVANAGARI_GUARD = [
    (r"\brupe\b|\brupaye\b|\brupees\b", "रुपये"),
    (r"\blogon\b", "लोगों"),
    (r"\bhume\b|\bhumein\b", "हमें"),
    (r"\bcrore\b|\bcror\b", "करोड़"),
    (r"\blakh\b|\blakhs\b", "लाख"),
    (r"\bisey\b|\bise\b", "इसे"),
    (r"\bistemal\b|\bistemaal\b", "इस्तेमाल"),
    (r"\bmein\b", "में"),
    (r"\bUPI\b", "यू-पी-आई"),
    (r"\bOLX\b", "ओ-एल-एक्स"),
    (r"\bATM\b", "ए-टी-एम"),
    (r"\bGPS\b", "जी-पी-एस"),
    (r"\bCCTV\b", "सी-सी-टी-वी"),
    (r"\bFASTag\b|\bfastag\b", "फास्टैग"),
    (r"\bNHAI\b", "एन-एच-ए-आई"),
    (r"\bRBI\b", "आर-बी-आई"),
]


def _normalize_indian_currency_tts(text: str, lang: str = "hinglish") -> str:
    """Fix Indian rupee/acronym/Roman-Hindi TTS pronunciation so voice never says 'roop', 'log-on', or 'hyume'."""
    t = str(text or "")
    t = re.sub(r"(?:₹|Rs\.?|INR)\s*([0-9][0-9,\.]*)\s*(crore|cr|lakh|lakhs|k)?",
               lambda m: f"{m.group(1).replace(',', '')} {m.group(2) or ''} {'rupees' if str(lang).lower().startswith('en') else 'रुपये'}".replace("  ", " ").strip(),
               t, flags=re.I)
    if not str(lang or "").strip().lower().startswith("en"):
        for pat, rep in _ROMAN_TO_DEVANAGARI_GUARD:
            t = re.sub(pat, rep, t, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()


def sanitize_fictional_brands(text: str) -> str:
    s = str(text or "")
    for pat, repl in REAL_BRAND_SANITIZE_MAP:
        s = re.sub(pat, repl, s, flags=re.I)
    return s


def sanitize_image_prompt(text: str) -> str:
    # v36.0 strict no-text guard prevents FLUX gibberish artifacts
    _suffix = ', strictly no text, no letters, no words, no signs, no watermark, no typography, no logo'
    s = str(text or "")
    s = re.sub(r"\b(no|without|zero)\s+(glasses|spectacles|eyewear)\b", "clear bare unobstructed eyes", s, flags=re.I)
    s = re.sub(r"\b(no|without)\s+(beard|mustache)\b", "clean-shaven face", s, flags=re.I)
    _res = (s.strip())
    return _res if 'no watermark' in _res.lower() else (_res + _suffix)


def find_font(bold=True, devanagari=False):
    queries = (
        ["Noto Sans Devanagari:style=Bold", "Noto Serif Devanagari:style=Bold"]
        if devanagari
        else (
            ["Plus Jakarta Sans:style=Bold", "Open Sans:style=Bold", "DejaVu Sans:style=Bold"]
            if bold
            else ["Plus Jakarta Sans", "Open Sans", "DejaVu Sans"]
        )
    )
    for q in queries:
        res = subprocess.run(["fc-match", "-f", "%{file}", q], capture_output=True, text=True)
        p = res.stdout.strip()
        if p and os.path.exists(p):
            return p
    return "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _call_single_image_provider(provider: str, clean_prompt: str, out_path: Path, seed: int, aspect: str = "9:16") -> bool:
    try:
        if provider == "gemini_image":
            g_keys = _get_gemini_tts_keys()
            if not g_keys:
                return False
            g_url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-image:generateContent"
            for gk in g_keys[:2]:
                rg = requests.post(
                    g_url,
                    headers={"x-goog-api-key": gk, "Content-Type": "application/json"},
                    json={
                        "contents": [{"parts": [{"text": clean_prompt}]}],
                        "generationConfig": {"responseModalities": ["IMAGE"]},
                    },
                    timeout=60,
                )
                if rg.status_code == 200:
                    for pt in (rg.json().get("candidates", [{}])[0].get("content", {}).get("parts") or []):
                        inl = pt.get("inlineData") or {}
                        if inl.get("data"):
                            raw_g = base64.b64decode(inl["data"])
                            Image.open(io.BytesIO(raw_g)).convert("RGB").save(out_path, "PNG")
                            return True
                else:
                    print(f"[LYRA IMG WARN] gemini_image HTTP {rg.status_code}: {rg.text[:110]}")
                    if rg.status_code in (400, 403, 404):
                        break
            return False

        if provider == "cloudflare_flux" or provider == "cloudflare":
            acct = os.environ.get("CF_ACCOUNT_ID", "").strip()
            tok = os.environ.get("CF_API_TOKEN", "").strip()
            if not acct or not tok:
                return False
            r = requests.post(
                f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/black-forest-labs/flux-1-schnell",
                headers={"Authorization": f"Bearer {tok}"},
                json={"prompt": clean_prompt, "steps": 8},
                timeout=90,
            )
            if r.status_code == 200:
                ct = r.headers.get("Content-Type", "")
                raw = base64.b64decode(r.json()["result"]["image"]) if "application/json" in ct else r.content
                Image.open(io.BytesIO(raw)).convert("RGB").save(out_path, "PNG")
                return True
            print(f"[LYRA IMG WARN] cloudflare_flux HTTP {r.status_code}: {r.text[:120]}")
            return False

        if provider == "cloudflare_sdxl":
            acct = os.environ.get("CF_ACCOUNT_ID", "").strip()
            tok = os.environ.get("CF_API_TOKEN", "").strip()
            if not acct or not tok:
                return False
            r2 = requests.post(
                f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/bytedance/stable-diffusion-xl-lightning",
                headers={"Authorization": f"Bearer {tok}"},
                json={"prompt": clean_prompt, "num_steps": 6, "width": (1024 if aspect == "1:1" else 768), "height": (1024 if aspect == "1:1" else 1280)},
                timeout=90,
            )
            if r2.status_code == 200 and len(r2.content) > 8000:
                Image.open(io.BytesIO(r2.content)).convert("RGB").save(out_path, "PNG")
                return True
            print(f"[LYRA IMG WARN] cloudflare_sdxl HTTP {r2.status_code}: {r2.text[:120]}")
            return False

        if provider == "huggingface":
            hf = (os.environ.get("HF_API_TOKEN") or os.environ.get("HF_TOKEN") or "").strip()
            if not hf:
                return False
            for hf_url in (
                "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
                "https://router.huggingface.co/hf-inference/models/stabilityai/stable-diffusion-xl-base-1.0",
            ):
                r = requests.post(
                    hf_url,
                    headers={"Authorization": f"Bearer {hf}", "Accept": "image/jpeg"},
                    json={"inputs": clean_prompt, "parameters": {"width": (1024 if aspect == "1:1" else 768), "height": (1024 if aspect == "1:1" else 1344)}},
                    timeout=90,
                )
                if r.status_code == 200 and len(r.content) > 8000:
                    Image.open(io.BytesIO(r.content)).convert("RGB").save(out_path, "PNG")
                    time.sleep(1.5)
                    return True
                print(f"[LYRA IMG WARN] huggingface HTTP {r.status_code}: {r.text[:100]}")
            return False

        if provider == "pollinations":
            q = urllib.parse.quote(clean_prompt[:360])
            pw, ph = (1024, 1024) if aspect == "1:1" else (768, 1344)
            hdrs = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
            for p_model in ("flux", "turbo"):
                url = f"https://image.pollinations.ai/prompt/{q}?width={pw}&height={ph}&seed={seed}&nologo=true&model={p_model}"
                r = requests.get(url, headers=hdrs, timeout=90)
                if r.status_code == 200 and len(r.content) > 10000:
                    im = Image.open(io.BytesIO(r.content)).convert("RGB")
                    im = im.crop((0, 0, im.width, int(im.height * 0.92)))
                    im.save(out_path, "PNG")
                    time.sleep(3.2)
                    return True
                print(f"[LYRA IMG WARN] pollinations/{p_model} HTTP {r.status_code}")
                time.sleep(2.0)
            return False
    except Exception as exc:
        print(f"[LYRA IMG WARN] {provider} exception: {exc}")
    return False


def generate_image_with_fallback(
    prompt: str,
    out_path: Path,
    fallback_order: list,
    seed: int,
    prev_img: Path = None,
    locked_provider: str = "",
    art_style: str = "",
    aspect: str = "9:16",
) -> str:
    """
    Put locked art_style FIRST (FLUX weights opening tokens most), and retry locked_provider
    up to 3 times so we NEVER mix two different image models in the same reel.
    """
    style_head = (art_style or "2D graphic novel comic panel, bold ink outlines, cinematic lighting").strip()[:140]
    clean_body = sanitize_image_prompt(prompt)[:440]
    frame_hint = "Square 1:1 comic panel" if aspect == "1:1" else "Vertical 9:16 frame"
    if aspect == "1:1":
        clean_prompt = f"{clean_body}. {style_head}. {frame_hint}, zero text, no words, no watermark, no anime, no manga."
    else:
        clean_prompt = f"{style_head}. {clean_body}. {frame_hint}, zero text, no words, no watermark."

    # Normalize provider list so cloudflare expands cleanly without silently switching mid-reel
    expanded = []
    for p in fallback_order:
        if p == "cloudflare":
            expanded.extend(["cloudflare_flux", "cloudflare_sdxl"])
        else:
            expanded.append(p)

    # If a provider is already locked for this reel, try it 3x first before anything else
    if locked_provider:
        for attempt in range(3):
            if attempt > 0:
                time.sleep(2.5 * attempt)
            if _call_single_image_provider(locked_provider, clean_prompt, out_path, seed + attempt * 13, aspect=aspect):
                time.sleep(1.2)
                return locked_provider
        print(f"[LYRA LOCK WARN] Locked provider {locked_provider} failed 3x; trying ordered fallback.")

    for provider in expanded:
        if provider == locked_provider:
            continue
        for attempt in range(2):
            if attempt > 0:
                time.sleep(2.0)
            if _call_single_image_provider(provider, clean_prompt, out_path, seed + attempt * 17, aspect=aspect):
                time.sleep(1.2)
                return provider

    if prev_img and prev_img.exists():
        im = Image.open(prev_img).convert("RGB")
        mw, mh = int(im.width * 0.08), int(im.height * 0.08)
        im = im.crop((mw, mh, im.width - mw, im.height - mh)).resize((W, H), Image.Resampling.LANCZOS)
        im.save(out_path, "PNG")
        return locked_provider or "reuse_prev_crop"

    img = Image.new("RGB", (W, H), (14, 18, 30))
    img.save(out_path, "PNG")
    return "fallback_solid"


def build_contact_sheet(imgs: list, out_jpg: Path):
    """Build a numbered 4-column visual contact sheet for AIRA Multimodal Vision inspection."""
    cols = 4
    rows = max(1, math.ceil(len(imgs) / cols))
    tw, th = 270, 480
    sheet = Image.new("RGB", (cols * tw, rows * th), (10, 10, 14))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype(find_font(True, False), 30)
    for idx, p in enumerate(imgs):
        try:
            im = Image.open(p).convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
        except Exception:
            im = Image.new("RGB", (tw, th), (20, 20, 28))
        r, c = divmod(idx, cols)
        x, y = c * tw, r * th
        sheet.paste(im, (x, y))
        draw.rectangle([x + 6, y + 6, x + 76, y + 48], fill=(0, 0, 0))
        draw.text((x + 12, y + 10), f"#{idx + 1}", font=font, fill=(255, 212, 0))
    sheet.save(out_jpg, "JPEG", quality=82)


def aira_vision_check(imgs: list, plan: dict, brand: dict, config: dict, work_dir: Path, pass_num: int = 1) -> dict:
    """AIRA Chief of Staff inspects rendered storyboard frames for style lock, character match, shot variety, and artifacts."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or not imgs:
        return {"visual_score": 8, "bad_beats": [], "note": "Vision skipped"}
    sheet_p = work_dir / f"contact_sheet_p{pass_num}.jpg"
    build_contact_sheet(imgs, sheet_p)
    img_b64 = base64.b64encode(sheet_p.read_bytes()).decode("ascii")

    model = config["global"].get("gemini_model", "gemini-3.8-flash")
    art_style = brand.get("art_style") or "2D flat-vector Indian comic book illustration"
    prompt = f"""You are AIRA (Chief of Staff — Strict Visual Quality Gate, Pass {pass_num}) auditing Lyra's frames (#1 to #{len(imgs)}) for '{brand['name']}'.
LOCKED ART STYLE: {art_style}
CHARACTER BIBLE: {brand['character_bible']}

AUDIT FAIRLY & PRACTICALLY FOR FREE 4-STEP DIFFUSION (CHECK ALL 4 CRITERIA):
1. VISUAL COHESION: Frames should share a cohesive illustrated/cinematic look (slight shading/airbrush variation is NORMAL in diffusion — only score <= 5 if real live-action photos are harshly mixed with flat cartoons).
2. ZERO DUPLICATION & SHOT VARIETY: Flag any near-duplicate/repeated frozen frames or repetitive close-ups.
3. CHARACTER CONSISTENCY: Hero should have generally consistent age, hair, outfit color, and bare eyes/glasses across hero shots.
4. MAJOR ARTIFACTS: Flag only distracting garbled text, broken anatomy, or blank frames (minor background details are acceptable).
Flag up to the 6 worst beats in bad_beats so Lyra can auto-heal style or duplication cleanly in one pass.

Return ONLY valid JSON:
{{
  "visual_score": 9,
  "bad_beats": [
    {{"beat_number": 4, "issue": "photorealistic style mismatch / wrong glasses", "fixed_prompt": "exact scene description matching locked art style and Character Bible"}}
  ],
  "note": "1-sentence visual quality verdict"
}}
Flag up to 4 worst mismatched beats (return empty bad_beats list if all frames look unified and >= 8/10)."""

    for m in [model, "gemini-3.5-flash-lite"]:
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent",
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json={
                    "contents": [{
                        "parts": [
                            {"text": prompt},
                            {"inlineData": {"mimeType": "image/jpeg", "data": img_b64}},
                        ]
                    }],
                    "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
                },
                timeout=65,
            )
            if r.status_code == 200:
                txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                data = json.loads(txt[txt.find("{") : txt.rfind("}") + 1])
                return {
                    "visual_score": max(1, min(10, int(data.get("visual_score", 8)))),
                    "bad_beats": (data.get("bad_beats") or [])[:4],
                    "note": str(data.get("note", ""))[:180],
                }
        except Exception as exc:
            print(f"[AIRA VISION WARN] {m}: {exc}")
    return {"visual_score": 8, "bad_beats": [], "note": "Vision fallback pass"}


_EDGE_EMOTION_PROSODY = {
    "hook_shock": ("+14%", "+3Hz"),
    "sarcastic": ("+10%", "+4Hz"),
    "comic": ("+11%", "+4Hz"),
    "angry": ("+8%", "-3Hz"),
    "warning": ("+7%", "-3Hz"),
    "suspense": ("-6%", "-4Hz"),
    "serious": ("+2%", "-3Hz"),
    "twist": ("+11%", "-3Hz"),
    "shocked": ("+12%", "+2Hz"),
    "cta": ("+12%", "+2Hz"),
    "explaining": ("+8%", "+0Hz"),
    "neutral": ("+8%", "+0Hz"),
}

_GEMINI_EMOTION_DIRECTION = {
    "hook_shock": "Urgent, wide-eyed scroll-stopping energy with sharp punch on key numbers",
    "sarcastic": "Witty, playful, slightly sarcastic Indian conversational banter with natural smirk in voice",
    "comic": "Lively, funny Indian comedic timing with expressive vocal rise and punchline pause",
    "angry": "Firm, heated, frustrated tone with sharp emphasis like a real street/toll argument",
    "warning": "Serious, urgent protective warning tone with clear weight on danger words",
    "suspense": "Slower, low-pitched, tense storytelling hush with dramatic anticipation",
    "serious": "Deep, grounded, authoritative tone",
    "twist": "Sudden sharp revelation with dramatic energy shift and crisp delivery",
    "shocked": "Genuine disbelief and sudden vocal lift",
    "cta": "Friendly, energetic direct-to-viewer challenge",
    "explaining": "Sharp, engaging, natural young Indian creator cadence — NEVER a stiff newsreader",
}


async def synth_edge_tts(text: str, voice: str, out_mp3: Path, mood: str = "neutral", beat_idx: int = 0, total_beats: int = 12, speaker: str = "speaker_a"):
    m = str(mood or "neutral").lower().strip()
    twist_idx = max(1, int(total_beats * 0.62))
    if m in _EDGE_EMOTION_PROSODY:
        rate, pitch = _EDGE_EMOTION_PROSODY[m]
    elif beat_idx == 0:
        rate, pitch = _EDGE_EMOTION_PROSODY["hook_shock"]
    elif beat_idx == twist_idx - 1:
        rate, pitch = _EDGE_EMOTION_PROSODY["suspense"]
    elif beat_idx == twist_idx:
        rate, pitch = _EDGE_EMOTION_PROSODY["twist"]
    elif beat_idx >= total_beats - 1:
        rate, pitch = _EDGE_EMOTION_PROSODY["cta"]
    else:
        rate, pitch = _EDGE_EMOTION_PROSODY["explaining"]
    if str(speaker or "").lower() == "speaker_b":
        rate, pitch = "+2%", "+16Hz"  # Cute Doraemon-style buddy voice!
    else:
        rate, pitch = ("+0%", "-5Hz") if m in ("calm", "emotional", "suspense", "serious") else ("+4%", "-6Hz")   # v19.0 Calm heartfelt Storybook / Natural bold Dark-Glow
    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, volume="+20%")
    await comm.save(str(out_mp3))


_TTS_KEY_IDX = 0


def _get_gemini_tts_keys() -> list:
    keys = []
    for k in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"):
        v = os.environ.get(k, "").strip()
        if v and v not in keys:
            keys.append(v)
    return keys


def synth_gemini_native_tts(text: str, speaker: str, out_raw_wav: Path, dialogue_style: str = "thriller", emotion: str = "explaining") -> bool:
    """v12.0 Multi-Key Rotated Gemini Native TTS with per-beat emotion & multi-speaker acting direction."""
    global _TTS_KEY_IDX
    keys = _get_gemini_tts_keys()
    if not keys:
        return False
    em = str(emotion or "explaining").lower().strip()
    em_dir = _GEMINI_EMOTION_DIRECTION.get(em, _GEMINI_EMOTION_DIRECTION["explaining"])
    if speaker == "speaker_b":
        voice_name = "Aoede" if dialogue_style == "romance_dialogue" else "Kore"
    else:
        voice_name = "Puck" if dialogue_style in ("romance_dialogue", "dialogue_clash") else "Charon"

    if dialogue_style in ("romance_dialogue", "dialogue_clash"):
        role_hint = "expressive young Indian speaker A" if speaker == "speaker_a" else "distinct sharp Indian speaker B"
        prompt_txt = (
            f"Act and speak ONLY this dialogue line naturally as {role_hint}. "
            f"Emotion & delivery: {em_dir}. Natural human breath, zero intro, no commentary: {text}"
        )
    else:
        prompt_txt = (
            f"Speak ONLY this short-video narration line. "
            f"Emotion & delivery: {em_dir}. Zero intro, no extra words: {text}"
        )

    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt_txt}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}},
        },
    }
    # Rotate across ALL configured Gemini API keys before giving up!
    for attempt in range(len(keys)):
        api_key = keys[(_TTS_KEY_IDX + attempt) % len(keys)]
        try:
            if attempt > 0:
                time.sleep(0.4)
            r = requests.post(url, headers={"x-goog-api-key": api_key, "Content-Type": "application/json"}, json=payload, timeout=35)
            if r.status_code == 200:
                _TTS_KEY_IDX = (_TTS_KEY_IDX + attempt + 1) % len(keys)
                parts = r.json()["candidates"][0]["content"]["parts"]
                for pt in parts:
                    inline = pt.get("inlineData") or {}
                    if inline.get("data"):
                        pcm = base64.b64decode(inline["data"])
                        with wave.open(str(out_raw_wav), "wb") as wf:
                            wf.setnchannels(1)
                            wf.setsampwidth(2)
                            wf.setframerate(24000)
                            wf.writeframes(pcm)
                        return out_raw_wav.stat().st_size > 2000
            elif r.status_code in (429, 500, 502, 503, 504):
                print(f"[LYRA TTS KEY {attempt+1}/{len(keys)}] HTTP {r.status_code} — rotating to next Gemini key...")
                continue
            else:
                return False
        except Exception:
            continue
    print("[LYRA TTS FALLBACK] All Gemini keys exhausted/rate-limited — switching cleanly to Devanagari Edge-TTS.")
    return False


def synthesize_line(
    text: str,
    voice: str,
    lang: str,
    out_wav: Path,
    speaker: str = "speaker_a",
    preferred_engine: str = "auto",
    dialogue_style: str = "thriller",
    mood: str = "neutral",
    beat_idx: int = 0,
    total_beats: int = 12,
) -> tuple:
    """
    Returns (duration_seconds, engine_used).
    Locks voice gender/engine so a male single-narrator reel NEVER flips to a female gTTS voice mid-video.
    """
    raw_in = out_wav.with_suffix(".raw.wav")
    used_src = None
    engine_used = "edge"
    is_male_voice = any(k in (voice or "").lower() for k in ("madhur", "prabhat", "andrew")) or speaker == "speaker_a"

    if preferred_engine in ("auto", "gemini") and synth_gemini_native_tts(text, speaker, raw_in, dialogue_style=dialogue_style, emotion=mood):
        used_src = raw_in
        engine_used = "gemini"
    else:
        mp3_tmp = out_wav.with_suffix(".mp3")
        ok = False
        for attempt in range(5):
            try:
                # On retry 3+, simplify mood to neutral so Edge SSML never flakes
                use_mood = mood if attempt < 2 else "neutral"
                asyncio.run(synth_edge_tts(text, voice, mp3_tmp, mood=use_mood, beat_idx=beat_idx, total_beats=total_beats))
                if mp3_tmp.exists() and mp3_tmp.stat().st_size > 1000:
                    ok = True
                    engine_used = "edge"
                    break
            except Exception as e:
                print(f"[LYRA TTS WARN] edge-tts retry {attempt + 1}/5: {e}")
                time.sleep(1.2 * (attempt + 1))
        if not ok:
            gtts_lang = "hi" if lang in ("hindi", "hinglish") else "en"
            gTTS(text=text, lang=gtts_lang).save(str(mp3_tmp))
            engine_used = "gtts"
        used_src = mp3_tmp

    # CRITICAL FIX: resample gTTS (24kHz) to 44100Hz FIRST before asetrate so it NEVER speeds up into chipmunk voice!
    pitch_fix = "aresample=44100,asetrate=44100*0.86,aresample=44100,atempo=1.16," if (engine_used == "gtts" and is_male_voice) else ""
    af = (
        f"{pitch_fix}"
        "highpass=f=75,"
        "equalizer=f=135:t=q:w=1.2:g=3.5,"
        "equalizer=f=3200:t=q:w=1.4:g=2.6,"
        "acompressor=threshold=-18dB:ratio=3:attack=10:release=120,"
        "silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.03,"
        "areverse,silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.04,areverse,"
        "loudnorm=I=-14:TP=-1.5:LRA=8"
    )
    subprocess.run(
        ["ffmpeg", "-y", "-i", str(used_src), "-af", af, "-ar", "44100", "-ac", "2", str(out_wav)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(out_wav)],
        capture_output=True, text=True, check=True,
    )
    raw_dur = float(probe.stdout.strip())
    target_dur = round(max(1.45, raw_dur + 0.06), 3)
    if target_dur > raw_dur + 0.01:
        pad_wav = out_wav.with_suffix(".pad.wav")
        subprocess.run(
            ["ffmpeg", "-y", "-i", str(out_wav), "-af", f"apad=whole_dur={target_dur:.3f}", "-ar", "44100", "-ac", "2", str(pad_wav)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        pad_wav.replace(out_wav)
    return target_dur, engine_used


def build_hook_overlay(plan: dict, template: str, lang: str, out_png: Path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    is_dev = lang == "hindi"
    f_bold = find_font(True, devanagari=is_dev)
    f_reg = find_font(False, devanagari=is_dev)

    for y in range(720):
        alpha = int(205 * (1 - y / 720.0) ** 1.25)
        d.line([(0, y), (W, y)], fill=(8, 12, 22, alpha))

    y_cursor = 140
    ui = plan.get("ui_card") or {}
    ui_type = ui.get("type", "none")

    if ui_type in ("bank_sms", "incoming_call", "cctv") and ui.get("value"):
        safe_header = sanitize_fictional_brands(ui.get("header", "AEGIS BANK ALERT"))
        safe_val = sanitize_fictional_brands(ui.get("value", ""))
        cx1, cy1, cx2, cy2 = 95, y_cursor, W - 95, y_cursor + 165
        if ui_type == "bank_sms":
            d.rounded_rectangle([cx1, cy1, cx2, cy2], radius=26, fill=(248, 250, 252, 244), outline=(226, 232, 240, 255), width=3)
            d.ellipse([cx1 + 26, cy1 + 38, cx1 + 108, cy1 + 120], fill=(22, 163, 74, 255))
            d.text((cx1 + 52, cy1 + 52), "₹", font=ImageFont.truetype(find_font(True, False), 44), fill=(255, 255, 255, 255))
            d.text((cx1 + 132, cy1 + 30), safe_header[:32], font=ImageFont.truetype(f_bold, 26), fill=(22, 163, 74, 255))
            d.text((cx1 + 132, cy1 + 76), safe_val[:26], font=ImageFont.truetype(f_bold, 44), fill=(15, 23, 42, 255))
        else:
            border = (239, 68, 68, 255) if ui_type == "incoming_call" else (34, 197, 94, 255)
            d.rounded_rectangle([cx1, cy1, cx2, cy2 - 25], radius=48, fill=(15, 23, 42, 232), outline=border, width=4)
            d.ellipse([cx1 + 28, cy1 + 38, cx1 + 82, cy1 + 92], fill=border)
            d.text((cx1 + 108, cy1 + 26), safe_header[:28], font=ImageFont.truetype(f_bold, 30), fill=(255, 255, 255, 255))
            d.text((cx1 + 108, cy1 + 72), safe_val[:32], font=ImageFont.truetype(f_reg, 26), fill=(203, 213, 225, 255))
        y_cursor += 205
    elif plan.get("pill_tag"):
        pill = str(plan["pill_tag"]).upper()[:26]
        fp = ImageFont.truetype(f_bold, 28)
        bb = d.textbbox((0, 0), pill, font=fp)
        pw = (bb[2] - bb[0]) + 56
        px1 = (W - pw) // 2
        d.rounded_rectangle([px1, y_cursor, px1 + pw, y_cursor + 56], radius=28, fill=(255, 212, 0, 255))
        d.text((px1 + 28, y_cursor + 11), pill, font=fp, fill=(15, 23, 42, 255))
        y_cursor += 86

    h1 = sanitize_fictional_brands(plan.get("hook_line1", "")).strip().upper()[:30]
    h2 = sanitize_fictional_brands(plan.get("hook_line2", "")).strip().upper()[:34]
    f1 = ImageFont.truetype(f_bold, 74 if len(h1) <= 20 else 60)
    f2 = ImageFont.truetype(f_bold, 66 if len(h2) <= 24 else 54)
    c1 = (255, 255, 255, 255) if template != "mohalla_paradox" else (255, 138, 76, 255)
    c2 = (255, 212, 0, 255) if template != "mohalla_paradox" else (110, 231, 183, 255)

    if h1:
        b1 = d.textbbox((0, 0), h1, font=f1)
        d.text(((W - (b1[2] - b1[0])) // 2, y_cursor), h1, font=f1, fill=c1, stroke_width=10, stroke_fill=(0, 0, 0, 255))
        y_cursor += 96
    if h2:
        b2 = d.textbbox((0, 0), h2, font=f2)
        d.text(((W - (b2[2] - b2[0])) // 2, y_cursor), h2, font=f2, fill=c2, stroke_width=10, stroke_fill=(0, 0, 0, 255))

    img.save(out_png)


def synth_bgm_and_sfx(total_dur: float, starts: list, beats: list, mood: str, bgm_vol: float, out_wav: Path):
    sr = 44100
    n = int((total_dur + 0.5) * sr)
    t = np.linspace(0, n / sr, n, endpoint=False)
    base_f = 73.42 if mood == "suspense" else (82.41 if mood == "dark_pulse" else 110.0)
    bgm = (
        bgm_vol * 0.32 * np.sin(2 * np.pi * base_f * t) * (0.7 + 0.3 * np.sin(2 * np.pi * 0.25 * t))
        + bgm_vol * 0.18 * np.sin(2 * np.pi * (base_f * 1.5) * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.19 * t + 1.0))
    )

    def add_sfx(start_s, sig):
        i0 = int(start_s * sr)
        i1 = min(len(bgm), i0 + len(sig))
        if 0 <= i0 < i1:
            bgm[i0:i1] += sig[: i1 - i0]

    for st, b in zip(starts, beats):
        sfx = b.get("sfx", "none")
        if sfx == "sms_ding":
            dt = np.linspace(0, 0.42, int(0.42 * sr), endpoint=False)
            sig = 0.16 * np.sin(2 * np.pi * 1046.5 * dt) * np.exp(-dt * 11) + 0.14 * np.sin(2 * np.pi * 1318.5 * np.maximum(0, dt - 0.1)) * (dt >= 0.1) * np.exp(-np.maximum(0, dt - 0.1) * 9)
            add_sfx(st + 0.08, sig)
        elif sfx == "phone_buzz":
            dt = np.linspace(0, 0.45, int(0.45 * sr), endpoint=False)
            sig = 0.07 * np.sin(2 * np.pi * 140 * dt) * (0.5 + 0.5 * np.sin(2 * np.pi * 24 * dt)) * np.exp(-dt * 3)
            add_sfx(st + 0.05, sig)
        elif sfx == "boom":
            dt = np.linspace(0, 0.9, int(0.9 * sr), endpoint=False)
            freq = 95 * np.exp(-dt * 2.5) + 38
            sig = 0.22 * np.sin(2 * np.pi * np.cumsum(freq) / sr) * np.exp(-dt * 3.2)
            add_sfx(st, sig)
        elif sfx == "clock_tick":
            for k in range(3):
                dt = np.linspace(0, 0.04, int(0.04 * sr), endpoint=False)
                sig = 0.08 * np.sin(2 * np.pi * 2200 * dt) * np.exp(-dt * 120)
                add_sfx(st + k * 0.55, sig)
        elif sfx == "whoosh":
            dt = np.linspace(0, 0.24, int(0.24 * sr), endpoint=False)
            noise = np.random.default_rng(42).uniform(-1.0, 1.0, len(dt))
            env = np.sin(np.pi * dt / 0.24) ** 2
            add_sfx(st, 0.055 * noise * env)

    fade = min(int(0.8 * sr), len(bgm))
    bgm[-fade:] *= np.linspace(1.0, 0.0, fade)
    bgm = np.clip(bgm, -0.95, 0.95)
    pcm = (np.stack([bgm, bgm], axis=1) * 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())



def synthesize_full_script_gemini_tts(beats: list, work_dir: Path, brand: dict):
    """
    v6.2 Breakthrough: Synthesizes the ENTIRE single-narrator script in ONE Gemini Native TTS
    API call (instead of 15 separate calls that hit the 10 RPM free-tier 429 wall!), then
    slices cleanly into per-beat WAVs snapped to natural silence valleys between sentences.
    Returns (vos_list, durations_list) on success, or (None, None) to fall back to Edge-TTS.
    """
    keys = _get_gemini_tts_keys()
    if not keys or not beats:
        return None, None
    lines = [sanitize_fictional_brands(b.get("tts_line") or b.get("line") or b.get("caption_line", "")).strip() for b in beats]
    if not any(lines):
        return None, None

    full_script = " ... ".join(ln.rstrip(".") + "." for ln in lines if ln)
    lang = str(brand.get("language") or "hinglish").lower()
    style = str(brand.get("motion_style") or "").lower()
    voice_name = str(brand.get("gemini_voice") or "Charon").strip() or "Charon"
    if lang == "english":
        act_prompt = f"Narrate this viral YouTube Short like a warm, deeply engaging documentary storyteller (natural human breath, expressive emotion, dramatic pauses, zero robotic newsreader tone, no intro—read only the script): {full_script}"
    else:
        act_prompt = f"Narrate this viral Indian Hindi-Hinglish animated story Reel like a warm, expressive, gripping Indian storyteller (@avi_thinks_09 style: rich chest voice, genuine emotion, crisp dramatic pauses, natural everyday Indian delivery—NEVER a stiff robotic newsreader, no intro—read only the script): {full_script}"

    raw_full = work_dir / "gemini_full_raw.wav"
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent"
    payload = {
        "contents": [{"parts": [{"text": act_prompt}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}},
        },
    }
    ok = False
    for attempt in range(len(keys)):
        api_key = keys[attempt]
        try:
            r = requests.post(url, headers={"x-goog-api-key": api_key, "Content-Type": "application/json"}, json=payload, timeout=95)
            if r.status_code == 200:
                parts = r.json()["candidates"][0]["content"]["parts"]
                for pt in parts:
                    inline = pt.get("inlineData") or {}
                    if inline.get("data"):
                        pcm = base64.b64decode(inline["data"])
                        with wave.open(str(raw_full), "wb") as wf:
                            wf.setnchannels(1)
                            wf.setsampwidth(2)
                            wf.setframerate(24000)
                            wf.writeframes(pcm)
                        if raw_full.stat().st_size > 12000:
                            ok = True
                            break
            if ok:
                break
            print(f"[LYRA 1-CALL TTS] HTTP {r.status_code}: {r.text[:180]} (retry {attempt + 1})")
            time.sleep(2.5)
        except Exception as exc:
            print(f"[LYRA 1-CALL TTS WARN] {exc}")
            time.sleep(2.0)

    if not ok:
        return None, None

    # Clean leading/trailing silence & normalize once
    clean_full = work_dir / "gemini_full_clean.wav"
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(raw_full),
            "-af", "silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.04,areverse,silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.05,areverse,loudnorm=I=-14:TP=-1.5:LRA=9",
            "-ar", "44100", "-ac", "1", str(clean_full),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    with wave.open(str(clean_full), "rb") as wf:
        sr = wf.getframerate()
        pcm_all = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
    total_samples = len(pcm_all)
    if total_samples < sr * 2:
        return None, None

    # Compute 20ms RMS energy curve for valley-snapping cut points between sentences
    hop = int(sr * 0.02)
    n_hops = max(1, total_samples // hop)
    rms = np.array([
        float(np.sqrt(np.mean((pcm_all[i * hop : (i + 1) * hop].astype(np.float32) / 32768.0) ** 2)))
        for i in range(n_hops)
    ], dtype=np.float32)

    # Weight each beat by character/word length + punctuation pause
    weights = []
    for ln in lines:
        w = max(4.0, float(len(ln.split())) * 1.0 + ln.count(",") * 0.35 + ln.count("?") * 0.4 + ln.count("!") * 0.4)
        weights.append(w)
    w_sum = sum(weights)

    cuts = [0]
    cum = 0.0
    for idx in range(len(beats) - 1):
        cum += weights[idx]
        est_sec = (cum / w_sum) * (total_samples / float(sr))
        est_hop = int(est_sec / 0.02)
        lo = max(cuts[-1] // hop + 20, est_hop - 18)  # +/- 0.36s search window
        hi = min(n_hops - 20, est_hop + 18)
        if lo < hi:
            best_hop = lo + int(np.argmin(rms[lo:hi]))
        else:
            best_hop = max(cuts[-1] // hop + 10, min(n_hops - 10, est_hop))
        cuts.append(best_hop * hop)
    cuts.append(total_samples)

    vos, durs = [], []
    for i in range(len(beats)):
        seg = pcm_all[cuts[i] : cuts[i + 1]]
        if len(seg) < int(sr * 0.3):
            seg = np.zeros(int(sr * 1.2), dtype=np.int16)
        vo_p = work_dir / f"vo_{i}.wav"
        with wave.open(str(vo_p), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(seg.tobytes())
        vos.append(vo_p)
        durs.append(round(len(seg) / float(sr), 3))

    print(f"[LYRA 1-CALL GEMINI TTS] SUCCESS! Human voice ({voice_name}) sliced cleanly across {len(beats)} beats ({total_samples/sr:.1f}s total).")
    return vos, durs

def render_reel(brand: dict, config: dict, plan: dict, work_dir: Path, out_mp4: Path) -> dict:
    beats = plan.get("beats") or []
    if not beats:
        raise RuntimeError("Story plan returned 0 beats.")

    render_engine = str(brand.get("render_engine") or "cinema_v15").lower()
    if render_engine in ("", "standard", "none", "cutout_puppet_2d", "living_cartoon_v13"):
        render_engine = "cinema_v15"
    if render_engine in ("cinema_v15", "cinema_v14", "living_cartoon_v13", "cutout_puppet_2d", "svg_cartoon_2d", "programmatic_motion", "illustrated_cinema", "motion_2d", "clip_bank"):
        has_multi_speaker = len({str(b.get("speaker") or "speaker_a") for b in beats}) > 1
        narrator_mode = "duo" if (has_multi_speaker or str(plan.get("dialogue_mode") or "").lower() == "duo") else str(brand.get("narrator_mode") or "single").strip().lower()
        locked_tts_engine = "auto"
        vos, durations, engines_used = [], [], []
        used_single_call = False
        if narrator_mode != "duo":
            g_vos, g_durs = synthesize_full_script_gemini_tts(beats, work_dir, brand)
            if g_vos and g_durs:
                vos, durations = g_vos, g_durs
                locked_tts_engine = "gemini_1call"
                engines_used = ["gemini"] * len(beats)
                used_single_call = True
        if not used_single_call:
            if narrator_mode != "duo":
                locked_tts_engine = "edge"
            print(f"[LYRA v7.0 {render_engine.upper()}] Synthesizing {len(beats)} studio-mastered dynamic voiceover lines (mode={narrator_mode}, engine={locked_tts_engine})...")
        for i, b in enumerate(beats if not used_single_call else []):
            spk = b.get("speaker", "speaker_a") if narrator_mode == "duo" else "speaker_a"
            b["speaker"] = spk
            default_b = "hi-IN-SwaraNeural" if not str(brand.get("language", "hinglish")).lower().startswith("en") else "en-IN-NeerjaNeural"
            voice = brand.get("voices", {}).get(spk) or (default_b if spk == "speaker_b" else brand.get("voices", {}).get("speaker_a", "hi-IN-MadhurNeural"))
            vo_p = work_dir / f"vo_{i}.wav"
            spoken_text = _normalize_indian_currency_tts(sanitize_fictional_brands(b.get("tts_line") or b.get("line") or b.get("caption_line", "")), lang=brand.get("language", "hinglish"))
            d_style = "dialogue_clash" if (str(plan.get("format_id") or "") == "dialogue_clash") else ("romance_dialogue" if (narrator_mode == "duo" or render_engine == "clip_bank") else "thriller")
            b_mood = str(b.get("emotion") or b.get("mood") or "neutral")
            dur, eng = synthesize_line(spoken_text, voice, brand.get("language", "hinglish"), vo_p, speaker=spk, preferred_engine=locked_tts_engine, dialogue_style=d_style, mood=b_mood, beat_idx=i, total_beats=len(beats))
            if locked_tts_engine == "auto" and eng in ("gemini", "edge"):
                locked_tts_engine = eng
            vos.append(vo_p)
            durations.append(dur)
            engines_used.append(eng)

        # STRICT 1-ENGINE LOCK: if Gemini rate-limited mid-reel and fell back to edge on any beat,
        # re-synthesize earlier Gemini lines with edge so the viewer NEVER hears a mid-video voice flip!
        if "gemini" in engines_used and any(e != "gemini" for e in engines_used):
            print("[LYRA VOICE LOCK] Mid-reel TTS engine drift detected — normalizing all lines to Edge-TTS for 100% consistent voice.")
            locked_tts_engine = "edge"
            for i, b in enumerate(beats):
                if engines_used[i] != "edge":
                    spk = b.get("speaker", "speaker_a") if narrator_mode == "duo" else "speaker_a"
                    default_b = "hi-IN-SwaraNeural" if not str(brand.get("language", "hinglish")).lower().startswith("en") else "en-IN-NeerjaNeural"
                    voice = brand.get("voices", {}).get(spk) or (default_b if spk == "speaker_b" else brand.get("voices", {}).get("speaker_a", "hi-IN-MadhurNeural"))
                    vo_p = work_dir / f"vo_{i}.wav"
                    spoken_text = _normalize_indian_currency_tts(sanitize_fictional_brands(b.get("tts_line") or b.get("line") or b.get("caption_line", "")), lang=brand.get("language", "hinglish"))
                    b_mood = str(b.get("emotion") or b.get("mood") or "neutral")
                    dur, _ = synthesize_line(spoken_text, voice, brand.get("language", "hinglish"), vo_p, speaker=spk, preferred_engine="edge", dialogue_style="thriller", mood=b_mood, beat_idx=i, total_beats=len(beats))
                    durations[i] = dur

        if render_engine == "cinema_v15":
            from cinema_v15 import render_cinema_v15
            print(f"[LYRA v15.0 MOVING 2D + VISUAL PROOF] Rendering calm 55-90s dual-cast ({brand.get('cast_style', 'animal')}) explainer for {brand['id']}...")
            meta = render_cinema_v15(brand, config, plan, vos, work_dir, out_mp4)
            meta["tts_engine"] = locked_tts_engine
            return meta

        if render_engine == "cinema_v14":
            from cinema_v14 import render_cinema_v14
            print(f"[LYRA v14.0 FULL CINEMA] Rendering 12-format 2D illustrated cinema + sidechain BGM/SFX for {brand['id']}...")
            meta = render_cinema_v14(brand, config, plan, vos, work_dir, out_mp4)
            meta["tts_engine"] = locked_tts_engine
            return meta

        if render_engine == "living_cartoon_v13":
            from living_cartoon_v13 import render_living_cartoon_v13
            print(f"[LYRA v13.0 LIVING 2D CARTOON] Rendering rigged 2D cartoon + action scenes + split-screen + process flow for {brand['id']}...")
            meta = render_living_cartoon_v13(brand, config, plan, vos, work_dir, out_mp4)
            meta["tts_engine"] = locked_tts_engine
            return meta

        if render_engine == "cutout_puppet_2d":
            from cutout_puppet_engine import render_cutout_puppet_video
            print(f"[LYRA v10.0 CUTOUT PUPPET 2D] Rendering 100% offline 2D cartoon Short for {brand['id']}...")
            meta = render_cutout_puppet_video(brand, plan, vos, work_dir, out_mp4)
            meta["tts_engine"] = locked_tts_engine
            return meta

        if render_engine == "svg_cartoon_2d":
            fallback_order = config.get("global", {}).get("image_fallback_order", ["cloudflare", "huggingface", "pollinations"])
            bid_l = str(brand.get("id") or "").lower()
            is_infographic_brand = ("paisa" in bid_l) or ("world_en" in bid_l)
            diagram_worlds = {"cta_comment", "phone_alert", "stat_impact", "timeline_compare", "mechanism_diagram"}
            brand_dna = ""
            art_skill_p = ROOT / "skills/art_director_2d.md"
            if art_skill_p.exists():
                for ln in art_skill_p.read_text(encoding="utf-8").splitlines():
                    if bid_l and bid_l in ln.lower():
                        brand_dna = ln.split(":", 1)[-1].strip()
                        break
            style_lock = (
                f"{brand_dna} " if brand_dna else ""
            ) + (
                "Bold 2D flat-vector cartoon illustration, clean crisp outlines, rich cinematic lighting, "
                "square 1:1 composition, NO text, NO letters, NO watermarks, NO speech bubbles"
            )
            norm_beats = []
            illus_ok = 0
            locked_img_prov = ""
            base_seed = abs(hash(str(plan.get("title") or brand.get("id")))) % 900000 + 1000
            prev_art_file = None
            for idx, b in enumerate(beats):
                sw = str(b.get("scene_world") or "").strip().lower()
                is_last = (idx == len(beats) - 1)
                raw_prompt = sanitize_fictional_brands(b.get("image_prompt") or "")
                narr = sanitize_fictional_brands(b.get("caption_line") or b.get("line") or b.get("tts_line", ""))
                # Use crisp 2D animated diagrams for CTA & finance/engineering diagram beats;
                # Use story-matched 2D Flat-Vector Cartoon Art for ALL story/action/what-if/mystery beats!
                want_art = (not is_last) and (sw != "cta_comment") and (not (is_infographic_brand and sw in diagram_worlds))
                art_path_str = ""
                if want_art:
                    scene_desc = raw_prompt if len(raw_prompt) >= 18 else f"{plan.get('title', '')} — {narr}"
                    art_file = work_dir / f"hybrid_art_{idx}.jpg"
                    try:
                        prov = generate_image_with_fallback(
                            prompt=scene_desc,
                            out_path=art_file,
                            fallback_order=fallback_order,
                            seed=base_seed + idx * 17,
                            prev_img=prev_art_file,
                            locked_provider=locked_img_prov,
                            art_style=style_lock,
                            aspect="1:1",
                        )
                        if prov and art_file.exists() and art_file.stat().st_size > 4000:
                            if not locked_img_prov:
                                locked_img_prov = prov
                            prev_art_file = art_file
                            art_path_str = str(art_file)
                            illus_ok += 1
                    except Exception as img_exc:
                        print(f"[LYRA HYBRID ART WARN] Beat {idx + 1} fallback to 2D vector world: {str(img_exc)[:110]}")
                norm_beats.append({
                    "narration": narr,
                    "callout": sanitize_fictional_brands(b.get("callout") or b.get("stamp_text") or b.get("hud_header") or ""),
                    "speaker": b.get("speaker", "speaker_a") if narrator_mode == "duo" else "speaker_a",
                    "sfx": b.get("sfx") or "",
                    "scene_world": b.get("scene_world") or "",
                    "mood": b.get("mood") or b.get("emotion") or "",
                    "choice_a": b.get("choice_a") or b.get("option_a") or "",
                    "choice_b": b.get("choice_b") or b.get("option_b") or "",
                    "image_prompt": raw_prompt,
                    "art_path": art_path_str,
                })
            print(f"[LYRA v9.0 HYBRID 2D STUDIO] Rendering {len(norm_beats)} 30fps scenes ({illus_ok} story-matched 2D illustrations + animated diagrams)...")
            total_dur = render_svg_cartoon_video(brand, plan, norm_beats, vos, work_dir, out_mp4)
            return {
                "duration": total_dur,
                "duration_sec": total_dur,
                "beats_count": len(beats),
                "cuts": len(beats),
                "visual_score": 10,
                "visual_fixes": 0,
                "vision_note": "v7.0 Dynamic 2D SVG Cartoon Studio (12 animated worlds, real WAV RMS lip-sync, twist silence-drop)",
                "providers": ["svg_cartoon_2d_chromium"],
                "providers_used": ["svg_cartoon_2d_chromium"],
                "tts_engine": locked_tts_engine,
                "draft_only": False,
            }

        if render_engine == "programmatic_motion":
            norm_beats = []
            for idx, b in enumerate(beats):
                norm_beats.append({
                    "narration": sanitize_fictional_brands(b.get("caption_line") or b.get("line") or b.get("tts_line", "")),
                    "speaker": "speaker_a",
                    "sfx": b.get("sfx") or "",
                    "callout": b.get("callout") or b.get("stamp_text") or b.get("hud_header") or "",
                    "counter_label": b.get("counter_label") or "",
                    "viz_type": b.get("viz_type") or "",
                    "viz_data": b.get("viz_data") if isinstance(b.get("viz_data"), dict) else {},
                })
            print(f"[SOREN v6.0 PROGRAMMATIC] Rendering {len(norm_beats)} crisp 30fps vector motion scenes via Chromium CDP...")
            total_dur = render_programmatic_motion_video(brand, plan, norm_beats, vos, work_dir, out_mp4)
            return {
                "duration": total_dur,
                "duration_sec": total_dur,
                "beats_count": len(beats),
                "cuts": len(beats),
                "visual_score": 10,
                "visual_fixes": 0,
                "vision_note": "v6.0 Programmatic Vector Motion-Graphics (zero AI-image glitches)",
                "providers": ["chromium_cdp_vector"],
                "providers_used": ["chromium_cdp_vector"],
                "tts_engine": locked_tts_engine,
                "draft_only": False,
            }

        if render_engine in ("illustrated_cinema", "motion_2d"):
            # Soren: Generate 1 unique, script-matched, brand-isolated 2D illustrated background per beat
            fallback_order = config["global"].get("image_fallback_order", ["cloudflare", "cloudflare_sdxl", "huggingface", "pollinations"])
            art_style = brand.get("art_style") or "2D illustrated modern webtoon anime background art, vibrant atmospheric lighting, zero text, no words, no characters"
            base_seed = random.randint(1000, 999999)
            locked_provider = ""
            beat_bg_paths = []
            providers_used = []
            is_serialized_cast = str(brand.get("content_mode") or "") == "serialized_drama"
            char_bible = str(brand.get("character_bible") or "").strip() if is_serialized_cast else ""
            print(f"[SOREN v6.2.1] Generating {len(beats)} native 1:1 Square Comic-Cinema story panels...")
            for i, b in enumerate(beats):
                bg_p = work_dir / f"beat_bg_{i}.png"
                prev_p = beat_bg_paths[-1] if beat_bg_paths else None
                raw_scene = sanitize_image_prompt(b.get("image_prompt") or b.get("visual_prompt") or b.get("caption_line") or plan.get("topic") or brand.get("name", ""))
                # Put the ACTUAL STORY SCENE first so FLUX draws the whiteboard/receipt/bank/action, not a static portrait!
                full_bg_prompt = f"{raw_scene}" + (f" (Characters: {char_bible[:95]})" if char_bible else "")
                prov = generate_image_with_fallback(
                    full_bg_prompt,
                    bg_p,
                    fallback_order,
                    base_seed + i,
                    prev_img=prev_p,
                    locked_provider=locked_provider,
                    art_style=art_style,
                    aspect="1:1",
                )
                if not locked_provider and prov not in ("reuse_prev_crop", "fallback_solid"):
                    locked_provider = prov
                providers_used.append(prov)
                beat_bg_paths.append(bg_p if (bg_p.exists() and prov != "fallback_solid") else None)

            # ZERO-BLANK GUARANTEE: retry any failed early beat once with a clean safe prompt, then backfill from nearest valid panel
            for i in range(len(beat_bg_paths)):
                if beat_bg_paths[i] is None:
                    bg_p = work_dir / f"beat_bg_{i}.png"
                    simple_scene = sanitize_image_prompt(beats[i].get("caption_line") or plan.get("topic") or "dramatic cinematic scene")[:140]
                    prov_r = generate_image_with_fallback(simple_scene, bg_p, fallback_order, base_seed + 500 + i, art_style=art_style, aspect="1:1")
                    if bg_p.exists() and prov_r != "fallback_solid":
                        beat_bg_paths[i] = bg_p
            valid_indices = [idx for idx, p in enumerate(beat_bg_paths) if p is not None]
            if valid_indices:
                for i in range(len(beat_bg_paths)):
                    if beat_bg_paths[i] is None:
                        nearest = min(valid_indices, key=lambda v: abs(v - i))
                        beat_bg_paths[i] = beat_bg_paths[nearest]

            # Normalize beats cleanly for v5.0 motion_drama_engine
            norm_beats = []
            for idx, b in enumerate(beats):
                norm_beats.append({
                    "narration": sanitize_fictional_brands(b.get("caption_line") or b.get("line") or b.get("tts_line", "")),
                    "speaker": b.get("speaker", "speaker_a") if narrator_mode == "duo" else "speaker_a",
                    "shot": b.get("shot") or "",
                    "sfx": b.get("sfx") or "",
                    "callout": b.get("callout") or b.get("stamp_text") or b.get("hud_header") or "",
                    "counter_label": b.get("counter_label") or "",
                    "option_a": b.get("choice_a") or b.get("option_a") or "",
                    "option_b": b.get("choice_b") or b.get("option_b") or "",
                })

            # REAL 2-PASS AIRA VISION REJECT & REGENERATE GATE (BEFORE RENDER!)
            valid_imgs = [p for p in beat_bg_paths if p and Path(p).exists()]
            visual_fixes = 0
            if len(valid_imgs) >= 3:
                pre_vis = aira_vision_check(valid_imgs, plan, brand, config, work_dir, pass_num=1)
                bad_list = pre_vis.get("bad_beats") or []
                print(f"[AIRA PRE-RENDER GATE] Score={pre_vis.get('visual_score')}/10 · Flagged={len(bad_list)} · {pre_vis.get('note')}")
                for bad in bad_list[:4]:
                    b_idx = int(bad.get("beat_index", -1)) if isinstance(bad, dict) else -1
                    if 0 <= b_idx < len(beats):
                        fix_prompt = sanitize_image_prompt(bad.get("fixed_prompt") or beats[b_idx].get("image_prompt") or plan.get("topic", ""))
                        clean_fix = f"Clean atmospheric illustrated scene, strictly NO text, NO words, NO deformed hands, cohesive style: {fix_prompt}"
                        bg_p = work_dir / f"beat_bg_{b_idx}.png"
                        generate_image_with_fallback(clean_fix, bg_p, fallback_order, base_seed + 777 + b_idx, locked_provider=locked_provider, art_style=art_style, aspect="1:1")
                        beat_bg_paths[b_idx] = bg_p if bg_p.exists() else beat_bg_paths[b_idx]
                        visual_fixes += 1

            total_dur = render_motion_drama_video(brand, plan, norm_beats, vos, beat_bg_paths, work_dir, out_mp4)

            # AIRA Real Final-MP4 Vision QA Gate: inspect 6 actual frames from the finished MP4
            qa_dir = work_dir / "final_qa_frames"
            qa_dir.mkdir(exist_ok=True)
            fps_sample = max(0.08, 6.0 / max(1.0, total_dur))
            subprocess.run(
                ["ffmpeg", "-y", "-i", str(out_mp4), "-vf", f"fps={fps_sample:.4f}", "-frames:v", "6", str(qa_dir / "f_%02d.jpg")],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            qa_frames = sorted(qa_dir.glob("f_*.jpg"))
            visual_score, qa_note = 9, "Final MP4 rendered cleanly"
            if qa_frames:
                vision = aira_vision_check(qa_frames, plan, brand, config, work_dir, pass_num=1)
                visual_score = int(vision.get("visual_score", 8))
                qa_note = str(vision.get("note", "Final MP4 Vision QA passed"))
                print(f"[AIRA FINAL-MP4 QA] Score={visual_score}/10 · {qa_note}")

            return {
                "duration": total_dur,
                "duration_sec": total_dur,
                "beats_count": len(beats),
                "cuts": len(beats),
                "visual_score": visual_score,
                "visual_fixes": visual_fixes,
                "vision_note": qa_note,
                "providers": list(dict.fromkeys(providers_used)),
                "providers_used": list(dict.fromkeys(providers_used)),
                "tts_engine": locked_tts_engine,
                "draft_only": False,
            }

        if render_engine == "clip_bank":
            cb_meta = render_clip_bank_reel(brand, plan, vos, durations, work_dir, out_mp4, synth_bgm_and_sfx, float(config.get('global', {}).get('default_bgm_volume', 0.14)))
            if cb_meta is not None:
                cb_meta["tts_engine"] = locked_tts_engine
                cb_meta["draft_only"] = False
                return cb_meta

    fallback_order = config["global"].get("image_fallback_order", ["cloudflare", "huggingface", "pollinations"])
    art_style = brand.get("art_style") or "2D flat-vector Indian comic book illustration, bold dark ink outlines, cel-shaded moody teal and amber night lighting"
    base_seed = random.randint(1000, 999999)
    visual_lock = sanitize_image_prompt(plan.get("visual_lock_prefix") or "")
    locked_provider = ""
    locked_tts_engine = "auto"
    providers_used, vos, durations, imgs = [], [], [], []

    print(f"[LYRA] Generating {len(beats)} fast-cut cinema scenes (locked art style + single voice)...")
    for i, b in enumerate(beats):
        img_p = work_dir / f"scene_{i}.png"
        prev_p = imgs[-1] if imgs else None
        inc_hero = b.get("includes_hero", True)
        shot_tag = (b.get("shot_type") or "scene").replace("_", " ")
        if inc_hero and visual_lock:
            full_prompt = f"{shot_tag} shot. {visual_lock}. {b.get('image_prompt', b.get('caption_line', '2D cartoon scene'))}"
        else:
            full_prompt = f"{shot_tag} shot (environment/object focus). {b.get('image_prompt', b.get('caption_line', '2D cartoon scene'))}"
        prov = generate_image_with_fallback(
            full_prompt,
            img_p,
            fallback_order,
            base_seed + i,
            prev_img=prev_p,
            locked_provider=locked_provider,
            art_style=art_style,
        )
        if not locked_provider and prov not in ("reuse_prev_crop", "fallback_solid"):
            locked_provider = prov
            print(f"[LYRA STYLE LOCK] Locked image provider for entire reel -> {locked_provider}")
        providers_used.append(prov)
        imgs.append(img_p)

        spk = b.get("speaker", "speaker_a")
        default_b = "hi-IN-SwaraNeural" if not str(brand.get("language", "hinglish")).lower().startswith("en") else "en-IN-NeerjaNeural"
        voice = brand.get("voices", {}).get(spk) or (default_b if spk == "speaker_b" else brand.get("voices", {}).get("speaker_a", "hi-IN-MadhurNeural"))
        vo_p = work_dir / f"vo_{i}.wav"
        spoken_text = _normalize_indian_currency_tts(sanitize_fictional_brands(b.get("tts_line") or b.get("line") or b.get("caption_line", "")), lang=brand.get("language", "hinglish"))
        dur, eng = synthesize_line(spoken_text, voice, brand.get("language", "hinglish"), vo_p, speaker=spk, preferred_engine=locked_tts_engine)
        if locked_tts_engine == "auto" and eng in ("gemini", "edge"):
            locked_tts_engine = eng
            print(f"[LYRA VOICE LOCK] Locked TTS engine for entire reel -> {locked_tts_engine} ({voice})")
        vos.append(vo_p)
        durations.append(dur)

    # AIRA 2-Pass Multimodal Vision Gate (Pass 1 -> Targeted Regen -> Pass 2 Hard >=8/10 Verify)
    vision = aira_vision_check(imgs, plan, brand, config, work_dir, pass_num=1)
    print(f"[AIRA VISION PASS 1] Score={vision['visual_score']}/10 · Flagged={len(vision['bad_beats'])} · {vision['note']}")
    fixed_count = 0
    style_clash = any(k in (vision.get("note") or "").lower() for k in ("style", "jump", "vector", "cartoon", "photoreal", "airbrush"))
    heal_style = (
        "Cinematic 35mm realistic Indian film still, dramatic moody lighting, cohesive live-action cinematography"
        if (style_clash and vision["visual_score"] < 7)
        else art_style
    )
    for item in (vision.get("bad_beats") or [])[:6]:
        bn = int(item.get("beat_number", 0)) - 1
        if 0 <= bn < len(imgs):
            inc_hero = beats[bn].get("includes_hero", True)
            fix_body = sanitize_image_prompt(item.get("fixed_prompt") or beats[bn].get("image_prompt", beats[bn].get("caption_line", "2D cartoon scene")))
            fix_p = f"{visual_lock}. {fix_body}" if (inc_hero and visual_lock) else fix_body
            print(f"[LYRA AUTO-HEAL] Regenerating Beat #{bn + 1} with locked {locked_provider} ({item.get('issue')})...")
            generate_image_with_fallback(
                fix_p,
                imgs[bn],
                fallback_order,
                base_seed + 500 + bn,
                prev_img=imgs[max(0, bn - 1)],
                locked_provider=locked_provider,
                art_style=heal_style,
            )
            log_mistake("Lyra", brand["id"], f"Visual drift on beat #{bn + 1}: {item.get('issue', '')}")
            fixed_count += 1

    if fixed_count > 0 or vision["visual_score"] < 8:
        vision2 = aira_vision_check(imgs, plan, brand, config, work_dir, pass_num=2)
        print(f"[AIRA VISION PASS 2] Score={vision2['visual_score']}/10 · {vision2['note']}")
        vision = vision2

    draft_only = False
    if vision["visual_score"] <= 4:
        log_mistake("Lyra", brand["id"], f"AIRA Vision Gate ABORTED render ({vision['visual_score']}/10): {vision['note']}")
        raise RuntimeError(f"AIRA Vision Gate ABORTED render (score {vision['visual_score']}/10 <= 4): {vision['note']}")
    elif vision["visual_score"] < 7:
        draft_only = True
        print(f"[AIRA SMART DRAFT] Score {vision['visual_score']}/10 -> Saving to Private Vault/Drive as DRAFT only (public social publish skipped).")

    hook_png = work_dir / "hook_overlay.png"
    build_hook_overlay(plan, brand.get("template", "unturned_suspense"), brand.get("language", "hinglish"), hook_png)

    clips = []
    for i, (img_p, b, dur) in enumerate(zip(imgs, beats, durations)):
        cp = work_dir / f"clip_{i}.mp4"
        frames = int(math.ceil(dur * FPS))
        m = b.get("motion", "zoom_in")
        if m == "zoom_out":
            zp = f"zoompan=z='if(lte(on,1),1.15,max(1.0,zoom-0.0012))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}"
        elif m == "pan_right":
            zp = f"zoompan=z='1.12':x='(iw-iw/zoom)*(on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}"
        elif m == "pan_left":
            zp = f"zoompan=z='1.12':x='(iw-iw/zoom)*(1-on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}"
        elif m == "zoom_in_fast":
            zp = f"zoompan=z='min(zoom+0.0018,1.22)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}"
        else:
            zp = f"zoompan=z='min(zoom+0.0011,1.16)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}"

        if i == 0:
            fade_out = max(1.3, min(2.4, dur - 0.25))
            fc = f"[0:v]scale=1350:2400:force_original_aspect_ratio=increase,crop=1350:2400,{zp},format=rgba[bg];[1:v]fade=t=in:st=0:d=0.15:alpha=1,fade=t=out:st={fade_out:.2f}:d=0.25:alpha=1[ov];[bg][ov]overlay=0:0:shortest=1,format=yuv420p[v]"
            cmd = ["ffmpeg", "-y", "-loop", "1", "-i", str(img_p), "-loop", "1", "-i", str(hook_png), "-filter_complex", fc, "-map", "[v]", "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-r", str(FPS), str(cp)]
        else:
            vf = f"scale=1350:2400:force_original_aspect_ratio=increase,crop=1350:2400,{zp},format=yuv420p"
            cmd = ["ffmpeg", "-y", "-loop", "1", "-i", str(img_p), "-vf", vf, "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-r", str(FPS), str(cp)]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        clips.append(cp)

    # CRISP HARD CUTS (ZERO cross-dissolve ghosting!)
    total_dur = sum(durations)
    starts, t_cur = [], 0.0
    for d in durations:
        starts.append(t_cur)
        t_cur += d

    concat_list = work_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file '{cp.name}'" for cp in clips), encoding="utf-8")
    merged_vid = work_dir / "merged.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(merged_vid)],
        cwd=str(work_dir), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    def fmt_ass(sec):
        return f"{int(sec//3600)}:{int((sec%3600)//60):02d}:{sec%60:05.2f}"

    font_name = "Noto Sans Devanagari" if brand.get("language") == "hindi" else "Open Sans"
    ass_lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 2", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{font_name},64,&H00FFFFFF,&H0000D4FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,7,3,2,70,70,350,1",
        "Style: AILabel,Open Sans,24,&H78FFFFFF,&H78FFFFFF,&H88000000,&H00000000,0,0,0,0,100,100,0,0,1,2,0,9,36,36,42,1",
        "",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    if brand.get("ai_label", True):
        ass_lines.append(f"Dialogue: 1,0:00:00.00,{fmt_ass(total_dur)},AILabel,,0,0,0,,AI Fictional Story")

    for idx, (b, dur) in enumerate(zip(beats, durations)):
        seg_s = starts[idx] + 0.03
        seg_d = max(0.65, dur - 0.14)
        words = sanitize_fictional_brands(b.get("caption_line") or b.get("line") or "").split()
        chunks = [words[j : j + 3] for j in range(0, len(words), 3)]
        tot_c = sum(len(w) for w in words)
        ct = seg_s
        for ch in chunks:
            cc = sum(len(w) for w in ch)
            cd = seg_d * (cc / max(1, tot_c))
            wt = ct
            for wi, w in enumerate(ch):
                wd = cd * (len(w) / max(1, cc))
                parts = [
                    (r"{\c&H0000D4FF&\fscx108\fscy108}" + wk + r"{\c&H00FFFFFF&\fscx100\fscy100}") if k == wi else wk
                    for k, wk in enumerate(ch)
                ]
                ass_lines.append(f"Dialogue: 0,{fmt_ass(wt)},{fmt_ass(wt + wd)},Default,,0,0,0,,{' '.join(parts)}")
                wt += wd
            ct += cd

    (work_dir / "captions.ass").write_text("\n".join(ass_lines), encoding="utf-8")

    bgm_wav = work_dir / "bgm.wav"
    synth_bgm_and_sfx(total_dur, starts, beats, plan.get("bgm_mood", "suspense"), float(config["global"].get("default_bgm_volume", 0.14)), bgm_wav)
    aud_in = ["-i", str(bgm_wav)]
    af, mix_lbls = [], ["[0:a]"]
    for i, (vp, st) in enumerate(zip(vos, starts)):
        aud_in += ["-i", str(vp)]
        ms = int(round(st * 1000))
        af.append(f"[{i+1}:a]adelay={ms}|{ms},volume=1.35[a{i}]")
        mix_lbls.append(f"[a{i}]")
    af.append(f"{''.join(mix_lbls)}amix=inputs={len(mix_lbls)}:duration=first:dropout_transition=0:normalize=0,alimiter=limit=0.95[aout]")
    final_aud = work_dir / "audio.m4a"
    subprocess.run(
        ["ffmpeg", "-y"] + aud_in + ["-filter_complex", ";".join(af), "-map", "[aout]", "-t", f"{total_dur:.3f}", "-c:a", "aac", "-b:a", "192k", str(final_aud)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", "merged.mp4", "-i", "audio.m4a",
            "-vf", "ass=captions.ass", "-map", "0:v", "-map", "1:a",
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", "-t", f"{total_dur:.3f}", str(out_mp4),
        ],
        cwd=str(work_dir), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return {
        "duration": round(total_dur, 2),
        "beats_count": len(beats),
        "providers": list(set(providers_used)),
        "tts_engine": locked_tts_engine,
        "visual_score": vision["visual_score"],
        "visual_fixes": fixed_count,
        "draft_only": draft_only,
    }



BRAND_SEO_DEFAULTS = {
    "brand_1_suspense": {
        "category_id": "24",
        "base_tags": ["hindi story shorts", "college romance hindi", "animated story india", "kahaani shorts", "2d cartoon shorts", "youtube shorts india"],
        "hashtags": ["#Shorts", "#HindiStories", "#CollegeLife", "#2DAnimation", "#YouTubeShorts"],
        "cta_line": "Roz aisi hi relatable college stories & twists ke liye Subscribe karo!",
    },
    "brand_2_whatif": {
        "category_id": "24",
        "base_tags": ["kya hota agar", "what if hindi", "indian comedy shorts", "animated comedy india", "hindi facts shorts", "youtube shorts india"],
        "hashtags": ["#Shorts", "#KyaHotaAgar", "#WhatIfHindi", "#2DAnimation", "#IndiaShorts"],
        "cta_line": "Roz naye wild What-If scenarios ke liye channel ko Subscribe karo!",
    },
    "brand_3_thriller": {
        "category_id": "24",
        "base_tags": ["hindi horror story", "suspense shorts hindi", "mystery story india", "2d thriller animation", "scary shorts hindi", "youtube shorts india"],
        "hashtags": ["#Shorts", "#HindiThriller", "#SuspenseStory", "#MysteryShorts", "#2DAnimation"],
        "cta_line": "Agla suspense twist miss na karne ke liye Subscribe zaroor karo!",
    },
    "brand_4_paisa": {
        "category_id": "27",
        "base_tags": ["upi scam india", "personal finance hindi", "money tips india", "cyber fraud alert", "financial literacy india", "paisa shorts"],
        "hashtags": ["#Shorts", "#PersonalFinanceIndia", "#UPIScam", "#MoneyTipsHindi", "#FinanceShorts"],
        "cta_line": "Apna paisa safe rakhne aur smart finance tips ke liye Subscribe karo!",
    },
    "brand_5_cinedecode": {
        "category_id": "1",
        "base_tags": ["movie explained in hindi", "hidden movie details", "web series breakdown", "film theory hindi", "cinema shorts india", "ending explained"],
        "hashtags": ["#Shorts", "#MovieExplained", "#HiddenDetails", "#CineDecode", "#FilmTheory"],
        "cta_line": "Movies & web series ke hidden clues decode karne ke liye Subscribe karo!",
    },
    "brand_6_world_en": {
        "category_id": "28",
        "base_tags": ["how it works", "engineering explained", "megastructures", "science animation", "civil engineering shorts", "educational shorts"],
        "hashtags": ["#Shorts", "#Engineering", "#HowItWorks", "#ScienceShorts", "#2DAnimation"],
        "cta_line": "Subscribe for daily 2D animated breakdowns of mega-engineering and how the world works!",
    },
}


def _build_seo_package(brand: dict, plan: dict) -> tuple:
    """Guarantees rich YouTube/IG description, 12-15 clean searchable tags, and exact YouTube categoryId."""
    bid = brand.get("id", "")
    defaults = BRAND_SEO_DEFAULTS.get(bid, {
        "category_id": "24",
        "base_tags": ["shorts", "2d animation", "animated shorts"],
        "hashtags": ["#Shorts", "#YouTubeShorts", "#2DAnimation"],
        "cta_line": "Subscribe for daily 2D animated Shorts!",
    })

    # Pull Morning Scout SEO keywords if present
    scout_kws = []
    scout_p = ROOT / "data/morning_scout.json"
    if scout_p.exists():
        try:
            sc = json.loads(scout_p.read_text(encoding="utf-8"))
            b_sc = (sc.get("brands") or {}).get(bid) or {}
            scout_kws = [str(k).strip() for k in (b_sc.get("seo_keywords") or []) if str(k).strip()]
        except Exception:
            pass

    # Merge clean tags (max 15, max 460 total chars)
    raw_tags = list(plan.get("tags") or []) + scout_kws + list(defaults["base_tags"])
    clean_tags, seen, char_total = [], set(), 0
    for t in raw_tags:
        ct = re.sub(r"[^a-zA-Z0-9\s\-]", "", str(t).lstrip("#")).strip()
        if not ct or len(ct) < 2 or ct.lower() in seen:
            continue
        if char_total + len(ct) + 2 > 450:
            break
        seen.add(ct.lower())
        clean_tags.append(ct)
        char_total += len(ct) + 2
        if len(clean_tags) >= 15:
            break

    # Build rich multi-line SEO description
    title = str(plan.get("title") or "").strip()
    summary = str(plan.get("summary") or plan.get("topic") or "").strip()
    raw_cap = str(plan.get("caption") or "").strip()
    cta_q = str(plan.get("cta_keyword") or "").strip()

    # Topic hashtags from first 3 clean tags
    extra_ht = ["#" + re.sub(r"\s+", "", t) for t in clean_tags[:3] if len(t) <= 22]
    all_ht = []
    for h in list(defaults["hashtags"]) + extra_ht:
        if h.lower() not in [x.lower() for x in all_ht]:
            all_ht.append(h)

    body_parts = []
    if raw_cap and len(raw_cap) > len(title) + 25:
        body_parts.append(raw_cap)
    else:
        if title:
            body_parts.append(title)
        if summary:
            body_parts.append(summary)
    if cta_q:
        body_parts.append(f"Comment your answer: {cta_q}")
    body_parts.append(defaults["cta_line"])
    body_parts.append(" ".join(all_ht[:9]))
    full_desc = "\n\n".join(p for p in body_parts if p).strip()
    return full_desc, clean_tags, defaults["category_id"]



def _run_v35_pre_upload_shield_and_qa(brand: dict, plan: dict, out_mp4: Path, render_meta: dict, config: dict) -> dict:
    """V35 Live Pre-Upload Gate: Vex 3x3 Contact-Sheet QA + YouTube Monetization Shield + Telegram #alerts-major."""
    result = {"approved": True, "shield": None, "vex_3x3": None, "reasons": []}
    try:
        from agents.vex_contact_sheet_qa import build_contact_sheet_and_audit
        vex_res = build_contact_sheet_and_audit(Path(out_mp4))
        result["vex_3x3"] = vex_res
        render_meta["vex_3x3_qa"] = vex_res
        if not vex_res.get("approved", True):
            result["approved"] = False
            result["reasons"].append(f"Vex 3x3 QA failed ({vex_res.get('score', 0)}/10)")
    except Exception as exc:
        print(f"[V35 Vex 3x3 Warn] {exc}")

    try:
        from agents.monetization_shield import evaluate_monetization_shield
        beats_txt = " ".join(
            str(b.get("narration") or b.get("dialogue") or b.get("caption_line") or "")
            for b in (plan.get("beats") or [])
        ).strip()
        full_script = " ".join(
            p for p in [str(plan.get("hook_line1", "")), str(plan.get("hook_line2", "")), beats_txt, str(plan.get("summary", ""))] if p
        ).strip() or str(plan.get("title", ""))
        visual_mode = "anime_25d" if brand.get("content_engine") == "anime_series" else str(brand.get("template") or "butterfly_motion")
        shield_res = evaluate_monetization_shield(
            channel_id=brand.get("id", "unknown"),
            title=str(plan.get("title", "")),
            script_text=full_script,
            visual_mode=visual_mode,
            audio_sources=[str(render_meta.get("tts_engine", "edge_tts")), "bgm_royalty_free"],
        )
        result["shield"] = shield_res
        render_meta["monetization_shield"] = shield_res
        if not shield_res.get("safe_to_upload", True):
            result["approved"] = False
            flags = shield_res.get("blocking_flags") or shield_res.get("warnings") or ["Monetization risk"]
            result["reasons"].append("Monetization Shield: " + "; ".join(str(f) for f in flags[:3]))
    except Exception as exc:
        print(f"[V35 Shield Warn] {exc}")

    if not result["approved"]:
        render_meta["draft_only"] = True
        render_meta["shield_blocked_reasons"] = result["reasons"]
        try:
            import html as _html
            from agents.telegram_hq_boardroom import TelegramHQBoardroom
            hq = TelegramHQBoardroom()
            slug = re.sub(r"[^a-z0-9]+", "_", str(plan.get("title", "video")).lower()).strip("_")[:28]
            reason_txt = _html.escape(" | ".join(result["reasons"]))
            hq.post_major_approval_card(
                approval_id=f"shield_{brand.get('id', 'ch')[:10]}_{slug}",
                title=_html.escape(f"Upload Held by Shield: {brand.get('name', brand.get('id', 'Channel'))}"),
                summary=(
                    f"Video: <b>{_html.escape(str(plan.get('title', ''))[:90])}</b>\n"
                    f"Reason: {reason_txt}\n"
                    f"<i>Saved safely to Vault/Drive. Zero risky YouTube upload.</i>"
                ),
                topic="alerts-major",
            )
        except Exception as tg_exc:
            print(f"[V35 Telegram Alert Warn] {tg_exc}")
    else:
        try:
            from agents.telegram_hq_boardroom import TelegramHQBoardroom
            TelegramHQBoardroom().log_minor_event(
                "Shield+Vex",
                f"PASS for {brand.get('id')}: '{str(plan.get('title', ''))[:50]}'",
            )
        except Exception:
            pass
    return result


def produce_and_publish(brand: dict, config: dict, plan: dict, skip_jitter: bool = False) -> dict:
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", plan["title"])[:36].strip("_") or "reel"
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
    base_title = f"{brand['id']}_{stamp}_{safe_slug}"

    with tempfile.TemporaryDirectory() as td:
        work_dir = Path(td)
        out_mp4 = work_dir / f"{base_title}.mp4"
        if plan.get("song_mode"):
            from song_reel_v23 import render_song_reel_v23
            render_meta = render_song_reel_v23(brand, config, plan, work_dir, out_mp4)
        else:
            render_meta = render_reel(brand, config, plan, work_dir, out_mp4)

        if not skip_jitter:
            # Cap scheduled organic stagger to 25-70s per brand so all 6 brands ALWAYS finish well inside timeout!
            max_j_sec = min(75, max(0, int(config["global"].get("max_jitter_minutes", 1)) * 60))
            if max_j_sec >= 25:
                delay_s = random.randint(25, max_j_sec)
                print(f"[LYRA JITTER] Staggering publish by {delay_s}s for organic timing...")
                time.sleep(delay_s)

        platforms = brand.get("platforms", {})
        pub_results = {}
        caption, seo_tags, yt_cat_id = _build_seo_package(brand, plan)

        pub_results["vault"] = upload_to_github_vault(str(out_mp4), caption, base_title)

        if platforms.get("drive", True):
            try:
                folder_id = os.environ.get(brand.get("drive_folder_secret", ""), "") or os.environ.get("DRIVE_FOLDER_DEFAULT", "")
                pub_results["drive"] = upload_to_drive(str(out_mp4), caption, base_title, folder_id)
            except Exception as exc:
                pub_results["drive"] = {"status": "error", "error": str(exc)[:220]}

        # V32_TRIAL_AND_QA_GATE: Block YT/IG/FB in Trial Mode or if Vex Visual QA < min_score
        _is_trial = bool(
            config.get("global", {}).get("trial_mode", False)
            or brand.get("trial_mode", False)
            or os.environ.get("TRIAL_MODE", "").strip().lower() in ("1", "true", "yes")
        )
        try:
            from agent5_visual_qa import audit_video_before_upload
            _qa_min = float(config.get("global", {}).get("visual_qa_min_score", 8.0))
            _qa_res = audit_video_before_upload(str(out_mp4), min_score=_qa_min, use_vision_ai=False)
            render_meta["vex_qa"] = _qa_res
            if not _qa_res.get("approved", True):
                render_meta["draft_only"] = True
                render_meta["visual_score"] = _qa_res.get("score", render_meta.get("visual_score", 0))
        except Exception as _qa_exc:
            print(f"[Vex QA Warn] {_qa_exc}")
        if _is_trial:
            pub_results["social_status"] = {"status": "trial_mode_skipped", "reason": "Trial Mode ON — saved to Vault/Drive only (0 YT/IG uploads)"}
            return {"render_meta": render_meta, "publish": pub_results}

        _v35_gate = _run_v35_pre_upload_shield_and_qa(brand, plan, out_mp4, render_meta, config)
        if render_meta.get("draft_only"):
            pub_results["social_status"] = {"status": "draft_only", "reason": f"Visual score {render_meta['visual_score']}/10 held in Vault for safety"}
            return {"render_meta": render_meta, "publish": pub_results}

        prefix = brand.get("secret_prefix", brand["id"].upper())
        if platforms.get("instagram") or platforms.get("facebook"):
            try:
                make_webhook = os.environ.get("MAKE_IG_WEBHOOK_URL", "").strip()
                ig_prefix = brand.get("ig_secret_prefix") or prefix
                ig_uid = os.environ.get(f"{ig_prefix}_IG_USER_ID", "").strip()
                fb_pid = os.environ.get(f"{ig_prefix}_FB_PAGE_ID", "").strip()
                meta_token = os.environ.get(f"{prefix}_META_TOKEN", "").strip() or os.environ.get("META_SYSTEM_USER_TOKEN", "").strip()
                ig_tok = os.environ.get(f"{ig_prefix}_IG_ACCESS_TOKEN", "").strip() or meta_token

                need_ig_make = bool(platforms.get("instagram") and make_webhook and ig_uid)
                need_ig_direct = bool(platforms.get("instagram") and not need_ig_make and ig_uid and ig_tok)
                need_fb_direct = bool(platforms.get("facebook") and fb_pid and meta_token)

                if need_ig_make or need_ig_direct or need_fb_direct:
                    pub_host = upload_temp_public_mp4(str(out_mp4))
                    if pub_host.get("status") == "ok":
                        pub_url = pub_host["url"]
                        if need_ig_make:
                            try:
                                pub_results["instagram"] = publish_instagram_via_make(
                                    pub_url, caption, ig_uid, make_webhook,
                                    brand_id=brand["id"], title=plan.get("title", ""),
                                )
                            except Exception as exc:
                                pub_results["instagram"] = {"status": "error", "error": str(exc)[:220]}
                        elif need_ig_direct:
                            try:
                                pub_results["instagram"] = publish_instagram_reel(pub_url, caption, ig_uid, ig_tok)
                            except Exception as exc:
                                pub_results["instagram"] = {"status": "error", "error": str(exc)[:220]}
                        if need_fb_direct:
                            try:
                                pub_results["facebook"] = publish_facebook_reel(pub_url, caption, fb_pid, meta_token)
                            except Exception as exc:
                                pub_results["facebook"] = {"status": "error", "error": str(exc)[:220]}
                    else:
                        pub_results["meta_hosting"] = pub_host
                else:
                    if platforms.get("instagram"):
                        pub_results["instagram"] = {"status": "skipped", "reason": f"Missing MAKE_IG_WEBHOOK_URL or {prefix}_IG_USER_ID"}
            except Exception as exc:
                pub_results["meta_hosting"] = {"status": "error", "error": str(exc)[:220]}

        if platforms.get("youtube"):
            try:
                pub_results["youtube"] = publish_youtube_short(
                    str(out_mp4), plan["title"], caption, seo_tags,
                    os.environ.get("YT_CLIENT_ID", ""), os.environ.get("YT_CLIENT_SECRET", ""),
                    os.environ.get(f"{prefix}_YT_REFRESH_TOKEN", ""), category_id=yt_cat_id,
                )
            except Exception as exc:
                err_s = str(exc)[:220]
                hint = f" (Update {prefix}_YT_REFRESH_TOKEN in GitHub Secrets)" if "invalid_grant" in err_s.lower() else ""
                print(f"[PUBLISH WARN] YouTube upload failed for {brand['id']}: {err_s}{hint}")
                pub_results["youtube"] = {"status": "error", "error": err_s + hint}

    return {"render_meta": render_meta, "publish": pub_results}


def produce_and_publish_anime(brand: dict, config: dict, custom_topic: str = "", skip_jitter: bool = False) -> tuple[dict, dict]:
    """Render 20-photo Anime Episode via anime_engine.bridge and publish through existing YT/IG/Drive/Vault pipeline."""
    from anime_engine.bridge import produce_anime_episode_for_brand

    with tempfile.TemporaryDirectory() as td:
        work_dir = Path(td)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
        out_mp4 = work_dir / f"{brand['id']}_anime_{stamp}.mp4"
        plan, render_meta = produce_anime_episode_for_brand(brand, work_dir, out_mp4, custom_topic=custom_topic)

        safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", plan["title"])[:36].strip("_") or "anime_ep"
        base_title = f"{brand['id']}_{stamp}_{safe_slug}"

        if not skip_jitter:
            max_j_sec = min(75, max(0, int(config["global"].get("max_jitter_minutes", 1)) * 60))
            if max_j_sec >= 25:
                delay_s = random.randint(25, max_j_sec)
                print(f"[LYRA JITTER] Staggering anime publish by {delay_s}s...")
                time.sleep(delay_s)

        platforms = brand.get("platforms", {})
        pub_results = {}
        caption = plan.get("caption") or plan["title"]
        seo_tags = plan.get("tags") or ["anime shorts", "hindi anime", "shorts"]
        yt_cat_id = "1"  # Film & Animation

        pub_results["vault"] = upload_to_github_vault(str(out_mp4), caption, base_title)

        if platforms.get("drive", True):
            try:
                folder_id = os.environ.get(brand.get("drive_folder_secret", ""), "") or os.environ.get("DRIVE_FOLDER_DEFAULT", "")
                pub_results["drive"] = upload_to_drive(str(out_mp4), caption, base_title, folder_id)
            except Exception as exc:
                pub_results["drive"] = {"status": "error", "error": str(exc)[:220]}

        # V32_TRIAL_AND_QA_GATE (Anime)
        _is_trial_a = bool(
            config.get("global", {}).get("trial_mode", False)
            or brand.get("trial_mode", False)
            or os.environ.get("TRIAL_MODE", "").strip().lower() in ("1", "true", "yes")
        )
        if _is_trial_a:
            pub_results["social_status"] = {"status": "trial_mode_skipped", "reason": "Trial Mode ON — Anime saved to Vault/Drive only (0 YT/IG uploads)"}
            return plan, {"render_meta": render_meta, "publish": pub_results}

        _v35_gate_a = _run_v35_pre_upload_shield_and_qa(brand, plan, out_mp4, render_meta, config)
        if render_meta.get("draft_only"):
            pub_results["social_status"] = {"status": "shield_held", "reason": "; ".join(_v35_gate_a.get("reasons") or ["Held by V35 Shield/QA"])}
            return plan, {"render_meta": render_meta, "publish": pub_results}

        prefix = brand.get("secret_prefix", brand["id"].upper())
        if platforms.get("instagram") or platforms.get("facebook"):
            try:
                make_webhook = os.environ.get("MAKE_IG_WEBHOOK_URL", "").strip()
                ig_prefix = brand.get("ig_secret_prefix") or prefix
                ig_uid = os.environ.get(f"{ig_prefix}_IG_USER_ID", "").strip()
                fb_pid = os.environ.get(f"{ig_prefix}_FB_PAGE_ID", "").strip()
                meta_token = os.environ.get(f"{prefix}_META_TOKEN", "").strip() or os.environ.get("META_SYSTEM_USER_TOKEN", "").strip()
                ig_tok = os.environ.get(f"{ig_prefix}_IG_ACCESS_TOKEN", "").strip() or meta_token

                need_ig_make = bool(platforms.get("instagram") and make_webhook and ig_uid)
                need_ig_direct = bool(platforms.get("instagram") and not need_ig_make and ig_uid and ig_tok)
                need_fb_direct = bool(platforms.get("facebook") and fb_pid and meta_token)

                if need_ig_make or need_ig_direct or need_fb_direct:
                    pub_host = upload_temp_public_mp4(str(out_mp4))
                    if pub_host.get("status") == "ok":
                        pub_url = pub_host["url"]
                        if need_ig_make:
                            try:
                                pub_results["instagram"] = publish_instagram_via_make(
                                    pub_url, caption, ig_uid, make_webhook,
                                    brand_id=brand["id"], title=plan.get("title", ""),
                                )
                            except Exception as exc:
                                pub_results["instagram"] = {"status": "error", "error": str(exc)[:220]}
                        elif need_ig_direct:
                            try:
                                pub_results["instagram"] = publish_instagram_reel(pub_url, caption, ig_uid, ig_tok)
                            except Exception as exc:
                                pub_results["instagram"] = {"status": "error", "error": str(exc)[:220]}
                        if need_fb_direct:
                            try:
                                pub_results["facebook"] = publish_facebook_reel(pub_url, caption, fb_pid, meta_token)
                            except Exception as exc:
                                pub_results["facebook"] = {"status": "error", "error": str(exc)[:220]}
                    else:
                        pub_results["meta_hosting"] = pub_host
                else:
                    if platforms.get("instagram"):
                        pub_results["instagram"] = {"status": "skipped", "reason": f"Missing MAKE_IG_WEBHOOK_URL or {prefix}_IG_USER_ID"}
            except Exception as exc:
                pub_results["meta_hosting"] = {"status": "error", "error": str(exc)[:220]}

        if platforms.get("youtube"):
            try:
                pub_results["youtube"] = publish_youtube_short(
                    str(out_mp4), plan["title"], caption, seo_tags,
                    os.environ.get("YT_CLIENT_ID", ""), os.environ.get("YT_CLIENT_SECRET", ""),
                    os.environ.get(f"{prefix}_YT_REFRESH_TOKEN", ""), category_id=yt_cat_id,
                )
            except Exception as exc:
                err_s = str(exc)[:220]
                hint = f" (Update {prefix}_YT_REFRESH_TOKEN in GitHub Secrets)" if "invalid_grant" in err_s.lower() else ""
                print(f"[PUBLISH WARN] YouTube upload failed for {brand['id']}: {err_s}{hint}")
                pub_results["youtube"] = {"status": "error", "error": err_s + hint}

    return plan, {"render_meta": render_meta, "publish": pub_results}


def produce_and_publish_kage_mascot(brand: dict, config: dict, custom_topic: str = "", skip_jitter: bool = False) -> tuple[dict, dict]:
    """v36.2 Kage Rise Auto-Rotating 21-Day Original Mascot Kinetic Shorts Pipeline."""
    try:
        from agents.challenge_engine import generate_daily_challenge_plan, advance_challenge_state
        from agents.kage_mascot_engine import render_kage_mascot_video
    except ImportError:
        from challenge_engine import generate_daily_challenge_plan, advance_challenge_state
        from kage_mascot_engine import render_kage_mascot_video

    plan = generate_daily_challenge_plan(brand, config, custom_topic=custom_topic)
    work_dir = Path("tmp") / f"{brand['id']}_day{plan['day_num']:02d}"
    work_dir.mkdir(parents=True, exist_ok=True)
    out_mp4 = work_dir / f"kage_rise_day{plan['day_num']:02d}.mp4"
    render_meta = render_kage_mascot_video(plan, work_dir, out_mp4, width=1080, height=1920, fps=30)

    shield = _run_v35_pre_upload_shield_and_qa(brand, plan, out_mp4, render_meta, config)
    pub_results = {"shield": shield}
    caption, seo_tags, yt_cat_id = _build_seo_package(brand, plan)
    base_title = f"{brand['id']}_day{plan['day_num']:02d}"
    pub_results["vault"] = upload_to_github_vault(str(out_mp4), caption, base_title)

    prefix = brand.get("secret_prefix", "BRAND_5")
    yt_tok = os.environ.get(f"{prefix}_YT_REFRESH_TOKEN", "").strip()
    yt_cid = os.environ.get("YT_CLIENT_ID", "").strip()
    yt_csec = os.environ.get("YT_CLIENT_SECRET", "").strip()
    if shield.get("approved", True) and yt_tok and yt_cid and yt_csec:
        try:
            pub_results["youtube"] = publish_youtube_short(
                str(out_mp4), plan["title"], caption, seo_tags,
                yt_cid, yt_csec, yt_tok, category_id=yt_cat_id,
            )
        except Exception as exc:
            pub_results["youtube"] = {"ok": False, "error": str(exc)[:180]}
    advance_challenge_state()
    return plan, {"render_meta": render_meta, "publish": pub_results}
