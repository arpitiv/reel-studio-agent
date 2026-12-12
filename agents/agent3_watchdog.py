import argparse
import datetime
import json
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent


def load_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def send_telegram(msg: str) -> bool:
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not tok or not chat:
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{tok}/sendMessage",
            json={"chat_id": chat, "text": msg[:3900]},
            timeout=15,
        )
        return r.status_code == 200
    except Exception:
        return False


def send_email_alert(subject: str, body: str) -> bool:
    to_addr = os.environ.get("ALERT_EMAIL_TO", "").strip()
    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_pass = os.environ.get("SMTP_APP_PASSWORD", "").strip()
    if not (to_addr and smtp_user and smtp_pass):
        return False
    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = smtp_user
        msg["To"] = to_addr
        msg.set_content(body)
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
            smtp.login(smtp_user, smtp_pass)
            smtp.send_message(msg)
        return True
    except Exception as exc:
        print(f"[EMAIL WARN] {exc}")
        return False


def dispatch_alert(title: str, body: str) -> dict:
    tg_ok = send_telegram(f"{title}\n\n{body}")
    em_ok = send_email_alert(title, body)
    return {"telegram": tg_ok, "email": em_ok}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-alert", action="store_true", help="Send a test alert to Telegram/Email")
    args = parser.parse_args()

    now = datetime.datetime.now(datetime.timezone.utc)
    if args.test_alert:
        res = dispatch_alert(
            "AIRA Studio OS · Test Alert",
            f"Watchdog alert channel verified at {now.strftime('%Y-%m-%d %H:%M UTC')}. You will be notified immediately if any Reel fails or token expires.",
        )
        print(f"[WATCHDOG TEST ALERT] {json.dumps(res)}")
        return

    config = load_json(ROOT / "studio-config.json", {})
    history = load_json(ROOT / "data/history.json", {"reels": []})
    insights = load_json(ROOT / "data/insights.json", {"brand_insights": {}})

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
        "alert_channels": {
            "telegram_configured": bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID")),
            "email_configured": bool(os.environ.get("ALERT_EMAIL_TO") and os.environ.get("SMTP_USER") and os.environ.get("SMTP_APP_PASSWORD")),
        },
    }
    save_json(ROOT / "data/health.json", health)

    if alerts:
        dispatch_alert("AIRA Studio Watchdog Alert", "\n".join(alerts))
    print(f"[WATCHDOG DONE] status={health['overall_status']} alerts={len(alerts)}")


if __name__ == "__main__":
    main()
