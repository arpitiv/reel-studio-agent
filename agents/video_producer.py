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
    publish_youtube_short,
    upload_temp_github_release,
    upload_to_drive,
    upload_to_github_vault,
)
from story_room import log_mistake

W, H, FPS = 1080, 1920, 30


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


def generate_image_with_fallback(prompt: str, out_path: Path, fallback_order: list, seed: int, prev_img: Path = None) -> str:
    clean_prompt = f"{prompt}, vertical portrait 9:16 composition, crisp 2D cinematic illustration, bold ink outlines, dramatic lighting, no text, no letters, no watermark"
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
                    json={"prompt": clean_prompt, "steps": 6},
                    timeout=90,
                )
                if r.status_code == 200:
                    ct = r.headers.get("Content-Type", "")
                    raw = base64.b64decode(r.json()["result"]["image"]) if "application/json" in ct else r.content
                    Image.open(io.BytesIO(raw)).convert("RGB").save(out_path, "PNG")
                    return "cloudflare_flux"
                print(f"[LYRA IMG WARN] cloudflare flux HTTP {r.status_code}: {r.text[:140]}")

                r2 = requests.post(
                    f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/@cf/bytedance/stable-diffusion-xl-lightning",
                    headers={"Authorization": f"Bearer {tok}"},
                    json={"prompt": clean_prompt, "num_steps": 6, "width": 768, "height": 1280},
                    timeout=90,
                )
                if r2.status_code == 200 and len(r2.content) > 8000:
                    Image.open(io.BytesIO(r2.content)).convert("RGB").save(out_path, "PNG")
                    return "cloudflare_sdxl"
                print(f"[LYRA IMG WARN] cloudflare sdxl HTTP {r2.status_code}: {r2.text[:140]}")

            elif provider == "huggingface":
                hf = os.environ.get("HF_API_TOKEN", "").strip()
                if not hf:
                    continue
                r = requests.post(
                    "https://api-inference.huggingface.co/models/black-forest-labs/FLUX.1-schnell",
                    headers={"Authorization": f"Bearer {hf}"},
                    json={"inputs": clean_prompt, "parameters": {"width": 768, "height": 1344}},
                    timeout=90,
                )
                if r.status_code == 200 and len(r.content) > 8000:
                    Image.open(io.BytesIO(r.content)).convert("RGB").save(out_path, "PNG")
                    return "huggingface"

            elif provider == "pollinations":
                q = urllib.parse.quote(clean_prompt[:380])
                for attempt in range(2):
                    if attempt > 0:
                        time.sleep(5)
                    url = f"https://image.pollinations.ai/prompt/{q}?width=768&height=1344&seed={seed + attempt * 17}&nologo=true&model=flux"
                    r = requests.get(url, timeout=90)
                    if r.status_code == 200 and len(r.content) > 12000:
                        im = Image.open(io.BytesIO(r.content)).convert("RGB")
                        im = im.crop((0, 0, im.width, int(im.height * 0.91)))
                        im.save(out_path, "PNG")
                        time.sleep(2.5)
                        return "pollinations"
        except Exception as exc:
            print(f"[LYRA IMG WARN] {provider} failed: {exc}")

    if prev_img and prev_img.exists():
        im = Image.open(prev_img).convert("RGB")
        mw, mh = int(im.width * 0.08), int(im.height * 0.08)
        im = im.crop((mw, mh, im.width - mw, im.height - mh)).resize((W, H), Image.Resampling.LANCZOS)
        im.save(out_path, "PNG")
        return "reuse_prev_crop"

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
        draw.rectangle([x + 6, y + 6, x + 68, y + 48], fill=(0, 0, 0))
        draw.text((x + 14, y + 10), f"#{idx + 1}", font=font, fill=(255, 212, 0))
    sheet.save(out_jpg, "JPEG", quality=80)


def aira_vision_check(imgs: list, plan: dict, brand: dict, config: dict, work_dir: Path) -> dict:
    """AIRA inspects the actual rendered frames via Gemini Vision and flags bad beats for Lyra to fix."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or not imgs:
        return {"visual_score": 8, "bad_beats": [], "note": "Vision skipped"}
    sheet_p = work_dir / "contact_sheet.jpg"
    build_contact_sheet(imgs, sheet_p)
    img_b64 = base64.b64encode(sheet_p.read_bytes()).decode("ascii")

    model = config["global"].get("gemini_model", "gemini-3.8-flash")
    prompt = f"""You are AIRA (Chief of Staff) visually inspecting Lyra's rendered storyboard frames (#1 to #{len(imgs)}) for '{brand['name']}'.
