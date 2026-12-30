"""AIRA Studio OS v29.0 — Kaliyuga 2099 9:16 Full-Bleed Dark Anime Cinema Engine (Zero White Portraits, Zero 3D)."""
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


KALIYUGA_CINEMA_LOCK = (
    "MAPPA / Ufotable dark cel-shaded anime key-art, razor-sharp black ink lineart, dramatic cyan/amber volumetric rim lighting, "
    "cinematic 9:16 vertical framing, rich dark atmospheric environment with dynamic rain or energy sparks, "
    "STRICTLY NO random bald men, NO unlisted characters, NO baked-in text, NO letters, NO signage, NO pocket watches, NO logos, "
    "NO plain white studio background, NO 3D render, NO CGI, NO photorealism, NO speech bubbles, NO borders, NO watermarks, strictly no text, no letters, no words, no signs, no typography, no logo. "
)
MANGA_2D_LOCK = KALIYUGA_CINEMA_LOCK
NEGATIVE_2D_MANGA = (
    "bald man, unlisted random character, shipping container text, pocket watch, signage, letters, numbers, "
    "plain white background, grey background, studio portrait, headshot staring at camera, "
    "3d render, cgi, blender, unreal engine, photorealistic, realistic, semi-realistic painting, "
    "airbrushed, oil painting, smooth 3d skin, doll face, blurry, watermark, text, speech bubble, logo, white border, split panel"
)


def _enforce_2d_manga_prompt(prompt: str, simplified: bool = False) -> str:
    p = (prompt or "").strip()
    # Strip any legacy portrait/1:1 cues that cause headshots
    p = p.replace("1:1 square", "9:16 vertical full-bleed cinema scene").replace("close-up portrait", "dramatic medium action shot")
    if simplified:
        short = p.replace("blood", "crimson energy").replace("kill", "clash").replace("dead", "fallen")
        return (
            "Full-bleed 9:16 vertical dark Japanese action anime movie scene, crisp black ink lineart, "
            "rich dark rainy neon environment, dramatic lighting, no white background, no 3D, strictly no text, no letters, no words, no signs, no watermark, no typography. " + short
        )[:520]
    if "NO plain white or grey studio background" not in p:
        p = KALIYUGA_CINEMA_LOCK + p
    return p[:960]


