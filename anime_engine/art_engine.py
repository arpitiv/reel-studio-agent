"""Option A Square Master (1024x1024) Image Engine with Multi-Account Cloudflare FLUX Pool & Character Seed Lock."""
import os
import io
import time
import base64
import urllib.parse
import requests
from PIL import Image, ImageDraw
from anime_engine.key_pool import HF_POOL, PAID_IMG_POOL


def _load_cf_accounts() -> list[tuple[str, str]]:
    """Loads multi-account Cloudflare pairs from CF_ACCOUNTS (account_id:api_token per line) + single CF_ACCOUNT_ID/CF_API_TOKEN."""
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


def _try_paid_gemini_image(prompt: str) -> bytes | None:
    """Optional paid/billing-enabled Gemini Imagen key if user adds one later."""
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


def _try_cloudflare_flux(prompt: str, seed: int) -> bytes | None:
    """Primary ₹0 High-Quality Engine: Rotates across all configured Cloudflare Workers AI accounts (FLUX.1-schnell, max steps=8)."""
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
                json={"prompt": prompt, "steps": 8, "seed": seed},
                timeout=90,
            )
            if r.status_code == 200:
                data = r.json()
                if data.get("result", {}).get("image"):
                    _CF_IDX = (pos + 1) % n  # Round-robin across accounts to spread daily 10k neurons evenly
                    return base64.b64decode(data["result"]["image"])
            print(f"[Art/CF[{pos}]] HTTP {r.status_code}, rotating to next Cloudflare account...")
            if r.status_code in (402, 403, 429, 503):
                _CF_IDX = (pos + 1) % n
                time.sleep(1.0)
        except Exception as exc:
            print(f"[Art/CF[{pos}]] err: {exc}")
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
                r = requests.post(url, headers=headers, json=payload, timeout=90)
                if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                    return r.content
                if r.status_code in (402, 429, 503):
                    HF_POOL.advance(pos)
                    time.sleep(1.5)
                    break
            except Exception as exc:
                print(f"[Art/HF[{pos}]] err: {exc}")
    return None


def _try_pollinations_flux(prompt: str, seed: int) -> bytes | None:
    encoded = urllib.parse.quote(prompt[:900], safe="")
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=1024&height=1024&model=flux&seed={seed}&nologo=true"
    try:
        r = requests.get(url, timeout=95)
        if r.status_code == 200 and len(r.content) > 12000:
            return r.content
    except Exception as exc:
        print(f"[Art/Pollinations] err: {exc}")
    return None


def _stylized_fallback(out_path: str, accent_rgb: list[int]):
    img = Image.new("RGB", (1024, 1024), (10, 12, 18))
    draw = ImageDraw.Draw(img)
    r, g, b = accent_rgb
    for y in range(0, 1024, 6):
        alpha = max(0.0, 1.0 - abs(y - 512) / 512.0) * 0.35
        col = (int(10 + r * alpha), int(12 + g * alpha), int(18 + b * alpha))
        draw.line([(0, y), (1024, y)], fill=col, width=4)
    img.save(out_path)


def generate_square_panel(prompt: str, out_path: str, seed: int = 424242, accent_rgb: list[int] | None = None) -> str:
    """Generates a 1024x1024 Option A Square Master panel: Paid -> Cloudflare Multi-Account FLUX (steps=8) -> HF -> Pollinations."""
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    accent = accent_rgb or [235, 45, 75]

    def _decode_and_validate(raw_bytes: bytes | None):
        if not raw_bytes:
            return None
        try:
            im = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
            gray = im.convert("L")
            extrema = gray.getextrema()
            if extrema and (extrema[1] - extrema[0]) < 16:
                print("[Art] Rejected flat/corrupt panel, retrying with fresh seed...")
                return None
            hist = gray.histogram()
            total_px = sum(hist) or 1
            mean_luma = sum(i * c for i, c in enumerate(hist)) / total_px
            if mean_luma < 10.0 or mean_luma > 248.0:
                print(f"[Art] Rejected extreme exposure panel (luma={mean_luma:.1f}), retrying...")
                return None
            if im.size != (1024, 1024):
                im = im.resize((1024, 1024), Image.Resampling.LANCZOS)
            return im
        except Exception as exc:
            print(f"[Art] Decode err: {exc}")
            return None

    for retry_idx in range(2):
        cur_seed = seed + (retry_idx * 77)
        raw = (
            _try_paid_gemini_image(prompt)
            or _try_cloudflare_flux(prompt, cur_seed)
            or _try_hf_flux(prompt, cur_seed)
            or _try_pollinations_flux(prompt, cur_seed)
        )
        img = _decode_and_validate(raw)
        if img is not None:
            img.save(out_path, format="PNG")
            return out_path

    print(f"[Art] Using stylized fallback for {os.path.basename(out_path)}")
    _stylized_fallback(out_path, accent)
    return out_path
