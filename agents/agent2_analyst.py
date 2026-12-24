import argparse
import datetime
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents"))
from agent3_watchdog import format_ceo_dispatch, send_email_alert, send_telegram


def load_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def call_gemini_resilient(prompt: str, primary_model: str, fallback_models=None) -> dict:
    from story_room import call_gemini_json as _unified_llm_json
    return _unified_llm_json(prompt, model=primary_model or "gemini-2.5-flash", fallback_models=fallback_models, temperature=0.4)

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
                views = int(item["values"][0].get("value", 0))
                break
        return {"views": views, "likes": r.get("like_count") or 0, "comments": r.get("comments_count") or 0}
    except Exception:
        return {}


def fetch_fb_metrics(video_id: str, meta_token: str) -> dict:
    if not video_id or not meta_token:
        return {}
    try:
        r = requests.get(
            f"https://graph.facebook.com/v21.0/{video_id}",
            params={"fields": "views,likes.summary(true),comments.summary(true)", "access_token": meta_token},
            timeout=20,
        ).json()
        views = r.get("views")
        likes = (r.get("likes") or {}).get("summary", {}).get("total_count", 0)
        comments = (r.get("comments") or {}).get("summary", {}).get("total_count", 0)
        return {"views": int(views) if views is not None else None, "likes": likes, "comments": comments}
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


