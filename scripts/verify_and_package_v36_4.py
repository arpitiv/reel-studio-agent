#!/usr/bin/env python3
"""6-Phase Verification, Live Frame-Render Gate, Audit & ZIP Packager for AIRA Studio OS v36.4."""
import json
import py_compile
import subprocess
import sys
import types
import zipfile
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "agents"))

# Sandbox-only stubs for packages installed via requirements.txt on GitHub Actions
def _ensure_stub(mod_name: str, attrs=None):
    try:
        __import__(mod_name)
        return
    except ImportError:
        pass
    parts = mod_name.split(".")
    for i in range(1, len(parts) + 1):
        sub = ".".join(parts[:i])
        if sub not in sys.modules:
            m = types.ModuleType(sub)
            sys.modules[sub] = m
            if i > 1:
                setattr(sys.modules[".".join(parts[:i - 1])], parts[i - 1], m)
    if attrs:
        for k, v in attrs.items():
            setattr(sys.modules[mod_name], k, v)


_ensure_stub("gtts", {"gTTS": object})
_ensure_stub("edge_tts", {"Communicate": object})
_ensure_stub("mutagen.mp3", {"MP3": object})
_ensure_stub("google.oauth2.service_account", {"Credentials": object})
_ensure_stub("google.oauth2.credentials", {"Credentials": object})
_ensure_stub("google.auth.transport.requests", {"Request": object})
_ensure_stub("googleapiclient.discovery", {"build": lambda *a, **k: None})
_ensure_stub("googleapiclient.http", {"MediaFileUpload": object, "MediaInMemoryUpload": object})
_ensure_stub("huggingface_hub", {"HfApi": object})


def main() -> int:
    print("=== PHASE 1: SYNTAX (PY / JSON / YAML) ===")
    py_files = sorted(p for p in ROOT.rglob("*.py") if "__pycache__" not in str(p))
    for p in py_files:
        py_compile.compile(str(p), doraise=True)
    print(f"[PASS] {len(py_files)}/{len(py_files)} Python files compiled")

    json_files = sorted(
        p for p in ROOT.rglob("*.json")
        if "__pycache__" not in str(p) and "node_modules" not in str(p)
    )
    for p in json_files:
        json.loads(p.read_text(encoding="utf-8"))
    print(f"[PASS] {len(json_files)}/{len(json_files)} JSON files parsed")

    yml_files = sorted((ROOT / ".github/workflows").glob("*.yml"))
    for p in yml_files:
        yaml.safe_load(p.read_text(encoding="utf-8"))
    print(f"[PASS] {len(yml_files)}/{len(yml_files)} YAML workflows parsed")

    print("\n=== PHASE 2: LIVE IMPORT SMOKE TEST (13 CORE MODULES) ===")
    mods = [
        "agents.agent1_creator",
        "agents.video_producer",
        "agents.story_room",
        "agents.kage_mascot_engine",
        "agents.challenge_engine",
        "agents.council_boardroom",
        "agents.auto_healer",
        "agents.hunter_butterfly_leads",
        "agents.publishers",
        "agents.agent2_analyst",
        "agents.monetizer_funnel",
        "anime_engine.compositor",
        "anime_engine.vfx_engine",
    ]
    for m in mods:
        __import__(m)
    print(f"[PASS] {len(mods)}/{len(mods)} core modules imported")

    print("\n=== PHASE 3: REAL RUNTIME FRAME-RENDER TEST (ANIME VFX + KAGE MASCOT) ===")
    from anime_engine import compositor as ac
    from anime_engine.vfx_engine import (
        apply_bw_manga_impact_frame,
        overlay_cinematic_rain,
        overlay_lightning_bolt,
        overlay_sword_slash_and_sparks,
    )

    arr = np.full((1920, 1080, 3), 24, dtype=np.uint8)
    clean_im = Image.fromarray(arr)
    im1 = apply_bw_manga_impact_frame(clean_im, invert=False)
    im2 = overlay_sword_slash_and_sparks(clean_im, 2, (255, 80, 120), seed=42)
    im3 = overlay_lightning_bolt(clean_im, seed=19, accent_rgb=(80, 200, 255))
    im4 = overlay_cinematic_rain(clean_im, 5, intensity=0.35)
    assert im1.size == (1080, 1920) and im2.size == (1080, 1920)
    assert im3.size == (1080, 1920) and im4.size == (1080, 1920)
    im5 = ac.draw_overlay(
        im4, "Test Hindi Subtitle", "KAEL", "KURO CHAAL",
        (255, 80, 120), {"A": (255, 200, 60), "B": (120, 220, 255)}, "KAEL",
    )
    assert im5.size == (1080, 1920)
    mascot_webps = sorted((ROOT / "assets/kage_mascot").glob("*.webp"))
    assert len(mascot_webps) == 8, f"Expected 8 mascot poses, got {len(mascot_webps)}"
    for wp in mascot_webps:
        with Image.open(wp) as mi:
            assert mi.mode in ("RGBA", "RGB")
    print(f"[PASS] Anime VFX + draw_overlay + {len(mascot_webps)} Kage Mascot poses verified")

    print("\n=== PHASE 4: LIVE DRY-RUNS (AUTO-HEALER + HUNTER + COUNCIL) ===")
    for script in [
        "agents/auto_healer.py",
        "agents/hunter_butterfly_leads.py",
        "agents/council_boardroom.py",
    ]:
        p = subprocess.run([sys.executable, str(ROOT / script), "--dry-run"], capture_output=True, text=True, timeout=60)
        assert p.returncode == 0, f"FAILED {script}: {p.stdout} {p.stderr}"
        tail = p.stdout.strip().splitlines()[-1][:140] if p.stdout.strip() else "OK"
        print(f"[PASS] {script} --dry-run -> {tail}")

    print("\n=== PHASE 5: 24/24 REGRESSION AUDIT ===")
    aud = subprocess.run([sys.executable, str(ROOT / "scripts/audit_v34_finale.py")], capture_output=True, text=True, timeout=60)
    print("\n".join(aud.stdout.strip().splitlines()[-3:]))
    assert aud.returncode == 0, f"Audit failed: {aud.stdout} {aud.stderr}"

    print("\n=== PHASE 6: PACKAGE ZIP + INTEGRITY CHECK ===")
    out_zip = Path("/working_dir/c_268ef153281635e8/artifacts/file_generation/ttl=63d/output/aira_studio_os_v36_4_jee_freeze_finale.zip")
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    skip_dirs = {"__pycache__", ".git", ".venv", "node_modules"}
    count = 0
    with zipfile.ZipFile(out_zip, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(ROOT.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(ROOT)
            if any(part in skip_dirs for part in rel.parts):
                continue
            if rel.suffix in (".pyc", ".pyo", ".tmp") or rel.name.startswith("butterfly_lab"):
                continue
            zf.write(p, rel.as_posix())
            count += 1
    with zipfile.ZipFile(out_zip, "r") as zf:
        assert zf.testzip() is None
    sz_mb = out_zip.stat().st_size / (1024 * 1024)
    assert sz_mb < 8.0, f"ZIP too large: {sz_mb:.2f} MB"
    print(f"[PASS] Packaged {out_zip.name}: {count} files, {sz_mb:.2f} MB, testzip=CLEAN")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
