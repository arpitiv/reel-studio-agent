import argparse
import asyncio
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
    publish_youtube_short,
    upload_temp_github_release,
    upload_to_drive,
    upload_to_github_vault,
)

W, H, FPS = 1080, 1920, 30


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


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


def sanitize_err(text: str) -> str:
    return re.sub(r'key=[^&\s"\']+', "key=REDACTED", str(text))


def call_gemini(prompt: str, model: str, fallback_models=None) -> dict:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing GEMINI_API_KEY secret.")
    candidates = []
    for m in [model] + (fallback_models or ["gemini-3.5-flash-lite", "gemini-3.8-flash"]):
        m = (m or "").strip()
        if m and m not in candidates:
            candidates.append(m)

    last_err = "Unknown error"
    headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json"},
    }
    for m in candidates:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
        for attempt, wait_s in enumerate((10, 25, 45), start=1):
            try:
                resp = requests.post(url, headers=headers, json=payload, timeout=90)
                if resp.status_code in (429, 500, 502, 503, 504):
                    last_err = f"{m} HTTP {resp.status_code} (temporary overload)"
                    print(f"[GEMINI RETRY] {last_err} — attempt {attempt}/3, waiting {wait_s}s...")
                    if attempt < 3:
                        time.sleep(wait_s)
                        continue
                    break
                if resp.status_code == 404:
                    last_err = f"{m} HTTP 404 (model unavailable)"
                    print(f"[GEMINI FALLBACK] {last_err} — trying next model...")
                    break
                resp.raise_for_status()
                txt = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                s, e = txt.find("{"), txt.rfind("}")
                return json.loads(txt[s : e + 1])
            except Exception as exc:
                last_err = sanitize_err(f"{m}: {exc}")[:220]
                if attempt < 3:
                    print(f"[GEMINI WARN] {last_err} — retrying in {wait_s}s...")
                    time.sleep(wait_s)
    raise RuntimeError(f"All Gemini models failed: {last_err}")