CHARACTER BIBLE: {brand['character_bible']}
Check ONLY for serious visual flaws:
1. Random character swap / wrong gender / glasses suddenly appearing when Character Bible says NO glasses.
2. Broken/weird abstract frames, glowing sci-fi lasers, or blank/corrupt images.

Return ONLY valid JSON:
{{
  "visual_score": 9,
  "bad_beats": [
    {{"beat_number": 4, "issue": "short reason", "fixed_prompt": "exact replacement image prompt matching Character Bible"}}
  ],
  "note": "1-sentence visual quality note"
}}
Flag at most 3 worst beats (return empty bad_beats list if frames look consistent and clean)."""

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
                timeout=60,
            )
            if r.status_code == 200:
                txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                data = json.loads(txt[txt.find("{") : txt.rfind("}") + 1])
                return {
                    "visual_score": int(data.get("visual_score", 8)),
                    "bad_beats": (data.get("bad_beats") or [])[:3],
                    "note": str(data.get("note", ""))[:180],
                }
        except Exception as exc:
            print(f"[AIRA VISION WARN] {m}: {exc}")
    return {"visual_score": 8, "bad_beats": [], "note": "Vision fallback pass"}


async def synth_edge_tts(text: str, voice: str, out_mp3: Path):
    comm = edge_tts.Communicate(text, voice, rate="+12%", pitch="+1Hz")
    await comm.save(str(out_mp3))


def synth_gemini_native_tts(text: str, speaker: str, out_raw_wav: Path) -> bool:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return False
    voice_name = "Puck" if speaker == "speaker_a" else "Aoede"
    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent"
    payload = {
        "contents": [{"parts": [{"text": f"Speak this dialogue with natural, urgent, emotional Indian storytelling cadence (no intro, only the line): {text}"}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}},
        },
    }
    for attempt in range(2):
        try:
            time.sleep(1.2 if attempt == 0 else 4.0)
            r = requests.post(url, headers={"x-goog-api-key": api_key, "Content-Type": "application/json"}, json=payload, timeout=40)
            if r.status_code in (429, 500, 502, 503, 504):
                continue
            if r.status_code != 200:
                return False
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
        except Exception:
            pass
    return False


def synthesize_line(text: str, voice: str, lang: str, out_wav: Path, speaker: str = "speaker_a") -> float:
    raw_in = out_wav.with_suffix(".raw.wav")
    used_src = None
    if synth_gemini_native_tts(text, speaker, raw_in):
        used_src = raw_in
    else:
        mp3_tmp = out_wav.with_suffix(".mp3")
        ok = False
        for _ in range(2):
            try:
                asyncio.run(synth_edge_tts(text, voice, mp3_tmp))
                if mp3_tmp.exists() and mp3_tmp.stat().st_size > 1000:
                    ok = True
                    break
            except Exception as e:
                print(f"[LYRA TTS WARN] edge-tts retry: {e}")
                time.sleep(1)
        if not ok:
            gtts_lang = "hi" if lang in ("hindi", "hinglish") else "en"
            gTTS(text=text, lang=gtts_lang).save(str(mp3_tmp))
        used_src = mp3_tmp

    subprocess.run(
        [
            "ffmpeg", "-y", "-i", str(used_src),
            "-af", "silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.05,areverse,silenceremove=start_periods=1:start_threshold=-40dB:start_silence=0.06,areverse,loudnorm=I=-14:TP=-1.5:LRA=9",
            "-ar", "44100", "-ac", "2", str(out_wav),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(out_wav)],
        capture_output=True, text=True, check=True,
    )
    return max(1.75, float(probe.stdout.strip()) + 0.08)


def build_hook_overlay(plan: dict, template: str, lang: str, out_png: Path):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    is_dev = lang == "hindi"
    f_bold = find_font(True, devanagari=is_dev)
    f_reg = find_font(False, devanagari=is_dev)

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
        elif sfx == "whoosh":
            dt = np.linspace(0, 0.28, int(0.28 * sr), endpoint=False)
            noise = np.random.default_rng(42).uniform(-1.0, 1.0, len(dt))
            env = np.sin(np.pi * dt / 0.28) ** 2
            add_sfx(st, 0.055 * noise * env)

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
    visual_lock = (plan.get("visual_lock_prefix") or "").strip()
    providers_used, vos, durations, imgs = [], [], [], []

    print(f"[LYRA] Generating {len(beats)} locked-continuity scenes & expressive voiceovers...")
    for i, b in enumerate(beats):
        img_p = work_dir / f"scene_{i}.png"
        prev_p = imgs[-1] if imgs else None
        full_prompt = f"{visual_lock}; {b['image_prompt']}" if visual_lock else b["image_prompt"]
        prov = generate_image_with_fallback(full_prompt, img_p, fallback_order, base_seed + i, prev_img=prev_p)
        providers_used.append(prov)
        imgs.append(img_p)

        spk = b.get("speaker", "speaker_a")
        voice = brand.get("voices", {}).get(spk) or brand.get("voices", {}).get("speaker_a", "hi-IN-MadhurNeural")
        vo_p = work_dir / f"vo_{i}.wav"
        spoken_text = b.get("tts_line") or b.get("line") or b.get("caption_line", "")
        dur = synthesize_line(spoken_text, voice, brand.get("language", "hinglish"), vo_p, speaker=spk)
        vos.append(vo_p)
        durations.append(dur)

    # AIRA Multimodal Vision Inspection & Instant Targeted Auto-Fix
    vision = aira_vision_check(imgs, plan, brand, config, work_dir)
    print(f"[AIRA VISION GATE] Visual score={vision['visual_score']}/10 · Flagged={len(vision['bad_beats'])} · {vision['note']}")
    fixed_count = 0
    for item in vision.get("bad_beats", []):
        bn = int(item.get("beat_number", 0)) - 1
        if 0 <= bn < len(imgs):
            fix_p = f"{visual_lock}; {item.get('fixed_prompt') or beats[bn]['image_prompt']}"
            print(f"[LYRA AUTO-FIX] Regenerating Beat #{bn + 1} ({item.get('issue')})...")
            generate_image_with_fallback(fix_p, imgs[bn], fallback_order, base_seed + 500 + bn, prev_img=imgs[max(0, bn - 1)])
            log_mistake("Lyra", brand["id"], f"Visual drift on beat #{bn + 1}: {item.get('issue', '')}")
            fixed_count += 1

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

    xf = 0.14
    total_dur = sum(durations) - xf * (len(durations) - 1)
    starts, t_cur = [], 0.0
    for d in durations:
        starts.append(t_cur)
        t_cur += d - xf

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
        words = (b.get("caption_line") or b.get("line") or "").split()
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
        "providers": list(set(providers_used)),
        "visual_score": vision["visual_score"],
        "visual_fixes": fixed_count,
    }


def produce_and_publish(brand: dict, config: dict, plan: dict, skip_jitter: bool = False) -> dict:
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
                print(f"[LYRA JITTER] Waiting {delay_s}s for organic publish timing...")
                time.sleep(delay_s)

        platforms = brand.get("platforms", {})
        pub_results = {}
        caption = plan.get("caption", plan["title"])

        pub_results["vault"] = upload_to_github_vault(str(out_mp4), caption, base_title)

        if platforms.get("drive", True):
            folder_id = os.environ.get(brand.get("drive_folder_secret", ""), "") or os.environ.get("DRIVE_FOLDER_DEFAULT", "")
            pub_results["drive"] = upload_to_drive(str(out_mp4), caption, base_title, folder_id)

        prefix = brand.get("secret_prefix", brand["id"].upper())
        if platforms.get("instagram") or platforms.get("facebook"):
            meta_token = os.environ.get(f"{prefix}_META_TOKEN", "") or os.environ.get("META_SYSTEM_USER_TOKEN", "")
            rel = upload_temp_github_release(str(out_mp4), f"tmp-{brand['id']}-{stamp}")
            if rel.get("status") == "ok":
                if platforms.get("instagram"):
                    pub_results["instagram"] = publish_instagram_reel(rel["download_url"], caption, os.environ.get(f"{prefix}_IG_USER_ID", ""), meta_token)
                if platforms.get("facebook"):
                    pub_results["facebook"] = publish_facebook_reel(rel["download_url"], caption, os.environ.get(f"{prefix}_FB_PAGE_ID", ""), meta_token)
                delete_temp_github_release(rel["release_id"], rel["tag_name"])
            else:
                pub_results["meta_hosting"] = rel

        if platforms.get("youtube"):
            pub_results["youtube"] = publish_youtube_short(
                str(out_mp4), plan["title"], caption, plan.get("tags", []),
                os.environ.get("YT_CLIENT_ID", ""), os.environ.get("YT_CLIENT_SECRET", ""),
                os.environ.get(f"{prefix}_YT_REFRESH_TOKEN", "") or os.environ.get("YT_REFRESH_TOKEN", ""),
            )

    return {"render_meta": render_meta, "publish": pub_results}
