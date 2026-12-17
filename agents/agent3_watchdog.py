import argparse
import datetime
import html
import json
import os
import smtplib
from email.message import EmailMessage
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def load_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def send_telegram(html_msg: str) -> bool:
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not tok or not chat:
        return False
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{tok}/sendMessage",
            json={"chat_id": chat, "text": html_msg[:3900], "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=15,
        )
        return r.status_code == 200
    except Exception:
        return False


def send_email_alert(subject: str, plain_body: str) -> bool:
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
        msg.set_content(plain_body)
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
            smtp.login(smtp_user, smtp_pass)
            smtp.send_message(msg)
        return True
    except Exception as exc:
        print(f"[EMAIL WARN] {exc}")
        return False


def format_ceo_dispatch(header: str, status_line: str, items: list, footer_note: str) -> tuple[str, str]:
    now_ist = datetime.datetime.now(IST).strftime("%d %b %Y · %I:%M %p IST")
    bullet_html = "\n".join(f"• {html.escape(i)}" for i in items)
    bullet_plain = "\n".join(f"- {i}" for i in items)

    tg = (
        f"<b>AIRA STUDIO OS · EXECUTIVE DISPATCH</b>\n"
        f"<code>{now_ist}</code>\n\n"
        f"Sir Arpit,\n"
        f"<b>{html.escape(header)}</b>\n"
        f"Status: <b>{html.escape(status_line)}</b>\n\n"
        f"{bullet_html}\n\n"
        f"<i>{html.escape(footer_note)}</i>\n"
        f"— <b>AIRA</b> · Chief of Staff"
    )
    plain = (
        f"AIRA STUDIO OS · EXECUTIVE DISPATCH ({now_ist})\n\n"
        f"Sir Arpit,\n{header}\nStatus: {status_line}\n\n"
        f"{bullet_plain}\n\n{footer_note}\n— AIRA, Chief of Staff"
    )
    return tg, plain



def trigger_auto_retry(brand_id: str) -> bool:
    """Orion Watchdog dispatches 1 clean self-healed retry of daily_creator.yml when today's run failed."""
    tok = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not (tok and repo):
        return False
    try:
        r = requests.post(
            f"https://api.github.com/repos/{repo}/actions/workflows/daily_creator.yml/dispatches",
            headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
            json={"ref": "main", "inputs": {"brand_id": brand_id, "custom_topic": ""}},
            timeout=15,
        )
        return r.status_code in (200, 201, 204)
    except Exception:
        return False


