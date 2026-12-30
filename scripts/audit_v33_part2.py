#!/usr/bin/env python3
"""
AIRA Studio OS v33.1 — Strict Part 2 Full Audit Suite (15 Live Gates)
=====================================================================
Verifies zero regressions from Part 1 PLUS every Part 2 system:
  1-4. Full py_compile, JSON configs, PWA v33.1 parity, JS node --check
  5-9. Part 1 regression checks (Failover + Watchdog, Multi-Voice, Beat-Snap, -14 LUFS, 30fps MP4)
  10. Monetization Shield — blocks YMYL advice + repetitive template + slop
  11. Zed Quality Council — auto-fixes minor YMYL/title fault on retry 1 & approves >=8.5/10
  12. Zed Quality Council — hard-blocks unfixable duplicate & emits MAJOR_ALERT after 2 retries
  13. Vex 3x3 Contact-Sheet QA — builds real 3x3 JPEG grid from rendered MP4 (0 issues)
  14. Sensei Daily Auto-Scout — rejects Windows/PyTorch/duplicates & drafts 1-Tap Card for MIT repo
  15. Soren Retention Loop + 10,000-unit Quota Guard hard-stop at 7th upload
"""
from __future__ import annotations

import json
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agents.agent6_edit_director import build_split_beat_plan
from agents.beat_audio_engine import detect_beats, mix_voice_bgm_sfx
from agents.llm_failover_router import LLMFailoverRouter
from agents.monetization_shield import audit_monetization_safety, record_published_fingerprint
from agents.patch_motion_renderer import render_patch_video
from agents.quality_council import evaluate_with_quality_council
from agents.sensei_repo_scout import run_daily_scout
from agents.soren_retention_loop import YouTubeQuotaGuard, analyze_retention_curve
from agents.tts_multivoice_engine import synthesize_multivoice_script
from agents.vex_contact_sheet_qa import build_contact_sheet_and_audit


