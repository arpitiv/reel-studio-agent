"""Option A Square Master (1024x1024) Image Engine — Zero Scanline Garbage, Multi-Account CF FLUX + HF + Pollinations."""
import os
import io
import time
import base64
import urllib.parse
import requests
from PIL import Image, ImageDraw
from anime_engine.key_pool import HF_POOL, PAID_IMG_POOL


def _load_cf_accounts() -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    raw_pool = os.environ.get("CF_ACCOUNTS", "").strip()
    if raw_pool:
        for line in raw_pool.replace(",", "\n").splitlines():
            line = line.strip()
            if ":" in line:
                acc, tok = line.split(":", 1)
                acc, tok = acc.strip(), tok.strip()
                if acc and tok:
                    pairs.append((acc, tok))
    single_acc = os.environ.get("CF_ACCOUNT_ID", "").strip()
    single_tok = os.environ.get("CF_API_TOKEN", "").strip()
    if single_acc and single_tok and (single_acc, single_tok) not in pairs:
        pairs.append((single_acc, single_tok))
    return pairs


_CF_ACCOUNTS = _load_cf_accounts()
_CF_IDX = 0


MANGA_2D_LOCK = (
    "2D dark Japanese manga and Korean manhwa panel illustration, crisp black ink lineart, "
    "sharp flat cel-shading, bold graphic contrast, dramatic rim light, "
    "STRICTLY 2D hand-drawn anime art — NO 3D render, NO photorealistic skin, NO CGI, "
    "NO semi-realistic portrait, zero text, zero speech bubbles, zero watermark. "
)


def _enforce_2d_manga_prompt(prompt: str) -> str:
    p = (prompt or "").strip()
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


def _try_cloudflare_flux(prompt: str, seed: int, steps: int = 4) -> bytes | None:
    """Primary ₹0 Engine: Multi-account Cloudflare FLUX.1-schnell (steps=4 saves 2x neurons -> fits 25-30 panels/ep cleanly!)."""
    global _CF_IDX
    if not _CF_ACCOUNTS:
        return None
    n = len(_CF_ACCOUNTS)
    for attempt in range(n):
        pos = (_CF_IDX + attempt) % n
        acc, tok = _CF_ACCOUNTS[pos]
        url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/@cf/black-forest-labs/flux-1-schnell"
        headers = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
        try:
            r = requests.post(
                url,
                headers=headers,
                json={"prompt": prompt, "steps": steps, "seed": seed},
                timeout=65,
            )
            if r.status_code == 200:
                data = r.json()
                b64 = (data.get("result") or {}).get("image")
                if b64:
                    _CF_IDX = (pos + 1) % n
                    return base64.b64decode(b64)
            print(f"[Art/CF[{pos}]] HTTP {r.status_code}: {r.text[:120]}")
            if r.status_code in (402, 403, 429, 503):
                _CF_IDX = (pos + 1) % n
                time.sleep(1.2)
        except Exception as exc:
            print(f"[Art/CF[{pos}]] err: {exc}")
            time.sleep(0.8)
    return None


def _try_hf_flux(prompt: str, seed: int) -> bytes | None:
    models = [
        "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
        "https://api-inference.huggingface.co/models/black-forest-labs/FLUX.1-schnell",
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
    encoded = urllib.parse.quote(prompt[:850], safe="")
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=1024&height=1024&model={model}&seed={seed}&nologo=true"
    try:
        r = requests.get(url, timeout=75, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code == 200 and len(r.content) > 15000 and r.headers.get("content-type", "").startswith("image"):
            return r.content
        print(f"[Art/Poll/{model}] HTTP {r.status_code} len={len(r.content)}")
    except Exception as exc:
        print(f"[Art/Poll/{model}] err: {exc}")
    return None


def _decode_and_validate(raw_bytes: bytes | None):
    if not raw_bytes:
        return None
    try:
        im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        gray = im.convert("L")
        extrema = gray.getextrema()
        if extrema and (extrema[1] - extrema[0]) < 18:
            return None
        hist = gray.histogram()
        total_px = sum(hist) or 1
        mean_luma = sum(i * c for i, c in enumerate(hist)) / total_px
        if mean_luma < 10.0 or mean_luma > 248.0:
            return None
        if im.size != (1024, 1024):
            im = im.resize((1024, 1024), Image.Resampling.LANCZOS)
        return im
    except Exception:
        return None


def generate_square_panel(prompt: str, out_path: str, seed: int = 424242, accent_rgb: list[int] | None = None, return_provider: bool = False):
    """Generates a real 1024x1024 anime panel with zero silent scanline fallback."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    prompt = _enforce_2d_manga_prompt(prompt)
    providers = [
        ("paid_imagen", lambda s: _try_paid_gemini_image(prompt)),
        ("cf_flux_s4", lambda s: _try_cloudflare_flux(prompt, s, steps=4)),
        ("hf_flux", lambda s: _try_hf_flux(prompt, s)),
        ("pollinations_flux", lambda s: _try_pollinations_flux(prompt, s, model="flux")),
        ("pollinations_turbo", lambda s: _try_pollinations_flux(prompt, s, model="turbo")),
    ]
    for retry_idx in range(2):
        cur_seed = seed + (retry_idx * 97)
        for pname, fn in providers:
            raw = fn(cur_seed)
            img = _decode_and_validate(raw)
            if img is not None:
                img.save(out_path, format="PNG")
                return (out_path, pname) if return_provider else out_path
        time.sleep(1.5)

    print(f"[Art] FAILED all real providers for {os.path.basename(out_path)} — NO scanline placeholder written!")
    return (None, "failed") if return_provider else ""
