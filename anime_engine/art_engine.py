"""AIRA Studio OS v27.2 — Kaliyuga-Grade 2D Dark Manhwa Image Engine (Zero Scanline, Zero 3D Portrait)."""
import os
import io
import time
import base64
import urllib.parse
import requests
import numpy as np
from PIL import Image
from anime_engine.key_pool import HF_POOL, PAID_IMG_POOL, _parse_pool


def _extract_cf_hex_id(s: str) -> str:
    import re
    m = re.search(r"\b([0-9a-fA-F]{32})\b", (s or "").strip())
    return m.group(1).lower() if m else ""


def _load_cf_accounts() -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    def _add(a: str, t: str):
        a = a.strip().strip('"').strip("'")
        t = t.strip().strip('"').strip("'")
        if not a or not t:
            return
        ha, ht = _extract_cf_hex_id(a), _extract_cf_hex_id(t)
        # Auto-heal if user accidentally put token:account_id or pasted a dashboard URL!
        if ha:
            a = ha
        elif ht:
            a, t = ht, a
        if (a, t) not in pairs:
            pairs.append((a, t))

    raw_pool = os.environ.get("CF_ACCOUNTS", "").strip()
    if raw_pool:
        for line in raw_pool.replace(",", "\n").splitlines():
            line = line.strip()
            if ":" in line:
                # Handle optional https://... before splitting if needed
                parts = line.split(":")
                if len(parts) == 2:
                    _add(parts[0], parts[1])
                elif len(parts) > 2:
                    _add(":".join(parts[:-1]), parts[-1])
    single_acc = os.environ.get("CF_ACCOUNT_ID", "").strip()
    single_tok = os.environ.get("CF_API_TOKEN", "").strip()
    if single_acc and single_tok:
        _add(single_acc, single_tok)
    return pairs


_CF_ACCOUNTS = _load_cf_accounts()
_CF_IDX = 0
_CF_EXHAUSTED: set[int] = set()
_CF_DEPRECATED_MODELS: set[str] = set()


MANGA_2D_LOCK = (
    "Flat 2D Japanese anime & Korean manhwa webtoon keyframe, bold black ink outlines, crisp hard-edge cel-shading, "
    "Solo Leveling and Jujutsu Kaisen 2D animation art style, dramatic rim lighting, consistent character face hair and outfit, "
    "STRICTLY NO 3D render, NO CGI, NO semi-realistic airbrush painting, NO smooth 3D skin, NO photorealism, NO text, NO speech bubbles, NO watermarks. "
)
NEGATIVE_2D_MANGA = (
    "3d render, cgi, blender, unreal engine, photorealistic, realistic, semi-realistic painting, "
    "airbrushed, oil painting, smooth 3d skin, doll face, blurry, watermark, text, speech bubble, logo"
)


def _enforce_2d_manga_prompt(prompt: str, simplified: bool = False) -> str:
    p = (prompt or "").strip()
    if simplified:
        # Clean, shorter prompt for retry pass if a provider choked on length or strict keywords
        short = p.replace("blood", "crimson energy").replace("kill", "clash").replace("dead", "fallen")
        return ("2D dark anime manhwa panel, crisp black ink lineart, dramatic lighting, no 3D, no text. " + short)[:480]
    if "NO 3D render" not in p:
        p = MANGA_2D_LOCK + p
    return p[:950]


def _try_paid_gemini_image(prompt: str) -> bytes | None:
    for pos, key in PAID_IMG_POOL.iter_keys():
        url = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict?key={key}"
        payload = {"instances": [{"prompt": prompt}], "parameters": {"sampleCount": 1, "aspectRatio": "1:1"}}
        try:
            r = requests.post(url, json=payload, timeout=75)
            if r.status_code == 200:
                b64 = r.json()["predictions"][0]["bytesBase64Encoded"]
                return base64.b64decode(b64)
            if r.status_code in (429, 503):
                PAID_IMG_POOL.advance(pos)
        except Exception as exc:
            print(f"[Art/PaidImg] err: {exc}")
    return None