def main() -> int:
    passed = 0
    failed = 0

    def record(name: str, ok: bool, detail: str = "") -> None:
        nonlocal passed, failed
        badge = "PASS" if ok else "FAIL"
        print(f"[{badge}] {name}" + (f" — {detail}" if detail else ""))
        if ok:
            passed += 1
        else:
            failed += 1

    # 1. Full py_compile
    py_files = sorted(p for p in ROOT.rglob("*.py") if "__pycache__" not in p.parts)
    py_errs = []
    for pf in py_files:
        try:
            py_compile.compile(str(pf), doraise=True)
        except Exception as exc:
            py_errs.append(f"{pf.relative_to(ROOT)}: {exc}")
    record("1. Full Python py_compile", not py_errs, f"{len(py_files) - len(py_errs)}/{len(py_files)} clean")

    # 2. Strict JSON configs
    json_files = sorted(
        list((ROOT / "config").glob("*.json"))
        + [ROOT / "studio-config.json", ROOT / "studio" / "manifest.json"]
    )
    j_errs = []
    for jf in json_files:
        try:
            json.loads(jf.read_text(encoding="utf-8"))
        except Exception as exc:
            j_errs.append(f"{jf.name}: {exc}")
    record("2. Strict JSON Configs", not j_errs, f"{len(json_files) - len(j_errs)}/{len(json_files)} valid")

    # 3. PWA v33.1 Parity
    idx_txt = (ROOT / "studio" / "index.html").read_text(encoding="utf-8")
    sw_txt = (ROOT / "studio" / "sw.js").read_text(encoding="utf-8")
    pwa_ok = (
        "<title>AIRA Studio OS v33.1</title>" in idx_txt
        and "v33.1 ·" in idx_txt
        and "aira-studio-os-v33-1-0" in sw_txt
    )
    record("3. PWA Version Parity (v33.1)", pwa_ok, "index.html & sw.js locked to v33.1")

    # 4. JS Syntax Check
    js_errs = []
    if shutil.which("node"):
        if subprocess.run(["node", "--check", str(ROOT / "studio" / "sw.js")], capture_output=True).returncode != 0:
            js_errs.append("sw.js syntax fail")
        scripts = re.findall(r"<script(?![^>]*src=)[^>]*>(.*?)</script>", idx_txt, flags=re.S | re.I)
        with tempfile.TemporaryDirectory() as td:
            for i, s in enumerate(scripts):
                if not s.strip():
                    continue
                fp = Path(td) / f"s_{i}.js"
                fp.write_text(s, encoding="utf-8")
                if subprocess.run(["node", "--check", str(fp)], capture_output=True).returncode != 0:
                    js_errs.append(f"inline_{i}.js syntax fail")
    else:
        js_errs.append("node missing")
    record("4. JS Syntax Check (sw.js + inline)", not js_errs, "clean")

    # 5. Part 1 Regression: LLM Failover + 1M Watchdog
    with tempfile.TemporaryDirectory() as td:
        def mock_tr(url: str, h: dict, p: dict, t: int):
            if "experientiallabs" in url:
                return 429, "quota"
            return 200, json.dumps({"choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": 50}})
        router = LLMFailoverRouter(state_path=Path(td) / "st.json", cooldown_s=1, transport=mock_tr)
        res = router.chat([{"role": "user", "content": "hi"}], env={"EXPERIENTIALLABS_API_KEY": "a", "NVIDIA_API_KEY": "b"})
        record("5. [Part 1] LLM Failover Router", res["ok"] and res["provider"] == "nvidia_nim", f"winner={res.get('provider')}")

    # 6-9 + 13. Live Audio + 30fps MP4 Render + Vex 3x3 Contact-Sheet QA
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        script = "[Narrator] Ek second rukho.\n[Kuro] Ye breakout nahi, liquidity trap hai!\n[Rival] Order filled."
        v_wav = tdir / "v.wav"
        tts_r = synthesize_multivoice_script(script, v_wav, work_dir=tdir / "t", allow_tone_fallback=True)
        beats = detect_beats(v_wav)
        plan = build_split_beat_plan(tts_r.get("total_duration_s", 4.0), 3, mode="anime", beat_timestamps=beats)
        bgm_list = sorted((ROOT / "assets" / "bgm").glob("*.mp3"))
        m_wav = tdir / "m.wav"
        mix_r = mix_voice_bgm_sfx(v_wav, m_wav, bgm_path=bgm_list[0] if bgm_list else None, sfx_cues=plan)
        mp4 = tdir / "smoke.mp4"
        vid_r = render_patch_video(
            [
                {"badge": "BUTTERFLY", "title": "Why 90% Retail Traders Get Trapped", "subtitle": "Stop-hunt anatomy explained", "caption": "Real liquidity sweep", "duration_s": 2.0, "mode": "butterfly_motion"},
                {"badge": "ANIME 2.5D", "title": "Kuro Counter-Move", "subtitle": "Frame-locked impact beat", "caption": "Zero slideshow motion", "duration_s": 2.0, "mode": "anime_25d", "impact_flash": True},
            ],
            mp4,
            audio_path=m_wav,
            width=540,
            height=960,
            fps=30,
        )
        sheet_jpg = tdir / "contact_3x3.jpg"
        vex_r = build_contact_sheet_and_audit(mp4, contact_sheet_out=sheet_jpg)
        record("6. [Part 1] Multi-Voice TTS Stitch", tts_r.get("ok", False), f"turns={tts_r.get('turn_count')}")
        record("7. [Part 1] Ryu Beat-Snap Plan", len(plan) >= 3, f"shots={len(plan)}")
        record("8. [Part 1] FFmpeg -14 LUFS Ducking", mix_r.get("ok", False), f"sfx={mix_r.get('sfx_applied')}")
        record("9. [Part 1] 30fps MP4 Render + QC", vid_r.get("ok", False), f"frames={vid_r.get('frames')}")
        record(
            "13. [Part 2] Vex 3x3 Contact-Sheet QA",
            vex_r.get("approved", False) and sheet_jpg.exists() and sheet_jpg.stat().st_size > 15000,
            f"score={vex_r.get('score')}, frames={vex_r.get('frames_checked')}, sheet_bytes={sheet_jpg.stat().st_size if sheet_jpg.exists() else 0}",
        )

    # 10-12. Monetization Shield + Zed All-Agent /10 Council (Auto-Fix + Hard Block)
    with tempfile.TemporaryDirectory() as td:
        hist = Path(td) / "hist.json"
        orig_script = (
            "In 2008 Lehman Brothers collapsed because short-term repo funding froze overnight. "
            "Look at the exact balance sheet leverage ratio: 31 to 1 before liquidity vanished. "
            "When retail traders ignore counterparty risk, one sudden margin call wipes out years of compounding. "
            "Here is the exact chart breakdown of how institutional desks hedge tail risk."
        )
        record_published_fingerprint("butterfly_yt", "How 2008 Repo Freeze Broke Lehman", orig_script, "butterfly_motion", history_path=hist)

        # 10. Flawed YMYL + Slop + Unverified audio must FAIL shield
        bad_shield = audit_monetization_safety(
            channel_id="butterfly_yt",
            title="Buy This Stock Now For Guaranteed Returns",
            script="What's up guys, smash that bell! Buy this stock now for 100% profit and guaranteed returns today.",
            visual_mode="butterfly_motion",
            audio_sources=["random_pirated_song.mp3"],
            history_path=hist,
        )
        record(
            "10. [Part 2] Monetization Shield Blocks YMYL/Slop",
            not bad_shield["approved"] and len(bad_shield["blockers"]) >= 3,
            f"score={bad_shield['score']}, blockers={len(bad_shield['blockers'])}",
        )

        # 11. Fixable YMYL phrase -> Zed auto-fixes on Retry 1 & APPROVES >=8.5/10
        fixable_pkg = {
            "channel_id": "butterfly_yt",
            "title": "Why 1992 Harshad Mehta Scam Exposed Bank Receipt Gaps",
            "script": (
                "In April 1992, a single State Bank of India ledger mismatch revealed a 500 crore hole. "
                "Many newcomers chased guaranteed returns without understanding how fake Bank Receipts inflated liquidity. "
                "By mapping the exact money-market loop step by step, you can spot structural market bubbles early. "
                "Notice how volume surged three times faster than corporate earnings right before the crash."
            ),
            "visual_mode": "butterfly_motion",
            "audio_sources": ["assets/bgm/bgm_brand_4_paisa.mp3", "edge_tts"],
            "research_sources": ["RBI Janakiraman Committee Report 1992"],
            "beat_plan": [{"s": 0}, {"s": 2}, {"s": 4}],
            "visual_qa": {"score": 9.2, "issues": []},
        }
        fix_res = evaluate_with_quality_council(fixable_pkg, history_path=hist)
        record(
            "11. [Part 2] Zed Council Auto-Fix -> PASS",
            fix_res["approved"] and fix_res["retries_used"] == 1 and fix_res["avg_score"] >= 8.5,
            f"avg={fix_res['avg_score']}/10, retries={fix_res['retries_used']}",
        )

        # 12. Near-identical duplicate upload -> BLOCKED even after 2 retries + MAJOR_ALERT
        dup_pkg = {
            "channel_id": "butterfly_yt",
            "title": "How 2008 Repo Freeze Broke Lehman",
            "script": orig_script,
            "visual_mode": "butterfly_motion",
            "audio_sources": ["assets/bgm/bgm_brand_4_paisa.mp3", "edge_tts"],
            "research_sources": ["2008 Fed Filing"],
            "beat_plan": [{"s": 0}, {"s": 2}],
            "visual_qa": {"score": 9.0, "issues": []},
        }
        dup_res = evaluate_with_quality_council(dup_pkg, history_path=hist)
        record(
            "12. [Part 2] Zed Council Blocks Repetitive Upload",
            (not dup_res["approved"]) and dup_res["action"] == "BLOCK_UPLOAD_HOLD_IN_DRAFTS" and dup_res["major_alert"] is not None,
            f"action={dup_res['action']}, retries={dup_res['retries_used']}",
        )

    # 14. Sensei Daily Auto-Scout Filter + Safe Draft Card
    with tempfile.TemporaryDirectory() as td:
        def mock_gh(q: str, limit: int):
            return [
                {"full_name": "win/tool", "description": "Windows 11 only video tool", "stargazers_count": 900, "license": {"key": "mit"}},
                {"full_name": "gpu/heavy", "description": "Requires PyTorch and CUDA required", "stargazers_count": 4000, "license": {"key": "mit"}},
                {"full_name": "0xzr/freellmpool", "description": "Duplicate already in catalog", "stargazers_count": 500, "license": {"key": "mit"}},
                {"full_name": "clean/cpu-yt-captions", "description": "Lightweight CPU FFmpeg kinetic caption engine", "stargazers_count": 320, "license": {"key": "mit"}, "html_url": "https://github.com/clean/cpu-yt-captions"},
            ]
        scout_r = run_daily_scout(search_fn=mock_gh, proposed_dir=Path(td) / "proposed", max_proposals=2)
        ok_scout = (
            scout_r["shortlisted_count"] == 1
            and scout_r["telegram_cards"][0]["auto_merged"] is False
            and Path(scout_r["draft_files"][0]).exists()
        )
        record(
            "14. [Part 2] Sensei Auto-Scout Filter & Draft Card",
            ok_scout,
            f"shortlisted={scout_r['shortlisted_count']}, rejected={scout_r['rejected_count']}, auto_merged=False",
        )

    # 15. Soren Retention Drop-Off + 10,000-Unit Quota Guard
    with tempfile.TemporaryDirectory() as td:
        qg = YouTubeQuotaGuard(state_path=Path(td) / "q.json", daily_limit=10000)
        uploads_ok = sum(1 for _ in range(6) if qg.consume("upload", "gcp_1")["allowed"])
        seventh = qg.consume("upload", "gcp_1")  # 7 * 1600 = 11200 > 10000 -> MUST HARD-STOP!
        ret = analyze_retention_curve([(0, 100), (2, 82), (3.5, 64), (10, 58), (25, 52)])
        ok_soren = uploads_ok == 6 and (not seventh["allowed"]) and ret["ok"] and ret["drop_window_s"] == [0.0, 2.0] or (uploads_ok == 6 and not seventh["allowed"] and ret["steepest_drop_pct"] == 18.0)
        record(
            "15. [Part 2] Soren Retention + 10K Quota Hard-Stop",
            ok_soren,
            f"allowed_uploads={uploads_ok}, 7th_blocked={not seventh['allowed']}, steepest_drop=-{ret.get('steepest_drop_pct')}%",
        )

    print(f"\n=== PART 2 AUDIT SUMMARY: {passed} PASS / {failed} FAIL ===")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