def _try_paid_gemini_image(prompt: str) -> bytes | None:
    for pos, key in PAID_IMG_POOL.iter_keys():
        url = f"https://generativelanguage.googleapis.com/v1beta/models/imagen-3.0-generate-002:predict?key={key}"
        payload = {"instances": [{"prompt": prompt}], "parameters": {"sampleCount": 1, "aspectRatio": "9:16"}}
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
    """Free-tier friendly Gemini native 9:16 image generation using rotated GEMINI_API_KEYS."""
    keys = list(_parse_pool("GEMINI_API_KEYS", "GEMINI_API_KEY"))
    for _extra in ("GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "GEMINI_API_KEY_4", "GEMINI_API_KEY_5"):
        _v = os.environ.get(_extra, "").strip()
        if _v and _v not in keys:
            keys.append(_v)
    if not keys:
        return None
    models = ["gemini-2.5-flash-image", "gemini-2.0-flash-exp-image-generation"]
    payload = {
        "contents": [{"parts": [{"text": f"Generate a full-bleed 9:16 vertical dark anime cinema frame: {prompt}"}]}],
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


def _try_cloudflare_flux(prompt: str, seed: int, steps: int = 8, model_path: str = "@cf/black-forest-labs/flux-1-schnell") -> bytes | None:
    """Primary ₹0 Engine: Multi-account Cloudflare FLUX.1-schnell at max steps=8 (safe payload, zero HTTP 400)."""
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
        body = (
            {"prompt": prompt, "steps": max(1, min(8, int(steps)))}
            if "flux" in model_path
            else {"prompt": prompt, "negative_prompt": NEGATIVE_2D_MANGA}
        )
        try:
            r = requests.post(url, headers=headers, json=body, timeout=75)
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
        payload = {"inputs": prompt, "parameters": {"width": 768, "height": 1344, "seed": seed}}
        for url in models:
            try:
                r = requests.post(url, headers=headers, json=payload, timeout=75)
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
    """Zero-cost native 9:16 Pollinations FLUX failover."""
    encoded = urllib.parse.quote(prompt[:720], safe="")
    for attempt in range(3):
        s_try = seed + attempt * 17
        url = f"https://image.pollinations.ai/prompt/{encoded}?width=768&height=1344&model={model}&seed={s_try}&nologo=true"
        try:
            r = requests.get(url, timeout=80, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            if r.status_code == 200 and len(r.content) > 18000 and r.headers.get("content-type", "").startswith("image"):
                time.sleep(1.2)
                return r.content
            print(f"[Art/Poll/{model}] try {attempt+1} HTTP {r.status_code} len={len(r.content)}")
            if r.status_code == 402:
                break
            if r.status_code in (429, 500, 502, 503, 504):
                time.sleep(3.0 + attempt * 3.5)
            else:
                break
        except Exception as exc:
            print(f"[Art/Poll/{model}] try {attempt+1} err: {exc}")
            time.sleep(2.5 + attempt * 2.5)
    return None


def _decode_and_validate(raw_bytes: bytes | None):
    """v29.0 Gate: Rejects blank, corrupt, scanline, AND plain white/light-grey studio headshot backgrounds. Preserves 9:16 aspect ratio!"""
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
        if mean_luma < 10.0 or mean_luma > 238.0 or std_luma < 15.0:
            return None
        # Reject pure horizontal scanlines
        gx = float(np.mean(np.abs(np.diff(arr, axis=1))))
        if gx < 1.8:
            return None
        # v29.0 PLAIN WHITE / STUDIO BACKGROUND REJECTOR (checks top/left/right border bands)
        h, w = arr.shape
        bw = max(8, int(w * 0.08))
        bh = max(8, int(h * 0.08))
        borders = np.concatenate([
            arr[:bh, :].ravel(),
            arr[:, :bw].ravel(),
            arr[:, -bw:].ravel(),
        ])
        bright_frac = float(np.mean(borders > 218.0))
        border_std = float(np.std(borders))
        if bright_frac > 0.45 and border_std < 30.0:
            print(f"[Art v29.0] Rejected plain white/grey studio portrait (bright_border={bright_frac:.2f}, std={border_std:.1f})")
            return None
        # Preserve native 9:16 vertical aspect ratio (do NOT squash into 1024x1024!)
        if im.height > im.width * 1.3:
            if im.size != (768, 1344):
                im = im.resize((768, 1344), Image.Resampling.LANCZOS)
        else:
            if im.size != (1024, 1024):
                im = im.resize((1024, 1024), Image.Resampling.LANCZOS)
        return im
    except Exception:
        return None


# V32_CHECKPOINT_CACHE: Zero-Waste Panel Resume + Quota Circuit-Breaker
_CF_PANELS_THIS_RUN = 0
_MAX_CF_PANELS_PER_RUN = int(os.environ.get("MAX_CF_PANELS_PER_RUN", "24"))


def generate_square_panel(prompt: str, out_path: str, seed: int = 424242, accent_rgb: list[int] | None = None, return_provider: bool = False):
    """Generates a verified Kaliyuga-grade dark cinema anime frame (9:16 native preferred, CF FLUX steps=8, zero white portraits)."""
    # v32.0 Zero-Waste Checkpoint: reuse valid cached panel on disk without spending Cloudflare tokens
    if out_path and os.path.exists(out_path) and os.path.getsize(out_path) > 4096:
        print(f"[Art v32.0 CACHE HIT] Reusing {os.path.basename(out_path)} (0 CF tokens spent)")
        return (out_path, "checkpoint_cache") if locals().get("return_provider", False) else out_path
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    for retry_idx in range(2):
        cur_seed = seed + (retry_idx * 97)
        cur_prompt = _enforce_2d_manga_prompt(prompt, simplified=(retry_idx == 1))
        # v30.3 2x CF QUOTA LOCK: FLUX.1-schnell native steps=4 (50% fewer neurons = ~2x daily episodes across 3 CF accounts!)
        providers = [
            ("paid_imagen_9x16", lambda s, p=cur_prompt: _try_paid_gemini_image(p)),
            ("cf_flux_s4", lambda s, p=cur_prompt: _try_cloudflare_flux(p, s, steps=4, model_path="@cf/black-forest-labs/flux-1-schnell")),
            ("gemini_img_9x16", lambda s, p=cur_prompt: _try_gemini_native_image(p)),
            ("hf_flux_9x16", lambda s, p=cur_prompt: _try_hf_flux(p, s)),
            ("cf_sdxl_lt", lambda s, p=cur_prompt: _try_cloudflare_flux(p, s, steps=4, model_path="@cf/bytedance/stable-diffusion-xl-lightning")),
            ("cf_dreamshaper", lambda s, p=cur_prompt: _try_cloudflare_flux(p, s, steps=4, model_path="@cf/lykon/dreamshaper-8-lcm")),
            ("pollinations_turbo_9x16", lambda s, p=cur_prompt: _try_pollinations_flux(p, s, model="turbo")),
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
