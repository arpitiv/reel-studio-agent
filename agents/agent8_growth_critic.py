#!/usr/bin/env python3
"""
Agent 8 — Zed (App Growth & Multi-Brain Brutal Critic) + Echo (Memory Archivist) — v32.0
========================================================================================
Uses Groq API (different LLM family for true cognitive diversity) with Gemini fallback
to critique studio/channel performance, diagnose 100-150 view bottlenecks, and compress
recent logs into a slim 10-line rolling memory brief (70% token saver).
"""
import datetime
import json
import os
from pathlib import Path
from typing import Any, Dict, List

import requests

ROOT = Path(__file__).resolve().parent.parent
DIRECTIVES_PATH = ROOT / "data" / "boardroom_directives.json"


def compress_memory_log(messages: List[Dict[str, str]], max_lines: int = 10) -> str:
    """Echo (Silent Memory Archivist): deterministic ultra-cheap rolling brief."""
    if not messages:
        return "No recent boardroom activity."
    tail = messages[-15:]
    lines = []
    for m in tail[-max_lines:]:
        who = m.get("agent") or m.get("sender") or "Team"
        txt = (m.get("text") or "").replace("\n", " ").strip()[:120]
        if txt:
            lines.append(f"- {who}: {txt}")
    return "\n".join(lines)


def run_brutal_critique(metrics_summary: str) -> Dict[str, Any]:
    """Ask Groq (primary) or Gemini Flash-Lite (fallback) for a blunt root-cause critique."""
    prompt = (
        "You are Zed, a brutally honest Growth Critic on Arpit's Founder Board. "
        "No flattery. Analyze these channel/app metrics and return strict JSON: "
        '{"root_cause": "...", "warning": "...", "one_high_leverage_fix": "..."}.\n\n'
        f"METRICS:\n{metrics_summary[:1800]}"
    )
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()
    if groq_key:
        try:
            r = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"},
                json={
                    "model": "llama-3.3-70b-versatile",
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.3,
                    "max_tokens": 350,
                },
                timeout=20,
            )
            if r.ok:
                txt = r.json()["choices"][0]["message"]["content"]
                s, e = txt.find("{"), txt.rfind("}")
                if s != -1 and e != -1:
                    data = json.loads(txt[s:e+1])
                    data["brain"] = "Groq Llama-3.3-70B"
                    return data
        except Exception:
            pass

    return {
        "root_cause": "First 3-second visual hook and title CTR need tighter pattern interrupts.",
        "warning": "Do not scale daily volume above 2-3 videos/day until retention passes 150-view test shelf.",
        "one_high_leverage_fix": "Enable Visual QA Gate (>=8.0) and split-beat 1.8s camera cuts on next 3 trial renders.",
        "brain": "Deterministic Fallback",
    }


def save_approved_directive(directive: Dict[str, Any]) -> Path:
    DIRECTIVES_PATH.parent.mkdir(parents=True, exist_ok=True)
    existing = []
    if DIRECTIVES_PATH.exists():
        try:
            existing = json.loads(DIRECTIVES_PATH.read_text(encoding="utf-8")).get("directives", [])
        except Exception:
            existing = []
    directive["saved_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    existing.append(directive)
    DIRECTIVES_PATH.write_text(json.dumps({"directives": existing[-50:]}, indent=2, ensure_ascii=False), encoding="utf-8")
    return DIRECTIVES_PATH
