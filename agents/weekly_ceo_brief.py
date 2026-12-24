#!/usr/bin/env python3
"""
AIRA Studio OS v23.6 — Monday 7:30 AM IST Weekly CEO Brief + 1-Year Keep-Alive Heartbeat.
Sends one crisp 5-6 line Telegram summary to Arpit:
  1. Videos shipped in the last 7 days
  2. Total live YouTube views & subscribers across all 6 channels
  3. #1 Winning Video of the Week
  4. Butterfly Academy CDN video progress (X / 192 videos live)
  5. System & OAuth health status
Also writes data/studio_heartbeat.json so GitHub Actions never hits the 60-day inactivity pause.
"""

import datetime
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))

BUTTERFLY_CDN_URL = "https://huggingface.co/datasets/airastudieo/butterfly-academy-cdn/resolve/main/butterfly_videos.json"
BUTTERFLY_TOTAL_TARGET = 192


def load_json(path: Path, default):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def fetch_butterfly_cdn_progress() -> str:
    try:
        req = urllib.request.Request(
            BUTTERFLY_CDN_URL,
            headers={"User-Agent": "AIRA-Studio-OS/23.6"},
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if isinstance(data, dict):
            # Support both {"videos": {...}} and direct chapter_id->entry dict
            vids = data.get("videos") if isinstance(data.get("videos"), (dict, list)) else data
            if isinstance(vids, dict):
                count = 0
                for val in vids.values():
                    if isinstance(val, list):
                        count += len(val)
                    elif isinstance(val, dict):
                        count += 1
            elif isinstance(vids, list):
                count = len(vids)
            else:
                count = 0
        elif isinstance(data, list):
            count = len(data)
        else:
            count = 0
        pct = round((count / BUTTERFLY_TOTAL_TARGET) * 100, 1) if BUTTERFLY_TOTAL_TARGET else 0.0
        return f"{count}/{BUTTERFLY_TOTAL_TARGET} videos live ({pct}%)"
    except Exception:
        return "CDN check skipped (offline/syncing)"


def send_telegram_brief(text: str) -> bool:
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not tok or not chat:
        print("[WEEKLY BRIEF] TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID not set; printed locally only.")
        return False
    try:
        payload = json.dumps({
            "chat_id": chat,
            "text": text,
            "disable_web_page_preview": True,
        }).encode("utf-8")
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{tok}/sendMessage",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status == 200
    except Exception as exc:
        print(f"[WEEKLY BRIEF WARN] Telegram send failed: {exc}")
        return False


def main():
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    week_ago = now_utc - datetime.timedelta(days=7)

    config = load_json(ROOT / "studio-config.json", {})
    history = load_json(ROOT / "data/history.json", {"reels": []})
    ch_stats = load_json(ROOT / "data/channel_stats.json", {})
    morning = load_json(ROOT / "data/morning_brief.json", {})

    brand_names = {b["id"]: b.get("name", b["id"]) for b in config.get("brands", [])}
    reels = history.get("reels") or []

    week_ok = []
    week_err = 0
    for r in reels:
        ts_raw = str(r.get("timestamp") or "")
        try:
            ts = datetime.datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=datetime.timezone.utc)
        except Exception:
            continue
        if ts >= week_ago:
            if r.get("title") == "FAILED_RUN" or r.get("error"):
                week_err += 1
            else:
                week_ok.append(r)

    # Find #1 winning video of the week (fallback to all-time top if metrics still syncing)
    def _views_of(item):
        try:
            return int((item.get("metrics") or {}).get("views") or 0)
        except Exception:
            return 0

    best_week = max(week_ok, key=_views_of) if week_ok else None
    if best_week and _views_of(best_week) > 0:
        b_name = brand_names.get(best_week.get("brand_id", ""), best_week.get("brand_id", ""))
        winner_line = f"{b_name} — \"{str(best_week.get('title', ''))[:42]}\" ({_views_of(best_week):,} views)"
    else:
        wv = load_json(ROOT / "data/winners_vault.json", {"winners": []}).get("winners") or []
        if wv:
            top = wv[0]
            b_name = brand_names.get(top.get("brand_id", ""), top.get("brand_id", ""))
            winner_line = f"{b_name} — \"{str(top.get('title', ''))[:42]}\" ({int(top.get('views') or 0):,} views)"
        else:
            winner_line = "Gathering first 7-day YouTube metrics"

    total_views = int(ch_stats.get("total_views") or 0)
    total_subs = int(ch_stats.get("total_subscribers") or 0)
    synced_ch = int(ch_stats.get("channels_synced") or 0)
    enabled_ch = sum(1 for b in config.get("brands", []) if b.get("enabled"))
    bf_progress = fetch_butterfly_cdn_progress()

    oauth_list = morning.get("oauth_health") or []
    oauth_bad = [x for x in oauth_list if "FAIL" in str(x.get("status", "")).upper() or "EXPIRED" in str(x.get("status", "")).upper()]
    health_str = "ALL GREEN" if not oauth_bad else f"{len(oauth_bad)} OAuth alert(s)"

    date_label = (now_utc + datetime.timedelta(hours=5, minutes=30)).strftime("%d %b %Y")
    brief_lines = [
        f"AIRA Monday CEO Brief ({date_label})",
        f"Shipped (7d): {len(week_ok)} videos ({week_err} failed) · {enabled_ch} channels active",
        f"Network Live: {total_views:,} views · {total_subs:,} subs ({synced_ch}/{enabled_ch} synced)",
        f"#1 Winner: {winner_line}",
        f"Butterfly CDN: {bf_progress}",
        f"System Health: {health_str} · 1-Yr Autopilot ON",
    ]
    brief_text = "\n".join(brief_lines)
    print(brief_text)

    tg_sent = send_telegram_brief(brief_text)

    heartbeat = {
        "last_brief_utc": now_utc.isoformat(),
        "date_ist": date_label,
        "shipped_7d": len(week_ok),
        "failed_7d": week_err,
        "total_views": total_views,
        "total_subscribers": total_subs,
        "butterfly_cdn": bf_progress,
        "system_health": health_str,
        "telegram_sent": tg_sent,
        "version": "23.6",
    }
    save_json(ROOT / "data/studio_heartbeat.json", heartbeat)
    print("[WEEKLY BRIEF DONE] Saved data/studio_heartbeat.json")


if __name__ == "__main__":
    main()
