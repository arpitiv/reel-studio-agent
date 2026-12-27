#!/usr/bin/env python3
"""
AIRA Studio OS v8.1 Flagship — 4:00 AM Autonomous Morning Scout, Live YT Stats, SEO Research & Battery Audit
-------------------------------------------------------------------------------------------------------------
Runs daily at 4:00 AM IST (and on-demand from PWA 'Sync Views / Scout'):
  1. Soren harvests real-world leads per brand from 4 FREE live sources:
     - YouTube Data API v3 Shorts Outlier Scan (views vs niche median)
     - YouTube Autocomplete SEO Keyword Research (zero API key, real search volume)
     - Reddit viral story/debate feeds + Google News RSS + Google Trends India/US RSS
  2. Kael + AIRA synthesize Top 3 High-Stakes 2D-Native Blueprints + SEO keywords per brand.
  3. Live YouTube Channel Stats (views, subscribers, video count) fetched across all 6 channels
     via OAuth refresh tokens -> saved to data/channel_stats.json (fixes 0 Views in Studio PWA!).
  4. Orion runs Boardroom Battery & API Key Health Audit (Gemini Key Pool 1/2/3, YT OAuth 6/6,
     Voice Engine, 2D Engine) -> saved to data/morning_brief.json.
  5. Dispatches a concise Morning Scout + Live Views Briefing to Telegram.
"""

import datetime
import html
import json
import os
import re
import statistics
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))
from story_room import call_gemini_json, load_json, save_json, sanitize_err

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

BRAND_SOURCES = {
    "brand_1_suspense": {
        "yt_queries": ["zindagi ka kadwa sach hindi shorts", "real life truth emotional hindi shorts"],
        "seo_seeds": ["zindagi ka kadwa sach", "life reality hindi shorts", "fake people karma hindi"],
        "subreddits": ["india", "TrueOffMyChest"],
        "news_query": "viral emotional real life human story India",
        "trends_geo": "IN",
    },
    "brand_2_whatif": {
        "yt_queries": ["dark psychology hindi shorts", "fake friends psychology hindi shorts"],
        "seo_seeds": ["dark psychology hindi", "fake friend kaise pehchane", "human behavior tricks hindi"],
        "subreddits": ["psychology", "socialskills"],
        "news_query": "human psychology social behavior study",
        "trends_geo": "IN",
    },
    "brand_3_thriller": {
        "yt_queries": ["middle class family reality hindi shorts", "indian parents silent love shorts"],
        "seo_seeds": ["middle class family reality", "indian parents emotional shorts", "log kya kahenge reality"],
        "subreddits": ["india", "IndianTeenagers"],
        "news_query": "Indian middle class family parenting lifestyle",
        "trends_geo": "IN",
    },
    "brand_4_paisa": {
        "yt_queries": ["middle class money trap hindi shorts", "emi show off trap india shorts"],
        "seo_seeds": ["middle class money mistakes", "emi trap india hindi", "salary saving psychology hindi"],
        "subreddits": ["PersonalFinanceIndia", "IndiaInvestments"],
        "news_query": "Indian middle class EMI credit card personal finance",
        "trends_geo": "IN",
    },
    "brand_5_cinedecode": {
        "yt_queries": ["student mindset comfort zone hindi shorts", "phone dopamine addiction hindi shorts"],
        "seo_seeds": ["student motivation reality hindi", "hostel life truth hindi", "dopamine detox hindi shorts"],
        "subreddits": ["IndianTeenagers", "selfimprovement"],
        "news_query": "Indian youth mental focus student life habits",
        "trends_geo": "IN",
    },
    "brand_6_world_en": {
        "yt_queries": ["stoic psychology life lessons shorts", "quiet confidence human psychology shorts"],
        "seo_seeds": ["stoic mindset shorts", "dark psychology defense", "how to stop overthinking psychology"],
        "subreddits": ["Stoicism", "psychology", "selfimprovement"],
        "news_query": "psychology mental clarity stoicism habit science",
        "trends_geo": "US",
    },
}