def generate_story_plan(brand: dict, config: dict, history: dict, insights: dict, custom_topic: str = "") -> dict:
    psych = (ROOT / "psychology.md").read_text(encoding="utf-8") if (ROOT / "psychology.md").exists() else ""
    recent_titles = [r.get("title", "") for r in history.get("reels", []) if r.get("brand_id") == brand["id"]][-40:]
    b_ins = insights.get("brand_insights", {}).get(brand["id"], {})
    recovery = bool(b_ins.get("recovery_mode", False))

    day_idx = datetime.datetime.now(datetime.timezone.utc).weekday()
    topics = brand.get("weekly_topics") or ["Viral Suspense Twist"]
    queued = brand.get("custom_topic_queue") or []
    chosen_topic = custom_topic.strip() or (queued[0] if queued else topics[day_idx % len(topics)])

    # Support Part 2 continuation if today's topic mentions Part 2
    prev_part1 = ""
    if "part 2" in chosen_topic.lower():
        for r in reversed(history.get("reels", [])):
            if r.get("brand_id") == brand["id"] and "part 1" in (r.get("topic", "").lower() + " " + r.get("title", "").lower()):
                prev_part1 = f"Continue directly from Part 1: Title='{r.get('title')}', Summary='{r.get('summary','')}'."
                break

    lang_rule = {
        "hinglish": "Write dialogue & captions in natural Indian Hinglish (English letters, authentic spoken Indian tone).",
        "hindi": "Write dialogue & captions in natural Hindi Devanagari script.",
        "english": "Write dialogue & captions in crisp, high-retention global English.",
    }.get(brand.get("language", "hinglish"), "Write in natural Indian Hinglish.")

    beat_count = "6 to 7" if recovery else "8 to 10"
    duration_hint = "22-26 seconds (RECOVERY ULTRA-PUNCHY LOOP)" if recovery else "32-40 seconds"

    trending_seeds = insights.get("trending_seeds", [])[:5]
    prompt = f"""You are a viral short-form video director for brand '{brand['name']}'.
NICHE: {brand['niche']}
TEMPLATE: {brand['template']}
CHARACTER BIBLE (keep visual consistency strictly): {brand['character_bible']}
LANGUAGE RULE: {lang_rule}
TODAY'S TOPIC: {chosen_topic}
{prev_part1}
TARGET LENGTH: {duration_hint} with {beat_count} rapid visual beats (2.5-3.5s each!).
PROMO CALLOUT (optional subtle mention at end if non-empty): {brand.get('promo_callout', '')}

PSYCHOLOGY RULES:
{psych}

WEEKLY ANALYST INSIGHTS:
{json.dumps(b_ins, ensure_ascii=False)}

TRENDING REAL-WORLD SEEDS (use if relevant):
{json.dumps(trending_seeds, ensure_ascii=False)}

DO NOT REPEAT ANY OF THESE PAST TITLES:
{json.dumps(recent_titles, ensure_ascii=False)}

Return ONLY valid JSON with this exact schema:
{{
  "title": "Short punchy video title (max 60 chars)",
  "summary": "1-sentence plot summary for history memory",
  "pill_tag": "Short 2-3 word top badge e.g. JEE PARADOX or NIGHT CALL",
  "hook_line1": "MAX 4 WORDS ALL CAPS (white)",
  "hook_line2": "MAX 5 WORDS ALL CAPS (yellow punchline)",
  "ui_card": {{
    "type": "bank_sms | incoming_call | cctv | none",
    "header": "e.g. BANK ALERT · CREDITED or UNKNOWN CALLER",
    "value": "e.g. ₹1,00,00,000 or 02:03 AM · FRONT DOOR"
  }},
  "bgm_mood": "suspense | comic_tense | dark_pulse",
  "caption": "Engaging social caption with debate question + 5-7 relevant hashtags",
  "tags": ["shorts", "story", "viral"],
  "beats": [
    {{
      "speaker": "speaker_a or speaker_b",
      "line": "Short crisp dialogue line (6-14 words max!)",
      "image_prompt": "Detailed 9:16 vertical 2D visual description matching Character Bible, specific camera angle, emotion, lighting, NO text or watermark in image",
      "motion": "zoom_in | zoom_out | pan_right | zoom_in_fast",
      "sfx": "none | sms_ding | phone_buzz | boom | clock_tick"
    }}
  ]
}}"""
    plan = call_gemini(prompt, config["global"].get("gemini_model", "gemini-3.5-flash-lite"), config["global"].get("gemini_fallback_models", ["gemini-3.5-flash-lite", "gemini-3.8-flash"]))
    plan["topic"] = chosen_topic
    plan["recovery_mode"] = recovery
    return plan


def generate_image_with_fallback(prompt: str, out_path: Path, fallback_order: list, seed: int) -> str:
    clean_prompt = f"{prompt}, vertical 9:16 composition, no text, no letters, no watermark"
    for provider in fallback_order:
        try:
            if provider == "cloudflare":
                acct = os.environ.get("CF_ACCOUNT_ID", "").strip()
                tok = os.environ.get("CF_API_TOKEN", "").strip()
                if not acct or not tok:
                    continue
                r = requests.post(
                    f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/black-forest-labs/flux-1-schnell",
                    headers={"Authorization": f"Bearer {tok}"},
                    json={"prompt": clean_prompt, "num_steps": 6, "width": 768, "height": 1344, "seed": seed},
                    timeout=90,
                )
                if r.status_code == 200:
                    ct = r.headers.get("Content-Type", "")
                    if "application/json" in ct:
                        import base64
                        b64 = r.json()["result"]["image"]
                        raw = base64.b64decode(b64)
                    else:
                        raw = r.content
                    Image.open(io.BytesIO(raw)).convert("RGB").save(out_path, "PNG")
                    return "cloudflare"

            elif provider == "huggingface":
                hf = os.environ.get("HF_API_TOKEN", "").strip()
                if not hf:
                    continue
                r = requests.post(
                    "https://api-inference.huggingface.co/models/black-forest-labs/FLUX.1-schnell",
                    headers={"Authorization": f"Bearer {hf}"},
                    json={"inputs": clean_prompt, "parameters": {"width": 768, "height": 1344}},
                    timeout=120,
                )
                if r.status_code == 200 and r.content[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1"):
                    Image.open(io.BytesIO(r.content)).convert("RGB").save(out_path, "PNG")
                    return "huggingface"

            elif provider == "pollinations":
                q = urllib.parse.quote(clean_prompt[:600])
                url = f"https://image.pollinations.ai/prompt/{q}?width=768&height=1344&seed={seed}&nologo=true&model=flux"
                r = requests.get(url, timeout=90)
                if r.status_code == 200 and len(r.content) > 8000:
                    Image.open(io.BytesIO(r.content)).convert("RGB").save(out_path, "PNG")
                    return "pollinations"
        except Exception as exc:
            print(f"[IMG WARN] {provider} failed: {exc}")

    # Emergency clean dark graphic fallback so pipeline never crashes
    img = Image.new("RGB", (W, H), (14, 18, 30))
    img.save(out_path, "PNG")
    return "fallback_solid"


async def synth_edge_tts(text: str, voice: str, out_mp3: Path):
    comm = edge_tts.Communicate(text, voice, rate="+8%")
    await comm.save(str(out_mp3))


def synthesize_line(text: str, voice: str, lang: str, out_wav: Path) -> float:
    mp3_tmp = out_wav.with_suffix(".mp3")
    ok = False
    for _ in range(2):
        try:
            asyncio.run(synth_edge_tts(text, voice, mp3_tmp))
            if mp3_tmp.exists() and mp3_tmp.stat().st_size > 1000:
                ok = True
                break
        except Exception as e:
            print(f"[TTS WARN] edge-tts retry: {e}")
            time.sleep(1)
    if not ok:
        gtts_lang = "hi" if lang in ("hindi", "hinglish") else "en"
        gTTS(text=text, lang=gtts_lang).save(str(mp3_tmp))

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(mp3_tmp),
            "-af", "silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.08,areverse,silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.1,areverse,loudnorm=I=-15:TP=-1.5:LRA=11",
            "-ar", "44100", "-ac", "2", str(out_wav),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(out_wav)],
        capture_output=True, text=True, check=True,
    )
    return max(2.2, float(probe.stdout.strip()) + 0.22)


