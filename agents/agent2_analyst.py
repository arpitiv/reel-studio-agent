import argparse
import datetime
import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent


def load_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def fetch_ig_metrics(media_id: str, meta_token: str) -> dict:
    if not media_id or not meta_token:
        return {}
    try:
        r = requests.get(
            f"https://graph.facebook.com/v21.0/{media_id}",
            params={"fields": "like_count,comments_count,insights.metric(plays,reach,saved,shares)", "access_token": meta_token},
            timeout=20,
        ).json()
        views = None
        for item in r.get("insights", {}).get("data", []):
            if item.get("name") in ("plays", "reach") and item.get("values"):
                views = item["values"][0].get("value")
                break
        return {"views": views, "likes": r.get("like_count"), "comments": r.get("comments_count")}
    except Exception:
        return {}


def fetch_yt_metrics(video_id: str, yt_api_key: str) -> dict:
    if not video_id or not yt_api_key:
        return {}
    try:
        r = requests.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={"part": "statistics", "id": video_id, "key": yt_api_key},
            timeout=20,
        ).json()
        items = r.get("items") or []
        if not items:
            return {}
        st = items[0].get("statistics", {})
        return {
            "views": int(st.get("viewCount", 0)),
            "likes": int(st.get("likeCount", 0)),
            "comments": int(st.get("commentCount", 0)),
        }
    except Exception:
        return {}


def fetch_reddit_trends() -> list:
    seeds = []
    subs = ["JEENEETards", "IndianTeenagers", "IndiaInvestments", "AskReddit"]
    headers = {"User-Agent": "ReelStudioResearchBot/1.0"}
    for sub in subs:
        try:
            r = requests.get(f"https://www.reddit.com/r/{sub}/top.json?t=week&limit=5", headers=headers, timeout=15)
            if r.status_code == 200:
                for post in r.json().get("data", {}).get("children", []):
                    d = post.get("data", {})
                    if d.get("title"):
                        seeds.append({"source": f"r/{sub}", "title": d["title"][:140], "score": d.get("score", 0)})
        except Exception:
            pass
    return seeds[:15]


def fetch_competitor_yt_rss(channel_ids: list) -> list:
    titles = []
    for cid in (channel_ids or [])[:6]:
        cid = cid.strip()
        if not cid:
            continue
        try:
            r = requests.get(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", timeout=15)
            if r.status_code == 200:
                root = ET.fromstring(r.text)
                ns = {"a": "http://www.w3.org/2005/Atom"}
                for entry in root.findall("a:entry", ns)[:5]:
                    t = entry.find("a:title", ns)
                    if t is not None and t.text:
                        titles.append(t.text.strip()[:120])
        except Exception:
            pass
    return titles


def run_daily_pulse(config: dict, history: dict, insights: dict):
    yt_key = os.environ.get("YT_API_KEY", "").strip()
    meta_default = os.environ.get("META_SYSTEM_USER_TOKEN", "").strip()
    threshold = int(config["global"].get("stuck_views_threshold", 500))
    streak_need = int(config["global"].get("stuck_views_streak", 5))

    # Update metrics on last 30 reels
    for reel in history.get("reels", [])[-30:]:
        pub = reel.get("publish") or {}
        ig_id = (pub.get("instagram") or {}).get("media_id")
        yt_id = (pub.get("youtube") or {}).get("video_id")
        m_ig = fetch_ig_metrics(ig_id, meta_default) if ig_id else {}
        m_yt = fetch_yt_metrics(yt_id, yt_key) if yt_id else {}
        best_views = max([v for v in [m_ig.get("views"), m_yt.get("views")] if isinstance(v, int)] or [None])
        if best_views is not None:
            reel["metrics"] = {
                "views": best_views,
                "ig_views": m_ig.get("views"),
                "yt_views": m_yt.get("views"),
                "likes": (m_ig.get("likes") or 0) + (m_yt.get("likes") or 0),
                "comments": (m_ig.get("comments") or 0) + (m_yt.get("comments") or 0),
            }

    # Stuck-Views Detector per brand
    b_ins = insights.setdefault("brand_insights", {})
    for b in config.get("brands", []):
        bid = b["id"]
        recent = [r for r in history.get("reels", []) if r.get("brand_id") == bid and isinstance((r.get("metrics") or {}).get("views"), int)]
        last_n = recent[-streak_need:]
        stuck = len(last_n) >= streak_need and all(r["metrics"]["views"] < threshold for r in last_n)
        cur = b_ins.setdefault(bid, {})
        cur["recovery_mode"] = stuck
        cur["recent_avg_views"] = round(sum(r["metrics"]["views"] for r in recent[-10:]) / len(recent[-10:]), 1) if recent else 0
        if stuck:
            cur["recovery_reason"] = f"Last {streak_need} reels under {threshold} views -> switching to 24s high-loop hook shock mode."
        else:
            cur["recovery_reason"] = ""

    insights["last_daily_pulse"] = datetime.datetime.now(datetime.timezone.utc).isoformat()


def run_weekly_strategy(config: dict, history: dict, insights: dict):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = config["global"].get("gemini_model", "gemini-2.5-flash")
    insights["trending_seeds"] = fetch_reddit_trends()

    if not api_key:
        insights["last_weekly_analysis"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        return

    b_ins = insights.setdefault("brand_insights", {})
    for b in config.get("brands", []):
        bid = b["id"]
        comp_titles = fetch_competitor_yt_rss(b.get("competitor_yt_channels", []))
        recent = [
            {"title": r.get("title"), "topic": r.get("topic"), "views": (r.get("metrics") or {}).get("views")}
            for r in history.get("reels", []) if r.get("brand_id") == bid
        ][-14:]

        prompt = f"""You are Agent 2 (Weekly Viral Algorithm & Competitor Analyst) for brand '{b['name']}' ({b['niche']}).
OUR LAST 14 REELS: {json.dumps(recent, ensure_ascii=False)}
COMPETITOR RECENT TITLES: {json.dumps(comp_titles, ensure_ascii=False)}
TRENDING HUMAN DEBATES (Reddit): {json.dumps(insights['trending_seeds'][:8], ensure_ascii=False)}
RECOVERY MODE ACTIVE: {b_ins.get(bid, {}).get('recovery_mode', False)}

Return ONLY valid JSON:
{{
  "winning_patterns": ["2-3 concise patterns that performed or are trending best"],
  "weak_patterns": ["1-2 things to avoid next week"],
  "next_week_guidance": "2-sentence sharp creative directive for Agent 1",
  "suggested_hooks": ["3 high-curiosity 4-word hooks for next week"]
}}"""
        try:
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
                json={"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"responseMimeType": "application/json"}},
                timeout=60,
            )
            txt = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(txt[txt.find("{") : txt.rfind("}") + 1])
            b_ins.setdefault(bid, {}).update(parsed)
        except Exception as exc:
            print(f"[ANALYST WARN] Weekly Gemini failed for {bid}: {exc}")

    insights["last_weekly_analysis"] = datetime.datetime.now(datetime.timezone.utc).isoformat()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["daily", "weekly"], default="daily")
    args = parser.parse_args()

    config = load_json(ROOT / "studio-config.json", {})
    history = load_json(ROOT / "data/history.json", {"reels": []})
    insights = load_json(ROOT / "data/insights.json", {"brand_insights": {}})

    run_daily_pulse(config, history, insights)
    if args.mode == "weekly":
        run_weekly_strategy(config, history, insights)

    save_json(ROOT / "data/history.json", history)
    save_json(ROOT / "data/insights.json", insights)
    print(f"[ANALYST DONE] mode={args.mode}")


if __name__ == "__main__":
    main()