def fetch_youtube_outliers(queries: list, max_items: int = 18) -> list:
    api_key = os.environ.get("YT_API_KEY", "").strip()
    if not api_key:
        return []
    video_ids, raw_meta = [], {}
    for q in queries[:2]:
        try:
            r = requests.get(
                "https://www.googleapis.com/youtube/v3/search",
                params={
                    "part": "snippet",
                    "q": q,
                    "type": "video",
                    "videoDuration": "short",
                    "order": "viewCount",
                    "maxResults": 12,
                    "key": api_key,
                },
                timeout=15,
            )
            if r.status_code != 200:
                continue
            for it in r.json().get("items") or []:
                vid = (it.get("id") or {}).get("videoId")
                sn = it.get("snippet") or {}
                if vid and vid not in raw_meta:
                    video_ids.append(vid)
                    raw_meta[vid] = {"title": html.unescape(sn.get("title", "")), "channel": sn.get("channelTitle", "")}
        except Exception:
            continue

    if not video_ids:
        return []
    stats = []
    try:
        r2 = requests.get(
            "https://www.googleapis.com/youtube/v3/videos",
            params={"part": "statistics", "id": ",".join(video_ids[:25]), "key": api_key},
            timeout=15,
        )
        if r2.status_code == 200:
            for it in r2.json().get("items") or []:
                vid = it.get("id")
                views = int((it.get("statistics") or {}).get("viewCount", 0) or 0)
                if vid in raw_meta and views > 0:
                    stats.append({"source": "youtube", "title": raw_meta[vid]["title"], "views": views})
    except Exception:
        pass

    if not stats:
        return []
    med = max(1000, statistics.median([s["views"] for s in stats]))
    for s in stats:
        s["outlier_score"] = round(s["views"] / float(med), 2)
    stats.sort(key=lambda x: x["outlier_score"], reverse=True)
    return stats[:max_items]


def fetch_youtube_seo_keywords(seeds: list, max_kw: int = 10) -> list:
    """Free YouTube Autocomplete SEO keyword harvester (zero API key, real YouTube search demand)."""
    seen, keywords = set(), []
    headers = {"User-Agent": "Mozilla/5.0 (compatible; AIRAStudioSEO/8.1)"}
    for seed in seeds[:3]:
        try:
            url = f"https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&q={urllib.parse.quote(seed)}"
            r = requests.get(url, headers=headers, timeout=10)
            if r.status_code == 200:
                data = r.json()
                suggestions = data[1] if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list) else []
                for s in suggestions[:6]:
                    kw = str(s).strip()
                    if kw and kw.lower() not in seen:
                        seen.add(kw.lower())
                        keywords.append(kw)
        except Exception:
            continue
    return keywords[:max_kw]


def fetch_reddit_stories(subreddits: list, max_items: int = 12) -> list:
    out = []
    headers = {"User-Agent": "AIRAStudioScout/8.1 (content research bot)"}
    for sub in subreddits[:3]:
        try:
            r = requests.get(f"https://www.reddit.com/r/{sub}/top.json?t=week&limit=8", headers=headers, timeout=12)
            if r.status_code != 200:
                continue
            for ch in (r.json().get("data") or {}).get("children") or []:
                d = ch.get("data") or {}
                title = str(d.get("title") or "").strip()
                if title and not d.get("stickied") and not d.get("over_18"):
                    body = re.sub(r"\s+", " ", str(d.get("selftext") or "")).strip()[:360]
                    out.append({
                        "source": f"reddit/r/{sub}",
                        "title": title[:160],
                        "story_detail": body,
                        "score": int(d.get("ups", 0) or 0),
                    })
        except Exception:
            continue
    out.sort(key=lambda x: x.get("score", 0), reverse=True)
    return out[:max_items]


def fetch_google_news(query: str, max_items: int = 6) -> list:
    out = []
    try:
        url = f"https://news.google.com/rss/search?q={urllib.parse.quote(query)}&hl=en-IN&gl=IN&ceid=IN:en"
        r = requests.get(url, timeout=12)
        if r.status_code == 200:
            root = ET.fromstring(r.content)
            for item in root.findall(".//item")[:max_items]:
                t = (item.findtext("title") or "").strip()
                desc = re.sub(r"<[^>]+>", " ", (item.findtext("description") or "")).strip()
                desc = re.sub(r"\s+", " ", html.unescape(desc))[:220]
                if t:
                    out.append({"source": "google_news", "title": t[:150], "detail": desc})
    except Exception:
        pass
    return out