def build_hook_overlay(plan: dict, template: str, lang: str, out_png: Path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    is_dev = lang == "hindi"
    f_bold = find_font(True, devanagari=is_dev)
    f_reg = find_font(False, devanagari=is_dev)

    # Top readability gradient
    for y in range(720):
        alpha = int(205 * (1 - y / 720.0) ** 1.25)
        d.line([(0, y), (W, y)], fill=(8, 12, 22, alpha))

    y_cursor = 135
    ui = plan.get("ui_card") or {}
    ui_type = ui.get("type", "none")

    if ui_type in ("bank_sms", "incoming_call", "cctv") and ui.get("value"):
        cx1, cy1, cx2, cy2 = 95, y_cursor, W - 95, y_cursor + 165
        if ui_type == "bank_sms":
            d.rounded_rectangle([cx1, cy1, cx2, cy2], radius=26, fill=(248, 250, 252, 244), outline=(226, 232, 240, 255), width=3)
            d.ellipse([cx1 + 26, cy1 + 38, cx1 + 108, cy1 + 120], fill=(22, 163, 74, 255))
            d.text((cx1 + 52, cy1 + 52), "₹", font=ImageFont.truetype(find_font(True, False), 44), fill=(255, 255, 255, 255))
            d.text((cx1 + 132, cy1 + 30), str(ui.get("header", "BANK ALERT"))[:32], font=ImageFont.truetype(f_bold, 26), fill=(22, 163, 74, 255))
            d.text((cx1 + 132, cy1 + 76), str(ui.get("value", ""))[:26], font=ImageFont.truetype(f_bold, 44), fill=(15, 23, 42, 255))
        else:
            border = (239, 68, 68, 255) if ui_type == "incoming_call" else (34, 197, 94, 255)
            d.rounded_rectangle([cx1, cy1, cx2, cy2 - 25], radius=48, fill=(15, 23, 42, 232), outline=border, width=4)
            d.ellipse([cx1 + 28, cy1 + 38, cx1 + 82, cy1 + 92], fill=border)
            d.text((cx1 + 108, cy1 + 26), str(ui.get("header", "ALERT"))[:28], font=ImageFont.truetype(f_bold, 30), fill=(255, 255, 255, 255))
            d.text((cx1 + 108, cy1 + 72), str(ui.get("value", ""))[:32], font=ImageFont.truetype(f_reg, 26), fill=(203, 213, 225, 255))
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

    h1 = str(plan.get("hook_line1", "")).strip().upper()[:30]
    h2 = str(plan.get("hook_line2", "")).strip().upper()[:34]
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
            add_sfx(st + 0.1, sig)
        elif sfx == "phone_buzz":
            dt = np.linspace(0, 0.5, int(0.5 * sr), endpoint=False)
            sig = 0.07 * np.sin(2 * np.pi * 140 * dt) * (0.5 + 0.5 * np.sin(2 * np.pi * 24 * dt)) * np.exp(-dt * 3)
            add_sfx(st + 0.05, sig)
        elif sfx == "boom":
            dt = np.linspace(0, 1.0, int(1.0 * sr), endpoint=False)
            freq = 95 * np.exp(-dt * 2.5) + 38
            sig = 0.22 * np.sin(2 * np.pi * np.cumsum(freq) / sr) * np.exp(-dt * 3.2)
            add_sfx(st, sig)
        elif sfx == "clock_tick":
            for k in range(3):
                dt = np.linspace(0, 0.04, int(0.04 * sr), endpoint=False)
                sig = 0.08 * np.sin(2 * np.pi * 2200 * dt) * np.exp(-dt * 120)
                add_sfx(st + k * 0.6, sig)

    fade = min(int(0.9 * sr), len(bgm))
    bgm[-fade:] *= np.linspace(1.0, 0.0, fade)
    bgm = np.clip(bgm, -0.95, 0.95)
    pcm = (np.stack([bgm, bgm], axis=1) * 32767).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def render_reel(brand: dict, config: dict, plan: dict, work_dir: Path, out_mp4: Path) -> dict:
    beats = plan.get("beats") or []
    if not beats:
        raise RuntimeError("Story plan returned 0 beats.")

    fallback_order = config["global"].get("image_fallback_order", ["cloudflare", "huggingface", "pollinations"])
    base_seed = random.randint(1000, 999999)
    providers_used = []
    vos, durations, imgs = [], [], []

    for i, b in enumerate(beats):
        img_p = work_dir / f"scene_{i}.png"
        prov = generate_image_with_fallback(b["image_prompt"], img_p, fallback_order, base_seed + i)
        providers_used.append(prov)
        imgs.append(img_p)

        spk = b.get("speaker", "speaker_a")
        voice = brand.get("voices", {}).get(spk) or brand.get("voices", {}).get("speaker_a", "hi-IN-MadhurNeural")
        vo_p = work_dir / f"vo_{i}.wav"
        dur = synthesize_line(b["line"], voice, brand.get("language", "hinglish"), vo_p)
        vos.append(vo_p)
        durations.append(dur)

    hook_png = work_dir / "hook_overlay.png"
    build_hook_overlay(plan, brand.get("template", "unturned_suspense"), brand.get("language", "hinglish"), hook_png)

    clips = []
    for i, (img_p, b, dur) in enumerate(zip(imgs, beats, durations)):
        cp = work_dir / f"clip_{i}.mp4"
        frames = int(math.ceil(dur * FPS))
        m = b.get("motion", "zoom_in")
        if m == "zoom_out":
            zp = f"zoompan=z='if(lte(on,1),1.16,max(1.0,zoom-0.0010))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}"
        elif m == "pan_right":
            zp = f"zoompan=z='1.12':x='(iw-iw/zoom)*(on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}"
        elif m == "zoom_in_fast":
            zp = f"zoompan=z='min(zoom+0.0014,1.22)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}"
        else:
            zp = f"zoompan=z='min(zoom+0.0009,1.16)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS}"

        if i == 0:
            fade_out = max(1.6, min(3.4, dur - 0.35))
            fc = f"[0:v]scale=1350:2400:force_original_aspect_ratio=increase,crop=1350:2400,{zp},format=rgba[bg];[1:v]fade=t=in:st=0:d=0.2:alpha=1,fade=t=out:st={fade_out:.2f}:d=0.35:alpha=1[ov];[bg][ov]overlay=0:0:shortest=1,format=yuv420p[v]"
            cmd = ["ffmpeg", "-y", "-loop", "1", "-i", str(img_p), "-loop", "1", "-i", str(hook_png), "-filter_complex", fc, "-map", "[v]", "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-r", str(FPS), str(cp)]
        else:
            vf = f"scale=1350:2400:force_original_aspect_ratio=increase,crop=1350:2400,{zp},format=yuv420p"
            cmd = ["ffmpeg", "-y", "-loop", "1", "-i", str(img_p), "-vf", vf, "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-r", str(FPS), str(cp)]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        clips.append(cp)

    xf = 0.22
    total_dur = sum(durations) - xf * (len(durations) - 1)
    starts, t_cur = [], 0.0
    for d in durations:
        starts.append(t_cur)
        t_cur += d - xf

    # Merge video clips with fast crossfades
    vid_inputs = []
    for cp in clips:
        vid_inputs += ["-i", str(cp)]
    fparts, prev, offset = [], "[0:v]", durations[0] - xf
    for i in range(1, len(clips)):
        out_lbl = f"[v{i}]" if i < len(clips) - 1 else "[vout]"
        fparts.append(f"{prev}[{i}:v]xfade=transition=fade:duration={xf}:offset={offset:.3f}{out_lbl}")
        prev = out_lbl
        if i < len(clips) - 1:
            offset += durations[i] - xf

    merged_vid = work_dir / "merged.mp4"
    subprocess.run(
        ["ffmpeg", "-y"] + vid_inputs + ["-filter_complex", ";".join(fparts), "-map", "[vout]", "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p", str(merged_vid)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    # Karaoke ASS captions
    def fmt_ass(sec):
        return f"{int(sec//3600)}:{int((sec%3600)//60):02d}:{sec%60:05.2f}"

    font_name = "Noto Sans Devanagari" if brand.get("language") == "hindi" else "Open Sans"
    ass_lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}", "WrapStyle: 2", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{font_name},64,&H00FFFFFF,&H0000D4FF,&H00000000,&H90000000,-1,0,0,0,100,100,0,0,1,7,3,2,70,70,350,1", "",
        "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for idx, (b, dur) in enumerate(zip(beats, durations)):
        seg_s = starts[idx] + 0.05
        seg_d = max(0.8, dur - 0.26)
        words = b["line"].split()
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

    ass_file = work_dir / "captions.ass"
    ass_file.write_text("\n".join(ass_lines), encoding="utf-8")

    # Mix BGM + SFX + 2-Speaker Voiceovers
    bgm_wav = work_dir / "bgm.wav"
    synth_bgm_and_sfx(
        total_dur, starts, beats, plan.get("bgm_mood", "suspense"),
        float(config["global"].get("default_bgm_volume", 0.14)), bgm_wav
    )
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

    # Final burn using cwd=work_dir to avoid '=' path parsing bugs in libass
    subprocess.run(
        [
            "ffmpeg", "-y", "-i", "merged.mp4", "-i", "audio.m4a",
            "-vf", "ass=captions.ass", "-map", "0:v", "-map", "1:a",
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", "-t", f"{total_dur:.3f}", str(out_mp4),
        ],
        cwd=str(work_dir), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return {"duration": round(total_dur, 2), "providers": list(set(providers_used))}


def run_brand(brand: dict, config: dict, history: dict, insights: dict, custom_topic: str = "", skip_jitter: bool = False):
    print(f"\n=== Running Brand: {brand['id']} ({brand['name']}) ===")
    plan = generate_story_plan(brand, config, history, insights, custom_topic)
    safe_slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", plan["title"])[:36].strip("_") or "reel"
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d_%H%M")
    base_title = f"{brand['id']}_{stamp}_{safe_slug}"

    with tempfile.TemporaryDirectory() as td:
        work_dir = Path(td)
        out_mp4 = work_dir / f"{base_title}.mp4"
        render_meta = render_reel(brand, config, plan, work_dir, out_mp4)

        if not skip_jitter:
            max_j = int(config["global"].get("max_jitter_minutes", 14))
            if max_j > 0:
                delay_s = random.randint(30, max_j * 60)
                print(f"[JITTER] Waiting {delay_s}s for human-like publish timing...")
                time.sleep(delay_s)

        platforms = brand.get("platforms", {})
        pub_results = {}
        caption = plan.get("caption", plan["title"])

        # 0. Private GitHub Reels Vault (Always on — zero extra secrets, streams inside AIRA Studio OS!)
        pub_results["vault"] = upload_to_github_vault(str(out_mp4), caption, base_title)

        # 1. Optional Google Drive Backup (OAuth Refresh Token or Shared Drive SA)
        if platforms.get("drive", True):
            folder_id = os.environ.get(brand.get("drive_folder_secret", ""), "") or os.environ.get("DRIVE_FOLDER_DEFAULT", "")
            pub_results["drive"] = upload_to_drive(str(out_mp4), caption, base_title, folder_id)

        # 2. IG & FB Reels via temporary GitHub Release public URL
        prefix = brand.get("secret_prefix", brand["id"].upper())
        need_meta = platforms.get("instagram") or platforms.get("facebook")
        if need_meta:
            meta_token = os.environ.get(f"{prefix}_META_TOKEN", "") or os.environ.get("META_SYSTEM_USER_TOKEN", "")
            rel = upload_temp_github_release(str(out_mp4), f"tmp-{brand['id']}-{stamp}")
            if rel.get("status") == "ok":
                if platforms.get("instagram"):
                    ig_id = os.environ.get(f"{prefix}_IG_USER_ID", "")
                    pub_results["instagram"] = publish_instagram_reel(rel["download_url"], caption, ig_id, meta_token)
                if platforms.get("facebook"):
                    fb_id = os.environ.get(f"{prefix}_FB_PAGE_ID", "")
                    pub_results["facebook"] = publish_facebook_reel(rel["download_url"], caption, fb_id, meta_token)
                delete_temp_github_release(rel["release_id"], rel["tag_name"])
            else:
                pub_results["meta_hosting"] = rel

        # 3. YouTube Shorts
        if platforms.get("youtube"):
            pub_results["youtube"] = publish_youtube_short(
                str(out_mp4),
                plan["title"],
                caption,
                plan.get("tags", []),
                os.environ.get("YT_CLIENT_ID", ""),
                os.environ.get("YT_CLIENT_SECRET", ""),
                os.environ.get(f"{prefix}_YT_REFRESH_TOKEN", "") or os.environ.get("YT_REFRESH_TOKEN", ""),
            )

    # Pop consumed custom topic if any
    if not custom_topic and brand.get("custom_topic_queue"):
        brand["custom_topic_queue"].pop(0)

    first_hook = ""
    if plan.get("beats"):
        first_hook = plan["beats"][0].get("hook_banner") or plan["beats"][0].get("line", "")[:80]
    entry = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "brand_id": brand["id"],
        "title": plan["title"],
        "hook": first_hook,
        "caption": caption,
        "tags": plan.get("tags", []),
        "topic": plan.get("topic", ""),
        "summary": plan.get("summary", ""),
        "template": brand.get("template", ""),
        "recovery_mode": plan.get("recovery_mode", False),
        "duration": render_meta["duration"],
        "image_providers": render_meta["providers"],
        "publish": pub_results,
        "metrics": {"views": None, "likes": None, "comments": None},
    }
    history.setdefault("reels", []).append(entry)
    limit = int(config["global"].get("keep_history_limit", 1200))
    history["reels"] = history["reels"][-limit:]
    print(f"[DONE] {brand['id']} -> {json.dumps(pub_results)}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--brand", default="", help="Run a specific brand_id only")
    parser.add_argument("--topic", default="", help="Override topic for manual run")
    parser.add_argument("--now", action="store_true", help="Skip human jitter delay")
    args = parser.parse_args()

    cfg_path = ROOT / "studio-config.json"
    hist_path = ROOT / "data/history.json"
    ins_path = ROOT / "data/insights.json"

    config = load_json(cfg_path, {})
    history = load_json(hist_path, {"reels": []})
    insights = load_json(ins_path, {"brand_insights": {}})

    brands = config.get("brands", [])
    targets = [b for b in brands if b["id"] == args.brand] if args.brand else [b for b in brands if b.get("enabled")]
    if not targets:
        print("No enabled brands matched.")
        return

    for b in targets:
        try:
            run_brand(b, config, history, insights, custom_topic=args.topic, skip_jitter=args.now)
        except Exception as exc:
            print(f"[ERROR] Brand {b['id']} failed: {exc}")
            history.setdefault("reels", []).append({
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "brand_id": b["id"],
                "title": "FAILED_RUN",
                "error": sanitize_err(exc)[:300],
            })

    save_json(hist_path, history)
    save_json(cfg_path, config)


if __name__ == "__main__":
    main()
