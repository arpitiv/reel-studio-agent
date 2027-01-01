#!/usr/bin/env python3
"""
AIRA Studio OS v34.0 — Strict 22-Gate Full Empire Finale Audit Suite
====================================================================
End-to-end verification of ALL 4 Parts (v33.0 -> v34.0) before final release:
  1-4. Full py_compile, JSON configs, PWA v34.0 parity + 16-Agent Map, JS node --check
  5-10. Part 1 & Part 2 regression gates (Failover, TTS, Audio, MP4, Vex 3x3, Zed Council, Sensei, Soren)
  11-17. Part 3 regression gates (SQLite Memory, Telegram 4-Topic HQ, Commands/1-Tap, Dispatcher Rotator/Stagger, Hunter 0% Repeat, Monetizer UTM)
  18. [Part 4] Pulse X Autoposter (YMYL safe, <=280 chars, mock 201 publish + duplicate block)
  19. [Part 4] VideoLingo Dubbing & SRT Splitter (<=42 char/line valid .srt + India/Global package)
  20. [Part 4] Nova A/B Thumbnail Studio (real 1280x720 Variant A & B JPEGs + CTR score >=8.5)
  21. [Part 4] 16-Agent Empire Manifest (exact 16 agents + every module exists on disk)
  22. [Part 4] Skills Catalog v34.0.0 integrity (every referenced module/file exists on disk)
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
from agents.nova_thumbnail_studio import generate_ab_thumbnails
from agents.patch_motion_renderer import render_patch_video
from agents.pulse_x_autoposter import PulseXAutoposter, build_x_thread
from agents.quality_council import evaluate_with_quality_council
from agents.rinnsal_sqlite_memory import AiraSQLiteMemory
from agents.sensei_repo_scout import run_daily_scout
from agents.soren_retention_loop import analyze_retention_curve
from agents.telegram_hq_boardroom import TelegramHQBoardroom
from agents.tts_multivoice_engine import synthesize_multivoice_script
from agents.vex_contact_sheet_qa import build_contact_sheet_and_audit
from agents.videolingo_dubbing import build_multilang_dub_package, timeline_to_srt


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

    # 3. PWA v34.0 Parity + 16-Agent Live Map
    idx_txt = (ROOT / "studio" / "index.html").read_text(encoding="utf-8")
    sw_txt = (ROOT / "studio" / "sw.js").read_text(encoding="utf-8")
    pwa_ok = (
        "<title>AIRA Studio OS v37.2</title>" in idx_txt
        and "v37.2 · 16-Agent + Ad Studio HQ" in idx_txt
        and "mountEmpireAgentMapV34" in idx_txt
        and ".mc-panel" in idx_txt
        and "dispatchAdStudio" in idx_txt
        and "class=\"page hidden\" id=\"viewAds\"" in idx_txt
        and "aira-studio-os-v37-2-0" in sw_txt
    )
    record("3. PWA v37.2 Parity + Master Control CSS + Ad Studio", pwa_ok, "index.html & sw.js locked to v37.2")

    # 4. JS Syntax Check (node --check)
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

    # 5-10. Part 1 & Part 2 Regressions
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        def _mock_llm(u, h, p, t):
            auth = h.get("Authorization", "")
            if "nvidia.com" in u or "groq_k1" in auth:
                return 429, "rate_limit"
            if "api.groq.com" in u and "groq_k2" in auth:
                return 200, json.dumps({"choices": [{"message": {"content": "ok_groq2"}}], "usage": {"total_tokens": 22}})
            if "models.github.ai" in u or "api.cloudflare.com" in u:
                return 200, json.dumps({"choices": [{"message": {"content": "ok_fallback"}}], "usage": {"total_tokens": 18}})
            return 500, "unexpected"

        router = LLMFailoverRouter(state_path=tdir / "llm.json", cooldown_s=1, transport=_mock_llm)
        r_llm = router.chat([{"role": "user", "content": "hi"}], env={"NVIDIA_API_KEY": "nv1", "GROQ_API_KEY": "groq_k1", "GROQ_API_KEY_2": "groq_k2"})
        r_gh = router.chat([{"role": "user", "content": "hi"}], order=["github_models"], env={"GITHUB_TOKEN": "gh_tok"})
        r_cf = router.chat([{"role": "user", "content": "hi"}], order=["cloudflare_ai"], env={"CF_ACCOUNT_ID": "acc123", "CF_API_TOKEN": "cf_tok"})
        ok_llm = (
            r_llm["ok"] and r_llm["provider"] == "groq" and r_llm.get("key_slot") == 2 and r_llm.get("model") == "openai/gpt-oss-120b"
            and r_gh["ok"] and r_gh["provider"] == "github_models"
            and r_cf["ok"] and r_cf["provider"] == "cloudflare_ai"
        )
        record("5. [Reg P1] 6-Provider Multi-Key LLM Failover", ok_llm, f"groq_slot={r_llm.get('key_slot')}, gh={r_gh['ok']}, cf={r_cf['ok']}")

        v_wav = tdir / "v.wav"
        r_tts = synthesize_multivoice_script("[Narrator] Watch this level.\n[Kuro] Liquidity trap!", v_wav, work_dir=tdir / "t", allow_tone_fallback=True)
        plan = build_split_beat_plan(r_tts.get("total_duration_s", 3.0), 2, mode="anime", beat_timestamps=detect_beats(v_wav))
        m_wav = tdir / "m.wav"
        r_mix = mix_voice_bgm_sfx(v_wav, m_wav, bgm_path=next((ROOT / "assets" / "bgm").glob("*.mp3"), None), sfx_cues=plan)
        mp4 = tdir / "v.mp4"
        r_vid = render_patch_video(
            [
                {"badge": "BUTTERFLY", "title": "Motion Card A", "subtitle": "Finale test", "caption": "Check one", "duration_s": 1.5, "mode": "butterfly_motion"},
                {"badge": "ANIME", "title": "Impact Card B", "subtitle": "Finale test", "caption": "Check two", "duration_s": 1.5, "mode": "anime_25d", "impact_flash": True},
            ],
            mp4, audio_path=m_wav, width=540, height=960, fps=30,
        )
        r_vex = build_contact_sheet_and_audit(mp4, contact_sheet_out=tdir / "sheet.jpg")
        record("6. [Reg P1] Audio + 30fps MP4 Pipeline", r_tts["ok"] and r_mix["ok"] and r_vid["ok"])
        record("7. [Reg P2] Vex 3x3 Contact-Sheet QA", r_vex["approved"], f"score={r_vex['score']}")

        r_council = evaluate_with_quality_council(
            {
                "channel_id": "ch_fin",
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

        # 19. VideoLingo SRT + Multi-Lang Dub Package
        srt_path = tdir / "captions.srt"
        r_srt = timeline_to_srt(r_tts["timeline"], srt_path, max_chars=42)
        srt_txt = srt_path.read_text(encoding="utf-8") if srt_path.exists() else ""
        r_dub = build_multilang_dub_package("[Narrator] Rukho.", source_lang="hi", target_lang="en", translated_script="[Narrator] Wait.")
        record(
            "19. [Part 4] VideoLingo Dubbing & SRT",
            r_srt["ok"] and r_srt["cue_count"] >= 2 and "-->" in srt_txt and r_dub["ok"],
            f"cues={r_srt['cue_count']}, target={r_dub['target_lang']}",
        )

    # 11-18. Part 3 Regressions + Pulse X Autoposter
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        mem = AiraSQLiteMemory(db_path=tdir / "hq.db")
        lid = mem.add_lesson("Zed", "Hook too slow", "Start mid-conflict <1.2s")
        record("11. [Reg P3] SQLite Memory", lid > 0)

        sent_tg = []
        hq = TelegramHQBoardroom(
            memory=mem, bot_token="123:T", chat_id="-1001",
            topic_ids={"alerts-major": 1, "daily-briefing": 2, "sensei-upgrades": 3, "war-room-logs": 4},
            transport=lambda u, p: (sent_tg.append(p) or (200, '{"ok":true}')),
        )
        r_m = hq.log_minor_event("Ryu", "ok")
        r_a = hq.post_major_approval_card("ap1", "Upgrade", "Body", topic="sensei-upgrades")
        record("12. [Reg P3] Telegram 4-Topic Routing", r_m["ok"] and r_a["ok"] and sent_tg[0]["disable_notification"] is True)
        record("13. [Reg P3] Telegram 1-Tap Approve", hq.handle_callback("approve:ap1")["action"] == "APPROVED")

        disp = MultiProjectYTDispatcher(project_ids=["gcp_1", "gcp_2"], quota_path=tdir / "q.json", schedule_path=tdir / "s.json")
        t0 = dt.datetime(2026, 12, 30, 8, 0, tzinfo=dt.timezone.utc)
        for i in range(6):
            disp.allocate_upload_slot(f"c{i}", f"v{i}", now_utc=t0)
        r7 = disp.allocate_upload_slot("c6", "v6", now_utc=t0)
        record("14. [Reg P3] Dispatcher gcp_1 -> gcp_2", r7["allocated"] and r7["project_id"] == "gcp_2")
        record("15. [Reg P3] Dispatcher Anti-Spam Stagger", disp.allocate_upload_slot("c0", "vfast", now_utc=t0 + dt.timedelta(minutes=5))["status"] == "DEFERRED_STAGGER")

        batch = [{"source": "reddit", "title": "student investing beginner trading question", "url": "https://r/1"}]
        h1, h2 = harvest_butterfly_leads(batch, memory=mem), harvest_butterfly_leads(batch, memory=mem)
        record("16. [Reg P3] Hunter 0% Repeat Leads", h1["fresh_count"] == 1 and h2["fresh_count"] == 0)

        fun = build_funnel_cta("butterfly_academy", "BF YT", "Stop Hunt", "guaranteed returns study")
        record("17. [Reg P3] Monetizer UTM & YMYL Safe", fun["ok"] and fun["ymyl_sanitized_count"] == 1)

        # 18. Pulse X Autoposter
        tweets = build_x_thread("2008 Repo Crash — Guaranteed Returns Myth", "Liquidity freezes before prices crash.", "https://youtu.be/abc")
        pulse = PulseXAutoposter(
            memory=mem, bearer_token="TEST_BEARER", max_posts_per_day=5,
            transport=lambda u, h, p: (201, json.dumps({"data": {"id": "999"}})),
        )
        p1 = pulse.publish_thread("2008_repo_crash", tweets)
        p2 = pulse.publish_thread("2008_repo_crash", tweets)
        ok_pulse = (
            p1["ok"] and len(p1["posted_ids"]) == 3
            and all(len(tw) <= 280 for tw in tweets)
            and "guaranteed returns" not in tweets[0].lower()
            and p2["status"] == "DUPLICATE_BLOCKED"
        )
        record("18. [Part 4] Pulse X Autoposter & Dedup", ok_pulse, f"tweets={len(p1.get('posted_ids', []))}, dup_blocked={p2.get('status')}")

    # 20. Nova A/B Thumbnail Studio (1280x720)
    with tempfile.TemporaryDirectory() as td:
        th = generate_ab_thumbnails("THE 90% TRAP", Path(td), badge_text="BUTTERFLY", metric_callout="-42%")
        ok_th = (
            th["ok"]
            and th["variant_a"]["size"] == "1280x720"
            and th["variant_b"]["size"] == "1280x720"
            and th["variant_a"]["score"] >= 8.5
            and th["variant_b"]["score"] >= 8.5
        )
        record(
            "20. [Part 4] Nova A/B 1280x720 Thumbnails",
            ok_th,
            f"winner={th['winner']}, A={th['variant_a']['score']}/10, B={th['variant_b']['score']}/10",
        )

    # 21. 16-Agent Empire Manifest Integrity
    emp = json.loads((ROOT / "config" / "empire_agents_map.json").read_text(encoding="utf-8"))
    missing_mods = [a["module"] for a in emp.get("agents", []) if not (ROOT / a["module"]).exists()]
    record(
        "21. [Part 4] 16-Agent Empire Manifest",
        len(emp.get("agents", [])) == 16 and not missing_mods,
        f"agents={len(emp.get('agents', []))}, missing_modules={len(missing_mods)}",
    )

    # 22. Skills Catalog v34.0.0 Integrity
    cat = json.loads((ROOT / "config" / "skills_catalog.json").read_text(encoding="utf-8"))
    missing_sk = []
    for sk in cat.get("skills", []):
        ref = sk.get("module") or sk.get("file")
        if ref and not (ROOT / ref).exists():
            missing_sk.append(ref)
    record(
        "22. [Part 4] Skills Catalog v34.0.0 Integrity",
        cat.get("version") == "34.0.0" and not missing_sk,
        f"skills={len(cat.get('skills', []))}, missing={len(missing_sk)}",
    )


    # 23. [v35.0] Live Pipeline Wiring (story_room + video_producer + agent1 + daily_creator.yml)
    sr_t = (ROOT / "agents" / "story_room.py").read_text(encoding="utf-8")
    vp_t = (ROOT / "agents" / "video_producer.py").read_text(encoding="utf-8")
    a1_t = (ROOT / "agents" / "agent1_creator.py").read_text(encoding="utf-8")
    dc_t = (ROOT / ".github" / "workflows" / "daily_creator.yml").read_text(encoding="utf-8")
    tb_t = (ROOT / ".github" / "workflows" / "telegram_daily_briefing.yml").read_text(encoding="utf-8")
    wire_ok = (
        "V35_PERMANENT_FAILOVER_HOOK" in sr_t
        and vp_t.count("_run_v35_pre_upload_shield_and_qa(") >= 2
        and "V35_TELEGRAM_HQ_ROUTING" in a1_t
        and "models: read" in dc_t
        and "NVIDIA_API_KEY" in dc_t
        and "GROQ_API_KEY_2" in dc_t
        and "TELEGRAM_HQ_CHAT_ID" in dc_t
        and "data/history.json" in tb_t
    )
    record("23. [v35.0] Live Pipeline Wiring", wire_ok, "story_room + video_producer(2x) + agent1 + daily_creator + briefing")


    # 24. [v35.1] Telegram 1-Tap Listener & Live Commands
    from agents.telegram_hq_listener import TelegramHQListener
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        cfg_f = tdir / "cfg.json"
        cfg_f.write_text(json.dumps({"global": {"pause_all_autopilot": False}, "brands": [{"id": "b1", "enabled": True}]}), encoding="utf-8")
        calls = []
        mock_updates = [
            {"update_id": 100, "message": {"chat": {"id": -9999}, "text": "/pause"}},
            {"update_id": 101, "callback_query": {"id": "cq1", "data": "approve:sensei_demo", "message": {"chat": {"id": -1006065840238}, "message_thread_id": 5}}},
            {"update_id": 102, "message": {"chat": {"id": -1006065840238}, "message_thread_id": 4, "text": "/pause"}},
            {"update_id": 103, "message": {"chat": {"id": -1006065840238}, "message_thread_id": 4, "text": "/status"}},
            {"update_id": 104, "message": {"chat": {"id": -1006065840238}, "message_thread_id": 4, "text": "/resume"}},
        ]
        def _mock_tg(url, payload):
            calls.append((url.rsplit("/", 1)[-1], payload))
            if url.endswith("/getUpdates"):
                return 200, json.dumps({"ok": True, "result": mock_updates})
            return 200, json.dumps({"ok": True, "result": True})

        lis = TelegramHQListener(
            bot_token="123:T",
            hq_chat_id="-1006065840238",
            offset_path=tdir / "off.json",
            config_path=cfg_f,
            history_path=tdir / "hist.json",
            approved_upgrades_path=tdir / "upg.json",
            memory=AiraSQLiteMemory(db_path=tdir / "hq.db"),
            api_call=_mock_tg,
        )
        r_lis = lis.poll_once()
        final_cfg = json.loads(cfg_f.read_text(encoding="utf-8"))
        upg = json.loads((tdir / "upg.json").read_text(encoding="utf-8"))
        ok_lis = (
            r_lis["ok"]
            and r_lis["last_update_id"] == 104
            and r_lis["processed_count"] == 4
            and final_cfg["global"]["pause_all_autopilot"] is False
            and upg["decisions"][0]["approval_id"] == "sensei_demo"
            and any(m == "answerCallbackQuery" for m, _ in calls)
        )
        record("24. [v35.1] Telegram 1-Tap Listener", ok_lis, f"processed={r_lis['processed_count']}, offset={r_lis['last_update_id']}")

    print(f"\n=== FINALE v36.4 AUDIT SUMMARY: {passed} PASS / {failed} FAIL ===")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
