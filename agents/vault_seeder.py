"""
AIRA Studio OS v11.0 — Automated Studio Vault Seeder
Populates `airastudieo/aira-studio-vault` (Hugging Face Private Dataset) with:
  1. Existing local Brand Zone puppets, backgrounds, BGM, SFX, overlays
  2. 60+ style-locked 2D cartoon backgrounds (10 per Brand Zone via Cloudflare Flux)
  3. 28+ emotion-tagged character cutout poses (shocked, warning, serious, thinking)
     with pure Pillow+NumPy BFS edge flood-fill alpha keying
  4. 60+ vertical 720x1280 looping HD B-roll clips from zero-key CC0 Wikimedia Commons
     (plus optional Pixabay API if PIXABAY_API_KEY is configured)
"""

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import time
from collections import deque
from io import BytesIO
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import requests
from PIL import Image

from studio_vault import StudioVault

ROOT = Path(__file__).resolve().parent.parent
RES_DIR = ROOT / "resources"

BRAND_BG_SPECS: Dict[str, Dict[str, Any]] = {
    "brand_1_suspense": {
        "style": "indian 2D animated mystery thriller background, cel shaded anime illustration, dramatic moody lighting, clean architecture, no people, vertical 9:16",
        "scenes": [
            ("hostel_room", "dimly lit Indian college hostel room at night, desk lamp glow, study books, window moonlight", ["hostel", "night", "college", "mystery"]),
            ("rainy_bus_stop", "rainy Indian city bus stop at midnight, wet asphalt reflections, warm streetlamp", ["rain", "bus", "night", "street"]),
            ("midnight_train", "empty Indian railway train compartment at night, flickering overhead light, dark window", ["train", "railway", "night", "travel"]),
            ("principal_office", "vintage Indian college principal office, wooden desk, locked filing cabinets, dramatic shadows", ["office", "college", "secret", "files"]),
            ("dark_staircase", "old concrete school staircase in shadows, emergency exit green glow, eerie suspense", ["stairs", "school", "dark", "horror"]),
            ("abandoned_lab", "dusty forgotten college science lab, glass beakers, broken chalkboard, moonlight", ["lab", "science", "abandoned", "clue"]),
            ("foggy_gate", "iron college campus gate in thick midnight fog, solitary security lamp", ["gate", "campus", "fog", "night"]),
            ("exam_hall", "empty Indian examination hall with rows of wooden desks, ticking wall clock, tense mood", ["exam", "classroom", "desk", "tension"]),
            ("rooftop_night", "Indian apartment rooftop at night overlooking city lights, water tank, starry dark sky", ["rooftop", "night", "city", "talk"]),
            ("cafe_corner", "cozy quiet campus coffee shop corner at dusk, warm pendant lights, rain on glass", ["cafe", "coffee", "evening", "talk"]),
        ],
    },
    "brand_2_whatif": {
        "style": "cinematic 2D sci-fi speculative illustration, crisp cel shading, vibrant dramatic atmosphere, no text, no people, vertical 9:16",
        "scenes": [
            ("earth_orbit", "dramatic view of Earth from low orbit, glowing blue atmosphere, sun rising over horizon", ["space", "earth", "orbit", "planet"]),
            ("flooded_city", "futuristic Indian metro city partially submerged in clear ocean water, skyscrapers and boats", ["flood", "water", "city", "climate"]),
            ("cyber_delhi", "futuristic neon cyberpunk Indian mega-city skyline at night, holographic towers, flying traffic", ["future", "cyber", "city", "tech"]),
            ("desert_solar", "vast golden desert covered in gleaming solar panels under dramatic orange sunset", ["desert", "solar", "energy", "heat"]),
            ("volcano_sky", "massive volcanic eruption lighting up dark ash clouds with glowing lava rivers", ["volcano", "lava", "disaster", "nature"]),
            ("future_metro", "sleek high-speed magnetic levitation metro station in future India, clean glass and neon", ["metro", "train", "future", "speed"]),
            ("frozen_earth", "snow-covered frozen modern city skyline during sudden ice age, dramatic blue light", ["ice", "snow", "frozen", "winter"]),
            ("asteroid_impact", "glowing fiery asteroid entering Earth atmosphere over ocean, dramatic sky", ["asteroid", "space", "impact", "sky"]),
            ("neon_tokyo", "dense futuristic megacity street with glowing signs and rain reflections", ["city", "neon", "night", "urban"]),
            ("ocean_abyss", "deep underwater ocean trench with bioluminescent glow and sunken ruins", ["ocean", "deep", "underwater", "sea"]),
            ("upi_blackout_city", "crowded Indian metro market frozen in confusion as digital payment screens show offline red icon, dramatic 2D", ["upi", "blackout", "city", "money", "india"]),
            ("stopped_earth_wind", "dramatic massive hurricane windstorm sweeping across modern city skyscrapers as sky glows orange, 2D sci-fi", ["earth", "wind", "physics", "disaster", "storm"]),
            ("mega_dam_water", "colossal hydroelectric dam holding back towering turquoise reservoir wall under dramatic clouds, 2D sci-fi", ["water", "dam", "flood", "engineering", "energy"]),
            ("human_brain_sleep", "glowing stylized 2D scientific cutaway of human brain neural pathways sparkling in neon cyan and amber", ["brain", "sleep", "biology", "science", "health"]),
            ("mars_india_base", "futuristic Indian space habitat dome on red Martian plains with rover and solar arrays, crisp 2D sci-fi", ["mars", "space", "future", "isro", "planet"]),
        ],
    },
    "brand_3_thriller": {
        "style": "dark noir 2D thriller illustration, high contrast shadows, moody red and teal rim lighting, no people, no text, vertical 9:16",
        "scenes": [
            ("interrogation_room", "dark police interrogation room, single hanging overhead lamp, metal table, mirror", ["police", "interrogation", "crime", "dark"]),
            ("cctv_control", "dark security control room with wall of glowing blue CCTV monitor screens", ["cctv", "surveillance", "screens", "hack"]),
            ("dark_highway", "empty Indian highway at 2 AM in heavy fog, glowing streetlights, eerie silence", ["highway", "road", "night", "fog"]),
            ("warehouse", "abandoned industrial warehouse interior, shafts of moonlight through broken roof", ["warehouse", "abandoned", "crime", "hideout"]),
            ("hospital_corridor", "empty dimly lit hospital corridor at night, flickering fluorescent tube", ["hospital", "corridor", "horror", "night"]),
            ("train_platform", "deserted foggy metro platform late at night, yellow safety line, distant headlight", ["metro", "platform", "night", "waiting"]),
            ("hacker_den", "dark bedroom desk with multiple glowing code monitors, server cables, blue LED light", ["hacker", "cyber", "computer", "scam"]),
            ("foggy_bridge", "suspension bridge disappearing into dense midnight mist, faint orange lamps", ["bridge", "fog", "night", "mystery"]),
            ("evidence_wall", "detective corkboard covered with pinned photos, maps, and red string connections", ["detective", "evidence", "clue", "board"]),
            ("basement_door", "heavy rusted steel basement door slightly ajar with eerie light spilling out", ["basement", "door", "secret", "horror"]),
        ],
    },
    "brand_4_paisa": {
        "style": "sleek modern 2D editorial finance illustration, crisp vector-ink cel shading, warm gold and emerald accents, no people, no text, vertical 9:16",
        "scenes": [
            ("bank_counter", "modern Indian bank branch interior, sleek glass counters, warm professional lighting", ["bank", "money", "account", "finance"]),
            ("cyber_cell", "modern Indian cybercrime investigation office, glowing digital network map screens", ["cybercrime", "police", "scam", "fraud"]),
            ("atm_night", "Indian street ATM booth glowing at night, wet pavement reflections, security camera", ["atm", "cash", "night", "upi"]),
            ("courtroom", "formal Indian courtroom interior, polished wood benches, scales of justice, sunlit window", ["court", "law", "legal", "justice"]),
            ("stock_exchange", "modern stock trading floor with glowing green and red candlestick market boards", ["stocks", "trading", "market", "wealth"]),
            ("startup_office", "sleek modern tech startup glass office overlooking Mumbai skyline at golden hour", ["startup", "business", "office", "career"]),
            ("luxury_penthouse", "luxury modern penthouse living room overlooking glittering city skyline at dusk", ["wealth", "luxury", "rich", "success"]),
            ("tax_office", "organized modern corporate desk with financial ledgers, laptop, brass lamp", ["tax", "audit", "office", "paperwork"]),
            ("smartphone_scam_desk", "close-up dark desk with glowing smartphone warning alert and credit cards", ["upi", "phone", "scam", "alert"]),
            ("vault_door", "massive brushed steel bank vault door slightly open with warm golden light inside", ["vault", "gold", "savings", "security"]),
            ("toll_plaza_india", "modern Indian expressway FASTag toll plaza lanes at golden hour, cars queued, barrier arms, crisp 2D", ["toll", "fastag", "highway", "car", "traffic"]),
            ("traffic_police_check", "Indian city intersection traffic police checkpost with barricades and scooters, warm afternoon light, crisp 2D", ["police", "traffic", "challan", "road", "law"]),
            ("upi_shop_counter", "vibrant Indian neighborhood kirana shop counter with glowing QR code standee and smartphone, crisp 2D", ["upi", "shop", "qr", "payment", "scam"]),
            ("indian_street_market", "bustling Indian market street with colorful shop signs and evening lights, crisp 2D editorial style", ["market", "consumer", "mrp", "shop", "india"]),
            ("consumer_court_desk", "clean modern Indian consumer dispute office desk with official stamp and legal files, warm light, crisp 2D", ["rights", "consumer", "court", "law", "refund"]),
        ],
    },
    "brand_5_cinedecode": {
        "style": "cinematic 2D film production illustration, rich moody amber and teal lighting, detailed studio craft, no people, no text, vertical 9:16",
        "scenes": [
            ("film_set", "active movie soundstage with giant cinema camera on dolly track and studio spotlights", ["film", "set", "camera", "shoot"]),
            ("green_screen_studio", "large VFX green screen studio with overhead lighting rigs and tracking markers", ["vfx", "greenscreen", "cgi", "studio"]),
            ("vfx_workstation", "dark post-production color grading suite with calibrated monitors and timeline", ["editing", "color", "post", "monitor"]),
            ("red_carpet", "glamorous movie premiere red carpet at night with velvet ropes and camera flashes", ["premiere", "awards", "cinema", "star"]),
            ("projector_room", "vintage cinema projection booth with beam of light cutting through dust", ["projector", "theater", "movie", "classic"]),
            ("storyboard_wall", "director studio wall covered in hand-drawn movie storyboards and scene notes", ["storyboard", "script", "director", "writing"]),
            ("sound_stage", "foley and dubbing recording booth with condenser microphone and acoustic panels", ["sound", "audio", "dubbing", "voice"]),
            ("dark_theater", "grand empty movie theater with red velvet seats and glowing giant cinema screen", ["theater", "screen", "audience", "boxoffice"]),
            ("neon_alley_noir", "cinematic rain-soaked neon alley lit like a blockbuster neo-noir scene", ["noir", "cinematography", "lighting", "scene"]),
            ("director_chair", "classic film set corner with director chair, clapperboard, and warm tungsten key light", ["director", "clapperboard", "cinema", "craft"]),
        ],
    },
    "brand_6_world_en": {
        "style": "clean modern 2D engineering & science editorial illustration, crisp cel shading, cool cyan and amber lighting, no people, no text, vertical 9:16",
        "scenes": [
            ("aviation_cockpit", "modern commercial airliner glass cockpit at twilight above clouds, glowing instruments", ["aviation", "plane", "cockpit", "flight"]),
            ("deep_ocean_sub", "yellow research submarine descending near hydrothermal vents on deep ocean floor", ["ocean", "submarine", "deep", "marine"]),
            ("space_station", "orbital space station solar arrays glowing above curved blue Earth", ["space", "iss", "orbit", "nasa"]),
            ("nuclear_reactor", "clean futuristic nuclear power plant turbine hall with glowing blue Cherenkov pool", ["nuclear", "energy", "power", "physics"]),
            ("semiconductor_fab", "ultra-clean semiconductor silicon wafer cleanroom with robotic arms and amber light", ["chip", "silicon", "tech", "factory"]),
            ("bullet_train", "sleek aerodynamic high-speed bullet train speeding across viaduct at golden hour", ["train", "speed", "rail", "engineering"]),
            ("data_center", "massive modern cloud server data center aisle with cool blue LED racks", ["server", "internet", "ai", "cloud"]),
            ("wind_farm", "giant offshore wind turbines standing in dramatic ocean waves at sunrise", ["wind", "turbine", "renewable", "energy"]),
            ("cargo_ship", "giant container cargo ship crossing rough ocean waves, aerial three-quarter view", ["ship", "logistics", "ocean", "trade"]),
            ("particle_collider", "circular underground physics particle accelerator tunnel with superconducting magnets", ["physics", "cern", "science", "collider"]),
        ],
    },
}

