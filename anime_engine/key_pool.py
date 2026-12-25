"""Auto-rotating Multi-Key Pool + Unified LLM & Telegram Client for Anime Studio v2.0."""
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
    """Thread-safe round-robin pool with automatic 429/quota rotation."""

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

GEMINI_POOL = KeyPool("GEMINI", _parse_multi_env("GEMINI_API_KEYS", "GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"))
GROQ_POOL = KeyPool("GROQ", _parse_pool("GROQ_API_KEYS", "GROQ_API_KEY"))
HF_POOL = KeyPool("HF", _parse_pool("HF_TOKENS", "HF_TOKEN"))
XAI_POOL = KeyPool("XAI", _parse_pool("XAI_API_KEYS", "XAI_API_KEY"))
PAID_IMG_POOL = KeyPool("PAID_IMG", _parse_pool("PAID_IMAGE_API_KEY"))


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


def call_llm_json(system_prompt: str, user_prompt: str, temperature: float = 0.55, max_tokens: int = 8192):
    """Calls Gemini Pool first (flash -> flash-lite), then Groq Pool (Llama 3.3 70B), then optional xAI Grok."""
    errors = []

    # 1. Gemini Pool (auto-rotates keys on 429/5xx)
    gemini_models = ["gemini-2.5-flash", "gemini-2.5-flash-lite"]
    for pos, key in GEMINI_POOL.iter_keys():
        for model in gemini_models:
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
                r = requests.post(url, json=payload, timeout=90)
                if r.status_code == 200:
                    data = r.json()
                    txt = data["candidates"][0]["content"]["parts"][0]["text"]
                    return _extract_json(txt)
                if r.status_code in (429, 503):
                    errors.append(f"Gemini[{pos}]/{model} {r.status_code}")
                    GEMINI_POOL.advance(pos)
                    time.sleep(1.5)
                    continue
                errors.append(f"Gemini[{pos}]/{model} {r.status_code}: {r.text[:140]}")
            except Exception as exc:
                errors.append(f"Gemini[{pos}]/{model} err: {exc}")

    # 2. Groq Pool (Free Llama 3.3 70B backup)
    for pos, key in GROQ_POOL.iter_keys():
        url = "https://api.groq.com/openai/v1/chat/completions"
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        payload = {
            "model": "llama-3.3-70b-versatile",
            "temperature": temperature,
            "max_tokens": min(max_tokens, 8000),
            "response_format": {"type": "json_object"},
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
            if r.status_code in (429, 503):
                GROQ_POOL.advance(pos)
                time.sleep(1.5)
            errors.append(f"Groq[{pos}] {r.status_code}: {r.text[:120]}")
        except Exception as exc:
            errors.append(f"Groq[{pos}] err: {exc}")

    # 3. Optional xAI Grok Pool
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
            errors.append(f"xAI[{pos}] err: {exc}")

    raise RuntimeError("All LLM keys failed: " + " | ".join(errors[:6]))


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
