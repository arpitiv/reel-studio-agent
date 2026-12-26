"""Auto-rotating Multi-Key Pool + Future-Proof Live Auto-Discovery LLM & Telegram Client (AIRA Studio OS v25.0)."""
import os
import json
import time
import re
import requests


def _parse_pool(env_name: str, fallback_env: str = "") -> list[str]:
    raw = os.environ.get(env_name, "") or (os.environ.get(fallback_env, "") if fallback_env else "")
    parts = [p.strip() for p in re.split(r"[,;\n]+", raw) if p.strip()]
    seen, out = set(), []
    for p in parts:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


class KeyPool:
    """Round-robin key pool with automatic 429/quota rotation."""

    def __init__(self, name: str, keys: list[str]):
        self.name = name
        self.keys = keys
        self.idx = 0

    def has_keys(self) -> bool:
        return len(self.keys) > 0

    def iter_keys(self):
        if not self.keys:
            return
        n = len(self.keys)
        start = self.idx % n
        for offset in range(n):
            pos = (start + offset) % n
            yield pos, self.keys[pos]

    def advance(self, failed_pos: int):
        if self.keys:
            self.idx = (failed_pos + 1) % len(self.keys)


def _parse_multi_env(*names: str) -> list[str]:
    seen, out = set(), []
    for n in names:
        raw = os.environ.get(n, "")
        for p in re.split(r"[,;\n]+", raw):
            p = p.strip()
            if p and p not in seen:
                seen.add(p)
                out.append(p)
    return out


GEMINI_POOL = KeyPool(
    "GEMINI",
    _parse_multi_env(
        "GEMINI_API_KEYS",
        "GEMINI_API_KEY",
        "GEMINI_API_KEY_2",
        "GEMINI_API_KEY_3",
        "GEMINI_API_KEY_4",
        "GEMINI_API_KEY_5",
    ),
)
GROQ_POOL = KeyPool("GROQ", _parse_pool("GROQ_API_KEYS", "GROQ_API_KEY"))
HF_POOL = KeyPool("HF", _parse_pool("HF_TOKENS", "HF_TOKEN"))
XAI_POOL = KeyPool("XAI", _parse_pool("XAI_API_KEYS", "XAI_API_KEY"))
PAID_IMG_POOL = KeyPool("PAID_IMG", _parse_pool("PAID_IMAGE_API_KEY"))

_LIVE_GEMINI_CACHE: list[str] = []
_LIVE_GROQ_CACHE: list[str] = []


def _extract_json(text: str):
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z0-9_-]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text).strip()
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"(\{[\s\S]*\}|\[[\s\S]*\])", text)
        if m:
            return json.loads(m.group(1))
        raise


def _discover_live_gemini_models(api_key: str) -> list[str]:
    """Query Gemini /v1beta/models so retired model IDs never break anime planning or scripts."""
    global _LIVE_GEMINI_CACHE
    if _LIVE_GEMINI_CACHE:
        return _LIVE_GEMINI_CACHE
    skip_toks = ("tts", "image", "audio", "live", "embedding", "aqa", "imagen", "veo", "vision", "robotics", "computer-use", "pro", "thinking", "ultra", "exp", "preview-03", "preview-04")
    try:
        r = requests.get(
            f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}",
            timeout=15,
        )
        if r.status_code == 200:
            found = []
            for item in (r.json().get("models") or []):
                methods = item.get("supportedGenerationMethods") or []
                if "generateContent" not in methods:
                    continue
                name = str(item.get("name", "")).replace("models/", "").strip()
                low = name.lower()
                if low.startswith("gemini-") and not any(t in low for t in skip_toks):
                    found.append(name)
            found.sort(
                key=lambda x: (
                    "gemini-4" in x,
                    "gemini-3" in x,
                    "gemini-2.5" in x,
                    "hydrogen" in x or "flash" in x,
                    "lite" in x,
                ),
                reverse=True,
            )
            if found:
                _LIVE_GEMINI_CACHE = found[:8]
                print(f"[KeyPool] Auto-discovered live Gemini models: {_LIVE_GEMINI_CACHE[:5]}")
                return _LIVE_GEMINI_CACHE
    except Exception as exc:
        print(f"[KeyPool] Gemini model discovery warn: {exc}")
    return []


def _discover_live_groq_models(api_key: str) -> list[str]:
    """Query Groq /openai/v1/models so deprecated llama IDs never break fallback."""
    global _LIVE_GROQ_CACHE
    if _LIVE_GROQ_CACHE:
        return _LIVE_GROQ_CACHE
    preferred = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b", "llama-3.3-70b-versatile"]
    skip_toks = ("whisper", "guard", "tts", "audio", "vision", "prompt-guard", "orpheus")
    try:
        r = requests.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=15,
        )
        if r.status_code == 200:
            live = [str(m.get("id", "")).strip() for m in (r.json().get("data") or [])]
            live = [m for m in live if m and not any(t in m.lower() for t in skip_toks)]
            ordered = [m for m in preferred if m in live] + [m for m in live if m not in preferred]
            if ordered:
                _LIVE_GROQ_CACHE = ordered[:6]
                print(f"[KeyPool] Auto-discovered live Groq models: {_LIVE_GROQ_CACHE[:4]}")
                return _LIVE_GROQ_CACHE
    except Exception as exc:
        print(f"[KeyPool] Groq model discovery warn: {exc}")
    return preferred[:3]