POSE_SPECS: List[Dict[str, Any]] = [
    {
        "brand_id": "brand_1_suspense",
        "character": "kabir",
        "desc": "young Indian college guy age 21, messy black hair, olive hoodie over white tee, clean 2D cel-shaded anime style",
    },
    {
        "brand_id": "brand_1_suspense",
        "character": "meera",
        "desc": "young Indian college girl age 21, shoulder-length dark hair, mustard jacket over dark top, clean 2D cel-shaded anime style",
    },
    {
        "brand_id": "brand_2_whatif",
        "character": "rohan",
        "desc": "energetic young Indian guy age 23, red casual overshirt over black tee, sharp 2D cel-shaded illustration",
    },
    {
        "brand_id": "brand_3_thriller",
        "character": "vikram",
        "desc": "sharp-eyed Indian investigator age 27, dark charcoal trench jacket over black turtleneck, 2D noir cel-shaded style",
    },
    {
        "brand_id": "brand_4_paisa",
        "character": "dev",
        "desc": "sharp Indian finance analyst age 26, rectangular glasses, navy blazer and light blue shirt, clean 2D editorial cartoon style",
    },
    {
        "brand_id": "brand_5_cinedecode",
        "character": "zoya",
        "desc": "stylish Indian film critic woman age 25, wavy dark hair, maroon leather jacket over black tee, clean 2D cartoon style",
    },
    {
        "brand_id": "brand_6_world_en",
        "character": "alex",
        "desc": "friendly young science host man age 26, short brown hair, cobalt blue utility jacket over grey tee, clean 2D cartoon style",
    },
]

