#!/usr/bin/env python3
"""
AIRA Studio OS v20.0 — 100% Pure AI 2D Storybook Illustration Vault (`ai_storybook_db/`)
========================================================================================
Exact @sochozaratv / @unkahi_truth_ / @avi_thinks_09 / @wisereveryday_ / @dilsekahanicreations Look:
  - ZERO real stock photos, ZERO Flickr/Picsum, ZERO seagulls/Reddit logos!
  - Uses FREE Cloudflare FLUX -> HuggingFace Router FLUX/SDXL -> Pollinations FLUX to generate
    warm hand-drawn 2D Indian storybook illustrations (clean black ink outlines, soft watercolor,
    expressive characters, square 1:1 composition).
  - Stores all generated AI illustrations inside HF Vault `ai_storybook_db/` via single-commit
    `upload_folder_path()` so every reel has instant fallback + permanent growing AI art library!
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent.parent
SQ = 1080

STORYBOOK_STYLE_CORE = (
    "Classic Indian Panchatantra hand-drawn 2D storybook illustration, Amar Chitra Katha meets modern Indian folklore art, "
    "thick clean black ink outlines, warm ochre terracotta and golden watercolor shading, rustic Indian village and household textures, "
    "expressive brown-skinned Indian characters, square 1:1 composition. Strictly NO anime, NO manga, NO pale Japanese characters, "
    "NO 3D CGI, NO text, NO letters, NO speech bubbles, NO watermarks."
)

# 48 Curated @sochozaratv / @unkahi_truth_ / @avi_thinks_09 style AI 2D Storybook scenes
AI_STORYBOOK_PROMPTS: List[Tuple[str, str]] = [
    ("middle_class_father_shoes", "Close-up of an Indian middle-class father sitting on wooden stool gently polishing his old stitched leather shoes in warm morning light"),
    ("middle_class_father_night", "Tired Indian father wearing simple shirt and glasses calculating household bills under a warm yellow table lamp at midnight while family sleeps"),
    ("mother_kitchen_chai", "Warm Indian mother in cotton saree making morning chai in a cozy middle-class kitchen with sunlight coming through window"),
    ("indian_family_dinner", "Middle-class Indian family sitting together on floor mat sharing simple home dinner under warm room light"),
    ("papa_laptop_sacrifice", "Indian father happily handing a new laptop box to his teenage son while hiding his own worn-out wallet behind his back"),
    ("son_leaving_home", "Young Indian boy holding backpack standing at doorway saying goodbye to emotional parents on veranda at dawn"),
    ("relatives_gossip_sofa", "Indian relatives sitting on living room sofa whispering and judging while a quiet young student listens from hallway"),
    ("indian_neighbourhood_comparison", "Two Indian middle-class neighbours standing on adjacent balconies comparing their houses at golden sunset"),
    ("fake_friend_two_face", "Two young Indian friends smiling and drinking chai at a street tapri while one secretly smirks behind the other's back"),
    ("friend_betrayal_phone", "Young Indian man looking shocked at his glowing smartphone screen in a dark room seeing a friend's betrayal message"),
    ("group_gossip_shadow", "Three friends whispering together in a college corridor while one loyal boy walks away alone in golden shadow"),
    ("quiet_confident_room", "Calm confident young man sitting composed in a quiet chair while loud people argue in the blurred background"),
    ("chess_mind_game", "Sharp observant young man calmly moving a single chess piece under warm dramatic desk lamp lighting"),
    ("mirror_self_realization", "Young Indian man looking deeply into a bathroom mirror late at night with calm determined eyes"),
    ("walking_away_boundary", "Confident person walking away calmly down a quiet tree-lined Indian street at twilight leaving toxic crowd behind"),
    ("mask_falling_psychology", "Symbolic 2D illustration of a smiling friend holding a theatrical mask slightly lowered revealing cold jealous eyes"),
    ("salary_vanish_emi", "Stressed young Indian office worker staring at smartphone banking screen surrounded by floating paper bills at evening desk"),
    ("showoff_luxury_trap", "Young man posing proudly with expensive new phone and watch outside a cafe while his empty wallet lies on the table"),
    ("middle_class_wallet_empty", "Close-up of an open worn brown leather wallet with a few crumpled rupee notes on a wooden table under warm lamp"),
    ("credit_card_shopping_mall", "Young Indian shopper swiping a glowing credit card happily at a bright mall counter while dark shadows loom behind"),
    ("office_late_night_burnout", "Exhausted young Indian employee rubbing eyes in front of glowing office computer at 11 PM in empty office"),
    ("rich_vs_poor_mindset", "Split 2D storybook scene showing one person buying flashy gadgets while another calmly reads finance books at desk"),
    ("hostel_late_night_study", "Focused Indian student in hostel room studying thick textbooks under a warm yellow study lamp at 2 AM with clock on wall"),
    ("phone_dopamine_trap", "Young Indian student lying on bed in dark room illuminated only by glowing smartphone screen while textbooks sit untouched on desk"),
    ("comfort_zone_bed", "Young person comfortably wrapped in blanket on bed scrolling phone while golden sunrise shines outside the window"),
    ("childhood_90s_tv", "Nostalgic 2000s Indian living room with a happy young boy sitting cross-legged on floor watching an old boxy CRT TV"),
    ("childhood_bicycle_sunset", "Two Indian school friends riding bicycles down a dusty village lane lined with trees at warm orange sunset"),
    ("nazar_secret_work", "Determined Indian student quietly writing goals in a diary by a sunlit window with bookshelves behind"),
    ("early_morning_runner", "Determined young Indian boy jogging alone on a misty empty road at golden sunrise"),
    ("rooster_ego_parable", "Proud colorful rooster crowing on a wooden village fence at dawn believing the sun rises because of him"),
    ("parrot_golden_cage", "Green parrot sitting sadly inside an ornate golden cage by an open window watching free birds fly in sunset sky"),
    ("old_sage_village_tree", "Wise elderly Indian man sitting peacefully under a giant banyan tree talking to a thoughtful young villager"),
    ("monkey_two_rotis", "Expressive storybook monkey sitting on stone wall holding bread looking thoughtfully at reflection in village pond"),
    ("sandalwood_tree_snake", "Peaceful lush sandalwood tree in golden Indian forest with calm evening sunbeams filtering through leaves"),
    ("lonely_rooftop_thinking", "Thoughtful young Indian man sitting alone on a flat terrace parapet looking out over warm glowing city lights at twilight"),
    ("rain_window_chai", "Cozy hand holding a steaming kulhad chai cup beside a wooden window looking out at monsoon rain"),
    ("train_window_journey", "Young Indian traveler resting chin on hand looking out of an Indian train window at passing green fields at sunset"),
    ("empty_road_solitude", "Lone figure walking peacefully down a quiet misty Indian avenue lined with warm glowing streetlights"),
    ("stoic_quiet_library", "Calm thoughtful person reading an old leather book inside a warm sunlit vintage library with tall wooden shelves"),
    ("stoic_mountain_calm", "Solitary traveler standing calmly on a misty mountain ridge watching golden clouds below at sunrise"),
    ("stoic_storm_lighthouse", "Warm glowing lamp inside a quiet wooden study room while heavy dark rainstorm pours outside the window"),
    ("stoic_calm_cafe", "Composed person sitting alone at a corner wooden cafe table journaling peacefully with coffee while rain falls outside"),
    ("anger_control_breath", "Calm person closing eyes and taking a deep peaceful breath in warm amber light while chaotic red shadows fade"),
    ("overthinking_tangled_room", "Young person sitting quietly by window as glowing fireflies drift outside symbolizing calm mental clarity"),
    ("elderly_man_porch", "Dignified elderly Indian grandfather with walking stick standing on sunlit porch of a traditional Indian home"),
    ("village_market_wisdom", "Bustling warm 2D illustrated Indian village vegetable market in golden morning light with honest shopkeeper"),
    ("student_exam_pressure", "Young Indian student resting head thoughtfully on stack of books with warm desk lamp illuminating determined face"),
    ("friends_chai_sunset", "Two true Indian friends sitting on a stone ghat by a calm river watching golden evening boats together"),
]

BRAND_AI_TAGS: Dict[str, List[str]] = {
    "brand_1_suspense": ["rooster_ego_parable", "parrot_golden_cage", "old_sage_village_tree", "lonely_rooftop_thinking", "elderly_man_porch", "village_market_wisdom", "friends_chai_sunset", "empty_road_solitude"],
    "brand_2_whatif": ["fake_friend_two_face", "friend_betrayal_phone", "group_gossip_shadow", "quiet_confident_room", "chess_mind_game", "mirror_self_realization", "walking_away_boundary", "mask_falling_psychology"],
    "brand_3_thriller": ["middle_class_father_shoes", "middle_class_father_night", "mother_kitchen_chai", "indian_family_dinner", "papa_laptop_sacrifice", "son_leaving_home", "relatives_gossip_sofa", "indian_neighbourhood_comparison"],
    "brand_4_paisa": ["salary_vanish_emi", "showoff_luxury_trap", "middle_class_wallet_empty", "credit_card_shopping_mall", "office_late_night_burnout", "rich_vs_poor_mindset", "lonely_rooftop_thinking", "chess_mind_game"],
    "brand_5_cinedecode": ["hostel_late_night_study", "phone_dopamine_trap", "comfort_zone_bed", "childhood_90s_tv", "childhood_bicycle_sunset", "nazar_secret_work", "early_morning_runner", "student_exam_pressure"],
    "brand_6_world_en": ["stoic_quiet_library", "stoic_mountain_calm", "stoic_storm_lighthouse", "stoic_calm_cafe", "anger_control_breath", "overthinking_tangled_room", "chess_mind_game", "quiet_confident_room"],
}

STRONG_BGM_MAP: Dict[str, str] = {
    "emotional_parable": "bgm_emotional_strong.mp3",
    "nostalgia_family": "bgm_emotional_strong.mp3",
    "dark_psychology": "bgm_dark_energetic.mp3",
    "stoic_piano": "bgm_dark_energetic.mp3",
    "finance": "bgm_dark_energetic.mp3",
}


def _get_vault():
    try:
        from studio_vault import StudioVault
        v = StudioVault()
        if getattr(v, "enabled", False):
            return v
    except Exception:
        pass
    return None


def load_ai_vault_index(vault: Any, work_dir: Path) -> Dict[str, Any]:
    idx_local = work_dir / "ai_storybook_index.json"
    if vault is not None:
        try:
            dl = vault.download_asset("ai_storybook_db/index.json", idx_local)
            if dl and Path(dl).exists():
                return json.loads(Path(dl).read_text(encoding="utf-8"))
        except Exception:
            pass
    repo_idx = ROOT / "data" / "ai_storybook_index.json"
    if repo_idx.exists():
        try:
            return json.loads(repo_idx.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"version": "20.0", "tags": {}}


def save_ai_vault_index_local(index_data: Dict[str, Any], staging_root: Path):
    idx_p = staging_root / "ai_storybook_db" / "index.json"
    idx_p.parent.mkdir(parents=True, exist_ok=True)
    txt = json.dumps(index_data, indent=2, ensure_ascii=False)
    idx_p.write_text(txt, encoding="utf-8")
    try:
        (ROOT / "data" / "ai_storybook_index.json").write_text(txt, encoding="utf-8")
    except Exception:
        pass


def _generate_one_storybook_art(scene_prompt: str, out_path: Path, seed: int, config: Dict[str, Any], locked_provider: str = "") -> Tuple[Optional[Image.Image], str]:
    """Generates a single 1:1 Classic Indian Panchatantra Bold-Ink 2D Storybook illustration with scene action FIRST."""
    from video_producer import generate_image_with_fallback
    fallback_order = list((config.get("global") or {}).get("image_fallback_order") or ["gemini_image", "cloudflare", "huggingface", "pollinations"])
    clean_scene = re.sub(r"\s+", " ", str(scene_prompt or "")).strip()
    # CRITICAL: Exact literal scene FIRST, then Indian Panchatantra Bold-Ink style (ZERO anime / ZERO Ghibli!)
    prompt = f"{clean_scene}. {STORYBOOK_STYLE_CORE}"
    try:
        prov = generate_image_with_fallback(
            prompt=prompt,
            out_path=out_path,
            fallback_order=fallback_order,
            seed=seed,
            locked_provider=locked_provider,
            art_style="Classic Indian Panchatantra 2D hand-drawn storybook illustration, thick black ink outlines, warm ochre watercolor",
            aspect="1:1",
        )
        if out_path.exists() and out_path.stat().st_size > 15_000:
            im = ImageOps.fit(Image.open(out_path).convert("RGB"), (SQ, SQ), method=Image.Resampling.LANCZOS)
            im.save(out_path, "JPEG", quality=86, optimize=True)
            return im, str(prov or "ai_storybook")
    except Exception as exc:
        print(f"[AI STORYBOOK GEN WARN] {exc}")
    return None, ""


def _pick_from_ai_vault(
    scene_prompt: str,
    brand_id: str,
    vault: Any,
    work_dir: Path,
    vault_index: Dict[str, Any],
    used_keys: Set[str],
    scene_idx: int,
) -> Optional[Image.Image]:
    if vault is None:
        return None
    tags_dict = vault_index.get("tags") or {}
    if not tags_dict:
        return None
    q_toks = set(re.findall(r"[a-z]{3,}", str(scene_prompt or "").lower()))
    scored = []
    for tag, files in tags_dict.items():
        if not files:
            continue
        t_toks = set(re.findall(r"[a-z]{3,}", tag.replace("_", " ").lower()))
        ov = len(q_toks & t_toks)
        if ov > 0:
            scored.append((ov, tag))
    scored.sort(key=lambda x: x[0], reverse=True)
    ordered = [t for _, t in scored[:6]]
    for bt in BRAND_AI_TAGS.get(brand_id, []):
        if bt in tags_dict and tags_dict[bt] and bt not in ordered:
            ordered.append(bt)
    for tag, files in tags_dict.items():
        if files and tag not in ordered:
            ordered.append(tag)

    for ct in ordered[:12]:
        pool = list(tags_dict.get(ct) or [])
        random.Random(scene_idx * 41 + len(used_keys)).shuffle(pool)
        for remote_p in pool:
            if remote_p in used_keys:
                continue
            loc = work_dir / f"aiv_{hashlib.md5(remote_p.encode()).hexdigest()[:10]}.jpg"
            try:
                dl = vault.download_asset(remote_p, loc)
                if dl and Path(dl).exists() and Path(dl).stat().st_size > 12_000:
                    used_keys.add(remote_p)
                    return ImageOps.fit(Image.open(dl).convert("RGB"), (SQ, SQ), method=Image.Resampling.LANCZOS)
            except Exception:
                continue
    return None


def resolve_ai_storybook_scene(
    scene_idx: int,
    scene_prompt: str,
    brand_id: str,
    topic_slug: str,
    config: Dict[str, Any],
    vault: Any,
    work_dir: Path,
    vault_index: Dict[str, Any],
    used_keys: Set[str],
    providers_used: List[str],
    staging_root: Path,
    locked_provider: str = "",
) -> Optional[Image.Image]:
    """
    100% Pure AI 2D Storybook Scene Resolver:
      1. Generates a fresh beat-specific 2D Indian Storybook AI illustration (spaced 1.6s to avoid burst 429s)
         and stages it into `ai_storybook_db/` for single-commit HF Vault growth!
      2. If live AI quota is busy, pulls a matching PURE AI 2D Storybook illustration from HF Vault `ai_storybook_db/`
         (NEVER real stock photos, NEVER seagulls/Reddit logos, NEVER empty brown boxes!).
    """
    if scene_idx > 0:
        time.sleep(1.6)

    tag_slug = re.sub(r"[^a-z0-9]+", "_", f"{brand_id}_{topic_slug}".lower()).strip("_")[:36]
    fname = f"ai_{topic_slug}_{scene_idx:02d}.jpg"
    local_p = work_dir / fname

    im, prov = _generate_one_storybook_art(
        scene_prompt=scene_prompt,
        out_path=local_p,
        seed=2000 + int(hashlib.md5(f"{topic_slug}_{scene_idx}".encode()).hexdigest()[:6], 16) % 90000,
        config=config,
        locked_provider=locked_provider,
    )
    if im is not None:
        providers_used.append(prov or "ai_storybook_live")
        remote_p = f"ai_storybook_db/{tag_slug}/{fname}"
        st_p = staging_root / remote_p
        st_p.parent.mkdir(parents=True, exist_ok=True)
        im.save(st_p, "JPEG", quality=86, optimize=True)
        arr = vault_index.setdefault("tags", {}).setdefault(tag_slug, [])
        if remote_p not in arr:
            arr.append(remote_p)
        return im

    # Fallback: PURE AI 2D Storybook illustration from HF Vault `ai_storybook_db/`
    v_im = _pick_from_ai_vault(scene_prompt, brand_id, vault, work_dir, vault_index, used_keys, scene_idx)
    if v_im is not None:
        providers_used.append("ai_storybook_vault_db")
        return v_im

    return None


def resolve_strong_bgm_mp3(mood: str) -> Optional[Path]:
    """Always returns one of our long (79-88s), fast-paced, strong studio-master BGM tracks!"""
    m_key = str(mood or "emotional_parable").strip().lower()
    bgm_dir = ROOT / "assets" / "bgm"
    target = STRONG_BGM_MAP.get(m_key)
    if not target:
        if any(k in m_key for k in ("dark", "psych", "fin", "paisa", "stoic", "quiet", "youth")):
            target = "bgm_dark_energetic.mp3"
        else:
            target = "bgm_emotional_strong.mp3"
    fp = bgm_dir / target
    if fp.exists() and fp.stat().st_size > 50_000:
        return fp
    for any_mp3 in sorted(bgm_dir.glob("*.mp3")):
        if any_mp3.stat().st_size > 50_000:
            return any_mp3
    return None


def harvest_ai_storybook_vault(count: int = 48):
    """
    Daily + 1-Tap AI 2D Storybook Vault Builder:
    Generates `count` (default 48) warm 2D Indian Storybook AI illustrations using FREE
    Cloudflare FLUX / HF Router / Pollinations and batch-uploads ALL in 1 single commit to `ai_storybook_db/`!
    """
    vault = _get_vault()
    config = json.loads((ROOT / "studio-config.json").read_text(encoding="utf-8"))
    work_dir = Path("/tmp/aira_ai_storybook_harvest")
    staging_root = work_dir / "staging"
    if staging_root.exists():
        shutil.rmtree(staging_root)
    staging_root.mkdir(parents=True, exist_ok=True)

    index_data = load_ai_vault_index(vault, work_dir)
    tags_dict = index_data.setdefault("tags", {})

    added = 0
    for idx, (tag, desc) in enumerate(AI_STORYBOOK_PROMPTS[:count], start=1):
        existing = tags_dict.setdefault(tag, [])
        variant_num = len(existing) + 1
        fname = f"{tag}_v{variant_num:02d}.jpg"
        remote_p = f"ai_storybook_db/{tag}/{fname}"
        st_p = staging_root / remote_p
        st_p.parent.mkdir(parents=True, exist_ok=True)

        seed = 20000 + idx * 97 + variant_num * 503
        im, prov = _generate_one_storybook_art(desc, st_p, seed=seed, config=config)
        if im is not None:
            existing.append(remote_p)
            added += 1
            print(f"[{idx}/{min(count, len(AI_STORYBOOK_PROMPTS))}] {tag} -> OK ({prov}) [total={len(existing)}]")
        else:
            st_p.unlink(missing_ok=True)
            print(f"[{idx}/{min(count, len(AI_STORYBOOK_PROMPTS))}] {tag} -> skipped (provider busy)")
        time.sleep(2.2)

    if added > 0:
        save_ai_vault_index_local(index_data, staging_root)
        if vault is not None:
            ok = vault.upload_folder_path(
                staging_root,
                path_in_repo="",
                commit_message=f"v20.0 AI 2D Storybook Vault (+{added} pure 2D illustrations)",
            )
            print(f"[AI STORYBOOK VAULT FLUSH] +{added} pure 2D AI illustrations uploaded -> ok={ok}")
    total_all = sum(len(v) for v in tags_dict.values())
    print(f"[v20.0 AI HARVEST DONE] Total AI 2D Storybook illustrations in Vault: {total_all}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=48)
    args = ap.parse_args()
    harvest_ai_storybook_vault(count=args.count)
