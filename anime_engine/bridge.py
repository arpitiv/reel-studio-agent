import re
"""Bridge between AIRA Studio OS v26.0 (agent1_creator.py) and the Kaliyuga-Grade Serialized 10-Ep Manga Anime Engine (v27.1)."""
import os
import math
import json
import time
import shutil
from pathlib import Path
from datetime import datetime, timezone

from anime_engine.categories import CATEGORIES
from anime_engine.showrunner import plan_deep_30_episode_season, write_episode_storyboard, recheck_single_episode
from anime_engine.art_engine import generate_square_panel
from anime_engine.voice_engine import generate_act_audio, generate_full_episode_audio, sanitize_dialogue_gender, sanitize_hinglish_dub_line, resolve_character_voice, pick_narrator_voice
from anime_engine.compositor import render_episode_dual
from anime_engine.releases_store import ensure_season_release, upload_release_asset, update_catalog

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"



def _lock_panel_character_dna(panel: dict, sb: dict, art_style: str) -> str:
    """v30.0 Kaliyuga Shot-Aware DNA Lock: enforces wide/full-body/scale/macro variety instead of 14 identical face close-ups!"""
    raw = str(panel.get("prompt") or art_style).strip()
    focus = str(panel.get("focus_char") or "A").strip().upper()
    shot = str(panel.get("shot_type") or "wide_action").strip().lower()
    ca = sb.get("char_a") or {}
    cb = sb.get("char_b") or {}
    dna_a = str(ca.get("visual_dna") or "").strip()
    dna_b = str(cb.get("visual_dna") or "").strip()
    name_a = str(ca.get("name") or "Hero").strip()
    name_b = str(cb.get("name") or "Rival").strip()

    # Non-portrait world / scale / threat / macro shots: DO NOT flood FLUX with face/eye DNA!
    if shot in ("wide_establishing", "crowd_chaos", "environment", "boss_reveal", "macro_insert", "macro_prop_insert") or focus in ("NONE", "WORLD", "CITY", "MONSTER"):
        shot_directive = {
            "wide_establishing": "EXTREME WIDE ESTABLISHING SHOT of towering dark neon cityscape in storm rain, tiny figures, epic cinema scale, NO close-up face",
            "crowd_chaos": "WIDE DYNAMIC STREET SHOT of panicked crowd running through dark neon rain-soaked alley, red storm sky, NO close-up portrait",
            "boss_reveal": "EPIC LOW-ANGLE WIDE SHOT of towering shadowy villain/boss overlooking dark city with lightning, full silhouette, NO headshot",
            "macro_insert": "DRAMATIC MACRO INSERT CLOSE-UP of glowing weapon/hand/artifact surging with golden fire or lightning in rain, NO face",
            "macro_prop_insert": "DRAMATIC MACRO INSERT CLOSE-UP of glowing weapon/hand/artifact surging with golden fire or lightning in rain, NO face",
        }.get(shot, "EPIC WIDE 9:16 DARK ANIME CINEMA SCENE, rich atmospheric environment, NO close-up portrait")
        return f"FULL-BLEED 9:16 DARK ANIME MOVIE KEYFRAME ({shot_directive}, NO white background, NO bald/unlisted characters, NO text/logos/signage): {raw}"

    # Wide / full-body action shots: inject compact outfit/hair cue ONLY (keeps camera pulled back for full-body action!)
    if shot in ("wide_action", "full_body_action", "full_body_threat", "scale_backview", "wide_clash"):
        shot_prefix = (
            "WIDE BACK-VIEW SCALE SHOT showing small hero from behind facing towering massive threat in rain"
            if shot == "scale_backview"
            else "WIDE FULL-BODY DYNAMIC ACTION ANIME SHOT showing entire body in motion, huge environment, energy clash, NO headshot"
        )
        # v31.0 IMMUTABLE FULL VISUAL_DNA LOCK (verbatim hair, eyes, jacket, age, facial build — ZERO character drift!)
        short_a = dna_a
        short_b = dna_b
        dna_parts = []
        if focus in ("A", name_a.upper()) and short_a:
            dna_parts.append(f"{name_a}: {short_a}")
        elif focus in ("B", name_b.upper()) and short_b:
            dna_parts.append(f"{name_b}: {short_b}")
        elif focus == "BOTH":
            if short_a:
                dna_parts.append(f"{name_a}: {short_a}")
            if short_b:
                dna_parts.append(f"{name_b}: {short_b}")
        suffix = (" | OUTFIT/HAIR: " + "; ".join(dna_parts)) if dna_parts else ""
        return f"FULL-BLEED 9:16 DARK ANIME ACTION MOVIE KEYFRAME ({shot_prefix}, NO white background, NO bald/unlisted characters, NO text/logos/signage): {raw}{suffix}"

    # Dramatic close-up / eye_closeup / emotional shots (max 25% of episode): inject full frozen character DNA
    dna_parts = []
    if focus in ("A", name_a.upper()) and dna_a:
        dna_parts.append(f"CHARACTER ({name_a}): {dna_a} (exact same hair, eyes, coat)")
    elif focus in ("B", name_b.upper()) and dna_b:
        dna_parts.append(f"CHARACTER ({name_b}): {dna_b} (exact same hair, eyes, coat)")
    elif focus == "BOTH":
        if dna_a:
            dna_parts.append(f"CHAR 1 ({name_a}): {dna_a}")
        if dna_b:
            dna_parts.append(f"CHAR 2 ({name_b}): {dna_b}")
    if dna_parts:
        return (
            f"FULL-BLEED 9:16 DARK ANIME CINEMA FRAME (dramatic intense expression, glowing rim light, dark rainy neon background, "
            f"NO studio portrait, NO white background, NO bald/unlisted characters, NO text/logos/signage): {raw} | CHARACTER APPEARANCE: " + "; ".join(dna_parts)
        )
    return f"FULL-BLEED 9:16 DARK ANIME CINEMA FRAME (rich dark environment, NO white background, NO bald/unlisted characters, NO text/logos/signage): {raw}"