EMOTION_PROMPTS: Dict[str, str] = {
    "shocked": "wide eyes shocked surprised expression, raised eyebrows, hands up near chest",
    "warning": "serious urgent expression, pointing index finger forward as a warning",
    "serious": "intense focused expression, arms crossed, slight frown",
    "thinking": "curious analytical expression, one hand on chin thinking",
}

BROLL_TOPICS: List[Tuple[str, List[str]]] = [
    ("highway traffic cars", ["highway", "traffic", "toll", "car", "road"]),
    ("police car lights night", ["police", "challan", "crime", "siren", "night"]),
    ("city street india traffic", ["india", "city", "street", "traffic", "urban"]),
    ("counting money cash", ["money", "cash", "finance", "bank", "paisa"]),
    ("smartphone payment screen", ["upi", "phone", "scam", "payment", "tech"]),
    ("stock market computer", ["finance", "money", "trading", "stocks", "market"]),
    ("bank vault gold coins", ["bank", "vault", "gold", "wealth", "savings"]),
    ("courtroom gavel law", ["court", "law", "legal", "rights", "justice"]),
    ("ocean waves", ["ocean", "water", "sea", "nature"]),
    ("night city traffic", ["city", "night", "traffic", "urban"]),
    ("rain drops window", ["rain", "storm", "mood", "night"]),
    ("space earth nasa", ["space", "earth", "orbit", "science"]),
    ("subway train metro", ["train", "metro", "travel", "city"]),
    ("industrial factory robot", ["tech", "factory", "engineering", "ai"]),
    ("lightning storm clouds", ["storm", "sky", "disaster", "drama"]),
    ("cinema film projector", ["cinema", "film", "movie", "light"]),
    ("cyber data server", ["cyber", "hacker", "data", "internet"]),
    ("volcano lava eruption", ["volcano", "lava", "disaster", "earth"]),
    ("airplane takeoff cockpit", ["aviation", "plane", "flight", "travel"]),
    ("high speed train", ["train", "speed", "rail", "engineering"]),
    ("dark forest fog night", ["dark", "fog", "horror", "mystery", "night"]),
    ("security camera cctv", ["cctv", "surveillance", "crime", "thriller"]),
    ("clock ticking time", ["time", "countdown", "urgency", "mystery"]),
    ("fire flames sparks", ["fire", "heat", "drama", "action"]),
    ("solar panels desert", ["solar", "energy", "future", "climate"]),
    ("rocket launch space", ["rocket", "space", "nasa", "isro", "science"]),
    ("microchip circuit board", ["chip", "silicon", "tech", "computer"]),
    ("hospital corridor night", ["hospital", "health", "thriller", "night"]),
    ("books library study", ["books", "college", "study", "hostel", "mystery"]),
    ("coffee shop rain", ["cafe", "coffee", "evening", "talk", "romance"]),
    ("cargo ship ocean", ["ship", "ocean", "trade", "logistics"]),
    ("wind turbine renewable", ["wind", "turbine", "energy", "engineering"]),
    ("underwater deep sea", ["ocean", "underwater", "submarine", "deep"]),
    ("mountain snow blizzard", ["snow", "ice", "winter", "frozen"]),
    ("movie editing studio", ["editing", "studio", "vfx", "cinema"]),
]


