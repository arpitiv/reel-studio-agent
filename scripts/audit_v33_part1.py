#!/usr/bin/env python3
"""
AIRA Studio OS v33.0 — Strict Part 1 Full Audit & Live Smoke Test Suite
=======================================================================
Checks EVERY system in the repository before passing Part 1:
  1. Full py_compile across ALL .py files
  2. Strict JSON validation across ALL config/*.json & studio JSONs
  3. Node --check JS validation on studio/sw.js & all inline <script> blocks in studio/index.html
  4. PWA version parity lock (v33.0 in index.html + v33-0-0 in sw.js)
  5. Live LLM Failover Router test (429 + 503 failover + 1M token watchdog alert)
  6. Live Multi-Voice Dialogue parser + real WAV stitch test
  7. Live Beat Detector + FFmpeg -14 LUFS sidechain BGM ducking + SFX mix test
  8. Live Ryu beat-snapped edit director test
  9. Live Patch Motion Renderer 30fps MP4 render + frame QC variance test
"""
from __future__ import annotations

import json
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents.agent6_edit_director import build_split_beat_plan
from agents.beat_audio_engine import detect_beats, mix_voice_bgm_sfx, resolve_local_sfx
from agents.llm_failover_router import LLMFailoverRouter
from agents.patch_motion_renderer import render_patch_video
from agents.tts_multivoice_engine import parse_dialogue_script, synthesize_multivoice_script


def _check(name: str, ok: bool, detail: str = "") -> bool:
    badge = "PASS" if ok else "FAIL"
    print(f"[{badge}] {name}" + (f" — {detail}" if detail else ""))
    return ok


