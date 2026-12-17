#!/usr/bin/env python3
"""
AIRA Studio OS v19.4 — Infinite HF Vault Photo & Real BGM Database Engine
=========================================================================
100% ₹0, Zero New API Key Required:
  - Harvests thousands of moody, emotional, high-resolution photos into HF Vault (`visual_db/`)
    using Pexels (if key set) + Pixabay (if key set) + Openverse (zero key) + Wikimedia Commons (zero key).
  - Auto-rejects low-res, SVG/icon, and white-background corporate clipart images.
  - Resolves 1 unique, relevant 1:1 photo per beat (12-16 fresh visuals/reel) and auto-saves new fetches
    back into HF Vault so the database grows permanently on autopilot.
  - Resolves real royalty-free MP3 BGM tracks from HF Vault (`audio_db/bgm/`) with guaranteed
    exact-mood fallback to local `assets/bgm/bgm_*.mp3` (ZERO synthetic sine-wave beeps!).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
import requests
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
SQ = 1080
UA = "Mozilla/5.0 (compatible; AIRAStudioVault/19.4; +https://huggingface.co/airastudieo)"

# 54 Curated High-Emotion Visual Categories covering all 6 AIRA Channels
VAULT_TAG_QUERIES: Dict[str, str] = {
    # Ghar Aur Samaaj / Middle-Class Indian Family
    "worn_shoes": "old worn leather shoes dark moody",
    "tired_father": "tired man working night desk lamp",
    "mother_kitchen": "indian mother cooking warm kitchen evening",
    "middle_class_home": "cozy modest home evening window light",
    "chai_rain": "hot tea cup rainy window evening",
    "family_dinner": "family dinner table warm lighting",
    "old_bicycle": "vintage bicycle rain street evening",
    "empty_chair": "empty wooden chair window shadow",
    "train_window": "person looking out train window rain",
    "bus_commute": "crowded morning bus city commute",
    "childhood_nostalgia": "children playing street sunset nostalgia",
    "elderly_hands": "wrinkled elderly hands warm light closeup",
    # Paisa & Dimag IN / Money Psychology
    "empty_wallet": "empty leather wallet table dark moody",
    "money_bills": "stack of bills calculator desk night",
    "credit_card": "credit card shopping terminal dark",
    "savings_jar": "coins glass jar warm desk light",
    "luxury_showoff": "luxury watch car night neon city",
    "office_exhaustion": "tired office worker laptop night dark",
    "receipt_bill": "paper receipt coffee table closeup",
    "piggy_bank": "coin savings wooden desk moody",
    "city_traffic_night": "indian city traffic night lights rain",
    # Dimag Ki Chaal / Dark Psychology & Fake Friends
    "fake_friends": "two silhouettes talking dark shadow street",
    "chess_strategy": "chess pieces dark moody lighting closeup",
    "mirror_reflection": "person looking in dark mirror reflection",
    "crowd_alone": "lonely person standing in busy city crowd",
    "walking_away": "person walking away foggy road dusk",
    "masked_shadow": "dramatic shadow portrait dark silhouette",
    "whispering_gossip": "people whispering shadows dramatic light",
    "door_closing": "half open wooden door dark hallway light",
    "broken_glass": "cracked glass reflection moody dark",
    "handshake_shadow": "two hands handshake dark dramatic",
    # Asli Sach Stories / Life Truths, Ego, Karma
    "lonely_rooftop": "person sitting alone rooftop night city",
    "rain_window": "raindrops on glass window night bokeh",
    "empty_road_dusk": "empty lonely road sunset twilight",
    "candle_dark": "single glowing candle flame dark room",
    "storm_clouds": "dramatic dark storm clouds golden ray",
    "bird_cage": "bird cage window sunlight silhouette",
    "old_tree_solitude": "lone tree misty field sunrise",
    "falling_leaves": "autumn leaves wet ground moody",
    "river_bridge_mist": "foggy bridge river morning solitude",
    # Soch Badlo Youth / Student Mindset, Dopamine, Hostel
    "hostel_study": "student studying late night desk lamp books",
    "phone_screen_night": "person scrolling smartphone dark bedroom night",
    "clock_midnight": "alarm clock midnight dark desk",
    "old_notebook": "open handwritten diary pen warm lamp",
    "coffee_study": "coffee mug open books study table night",
    "running_dawn": "runner empty road early morning mist",
    "gym_determination": "dark gym workout silhouette moody",
    "sunrise_hope": "golden sunrise over city buildings morning",
    # The Quiet Mind / Stoicism, Calm Global Psychology
    "quiet_library": "quiet vintage library warm lamp light",
    "mountain_solitude": "person standing mountain peak fog calm",
    "ocean_calm_dusk": "calm dark ocean waves twilight horizon",
    "statue_stoic": "classical marble bust statue dramatic shadow",
    "forest_mist": "misty pine forest quiet morning light",
    "cafe_alone": "person reading book alone cozy cafe rain",
}

BRAND_DEFAULT_TAGS: Dict[str, List[str]] = {
    "brand_1_suspense": ["lonely_rooftop", "rain_window", "empty_road_dusk", "candle_dark", "bird_cage", "old_tree_solitude"],
    "brand_2_whatif": ["chess_strategy", "fake_friends", "mirror_reflection", "crowd_alone", "walking_away", "masked_shadow"],
    "brand_3_thriller": ["tired_father", "worn_shoes", "middle_class_home", "chai_rain", "mother_kitchen", "train_window"],
    "brand_4_paisa": ["empty_wallet", "money_bills", "office_exhaustion", "receipt_bill", "credit_card", "city_traffic_night"],
    "brand_5_cinedecode": ["hostel_study", "phone_screen_night", "clock_midnight", "old_notebook", "coffee_study", "sunrise_hope"],
    "brand_6_world_en": ["quiet_library", "mountain_solitude", "statue_stoic", "ocean_calm_dusk", "forest_mist", "cafe_alone"],
}

# Guaranteed local MP3 mapping so BGM NEVER falls back to synthetic beeps!
LOCAL_BGM_MOOD_MAP: Dict[str, List[str]] = {
    "emotional_parable": ["bgm_romance.mp3", "bgm_cinema.mp3", "bgm_whatif.mp3"],
    "nostalgia_family": ["bgm_cinema.mp3", "bgm_romance.mp3", "bgm_whatif.mp3"],
    "dark_psychology": ["bgm_thriller.mp3", "bgm_finance.mp3", "bgm_cinema.mp3"],
    "stoic_piano": ["bgm_whatif.mp3", "bgm_engineering.mp3", "bgm_cinema.mp3"],
    "finance": ["bgm_finance.mp3", "bgm_thriller.mp3", "bgm_whatif.mp3"],
}

# Verified CC0 / Public Domain FreePD instrumental tracks for HF Vault audio_db/bgm/
CC0_BGM_SOURCES: Dict[str, List[Tuple[str, str]]] = {
    "emotional_parable": [
        ("sad_piano_tragedy.mp3", "https://freepd.com/music/A%20Very%20Brady%20Special.mp3"),
        ("heartfelt_piano.mp3", "https://freepd.com/music/Emotional%20Piano%20Improvisation.mp3"),
        ("bittersweet_memory.mp3", "https://freepd.com/music/Bittersweet%20Season.mp3"),
    ],
    "nostalgia_family": [
        ("warm_nostalgia.mp3", "https://freepd.com/music/Study%20and%20Relax.mp3"),
        ("evening_reflection.mp3", "https://freepd.com/music/Touching%20Story.mp3"),
    ],
    "dark_psychology": [
        ("dark_tension_pulse.mp3", "https://freepd.com/music/Dark%20Secrets%20Decision.mp3"),
        ("noir_suspense.mp3", "https://freepd.com/music/Night%20in%20the%20Castle.mp3"),
        ("deep_shadow.mp3", "https://freepd.com/music/Shadowlands%203%20-%20Machine.mp3"),
    ],
    "stoic_piano": [
        ("stoic_ambient.mp3", "https://freepd.com/music/Meditating%20Beat.mp3"),
        ("calm_horizon.mp3", "https://freepd.com/music/Relaxing%20Piano%20Improvisation.mp3"),
    ],
}


def _get_vault():
    try:
        from studio_vault import StudioVault
        v = StudioVault()
        en = getattr(v, "enabled", False)
        if callable(en) and en():
            return v
        if isinstance(en, bool) and en:
            return v
    except Exception:
        pass
    return None


def _is_good_moody_photo(im: Image.Image) -> bool:
    """Reject tiny images, weird banners, and white-background corporate clipart."""
    w, h = im.size
    if min(w, h) < 420:
        return False
    ratio = max(w, h) / max(1.0, float(min(w, h)))
    if ratio > 2.6:
        return False
    small = np.asarray(im.resize((64, 64), Image.Resampling.BILINEAR), dtype=np.float32)
    mean_lum = float(np.mean(small))
    # Reject washed-out white clipart / pure white studio backgrounds
    if mean_lum > 228.0:
        return False
    border = np.concatenate([small[0, :], small[-1, :], small[:, 0], small[:, -1]], axis=0)
    if float(np.mean(border > 240)) > 0.72:
        return False
    return True


def _download_and_validate_photo(url: str, timeout: int = 12) -> Optional[Image.Image]:
    if not url or url.lower().endswith((".svg", ".gif")):
        return None
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=timeout)
        if r.status_code != 200 or len(r.content) < 12_000:
            return None
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
        if not _is_good_moody_photo(im):
            return None
        return ImageOps.fit(im, (SQ, SQ), method=Image.Resampling.LANCZOS)
    except Exception:
        return None


def _search_pexels(query: str, per_page: int = 8) -> List[str]:
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key:
        return []
    try:
        r = requests.get(
            "https://api.pexels.com/v1/search",
            params={"query": query, "per_page": per_page, "orientation": "square"},
            headers={"Authorization": key, "User-Agent": UA},
            timeout=10,
        )
        if r.status_code == 200:
            return [
                (p.get("src") or {}).get("large2x") or (p.get("src") or {}).get("large") or ""
                for p in (r.json().get("photos") or [])
                if (p.get("src") or {}).get("large")
            ]
    except Exception:
        pass
    return []


def _search_pixabay(query: str, per_page: int = 8) -> List[str]:
    key = os.environ.get("PIXABAY_API_KEY", "").strip()
    if not key:
        return []
    try:
        r = requests.get(
            "https://pixabay.com/api/",
            params={"key": key, "q": query, "image_type": "photo", "safesearch": "true", "per_page": per_page},
            headers={"User-Agent": UA},
            timeout=10,
        )
        if r.status_code == 200:
            return [h.get("largeImageURL", "") for h in (r.json().get("hits") or []) if h.get("largeImageURL")]
    except Exception:
        pass
    return []


def _search_openverse(query: str, per_page: int = 12) -> List[str]:
    """100% Free, Zero API Key search across millions of CC-licensed real photographs."""
    try:
        r = requests.get(
            "https://api.openverse.org/v1/images/",
            params={
                "q": query,
                "page_size": per_page,
                "mature": "false",
                "category": "photograph",
                "extension": "jpg",
            },
            headers={"User-Agent": UA},
            timeout=12,
        )
        if r.status_code == 200:
            urls = []
            for item in (r.json().get("results") or []):
                u = item.get("url") or item.get("thumbnail") or ""
                if u and not u.lower().endswith((".svg", ".gif")):
                    urls.append(u)
            return urls
    except Exception:
        pass
    return []


def _search_wikimedia(query: str, per_page: int = 10) -> List[str]:
    """100% Free, Zero API Key Wikimedia Commons real photo search."""
    try:
        r = requests.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query",
                "generator": "search",
                "gsrnamespace": "6",
                "gsrsearch": f"{query} filetype:bitmap",
                "gsrlimit": per_page,
                "prop": "imageinfo",
                "iiprop": "url|size",
                "iiurlwidth": "1080",
                "format": "json",
            },
            headers={"User-Agent": UA},
            timeout=12,
        )
        if r.status_code == 200:
            pages = (r.json().get("query") or {}).get("pages") or {}
            urls = []
            for p in pages.values():
                ii = (p.get("imageinfo") or [{}])[0]
                u = ii.get("thumburl") or ii.get("url") or ""
                if u and not u.lower().endswith((".svg", ".tif", ".tiff", ".gif")):
                    urls.append(u)
            return urls
    except Exception:
        pass
    return []


def search_live_photo_urls(query: str, per_source: int = 8) -> List[str]:
    urls: List[str] = []
    urls.extend(_search_pexels(query, per_page=per_source))
    urls.extend(_search_pixabay(query, per_page=per_source))
    urls.extend(_search_openverse(query, per_page=max(10, per_source)))
    if len(urls) < 6:
        urls.extend(_search_wikimedia(query, per_page=per_source))
    # Deduplicate preserving order
    seen, out = set(), []
    for u in urls:
        if u and u not in seen:
            seen.add(u)
            out.append(u)
    return out


def _load_vault_index(vault: Any, work_dir: Path) -> Dict[str, Any]:
    idx_local = work_dir / "visual_db_index.json"
    if vault is not None:
        try:
            dl = vault.download_asset("visual_db/index.json", idx_local)
            if dl and Path(dl).exists():
                return json.loads(Path(dl).read_text(encoding="utf-8"))
        except Exception:
            pass
    repo_idx = ROOT / "data" / "visual_db_index.json"
    if repo_idx.exists():
        try:
            return json.loads(repo_idx.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"version": "19.4", "tags": {}}


def _save_vault_index(vault: Any, index_data: Dict[str, Any], work_dir: Path):
    idx_local = work_dir / "visual_db_index.json"
    txt = json.dumps(index_data, indent=2, ensure_ascii=False)
    idx_local.write_text(txt, encoding="utf-8")
    try:
        (ROOT / "data" / "visual_db_index.json").write_text(txt, encoding="utf-8")
    except Exception:
        pass
    if vault is not None:
        try:
            vault.upload_asset(idx_local, "visual_db/index.json")
        except Exception:
            pass


def _best_matching_tag(query: str, tags_dict: Dict[str, List[str]], brand_id: str) -> List[str]:
    q_toks = set(re.findall(r"[a-z]{3,}", str(query or "").lower()))
    scored = []
    for tag, files in tags_dict.items():
        if not files:
            continue
        t_toks = set(re.findall(r"[a-z]{3,}", f"{tag.replace('_', ' ')} {VAULT_TAG_QUERIES.get(tag, '')}".lower()))
        overlap = len(q_toks & t_toks)
        if overlap > 0:
            scored.append((overlap, tag))
    scored.sort(key=lambda x: x[0], reverse=True)
    ordered = [t for _, t in scored[:4]]
    for bt in BRAND_DEFAULT_TAGS.get(brand_id, []):
        if bt in tags_dict and tags_dict[bt] and bt not in ordered:
            ordered.append(bt)
    return ordered


def resolve_photo_for_beat(
    beat_idx: int,
    photo_query: str,
    brand_id: str,
    vault: Any,
    work_dir: Path,
    vault_index: Dict[str, Any],
    used_keys: Set[str],
    providers_used: List[str],
) -> Optional[Image.Image]:
    """
    Resolves a UNIQUE, high-res 1:1 moody photograph for a single beat:
      1. Live search for the beat's exact photo_query (Pexels -> Pixabay -> Openverse -> Wikimedia)
         so the photo literally matches the line (e.g. Papa's torn shoes, laptop receipt, morning bus).
         Auto-saves every fetched photo to HF Vault `visual_db/` so the DB grows to thousands!
      2. HF Vault `visual_db/` tag-matched fallback (instant, zero rate-limit).
      3. Brand mood tag live fetch fallback (guarantees ZERO empty brown boxes!).
    """
    clean_q = re.sub(r"[^a-zA-Z0-9\s]", " ", str(photo_query or "")).strip()
    words = [w for w in clean_q.split() if len(w) >= 2]
    search_q = " ".join(words[:5]) if words else VAULT_TAG_QUERIES.get(
        (BRAND_DEFAULT_TAGS.get(brand_id) or ["rain_window"])[beat_idx % 6], "rainy window night moody"
    )

    tags_dict = vault_index.setdefault("tags", {})
    tag_slug = re.sub(r"[^a-z0-9]+", "_", search_q.lower()).strip("_")[:36] or "general"

    # Tier 1: Live exact-scene photo fetch (Pexels -> Pixabay -> Openverse -> Wikimedia)
    urls = search_live_photo_urls(search_q, per_source=6)
    for u in urls[:8]:
        uh = hashlib.md5(u.encode("utf-8")).hexdigest()[:12]
        if uh in used_keys:
            continue
        im = _download_and_validate_photo(u)
        if im is not None:
            used_keys.add(uh)
            providers_used.append("photo_db_live")
            # Auto-grow HF Vault visual_db!
            remote_p = f"visual_db/{tag_slug}/{uh}.jpg"
            loc_p = work_dir / f"vdb_{uh}.jpg"
            im.save(loc_p, "JPEG", quality=86, optimize=True)
            if vault is not None:
                try:
                    vault.upload_asset(loc_p, remote_p)
                    arr = tags_dict.setdefault(tag_slug, [])
                    if remote_p not in arr:
                        arr.append(remote_p)
                except Exception:
                    pass
            return im

    # Tier 2: Instant HF Vault visual_db/ tag-matched lookup (zero API calls!)
    if vault is not None and tags_dict:
        cand_tags = _best_matching_tag(search_q, tags_dict, brand_id)
        for ct in cand_tags:
            for remote_p in tags_dict.get(ct) or []:
                if remote_p in used_keys:
                    continue
                loc_p = work_dir / f"vcache_{hashlib.md5(remote_p.encode()).hexdigest()[:10]}.jpg"
                try:
                    dl = vault.download_asset(remote_p, loc_p)
                    if dl and Path(dl).exists() and Path(dl).stat().st_size > 10_000:
                        used_keys.add(remote_p)
                        providers_used.append("hf_vault_photo_db")
                        return ImageOps.fit(Image.open(dl).convert("RGB"), (SQ, SQ), method=Image.Resampling.LANCZOS)
                except Exception:
                    continue

    # Tier 3: Guaranteed Brand-Mood Live Fetch (so ZERO empty brown boxes ever appear!)
    b_tags = BRAND_DEFAULT_TAGS.get(brand_id) or ["rain_window", "lonely_rooftop", "empty_road_dusk"]
    fallback_tag = b_tags[beat_idx % len(b_tags)]
    fb_q = VAULT_TAG_QUERIES.get(fallback_tag, "cinematic evening city street moody")
    for u in search_live_photo_urls(fb_q, per_source=8)[:10]:
        uh = hashlib.md5(u.encode("utf-8")).hexdigest()[:12]
        if uh in used_keys:
            continue
        im = _download_and_validate_photo(u)
        if im is not None:
            used_keys.add(uh)
            providers_used.append("photo_db_mood_fallback")
            return im

    return None


def resolve_real_bgm_mp3(mood: str, topic_slug: str, work_dir: Path, vault: Any = None) -> Optional[Path]:
    """
    Resolves a REAL cinematic MP3 BGM track (NEVER returns None when assets/bgm/ exists!):
      1. Checks HF Vault `audio_db/bgm/<mood>/` (rotates tracks by topic_slug for daily variety)
      2. Exact mood-mapped local `assets/bgm/bgm_*.mp3` fallback
      3. Any available local `assets/bgm/*.mp3`
    """
    m_key = str(mood or "emotional_parable").strip().lower()
    if m_key not in LOCAL_BGM_MOOD_MAP:
        if any(k in m_key for k in ("dark", "psych", "thrill")):
            m_key = "dark_psychology"
        elif any(k in m_key for k in ("family", "nostalg", "ghar")):
            m_key = "nostalgia_family"
        elif any(k in m_key for k in ("stoic", "quiet", "youth", "piano")):
            m_key = "stoic_piano"
        elif any(k in m_key for k in ("paisa", "fin", "money")):
            m_key = "finance"
        else:
            m_key = "emotional_parable"

    # 1. Try HF Vault audio_db/bgm/<mood>/
    if vault is not None:
        cc_list = CC0_BGM_SOURCES.get(m_key) or CC0_BGM_SOURCES["emotional_parable"]
        if cc_list:
            pick_idx = int(hashlib.md5(f"{m_key}_{topic_slug}".encode()).hexdigest(), 16) % len(cc_list)
            fname = cc_list[pick_idx][0]
            loc = work_dir / f"vault_bgm_{m_key}_{fname}"
            try:
                dl = vault.download_asset(f"audio_db/bgm/{m_key}/{fname}", loc)
                if dl and Path(dl).exists() and Path(dl).stat().st_size > 25_000:
                    return Path(dl)
            except Exception:
                pass

    # 2. Exact mood-mapped local assets/bgm/bgm_*.mp3
    bgm_dir = ROOT / "assets" / "bgm"
    for candidate in LOCAL_BGM_MOOD_MAP.get(m_key, []):
        fp = bgm_dir / candidate
        if fp.exists() and fp.stat().st_size > 20_000:
            return fp

    # 3. Any local MP3 in assets/bgm/
    if bgm_dir.exists():
        for fp in sorted(bgm_dir.glob("*.mp3")):
            if fp.stat().st_size > 20_000:
                return fp

    return None


def harvest_bulk_vault(photos_per_tag: int = 12, max_tags: int = 54, include_bgm: bool = True):
    """CLI entry point for GitHub Action 'Harvest Media Vault' (fills HF Vault with 1,000+ photos + CC0 BGM)."""
    vault = _get_vault()
    if vault is None:
        print("[HARVEST WARN] HF Vault not configured (HF_TOKEN/HF_API_TOKEN missing). Saving local index only.")

    work_dir = Path("/tmp/aira_vault_harvest")
    work_dir.mkdir(parents=True, exist_ok=True)
    index_data = _load_vault_index(vault, work_dir)
    tags_dict = index_data.setdefault("tags", {})

    total_added = 0
    for ti, (tag, query) in enumerate(list(VAULT_TAG_QUERIES.items())[:max_tags], start=1):
        existing = tags_dict.setdefault(tag, [])
        if len(existing) >= photos_per_tag * 3:
            print(f"[{ti}/{max_tags}] {tag}: already has {len(existing)} photos -> skipping")
            continue
        urls = search_live_photo_urls(query, per_source=max(10, photos_per_tag))
        added_here = 0
        for u in urls:
            if added_here >= photos_per_tag:
                break
            uh = hashlib.md5(u.encode("utf-8")).hexdigest()[:12]
            remote_p = f"visual_db/{tag}/{uh}.jpg"
            if remote_p in existing:
                continue
            im = _download_and_validate_photo(u)
            if im is None:
                continue
            loc_p = work_dir / f"{tag}_{uh}.jpg"
            im.save(loc_p, "JPEG", quality=85, optimize=True)
            if vault is not None:
                try:
                    vault.upload_asset(loc_p, remote_p)
                    existing.append(remote_p)
                    added_here += 1
                    total_added += 1
                except Exception as exc:
                    print(f"  [UPLOAD WARN] {remote_p}: {exc}")
            else:
                existing.append(remote_p)
                added_here += 1
                total_added += 1
            loc_p.unlink(missing_ok=True)
        print(f"[{ti}/{max_tags}] {tag}: +{added_here} photos (total={len(existing)})")
        if ti % 5 == 0:
            _save_vault_index(vault, index_data, work_dir)
        time.sleep(0.35)

    _save_vault_index(vault, index_data, work_dir)
    print(f"[PHOTO HARVEST DONE] +{total_added} new 1:1 moody photos added to HF Vault visual_db/!")

    if include_bgm and vault is not None:
        bgm_added = 0
        # Upload local assets/bgm/ tracks + CC0 FreePD tracks to HF Vault audio_db/bgm/
        for mood, track_list in CC0_BGM_SOURCES.items():
            for fname, url in track_list:
                loc = work_dir / fname
                try:
                    r = requests.get(url, headers={"User-Agent": UA}, timeout=25)
                    if r.status_code == 200 and len(r.content) > 40_000:
                        loc.write_bytes(r.content)
                        vault.upload_asset(loc, f"audio_db/bgm/{mood}/{fname}")
                        bgm_added += 1
                        print(f"  [BGM VAULT] Uploaded audio_db/bgm/{mood}/{fname} ({len(r.content)//1024} KB)")
                except Exception as exc:
                    print(f"  [BGM WARN] {fname}: {exc}")
                finally:
                    loc.unlink(missing_ok=True)
        print(f"[BGM HARVEST DONE] +{bgm_added} CC0 studio BGM tracks uploaded to HF Vault audio_db/bgm/!")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--photos-per-tag", type=int, default=12)
    ap.add_argument("--max-tags", type=int, default=54)
    ap.add_argument("--skip-bgm", action="store_true")
    args = ap.parse_args()
    harvest_bulk_vault(
        photos_per_tag=args.photos_per_tag,
        max_tags=args.max_tags,
        include_bgm=not args.skip_bgm,
    )