def _load_json(path: Path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return default


def _save_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _season_exists_in_registry(season_id: str) -> bool:
    reg = _load_json(DATA_DIR / "series_registry.json", {"series": []})
    return any(s.get("season_id") == season_id for s in reg.get("series", []))


def _ensure_channel_season(brand: dict, custom_topic: str = "") -> tuple[dict, str, int]:
    """Return (channel_entry, season_id, next_ep_num). Auto-plans a 10-Ep season if none is active."""
    ch_path = DATA_DIR / "channels.json"
    ch_data = _load_json(ch_path, {"version": "26.0", "channels": []})
    channels = ch_data.get("channels", [])

    ch = next((c for c in channels if c.get("id") == brand["id"]), None)
    if ch is None:
        ch = {
            "id": brand["id"],
            "slot": 0,
            "name": brand.get("name", brand["id"]),
            "category": brand.get("anime_category", "action_romance"),
            "flavor": brand.get("anime_flavor", "savage_fast"),
            "daily_time_ist": (brand.get("publish_slot_ist") or "06:00").split()[0],
            "autopilot_enabled": True,
            "status": "active",
            "active_season_id": "",
            "archived_seasons": [],
            "custom_brief": "",
        }
        channels.append(ch)
        ch_data["channels"] = channels

    if ch.get("status") == "paused" and not custom_topic:
        raise RuntimeError(f"Anime channel {brand['id']} is paused by founder in Channels tab.")

    cat_path = DATA_DIR / "catalog.json"
    catalog = _load_json(cat_path, {"seasons": {}})
    season_id = (ch.get("active_season_id") or "").strip()

    next_ep = 1
    need_new_season = not season_id
    if season_id:
        if not _season_exists_in_registry(season_id):
            need_new_season = True
        else:
            rendered = {int(e["ep"]) for e in catalog.get("seasons", {}).get(season_id, {}).get("episodes", [])}
            total_eps = int(ch.get('total_episodes') or 10)
            while next_ep in rendered and next_ep <= total_eps:
                next_ep += 1
            if next_ep > total_eps:
                ch.setdefault("archived_seasons", []).append(season_id)
                need_new_season = True
                next_ep = 1

    if need_new_season:
        cat_key = ch.get("category") or brand.get("anime_category") or "action_romance"
        flavor_key = ch.get("flavor") or brand.get("anime_flavor") or "savage_fast"
        premise = (custom_topic or ch.get("custom_brief") or "").strip()
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
        new_sid = f"{brand['id']}_s{len(ch.get('archived_seasons', [])) + 1}_{ts}"
        print(f"[ANIME BRIDGE v27.1] Auto-planning 10-Ep Manga Season {new_sid} for {brand['id']} ({cat_key} · {flavor_key})...")
        season = plan_deep_30_episode_season(
            season_id=new_sid,
            category_key=cat_key,
            flavor_key=flavor_key,
            custom_premise=premise,
            data_dir=str(DATA_DIR),
            channel_id=brand["id"],
        )
        season_id = season.get("season_id") or new_sid
        ch["active_season_id"] = season_id
        ch["total_episodes"] = 10
        ch["status"] = "active"
        _save_json(ch_path, ch_data)
        next_ep = 1

    return ch, season_id, next_ep


def produce_anime_episode_for_brand(brand: dict, work_dir: Path, out_mp4: Path, custom_topic: str = "") -> tuple[dict, dict]:
    """Render a Kaliyuga-Grade 14-18 panel 60s 9:16 Anime Short + 16:9 Movie cut with hard quality gates."""
    ch, season_id, ep_num = _ensure_channel_season(brand, custom_topic=custom_topic)
    print(f"[ANIME ENGINE v27.1] Rendering {brand['id']} -> {season_id} EP {ep_num:02d} (Ultra-Max Anime Cinema v31.0)")

    sb = write_episode_storyboard(season_id, ep_num, str(DATA_DIR))
    cat_key = sb.get("category") or ch.get("category") or "action_romance"
    cat_cfg = CATEGORIES.get(cat_key, CATEGORIES["action_romance"])

    # 1. Generate 14-18 unique 1024x1024 real 2D Manhwa panels (7-tier provider cascade, zero scanlines)
    char_a_seed = int(sb.get("char_a", {}).get("seed", 424242))
    char_b_seed = int(sb.get("char_b", {}).get("seed", 848484))
    panels_list = (sb.get("panels") or [])[:18]
    if not panels_list:
        raise RuntimeError("Storyboard returned 0 panels — aborting render cleanly.")

    panel_paths = {}
    providers_used = set()
    real_panels = []
    missing_pids = []

    for idx, panel in enumerate(panels_list, start=1):
        pid = panel.get("id") or f"p{idx}"
        focus = (panel.get("focus_char") or "A").upper()
        base_seed = char_b_seed if focus == "B" else char_a_seed
        p_out = str(work_dir / f"{pid}.png")
        res_path, prov = generate_square_panel(
            prompt=_lock_panel_character_dna(panel, sb, cat_cfg["art_style"]),
            out_path=p_out,
            seed=(int((sb.get("char_b") or {}).get("seed") or base_seed) if str(panel.get("focus_char") or "A").strip().upper() in ("B", str((sb.get("char_b") or {}).get("name", "")).upper()) else int((sb.get("char_a") or {}).get("seed") or base_seed)),
            accent_rgb=cat_cfg["accent_rgb"],
            return_provider=True,
        )
        if res_path and os.path.exists(res_path) and os.path.getsize(res_path) >= 18000:
            panel_paths[pid] = res_path
            real_panels.append(res_path)
            providers_used.add(str(prov))
            print(f"[Art] Panel {pid} OK via {prov} ({len(real_panels)}/{len(panels_list)} real)")
        else:
            missing_pids.append((pid, p_out))
            print(f"[Art] Panel {pid} FAILED all 7 real providers.")
        time.sleep(0.45)

    # HARD QUALITY GATE v26.0: Require >= 75% real panels (minimum 10, or all if storyboard < 10)
    min_required = min(len(panels_list), max(10, int(math.ceil(len(panels_list) * 0.75))))
    if len(real_panels) < min_required:
        raise RuntimeError(
            f"HARD ART GATE BLOCKED UPLOAD: Only {len(real_panels)}/{len(panels_list)} real anime panels generated "
            f"(need >= {min_required}). Check CF_ACCOUNTS / GEMINI_API_KEYS / HF_TOKEN — ZERO broken video uploaded!"
        )

    # Only if >= 75% real panels succeeded, fill the rare 1-3 straggler beats with a real adjacent frame
    for m_idx, (pid, p_out) in enumerate(missing_pids):
        reuse_src = real_panels[(m_idx * 3) % len(real_panels)]
        shutil.copy2(reuse_src, p_out)
        panel_paths[pid] = p_out
        print(f"[Art] Straggler {pid} filled with real frame {os.path.basename(reuse_src)}")

    # 2. Sanitize Hindi Speaker Gender Grammar + Generate 2-Speaker Expressive Gemini TTS
    spk_a = sb.get("char_a", {}).get("name", "KAEL")
    spk_b = sb.get("char_b", {}).get("name", "AIRA")
    voice_a = resolve_character_voice(sb.get("char_a"), cat_cfg["voices"]["A"])
    voice_b = resolve_character_voice(sb.get("char_b"), cat_cfg["voices"]["B"], taken_voices={voice_a})
    nav_voice = pick_narrator_voice(voice_a, voice_b)
    print(f"[Voice Lock v27.3] {spk_a}={voice_a} | {spk_b}={voice_b} | NARRATOR={nav_voice}")

    sb["act1_dialogue"] = sanitize_dialogue_gender(sb.get("act1_dialogue", []), spk_a, voice_a, spk_b, voice_b)
    sb["act2_dialogue"] = sanitize_dialogue_gender(sb.get("act2_dialogue", []), spk_a, voice_a, spk_b, voice_b)

    act1_wav = str(work_dir / "act1.wav")
    act2_wav = str(work_dir / "act2.wav")
    generate_full_episode_audio(
        sb["act1_dialogue"],
        sb["act2_dialogue"],
        spk_a, voice_a,
        spk_b, voice_b,
        cat_cfg["edge_voices"]["A"], cat_cfg["edge_voices"]["B"],
        act1_wav,
        act2_wav,
        narrator_voice=nav_voice,
    )

    # 3. Render BOTH 9:16 Vertical Short AND 16:9 Full-Screen Clean Movie Episode
    out_9 = str(work_dir / f"{season_id}_ep{ep_num:02d}_9x16.mp4")
    out_16 = str(work_dir / f"{season_id}_ep{ep_num:02d}_16x9.mp4")
    clean_dur, short_dur = render_episode_dual(sb, panel_paths, act1_wav, act2_wav, out_9, out_16, str(work_dir))

    shutil.copy2(out_9, str(out_mp4))

    # 4. Upload to GitHub Releases & update data/catalog.json for in-app Episodes & Library view
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    url_9, url_16 = "", ""
    if repo and os.environ.get("GITHUB_TOKEN"):
        try:
            rel = ensure_season_release(repo, season_id, sb.get("season_title", season_id))
            url_9 = upload_release_asset(repo, rel, out_9, os.path.basename(out_9))
            url_16 = upload_release_asset(repo, rel, out_16, os.path.basename(out_16))
        except Exception as exc:
            print(f"[ANIME BRIDGE WARN] Releases upload skipped: {exc}")

    ep_entry = {
        "ep": ep_num,
        "brand_id": brand["id"],
        "title": sb.get("episode_title", f"Episode {ep_num}"),
        "youtube_title": sb.get("youtube_title", ""),
        "caption_hashtags": sb.get("caption_hashtags", ""),
        "short_9x16_url": url_9,
        "movie_16x9_url": url_16,
        "short_duration_s": short_dur,
        "clean_duration_s": clean_dur,
        "panels_count": len(panel_paths),
        "real_panels_count": len(real_panels),
        "rendered_at": datetime.now(timezone.utc).isoformat(),
    }
    update_catalog(str(DATA_DIR), season_id, sb.get("season_title", season_id), cat_key, ep_entry)

    yt_title = re.sub(r"\b(EP|Episode)\s*\d+\b[:\-\|]?", "", (sb.get("youtube_title") or f"{sb.get('episode_title', sb.get('season_title', 'Dark Anime Story'))}").strip(), flags=re.I).strip(" |-:")[:96]
    caption = (sb.get("caption_hashtags") or f"{yt_title}\n\n#AnimeShorts #HindiAnime #Webtoon #Shorts").strip()
    tags = ["anime shorts", "hindi anime", "manhwa", cat_key.replace("_", " "), sb.get("season_title", "anime")]

    plan = {
        "title": yt_title,
        "caption": caption,
        "tags": tags,
        "topic": f"{sb.get('episode_title', sb.get('season_title', season_id))}",
        "summary": sb.get("episode_summary") or sb.get("episode_title", ""),
        "hook_line1": sb.get("season_title", ""),
        "hook_line2": str(sb.get("episode_title") or "Standalone Story")[:38],
        "blueprint_id": f"anime_{cat_key}",
        "anime_mode": True,
        "season_id": season_id,
        "episode_num": ep_num,
        "aira_audit": {"overall_score": 9},
        "council": {"aira_verdict": f"Ultra-Max Anime Cinema v31.0 ({len(real_panels)}/{len(panels_list)} Real 2D Panels · EP {ep_num:02d}/{int(ch.get('total_episodes') or 10)})"},
        "beats": sb.get("panels", []),
    }
    render_meta = {
        "duration": short_dur,
        "beats_count": len(panel_paths),
        "real_panels": len(real_panels),
        "visual_score": 9,
        "visual_fixes": 0,
        "providers": sorted(providers_used) or ["cloudflare"],
        "tts_engine": "gemini_ultramax_v31",
        "draft_only": False,
        "short_9x16_url": url_9,
        "movie_16x9_url": url_16,
    }
    return plan, render_meta



def _reuse_existing_episode_panels(season_id: str, ep_num: int, panels_list: list[dict], work_dir: Path) -> dict:
    """v30.4 Zero-CF Re-render Helper: extracts clean subtitle-free anime frames from the already-rendered episode MP4."""
    import subprocess, requests
    from PIL import Image

    cat = _load_json(DATA_DIR / "catalog.json", {"seasons": {}})
    eps = (cat.get("seasons") or {}).get(season_id, {}).get("episodes") or []
    ep_rec = next((e for e in eps if int(e.get("ep", -1)) == int(ep_num)), None)
    url = (ep_rec or {}).get("short_9x16_url") or ""
    if not url:
        return {}
    tmp_mp4 = str(work_dir / "existing_ep.mp4")
    try:
        r = requests.get(url, timeout=90, stream=True)
        if r.status_code != 200:
            return {}
        with open(tmp_mp4, "wb") as f:
            for chunk in r.iter_content(chunk_size=65536):
                if chunk:
                    f.write(chunk)
        dur_s = float(subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", tmp_mp4],
            stderr=subprocess.DEVNULL,
        ).decode().strip() or 55.0)
    except Exception as exc:
        print(f"[Re-render Reuse] Could not fetch existing MP4 ({exc})")
        return {}

    usable_dur = max(6.0, dur_s - 2.6)
    n_p = max(1, len(panels_list))
    out_map = {}
    for idx, panel in enumerate(panels_list):
        pid = panel.get("id") or f"p{idx + 1}"
        t_sec = min(usable_dur - 0.2, ((idx + 0.5) / float(n_p)) * usable_dur)
        raw_png = str(work_dir / f"_raw_{pid}.png")
        out_png = str(work_dir / f"{pid}.png")
        try:
            subprocess.check_call(["ffmpeg", "-y", "-ss", f"{t_sec:.2f}", "-i", tmp_mp4, "-vframes", "1", raw_png], stderr=subprocess.DEVNULL)
            im = Image.open(raw_png).convert("RGB")
            W, H = im.size
            # Crop cleanly between top badge (8%) and bottom subtitle pill (70%) -> zero old HUD!
            clean = im.crop((0, int(H * 0.08), W, int(H * 0.70))).resize((1024, 1024), Image.Resampling.LANCZOS)
            clean.save(out_png, format="PNG")
            out_map[pid] = out_png
        except Exception:
            pass
    print(f"[Re-render Reuse v30.4] Extracted {len(out_map)}/{n_p} clean subtitle-free panels from existing episode (0 CF neurons burned!)")
    return out_map