def fetch_wikipedia_facts(queries: list, max_items: int = 3) -> list:
    """100% Free Wikipedia Search + Summary API (zero API key, verified real-world facts)."""
    out = []
    headers = {"User-Agent": "AIRAStudioScout/9.5 (educational shorts research)"}
    for q in queries[:2]:
        try:
            sr = requests.get(
                "https://en.wikipedia.org/w/api.php",
                params={"action": "opensearch", "search": q, "limit": 2, "format": "json"},
                headers=headers,
                timeout=10,
            )
            if sr.status_code != 200:
                continue
            titles = sr.json()[1] if isinstance(sr.json(), list) and len(sr.json()) > 1 else []
            for wt in titles[:2]:
                sum_r = requests.get(
                    f"https://en.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(wt)}",
                    headers=headers,
                    timeout=10,
                )
                if sum_r.status_code == 200:
                    ext = str(sum_r.json().get("extract") or "").strip()[:320]
                    if ext:
                        out.append({"source": "wikipedia_fact", "title": wt, "fact_summary": ext})
                        if len(out) >= max_items:
                            return out
        except Exception:
            continue
    return out

def fetch_google_trends(geo: str = "IN", max_items: int = 6) -> list:
    """Free Google Trends Daily RSS for real-time viral topics."""
    out = []
    try:
        url = f"https://trends.google.com/trending/rss?geo={geo}"
        r = requests.get(url, timeout=10)
        if r.status_code == 200:
            root = ET.fromstring(r.content)
            for item in root.findall(".//item")[:max_items]:
                t = (item.findtext("title") or "").strip()
                if t:
                    out.append({"source": f"google_trends_{geo}", "title": t[:120]})
    except Exception:
        pass
    return out


def fetch_oauth_and_channel_stats(brands: list) -> tuple:
    """Orion automatic YouTube OAuth Health Audit + Live Channel Views/Subscribers Fetcher."""
    cid = os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("YT_CLIENT_SECRET", "").strip()
    oauth_results = []
    channel_stats = {
        "updated_at": datetime.datetime.now(IST).isoformat(),
        "total_views": 0,
        "total_subscribers": 0,
        "total_videos": 0,
        "channels_synced": 0,
        "brands": {},
    }
    if not (cid and csec):
        return [{"brand": "ALL", "status": "SKIPPED (YT_CLIENT_ID/SECRET not set)"}], channel_stats

    for b in brands:
        bid = b["id"]
        pref = b.get("secret_prefix", "")
        rtok = os.environ.get(f"{pref}_YT_REFRESH_TOKEN", "").strip() or os.environ.get("YT_REFRESH_TOKEN", "").strip()
        if not rtok:
            oauth_results.append({"brand_id": bid, "brand": b["name"], "status": "MISSING"})
            continue
        try:
            r = requests.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": cid,
                    "client_secret": csec,
                    "refresh_token": rtok,
                    "grant_type": "refresh_token",
                },
                timeout=12,
            )
            js = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
            access_token = js.get("access_token", "")
            if r.status_code == 200 and access_token:
                if "refresh_token_expires_in" in js:
                    days = round(int(js["refresh_token_expires_in"]) / 86400.0, 1)
                    oauth_results.append({"brand_id": bid, "brand": b["name"], "status": f"TESTING ({days}d left)"})
                else:
                    oauth_results.append({"brand_id": bid, "brand": b["name"], "status": "PRODUCTION (Permanent)"})

                # Fetch real live YouTube channel statistics!
                try:
                    ch_r = requests.get(
                        "https://www.googleapis.com/youtube/v3/channels",
                        params={"part": "statistics,snippet", "mine": "true"},
                        headers={"Authorization": f"Bearer {access_token}"},
                        timeout=12,
                    )
                    if ch_r.status_code == 200:
                        items = ch_r.json().get("items") or []
                        if items:
                            ch = items[0]
                            st = ch.get("statistics") or {}
                            sn = ch.get("snippet") or {}
                            v_cnt = int(st.get("viewCount", 0) or 0)
                            s_cnt = int(st.get("subscriberCount", 0) or 0)
                            vid_cnt = int(st.get("videoCount", 0) or 0)
                            channel_stats["brands"][bid] = {
                                "channel_id": ch.get("id", ""),
                                "channel_title": sn.get("title", b["name"]),
                                "views": v_cnt,
                                "subscribers": s_cnt,
                                "video_count": vid_cnt,
                            }
                            channel_stats["total_views"] += v_cnt
                            channel_stats["total_subscribers"] += s_cnt
                            channel_stats["total_videos"] += vid_cnt
                            channel_stats["channels_synced"] += 1
                except Exception as ch_exc:
                    print(f"[YT STATS WARN] {bid}: {sanitize_err(ch_exc)[:120]}")
            else:
                err = js.get("error_description") or js.get("error") or f"HTTP {r.status_code}"
                oauth_results.append({"brand_id": bid, "brand": b["name"], "status": f"ERROR ({err[:45]})"})
        except Exception as exc:
            oauth_results.append({"brand_id": bid, "brand": b["name"], "status": f"ERR ({str(exc)[:40]})"})
    return oauth_results, channel_stats


