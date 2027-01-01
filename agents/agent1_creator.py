import argparse
import datetime
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "agents"))
from agent3_watchdog import format_ceo_dispatch, send_email_alert, send_telegram
from story_room import advance_series_state, call_gemini_json, create_approved_script, load_json, log_mistake, sanitize_err, save_json
from song_reel_v23 import mark_song_posted, pick_scheduled_song_for_brand
from video_producer import produce_and_publish, produce_and_publish_anime, produce_and_publish_kage_mascot



def aira_autonomous_self_heal(brand: dict, config: dict, err_txt: str, history: dict) -> str:
    """
    AIRA Chief of Staff Autonomous Self-Healing Power:
    When a brand hits a style-clash abort or 2 consecutive failures while the founder is offline,
    AIRA diagnoses the root cause and patches studio-config.json safely for the next run.
    """
    low_err = (err_txt or "").lower()
    # NEVER rewrite art_style/character_bible on OAuth, token, network, quota, or Python runtime errors!
    if any(k in low_err for k in ("invalid_grant", "unauthorized", "401", "403", "429", "503", "quota", "token", "credential", "nameerror", "typeerror", "broken pipe", "ffmpeg", "timeout")):
        return ""
    is_style_err = any(k in low_err for k in ("style", "vector", "cartoon", "photoreal", "duplicat", "vision gate"))
    if not is_style_err:
        return ""
    try:
        model = config.get("global", {}).get("gemini_model", "gemini-3.8-flash")
        fallbacks = config.get("global", {}).get("gemini_fallback_models", ["gemini-3.5-flash-lite"])
        prompt = f"""You are AIRA (Chief of Staff) exercising Autonomous Self-Healing on '{brand['name']}'.
FAILURE REASON: {err_txt}
CURRENT ART STYLE: {brand.get('art_style')}
CURRENT CHARACTER BIBLE: {brand.get('character_bible')}

Diagnose why the free 4-step FLUX image model failed and return a SAFE, FLUX-NATIVE fix so the next run passes >=8/10 without human help.
Rule: Never mix '2D flat-vector' with realistic human skin/age descriptors. Prefer cohesive 'Cinematic 35mm realistic Indian film still' OR pure stylized anime without photo descriptors.
Return ONLY valid JSON:
{{
  "art_style": "Improved cohesive art_style string",
  "character_bible": "Improved positive character_bible string aligned with art_style",
  "heal_summary": "1 crisp sentence explaining what AIRA fixed"
}}"""
        fix = call_gemini_json(prompt, model, fallbacks, temperature=0.3)
        if fix.get("art_style"):
            brand["art_style"] = str(fix["art_style"]).strip()[:240]
        if fix.get("character_bible"):
            brand["character_bible"] = str(fix["character_bible"]).strip()[:260]
        note = str(fix.get("heal_summary") or "AIRA auto-repaired art_style & character_bible for FLUX stability.")[:180]
        log_mistake("AIRA-SELF-HEAL", brand["id"], note)
        print(f"[AIRA AUTONOMOUS SELF-HEAL] {brand['id']}: {note}")
        return note
    except Exception as exc:
        print(f"[AIRA SELF-HEAL WARN] {sanitize_err(exc)[:140]}")
        return ""