def _try_gemini_native_image(prompt: str) -> bytes | None:
    """Free-tier friendly Gemini native image generation fallback using rotated GEMINI_API_KEYS."""
    keys = list(_parse_pool("GEMINI_API_KEYS", "GEMINI_API_KEY"))
    for _extra in ("GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "GEMINI_API_KEY_4", "GEMINI_API_KEY_5"):
        _v = os.environ.get(_extra, "").strip()
        if _v and _v not in keys:
            keys.append(_v)
    if not keys:
        return None
    models = ["gemini-2.5-flash-image", "gemini-2.0-flash-exp-image-generation"]
    payload = {
        "contents": [{"parts": [{"text": f"Generate a 1:1 square image: {prompt}"}]}],
        "generationConfig": {"responseModalities": ["IMAGE"]},
    }
    for model in models:
        for key in keys:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            try:
                r = requests.post(url, json=payload, timeout=65)
                if r.status_code == 200:
                    cands = r.json().get("candidates") or []
                    for c in cands:
                        for part in (c.get("content") or {}).get("parts") or []:
                            inline = part.get("inlineData") or {}
                            b64 = inline.get("data")
                            if b64:
                                return base64.b64decode(b64)
                elif r.status_code in (400, 404):
                    break
            except Exception as exc:
                print(f"[Art/GeminiImg/{model}] err: {exc}")
    return None


def _try_cloudflare_flux(prompt: str, seed: int, steps: int = 4, model_path: str = "@cf/black-forest-labs/flux-1-schnell") -> bytes | None:
    """Primary ₹0 Engine: Multi-account Cloudflare FLUX.1-schnell (auto-skips 429 exhausted accounts & 410 deprecated models)."""
    global _CF_IDX
    if not _CF_ACCOUNTS or model_path in _CF_DEPRECATED_MODELS:
        return None
    n = len(_CF_ACCOUNTS)
    if len(_CF_EXHAUSTED) >= n:
        return None
    for attempt in range(n):
        pos = (_CF_IDX + attempt) % n
        if pos in _CF_EXHAUSTED:
            continue
        acc, tok = _CF_ACCOUNTS[pos]
        url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{model_path}"
        headers = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
        body = {"prompt": prompt, "steps": max(1, min(8, int(steps)))} if "flux" in model_path else {"prompt": prompt, "negative_prompt": NEGATIVE_2D_MANGA}
        try:
            r = requests.post(url, headers=headers, json=body, timeout=65)
            if r.status_code == 200:
                ctype = r.headers.get("content-type", "")
                if ctype.startswith("image"):
                    _CF_IDX = (pos + 1) % n
                    return r.content
                data = r.json()
                b64 = (data.get("result") or {}).get("image")
                if b64:
                    _CF_IDX = (pos + 1) % n
                    return base64.b64decode(b64)
            txt = r.text[:140]
            print(f"[Art/CF[{pos}]] HTTP {r.status_code}: {txt}")
            if r.status_code == 410 or "deprecated" in txt.lower():
                _CF_DEPRECATED_MODELS.add(model_path)
                return None
            if r.status_code in (402, 429) and ("neuron" in txt.lower() or "daily" in txt.lower() or "allocation" in txt.lower() or r.status_code == 402):
                _CF_EXHAUSTED.add(pos)
                _CF_IDX = (pos + 1) % n
                continue
            if r.status_code in (403, 429, 503):
                _CF_IDX = (pos + 1) % n
                time.sleep(1.0)
        except Exception as exc:
            print(f"[Art/CF[{pos}]] err: {exc}")
            time.sleep(0.8)
    return None


def _try_hf_flux(prompt: str, seed: int) -> bytes | None:
    models = [
        "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
        "https://router.huggingface.co/hf-inference/models/stabilityai/stable-diffusion-xl-base-1.0",
    ]
    for pos, token in HF_POOL.iter_keys():
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        payload = {"inputs": prompt, "parameters": {"width": 1024, "height": 1024, "seed": seed}}
        for url in models:
            try:
                r = requests.post(url, headers=headers, json=payload, timeout=70)
                if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                    return r.content
                if r.status_code in (402, 429, 503):
                    HF_POOL.advance(pos)
                    time.sleep(1.2)
                    break
            except Exception as exc:
                print(f"[Art/HF[{pos}]] err: {exc}")
    return None


def _try_pollinations_flux(prompt: str, seed: int, model: str = "flux") -> bytes | None:
    """Zero-cost Pollinations failover with polite backoff so 14/14 panels succeed even when CF neurons hit 0."""
    encoded = urllib.parse.quote(prompt[:700], safe="")
    for attempt in range(3):
        s_try = seed + attempt * 17
        url = f"https://image.pollinations.ai/prompt/{encoded}?width=1024&height=1024&model={model}&seed={s_try}&nologo=true"
        try:
            r = requests.get(url, timeout=80, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            if r.status_code == 200 and len(r.content) > 18000 and r.headers.get("content-type", "").startswith("image"):
                time.sleep(1.2)
                return r.content
            print(f"[Art/Poll/{model}] try {attempt+1} HTTP {r.status_code} len={len(r.content)}")
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(3.0 + attempt * 3.5)
            else:
                break
        except Exception as exc:
            print(f"[Art/Poll/{model}] try {attempt+1} err: {exc}")
            time.sleep(2.5 + attempt * 2.5)
    return None


def _decode_and_validate(raw_bytes: bytes | None):
    """Rejects blank, solid, corrupt, low-contrast, or horizontal-scanline placeholder images."""
    if not raw_bytes or len(raw_bytes) < 18000:
        return None
    try:
        im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        if im.width < 256 or im.height < 256:
            return None
        gray = im.convert("L")
        extrema = gray.getextrema()
        if extrema and (extrema[1] - extrema[0]) < 24:
            return None
        arr = np.array(gray, dtype=np.float32)
        mean_luma = float(np.mean(arr))
        std_luma = float(np.std(arr))
        if mean_luma < 10.0 or mean_luma > 246.0 or std_luma < 14.0:
            return None
        # Reject pure horizontal scanlines (low horizontal gradient vs vertical gradient)
        gx = float(np.mean(np.abs(np.diff(arr, axis=1))))
        if gx < 1.8:
            return None
        if im.size != (1024, 1024):
            im = im.resize((1024, 1024), Image.Resampling.LANCZOS)
        return im
    except Exception:
        return None


def generate_square_panel(prompt: str, out_path: str, seed: int = 424242, accent_rgb: list[int] | None = None, return_provider: bool = False):
    """Generates a verified real 1024x1024 2D anime panel with zero silent scanline fallback."""
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    for retry_idx in range(2):
        cur_seed = seed + (retry_idx * 97)
        cur_prompt = _enforce_2d_manga_prompt(prompt, simplified=(retry_idx == 1))
        providers = [
            ("paid_imagen", lambda s, p=cur_prompt: _try_paid_gemini_image(p)),
            ("cf_flux_s4", lambda s, p=cur_prompt: _try_cloudflare_flux(p, s, steps=4, model_path="@cf/black-forest-labs/flux-1-schnell")),
            ("cf_flux_s6", lambda s, p=cur_prompt: _try_cloudflare_flux(p, s + 13, steps=6, model_path="@cf/black-forest-labs/flux-1-schnell")),
            ("gemini_img", lambda s, p=cur_prompt: _try_gemini_native_image(p)),
            ("hf_flux", lambda s, p=cur_prompt: _try_hf_flux(p, s)),
            ("cf_sdxl_lt", lambda s, p=cur_prompt: _try_cloudflare_flux(p, s, steps=4, model_path="@cf/bytedance/stable-diffusion-xl-lightning")),
            ("pollinations_flux", lambda s, p=cur_prompt: _try_pollinations_flux(p, s, model="flux")),
            ("pollinations_turbo", lambda s, p=cur_prompt: _try_pollinations_flux(p, s + 31, model="turbo")),
        ]
        for pname, fn in providers:
            raw = fn(cur_seed)
            img = _decode_and_validate(raw)
            if img is not None:
                img.save(out_path, format="PNG")
                if os.path.getsize(out_path) >= 18000:
                    return (out_path, pname) if return_provider else out_path
        time.sleep(1.5)

    print(f"[Art] FAILED all 7 real providers for {os.path.basename(out_path)} — NO scanline placeholder written!")
    return (None, "failed") if return_provider else ""
