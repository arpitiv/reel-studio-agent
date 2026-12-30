#!/usr/bin/env python3
"""
AIRA Studio OS v33.2 — Strict Part 3 Full Audit Suite (21 Live Gates)
=====================================================================
Runs all core integrity checks + Part 1/2 regressions + 6 Part 3 live tests:
  1-4. Full py_compile, JSON configs, PWA v33.2 parity, JS node --check
  5-10. Part 1 + Part 2 regression gates (Failover, TTS, Audio, MP4, Vex 3x3, Zed Council)
  11. SQLite Memory — facts, lessons, rolling brief_context
  12. Telegram HQ 4-Topic Routing — #war-room-logs muted, #alerts-major unmuted + Inline 1-Tap buttons
  13. Telegram HQ Commands & 1-Tap Callback — /pause, /render, /status, approve:<id>
  14. Dispatcher Multi-Project YT Rotator — rotates gcp_1 -> gcp_2 silently on 7th upload
  15. Dispatcher Anti-Spam Stagger + Overflow Queue — enforces 45m gap & next-day overflow
  16. Hunter Butterfly Leads — 0% repeat lock across two harvests
  17. Monetizer Funnel — UTM URL + YMYL auto-sanitization + educational disclaimer
"""
from __future__ import annotations

import datetime as dt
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
from agents.dispatcher_yt_rotator import MultiProjectYTDispatcher
from agents.hunter_butterfly_leads import harvest_butterfly_leads
from agents.llm_failover_router import LLMFailoverRouter
from agents.monetizer_funnel import build_funnel_cta
from agents.patch_motion_renderer import render_patch_video
from agents.quality_council import evaluate_with_quality_council
from agents.rinnsal_sqlite_memory import AiraSQLiteMemory
from agents.sensei_repo_scout import run_daily_scout
from agents.soren_retention_loop import YouTubeQuotaGuard, analyze_retention_curve
from agents.telegram_hq_boardroom import TelegramHQBoardroom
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

    # 3. PWA v33.2 Parity
    idx_txt = (ROOT / "studio" / "index.html").read_text(encoding="utf-8")
    sw_txt = (ROOT / "studio" / "sw.js").read_text(encoding="utf-8")
    pwa_ok = (
        "<title>AIRA Studio OS v33.2</title>" in idx_txt
        and "v33.2 ·" in idx_txt
        and "aira-studio-os-v33-2-0" in sw_txt
    )
    record("3. PWA Version Parity (v33.2)", pwa_ok, "index.html & sw.js locked to v33.2")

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
                    js_errs.append(f"inline_{i}.js fail")
    else:
        js_errs.append("node missing")
    record("4. JS Syntax Check (sw.js + inline)", not js_errs, "clean")

    # 5-10. Part 1 & Part 2 Regression Smoke Gates
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        router = LLMFailoverRouter(
            state_path=tdir / "llm.json",
            cooldown_s=1,
            transport=lambda u, h, p, t: (429, "limit") if "experientiallabs" in u else (200, json.dumps({"choices": [{"message": {"content": "ok"}}], "usage": {"total_tokens": 20}})),
        )
        r_llm = router.chat([{"role": "user", "content": "hi"}], env={"EXPERIENTIALLABS_API_KEY": "a", "NVIDIA_API_KEY": "b"})
        record("5. [Reg P1] LLM Failover Router", r_llm["ok"] and r_llm["provider"] == "nvidia_nim")

        v_wav = tdir / "v.wav"
        r_tts = synthesize_multivoice_script("[Narrator] Watch this.\n[Kuro] Trap spotted!", v_wav, work_dir=tdir / "t", allow_tone_fallback=True)
        plan = build_split_beat_plan(r_tts.get("total_duration_s", 3.0), 2, mode="anime", beat_timestamps=detect_beats(v_wav))
        m_wav = tdir / "m.wav"
        r_mix = mix_voice_bgm_sfx(v_wav, m_wav, bgm_path=next((ROOT / "assets" / "bgm").glob("*.mp3"), None), sfx_cues=plan)
        mp4 = tdir / "v.mp4"
        r_vid = render_patch_video(
            [
                {"badge": "TEST", "title": "Motion Card A", "subtitle": "P1 regression", "caption": "Check one", "duration_s": 1.5, "mode": "butterfly_motion"},
                {"badge": "ANIME", "title": "Impact Card B", "subtitle": "P1 regression", "caption": "Check two", "duration_s": 1.5, "mode": "anime_25d", "impact_flash": True},
            ],
            mp4, audio_path=m_wav, width=540, height=960, fps=30,
        )
        r_vex = build_contact_sheet_and_audit(mp4, contact_sheet_out=tdir / "sheet.jpg")
        record("6. [Reg P1] Audio + 30fps MP4 Pipeline", r_tts["ok"] and r_mix["ok"] and r_vid["ok"])
        record("7. [Reg P2] Vex 3x3 Contact-Sheet QA", r_vex["approved"], f"score={r_vex['score']}")

        r_council = evaluate_with_quality_council(
            {
                "channel_id": "ch_test",
                "title": "Why 2008 Liquidity Freeze Caught Retail Traders Off Guard",
                "script": (
                    "In September 2008 overnight repo markets froze in less than forty eight hours. "
                    "Institutions with thirty to one leverage could not roll short-term debt and forced liquidation hit every sector. "
                    "Understanding balance-sheet liquidity before entering volatile setups protects beginners from sudden drawdowns."
                ),
                "visual_mode": "butterfly_motion",
                "audio_sources": ["assets/bgm/bgm_brand_4_paisa.mp3", "edge_tts"],
                "research_sources": ["Federal Reserve 2008 Archive"],
                "beat_plan": [{"s": 0}, {"s": 2}],
                "visual_qa": {"score": 9.3, "issues": []},
            },
            history_path=tdir / "hist.json",
        )
        record("8. [Reg P2] Zed Council + Monetization Shield", r_council["approved"], f"avg={r_council['avg_score']}/10")

        r_scout = run_daily_scout(
            search_fn=lambda q, l: [{"full_name": "ok/cpu-tool", "description": "Fast CPU ffmpeg captions", "stargazers_count": 90, "license": {"key": "mit"}}],
            proposed_dir=tdir / "prop",
            max_proposals=1,
        )
        record("9. [Reg P2] Sensei Safe Draft Scout", r_scout["shortlisted_count"] == 1 and not r_scout["telegram_cards"][0]["auto_merged"])

        r_ret = analyze_retention_curve([(0, 100), (2, 80), (10, 72)])
        record("10. [Reg P2] Soren Retention Drop-Off", r_ret["ok"] and r_ret["steepest_drop_pct"] == 20.0)

    # 11-13. SQLite Memory + Telegram HQ 4-Topic Gateway + 1-Tap Commands/Callbacks
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        mem = AiraSQLiteMemory(db_path=tdir / "hq.db")
        mem.set_fact("system", "studio_paused", False)
        lid = mem.add_lesson("Zed", "Hook too slow", "Start mid-conflict <1.2s", severity="high")
        brief = mem.brief_context()
        record("11. [Part 3] SQLite Memory & Brief Context", lid > 0 and "Hook too slow" in brief, f"lesson_id={lid}")

        sent_calls = []

        def mock_tg(url: str, payload: dict):
            sent_calls.append(payload)
            return 200, json.dumps({"ok": True})

        hq = TelegramHQBoardroom(
            memory=mem,
            bot_token="123:TEST",
            chat_id="-100999",
            topic_ids={"alerts-major": 10, "daily-briefing": 20, "sensei-upgrades": 30, "war-room-logs": 40},
            transport=mock_tg,
        )
        r_minor = hq.log_minor_event("Ryu", "Silent retry #1 passed")
        r_major = hq.post_major_approval_card("apr_01", "Sensei Upgrade", "New CPU caption repo", topic="sensei-upgrades")
        r_brief = hq.post_daily_briefing({"rendered": 12, "uploaded": 10, "avg_score": 9.1, "leads": 24})
        ok_topics = (
            r_minor["ok"] and sent_calls[0]["message_thread_id"] == 40 and sent_calls[0]["disable_notification"] is True
            and r_major["ok"] and sent_calls[1]["message_thread_id"] == 30 and sent_calls[1]["disable_notification"] is False
            and "inline_keyboard" in sent_calls[1]["reply_markup"]
            and r_brief["ok"] and sent_calls[2]["message_thread_id"] == 20
        )
        record("12. [Part 3] Telegram 4-Topic Routing & Muting", ok_topics, f"calls={len(sent_calls)}")

        c_pause = hq.handle_command("/pause")
        c_render = hq.handle_command("/render 2008 Lehman Crash")
        c_status = hq.handle_command("/status")
        c_cb = hq.handle_callback("approve:apr_01")
        ok_cmds = (
            c_pause["ok"] and c_status["paused"] is True
            and c_render["ok"] and c_status["queued_renders"] == 1
            and c_cb["ok"] and c_cb["action"] == "APPROVED"
            and len(mem.list_approvals("PENDING")) == 0
        )
        record("13. [Part 3] Telegram Commands & 1-Tap Approve", ok_cmds, f"status={c_status['reply']}")

    # 14-15. Dispatcher Multi-Project YT Quota Rotator + Stagger + Overflow
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        disp = MultiProjectYTDispatcher(
            project_ids=["gcp_1", "gcp_2"],
            quota_path=tdir / "q.json",
            schedule_path=tdir / "sch.json",
            min_gap_minutes=45,
        )
        base_t = dt.datetime(2026, 12, 30, 8, 0, tzinfo=dt.timezone.utc)
        # 6 uploads across distinct channels exhaust gcp_1 (6 * 1600 = 9600)
        for i in range(6):
            r = disp.allocate_upload_slot(f"ch_{i}", f"vid_{i}", now_utc=base_t)
            assert r["allocated"] and r["project_id"] == "gcp_1"
        # 7th upload MUST silently rotate to gcp_2!
        r7 = disp.allocate_upload_slot("ch_6", "vid_6", now_utc=base_t)
        record("14. [Part 3] Dispatcher Rotates gcp_1 -> gcp_2", r7["allocated"] and r7["project_id"] == "gcp_2" and r7["rotated_from_primary"], f"7th_project={r7.get('project_id')}")

        # Anti-spam stagger check (10 min later on ch_0 must defer)
        r_stag = disp.allocate_upload_slot("ch_0", "vid_fast", now_utc=base_t + dt.timedelta(minutes=10))
        # Exhaust remaining 5 uploads on gcp_2, then 13th must queue next day
        for i in range(7, 12):
            disp.allocate_upload_slot(f"ch_{i}", f"vid_{i}", now_utc=base_t)
        r_over = disp.allocate_upload_slot("ch_12", "vid_overflow", now_utc=base_t)
        record(
            "15. [Part 3] Dispatcher Stagger & Next-Day Overflow",
            (not r_stag["allocated"]) and r_stag["status"] == "DEFERRED_STAGGER" and r_over["status"] == "QUEUED_NEXT_DAY",
            f"stagger={r_stag['status']}, overflow={r_over['status']}",
        )

    # 16. Hunter Butterfly Leads — 0% Repeat Lock
    with tempfile.TemporaryDirectory() as td:
        mem = AiraSQLiteMemory(db_path=Path(td) / "leads.db")
        batch = [
            {"source": "reddit", "title": "How to start stock market as a student with beginner trading?", "url": "https://reddit.com/r/1"},
            {"source": "youtube", "title": "Lost money in nifty options loss without stop loss", "url": "https://youtube.com/w/2"},
            {"source": "reddit", "title": "How to start stock market as a student with beginner trading?", "url": "https://reddit.com/r/1"},
        ]
        run1 = harvest_butterfly_leads(batch, memory=mem)
        run2 = harvest_butterfly_leads(batch, memory=mem)
        ok_hunter = run1["fresh_count"] == 2 and run1["duplicates_skipped"] == 1 and run2["fresh_count"] == 0 and run2["duplicates_skipped"] == 3
        record("16. [Part 3] Hunter 0% Repeat Butterfly Leads", ok_hunter, f"run1_fresh={run1['fresh_count']}, run2_fresh={run2['fresh_count']}")

    # 17. Monetizer Funnel — UTM + YMYL Sanitizer
    fun = build_funnel_cta(
        "butterfly_academy",
        "Butterfly Academy YT",
        "Stop Hunt Liquidity Trap",
        lesson_hook="Learn guaranteed returns with interactive charts",
    )
    ok_fun = (
        fun["ok"]
        and "utm_source=youtube" in fun["tracked_url"]
        and "guaranteed returns" not in fun["pinned_comment"].lower()
        and fun["ymyl_sanitized_count"] == 1
        and "not financial advice" in fun["pinned_comment"].lower()
    )
    record("17. [Part 3] Monetizer UTM & YMYL-Safe CTA", ok_fun, f"sanitized={fun['ymyl_sanitized_count']}")

    print(f"\n=== PART 3 AUDIT SUMMARY: {passed} PASS / {failed} FAIL ===")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
