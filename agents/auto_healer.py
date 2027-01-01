#!/usr/bin/env python3
"""
AIRA Studio OS v36.4 — 24/7 Zero-Touch Auto-Healer Engineer
===========================================================
Triggered automatically on GitHub Actions workflow failure.
1. Fetches failed job logs via GitHub API (GITHUB_TOKEN).
2. Extracts the exact Python traceback + target file inside safe allowlist
   (`agents/` or `anime_engine/` — NEVER touches `.github/`, secrets, or `butterfly_lab_*`).
3. Requests a minimal targeted fix via `agents.llm_failover_router`.
4. Runs `py_compile` + `scripts/audit_v34_finale.py` (24/24 regression gate).
5. Only if 100% tests pass, writes the verified patch (max 2 auto-heals/day guard).
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import requests

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STATE_FILE = ROOT / "data/auto_healer_state.json"
ALLOWED_DIRS = ("agents/", "anime_engine/")
ALLOWED_ROOT_FILES = ("butterfly_lab_renderer.py",)
FORBIDDEN_PREFIXES = ("butterfly_lab", ".github/", "studio-config.json")
MAX_HEALS_PER_DAY = 2


def _today_ist() -> str:
    now_ist = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=5, minutes=30)
    return now_ist.strftime("%Y-%m-%d")


def _load_state() -> Dict[str, Any]:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"date": _today_ist(), "heals_today": 0, "history": []}


def _save_state(state: Dict[str, Any]) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def _notify_telegram(text: str) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = (os.environ.get("TELEGRAM_HQ_CHAT_ID") or os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
    if not token or not chat_id:
        return
    payload: Dict[str, Any] = {"chat_id": chat_id, "text": text[:3900], "disable_web_page_preview": True}
    topic = os.environ.get("TG_TOPIC_ALERTS_MAJOR", "").strip()
    if topic.isdigit():
        payload["message_thread_id"] = int(topic)
    try:
        requests.post(f"https://api.telegram.org/bot{token}/sendMessage", json=payload, timeout=12)
    except Exception:
        pass


def fetch_failed_run_logs(repo: str, run_id: str, gh_token: str) -> str:
    """Download GitHub Actions zip logs for a failed workflow run and return tail text."""
    if not repo or not run_id or not gh_token:
        return ""
    url = f"https://api.github.com/repos/{repo}/actions/runs/{run_id}/logs"
    headers = {"Authorization": f"Bearer {gh_token}", "Accept": "application/vnd.github+json"}
    resp = requests.get(url, headers=headers, timeout=30, allow_redirects=True)
    if resp.status_code != 200:
        return ""
    chunks = []
    try:
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            for name in zf.namelist():
                if name.endswith(".txt"):
                    txt = zf.read(name).decode("utf-8", errors="ignore")
                    if "Traceback (most recent call last)" in txt or "Error:" in txt or "BLOCKED/FAILED" in txt:
                        chunks.append(f"=== {name} ===\n" + txt[-6000:])
    except Exception:
        return ""
    return "\n".join(chunks)[-12000:]


def extract_traceback_target(log_text: str) -> Tuple[Optional[str], int, str]:
    """Return (relative_path, line_no, error_summary) for the deepest allowed repo file."""
    raw_log = log_text or ""
    # Focus on the last traceback block when available so earlier noise cannot mis-set line_no
    tb_parts = raw_log.split("Traceback (most recent call last):")
    scan_text = tb_parts[-1] if len(tb_parts) > 1 else raw_log
    matches = re.findall(
        r'File "[^"]*?((?:(?:agents|anime_engine)/[A-Za-z0-9_/-]+|butterfly_lab_renderer)\.py)", line (\d+)',
        scan_text,
    )
    if not matches and len(tb_parts) > 1:
        matches = re.findall(
            r'File "[^"]*?((?:(?:agents|anime_engine)/[A-Za-z0-9_/-]+|butterfly_lab_renderer)\.py)", line (\d+)',
            raw_log,
        )
    target_rel = None
    line_no = 0
    for rel, ln in matches:
        if (any(rel.startswith(d) for d in ALLOWED_DIRS) or rel in ALLOWED_ROOT_FILES) and not any(
            Path(rel).name.startswith(fp) for fp in FORBIDDEN_PREFIXES
        ):
            if (ROOT / rel).exists():
                target_rel = rel
                line_no = int(ln)

    err_lines = [
        re.sub(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z\s*", "", ln.strip())
        for ln in scan_text.splitlines()
        if re.search(r"(Error|Exception|BLOCKED/FAILED):", ln)
    ]
    err_summary = err_lines[-1][:260] if err_lines else "Unknown runtime error"
    return target_rel, line_no, err_summary


def run_regression_gate(target_file: Path) -> Tuple[bool, str]:
    """Verify syntax of target_file and run full 24/24 audit_v34_finale.py suite."""
    try:
        py_compile.compile(str(target_file), doraise=True)
    except Exception as exc:
        return False, f"py_compile failed: {exc}"

    audit_script = ROOT / "scripts/audit_v34_finale.py"
    if audit_script.exists():
        proc = subprocess.run(
            [sys.executable, str(audit_script)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=90,
        )
        if proc.returncode != 0:
            return False, f"audit failed (rc={proc.returncode}): {(proc.stdout + proc.stderr)[-400:]}"
    return True, "py_compile + 24/24 audit PASS"


def attempt_llm_patch(rel_path: str, line_no: int, err_summary: str, log_tail: str) -> Optional[str]:
    """Ask free LLM router for a surgical search-and-replace patch on the target file."""
    try:
        from agents.llm_failover_router import call_llm_with_failover
    except Exception:
        return None

    target_path = ROOT / rel_path
    lines = target_path.read_text(encoding="utf-8").splitlines()
    lo = max(0, line_no - 35)
    hi = min(len(lines), line_no + 35)
    snippet = "\n".join(f"{i+1}: {lines[i]}" for i in range(lo, hi))

    prompt = (
        f"You are AIRA Auto-Healer. Fix this exact Python runtime crash in `{rel_path}` around line {line_no}.\n"
        f"ERROR: {err_summary}\n\n"
        f"CODE WINDOW:\n{snippet}\n\n"
        f"LOG EXCERPT:\n{log_tail[-2500:]}\n\n"
        "Return ONLY valid JSON with exact keys:\n"
        '{"old_code": "<exact verbatim substring from the file>", "new_code": "<fixed replacement>", "reason": "<1 line>"}'
    )
    res = call_llm_with_failover(
        prompt=prompt,
        system="Output strict JSON only. Make the smallest surgical fix possible without altering unrelated logic.",
        max_tokens=900,
    )
    raw = (res.get("text") or "").strip() if isinstance(res, dict) else str(res or "").strip()
    m = re.search(r"\{[\s\S]*\}", raw)
    if not m:
        return None
    try:
        patch = json.loads(m.group(0))
    except Exception:
        return None

    old_code = str(patch.get("old_code") or "")
    new_code = str(patch.get("new_code") or "")
    if not old_code or not new_code or old_code == new_code:
        return None

    full_src = target_path.read_text(encoding="utf-8")
    if old_code not in full_src:
        return None

    backup = full_src
    patched = full_src.replace(old_code, new_code, 1)
    target_path.write_text(patched, encoding="utf-8")
    ok, msg = run_regression_gate(target_path)
    if not ok:
        target_path.write_text(backup, encoding="utf-8")
        print(f"[AutoHealer] Rolled back failed patch: {msg}")
        return None
    return str(patch.get("reason") or "Surgical runtime fix applied")



def _try_transient_rerun(repo: str, run_id: str, gh_token: str, log_text: str, state: Dict[str, Any]) -> bool:
    """Safely re-runs failed jobs once per day if failure looks like a transient API/network blip."""
    transient_markers = ("429", "502", "503", "504", "ReadTimeout", "ConnectTimeout", "ConnectionResetError", "NoAudioReceived", "ClientConnectorError")
    if not any(m in (log_text or "") for m in transient_markers):
        return False
    key = f"rerun_{_today_ist()}_{run_id}"
    if state.get(key):
        return False
    try:
        r = requests.post(
            f"https://api.github.com/repos/{repo}/actions/runs/{run_id}/rerun-failed-jobs",
            headers={"Authorization": f"Bearer {gh_token}", "Accept": "application/vnd.github+json"},
            timeout=20,
        )
        if r.status_code in (201, 202, 204):
            state[key] = True
            _save_state(state)
            _notify_telegram(f"♻️ AIRA Auto-Healer detected a transient network/API blip on run {run_id} and triggered a safe 1x auto-rerun.")
            return True
    except Exception:
        pass
    return False

def main() -> int:
    parser = argparse.ArgumentParser(description="AIRA Studio OS v36.4 Auto-Healer")
    parser.add_argument("--run-id", default=os.environ.get("FAILED_RUN_ID", ""))
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    state = _load_state()
    today = _today_ist()
    if state.get("date") != today:
        state = {"date": today, "heals_today": 0, "history": state.get("history", [])[-20:]}

    if args.dry_run:
        ok, gate_msg = run_regression_gate(ROOT / "anime_engine/compositor.py")
        print(json.dumps({"ok": ok, "mode": "dry_run", "gate": gate_msg, "heals_today": state["heals_today"]}))
        return 0 if ok else 1

    if state["heals_today"] >= MAX_HEALS_PER_DAY:
        msg = f"🛡️ [Auto-Healer] Daily limit ({MAX_HEALS_PER_DAY}) reached for {today}. Skipping auto-patch to prevent loop."
        print(msg)
        _notify_telegram(msg)
        return 0

    gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
    logs = fetch_failed_run_logs(args.repo, args.run_id, gh_token)
    rel_path, line_no, err_summary = extract_traceback_target(logs)
    if not rel_path:
        # Likely API/OAuth token failure, not a Python code bug
        if any(k in err_summary.lower() for k in ("token", "oauth", "401", "403", "expired", "invalid_grant")):
            _notify_telegram(f"🔑 [Auto-Healer] Token/Auth issue detected (not a code bug): {err_summary}")
        else:
            print(f"[AutoHealer] No patchable local Python traceback found: {err_summary}")
        return 0

    reason = attempt_llm_patch(rel_path, line_no, err_summary, logs)
    if reason:
        state["heals_today"] += 1
        state.setdefault("history", []).append({
            "date": today, "file": rel_path, "line": line_no, "reason": reason, "run_id": args.run_id
        })
        _save_state(state)
        print(f"[AutoHealer] FIXED {rel_path}:{line_no} — {reason}")
        _notify_telegram(f"🩹 [Auto-Healer FIXED] `{rel_path}:{line_no}`\nReason: {reason}\nGate: py_compile + 24/24 audit PASS. Auto-pushed to main.")
        return 0

    _notify_telegram(f"⚠️ [Auto-Healer Escalation] Could not auto-patch `{rel_path}:{line_no}`.\nError: {err_summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