def check_make_token_expiry(config: dict) -> dict:
    """Checks 60-day Make.com Facebook connection cycle and reminds Founder 1 day before expiry (day 59)."""
    anchor_s = str(config.get("global", {}).get("meta_token_connected_date") or "").strip()
    remind_days = int(config.get("global", {}).get("meta_token_remind_days", 59) or 59)
    if not anchor_s:
        return {"due": False, "days_elapsed": 0}
    try:
        anchor = datetime.date.fromisoformat(anchor_s[:10])
        today = datetime.date.today()
        days_elapsed = max(0, (today - anchor).days)
        cycle_day = days_elapsed % 60
        due = (cycle_day >= remind_days) or (days_elapsed >= 59 and cycle_day == 0)
        return {"due": due, "days_elapsed": days_elapsed, "cycle_day": cycle_day, "anchor": anchor_s}
    except Exception:
        return {"due": False, "days_elapsed": 0}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-alert", action="store_true", help="Send a CEO test dispatch to Telegram/Email")
    args = parser.parse_args()

    now = datetime.datetime.now(datetime.timezone.utc)
    config = load_json(ROOT / "studio-config.json", {})
    history = load_json(ROOT / "data/history.json", {"reels": []})
    insights = load_json(ROOT / "data/insights.json", {"brand_insights": {}})

    tok_chk = check_make_token_expiry(config)
    if tok_chk.get("due"):
        rem_msg = (
            f"Make.com Facebook connection cycle day {tok_chk.get('cycle_day')}/60! "
            "Kal token expire hone wala hai — eu1.make.com -> Connections -> Reauthorize (10 sec, zero OTP)."
        )
        print(f"[WATCHDOG REMINDER] {rem_msg}")
        try:
            tg_r, plain_r = format_ceo_dispatch(
                "Make.com Token Renewal Reminder (1 Day Left)",
                "ACTION NEEDED · 10 SEC",
                [rem_msg],
                "Reauthorize karke next 60 days phir auto-pilot pe chhod do!",
            )
            send_telegram(tg_r)
            send_email_alert("AIRA Studio OS · Make.com 60-Day Renewal Reminder", plain_r)
        except Exception:
            pass

    if args.test_alert:
        active_brands = sum(1 for b in config.get("brands", []) if b.get("enabled"))
        total_reels = sum(1 for r in history.get("reels", []) if not r.get("error"))
        tg, plain = format_ceo_dispatch(
            "Direct Executive Line Verified",
            "ALL SYSTEMS NOMINAL",
            [
                f"Active Brands Monitored: {active_brands}",
                f"Total Production Reels in Vault: {total_reels}",
                "Agent 1 (Creator), Agent 2 (Analyst), and Agent 3 (Watchdog) are online.",
            ],
            "You will receive an immediate dispatch here if any render fails, views stall, or a platform token needs attention.",
        )
        res = {"telegram": send_telegram(tg), "email": send_email_alert("AIRA Studio OS · Executive Line Verified", plain)}
        print(f"[WATCHDOG TEST ALERT] {json.dumps(res)}")
        return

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
            alerts.append(f"[{b['name']}] Render failed: {last.get('error')}")
        elif pub_errors:
            st = "PARTIAL_ERROR"
            alerts.append(f"[{b['name']}] Publish error on: {', '.join(pub_errors)}")
        elif age_hrs > 30:
            st = "STALE"
            alerts.append(f"[{b['name']}] No new reel produced in {age_hrs} hours.")

        brand_status[bid] = {
            "status": st,
            "last_run_hours_ago": age_hrs,
            "last_title": last.get("title", ""),
            "recovery_mode": rec_mode,
            "publish_errors": pub_errors,
        }

    prev_health = load_json(ROOT / "data/health.json", {})
    today_str = now.strftime("%Y-%m-%d")
    retried_today = prev_health.get("auto_retried_date") == today_str
    auto_retried_brands = []
    config_mutated = False
    if not retried_today:
        for bid, info in brand_status.items():
            if info.get("status") == "ERROR" and info.get("last_run_hours_ago", 99) < 14:
                err_low = str((next((r for r in reversed(history.get("reels", [])) if r.get("brand_id") == bid), {}) or {}).get("error", "")).lower()
                # Auth/token errors cannot be fixed by blind retry — report cleanly!
                if any(k in err_low for k in ("invalid_grant", "oauth", "401", "unauthorized", "token expired")):
                    alerts.append(f"[ORION DIAGNOSTIC] {bid} needs fresh platform OAuth token (auto-retry skipped).")
                    continue
                # Safe Provider Auto-Rotation if image provider caused failure
                if any(k in err_low for k in ("cloudflare", "duplicat", "429", "image")):
                    order = list(config.get("global", {}).get("image_fallback_order") or ["cloudflare", "huggingface", "pollinations"])
                    if len(order) > 1:
                        order.append(order.pop(0))
                        config.setdefault("global", {})["image_fallback_order"] = order
                        config_mutated = True
                        alerts.append(f"[ORION SYSTEMS ENGINEER] Rotated image provider order -> {order[0]} first.")
                if trigger_auto_retry(bid):
                    auto_retried_brands.append(bid)
                    alerts.append(f"[ORION AUTO-RETRY] Dispatched 1 clean recovery run for {bid}.")
    if config_mutated:
        save_json(ROOT / "studio-config.json", config)

    health = {
        "last_check": now.isoformat(),
        "overall_status": "ALERT" if alerts else "HEALTHY",
        "auto_retried_date": today_str if auto_retried_brands else prev_health.get("auto_retried_date", ""),
        "auto_retried_brands": auto_retried_brands,
        "alerts": alerts,
        "brand_status": brand_status,
        "alert_channels": {
            "telegram_configured": bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID")),
            "email_configured": bool(os.environ.get("ALERT_EMAIL_TO") and os.environ.get("SMTP_USER") and os.environ.get("SMTP_APP_PASSWORD")),
        },
    }
    save_json(ROOT / "data/health.json", health)

    if alerts:
        tg, plain = format_ceo_dispatch(
            "Action Required — Pipeline Incident Detected",
            f"ATTENTION ({len(alerts)} issue{'s' if len(alerts) > 1 else ''})",
            alerts,
            "Open AIRA Studio OS -> Boardroom or Library to review and issue a directive.",
        )
        send_telegram(tg)
        send_email_alert("AIRA Studio OS · Executive Alert", plain)
    print(f"[WATCHDOG DONE] status={health['overall_status']} alerts={len(alerts)}")


if __name__ == "__main__":
    main()
