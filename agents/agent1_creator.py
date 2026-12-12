import argparse
import datetime
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))
from agent3_watchdog import format_ceo_dispatch, send_email_alert, send_telegram
from story_room import advance_series_state, create_approved_script, load_json, sanitize_err, save_json
from video_producer import produce_and_publish


def run_brand(brand: dict, config: dict, history: dict, insights: dict, custom_topic: str = "", skip_jitter: bool = False) -> dict:
    print(f"\n=== [AIRA STUDIO OS v3.3] Brand: {brand['id']} ({brand['name']}) ===")
    # Department 1: Story Room (Kael + Soren Intel + Playbook + Board Council Vote + AIRA Hard >=8/10 Gate)
    plan = create_approved_script(brand, config, history, insights, custom_topic)

    # Department 2: Video Producer (Lyra Fast-Cut Cinema + Locked Voice/Style + 2-Pass AIRA Vision Gate)
    prod = produce_and_publish(brand, config, plan, skip_jitter=skip_jitter)
    render_meta = prod["render_meta"]
    pub_results = prod["publish"]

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
    args = parser.parse_args()

    cfg_path = ROOT / "studio-config.json"
    hist_path = ROOT / "data/history.json"
    ins_path = ROOT / "data/insights.json"

    config = load_json(cfg_path, {})
    history = load_json(hist_path, {"reels": []})
    insights = load_json(ins_path, {"brand_insights": {}})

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
            run_results.append(run_brand(b, config, history, insights, custom_topic=args.topic, skip_jitter=args.now))
        except Exception as exc:
            err_txt = sanitize_err(exc)[:300]
            print(f"[ERROR] Brand {b['id']} failed: {err_txt}")
            history.setdefault("reels", []).append({
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "brand_id": b["id"],
                "title": "FAILED_RUN",
                "error": err_txt,
            })
            run_results.append({
                "brand_id": b["id"],
                "brand_name": b["name"],
                "status": "error",
                "error": err_txt[:150],
            })

    save_json(hist_path, history)
    save_json(cfg_path, config)

    ok_runs = [r for r in run_results if r["status"] == "ok"]
    err_runs = [r for r in run_results if r["status"] != "ok"]
    items = []
    for r in ok_runs:
        pub = r.get("publish") or {}
        live_ch = [k.upper() for k in ("vault", "drive", "instagram", "facebook", "youtube") if (pub.get(k) or {}).get("status") == "ok"]
        fix_str = f" · {r['visual_fixes']} fix" if r.get("visual_fixes") else ""
        items.append(
            f"{r['brand_name']}: '{r['title']}' ({r['duration']}s · {r['beats_count']} cuts · Script {r['quality_score']}/10 · Visual {r['visual_score']}/10{fix_str} · {', '.join(live_ch) or 'Vault'})"
        )
    for r in err_runs:
        items.append(f"{r['brand_name']} BLOCKED/FAILED: {r['error']}")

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
    send_telegram(tg)
    send_email_alert(subj, plain)


if __name__ == "__main__":
    main()