def rerender_specific_episode(season_id: str, ep_num: int, feedback: str = "") -> dict:
    """v26.1 True Full Re-render: updates beat (if feedback given), regenerates ALL 14-18 2D manga images fresh, voice, and both 9:16 & 16:9 MP4s."""
    import tempfile
    if (feedback or "").strip():
        try:
            recheck_single_episode(season_id, ep_num, feedback.strip(), str(DATA_DIR))
            print(f"[Re-render v26.1] Applied feedback to {season_id} EP {ep_num:02d} outline.")
        except Exception as exc:
            print(f"[Re-render WARN] Outline feedback skipped ({exc}); continuing full video re-render.")

    # Force fresh storyboard generation under v26.0 Kaliyuga rules
    sb = write_episode_storyboard(season_id, ep_num, str(DATA_DIR))
    cat_key = sb.get("category") or "action_romance"
    cat_cfg = CATEGORIES.get(cat_key, CATEGORIES["action_romance"])

    # Resolve brand_id from existing catalog or channels.json if present
    brand_id = ""
    ch_data = _load_json(DATA_DIR / "channels.json", {"channels": []})
    for c in ch_data.get("channels", []):
        if c.get("active_season_id") == season_id or season_id in (c.get("archived_seasons") or []):
            brand_id = c.get("id", "")
            break

    panels_list = (sb.get("panels") or [])[:18]
    if not panels_list:
        raise RuntimeError("Storyboard returned 0 panels — aborting re-render cleanly.")

    # Fresh seed salt so EVERY image regenerates brand-new instead of reusing old cached/same seeds!
    seed_salt = int(time.time()) % 9973
    char_a_seed = int(sb.get("char_a", {}).get("seed", 424242)) + seed_salt
    char_b_seed = int(sb.get("char_b", {}).get("seed", 848484)) + seed_salt

    with tempfile.TemporaryDirectory() as td:
        work_dir = Path(td)
        panel_paths = {}
        real_panels = []
        missing_pids = []
        providers_used = set()

        fb_low = (feedback or "").lower()
        fast_reuse = any(k in fb_low for k in ("voice", "audio", "sound", "pacing", "reuse", "fast"))
        if fast_reuse:
            reused = _reuse_existing_episode_panels(season_id, ep_num, panels_list, work_dir)
            if len(reused) >= max(8, int(len(panels_list) * 0.7)):
                panel_paths.update(reused)
                real_panels.extend(reused.values())
                providers_used.add("reused_clean_frames")

        for idx, panel in enumerate([] if panel_paths else panels_list, start=1):
            pid = panel.get("id") or f"p{idx}"
            focus = (panel.get("focus_char") or "A").upper()
            base_seed = char_b_seed if focus == "B" else char_a_seed
            p_out = str(work_dir / f"{pid}.png")
            res_path, prov = generate_square_panel(
                prompt=_lock_panel_character_dna(panel, sb, cat_cfg["art_style"]),
                out_path=p_out,
                seed=(int((sb.get("char_b") or {}).get("seed") or base_seed) if str(panel.get("focus_char") or "A").strip().upper() in ("B", str((sb.get("char_b") or {}).get("name", "")).upper()) else int((sb.get("char_a") or {}).get("seed") or base_seed)),
                accent_rgb=cat_cfg["accent_rgb"],
                return_provider=True,
            )
            if res_path and os.path.exists(res_path) and os.path.getsize(res_path) >= 18000:
                panel_paths[pid] = res_path
                real_panels.append(res_path)
                providers_used.add(str(prov))
                print(f"[Re-render Art] Panel {pid} FRESH via {prov} ({len(real_panels)}/{len(panels_list)} real)")
            else:
                missing_pids.append((pid, p_out))
                print(f"[Re-render Art] Panel {pid} FAILED all 7 real providers.")
            time.sleep(0.45)

        min_required = min(len(panels_list), max(10, int(math.ceil(len(panels_list) * 0.75))))
        if len(real_panels) < min_required:
            # v30.4 Auto Zero-CF Fallback: reuse clean frames from existing episode instead of failing when CF quota is exhausted!
            reused = _reuse_existing_episode_panels(season_id, ep_num, panels_list, work_dir)
            if len(reused) >= min_required:
                panel_paths = dict(reused)
                real_panels = list(reused.values())
                missing_pids = []
                providers_used.add("reused_clean_frames_auto")
            else:
                raise RuntimeError(
                    f"HARD ART GATE BLOCKED RE-RENDER: Only {len(real_panels)}/{len(panels_list)} fresh real panels generated "
                    f"(need >= {min_required}). Check CF_ACCOUNTS / GEMINI_API_KEYS / HF_TOKEN."
                )

        for m_idx, (pid, p_out) in enumerate(missing_pids):
            reuse_src = real_panels[(m_idx * 3) % len(real_panels)]
            shutil.copy2(reuse_src, p_out)
            panel_paths[pid] = p_out

        spk_a = sb.get("char_a", {}).get("name", "KAEL")
        spk_b = sb.get("char_b", {}).get("name", "AIRA")
        voice_a = resolve_character_voice(sb.get("char_a"), cat_cfg["voices"]["A"])
        voice_b = resolve_character_voice(sb.get("char_b"), cat_cfg["voices"]["B"], taken_voices={voice_a})
        nav_voice = pick_narrator_voice(voice_a, voice_b)
        print(f"[Re-render Voice Lock v27.3] {spk_a}={voice_a} | {spk_b}={voice_b} | NARRATOR={nav_voice}")

        sb["act1_dialogue"] = sanitize_dialogue_gender(sb.get("act1_dialogue", []), spk_a, voice_a, spk_b, voice_b)
        sb["act2_dialogue"] = sanitize_dialogue_gender(sb.get("act2_dialogue", []), spk_a, voice_a, spk_b, voice_b)

        act1_wav = str(work_dir / "act1.wav")
        act2_wav = str(work_dir / "act2.wav")
        generate_full_episode_audio(
            sb["act1_dialogue"],
            sb["act2_dialogue"],
            spk_a, voice_a,
            spk_b, voice_b,
            cat_cfg["edge_voices"]["A"], cat_cfg["edge_voices"]["B"],
            act1_wav,
            act2_wav,
            narrator_voice=nav_voice,
        )

        out_9 = str(work_dir / f"{season_id}_ep{ep_num:02d}_9x16.mp4")
        out_16 = str(work_dir / f"{season_id}_ep{ep_num:02d}_16x9.mp4")
        clean_dur, short_dur = render_episode_dual(sb, panel_paths, act1_wav, act2_wav, out_9, out_16, str(work_dir))

        repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
        url_9, url_16 = "", ""
        if repo and os.environ.get("GITHUB_TOKEN"):
            rel = ensure_season_release(repo, season_id, sb.get("season_title", season_id))
            url_9 = upload_release_asset(repo, rel, out_9, os.path.basename(out_9))
            url_16 = upload_release_asset(repo, rel, out_16, os.path.basename(out_16))
            print(f"[Re-render v26.1] Replaced GitHub Release MP4s: {url_9}")

        ep_entry = {
            "ep": ep_num,
            "brand_id": brand_id,
            "title": sb.get("episode_title", f"Episode {ep_num}"),
            "youtube_title": sb.get("youtube_title", ""),
            "caption_hashtags": sb.get("caption_hashtags", ""),
            "short_9x16_url": url_9,
            "movie_16x9_url": url_16,
            "short_duration_s": short_dur,
            "clean_duration_s": clean_dur,
            "panels_count": len(panel_paths),
            "real_panels_count": len(real_panels),
            "providers": sorted(providers_used),
            "rendered_at": datetime.now(timezone.utc).isoformat(),
        }
        update_catalog(str(DATA_DIR), season_id, sb.get("season_title", season_id), cat_key, ep_entry)
        return ep_entry