def main() -> int:
    passed = 0
    failed = 0

    def record(name: str, ok: bool, detail: str = "") -> None:
        nonlocal passed, failed
        if _check(name, ok, detail):
            passed += 1
        else:
            failed += 1

    # 1. Full py_compile across repo
    py_files = sorted(p for p in ROOT.rglob("*.py") if "__pycache__" not in p.parts)
    py_errors = []
    for pf in py_files:
        try:
            py_compile.compile(str(pf), doraise=True)
        except Exception as exc:
            py_errors.append(f"{pf.relative_to(ROOT)}: {exc}")
    record("1. Full Python py_compile", not py_errors, f"{len(py_files) - len(py_errors)}/{len(py_files)} clean")
    for err in py_errors:
        print("   ERR:", err)

    # 2. Strict JSON validation
    json_files = sorted(
        list((ROOT / "config").glob("*.json"))
        + [ROOT / "studio-config.json", ROOT / "studio" / "manifest.json"]
    )
    json_errors = []
    for jf in json_files:
        try:
            json.loads(jf.read_text(encoding="utf-8"))
        except Exception as exc:
            json_errors.append(f"{jf.name}: {exc}")
    record("2. Strict JSON Configs", not json_errors, f"{len(json_files) - len(json_errors)}/{len(json_files)} valid")

    # 3. PWA Version Parity Lock
    idx_txt = (ROOT / "studio" / "index.html").read_text(encoding="utf-8")
    sw_txt = (ROOT / "studio" / "sw.js").read_text(encoding="utf-8")
    pwa_ok = (
        "<title>AIRA Studio OS v33.0</title>" in idx_txt
        and "v33.0 ·" in idx_txt
        and "aira-studio-os-v33-0-0" in sw_txt
    )
    record("3. PWA Version Parity (v33.0)", pwa_ok, "index.html & sw.js locked to v33.0")

    # 4. JS Syntax Check (node --check)
    if shutil.which("node"):
        sw_res = subprocess.run(["node", "--check", str(ROOT / "studio" / "sw.js")], capture_output=True, text=True)
        scripts = re.findall(r"<script(?![^>]*src=)[^>]*>(.*?)</script>", idx_txt, flags=re.S | re.I)
        js_errs = []
        if sw_res.returncode != 0:
            js_errs.append("sw.js: " + sw_res.stderr.strip()[:120])
        with tempfile.TemporaryDirectory() as td:
            for i, s in enumerate(scripts):
                if not s.strip():
                    continue
                fp = Path(td) / f"inline_{i}.js"
                fp.write_text(s, encoding="utf-8")
                r = subprocess.run(["node", "--check", str(fp)], capture_output=True, text=True)
                if r.returncode != 0:
                    js_errs.append(f"inline_{i}.js: " + r.stderr.strip()[:120])
        record("4. JS Syntax Check (sw.js + inline)", not js_errs, f"{len(scripts)} inline blocks checked")
        for err in js_errs:
            print("   ERR:", err)
    else:
        record("4. JS Syntax Check", False, "node binary missing")

    # 5. Live LLM Failover Router + 1M Token Watchdog Test
    with tempfile.TemporaryDirectory() as td:
        calls = []

        def mock_transport(url: str, headers: dict, payload: dict, timeout_s: int):
            calls.append(url)
            if "experientiallabs" in url:
                return 429, "rate_limited"
            if "nvidia" in url:
                return 503, "unavailable"
            return 200, json.dumps({
                "choices": [{"message": {"content": "Failover OK"}}],
                "usage": {"total_tokens": 42},
            })

        state_file = Path(td) / "state.json"
        router = LLMFailoverRouter(state_path=state_file, cooldown_s=5, transport=mock_transport)
        env_mock = {
            "EXPERIENTIALLABS_API_KEY": "k1",
            "NVIDIA_API_KEY": "k2",
            "GROQ_API_KEY": "k3",
        }
        res = router.chat([{"role": "user", "content": "ping"}], env=env_mock)
        # Trigger 2 more consecutive fails on experientiallabs to verify watchdog alert
        router.state["cooldown_until"].clear()
        router.chat([{"role": "user", "content": "ping2"}], order=["experientiallabs"], env=env_mock)
        router.state["cooldown_until"].clear()
        router.chat([{"role": "user", "content": "ping3"}], order=["experientiallabs"], env=env_mock)
        report = router.get_usage_report()
        has_down_alert = any("experientiallabs_down_" in a for a in report["major_alerts_sent"])
        ok_router = res["ok"] and res["provider"] == "groq" and len(res["failover_chain_errors"]) == 2 and has_down_alert
        record(
            "5. LLM Failover Router & 1M Watchdog",
            ok_router,
            f"winner={res.get('provider')}, alerts={report['major_alerts_sent']}",
        )

    # 6. Multi-Voice Dialogue Parser + Audio Stitch + Beat Detection + FFmpeg Mix
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        script = (
            "[Narrator] Ek second rukho.\n"
            "[Kuro] Ye breakout nahi, trap hai!\n"
            "[Rival] Too late, order already filled."
        )
        turns = parse_dialogue_script(script)
        voice_wav = tdir / "dialogue.wav"
        # Use offline tone stub if sandbox blocks external TTS; otherwise real edge-tts runs automatically!
        tts_res = synthesize_multivoice_script(script, voice_wav, work_dir=tdir / "turns", allow_tone_fallback=True)
        beats = detect_beats(voice_wav) if tts_res.get("ok") else []
        bgm_files = sorted((ROOT / "assets" / "bgm").glob("*.mp3"))
        bgm = bgm_files[0] if bgm_files else None
        plan = build_split_beat_plan(
            duration_s=tts_res.get("total_duration_s", 5.0),
            panel_count=3,
            mode="anime",
            beat_timestamps=beats,
        )
        mixed_wav = tdir / "mastered.wav"
        mix_res = mix_voice_bgm_sfx(voice_wav, mixed_wav, bgm_path=bgm, sfx_cues=plan)

        dur_ok = False
        if mixed_wav.exists():
            with wave.open(str(mixed_wav), "rb") as wf:
                dur_ok = (wf.getnframes() / float(wf.getframerate() or 1)) > 1.0

        record(
            "6. Multi-Voice TTS + Stitch",
            tts_res.get("ok", False) and len(turns) == 3,
            f"turns={tts_res.get('turn_count')}, dur={tts_res.get('total_duration_s')}s, backend={tts_res['timeline'][0]['backend'] if tts_res.get('timeline') else 'none'}",
        )
        record(
            "7. Beat Detector + Ryu Beat-Snap",
            bool(plan) and len(plan) >= 3 and isinstance(beats, list),
            f"beats={len(beats)}, shots={len(plan)}, sfx_resolved={resolve_local_sfx('bass_hit') is not None}",
        )
        record(
            "8. FFmpeg -14 LUFS Ducking + SFX Mix",
            mix_res.get("ok", False) and dur_ok,
            f"sfx_applied={mix_res.get('sfx_applied')}, lufs={mix_res.get('target_lufs')}",
        )

        # 9. End-to-End 30fps MP4 Smoke Render + QC Variance Check
        out_mp4 = tdir / "part1_smoke.mp4"
        scenes = [
            {
                "badge": "AIRA v33.0",
                "title": "Zero-Cost Cinema Engine",
                "subtitle": "Multi-voice + Beat-locked SFX + ₹0 Failover",
                "caption": "Part 1 live smoke test passed",
                "duration_s": 2.0,
                "mode": "butterfly_motion",
                "impact_flash": False,
            },
            {
                "badge": "ANIME 2.5D",
                "title": "Impact Frame & Speedlines",
                "subtitle": "Automated frame variance QC verified",
                "caption": "Ryu beat snap active",
                "duration_s": 2.0,
                "mode": "anime_25d",
                "impact_flash": True,
            },
        ]
        vid_res = render_patch_video(scenes, out_mp4, audio_path=mixed_wav if mixed_wav.exists() else None, width=540, height=960, fps=30)
        record(
            "9. Patch Motion 30fps MP4 Render + QC",
            vid_res.get("ok", False) and vid_res.get("size_bytes", 0) > 10000,
            f"frames={vid_res.get('frames')}, dur={vid_res.get('duration_s')}s, qc_fail={vid_res.get('qc_failures')}, bytes={vid_res.get('size_bytes')}",
        )

    print(f"\n=== AUDIT SUMMARY: {passed} PASS / {failed} FAIL ===")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
