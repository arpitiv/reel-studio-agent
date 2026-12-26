"""CLI runner: Deep 5-Pass (or Fast) 30-Episode Season Planner + Channel Binding + Telegram Alert."""
import os
import sys
import json
import argparse
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from anime_engine.showrunner import (
    plan_deep_30_episode_season,
    plan_30_episode_season,
    archive_channel_season,
)
from anime_engine.key_pool import send_telegram_message


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel-id", default="ch1")
    ap.add_argument("--season-id", default="")
    ap.add_argument("--category", default="action_romance")
    ap.add_argument("--flavor", default="savage_fast")
    ap.add_argument("--premise", default="")
    ap.add_argument("--mode", default="deep", choices=["deep", "fast"])
    ap.add_argument("--kill-reason", default="", help="If set, archives active season on this channel before planning")
    args = ap.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(root, "data")
    ch_path = os.path.join(data_dir, "channels.json")
    channels_doc = json.load(open(ch_path, encoding="utf-8")) if os.path.exists(ch_path) else {"version": "2.1", "channels": []}

    ch = next((c for c in channels_doc.get("channels", []) if c.get("id") == args.channel_id), None)
    prev_sid = (ch.get("active_season_id") or ch.get("active_series_id") or "").strip() if ch else ""
    if ch and prev_sid:
        reason = args.kill_reason.strip() or "Replaced with new season plan."
        print(f"[Plan] Archiving previous active season {prev_sid} on {args.channel_id}...")
        archive_channel_season(args.channel_id, reason, data_dir)
        channels_doc = json.load(open(ch_path, encoding="utf-8"))
        ch = next((c for c in channels_doc.get("channels", []) if c.get("id") == args.channel_id), None)

    season_id = args.season_id.strip() or f"{args.channel_id}_s_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}"
    print(f"[Plan] Starting {args.mode.upper()} 30-Ep Season Plan: {season_id} on {args.channel_id} ({args.category} / {args.flavor})")

    if args.mode == "deep":
        bible = plan_deep_30_episode_season(
            season_id=season_id,
            category_key=args.category,
            flavor_key=args.flavor,
            custom_premise=args.premise,
            data_dir=data_dir,
            channel_id=args.channel_id,
        )
    else:
        bible = plan_30_episode_season(
            season_id=season_id,
            category_key=args.category,
            flavor_key=args.flavor,
            custom_premise=args.premise,
            data_dir=data_dir,
            channel_id=args.channel_id,
        )

    # Bind new season to channel cleanly (canonical active_season_id + keep daily autopilot active!)
    if ch:
        ch["category"] = args.category
        ch["flavor"] = args.flavor
        ch["active_season_id"] = season_id
        ch["active_series_id"] = season_id
        ch["active_series_title"] = bible.get("title", season_id)
        ch["status"] = "active"
        ch["bible_approved"] = True
        ch["autopilot_enabled"] = True
        with open(ch_path, "w", encoding="utf-8") as f:
            json.dump(channels_doc, f, indent=2, ensure_ascii=False)

    # Also register entry shell in catalog.json so PWA sees it immediately
    cat_path = os.path.join(data_dir, "catalog.json")
    catalog = json.load(open(cat_path, encoding="utf-8")) if os.path.exists(cat_path) else {"seasons": {}}
    catalog.setdefault("seasons", {}).setdefault(season_id, {
        "season_id": season_id,
        "channel_id": args.channel_id,
        "title": bible.get("title", season_id),
        "category": args.category,
        "episodes": [],
    })
    with open(cat_path, "w", encoding="utf-8") as f:
        json.dump(catalog, f, indent=2, ensure_ascii=False)

    score = bible.get("critic_audit", {}).get("readiness_score", 9.0)
    ch_name = ch.get("name", args.channel_id) if ch else args.channel_id
    tg_msg = (
        f"🧠 30-EP SEASON BIBLE READY! ({args.mode.upper()})\n\n"
        f"📺 Channel: {ch_name}\n"
        f"🎬 Series: {bible.get('title')}\n"
        f"⭐ Critic Score: {score}/10\n"
        f"📝 Hook: {bible.get('logline', '')}\n\n"
        f"👉 Anime Studio app kholke review karo aur 'Finalize & Activate Autopilot' dabao — "
        f"uske baad daily {ch.get('schedule_time_ist', '18:00') if ch else '18:00'} IST pe khud video render hoga!"
    )
    send_telegram_message(tg_msg)
    print(f"[Plan] COMPLETE: {season_id} ({bible.get('title')})")


if __name__ == "__main__":
    main()
