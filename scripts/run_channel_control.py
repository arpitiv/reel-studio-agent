"""CLI runner: Mid-Season Channel Controls (Archive, Pivot Remaining Episodes, Finalize & Activate Autopilot, Pause/Resume, Schedule)."""
import os
import sys
import json
import argparse
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from anime_engine.showrunner import archive_channel_season, pivot_remaining_episodes, plan_deep_30_episode_season
from anime_engine.key_pool import send_telegram_message


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--channel-id", required=True)
    ap.add_argument(
        "--action",
        required=True,
        choices=["archive", "kill_and_reboot", "pivot", "approve_and_activate", "pause", "resume", "update_schedule"],
    )
    ap.add_argument("--reason", default="")
    ap.add_argument("--from-ep", type=int, default=1)
    ap.add_argument("--schedule-time-ist", default="")
    ap.add_argument("--autopilot-enabled", default="")
    args = ap.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(root, "data")
    ch_path = os.path.join(data_dir, "channels.json")
    doc = json.load(open(ch_path, encoding="utf-8"))
    ch = next((c for c in doc.get("channels", []) if c.get("id") == args.channel_id), None)
    if not ch:
        raise ValueError(f"Channel not found: {args.channel_id}")


    if args.action == "kill_and_reboot":
        old_title = ch.get("active_series_title") or ch.get("active_series_id") or "Current Season"
        reason = args.reason or "Low retention — killed mid-season for fresh deep-research reboot."
        archive_channel_season(args.channel_id, reason, data_dir)
        new_sid = f"{args.channel_id}_s{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M')}"
        bible = plan_deep_30_episode_season(
            season_id=new_sid,
            category_key=ch.get("category", "mind_game"),
            flavor_key=ch.get("flavor", "dark_gritty"),
            custom_premise="",
            data_dir=data_dir,
            channel_id=args.channel_id,
        )
        doc2 = json.load(open(ch_path, encoding="utf-8"))
        for c2 in doc2.get("channels", []):
            if c2.get("id") == args.channel_id:
                c2["active_series_id"] = new_sid
                c2["active_series_title"] = bible.get("title", new_sid)
                c2["status"] = "active"
                c2["autopilot_enabled"] = True
        with open(ch_path, "w", encoding="utf-8") as f:
            json.dump(doc2, f, indent=2, ensure_ascii=False)
        send_telegram_message(
            f"🔥 SEASON KILLED & DEEP-REBOOTED\n"
            f"📺 {ch.get('name')}\n"
            f"🛑 Archived: {old_title}\n"
            f"✨ New Season: {bible.get('title', new_sid)} (30 Eps Ready)"
        )
        print(f"[Control] Kill & Reboot complete -> {new_sid}")
        return

    if args.action == "archive":
        old_title = ch.get("active_series_title") or ch.get("active_series_id") or "Current Season"
        archive_channel_season(args.channel_id, args.reason or "Stopped mid-season by creator.", data_dir)
        send_telegram_message(
            f"🛑 SEASON STOPPED & ARCHIVED\n"
            f"📺 {ch.get('name')}\n"
            f"🎬 {old_title}\n"
            f"📌 Reason saved: {args.reason or 'Stopped by creator'}"
        )
        print(f"[Control] Archived {old_title} on {args.channel_id}")
        return

    if args.action == "pivot":
        sid = ch.get("active_series_id")
        if not sid:
            raise ValueError(f"No active series on {args.channel_id} to pivot.")
        bible = pivot_remaining_episodes(sid, args.from_ep, args.reason or "Increase tension and sharper twists.", data_dir)
        send_telegram_message(
            f"🔄 MID-SEASON PIVOT COMPLETE!\n"
            f"📺 {ch.get('name')} · {bible.get('title')}\n"
            f"✍️ Rewrote Episodes {args.from_ep}–30 with new direction.\n"
            f"📝 Note: {args.reason}"
        )
        print(f"[Control] Pivoted {sid} from Ep {args.from_ep}")
        return

    if args.action == "approve_and_activate":
        sid = ch.get("active_series_id")
        if not sid:
            raise ValueError(f"No active series on {args.channel_id} to approve.")
        ch["bible_approved"] = True
        ch["autopilot_enabled"] = True
        ch["status"] = "active_autopilot"
        if args.schedule_time_ist.strip():
            ch["schedule_time_ist"] = args.schedule_time_ist.strip()
        bible_path = os.path.join(data_dir, "seasons", sid, "season_bible.json")
        if os.path.exists(bible_path):
            b = json.load(open(bible_path, encoding="utf-8"))
            b["status"] = "APPROVED_AUTOPILOT"
            b["approved_at"] = datetime.now(timezone.utc).isoformat()
            with open(bible_path, "w", encoding="utf-8") as f:
                json.dump(b, f, indent=2, ensure_ascii=False)
        with open(ch_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2, ensure_ascii=False)
        send_telegram_message(
            f"✅ SCRIPT FINALIZED & AUTOPILOT ON!\n"
            f"📺 {ch.get('name')} · {ch.get('active_series_title')}\n"
            f"⏰ Daily Auto-Render Time: {ch.get('schedule_time_ist')} IST\n"
            f"Har roz is time pe next episode khud render hoke Telegram pe aa jaayega!"
        )
        print(f"[Control] Approved & activated autopilot on {args.channel_id} at {ch.get('schedule_time_ist')} IST")
        return

    if args.action == "pause":
        ch["status"] = "paused"
        ch["autopilot_enabled"] = False
        with open(ch_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2, ensure_ascii=False)
        print(f"[Control] Paused {args.channel_id}")
        return

    if args.action == "resume":
        if ch.get("active_series_id") and ch.get("bible_approved"):
            ch["status"] = "active_autopilot"
            ch["autopilot_enabled"] = True
        elif ch.get("active_series_id"):
            ch["status"] = "ready"
        else:
            ch["status"] = "idle"
        with open(ch_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2, ensure_ascii=False)
        print(f"[Control] Resumed {args.channel_id}")
        return

    if args.action == "update_schedule":
        if args.schedule_time_ist.strip():
            ch["schedule_time_ist"] = args.schedule_time_ist.strip()
        if args.autopilot_enabled.lower() in ("true", "false"):
            want_on = args.autopilot_enabled.lower() == "true"
            ch["autopilot_enabled"] = want_on and bool(ch.get("bible_approved"))
            if ch["autopilot_enabled"]:
                ch["status"] = "active_autopilot"
            elif ch.get("status") == "active_autopilot":
                ch["status"] = "paused"
        with open(ch_path, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2, ensure_ascii=False)
        print(f"[Control] Updated schedule for {args.channel_id}: {ch.get('schedule_time_ist')} IST (enabled={ch.get('autopilot_enabled')})")


if __name__ == "__main__":
    main()
