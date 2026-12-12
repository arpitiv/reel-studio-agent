import datetime
import json
import os
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent


def load_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def send_telegram(msg: str):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not tok or not chat:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{tok}/sendMessage",
            json={"chat_id": chat, "text": msg[:3900]},
            timeout=15,
        )
    except Exception:
        pass


def main():
    config = load_json(ROOT / "studio-config.json", {})
    history = load_json(ROOT / "data/history.json", {"reels": []})
    insights = load_json(ROOT / "data/insights.json", {"brand_insights": {}})

    now = datetime.datetime.now(datetime.timezone.utc)
    alerts = []
    brand_status = {}

    for b in config.get("brands", []):
        bid = b["id"]
        if not b.get("enabled"):
            brand_status[bid] = {"status": "PAUSED"}
            continue

        runs = [r for r in history.get("reels", []) if r.get("brand_id") == bid]
        if not runs:
            brand_status[bid] = {"status": "PENDING_FIRST_RUN"}
            continue

        last = runs[-1]
        ts = datetime.datetime.fromisoformat(last["timestamp"].replace("Z", "+00:00"))
        age_hrs = round((now - ts).total_seconds() / 3600.0, 1)
        has_err = bool(last.get("error"))
        pub = last.get("publish") or {}
        pub_errors = [k for k, v in pub.items() if isinstance(v, dict) and v.get("status") == "error"]
        rec_mode = bool((insights.get("brand_insights", {}).get(bid) or {}).get("recovery_mode"))

        st = "HEALTHY"
        if has_err:
            st = "ERROR"
            alerts.append(f"[{bid}] Render failed: {last.get('error')}")
        elif pub_errors:
            st = "PARTIAL_ERROR"
            alerts.append(f"[{bid}] Publish error on: {', '.join(pub_errors)}")
        elif age_hrs > 30:
            st = "STALE"
            alerts.append(f"[{bid}] No new reel in {age_hrs} hours.")

        brand_status[bid] = {
            "status": st,
            "last_run_hours_ago": age_hrs,
            "last_title": last.get("title", ""),
            "recovery_mode": rec_mode,
            "publish_errors": pub_errors,
        }

    health = {
        "last_check": now.isoformat(),
        "overall_status": "ALERT" if alerts else "HEALTHY",
        "alerts": alerts,
        "brand_status": brand_status,
    }
    save_json(ROOT / "data/health.json", health)

    if alerts:
        send_telegram("⚠️ Reel Studio Watchdog Alert:\n" + "\n".join(alerts))
    print(f"[WATCHDOG DONE] status={health['overall_status']} alerts={len(alerts)}")


if __name__ == "__main__":
    main()