def collect_system_battery(oauth_res: list, brands_count: int) -> dict:
    """Computes live Boardroom Battery & Active API Key Fuel Gauge for Studio PWA."""
    gemini_keys = []
    active_gemini_slot = None
    for idx, env_name in enumerate(["GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3"], start=1):
        val = os.environ.get(env_name, "").strip()
        if val:
            gemini_keys.append({"slot": idx, "env": env_name, "configured": True, "tail": f"...{val[-4:]}"})
            if active_gemini_slot is None:
                active_gemini_slot = idx
        else:
            gemini_keys.append({"slot": idx, "env": env_name, "configured": False, "tail": ""})

    yt_api_ok = bool(os.environ.get("YT_API_KEY", "").strip())
    tg_ok = bool(os.environ.get("TELEGRAM_BOT_TOKEN", "").strip() and os.environ.get("TELEGRAM_CHAT_ID", "").strip())
    prod_cnt = sum(1 for o in oauth_res if str(o.get("status", "")).startswith("PRODUCTION"))
    live_oauth_cnt = sum(1 for o in oauth_res if str(o.get("status", "")).startswith(("PRODUCTION", "TESTING")))

    # Calculate overall Boardroom Battery % (0-100)
    score = 0
    score += 30 if any(k["configured"] for k in gemini_keys) else 0
    score += 10 if sum(1 for k in gemini_keys if k["configured"]) >= 2 else 0
    score += int(30 * (live_oauth_cnt / max(1, brands_count)))
    score += 10 if yt_api_ok else 0
    score += 10 if tg_ok else 0
    score += 10  # Zero-Browser 2D + Edge Podcast Master always ready (free, local)

    return {
        "battery_pct": min(100, score),
        "gemini_keys": gemini_keys,
        "gemini_active_slot": active_gemini_slot or 0,
        "gemini_configured_count": sum(1 for k in gemini_keys if k["configured"]),
        "yt_api_active": yt_api_ok,
        "oauth_live_count": live_oauth_cnt,
        "oauth_prod_count": prod_cnt,
        "oauth_total": brands_count,
        "telegram_active": tg_ok,
        "render_engine": "Zero-Browser 2D (Pillow+FFmpeg)",
        "voice_engine": "Edge Podcast Master (hi-IN/en-US)",
        "seo_sources": "YT Outliers + YT Autocomplete + Reddit + Google Trends/News",
        "checked_at": datetime.datetime.now(IST).isoformat(),
    }


def send_telegram(msg: str):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not (tok and chat):
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{tok}/sendMessage",
            json={"chat_id": chat, "text": msg[:3950], "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=15,
        )
    except Exception:
        pass


