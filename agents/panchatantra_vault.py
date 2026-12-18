#!/usr/bin/env python3
"""
AIRA Studio OS v22.0 — 100% Pure Panchatantra Stock Vault (`panchatantra_db/`)
==============================================================================
ZERO live image API dependency, ZERO old Flickr `visual_db/`, ZERO old anime `ai_storybook_db/`:
  1. 1-Click Pack Importer (`import_and_tag_pack`):
       - Downloads Arpit's 441-photo Panchatantra zip from HF inbox or Google Drive
       - Deduplicates via 64-bit dHash perceptual hash & normalizes to crisp 1080x1080 JPG
       - Auto-tags ALL photos in ~35s via batched 12-tile Gemini Vision contact sheets
         (primary brand, compatible brands, 6-10 searchable keywords, mood, short scene text)
       - Uploads clean `panchatantra_db/` + `index.json` in 1 single commit to HF Vault.
  2. Smart Relatable Beat Matcher + Anti-Repeat (`select_panchatantra_shot`):
       - Hinglish -> English keyword expansion + brand affinity + mood affinity + anti-repeat history
  3. 4x Cinematic Shot Multiplier (`apply_cinematic_shot_variant`):
       - Multiplies 441 photos into ~1,760+ distinct shots via 4 framing angles
         (wide_zoom_in, tight_closeup, mirror_pan, wide_zoom_out) + 4 mood color grades
         (warm_golden, midnight_dark, nostalgia_sepia, noir_twist).
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import os
import random
import re
import shutil
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parent.parent
SQ = 1080
DEFAULT_DRIVE_PACK_ID = "1d6oqtbke9DQaEjCDkFtbye8O4V4t6LHb"

ALL_BRANDS = [
    "brand_1_suspense",
    "brand_2_whatif",
    "brand_3_thriller",
    "brand_4_paisa",
    "brand_5_cinedecode",
    "brand_6_world_en",
]

# Hinglish -> English visual keyword expansion for hyper-relatable beat matching
HINGLISH_MAP: Dict[str, List[str]] = {
    "papa": ["father", "dad", "middle_class", "shoes", "family"],
    "baap": ["father", "dad", "elderly", "family"],
    "maa": ["mother", "saree", "kitchen", "chai", "family"],
    "ghar": ["home", "house", "family", "veranda", "room"],
    "parivar": ["family", "dinner", "home", "parents"],
    "rishtedar": ["relatives", "sofa", "gossip", "family"],
    "dost": ["friend", "friends", "chai", "tapri", "betrayal"],
    "yaar": ["friend", "friends", "chai", "young"],
    "dhokha": ["betrayal", "mask", "fake", "friend", "shadow"],
    "gaddar": ["betrayal", "fake", "mask", "friend", "gossip"],
    "chugli": ["gossip", "whisper", "friends", "shadow"],
    "nakab": ["mask", "fake", "face", "dark"],
    "paisa": ["money", "wallet", "bills", "rupee", "rich", "poor"],
    "rupaye": ["money", "wallet", "coins", "rupee"],
    "salary": ["salary", "office", "bills", "wallet", "stress"],
    "emi": ["bills", "wallet", "credit_card", "stress", "money"],
    "karz": ["bills", "wallet", "stress", "debt"],
    "ameer": ["rich", "money", "coins", "merchant", "luxury"],
    "gareeb": ["poor", "beggar", "empty", "wallet", "humble"],
    "bhikhari": ["beggar", "old", "temple", "coins", "humble"],
    "daan": ["charity", "coins", "temple", "giving", "kind"],
    "mandir": ["temple", "village", "morning", "elderly"],
    "gaon": ["village", "huts", "lane", "morning", "tree"],
    "murga": ["rooster", "village", "fence", "sunrise", "dawn"],
    "suraj": ["sun", "sunrise", "morning", "dawn", "sky"],
    "tota": ["parrot", "cage", "bird", "window"],
    "bandar": ["monkey", "pond", "bread", "village"],
    "mendhak": ["frog", "water", "pot", "boiling", "fire"],
    "padhai": ["study", "student", "books", "desk", "lamp", "exam"],
    "exam": ["student", "books", "study", "desk", "pressure"],
    "hostel": ["hostel", "student", "desk", "lamp", "night"],
    "phone": ["phone", "smartphone", "bed", "screen", "dopamine"],
    "neend": ["bed", "blanket", "sleep", "night", "morning"],
    "subah": ["morning", "sunrise", "dawn", "runner", "jogging"],
    "raat": ["night", "midnight", "lamp", "dark", "moon", "stars"],
    "chai": ["chai", "tea", "kulhad", "tapri", "kitchen", "rain"],
    "barish": ["rain", "monsoon", "window", "storm", "cafe"],
    "akela": ["alone", "solitude", "lonely", "rooftop", "road", "quiet"],
    "shaant": ["calm", "quiet", "peace", "stoic", "library", "mountain"],
    "dimag": ["mind", "chess", "thinking", "mirror", "calm", "psychology"],
    "gussa": ["anger", "breath", "calm", "fire", "argument"],
    "bachpan": ["childhood", "bicycle", "tv", "school", "kids"],
    "office": ["office", "computer", "desk", "burnout", "work"],
    "joota": ["shoes", "father", "polishing", "leather"],
    "jhooth": ["lie", "mask", "fake", "shadow", "betrayal"],
    "sach": ["truth", "mirror", "light", "sage", "wisdom"],
    "ghamand": ["ego", "proud", "rooster", "mirror"],
    "izzat": ["respect", "confident", "calm", "walking", "boundary"],
    "nazar": ["nazar", "secret", "diary", "window", "study"],
    "train": ["train", "window", "journey", "fields"],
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


def _get_gemini_keys() -> List[str]:
    keys = []
    for k in ("GEMINI_API_KEY", "GEMINI_API_KEY_2", "GEMINI_API_KEY_3", "GEMINI_API_KEY_4", "GEMINI_API_KEY_5"):
        val = os.environ.get(k, "").strip()
        if val and val not in keys:
            keys.append(val)
    return keys


def _compute_dhash(im: Image.Image, hash_size: int = 8) -> str:
    """64-bit difference perceptual hash for fast duplicate detection."""
    g = im.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.BILINEAR)
    arr = np.asarray(g, dtype=np.int16)
    diff = arr[:, 1:] > arr[:, :-1]
    bits = "".join("1" if b else "0" for b in diff.flatten())
    return f"{int(bits, 2):016x}"


def _trim_outer_margin(im: Image.Image, margin_pct: float = 0.035) -> Image.Image:
    """Trims thin outer paper frame (if any) and fits cleanly to 1080x1080 square."""
    w, h = im.size
    m = int(min(w, h) * margin_pct)
    if m > 4 and w - 2 * m > 200 and h - 2 * m > 200:
        im = im.crop((m, m, w - m, h - m))
    return ImageOps.fit(im.convert("RGB"), (SQ, SQ), method=Image.Resampling.LANCZOS)


def _download_pack_zip(drive_file_id: str, dest_zip: Path, vault: Any) -> bool:
    """
    3-tier reliable download of `panchatantra_441_small.zip`:
      1. Private HF Vault `panchatantra_db/inbox/panchatantra_441_small.zip` (if uploaded there)
      2. Google Drive API via `DRIVE_REFRESH_TOKEN` (if scope allows)
      3. Direct Google Drive `usercontent.google.com` download (works when file is shared as Viewer)
    """
    # Tier 1: Private HF inbox (ONLY when default/empty drive_file_id; custom Drive IDs download directly from Drive!)
    if vault is not None and (not drive_file_id or drive_file_id == DEFAULT_DRIVE_PACK_ID):
        try:
            dl = vault.download_asset("panchatantra_db/inbox/panchatantra_441_small.zip", dest_zip)
            if dl and Path(dl).exists() and zipfile.is_zipfile(dl):
                print("[PANCHATANTRA IMPORT] Loaded pack from private HF Vault inbox!")
                return True
        except Exception:
            pass

    if not drive_file_id:
        return False

    # Tier 2: Google Drive OAuth API
    cid = os.environ.get("DRIVE_CLIENT_ID", "").strip() or os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("DRIVE_CLIENT_SECRET", "").strip() or os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("DRIVE_REFRESH_TOKEN", "").strip()
    if cid and csec and rtok:
        try:
            tr = requests.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": cid,
                    "client_secret": csec,
                    "refresh_token": rtok,
                    "grant_type": "refresh_token",
                },
                timeout=30,
            )
            if tr.status_code == 200 and tr.json().get("access_token"):
                atok = tr.json()["access_token"]
                with requests.get(
                    f"https://www.googleapis.com/drive/v3/files/{drive_file_id}?alt=media",
                    headers={"Authorization": f"Bearer {atok}"},
                    stream=True,
                    timeout=300,
                ) as r:
                    if r.status_code == 200:
                        with open(dest_zip, "wb") as f:
                            for chunk in r.iter_content(chunk_size=1024 * 1024):
                                if chunk:
                                    f.write(chunk)
                        if zipfile.is_zipfile(dest_zip):
                            print("[PANCHATANTRA IMPORT] Downloaded pack via Google Drive OAuth API!")
                            return True
                    else:
                        print(f"[PANCHATANTRA IMPORT] Drive OAuth HTTP {r.status_code} (trying direct link...)")
        except Exception as exc:
            print(f"[PANCHATANTRA IMPORT] Drive OAuth skip: {exc}")

    # Tier 3: Direct Google Drive download (supports large-file virus-scan bypass)
    try:
        sess = requests.Session()
        hdrs = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
        url = f"https://drive.usercontent.google.com/download?id={drive_file_id}&export=download&confirm=t"
        with sess.get(url, headers=hdrs, stream=True, timeout=300, allow_redirects=True) as r:
            ct = r.headers.get("Content-Type", "")
            if r.status_code == 200 and "text/html" not in ct.lower():
                with open(dest_zip, "wb") as f:
                    for chunk in r.iter_content(chunk_size=1024 * 1024):
                        if chunk:
                            f.write(chunk)
                if zipfile.is_zipfile(dest_zip):
                    print("[PANCHATANTRA IMPORT] Downloaded pack via direct Google Drive link!")
                    return True
            else:
                # Parse confirm/uuid form if Google returns interstitial HTML
                html_txt = r.text[:25000]
                m_uuid = re.search(r'name="uuid"\s+value="([^"]+)"', html_txt)
                if m_uuid:
                    url2 = f"https://drive.usercontent.google.com/download?id={drive_file_id}&export=download&confirm=t&uuid={m_uuid.group(1)}"
                    with sess.get(url2, headers=hdrs, stream=True, timeout=300) as r2:
                        if r2.status_code == 200:
                            with open(dest_zip, "wb") as f:
                                for chunk in r2.iter_content(chunk_size=1024 * 1024):
                                    if chunk:
                                        f.write(chunk)
                            if zipfile.is_zipfile(dest_zip):
                                print("[PANCHATANTRA IMPORT] Downloaded pack via Drive confirm-uuid!")
                                return True
                print(
                    "[PANCHATANTRA IMPORT ERROR] Google Drive file is still private! "
                    "Please set panchatantra_441_small.zip to 'Anyone with the link -> Viewer' "
                    "for 2 minutes and re-run, OR upload it to HF Vault panchatantra_db/inbox/."
                )
    except Exception as exc:
        print(f"[PANCHATANTRA IMPORT ERROR] Direct download failed: {exc}")
    return False


def _tag_batch_with_gemini_vision(batch_items: List[Tuple[str, Path]], api_keys: List[str], key_offset: int = 0) -> Dict[str, Dict[str, Any]]:
    """
    Tags up to 12 images in ONE Gemini Vision call by stitching them into a numbered 4x3 contact sheet!
    """
    if not api_keys or not batch_items:
        return {}

    cols, rows = 4, 3
    cell = 280
    sheet = Image.new("RGB", (cols * cell, rows * cell), (18, 18, 22))
    draw = ImageDraw.Draw(sheet)

    for idx, (_pid, path) in enumerate(batch_items[:12]):
        try:
            thumb = ImageOps.fit(Image.open(path).convert("RGB"), (cell, cell), method=Image.Resampling.BILINEAR)
            r_i, c_i = divmod(idx, cols)
            x0, y0 = c_i * cell, r_i * cell
            sheet.paste(thumb, (x0, y0))
            draw.rectangle([x0 + 4, y0 + 4, x0 + 52, y0 + 30], fill=(0, 0, 0))
            draw.text((x0 + 10, y0 + 9), f"#{idx + 1}", fill=(255, 220, 40))
        except Exception:
            continue

    buf = io.BytesIO()
    sheet.save(buf, format="JPEG", quality=78)
    b64_img = base64.b64encode(buf.getvalue()).decode("ascii")

    prompt = (
        f"You are tagging {len(batch_items)} numbered 2D Indian storybook illustrations (#1 to #{len(batch_items)}) "
        "for 6 YouTube Shorts channels:\n"
        "- brand_1_suspense: Life truths, ego, karma, village parables, animals (rooster/parrot/monkey/cow), sages, beggars, temples\n"
        "- brand_2_whatif: Dark psychology, fake friends, betrayal, gossip, masks, chess, quiet confidence, boundaries\n"
        "- brand_3_thriller: Indian middle-class family, father/mother sacrifice, shoes, kitchen, relatives, hostel goodbye, dinner\n"
        "- brand_4_paisa: Money psychology, empty wallet, bills/EMI stress, credit card, office burnout, rich vs poor, saving\n"
        "- brand_5_cinedecode: Student mindset, 2 AM study desk, books, phone addiction, comfort zone bed, 90s TV, cycling, running\n"
        "- brand_6_world_en: Stoic wisdom, library reading, mountain solitude, rain window, cafe journaling, inner peace, calm\n\n"
        "Return STRICT JSON array of objects (NO markdown fences), one per image in order #1..#N:\n"
        '[{"num": 1, "brand": "brand_3_thriller", "compat": ["brand_1_suspense"], '
        '"mood": "warm", "tags": ["father", "shoes", "veranda", "morning", "middle_class", "sacrifice"], '
        '"scene": "Indian father polishing old leather shoes on sunny veranda"}]\n'
        "Allowed moods: warm, dark, emotional, calm, dramatic."
    )

    url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}},
            ]
        }],
        "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
    }

    for attempt in range(min(3, len(api_keys))):
        key = api_keys[(key_offset + attempt) % len(api_keys)]
        try:
            r = requests.post(url, headers={"x-goog-api-key": key, "Content-Type": "application/json"}, json=payload, timeout=60)
            if r.status_code == 200:
                txt = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.S).strip()
                arr = json.loads(txt)
                out: Dict[str, Dict[str, Any]] = {}
                for item in arr:
                    num = int(item.get("num", 0))
                    if 1 <= num <= len(batch_items):
                        pid = batch_items[num - 1][0]
                        br = item.get("brand") if item.get("brand") in ALL_BRANDS else "brand_1_suspense"
                        compat = [b for b in (item.get("compat") or []) if b in ALL_BRANDS and b != br][:2]
                        tags = [re.sub(r"[^a-z0-9_]+", "", str(t).lower().replace(" ", "_")) for t in (item.get("tags") or [])]
                        tags = [t for t in tags if len(t) >= 2][:10]
                        out[pid] = {
                            "brand": br,
                            "compat": compat,
                            "mood": str(item.get("mood") or "warm").lower(),
                            "tags": tags,
                            "scene": str(item.get("scene") or "")[:120],
                        }
                return out
            print(f"[VISION TAG WARN] HTTP {r.status_code}: {r.text[:120]}")
            time.sleep(2.5)
        except Exception as exc:
            print(f"[VISION TAG WARN] {exc}")
            time.sleep(2.0)
    return {}


def import_and_tag_pack(drive_file_id: str = DEFAULT_DRIVE_PACK_ID, retag_missing: bool = True):
    """
    Imports Arpit's Panchatantra photo pack, deduplicates, auto-tags with Gemini Vision contact sheets,
    and batch-uploads ALL clean photos + `panchatantra_db/index.json` in 1 commit to HF Vault!
    """
    vault = _get_vault()
    if vault is None:
        raise RuntimeError("HF Vault is not configured (set HF_TOKEN and HF_VAULT_REPO)")

    work_dir = Path("/tmp/aira_panchatantra_import")
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    staging_root = work_dir / "staging"
    (staging_root / "panchatantra_db" / "images").mkdir(parents=True, exist_ok=True)

    # Load existing index if any (supports incremental future packs!)
    index_data = load_panchatantra_index(vault, work_dir)
    items_map: Dict[str, Dict[str, Any]] = index_data.setdefault("items", {})
    seen_hashes: Set[str] = {str(v.get("dhash")) for v in items_map.values() if v.get("dhash")}

    pack_zip = work_dir / "pack.zip"
    if not _download_pack_zip(drive_file_id, pack_zip, vault):
        raise RuntimeError(
            "Could not download panchatantra_441_small.zip. Make sure it is shared as "
            "'Anyone with the link -> Viewer' on Google Drive (or uploaded to HF panchatantra_db/inbox/)."
        )

    extract_dir = work_dir / "extracted"
    extract_dir.mkdir(exist_ok=True)
    with zipfile.ZipFile(pack_zip, "r") as zf:
        zf.extractall(extract_dir)

    raw_imgs = sorted([
        p for p in extract_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and not p.name.startswith("._")
    ])
    print(f"[PANCHATANTRA IMPORT] Extracted {len(raw_imgs)} candidate images")

    new_items: List[Tuple[str, Path]] = []
    skipped_dup = 0
    for src_p in raw_imgs:
        try:
            im = Image.open(src_p).convert("RGB")
            if min(im.size) < 300:
                continue
            dh = _compute_dhash(im)
            if dh in seen_hashes:
                skipped_dup += 1
                continue
            seen_hashes.add(dh)

            clean_im = _trim_outer_margin(im)
            pid = f"pt_{dh[:10]}"
            remote_p = f"panchatantra_db/images/{pid}.jpg"
            st_p = staging_root / remote_p
            clean_im.save(st_p, "JPEG", quality=85, optimize=True)

            items_map[pid] = {
                "path": remote_p,
                "dhash": dh,
                "brand": ALL_BRANDS[len(items_map) % len(ALL_BRANDS)],
                "compat": [],
                "mood": "warm",
                "tags": ["indian", "storybook", "panchatantra"],
                "scene": src_p.stem.replace("_", " "),
                "tagged": False,
            }
            new_items.append((pid, st_p))
        except Exception as exc:
            print(f"[SKIP CORRUPT] {src_p.name}: {exc}")

    print(f"[PANCHATANTRA IMPORT] Clean unique added={len(new_items)}, duplicates removed={skipped_dup}")

    # Batch Vision Auto-Tagging (12 photos per API call!)
    api_keys = _get_gemini_keys()
    to_tag = new_items if new_items else []
    tagged_count = 0
    if api_keys and to_tag:
        for b_i in range(0, len(to_tag), 12):
            chunk = to_tag[b_i:b_i + 12]
            res = _tag_batch_with_gemini_vision(chunk, api_keys, key_offset=b_i // 12)
            for pid, meta in res.items():
                if pid in items_map:
                    items_map[pid].update(meta)
                    items_map[pid]["tagged"] = True
                    tagged_count += 1
            print(f"[VISION TAG] Batch {b_i // 12 + 1}/{(len(to_tag) + 11) // 12} -> tagged {len(res)}/{len(chunk)} (total={tagged_count})")
            time.sleep(1.5)

    # Save index & single-commit batch upload to HF Vault
    index_data["version"] = "22.0"
    index_data["total_count"] = len(items_map)
    idx_txt = json.dumps(index_data, indent=2, ensure_ascii=False)
    (staging_root / "panchatantra_db" / "index.json").write_text(idx_txt, encoding="utf-8")
    try:
        (ROOT / "data" / "panchatantra_index.json").write_text(idx_txt, encoding="utf-8")
    except Exception:
        pass

    ok = vault.upload_folder_path(
        staging_root,
        path_in_repo="",
        commit_message=f"v22.0 Panchatantra Stock Vault (+{len(new_items)} unique, {tagged_count} vision-tagged)",
    )
    print(f"[v22.0 IMPORT DONE] total={len(items_map)}, vision_tagged={tagged_count}, vault_upload_ok={ok}")


# ============================================================================
# RUNTIME STOCK MATCHER, ANTI-REPEAT & 4x CINEMATIC SHOT MULTIPLIER
# ============================================================================
def load_panchatantra_index(vault: Any, work_dir: Path) -> Dict[str, Any]:
    loc = work_dir / "panchatantra_index.json"
    if vault is not None:
        try:
            dl = vault.download_asset("panchatantra_db/index.json", loc)
            if dl and Path(dl).exists():
                return json.loads(Path(dl).read_text(encoding="utf-8"))
        except Exception:
            pass
    repo_idx = ROOT / "data" / "panchatantra_index.json"
    if repo_idx.exists():
        try:
            return json.loads(repo_idx.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"version": "22.0", "items": {}}


def load_used_history(vault: Any, work_dir: Path) -> Dict[str, List[str]]:
    loc = work_dir / "panchatantra_used_history.json"
    if vault is not None:
        try:
            dl = vault.download_asset("panchatantra_db/used_history.json", loc)
            if dl and Path(dl).exists():
                return json.loads(Path(dl).read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_used_history(vault: Any, history: Dict[str, List[str]], staging_root: Path):
    p = staging_root / "panchatantra_db" / "used_history.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(history, indent=2), encoding="utf-8")
    if vault is not None:
        try:
            vault.upload_folder_path(staging_root, path_in_repo="", commit_message="v22.0 Update panchatantra anti-repeat history")
        except Exception:
            pass


def _extract_expanded_tokens(text: str) -> Set[str]:
    raw = set(re.findall(r"[a-z]{3,}", str(text or "").lower()))
    expanded = set(raw)
    for tok in raw:
        if tok in HINGLISH_MAP:
            expanded.update(HINGLISH_MAP[tok])
    return expanded


def select_panchatantra_shot(
    query_text: str,
    brand_id: str,
    emotion: str,
    vault: Any,
    work_dir: Path,
    index_data: Dict[str, Any],
    used_in_reel: Set[str],
    recent_history: List[str],
    shot_idx: int,
) -> Tuple[Optional[Image.Image], str]:
    """
    Selects the most relatable, non-repeating Panchatantra 2D illustration from `panchatantra_db/`
    using Hinglish+English keyword overlap, brand affinity, mood affinity, and anti-repeat scoring.
    """
    items = index_data.get("items") or {}
    if not items or vault is None:
        return None, ""

    q_toks = _extract_expanded_tokens(query_text)
    em = str(emotion or "neutral").lower()
    want_mood = "dark" if em in ("suspense", "twist", "warning", "angry", "intense") else ("emotional" if em in ("sad", "emotional") else "warm")

    rng = random.Random(shot_idx * 131 + len(used_in_reel) * 17)
    recent_set = set(recent_history[-90:])
    scored: List[Tuple[float, str, Dict[str, Any]]] = []

    for pid, meta in items.items():
        score = 0.0
        item_toks = set(str(t).lower() for t in (meta.get("tags") or []))
        item_toks |= set(re.findall(r"[a-z]{3,}", str(meta.get("scene") or "").lower()))
        overlap = len(q_toks & item_toks)
        score += overlap * 3.5

        if meta.get("brand") == brand_id:
            score += 4.2
        elif brand_id in (meta.get("compat") or []):
            score += 2.2
        if str(meta.get("mood") or "").lower() == want_mood:
            score += 1.4

        if pid in used_in_reel:
            score -= 25.0
        elif pid in recent_set:
            score -= 6.5

        score += rng.uniform(0.0, 0.85)
        scored.append((score, pid, meta))

    scored.sort(key=lambda x: x[0], reverse=True)

    for _sc, pid, meta in scored[:8]:
        remote_p = meta.get("path")
        if not remote_p:
            continue
        loc = work_dir / f"pt_{pid}.jpg"
        try:
            if not loc.exists():
                dl = vault.download_asset(remote_p, loc)
                if not dl or not Path(dl).exists():
                    continue
            if loc.stat().st_size > 10_000:
                used_in_reel.add(pid)
                im = ImageOps.fit(Image.open(loc).convert("RGB"), (SQ, SQ), method=Image.Resampling.LANCZOS)
                return im, pid
        except Exception:
            continue
    return None, ""


def apply_cinematic_shot_variant(im: Image.Image, shot_idx: int, emotion: str = "neutral", brand_id: str = "") -> Image.Image:
    """
    4x Cinematic Shot Multiplier:
      - Cycles 4 camera framings (wide, tight 1.32x close-up, horizontal mirror, balanced medium)
      - Applies subtle mood color grade (warm golden, midnight dark-blue, nostalgia sepia, noir twist)
    """
    arr_im = im.convert("RGB")
    mode = shot_idx % 4

    # 1. Framing multiplier (safe horizontal mirror since images have zero text!)
    if mode == 1:
        # Dramatic tight crop (1.30x)
        cw = int(SQ / 1.30)
        off = (SQ - cw) // 2
        arr_im = arr_im.crop((off, int(off * 0.7), off + cw, int(off * 0.7) + cw)).resize((SQ, SQ), Image.Resampling.LANCZOS)
    elif mode == 2:
        # Clean horizontal mirror for fresh camera angle
        arr_im = ImageOps.mirror(arr_im)
    elif mode == 3:
        # Slight off-center medium crop (1.16x)
        cw = int(SQ / 1.16)
        x0 = (SQ - cw) // 3
        y0 = (SQ - cw) // 2
        arr_im = arr_im.crop((x0, y0, x0 + cw, y0 + cw)).resize((SQ, SQ), Image.Resampling.LANCZOS)

    # 2. Mood Color Grade
    arr = np.asarray(arr_im, dtype=np.float32) / 255.0
    em = str(emotion or "neutral").lower()

    if em == "twist":
        # High-contrast dramatic warm-noir punch on twist beats
        lum = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
        arr = np.clip((arr - 0.5) * 1.14 + 0.49, 0.0, 1.0)
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 0.78 + lum * 0.24, 0.0, 1.0)
        arr[:, :, 1] = np.clip(arr[:, :, 1] * 0.74 + lum * 0.22, 0.0, 1.0)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * 0.70 + lum * 0.20, 0.0, 1.0)
    elif em in ("suspense", "warning", "dark") or (brand_id == "brand_2_whatif" and shot_idx % 3 == 1):
        # Moody twilight teal-amber shadow tint
        arr = np.clip((arr - 0.5) * 1.10 + 0.48, 0.0, 1.0)
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 0.96, 0.0, 1.0)
        arr[:, :, 1] = np.clip(arr[:, :, 1] * 0.98, 0.0, 1.0)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * 1.06 + 0.015, 0.0, 1.0)
    elif em in ("sad", "emotional"):
        # Warm nostalgic golden-sepia wash
        arr = np.clip((arr - 0.5) * 1.06 + 0.50, 0.0, 1.0)
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 1.05 + 0.012, 0.0, 1.0)
        arr[:, :, 1] = np.clip(arr[:, :, 1] * 1.01 + 0.004, 0.0, 1.0)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * 0.91, 0.0, 1.0)
    else:
        # Default crisp Panchatantra warm vibrancy
        arr = np.clip((arr - 0.5) * 1.06 + 0.50, 0.0, 1.0)
        arr[:, :, 0] = np.clip(arr[:, :, 0] * 1.03 + 0.008, 0.0, 1.0)
        arr[:, :, 1] = np.clip(arr[:, :, 1] * 1.01 + 0.003, 0.0, 1.0)
        arr[:, :, 2] = np.clip(arr[:, :, 2] * 0.96, 0.0, 1.0)

    return Image.fromarray(np.clip(arr * 255.0, 0, 255).astype(np.uint8), mode="RGB")




def assign_reel_shots_with_gemini(
    slots: List[Dict[str, Any]],
    brand_id: str,
    title_txt: str,
    index_data: Dict[str, Any],
    recent_history: List[str],
) -> Dict[int, str]:
    """
    v22.1 1-Call Gemini Photo Director (₹0, ~2s):
    Reads the ENTIRE panchatantra_db catalog (all 441+ scenes) + all spoken beats in ONE single
    gemini-2.5-flash call and assigns the EXACT most visually & emotionally matching UNIQUE photo ID
    to every single 2-2.5s visual cut — ZERO random lions/classrooms on office stories!
    """
    items = index_data.get("items") or {}
    api_keys = _get_gemini_keys()
    if not items or not slots or not api_keys:
        return {}

    recent_set = set(recent_history[-60:])
    # Prefer non-recent items, but keep full catalog if pool would shrink below 180
    candidates = [(pid, m) for pid, m in items.items() if pid not in recent_set]
    if len(candidates) < 180:
        candidates = list(items.items())

    # Sort brand-matching items first so Gemini sees the best-fit scenes immediately
    candidates.sort(
        key=lambda x: (
            0 if x[1].get("brand") == brand_id else (1 if brand_id in (x[1].get("compat") or []) else 2),
            x[0],
        )
    )

    valid_ids = {pid for pid, _ in candidates}
    catalog_lines = []
    for pid, m in candidates[:480]:
        sc = str(m.get("scene") or "").strip()[:85]
        tgs = ",".join((m.get("tags") or [])[:6])
        catalog_lines.append(f"{pid}|{m.get('mood','warm')}|{sc}|{tgs}")

    slot_lines = []
    for s in slots:
        slot_lines.append(f"S{s['slot_idx']}: [{s.get('emotion','neutral')}] {str(s.get('line',''))[:140]}")

    prompt = (
        f"You are the Lead Visual Editor for a viral Indian 2D storybook Short titled: '{title_txt}' (channel: {brand_id}).\n"
        "Below are the exact sequential 2-second voiceover visual cuts (S0..SN) and our curated 2D illustration catalog.\n"
        "TASK: Pick the EXACT BEST, MOST LITERALLY MATCHING illustration ID for EACH cut S0..SN.\n"
        "STRICT RULES:\n"
        "1. EVERY cut MUST get a DIFFERENT, UNIQUE photo ID (ZERO duplicate IDs in the same video!).\n"
        "2. STRICT SETTING COHERENCE: Match the exact setting, people, and emotion of the spoken line! "
        "NEVER put a lion/animal/classroom/temple/meditation on an office or modern job story, and NEVER put an office computer on a village parable!\n"
        "3. Return ONLY a strict JSON object mapping slot index string to exact photo ID, e.g. {\"0\": \"pt_abc123\", \"1\": \"pt_def456\"}.\n\n"
        "VOICEOVER CUTS:\n" + "\n".join(slot_lines) + "\n\n"
        "ILLUSTRATION CATALOG (id|mood|scene|tags):\n" + "\n".join(catalog_lines)
    )

    models_to_try = [
        "gemini-3.5-flash-lite",
        "gemini-3.8-flash",
        "gemini-4-hydrogen",
        "gemini-4-neon",
    ]
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.15, "responseMimeType": "application/json"},
    }

    for attempt in range(min(4, max(len(api_keys), len(models_to_try)))):
        key = api_keys[attempt % len(api_keys)]
        model_name = models_to_try[attempt % len(models_to_try)]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent"
        try:
            r = requests.post(url, headers={"x-goog-api-key": key, "Content-Type": "application/json"}, json=payload, timeout=45)
            if r.status_code == 200:
                txt = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.S).strip()
                raw_map = json.loads(txt)
                chosen: Dict[int, str] = {}
                used_set: Set[str] = set()
                for k, pid in raw_map.items():
                    idx_m = re.search(r"\d+", str(k))
                    if not idx_m:
                        continue
                    si = int(idx_m.group(0))
                    pid_s = str(pid).strip()
                    if pid_s in valid_ids and pid_s not in used_set:
                        chosen[si] = pid_s
                        used_set.add(pid_s)
                if len(chosen) >= max(3, len(slots) // 2):
                    print(f"[v22.1 PHOTO DIRECTOR] Matched {len(chosen)}/{len(slots)} exact unique scenes via Gemini!")
                    return chosen
            else:
                print(f"[v22.1 PHOTO DIRECTOR WARN] HTTP {r.status_code}: {r.text[:120]}")
        except Exception as exc:
            print(f"[v22.1 PHOTO DIRECTOR WARN] {exc}")
        time.sleep(1.5)
    return {}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--drive-file-id", type=str, default=DEFAULT_DRIVE_PACK_ID)
    args = ap.parse_args()
    file_ids = [x.strip() for x in str(args.drive_file_id or "").split(",") if x.strip()]
    if not file_ids:
        file_ids = [DEFAULT_DRIVE_PACK_ID]
    for idx_i, fid in enumerate(file_ids, 1):
        print(f"\n=== [PANCHATANTRA MULTI-IMPORT {idx_i}/{len(file_ids)}] drive_file_id={fid} ===")
        import_and_tag_pack(drive_file_id=fid)