def run_brand(brand: dict, config: dict, history: dict, insights: dict, custom_topic: str = "", skip_jitter: bool = False, force_song: bool = False, story_ad_mode: bool = False) -> dict:
    if brand.get("story_ad_only"):
        ist_now = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=5, minutes=30)
        allowed_days = brand.get("story_ad_days") or [0, 1, 2, 3, 4, 5, 6]
        if (not custom_topic) and (ist_now.weekday() not in allowed_days):
            print(f"[ALTERNATE SLOT v36.3] {brand['id']} rests on IST weekday {ist_now.weekday()} (runs on {allowed_days}).")
            return {"brand_id": brand["id"], "brand_name": brand["name"], "status": "skipped_alternate_day"}
        story_ad_mode = True
    elif story_ad_mode and not config.get("global", {}).get("butterfly_production_enabled", False):
        print(f"[PAUSED v36.3] Legacy Sunday Butterfly Story-Ad paused — skipping {brand['id']}.")
        return {"brand_id": brand["id"], "brand_name": brand["name"], "status": "paused_butterfly"}
    is_kage = (brand.get("content_engine") == "kage_mascot_21day" or brand.get("engine_mode") == "kage_mascot_21day") and not story_ad_mode and not force_song
    is_anime = (brand.get("content_engine") == "anime_series") and not story_ad_mode and not force_song
    mode_tag = " [KAGE MASCOT 21-DAY ENGINE]" if is_kage else (" [PATH-1 STANDALONE ANIME]" if is_anime else " [NORMAL]")
    print(f"\n=== [AIRA STUDIO OS v36.0]{mode_tag} Brand: {brand['id']} ({brand['name']}) ===")

    if is_kage:
        plan, prod = produce_and_publish_kage_mascot(brand, config, custom_topic=custom_topic, skip_jitter=skip_jitter)
        render_meta = prod["render_meta"]
        pub_results = prod["publish"]
    elif is_anime:
        plan, prod = produce_and_publish_anime(brand, config, custom_topic=custom_topic, skip_jitter=skip_jitter)
        render_meta = prod["render_meta"]
        pub_results = prod["publish"]
    else:
        # Department 1: Song Vault Weekly Autopilot (Tue/Thu/Sun) -> falls back cleanly to Story Room
        plan = None
        if not custom_topic and not story_ad_mode:
            plan = pick_scheduled_song_for_brand(brand, history, force_song=force_song)
        if plan is not None:
            print(f"[SONG VAULT v24.0] Scheduled rap reel selected: {plan['song_id']} -> {plan['title']}")
        else:
            plan = create_approved_script(brand, config, history, insights, custom_topic, story_ad_mode=story_ad_mode)

        # Department 2: Video Producer (Lyra Fast-Cut Cinema + Locked Voice/Style + 2-Pass AIRA Vision Gate)
        prod = produce_and_publish(brand, config, plan, skip_jitter=skip_jitter)
        render_meta = prod["render_meta"]
        pub_results = prod["publish"]

    if plan.get("song_mode"):
        mark_song_posted(plan["song_id"], brand["id"])
    else:
        if not custom_topic and brand.get("custom_topic_queue"):
            brand["custom_topic_queue"].pop(0)
        advance_series_state(brand, plan)

    audit = plan.get("aira_audit") or {}
    first_hook = (
        (plan.get("hook_line1", "") + " " + plan.get("hook_line2", "")).strip()
        if plan.get("hook_line1")
        else (plan.get("beats", [{}])[0].get("caption_line", ""))[:80]
    )
    entry = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "brand_id": brand["id"],
        "blueprint_id": plan.get("blueprint_id", "original"),
        "song_mode": bool(plan.get("song_mode", False)),
        "story_ad_mode": bool(story_ad_mode),
        "song_id": plan.get("song_id", ""),
        "title": plan["title"],
        "hook": first_hook,
        "caption": plan.get("caption", plan["title"]),
        "tags": plan.get("tags", []),
        "topic": plan.get("topic", ""),
        "summary": plan.get("summary", ""),
        "template": brand.get("template", ""),
        "recovery_mode": plan.get("recovery_mode", False),
        "duration": render_meta["duration"],
        "beats_count": render_meta.get("beats_count", len(plan.get("beats", []))),
        "quality_score": audit.get("overall_score", 8),
        "visual_score": render_meta.get("visual_score", 8),
        "visual_fixes": render_meta.get("visual_fixes", 0),
        "aira_verdict": (plan.get("council") or {}).get("aira_verdict", ""),
        "image_providers": render_meta["providers"],
        "tts_engine": render_meta.get("tts_engine", "gemini"),
        "publish": pub_results,
        "metrics": {"views": None, "likes": None, "comments": None},
    }
    history.setdefault("reels", []).append(entry)
    limit = int(config["global"].get("keep_history_limit", 1200))
    history["reels"] = history["reels"][-limit:]
    print(f"[DONE] {brand['id']} -> Script {entry['quality_score']}/10 · Visual {entry['visual_score']}/10 · {entry['beats_count']} cuts · {json.dumps(pub_results)}")
    return {
        "brand_id": brand["id"],
        "brand_name": brand["name"],
        "status": "ok",
        "title": plan["title"],
        "duration": render_meta["duration"],
        "beats_count": entry["beats_count"],
        "quality_score": entry["quality_score"],
        "visual_score": entry["visual_score"],
        "visual_fixes": entry["visual_fixes"],
        "publish": pub_results,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--brand", default="", help="Run a specific brand_id only")
    parser.add_argument("--topic", default="", help="Override topic for manual run")
    parser.add_argument("--now", action="store_true", help="Skip human jitter delay / manual trigger")
    parser.add_argument("--song-mode", action="store_true", help="Force Song Vault reel mode for targeted brand(s)")
    parser.add_argument("--story-ad", action="store_true", help="Run weekly unique emotional Butterfly Story-Ad (85% story + 15% natural mention)")
    parser.add_argument("--trial", action="store_true", help="Trial Mode: render & vault preview ONLY — ZERO upload to YouTube/Instagram/Facebook")
    args = parser.parse_args()

    cfg_path = ROOT / "studio-config.json"
    hist_path = ROOT / "data/history.json"
    ins_path = ROOT / "data/insights.json"

    config = load_json(cfg_path, {})
    history = load_json(hist_path, {"reels": []})
    insights = load_json(ins_path, {"brand_insights": {}})

    # v32.0 Global Pause Kill-Switch & Trial Mode
    if config.get("global", {}).get("pause_all_autopilot", False) and not args.now:
        print("[PAUSE ALL ACTIVE] Scheduled autopilot paused via Studio Master Control.")
        return
    if args.trial or os.environ.get("TRIAL_MODE", "").strip().lower() in ("1", "true", "yes"):
        config.setdefault("global", {})["trial_mode"] = True
        print("[TRIAL MODE ACTIVE] Rendering for Vault/Telegram preview ONLY — YT/IG/FB upload blocked.")

    # Respect Study Mode on scheduled cron runs (manual --now test runs remain allowed!)
    if config.get("global", {}).get("study_mode", False) and not args.now:
        print("[STUDY MODE ACTIVE] Scheduled auto-publish paused while All-5 Team Study is active. Use 'Generate Now' for manual test reels.")
        return

    brands = config.get("brands", [])
    targets = [b for b in brands if b["id"] == args.brand] if args.brand else [b for b in brands if b.get("enabled")]
    if not targets:
        print("No enabled brands matched.")
        return

    run_results = []
    for b in targets:
        try:
            run_results.append(run_brand(b, config, history, insights, custom_topic=args.topic, skip_jitter=args.now, force_song=args.song_mode, story_ad_mode=args.story_ad))
        except Exception as exc:
            err_txt = sanitize_err(exc)[:300]
            print(f"[ERROR] Brand {b['id']} failed: {err_txt}")
            history.setdefault("reels", []).append({
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "brand_id": b["id"],
                "title": "FAILED_RUN",
                "error": err_txt,
            })
            heal_note = aira_autonomous_self_heal(b, config, err_txt, history)
            run_results.append({
                "brand_id": b["id"],
                "brand_name": b["name"],
                "status": "error",
                "error": err_txt[:150],
                "heal_note": heal_note,
            })
        # Incremental save after EVERY brand so no completed reel is ever lost on timeout!
        save_json(hist_path, history)
        save_json(cfg_path, config)

    save_json(hist_path, history)
    save_json(cfg_path, config)

    ok_runs = [r for r in run_results if r["status"] == "ok"]
    err_runs = [r for r in run_results if r["status"] != "ok"]
    items = []
    for r in ok_runs:
        pub = r.get("publish") or {}
        live_ch = [k.upper() for k in ("vault", "drive", "instagram", "facebook", "youtube") if (pub.get(k) or {}).get("status") == "ok"]
        fix_str = f" · {r.get('visual_fixes')} fix" if r.get("visual_fixes") else ""
        bname = r.get("brand_name") or r.get("brand_id") or "Channel"
        items.append(
            f"{bname}: '{r.get('title', 'Untitled')}' ({r.get('duration', 0)}s · {r.get('beats_count', 0)} cuts · Script {r.get('quality_score', '-')}/10 · Visual {r.get('visual_score', '-')}/10{fix_str} · {', '.join(live_ch) or 'Vault'})"
        )
    for r in err_runs:
        bname = r.get("brand_name") or r.get("brand_id") or "Channel"
        err_detail = r.get("error") or r.get("reason") or r.get("message") or r.get("status") or "Unknown failure"
        h_str = f" | AIRA AUTO-HEALED: {r.get('heal_note')}" if r.get("heal_note") else ""
        items.append(f"{bname} BLOCKED/FAILED: {err_detail}{h_str}")

    if not err_runs:
        tg, plain = format_ceo_dispatch(
            "Daily Production Mission Accomplished",
            f"ALL {len(ok_runs)} CHANNEL BATCH APPROVED",
            items,
            "Boardroom Council + AIRA Script & 2-Pass Vision Gates passed. Ready in your Private Vault.",
        )
        subj = "AIRA Studio OS · Daily Production Complete"
    else:
        tg, plain = format_ceo_dispatch(
            "Daily Production Report (Quality / System Alert)",
            f"{len(ok_runs)} OK · {len(err_runs)} BLOCKED",
            items,
            "Mistakes Notebook updated. Open Boardroom to review or retry.",
        )
        subj = "AIRA Studio OS · Production Alert"
    # V35_TELEGRAM_HQ_ROUTING: Minor OK logs -> muted #war-room-logs | Major errors -> unmuted #alerts-major
    try:
        from agents.telegram_hq_boardroom import TelegramHQBoardroom
        _hq = TelegramHQBoardroom()
        if _hq.bot_token and _hq.chat_id:
            if not err_runs:
                _hq.log_minor_event("Agent1", f"Batch complete: {len(ok_runs)} OK | " + " ; ".join(items)[:600])
            else:
                import html as _html
                _hq.send_to_topic(
                    "alerts-major",
                    f"<b>Agent 1 Production Alert</b> ({len(ok_runs)} OK · {len(err_runs)} BLOCKED)\n" + _html.escape("\n".join(items[:6])),
                    silent=False,
                )
        else:
            send_telegram(tg)
    except Exception:
        send_telegram(tg)
    send_email_alert(subj, plain)
    if err_runs and not ok_runs:
        sys.exit(1)


if __name__ == "__main__":
    main()