def _cf_generate_image(prompt: str, width: int = 768, height: int = 1344, steps: int = 6) -> Optional[bytes]:
    account_id = (os.environ.get("CF_ACCOUNT_ID") or "").strip()
    api_token = (os.environ.get("CF_API_TOKEN") or "").strip()
    if not account_id or not api_token:
        return None
    url = f"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run/@cf/black-forest-labs/flux-1-schnell"
    headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
    payload = {"prompt": prompt, "steps": min(8, max(4, int(steps)))}
    for attempt in range(3):
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=90)
            if r.status_code == 200:
                ct = r.headers.get("Content-Type", "")
                if "application/json" in ct:
                    data = r.json()
                    b64 = data.get("result", {}).get("image")
                    if b64:
                        import base64
                        return base64.b64decode(b64)
                elif len(r.content) > 2000:
                    return r.content
            elif r.status_code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            print(f"[Flux] HTTP {r.status_code}: {r.text[:160]}")
        except Exception as exc:
            print(f"[Flux] Error: {exc}")
        time.sleep(2)
    return None


def flood_fill_chroma_key(img: Image.Image, tolerance: int = 44) -> Image.Image:
    """Pure Pillow+NumPy BFS flood-fill from image borders to remove solid studio backdrop cleanly."""
    rgba = img.convert("RGBA")
    arr = np.array(rgba, dtype=np.uint8)
    h, w, _ = arr.shape
    rgb = arr[:, :, :3].astype(np.int16)

    border_samples = np.vstack([rgb[0, :], rgb[-1, :], rgb[:, 0], rgb[:, -1]])
    bg_color = np.median(border_samples, axis=0)

    dist = np.sqrt(np.sum((rgb - bg_color) ** 2, axis=2))
    is_bg_candidate = dist <= tolerance

    visited = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        if is_bg_candidate[0, x]:
            visited[0, x] = True
            q.append((0, x))
        if is_bg_candidate[h - 1, x] and not visited[h - 1, x]:
            visited[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if is_bg_candidate[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            q.append((y, 0))
        if is_bg_candidate[y, w - 1] and not visited[y, w - 1]:
            visited[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not visited[ny, nx] and is_bg_candidate[ny, nx]:
                visited[ny, nx] = True
                q.append((ny, nx))

    alpha = np.where(visited, 0, 255).astype(np.uint8)
    # Soft 1px feather on border transitions
    soft_edge = (~visited) & (dist <= tolerance + 16)
    alpha[soft_edge] = np.clip((dist[soft_edge] - tolerance) / 16.0 * 255.0, 40, 255).astype(np.uint8)
    arr[:, :, 3] = alpha

    # Auto-crop transparent padding slightly while preserving bottom alignment
    ys, xs = np.where(arr[:, :, 3] > 20)
    if len(ys) > 0 and len(xs) > 0:
        x0, x1 = max(0, int(xs.min()) - 12), min(w, int(xs.max()) + 12)
        y0, y1 = max(0, int(ys.min()) - 12), min(h, int(ys.max()) + 4)
        arr = arr[y0:y1, x0:x1]
    return Image.fromarray(arr, mode="RGBA")


def seed_local_resources(vault: StudioVault) -> int:
    count = 0
    cast_file = RES_DIR / "cast_manifest.json"
    cast_data = {}
    if cast_file.exists():
        cast_data = json.loads(cast_file.read_text(encoding="utf-8"))

    # Backgrounds
    bg_root = RES_DIR / "backgrounds"
    if bg_root.exists():
        for brand_dir in sorted(bg_root.iterdir()):
            if not brand_dir.is_dir():
                continue
            brand_id = brand_dir.name
            for img_p in sorted(brand_dir.glob("*")):
                if img_p.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                    continue
                entry_id = f"{brand_id}_bg_{img_p.stem}"
                rel_path = f"zones/{brand_id}/backgrounds/{img_p.name}"
                dest = vault.staging_dir / rel_path
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(img_p, dest)
                vault.register_entry(brand_id, "backgrounds", {
                    "id": entry_id,
                    "path": rel_path,
                    "tags": [img_p.stem.lower(), brand_id],
                    "size_bytes": dest.stat().st_size,
                    "source": "local_seed",
                })
                count += 1

    # Puppets
    pup_root = RES_DIR / "puppets"
    if pup_root.exists():
        for brand_dir in sorted(pup_root.iterdir()):
            if not brand_dir.is_dir():
                continue
            brand_id = brand_dir.name
            for img_p in sorted(brand_dir.glob("*.png")):
                stem = img_p.stem.lower()
                char_name = stem.split("_")[0]
                emotion = stem.split("_")[-1] if "_" in stem else "explaining"
                entry_id = f"{brand_id}_pose_{stem}"
                rel_path = f"zones/{brand_id}/poses/{img_p.name}"
                dest = vault.staging_dir / rel_path
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(img_p, dest)
                vault.register_entry(brand_id, "poses", {
                    "id": entry_id,
                    "character": char_name,
                    "emotion": emotion,
                    "path": rel_path,
                    "tags": [char_name, emotion],
                    "size_bytes": dest.stat().st_size,
                    "source": "local_seed",
                })
                count += 1

    # Shared BGM, SFX, Overlays
    for cat in ("bgm", "sfx", "overlays"):
        c_dir = RES_DIR / cat
        if not c_dir.exists():
            continue
        for f_p in sorted(c_dir.iterdir()):
            if not f_p.is_file():
                continue
            entry_id = f"shared_{cat}_{f_p.stem}"
            rel_path = f"shared/{cat}/{f_p.name}"
            dest = vault.staging_dir / rel_path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f_p, dest)
            vault.register_entry("shared", cat, {
                "id": entry_id,
                "path": rel_path,
                "tags": [f_p.stem.lower().replace("_", " "), cat],
                "size_bytes": dest.stat().st_size,
                "source": "local_seed",
            })
            count += 1

    print(f"[Seeder] Synced {count} local resource files into Vault staging.")
    return count


def seed_brand_backgrounds(vault: StudioVault, bgs_per_brand: int = 10) -> int:
    created = 0
    for brand_id, spec in BRAND_BG_SPECS.items():
        style = spec["style"]
        for scene_id, scene_desc, tags in spec["scenes"][:bgs_per_brand]:
            entry_id = f"{brand_id}_bg_{scene_id}"
            if vault.has_entry(brand_id, "backgrounds", entry_id):
                continue
            prompt = f"{scene_desc}, {style}"
            raw = _cf_generate_image(prompt, width=768, height=1344, steps=6)
            if not raw:
                continue
            try:
                raw_im = Image.open(BytesIO(raw)).convert("RGB")
                rw, rh = raw_im.size
                target_ratio = 9.0 / 16.0
                if (rw / max(1, rh)) > target_ratio:
                    nw = int(rh * target_ratio)
                    x0 = (rw - nw) // 2
                    raw_im = raw_im.crop((x0, 0, x0 + nw, rh))
                img = raw_im.resize((1242, 2208), Image.Resampling.LANCZOS)
                rel_path = f"zones/{brand_id}/backgrounds/{scene_id}.jpg"
                dest = vault.staging_dir / rel_path
                dest.parent.mkdir(parents=True, exist_ok=True)
                img.save(dest, format="JPEG", quality=90)
                vault.register_entry(brand_id, "backgrounds", {
                    "id": entry_id,
                    "path": rel_path,
                    "tags": tags,
                    "size_bytes": dest.stat().st_size,
                    "source": "cf_flux",
                })
                created += 1
                print(f"[Seeder] +BG {brand_id}/{scene_id}")
            except Exception as exc:
                print(f"[Seeder] BG save error {entry_id}: {exc}")
    return created


def seed_emotion_poses(vault: StudioVault) -> int:
    created = 0
    for spec in POSE_SPECS:
        brand_id = spec["brand_id"]
        char_name = spec["character"]
        desc = spec["desc"]
        for emotion, emo_desc in EMOTION_PROMPTS.items():
            entry_id = f"{brand_id}_pose_{char_name}_{emotion}"
            if vault.has_entry(brand_id, "poses", entry_id):
                continue
            prompt = (
                f"waist-up character portrait of {desc}, {emo_desc}, "
                f"isolated centered on pure solid bright green #00FF00 chroma studio background, "
                f"no props in background, crisp black outlines, 2D cartoon vector illustration"
            )
            raw = _cf_generate_image(prompt, width=768, height=1024, steps=6)
            if not raw:
                continue
            try:
                img = Image.open(BytesIO(raw))
                keyed = flood_fill_chroma_key(img, tolerance=48)
                rel_path = f"zones/{brand_id}/poses/{char_name}_{emotion}.png"
                dest = vault.staging_dir / rel_path
                dest.parent.mkdir(parents=True, exist_ok=True)
                keyed.save(dest, format="PNG", optimize=True)
                vault.register_entry(brand_id, "poses", {
                    "id": entry_id,
                    "character": char_name,
                    "emotion": emotion,
                    "path": rel_path,
                    "tags": [char_name, emotion],
                    "size_bytes": dest.stat().st_size,
                    "source": "cf_flux_keyed",
                })
                created += 1
                print(f"[Seeder] +Pose {brand_id}/{char_name}_{emotion}")
            except Exception as exc:
                print(f"[Seeder] Pose error {entry_id}: {exc}")
    return created


WIKI_USER_AGENT = "AIRAStudioVaultSeeder/1.2 (https://github.com/arpitiv/reel-studio-agent; contact@airastudio.local)"


def _fetch_wikimedia_videos(query: str, limit: int = 8) -> List[Dict[str, str]]:
    """Zero-key Wikimedia Commons video search using filetype:video + short fallback queries."""
    url = "https://commons.wikimedia.org/w/api.php"
    headers = {"User-Agent": WIKI_USER_AGENT}
    words = [w for w in query.strip().split() if len(w) > 2]
    search_variants = [f"{query} filetype:video"]
    if len(words) >= 2:
        search_variants.append(f"{' '.join(words[:2])} filetype:video")
    if words:
        search_variants.append(f"{words[0]} filetype:video")

    results: List[Dict[str, str]] = []
    seen_urls = set()

    for q_str in search_variants:
        if len(results) >= limit:
            break
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": q_str,
            "gsrnamespace": "6",
            "gsrlimit": str(min(25, limit * 3)),
            "prop": "imageinfo",
            "iiprop": "url|mime|size",
            "format": "json",
        }
        try:
            r = requests.get(url, params=params, headers=headers, timeout=20)
            if r.status_code != 200:
                print(f"[Wiki] HTTP {r.status_code} for '{q_str}'")
                continue
            pages = r.json().get("query", {}).get("pages", {})
            for p in pages.values():
                ii = (p.get("imageinfo") or [{}])[0]
                v_url = ii.get("url", "")
                mime = str(ii.get("mime", "")).lower()
                size = int(ii.get("size") or 0)
                if (
                    v_url
                    and v_url not in seen_urls
                    and ("video" in mime or v_url.lower().endswith((".webm", ".mp4", ".ogv")))
                    and 150_000 <= size <= 95_000_000
                ):
                    seen_urls.add(v_url)
                    results.append({"title": p.get("title", ""), "url": v_url, "source": "wikimedia"})
            time.sleep(0.35)
        except Exception as exc:
            print(f"[Wiki] Error for '{q_str}': {exc}")

    print(f"[Wiki] Found {len(results)} video candidates for '{query}'")
    return results[:limit]


def _fetch_archive_videos(query: str, limit: int = 6) -> List[Dict[str, str]]:
    """Zero-key Internet Archive (archive.org) public-domain HD MP4 search."""
    headers = {"User-Agent": WIKI_USER_AGENT}
    words = [w for w in query.strip().split() if len(w) > 2]
    q_expr = " AND ".join(words[:2]) if words else query
    search_url = "https://archive.org/advancedsearch.php"
    params = {
        "q": f"({q_expr}) AND mediatype:movies AND format:MPEG4 AND licenseurl:(*publicdomain* OR *creativecommons*)",
        "fl[]": ["identifier", "title"],
        "sort[]": "downloads desc",
        "rows": str(min(15, limit * 2 + 4)),
        "page": "1",
        "output": "json",
    }
    results: List[Dict[str, str]] = []
    try:
        r = requests.get(search_url, params=params, headers=headers, timeout=20)
        if r.status_code != 200:
            print(f"[Archive] HTTP {r.status_code} for '{query}'")
            return []
        docs = r.json().get("response", {}).get("docs", [])
        for doc in docs:
            if len(results) >= limit:
                break
            ident = doc.get("identifier", "")
            if not ident:
                continue
            try:
                mr = requests.get(f"https://archive.org/metadata/{ident}/files", headers=headers, timeout=15)
                if mr.status_code != 200:
                    continue
                files = mr.json().get("result", [])
                chosen_name = None
                for f_item in files:
                    fname = str(f_item.get("name", ""))
                    fsize = int(f_item.get("size") or 0)
                    if fname.lower().endswith(".mp4") and 250_000 <= fsize <= 85_000_000:
                        chosen_name = fname
                        break
                if chosen_name:
                    from urllib.parse import quote
                    dl_url = f"https://archive.org/download/{ident}/{quote(chosen_name)}"
                    results.append({"title": doc.get("title", ident), "url": dl_url, "source": "archive_org"})
                time.sleep(0.25)
            except Exception:
                continue
    except Exception as exc:
        print(f"[Archive] Error for '{query}': {exc}")

    print(f"[Archive] Found {len(results)} video candidates for '{query}'")
    return results[:limit]


def _fetch_nasa_videos(query: str, limit: int = 5) -> List[Dict[str, str]]:
    """Zero-key NASA Media Library HD MP4 search (great for space/earth/science/tech/storm/ocean)."""
    headers = {"User-Agent": WIKI_USER_AGENT}
    results: List[Dict[str, str]] = []
    try:
        r = requests.get(
            "https://images-api.nasa.gov/search",
            params={"q": query, "media_type": "video", "page_size": str(min(12, limit * 2))},
            headers=headers,
            timeout=20,
        )
        if r.status_code != 200:
            return []
        items = r.json().get("collection", {}).get("items", [])
        for item in items:
            if len(results) >= limit:
                break
            href = item.get("href", "")
            if not href:
                continue
            try:
                ar = requests.get(href, headers=headers, timeout=15)
                if ar.status_code != 200:
                    continue
                assets = ar.json()
                mp4_url = next((a for a in assets if isinstance(a, str) and a.lower().endswith("~medium.mp4")), None)
                if not mp4_url:
                    mp4_url = next((a for a in assets if isinstance(a, str) and a.lower().endswith(".mp4")), None)
                if mp4_url:
                    title = ((item.get("data") or [{}])[0]).get("title", "nasa_clip")
                    results.append({"title": title, "url": mp4_url, "source": "nasa"})
            except Exception:
                continue
    except Exception as exc:
        print(f"[NASA] Error for '{query}': {exc}")

    if results:
        print(f"[NASA] Found {len(results)} video candidates for '{query}'")
    return results[:limit]


def _fetch_pixabay_videos(query: str, limit: int = 8) -> List[Dict[str, str]]:
    key = (os.environ.get("PIXABAY_API_KEY") or "").strip()
    if not key:
        return []
    try:
        r = requests.get(
            "https://pixabay.com/api/videos/",
            params={"key": key, "q": query, "per_page": limit, "safesearch": "true"},
            timeout=20,
        )
        if r.status_code != 200:
            print(f"[Pixabay] HTTP {r.status_code} for '{query}'")
            return []
        out = []
        for hit in r.json().get("hits", []):
            vids = hit.get("videos", {})
            chosen = vids.get("large") or vids.get("medium") or vids.get("small") or {}
            if chosen.get("url"):
                out.append({"title": str(hit.get("id", "")), "url": chosen["url"], "source": "pixabay"})
        return out
    except Exception as exc:
        print(f"[Pixabay] Error for '{query}': {exc}")
        return []


def _transcode_vertical_loop(src_url: str, dest_mp4: Path, duration: int = 8) -> bool:
    """Download source video with RFC-compliant User-Agent and transcode to crisp 1080x1920 vertical loop."""
    with tempfile.TemporaryDirectory() as td:
        raw_file = Path(td) / "raw_video"
        try:
            headers = {"User-Agent": WIKI_USER_AGENT}
            max_bytes = 95 * 1024 * 1024
            downloaded = 0
            with requests.get(src_url, headers=headers, stream=True, timeout=60) as resp:
                if resp.status_code != 200:
                    print(f"[Transcode] Download HTTP {resp.status_code}: {src_url[:90]}")
                    return False
                with open(raw_file, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=131072):
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)
                            if downloaded > max_bytes:
                                print(f"[Transcode] Skipped >95MB file: {src_url[:80]}")
                                return False
            if downloaded < 50_000:
                print(f"[Transcode] File too small ({downloaded}B): {src_url[:80]}")
                return False
        except Exception as exc:
            print(f"[Transcode] Download error ({src_url[:80]}): {exc}")
            return False

        dest_mp4.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            "ffmpeg", "-y", "-i", str(raw_file),
            "-t", str(duration),
            "-vf", "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p",
            "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-movflags", "+faststart",
            str(dest_mp4),
        ]
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        if res.returncode != 0 or not dest_mp4.exists() or dest_mp4.stat().st_size <= 80_000:
            err_tail = (res.stderr or "").strip().splitlines()[-1:]
            print(f"[Transcode] FFmpeg failed (rc={res.returncode}): {err_tail}")
            return False
        return True


