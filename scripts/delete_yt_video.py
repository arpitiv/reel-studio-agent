"""1-Tap YouTube Video Delete Worker (AIRA Studio OS v25.2)."""
import argparse
import os
import re
import requests


def extract_video_id(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        return ""
    m = re.search(r"(?:shorts/|youtu\.be/|v=)([A-Za-z0-9_-]{11})", raw)
    if m:
        return m.group(1)
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", raw):
        return raw
    return raw


def get_refresh_token(brand_id: str) -> str:
    slot_map = {
        "brand_1_psych": "BRAND_1_YT_REFRESH_TOKEN",
        "brand_2_whatif": "BRAND_2_YT_REFRESH_TOKEN",
        "brand_3_desi": "BRAND_3_YT_REFRESH_TOKEN",
        "brand_4_butterfly": "BRAND_4_YT_REFRESH_TOKEN",
        "brand_5_myth": "BRAND_5_YT_REFRESH_TOKEN",
        "brand_6_english": "BRAND_6_YT_REFRESH_TOKEN",
    }
    env_key = slot_map.get(brand_id, "")
    if env_key and os.environ.get(env_key, "").strip():
        return os.environ[env_key].strip()
    return os.environ.get("YT_REFRESH_TOKEN", "").strip()


def send_tg(msg: str):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    cid = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if tok and cid:
        try:
            requests.post(
                f"https://api.telegram.org/bot{tok}/sendMessage",
                json={"chat_id": cid, "text": msg},
                timeout=15,
            )
        except Exception:
            pass


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--brand-id", required=True)
    p.add_argument("--video-id", required=True)
    args = p.parse_args()

    vid = extract_video_id(args.video_id)
    if not vid:
        raise SystemExit("Invalid YouTube video ID / URL")

    cid = os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = get_refresh_token(args.brand_id)
    if not (cid and csec and rtok):
        raise SystemExit(f"Missing YT OAuth credentials for {args.brand_id}")

    tr = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": cid,
            "client_secret": csec,
            "refresh_token": rtok,
            "grant_type": "refresh_token",
        },
        timeout=25,
    )
    if tr.status_code != 200:
        raise SystemExit(f"OAuth refresh failed ({tr.status_code}): {tr.text[:200]}")
    access_token = tr.json()["access_token"]

    dr = requests.delete(
        f"https://www.googleapis.com/youtube/v3/videos?id={vid}",
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=25,
    )
    if dr.status_code in (200, 204):
        print(f"[YT Delete] SUCCESS deleted video {vid} ({args.brand_id})")
        send_tg(f"🗑 YouTube Video Deleted!\nChannel: {args.brand_id}\nVideo ID: {vid}")
        return
    msg = f"[YT Delete] HTTP {dr.status_code}: {dr.text[:250]}"
    print(msg)
    send_tg(f"⚠️ YT Delete failed for {vid}: HTTP {dr.status_code}")
    raise SystemExit(msg)


if __name__ == "__main__":
    main()