def scout_brand(brand: dict, config: dict, recent_titles: list) -> dict:
    bid = brand["id"]
    src_cfg = BRAND_SOURCES.get(
        bid,
        {
            "yt_queries": [brand.get("niche", "")],
            "seo_seeds": [brand.get("name", "")],
            "subreddits": ["todayilearned"],
            "news_query": brand.get("name", ""),
            "trends_geo": "IN",
        },
    )
    yt_leads = fetch_youtube_outliers(src_cfg["yt_queries"])
    seo_keywords = fetch_youtube_seo_keywords(src_cfg.get("seo_seeds", src_cfg["yt_queries"]))
    rd_leads = fetch_reddit_stories(src_cfg["subreddits"])
    nw_leads = fetch_google_news(src_cfg["news_query"])
    tr_leads = fetch_google_trends(src_cfg.get("trends_geo", "IN"), max_items=4)
    wk_facts = fetch_wikipedia_facts(src_cfg.get("seo_seeds", src_cfg["yt_queries"]), max_items=3)

    all_leads = yt_leads[:6] + rd_leads[:6] + nw_leads[:4] + tr_leads[:3] + wk_facts[:3]
    model = config["global"].get("gemini_model", "gemini-3.8-flash")
    fallbacks = config["global"].get("gemini_fallback_models", ["gemini-3.5-flash-lite"])

    prompt = f"""You are Soren (Outlier & SEO Scanner) + Kael (Story Director) + AIRA (Chief of Staff) running the 4:00 AM Morning Scout for '{brand['name']}'.
BRAND NICHE: {brand.get('niche')}
LANGUAGE: {brand.get('language', 'hinglish')}
WEEKLY THEMES: {json.dumps(brand.get('weekly_topics', []), ensure_ascii=False)}

HIGH-SEARCH YOUTUBE SEO KEYWORDS TODAY:
{json.dumps(seo_keywords, ensure_ascii=False)}

LIVE REAL-WORLD STORY LEADS HARVESTED TODAY (YouTube Outliers + Reddit + Google News + Google Trends):
{json.dumps(all_leads, ensure_ascii=False)}

DO NOT REPEAT THESE PAST TITLES:
{json.dumps(recent_titles[-25:], ensure_ascii=False)}

Pick the TOP 3 RAW, RELATABLE, HIGH-RETENTION story/truth ideas strictly matching THIS BRAND NICHE (NEVER suggest horror stories, movie endings, or skyscraper/engineering trivia!).
Each idea MUST have:
- Short, punchy 4-7 word emotional title in natural everyday Hinglish (or crisp English if language=english) — ZERO stiff formal Hindi words like shubhchintak/benakaab/vyakti!
- Scroll-stopping human truth or poetic contrast hook (like @sochozaratv / @thoughtsover.life)
- Clear 1:1 storybook visual scenes that hit real emotion
- Sharp comment-trigger debate question (choice_a & choice_b)
- 3-4 exact YouTube SEO keywords from the list above

Return ONLY valid JSON:
{{
  "top3": [
    {{
      "rank": 1,
      "topic": "Punchy concrete story title/angle (max 65 chars)",
      "hook": "Exact 0-2.5s scroll-stop opening line",
      "twist": "The jaw-dropping 60% mid-video twist",
      "choice_a": "1-word option A",
      "choice_b": "1-word option B",
      "seo_tags": ["keyword1", "keyword2", "keyword3"],
      "fact_notes": "2-3 concrete verified real-world facts or plot details from the leads (ZERO made-up physics!)",
      "source_note": "Which real trend/Reddit/Wikipedia/YouTube lead inspired this",
      "predicted_score": 9.4
    }}
  ]
}}"""

    try:
        res = call_gemini_json(prompt, model, fallbacks, temperature=0.8)
        top3 = (res.get("top3") or [])[:3]
    except Exception as exc:
        print(f"[SCOUT WARN] {bid}: {sanitize_err(exc)[:140]}")
        top3 = []

    if not top3:
        fallback_t = (brand.get("weekly_topics") or [brand["name"]])[0]
        top3 = [{
            "rank": 1,
            "topic": fallback_t,
            "hook": fallback_t,
            "twist": "Hidden real-world catch",
            "choice_a": "YES",
            "choice_b": "NO",
            "seo_tags": seo_keywords[:4],
            "source_note": "weekly_bank",
            "predicted_score": 8.5,
        }]

    return {
        "brand_id": bid,
        "brand_name": brand["name"],
        "leads_scanned": len(all_leads),
        "seo_keywords": seo_keywords,
        "top3": top3,
    }