def _call_cf_workers_ai_json(system_prompt: str, user_prompt: str, temperature: float = 0.55):
    """3rd-tier ₹0 fallback: Cloudflare Workers AI Llama-3.3-70B."""
    accounts = []
    raw_pool = os.environ.get("CF_ACCOUNTS", "").strip()
    if raw_pool:
        for line in re.split(r"[\n,;]+", raw_pool):
            line = line.strip()
            if ":" in line:
                a, t = line.split(":", 1)
                if a.strip() and t.strip():
                    accounts.append((a.strip(), t.strip()))
    sa, st = os.environ.get("CF_ACCOUNT_ID", "").strip(), os.environ.get("CF_API_TOKEN", "").strip()
    if sa and st and (sa, st) not in accounts:
        accounts.append((sa, st))
    for acc, tok in accounts:
        url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/@cf/meta/llama-3.3-70b-instruct-fp8-fast"
        payload = {
            "temperature": temperature,
            "max_tokens": 4096,
            "messages": [
                {"role": "system", "content": system_prompt + "\nReturn ONLY strict valid JSON."},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            r = requests.post(url, headers={"Authorization": f"Bearer {tok}"}, json=payload, timeout=45)
            if r.status_code == 200:
                res = r.json().get("result") or {}
                txt = res.get("response") or ""
                if isinstance(txt, dict):
                    return txt
                if txt:
                    return _extract_json(str(txt))
        except Exception:
            continue
    return None


def call_llm_json(system_prompt: str, user_prompt: str, temperature: float = 0.55, max_tokens: int = 8192):
    """Calls Gemini Pool (live models + auto-discovery), then Groq Pool (live auto-discovery), then Cloudflare Workers AI, then optional xAI."""
    errors = []

    # 1. Gemini Pool (Dec 2026 live models first, then live /models auto-discovery)
    base_models = ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite", "gemini-4-neon", "gemini-2.5-flash"]
    discovered = []
    if GEMINI_POOL.has_keys():
        first_key = GEMINI_POOL.keys[GEMINI_POOL.idx % len(GEMINI_POOL.keys)]
        discovered = _discover_live_gemini_models(first_key)
    gemini_models = []
    for m in discovered + base_models:
        if m and m not in gemini_models:
            gemini_models.append(m)

    for model in gemini_models[:3]:
        for pos, key in GEMINI_POOL.iter_keys():
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={key}"
            payload = {
                "system_instruction": {"parts": [{"text": system_prompt}]},
                "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                "generationConfig": {
                    "temperature": temperature,
                    "maxOutputTokens": max_tokens,
                    "responseMimeType": "application/json",
                },
            }
            try:
                r = requests.post(url, json=payload, timeout=45)
                if r.status_code == 200:
                    data = r.json()
                    txt = data["candidates"][0]["content"]["parts"][0]["text"]
                    return _extract_json(txt)
                if r.status_code == 404:
                    errors.append(f"Gemini/{model} 404")
                    break  # model unavailable — move to next model immediately
                if r.status_code in (429, 503):
                    errors.append(f"Gemini[{pos}]/{model} {r.status_code}")
                    GEMINI_POOL.advance(pos)
                    time.sleep(0.6)
                    continue
                errors.append(f"Gemini[{pos}]/{model} {r.status_code}: {r.text[:120]}")
            except Exception as exc:
                errors.append(f"Gemini[{pos}]/{model} err: {str(exc)[:80]}")

    # 2. Groq Pool (Live auto-discovered free models)
    for pos, key in GROQ_POOL.iter_keys():
        groq_models = _discover_live_groq_models(key)
        for gm in groq_models[:4]:
            url = "https://api.groq.com/openai/v1/chat/completions"
            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
            payload = {
                "model": gm,
                "temperature": temperature,
                "max_tokens": min(max_tokens, 8000),
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system_prompt + "\nReturn ONLY valid JSON."},
                    {"role": "user", "content": user_prompt},
                ],
            }
            try:
                r = requests.post(url, headers=headers, json=payload, timeout=45)
                if r.status_code == 200:
                    txt = r.json()["choices"][0]["message"]["content"]
                    return _extract_json(txt)
                if r.status_code in (429, 503):
                    GROQ_POOL.advance(pos)
                    time.sleep(0.6)
                errors.append(f"Groq[{pos}]/{gm} {r.status_code}: {r.text[:100]}")
            except Exception as exc:
                errors.append(f"Groq[{pos}]/{gm} err: {str(exc)[:80]}")

    # 3. Cloudflare Workers AI Free Fallback
    cf_res = _call_cf_workers_ai_json(system_prompt, user_prompt, temperature=temperature)
    if cf_res is not None:
        print("[KeyPool] Completed cleanly via Cloudflare Workers AI fallback!")
        return cf_res

    # 4. Optional xAI Grok Pool
    for pos, key in XAI_POOL.iter_keys():
        url = "https://api.x.ai/v1/chat/completions"
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        payload = {
            "model": "grok-2-latest",
            "temperature": temperature,
            "messages": [
                {"role": "system", "content": system_prompt + "\nReturn ONLY valid JSON."},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=90)
            if r.status_code == 200:
                txt = r.json()["choices"][0]["message"]["content"]
                return _extract_json(txt)
            errors.append(f"xAI[{pos}] {r.status_code}")
        except Exception as exc:
            errors.append(f"xAI[{pos}] err: {str(exc)[:80]}")

    raise RuntimeError("All LLM keys failed: " + " | ".join(errors[:8]))


def send_telegram_message(text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        print("[Telegram] Skipped (TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not configured).")
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        r = requests.post(
            url,
            json={"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": False},
            timeout=20,
        )
        print(f"[Telegram] status={r.status_code}")
        return r.status_code == 200
    except Exception as exc:
        print(f"[Telegram] Error: {exc}")
        return False