def _resolve_yt_channel_id(entry: str, yt_api_key: str = "") -> str:
    """Resolve UC... channel ID, @handle, or youtube.com URL into a UC... channel ID."""
    s = (entry or "").strip()
    if not s:
        return ""
    m_uc = re.search(r"(UC[a-zA-Z0-9_-]{20,})", s)
    if m_uc:
        return m_uc.group(1)

    m_handle = re.search(r"@([a-zA-Z0-9_.-]+)", s)
    handle = m_handle.group(1) if m_handle else (s if "http" not in s and "/" not in s else "")
    if handle and yt_api_key:
        try:
            r = requests.get(
                "https://www.googleapis.com/youtube/v3/channels",
                params={"part": "id", "forHandle": handle, "key": yt_api_key},
                timeout=15,
            )
            if r.status_code == 200:
                items = r.json().get("items") or []
                if items:
                    return items[0].get("id", "")
        except Exception:
            pass

    # Fallback: resolve channelId from public YouTube channel page meta
    target_url = s if s.startswith("http") else (f"https://www.youtube.com/@{handle}" if handle else "")
    if target_url and "youtube.com" in target_url:
        try:
            r = requests.get(target_url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code == 200:
                m = re.search(r'"channelId":"(UC[a-zA-Z0-9_-]{20,})"', r.text)
                if m:
                    return m.group(1)
        except Exception:
            pass
    return ""


def fetch_benchmark_youtube_channels(channel_entries: list, yt_api_key: str = "") -> list:
    """Fetch top/recent videos from user-supplied Benchmark YouTube channels (UC IDs, @handles, or URLs)."""
    results = []
    seen = set()
    for raw in (channel_entries or [])[:10]:
        cid = _resolve_yt_channel_id(raw, yt_api_key)
        if not cid or cid in seen:
            continue
        seen.add(cid)
        try:
            r = requests.get(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}", timeout=15)
            if r.status_code != 200:
                continue
            root = ET.fromstring(r.text)
            ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015", "media": "http://search.yahoo.com/mrss/"}
            ch_name = (root.findtext("a:title", default="", namespaces=ns) or raw)[:45]
            for entry in root.findall("a:entry", ns)[:6]:
                title = (entry.findtext("a:title", default="", namespaces=ns) or "").strip()
                vid = (entry.findtext("yt:videoId", default="", namespaces=ns) or "").strip()
                desc = (entry.findtext("media:group/media:description", default="", namespaces=ns) or "").strip()[:180]
                if title:
                    results.append({
                        "channel": ch_name,
                        "video_id": vid,
                        "title": title[:120],
                        "desc": desc,
                    })
        except Exception:
            pass
    return results[:24]


def fetch_youtube_free_intel(yt_api_key: str) -> dict:
    """Pull free YouTube Trending (IN + US) & niche viral Shorts titles + trending tags."""
    out = {"trending_in": [], "trending_us": [], "niche_shorts": [], "trending_tags": []}
    if not yt_api_key:
        return out
    tag_counter = Counter()

    for region, key_name in (("IN", "trending_in"), ("US", "trending_us")):
        try:
            r = requests.get(
                "https://www.googleapis.com/youtube/v3/videos",
                params={"part": "snippet,statistics", "chart": "mostPopular", "regionCode": region, "maxResults": 12, "key": yt_api_key},
                timeout=20,
            )
            if r.status_code == 200:
                for it in r.json().get("items", []):
                    sn = it.get("snippet", {})
                    st = it.get("statistics", {})
                    tags = [t.strip().lower() for t in (sn.get("tags") or [])[:8] if len(t.strip()) <= 28]
                    for tg in tags:
                        tag_counter[tg] += 1
                    out[key_name].append({
                        "title": sn.get("title", "")[:120],
                        "views": int(st.get("viewCount", 0)),
                        "comments": int(st.get("commentCount", 0)),
                        "tags": tags[:5],
                    })
        except Exception:
            pass

    for q in ("hindi suspense twist story shorts", "middle class money math india shorts", "psychology trick twist shorts"):
        try:
            r = requests.get(
                "https://www.googleapis.com/youtube/v3/search",
                params={"part": "snippet", "q": q, "type": "video", "videoDuration": "short", "order": "viewCount", "maxResults": 4, "key": yt_api_key},
                timeout=20,
            )
            if r.status_code == 200:
                for it in r.json().get("items", []):
                    sn = it.get("snippet", {})
                    if sn.get("title"):
                        out["niche_shorts"].append({"query": q, "title": sn["title"][:120], "channel": sn.get("channelTitle", "")[:40]})
        except Exception:
            pass

    out["trending_tags"] = [t for t, _ in tag_counter.most_common(20)]
    return out


def fetch_google_news_rss(region: str = "IN") -> list:
    seeds = []
    url = (
        "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"
        if region == "IN"
        else "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"
    )
    try:
        r = requests.get(url, timeout=15, headers={"User-Agent": "AIRAStudioIntel/3.2"})
        if r.status_code == 200:
            root = ET.fromstring(r.text)
            for item in root.findall(".//item")[:8]:
                t = item.find("title")
                if t is not None and t.text:
                    seeds.append({"source": f"GoogleNews-{region}", "title": t.text.strip()[:140]})
    except Exception:
        pass
    return seeds


def fetch_reddit_trends() -> list:
    seeds = []
    subs = ["LegalAdviceIndia", "IndiaInvestments", "IndianTeenagers", "JEENEETards", "AmItheAsshole", "TwoSentenceHorror"]
    headers = {"User-Agent": "AIRAStudioIntelBot/3.2"}
    for sub in subs:
        try:
            r = requests.get(f"https://www.reddit.com/r/{sub}/top.json?t=week&limit=4", headers=headers, timeout=15)
            if r.status_code == 200:
                for post in r.json().get("data", {}).get("children", []):
                    d = post.get("data", {})
                    if d.get("title"):
                        seeds.append({
                            "source": f"r/{sub}",
                            "title": d["title"][:140],
                            "score": d.get("score", 0),
                            "comments": d.get("num_comments", 0),
                        })
        except Exception:
            pass
    seeds.sort(key=lambda x: x.get("comments", 0), reverse=True)
    return seeds[:18]


def fetch_competitor_yt_rss(channel_ids: list) -> list:
    vids = fetch_benchmark_youtube_channels(channel_ids, os.environ.get("YT_API_KEY", "").strip())
    return [v["title"] for v in vids]


def build_team_intel_brief(config: dict, insights: dict) -> dict:
    """Soren compiles a unified intelligence brief (Benchmark Channels + YouTube + Reddit + News) for all agents."""
    yt_key = os.environ.get("YT_API_KEY", "").strip()
    yt_intel = fetch_youtube_free_intel(yt_key)
    reddit = fetch_reddit_trends()
    news_in = fetch_google_news_rss("IN")

    bench_list = list(config.get("global", {}).get("benchmark_channels") or [])
    for b in config.get("brands", []):
        bench_list.extend(b.get("competitor_yt_channels") or [])
    bench_videos = fetch_benchmark_youtube_channels(bench_list, yt_key)
    mistakes = load_json(ROOT / "data/mistakes_notebook.json", {"lessons": []}).get("lessons", [])[-15:]

    brief = {
        "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "youtube_api_active": bool(yt_key),
        "benchmark_videos": bench_videos[:20],
        "youtube_trending_in": yt_intel["trending_in"][:8],
        "youtube_trending_us": yt_intel["trending_us"][:6],
        "youtube_niche_shorts": yt_intel["niche_shorts"][:10],
        "trending_tags": yt_intel["trending_tags"] or ["shorts", "hindi", "story", "suspense", "twist", "viral", "india", "facts"],
        "reddit_high_interaction": reddit[:12],
        "google_news_in": news_in[:6],
        "recent_mistakes_summary": [m.get("lesson", "") for m in mistakes[-10:]],
        "brand_directives": {
            bid: {
                "recovery_mode": bi.get("recovery_mode", False),
                "winning_patterns": bi.get("winning_patterns", []),
                "weak_patterns": bi.get("weak_patterns", []),
                "next_week_guidance": bi.get("next_week_guidance", ""),
            }
            for bid, bi in (insights.get("brand_insights") or {}).items()
        },
    }
    save_json(ROOT / "data/intel_brief.json", brief)
    insights["trending_seeds"] = (reddit[:8] + news_in[:4])
    return brief


def run_team_study_roundtable(config: dict, history: dict, insights: dict) -> dict:
    """
    ALL-5-AGENT STUDY MODE ROUNDTABLE:
    Soren + Kael + Lyra + Orion each contribute core + cross-department observations on Benchmark YouTube Channels,
    Trending Shorts, Reddit debates, and Mistakes Notebook -> AIRA Chief of Staff synthesizes data/reference_playbook.json.
    """
    brief = build_team_intel_brief(config, insights)
    pb_path = ROOT / "data/reference_playbook.json"
    pb = load_json(pb_path, {
        "updated_at": "",
        "story_rules": [],
        "visual_rules": [],
        "pacing_rules": [],
        "audio_rules": [],
        "aira_chief_rubric": [],
        "cross_team_notes": [],
        "study_sessions": [],
    })

    model = config["global"].get("gemini_model", "gemini-3.8-flash")
    fallbacks = config["global"].get("gemini_fallback_models", ["gemini-3.5-flash-lite"])
    recent_reels = [
        {
            "title": r.get("title"),
            "script_score": r.get("quality_score"),
            "visual_score": r.get("visual_score"),
            "duration": r.get("duration"),
            "cuts": r.get("beats_count"),
        }
        for r in history.get("reels", []) if not r.get("error")
    ][-8:]

    prompt = f"""You are chairing an ALL-5-MEMBER EXECUTIVE STUDY ROUNDTABLE for AIRA Studio OS.
Every agent MUST study the data from their own specialty AND give 1 cross-department observation like a real creative team:
- Soren (Data & Growth Analyst): Hook patterns, comment triggers, trending tags, packaging.
- Kael (Story Director): 0-2s scroll-stop hooks, physical clues, logical twists + visual-payoff note for Lyra.
- Lyra (Visual & Audio Director): 1.8-2.3s fast hard-cuts, shot-variety (wide/object/POV/reaction), single art style lock, voice pacing + script rhythm note for Kael.
- Orion (Systems Watchdog): Technical consistency rules (FLUX single-provider lock, single-gender voice lock, zero cross-dissolve ghosting, fictional bank names).
- AIRA (Chief of Staff — Supreme Trainer): Synthesizes ALL 4 directors into an upgraded Master Studio Playbook & Chief Quality Rubric.

BENCHMARK YOUTUBE CHANNELS STUDIED:
{json.dumps(brief.get('benchmark_videos', [])[:14], ensure_ascii=False)}

YOUTUBE VIRAL SHORTS & TRENDING:
{json.dumps((brief.get('youtube_niche_shorts') or [])[:6] + (brief.get('youtube_trending_in') or [])[:5], ensure_ascii=False)}

REDDIT HIGH-COMMENT HUMAN DEBATES:
{json.dumps((brief.get('reddit_high_interaction') or [])[:6], ensure_ascii=False)}

OUR RECENT REELS & MISTAKES NOTEBOOK:
Reels: {json.dumps(recent_reels, ensure_ascii=False)}
Mistakes: {json.dumps(brief.get('recent_mistakes_summary', []), ensure_ascii=False)}

EXISTING PLAYBOOK RULES (refine & upgrade, don't duplicate):
{json.dumps({k: pb.get(k, [])[-5:] for k in ('story_rules', 'visual_rules', 'pacing_rules', 'aira_chief_rubric')}, ensure_ascii=False)}

Return ONLY valid JSON:
{{
  "story_rules": ["4-5 concrete, actionable script/hook/twist rules for Kael"],
  "visual_rules": ["4-5 concrete shot-variety, lighting, art-style lock rules for Lyra"],
  "pacing_rules": ["3-4 concrete cut-speed (1.8-2.3s), rhythm & retention rules"],
  "audio_rules": ["2-3 concrete voice emotion, single-voice lock & SFX rules"],
  "aira_chief_rubric": ["4 sharp pass/fail criteria AIRA enforces before approving any reel"],
  "cross_team_notes": [
    {{"agent": "Kael", "observation": "1-sentence cross-team insight for Lyra/Soren"}},
    {{"agent": "Lyra", "observation": "1-sentence cross-team insight for Kael/Orion"}},
    {{"agent": "Soren", "observation": "1-sentence growth/retention insight for Kael/Lyra"}},
    {{"agent": "Orion", "observation": "1-sentence reliability guardrail for Lyra"}}
  ],
  "aira_debrief": "2-sentence executive summary from AIRA to Arpit about what the 5-member team learned today"
}}"""

    res = call_gemini_resilient(prompt, model, fallbacks)
    now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()[:16]
    for key in ("story_rules", "visual_rules", "pacing_rules", "audio_rules", "aira_chief_rubric"):
        new_items = [str(x).strip()[:200] for x in (res.get(key) or []) if str(x).strip()]
        if new_items:
            pb[key] = new_items[:8]
    if res.get("cross_team_notes"):
        pb["cross_team_notes"] = res["cross_team_notes"][:6]
    pb["updated_at"] = now_iso
    pb.setdefault("study_sessions", []).append({
        "timestamp": now_iso,
        "source": f"Auto Roundtable ({len(brief.get('benchmark_videos', []))} benchmark + YT/Reddit)",
        "aira_debrief": str(res.get("aira_debrief", ""))[:260],
    })
    pb["study_sessions"] = pb["study_sessions"][-25:]
    save_json(pb_path, pb)

    # Notify Founder via Telegram/Email
    notes_list = [f"{n.get('agent')}: {n.get('observation')}" for n in (res.get("cross_team_notes") or [])[:4]]
    tg, plain = format_ceo_dispatch(
        "All-5 Team Study Session Complete",
        "PLAYBOOK UPGRADED · AIRA × KAEL × LYRA × SOREN × ORION",
        notes_list or ["Reference Playbook updated from Benchmark Channels & Trending Shorts."],
        res.get("aira_debrief", "Master Playbook synced for next production run."),
    )
    send_telegram(tg)
    send_email_alert("AIRA Studio OS · Team Study Debrief", plain)
    print(f"[STUDY ROUNDTABLE DONE] {res.get('aira_debrief', '')}")
    return pb


def run_daily_pulse(config: dict, history: dict, insights: dict):
    yt_key = os.environ.get("YT_API_KEY", "").strip()
    meta_default = os.environ.get("META_SYSTEM_USER_TOKEN", "").strip()
    threshold = int(config["global"].get("stuck_views_threshold", 500))
    streak_need = int(config["global"].get("stuck_views_streak", 5))

    for reel in history.get("reels", [])[-60:]:
        if reel.get("error"):
            continue
        pub = reel.get("publish") or {}
        ig_id = (pub.get("instagram") or {}).get("media_id")
        fb_id = (pub.get("facebook") or {}).get("video_id")
        yt_id = (pub.get("youtube") or {}).get("video_id")
        m_ig = fetch_ig_metrics(ig_id, meta_default) if ig_id else {}
        m_fb = fetch_fb_metrics(fb_id, meta_default) if fb_id else {}
        m_yt = fetch_yt_metrics(yt_id, yt_key) if yt_id else {}

        vals = [v for v in [m_ig.get("views"), m_fb.get("views"), m_yt.get("views")] if isinstance(v, int)]
        if vals:
            reel["metrics"] = {
                "views": sum(vals),
                "ig_views": m_ig.get("views") or 0,
                "fb_views": m_fb.get("views") or 0,
                "yt_views": m_yt.get("views") or 0,
                "likes": (m_ig.get("likes") or 0) + (m_fb.get("likes") or 0) + (m_yt.get("likes") or 0),
                "comments": (m_ig.get("comments") or 0) + (m_fb.get("comments") or 0) + (m_yt.get("comments") or 0),
            }

    now = datetime.datetime.now(datetime.timezone.utc)
    cutoff_7d = now - datetime.timedelta(days=7)
    cutoff_14d = now - datetime.timedelta(days=14)

    all_reels = [r for r in history.get("reels", []) if not r.get("error")]
    total_views = total_likes = total_comments = views_7d = views_prev_7d = 0
    top_reel = {"title": "", "brand_id": "", "views": 0}
    b_ins = insights.setdefault("brand_insights", {})
    top_brand = {"id": "", "views": 0}

    for b in config.get("brands", []):
        bid = b["id"]
        b_reels = [r for r in all_reels if r.get("brand_id") == bid]
        measured = [r for r in b_reels if isinstance((r.get("metrics") or {}).get("views"), int)]
        last_n = measured[-streak_need:]
        stuck = len(last_n) >= streak_need and all(r["metrics"]["views"] < threshold for r in last_n)

        b_total_views = sum(r["metrics"]["views"] for r in measured)
        b_ig = sum((r["metrics"].get("ig_views") or 0) for r in measured)
        b_fb = sum((r["metrics"].get("fb_views") or 0) for r in measured)
        b_yt = sum((r["metrics"].get("yt_views") or 0) for r in measured)

        b_7d = b_prev_7d = 0
        for r in measured:
            try:
                ts = datetime.datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00"))
            except Exception:
                continue
            v = r["metrics"]["views"]
            if ts >= cutoff_7d:
                b_7d += v
            elif ts >= cutoff_14d:
                b_prev_7d += v
            if v > top_reel["views"]:
                top_reel = {"title": r.get("title", ""), "brand_id": bid, "views": v}

        total_views += b_total_views
        total_likes += sum((r["metrics"].get("likes") or 0) for r in measured)
        total_comments += sum((r["metrics"].get("comments") or 0) for r in measured)
        views_7d += b_7d
        views_prev_7d += b_prev_7d
        if b_total_views > top_brand["views"]:
            top_brand = {"id": bid, "views": b_total_views}

        growth_pct = round(((b_7d - b_prev_7d) / b_prev_7d) * 100, 1) if b_prev_7d > 0 else (100.0 if b_7d > 0 else 0.0)
        cur = b_ins.setdefault(bid, {})
        cur["recovery_mode"] = stuck
        cur["reels_count"] = len(b_reels)
        cur["total_views"] = b_total_views
        cur["ig_views"] = b_ig
        cur["fb_views"] = b_fb
        cur["yt_views"] = b_yt
        cur["views_7d"] = b_7d
        cur["growth_pct_7d"] = growth_pct
        cur["recent_avg_views"] = round(sum(r["metrics"]["views"] for r in measured[-10:]) / len(measured[-10:]), 1) if measured else 0
        cur["recovery_reason"] = (
            f"Last {streak_need} reels under {threshold} views -> switching to 24s high-loop hook shock mode."
            if stuck else ""
        )

    net_growth = round(((views_7d - views_prev_7d) / views_prev_7d) * 100, 1) if views_prev_7d > 0 else (100.0 if views_7d > 0 else 0.0)
    measured_all = [r for r in all_reels if isinstance((r.get("metrics") or {}).get("views"), int)]
    insights["network_summary"] = {
        "total_reels_rendered": len(all_reels),
        "total_views": total_views,
        "total_likes": total_likes,
        "total_comments": total_comments,
        "views_last_7d": views_7d,
        "growth_pct_7d": net_growth,
        "avg_views_per_reel": round(total_views / len(measured_all), 1) if measured_all else 0,
        "top_brand_id": top_brand["id"],
        "top_reel": top_reel,
    }
    insights["last_daily_pulse"] = now.isoformat()
    build_team_intel_brief(config, insights)


def run_weekly_strategy(config: dict, history: dict, insights: dict):
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = config["global"].get("gemini_model", "gemini-3.8-flash")
    fallbacks = config["global"].get("gemini_fallback_models", ["gemini-3.5-flash-lite"])
    brief = load_json(ROOT / "data/intel_brief.json", {})

    if not api_key:
        insights["last_weekly_analysis"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        return

    b_ins = insights.setdefault("brand_insights", {})
    for b in config.get("brands", []):
        bid = b["id"]
        comp_titles = fetch_competitor_yt_rss(b.get("competitor_yt_channels", []))
        recent = [
            {"title": r.get("title"), "topic": r.get("topic"), "quality": r.get("quality_score"), "visual": r.get("visual_score"), "views": (r.get("metrics") or {}).get("views")}
            for r in history.get("reels", []) if r.get("brand_id") == bid and not r.get("error")
        ][-14:]

        prompt = f"""You are Soren (Data & Growth Analyst) for '{b['name']}' ({b['niche']}).
OUR LAST 14 REELS: {json.dumps(recent, ensure_ascii=False)}
YOUTUBE TRENDING & NICHE SHORTS: {json.dumps((brief.get('youtube_niche_shorts') or [])[:6] + (brief.get('youtube_trending_in') or [])[:4], ensure_ascii=False)}
BENCHMARK & COMPETITOR RECENT TITLES: {json.dumps(comp_titles, ensure_ascii=False)}
REDDIT HIGH-COMMENT DEBATES: {json.dumps((brief.get('reddit_high_interaction') or [])[:6], ensure_ascii=False)}
PAST MISTAKES NOTEBOOK: {json.dumps(brief.get('recent_mistakes_summary', []), ensure_ascii=False)}

Return ONLY valid JSON:
{{
  "winning_patterns": ["2-3 concise patterns that drive comments, shares & retention"],
  "weak_patterns": ["1-2 things Kael and Lyra must avoid next week"],
  "next_week_guidance": "2-sentence sharp creative & visual directive for Kael and Lyra",
  "suggested_hooks": ["3 high-curiosity 4-word hooks for next week"],
  "recommended_tags": ["6-8 high-reach hashtags/tags matching current YouTube & IG trends"]
}}"""
        try:
            parsed = call_gemini_resilient(prompt, model, fallbacks)
            b_ins.setdefault(bid, {}).update(parsed)
        except Exception as exc:
            print(f"[SOREN WARN] Weekly Gemini failed for {bid}: {exc}")

    insights["last_weekly_analysis"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    build_team_intel_brief(config, insights)


def check_and_send_milestones(config: dict, history: dict, insights: dict):
    thresholds = [1000, 5000, 10000, 50000, 100000, 500000, 1000000]
    notified = set(insights.setdefault("milestones_notified", []))
    unlocked = []
    brand_map = {b["id"]: b["name"] for b in config.get("brands", [])}

    for bid, b_data in (insights.get("brand_insights") or {}).items():
        v = int(b_data.get("total_views") or 0)
        for t in thresholds:
            key = f"brand:{bid}:{t}"
            if v >= t and key not in notified:
                notified.add(key)
                unlocked.append(f"Brand Milestone: {brand_map.get(bid, bid)} crossed {t:,} total views (now {v:,})")

    for r in history.get("reels", []):
        if r.get("error"):
            continue
        v = (r.get("metrics") or {}).get("views")
        if not isinstance(v, int):
            continue
        slug = (r.get("title") or "reel")[:24]
        for t in thresholds:
            key = f"reel:{r.get('brand_id')}:{slug}:{t}"
            if v >= t and key not in notified:
                notified.add(key)
                unlocked.append(f"Reel Hit {t:,} Views: '{r.get('title')}' ({brand_map.get(r.get('brand_id'), '')})")

    insights["milestones_notified"] = sorted(notified)[-500:]
    if unlocked:
        tg, plain = format_ceo_dispatch(
            "Achievement & Milestone Unlocked",
            f"{len(unlocked)} NEW MILESTONE(S)",
            unlocked[:10],
            "Soren (Growth Analyst) logged this achievement in your network analytics.",
        )
        send_telegram(tg)
        send_email_alert("AIRA Studio OS · Milestone Unlocked", plain)


def send_weekly_ceo_report(config: dict, insights: dict):
    net = insights.get("network_summary") or {}
    b_ins = insights.get("brand_insights") or {}
    items = [
        f"Network 7d Views: {net.get('views_last_7d', 0):,} ({net.get('growth_pct_7d', 0):+.1f}% vs prev 7d)",
        f"Total Rendered Reels: {net.get('total_reels_rendered', 0)} · Avg Views/Reel: {net.get('avg_views_per_reel', 0)}",
    ]
    for b in config.get("brands", []):
        if not b.get("enabled"):
            continue
        bi = b_ins.get(b["id"]) or {}
        win = (bi.get("winning_patterns") or ["Gathering initial baseline"])[0]
        weak = (bi.get("weak_patterns") or ["None flagged"])[0]
        guide = bi.get("next_week_guidance") or "Maintain fast-cut cinema twists."
        rec = "RECOVERY 24s ACTIVE" if bi.get("recovery_mode") else "FAST-CUT CINEMA"
        items.append(f"{b['name']} [{rec}] — Observed: {win} | Avoided: {weak} | Action: {guide}")

    tg, plain = format_ceo_dispatch(
        "Weekly CEO Board Report (Sunday Strategy)",
        "SOREN YOUTUBE + BENCHMARK INTEL & ACTION PLAN",
        items,
        "Intel Brief & Playbook updated for Kael, Lyra, Orion, and AIRA.",
    )
    send_telegram(tg)
    send_email_alert("AIRA Studio OS · Weekly CEO Board Report", plain)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["daily", "study", "weekly"], default="daily")
    args = parser.parse_args()

    config = load_json(ROOT / "studio-config.json", {})
    history = load_json(ROOT / "data/history.json", {"reels": []})
    insights = load_json(ROOT / "data/insights.json", {"brand_insights": {}})

    run_daily_pulse(config, history, insights)
    check_and_send_milestones(config, history, insights)

    if args.mode == "study" or (args.mode == "daily" and config.get("global", {}).get("study_mode", False)):
        run_team_study_roundtable(config, history, insights)
    if args.mode == "weekly":
        run_team_study_roundtable(config, history, insights)
        run_weekly_strategy(config, history, insights)
        send_weekly_ceo_report(config, insights)

    # Auto-promote high-performing Shorts into data/winners_vault.json so Kael learns from real hits!
    try:
        wv_path = ROOT / "data/winners_vault.json"
        wv = load_json(wv_path, {"winners": []})
        existing_titles = {str(x.get("title", "")).lower() for x in (wv.get("winners") or [])}
        # v23.6 Learning Loop: promote >=300 views globally PLUS top 2 per brand (>=50 views) so newer channels learn immediately!
        recent_reels = [r for r in (history.get("reels") or [])[-60:] if r.get("title") and r.get("title") != "FAILED_RUN"]
        per_brand_top = {}
        for r in recent_reels:
            bid = r.get("brand_id")
            v_cnt = int((r.get("metrics") or {}).get("views") or 0)
            if bid and v_cnt >= 50:
                per_brand_top.setdefault(bid, []).append((v_cnt, r))
        candidates = []
        for r in recent_reels:
            if int((r.get("metrics") or {}).get("views") or 0) >= 300:
                candidates.append(r)
        for bid, items in per_brand_top.items():
            items.sort(key=lambda x: x[0], reverse=True)
            for _, r in items[:2]:
                candidates.append(r)
        for r in candidates:
            v_cnt = int((r.get("metrics") or {}).get("views") or 0)
            t_str = str(r.get("title") or "").strip()
            if t_str and t_str.lower() not in existing_titles:
                wv.setdefault("winners", []).append({
                    "brand_id": r.get("brand_id"),
                    "title": t_str,
                    "topic": r.get("topic", ""),
                    "format_id": r.get("format_id", ""),
                    "views": v_cnt,
                    "hook": r.get("hook", ""),
                })
                existing_titles.add(t_str.lower())
        wv["winners"] = sorted(wv.get("winners") or [], key=lambda x: int(x.get("views") or 0), reverse=True)[:40]
        save_json(wv_path, wv)
    except Exception:
        pass
    save_json(ROOT / "data/history.json", history)
    save_json(ROOT / "data/insights.json", insights)
    print(f"[SOREN + TEAM DONE] mode={args.mode}")


if __name__ == "__main__":
    main()
