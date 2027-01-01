"""Self-audit suite for AIRA Studio OS v37.0 — Butterfly Ad Studio Add-on."""
from __future__ import annotations

import json
import py_compile
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
AD_DIR = REPO_ROOT / "ad_studio"
WF_PATH = REPO_ROOT / ".github" / "workflows" / "butterfly_ad_studio.yml"


def main() -> int:
    failures: list[str] = []

    # 1. Compile all Python files in ad_studio/
    py_files = sorted(AD_DIR.rglob("*.py"))
    assert py_files, "No Python files found in ad_studio/"
    for pf in py_files:
        try:
            py_compile.compile(str(pf), doraise=True)
        except Exception as exc:
            failures.append(f"py_compile failed for {pf.name}: {exc}")

    # 2. Validate workflow YAML & ensure manual-only (no cron, no push trigger)
    wf = yaml.safe_load(WF_PATH.read_text(encoding="utf-8"))
    on_block = wf.get("on", wf.get(True, {}))
    if not isinstance(on_block, dict) or "workflow_dispatch" not in on_block:
        failures.append("butterfly_ad_studio.yml missing workflow_dispatch trigger")
    if "schedule" in on_block or "push" in on_block:
        failures.append("butterfly_ad_studio.yml must be manual-only (no schedule/push)")

    inputs = on_block["workflow_dispatch"]["inputs"]
    for req_input in ("drive_source", "mode", "remove_background", "auto_cut_pauses", "cta_keyword"):
        if req_input not in inputs:
            failures.append(f"Missing workflow input: {req_input}")

    # Verify zero unknown secrets introduced
    wf_text = WF_PATH.read_text(encoding="utf-8")
    if "GDRIVE_" in wf_text:
        failures.append("Workflow references non-existent GDRIVE_* secret instead of DRIVE_*")

    # 3. Validate Remotion package.json, tsconfig.json, and all 3 compositions exist
    pkg = json.loads((AD_DIR / "remotion" / "package.json").read_text(encoding="utf-8"))
    for dep in ("remotion", "@remotion/cli", "@remotion/transitions", "react", "react-dom"):
        if dep not in pkg.get("dependencies", {}):
            failures.append(f"Missing Remotion dependency: {dep}")

    for rel in [
        "remotion/tsconfig.json",
        "remotion/remotion.config.ts",
        "remotion/src/index.ts",
        "remotion/src/Root.tsx",
        "remotion/src/types.ts",
        "remotion/src/components/StudioOverlays.tsx",
        "remotion/src/compositions/FounderWhiteAd.tsx",
        "remotion/src/compositions/SisterReelAd.tsx",
        "remotion/src/compositions/AppleFacelessAd.tsx",
    ]:
        p = AD_DIR / rel
        if not p.exists() or p.stat().st_size < 60:
            failures.append(f"Missing or empty Remotion file: {rel}")

    # 4. Unit-test Drive ID parser & scene planner
    sys.path.insert(0, str(REPO_ROOT))
    from ad_studio.audio_engine import build_scene_plan
    from ad_studio.drive_io import extract_drive_file_id

    assert extract_drive_file_id("founder_hd.mp4") == "1h20oupIoErWoor40wER7o59ilPsOSVB8"
    assert extract_drive_file_id("https://drive.google.com/file/d/1h20oupIoErWoor40wER7o59ilPsOSVB8/view?usp=sharing") == "1h20oupIoErWoor40wER7o59ilPsOSVB8"
    assert extract_drive_file_id("1b_rClY0NsyjklbjcYGJ5SbHAW4FeVexq") == "1b_rClY0NsyjklbjcYGJ5SbHAW4FeVexq"
    assert extract_drive_file_id("random_video.mp4") is None

    sample_words = [
        {"word": "Class", "start": 0.2, "end": 0.5},
        {"word": "99%", "start": 0.6, "end": 1.0},
        {"word": "students", "start": 1.1, "end": 1.6},
        {"word": "Butterfly", "start": 9.4, "end": 10.1},
        {"word": "free", "start": 14.0, "end": 14.5},
    ]
    plan = build_scene_plan(24.0, sample_words, "founder_white", "Butterfly")
    assert plan["beats"]["showcaseStartSec"] == 9.15, f"Unexpected showcaseStartSec: {plan['beats']}"
    assert len(plan["captions"]) >= 2, "Expected >= 2 caption chunks"
    assert plan["ctaKeyword"] == "Butterfly"

    if failures:
        print("AD STUDIO v37.0 AUDIT FAILED:")
        for f in failures:
            print("  -", f)
        return 1

    print(f"AD STUDIO v37.0 AUDIT PASSED ({len(py_files)} Python files, workflow YAML, Remotion project, unit tests OK)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