def main():
    config = load_json(ROOT / "studio-config.json", {})
    history = load_json(ROOT / "data/history.json", {"reels": []})
    brands = [b for b in config.get("brands", []) if b.get("enabled")]
    now_ist = datetime.datetime.now(IST)
    today_str = now_ist.strftime("%Y-%m-%d")

    brief = {
        "date_ist": today_str,
        "generated_at": now_ist.isoformat(),
        "brands": {},
        "oauth_health": [],
        "system_battery": {},
    }

    lines = [
        f"<b>🌅 AIRA 4:00 AM MORNING SCOUT · {today_str}</b>",
        "<i>Soren scanned YouTube Outliers + YT SEO Keywords + Reddit + Google Trends/News. Auto-pilot picks #1 at 6:00 PM IST!</i>\n",
    ]

    anime_channels = load_json(ROOT / "data/channels.json", {"channels": []}).get("channels", [])
    anime_catalog = load_json(ROOT / "data/catalog.json", {"seasons": {}}).get("seasons", {})

    for b in brands:
        if b.get("engine") == "anime_series":
            ch_info = next((c for c in anime_channels if c.get("id") == b["id"]), {})
            sid = (ch_info.get("active_season_id") or "").strip()
            total_eps = int(ch_info.get("total_episodes") or 10)
            s_cat = anime_catalog.get(sid, {}) if sid else {}
            ep_done = len(s_cat.get("episodes", []))
            s_title = s_cat.get("title") or sid or "Auto-Plan 10-Ep Manga Season"
            brief["brands"][b["id"]] = {
                "brand_id": b["id"],
                "brand_name": b["name"],
                "mode": "anime_series",
                "season_id": sid,
                "season_title": s_title,
                "episodes_rendered": ep_done,
                "total_episodes": total_eps,
                "leads_scanned": 0,
                "seo_keywords": [],
                "top3": [{"topic": f"Anime Season Mode: {s_title} (EP {ep_done:02d}/{total_eps})"}],
            }
            lines.append(
                f"• <b>{html.escape(b['name'])}</b> (Anime Season Mode · EP {ep_done:02d}/{total_eps})\n"
                f"  Active Arc: {html.escape(str(s_title)[:70])}"
            )
            continue

        recent = [r.get("title", "") for r in history.get("reels", []) if r.get("brand_id") == b["id"]]
        sb = scout_brand(b, config, recent)
        brief["brands"][b["id"]] = sb
        top1 = sb["top3"][0]
        lines.append(
            f"• <b>{html.escape(b['name'])}</b> ({sb['leads_scanned']} leads · {len(sb['seo_keywords'])} SEO kw)\n"
            f"  #1: {html.escape(str(top1.get('topic', ''))[:70])}"
        )

    oauth_res, ch_stats = fetch_oauth_and_channel_stats(brands)
    brief["oauth_health"] = oauth_res
    brief["system_battery"] = collect_system_battery(oauth_res, len(brands))
    save_json(ROOT / "data/morning_brief.json", brief)
    save_json(ROOT / "data/channel_stats.json", ch_stats)

    lines.append(
        f"\n<b>📊 Live YouTube Network:</b> {ch_stats['total_views']:,} views · {ch_stats['total_subscribers']:,} subs ({ch_stats['channels_synced']}/{len(brands)} synced)"
    )

    prod_cnt = brief["system_battery"]["oauth_prod_count"]
    test_items = [f"{o['brand']}: {o['status']}" for o in oauth_res if not str(o.get("status", "")).startswith("PRODUCTION")]
    if test_items:
        lines.append("\n<b>🔐 Orion OAuth & Battery:</b> " + f"{brief['system_battery']['battery_pct']}%")
        for ti in test_items[:6]:
            lines.append(f"  ⚠️ {html.escape(ti)}")
    else:
        lines.append(f"\n<b>🔋 Boardroom Battery:</b> {brief['system_battery']['battery_pct']}% · ✅ All {prod_cnt}/{len(brands)} YT channels PRODUCTION")

    send_telegram("\n".join(lines))
    print(f"[MORNING SCOUT DONE] Saved morning_brief.json & channel_stats.json ({ch_stats['total_views']} live views).")


if __name__ == "__main__":
    main()


def append_scout_topics_to_vault(brand_id: str, new_topics: list):
    """v18.0 Living Topic Vault: Daily patrolling permanently grows data/topic_vault.json with zero duplicates."""
    if not brand_id or not new_topics:
        return 0
    tv_p = Path(__file__).resolve().parent.parent / "data" / "topic_vault.json"
    try:
        data = json.loads(tv_p.read_text(encoding="utf-8")) if tv_p.exists() else {"version": "18.0", "brands": {}}
        pool = data.setdefault("brands", {}).setdefault(brand_id, [])
        existing_keys = {str(x).strip().lower()[:28] for x in pool}
        added = 0
        for t in new_topics:
            clean = str(t or "").strip()
            if len(clean) >= 12 and clean.lower()[:28] not in existing_keys:
                pool.append(clean)
                existing_keys.add(clean.lower()[:28])
                added += 1
        if added > 0:
            data["brands"][brand_id] = pool[-600:]
            tv_p.parent.mkdir(parents=True, exist_ok=True)
            tv_p.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"[TOPIC VAULT GROW] +{added} fresh patrolled topics added to {brand_id} (total={len(pool)})")
        return added
    except Exception as exc:
        print(f"[TOPIC VAULT WARN] {exc}")
        return 0