def _fetch_pexels_videos(query: str, limit: int = 8) -> List[Dict[str, str]]:
    """Optional Pexels vertical HD video search if PEXELS_API_KEY is configured."""
    key = os.environ.get("PEXELS_API_KEY", "").strip()
    if not key:
        return []
    try:
        r = requests.get(
            "https://api.pexels.com/videos/search",
            headers={"Authorization": key},
            params={"query": query, "orientation": "portrait", "per_page": min(limit, 15)},
            timeout=25,
        )
        if r.status_code != 200:
            print(f"[Pexels] HTTP {r.status_code} for '{query}'")
            return []
        out = []
        for v in (r.json().get("videos") or []):
            files = v.get("video_files") or []
            best = None
            for vf in files:
                if vf.get("file_type") == "video/mp4" and int(vf.get("width") or 0) >= 720:
                    best = vf.get("link")
                    break
            if not best and files:
                best = files[0].get("link")
            if best:
                out.append({"url": best, "title": f"pexels_{v.get('id')}", "source": "pexels"})
        return out[:limit]
    except Exception as exc:
        print(f"[Pexels] Error for '{query}': {exc}")
        return []


def seed_broll_library(vault: StudioVault, target_count: int = 60, commit_every: int = 15) -> int:
    added = 0
    since_commit = 0
    per_topic = max(4, (target_count + len(BROLL_TOPICS) - 1) // len(BROLL_TOPICS))
    for query, tags in BROLL_TOPICS:
        if added >= target_count:
            break
        slug = query.replace(" ", "_")
        candidates = _fetch_pexels_videos(query, limit=per_topic + 2)
        if len(candidates) < per_topic:
            candidates.extend(_fetch_pixabay_videos(query, limit=per_topic + 2))
        if len(candidates) < per_topic:
            candidates.extend(_fetch_wikimedia_videos(query, limit=per_topic + 4))
        if len(candidates) < per_topic:
            candidates.extend(_fetch_archive_videos(query, limit=per_topic + 2))
        if len(candidates) < per_topic and any(
            k in query.lower() for k in ("space", "earth", "nasa", "rocket", "solar", "ocean", "storm", "volcano", "snow", "airplane", "wind")
        ):
            candidates.extend(_fetch_nasa_videos(query, limit=per_topic))

        topic_count = 0
        for idx, cand in enumerate(candidates):
            if topic_count >= per_topic or added >= target_count:
                break
            entry_id = f"shared_broll_{slug}_{idx}"
            if vault.has_entry("shared", "broll", entry_id):
                topic_count += 1
                continue
            rel_path = f"shared/broll/{slug}_{idx}.mp4"
            dest = vault.staging_dir / rel_path
            if _transcode_vertical_loop(cand["url"], dest, duration=8):
                vault.register_entry("shared", "broll", {
                    "id": entry_id,
                    "path": rel_path,
                    "tags": tags,
                    "duration": 8.0,
                    "size_bytes": dest.stat().st_size,
                    "source": cand.get("source", "cc0_public"),
                })
                added += 1
                since_commit += 1
                topic_count += 1
                print(f"[Seeder] +B-Roll {rel_path} ({dest.stat().st_size // 1024} KB, src={cand.get('source', 'cc0')})")
                if since_commit >= commit_every:
                    vault.save_manifest_local()
                    vault.flush_staging(commit_message=f"Vault Mega Checkpoint: +{since_commit} HD B-roll clips")
                    since_commit = 0
    return added


def main():
    parser = argparse.ArgumentParser(description="AIRA Studio OS v12.0 Mega Vault Seeder")
    parser.add_argument("--mode", default="full", choices=["full", "mega", "sync_local", "bgs", "poses", "broll"])
    parser.add_argument("--bgs-per-brand", type=int, default=15)
    parser.add_argument("--broll-count", type=int, default=120)
    args = parser.parse_args()

    if args.mode == "mega":
        args.bgs_per_brand = max(args.bgs_per_brand, 15)
        args.broll_count = max(args.broll_count, 220)

    vault = StudioVault()
    if not vault.enabled:
        raise SystemExit("HF_TOKEN and HF_VAULT_REPO must be set to seed the Studio Vault.")

    vault.load_manifest(force_refresh=True)
    changes = 0

    if args.mode in ("full", "mega", "sync_local"):
        changes += seed_local_resources(vault)
    if args.mode in ("full", "mega", "bgs"):
        changes += seed_brand_backgrounds(vault, bgs_per_brand=args.bgs_per_brand)
    if args.mode in ("full", "mega", "poses"):
        changes += seed_emotion_poses(vault)
    if args.mode in ("full", "mega", "broll"):
        changes += seed_broll_library(vault, target_count=args.broll_count, commit_every=15)

    vault.save_manifest_local()
    m = vault.load_manifest()
    total_mb = m.get("total_bytes", 0) / (1024 * 1024)
    print(f"[Seeder] Manifest total: {m.get('total_files', 0)} files ({total_mb:.2f} MB)")

    if changes > 0 or not (vault.cache_dir / "vault_manifest.json").exists():
        ok = vault.flush_staging(commit_message=f"Vault Seeder v12 ({args.mode}): +{changes} assets")
        if not ok:
            raise SystemExit("Vault batch upload failed.")
    else:
        print("[Seeder] Vault already up to date for requested mode.")


if __name__ == "__main__":
    main()
