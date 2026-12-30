#!/usr/bin/env python3
"""
AIRA Studio OS v34.1 — Permanent 6-Provider ₹0 LLM Failover Router + Multi-Key Rotation
=======================================================================================
Zero-dependency Python router inspired by:
  - 0xzr/freellmpool (provider pooling & daily usage tracking)
  - shihabshahrier/freelm (cooldown + smart failover on 429/5xx/timeout)
  - dklymentiev/free-llm-api-stack (single providers.json source of truth)

100% Permanent Zero-Card Free Tier Chain:
  1. NVIDIA NIM (NVIDIA_API_KEY) — 40 RPM free
  2. Groq (GROQ_API_KEY + GROQ_API_KEY_2 + GROQ_API_KEYS rotation) — openai/gpt-oss-120b
  3. Google Gemini (GEMINI_API_KEY.._5 + GEMINI_API_KEYS rotation)
  4. OpenRouter Free (OPENROUTER_API_KEY) — 200 RPD :free models
  5. GitHub Models (built-in GITHUB_TOKEN) — 150 RPD Low / 50 RPD High free
  6. Cloudflare Workers AI (CF_ACCOUNT_ID + CF_API_TOKEN) — 10K Neurons/day free
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT_DIR / "config" / "llm_providers.json"
DEFAULT_STATE_PATH = ROOT_DIR / "data" / "llm_usage_state.json"


def _utc_today() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")


class LLMFailoverRouter:
    def __init__(
        self,
        config_path: Path | str = DEFAULT_CONFIG_PATH,
        state_path: Path | str = DEFAULT_STATE_PATH,
        cooldown_s: int = 90,
        transport: Optional[Callable[[str, Dict[str, str], Dict[str, Any], int], Tuple[int, str]]] = None,
    ) -> None:
        self.config_path = Path(config_path)
        self.state_path = Path(state_path)
        self.cooldown_s = cooldown_s
        self.transport = transport or self._default_http_post
        self.config = self._load_json(self.config_path, {})
        self.state = self._load_state()
        self.alerts: List[Dict[str, Any]] = []

    @staticmethod
    def _load_json(path: Path, default: Any) -> Any:
        if not path.exists():
            return default
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return default

    def _load_state(self) -> Dict[str, Any]:
        today = _utc_today()
        raw = self._load_json(self.state_path, {})
        if raw.get("date") != today:
            return {
                "date": today,
                "tokens_used": {},
                "requests_ok": {},
                "requests_fail": {},
                "consecutive_fails": {},
                "cooldown_until": {},
                "major_alerts_sent": [],
            }
        return raw

    def _save_state(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps(self.state, indent=2), encoding="utf-8")

    @staticmethod
    def _default_http_post(
        url: str, headers: Dict[str, str], payload: Dict[str, Any], timeout_s: int
    ) -> Tuple[int, str]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                return int(resp.status), resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace") if exc.fp else str(exc)
            return int(exc.code), body
        except Exception as exc:
            return 599, str(exc)

    def _emit_watchdog_alert(self, alert_key: str, reason: str, provider: str) -> Dict[str, Any]:
        alert = {
            "severity": "MAJOR_ALERT",
            "alert_key": alert_key,
            "provider": provider,
            "reason": reason,
            "action_required": "Notify Telegram #alerts-major & trigger Sensei free-LLM repo scout",
            "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        }
        if alert_key not in self.state.get("major_alerts_sent", []):
            self.state.setdefault("major_alerts_sent", []).append(alert_key)
            self.alerts.append(alert)
            self._save_state()
        return alert

    def _check_watchdog(self, provider_id: str) -> None:
        wd = self.config.get("watchdog", {})
        primary = wd.get("primary_provider", "nvidia_nim")
        if provider_id != primary:
            return
        budget = int(wd.get("daily_token_budget", 0))
        warn_pct = float(wd.get("warn_threshold_pct", 85))
        fail_limit = int(wd.get("consecutive_fail_alert", 3))

        used = int(self.state["tokens_used"].get(provider_id, 0))
        fails = int(self.state["consecutive_fails"].get(provider_id, 0))

        if budget > 0 and (used / budget) * 100.0 >= warn_pct:
            self._emit_watchdog_alert(
                f"{provider_id}_quota_warn_{self.state['date']}",
                f"{provider_id} reached {used:,}/{budget:,} tokens ({used/budget*100:.1f}%)",
                provider_id,
            )
        if fails >= fail_limit:
            self._emit_watchdog_alert(
                f"{provider_id}_down_{self.state['date']}",
                f"{provider_id} failed {fails} consecutive times — auto-switched to backup pool",
                provider_id,
            )

    @staticmethod
    def _estimate_tokens(messages: List[Dict[str, str]], reply_text: str) -> int:
        prompt_chars = sum(len(str(m.get("content", ""))) for m in messages)
        return max(1, (prompt_chars + len(reply_text)) // 4)

    @staticmethod
    def _resolve_keys(cfg: Dict[str, Any], environ: Dict[str, str]) -> List[str]:
        """Collect all unique non-empty API keys from env_keys (including comma-separated lists)."""
        raw_names: List[str] = []
        if isinstance(cfg.get("env_keys"), list):
            raw_names.extend(str(k) for k in cfg["env_keys"] if k)
        if cfg.get("env_key") and cfg["env_key"] not in raw_names:
            raw_names.insert(0, str(cfg["env_key"]))
        keys: List[str] = []
        for name in raw_names:
            val = str(environ.get(name, "")).strip()
            if not val:
                continue
            for part in val.split(","):
                k = part.strip()
                if k and k not in keys:
                    keys.append(k)
        return keys

    def _build_request(
        self,
        cfg: Dict[str, Any],
        api_key: str,
        model: str,
        messages: List[Dict[str, str]],
        max_tokens: int,
        temperature: float,
        account_id: str = "",
    ) -> Tuple[str, Dict[str, str], Dict[str, Any]]:
        api_fmt = cfg.get("api_format", "openai")
        base_url = str(cfg["base_url"]).rstrip("/")
        if "{account_id}" in base_url:
            base_url = base_url.replace("{account_id}", account_id)

        if api_fmt == "gemini":
            url = f"{base_url}/models/{model}:generateContent?key={api_key}"
            contents = []
            for m in messages:
                role = "model" if m.get("role") == "assistant" else "user"
                contents.append({"role": role, "parts": [{"text": str(m.get("content", ""))}]})
            headers = {"Content-Type": "application/json"}
            payload = {
                "contents": contents,
                "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature},
            }
            return url, headers, payload

        url = f"{base_url}/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "User-Agent": "AIRA-Studio-OS/34.1",
        }
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        return url, headers, payload

    @staticmethod
    def _parse_reply(api_fmt: str, body: str) -> Tuple[str, Optional[int]]:
        data = json.loads(body)
        if api_fmt == "gemini":
            cands = data.get("candidates") or []
            text = cands[0]["content"]["parts"][0]["text"]
            usage = data.get("usageMetadata", {})
            tokens = usage.get("totalTokenCount")
            return text, int(tokens) if tokens else None
        text = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {})
        tokens = usage.get("total_tokens")
        return text, int(tokens) if tokens else None

    def chat(
        self,
        messages: List[Dict[str, str]],
        order: Optional[List[str]] = None,
        max_tokens: int = 1200,
        temperature: float = 0.7,
        env: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Try providers (and each rotated key per provider) with silent 429/5xx/timeout failover."""
        environ = env if env is not None else os.environ
        providers = self.config.get("providers", {})
        chain = order or self.config.get("default_order", list(providers.keys()))
        now = time.time()
        errors: List[Dict[str, Any]] = []

        for pid in chain:
            cfg = providers.get(pid)
            if not cfg:
                continue

            account_id = ""
            if cfg.get("account_id_env"):
                account_id = str(environ.get(cfg["account_id_env"], "")).strip()
                if not account_id:
                    errors.append({"provider": pid, "reason": f"missing_{cfg['account_id_env']}"})
                    continue

            keys = self._resolve_keys(cfg, environ)
            if not keys:
                errors.append({"provider": pid, "reason": "missing_key"})
                continue

            cd_until = float(self.state["cooldown_until"].get(pid, 0))
            if cd_until > now:
                errors.append({"provider": pid, "reason": "cooldown", "retry_in_s": round(cd_until - now, 1)})
                continue

            model = (cfg.get("models") or [""])[0]
            timeout_s = int(cfg.get("timeout_s", 25))
            provider_failed_all_keys = True
            last_status = 500

            for key_idx, api_key in enumerate(keys, start=1):
                url, headers, payload = self._build_request(
                    cfg, api_key, model, messages, max_tokens, temperature, account_id=account_id
                )
                status, body = self.transport(url, headers, payload, timeout_s)

                if status == 200:
                    try:
                        reply, reported_tokens = self._parse_reply(cfg.get("api_format", "openai"), body)
                        used = reported_tokens if reported_tokens is not None else self._estimate_tokens(messages, reply)
                        self.state["tokens_used"][pid] = int(self.state["tokens_used"].get(pid, 0)) + used
                        self.state["requests_ok"][pid] = int(self.state["requests_ok"].get(pid, 0)) + 1
                        self.state["consecutive_fails"][pid] = 0
                        self.state["cooldown_until"].pop(pid, None)
                        self._check_watchdog(pid)
                        self._save_state()
                        return {
                            "ok": True,
                            "provider": pid,
                            "key_slot": key_idx,
                            "model": model,
                            "content": reply,
                            "tokens_used": used,
                            "failover_chain_errors": errors,
                            "alerts": list(self.alerts),
                        }
                    except Exception as exc:
                        status, body = 502, f"parse_error: {exc}"

                last_status = status
                errors.append({"provider": pid, "key_slot": key_idx, "status": status, "reason": body[:180]})

            if provider_failed_all_keys:
                self.state["requests_fail"][pid] = int(self.state["requests_fail"].get(pid, 0)) + 1
                self.state["consecutive_fails"][pid] = int(self.state["consecutive_fails"].get(pid, 0)) + 1
                mult = 2 if last_status == 429 else 1
                self.state["cooldown_until"][pid] = now + (self.cooldown_s * mult)
                self._check_watchdog(pid)
                self._save_state()

        # All providers exhausted -> emit total exhaustion MAJOR_ALERT
        alert = self._emit_watchdog_alert(
            f"all_providers_exhausted_{self.state['date']}",
            f"All {len(chain)} permanent free LLM providers failed or lacked keys.",
            "ALL",
        )
        return {
            "ok": False,
            "provider": None,
            "content": "",
            "errors": errors,
            "major_alert": alert,
        }

    def get_usage_report(self) -> Dict[str, Any]:
        wd = self.config.get("watchdog", {})
        primary = wd.get("primary_provider", "nvidia_nim")
        budget = int(wd.get("daily_token_budget", 0))
        used_primary = int(self.state["tokens_used"].get(primary, 0))
        return {
            "date": self.state["date"],
            "primary_provider": primary,
            "primary_tokens_used": used_primary,
            "primary_budget": budget,
            "primary_pct": round((used_primary / budget) * 100.0, 2) if budget else 0.0,
            "tokens_by_provider": self.state["tokens_used"],
            "ok_by_provider": self.state["requests_ok"],
            "fail_by_provider": self.state["requests_fail"],
            "major_alerts_sent": self.state.get("major_alerts_sent", []),
        }


if __name__ == "__main__":
    router = LLMFailoverRouter()
    print(json.dumps(router.get_usage_report(), indent=2))
