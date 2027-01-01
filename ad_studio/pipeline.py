"""AIRA Studio OS v37.0 — End-to-End Butterfly Ad Studio Pipeline.

Stages:
  1. Pull raw video from Google Drive (unlimited size)
  2. Auto-cut dead air (auto-editor) + DeepFilterNet3 podcast mastering
  3. Whisper word timestamps + smart scene cue JSON
  4. RobustVideoMatting ONNX Pure White Studio cyclorama (or clean grade)
  5. Playwright live mobile captures of https://butterfly-markets.pages.dev
  6. Remotion 1080x1920 @ 30fps render with real studio SFX & BGM
  7. Upload final Full-HD MP4 to Google Drive + Telegram alert
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import shutil
import subprocess
import sys
from pathlib import Path

from ad_studio.audio_engine import (
    build_scene_plan,
    enhance_podcast_audio,
    get_video_duration,
    save_json,
    transcribe_word_timestamps,
    trim_dead_air,
)
from ad_studio.capture_butterfly import capture_butterfly_screens
from ad_studio.drive_io import (
    STUDIO_BACKUP_3_FOLDER_ID,
    download_source_video,
    notify_telegram,
    upload_rendered_ad,
)
from ad_studio.matte_engine import process_presenter_video

REPO_ROOT = Path(__file__).resolve().parent.parent
AD_STUDIO_DIR = Path(__file__).resolve().parent
REMOTION_DIR = AD_STUDIO_DIR / "remotion"
MODELS_DIR = AD_STUDIO_DIR / "models"

COMPOSITION_BY_MODE = {
    "founder_white": "FounderWhiteAd",
    "sister_reel": "SisterReelAd",
    "apple_faceless": "AppleFacelessAd",
}


def _str_to_bool(val: str) -> bool:
    return str(val).strip().lower() in {"1", "true", "yes", "y", "on"}


def _stage_studio_audio_assets(public_dir: Path) -> dict[str, str]:
    """Copy real WAV/MP3 SFX & BGM from repo assets/ into Remotion public/."""
    sfx_dst = public_dir / "audio"
    sfx_dst.mkdir(parents=True, exist_ok=True)
    mapping = {
        "whoosh": REPO_ROOT / "assets" / "sfx" / "whoosh.wav",
        "pop": REPO_ROOT / "assets" / "sfx" / "pop.wav",
        "chime": REPO_ROOT / "assets" / "sfx" / "chime.wav",
        "reveal": REPO_ROOT / "assets" / "sfx" / "reveal.wav",
        "bgm": REPO_ROOT / "assets" / "bgm" / "bgm_brand_4_paisa.mp3",
    }
    staged: dict[str, str] = {}
    for key, src in mapping.items():
        if src.exists():
            dst = sfx_dst / src.name
            shutil.copy2(src, dst)
            staged[key] = f"audio/{src.name}"
    return staged


def run_pipeline(
    drive_source: str,
    mode: str = "founder_white",
    remove_background: bool = True,
    auto_cut_pauses: bool = True,
    cta_keyword: str = "Butterfly",
    headline_override: str = "",
    output_dir: Path | None = None,
    skip_upload: bool = False,
) -> Path:
    if mode not in COMPOSITION_BY_MODE:
        raise ValueError(f"Unsupported mode '{mode}'. Choose from: {list(COMPOSITION_BY_MODE)}")

    work_dir = AD_STUDIO_DIR / "work"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    out_dir = output_dir or (AD_STUDIO_DIR / "output")
    out_dir.mkdir(parents=True, exist_ok=True)

    public_dir = REMOTION_DIR / "public"
    public_dir.mkdir(parents=True, exist_ok=True)

    # Stage 5 (early, runs in all modes): Live Butterfly mobile UI screenshots
    ui_screens = capture_butterfly_screens(public_dir / "screens")
    staged_screens = [f"screens/{name}" for name in ui_screens]
    staged_audio = _stage_studio_audio_assets(public_dir)

    video_public_rel = ""
    if mode == "apple_faceless" and not drive_source.strip():
        duration_sec = 22.0
        words = []
    else:
        # Stage 1: Pull raw video from Google Drive (no 10MB limit)
        raw_mp4 = download_source_video(drive_source, work_dir / "raw_input.mp4")

        # Stage 2: Cut dead air + DeepFilterNet3 podcast mastering
        trimmed_mp4 = trim_dead_air(raw_mp4, work_dir / "trimmed.mp4", enabled=auto_cut_pauses)
        mastered_wav = enhance_podcast_audio(trimmed_mp4, work_dir / "mastered_voice.wav", work_dir)
        duration_sec = get_video_duration(trimmed_mp4)

        # Stage 3: Whisper word-level timestamps
        words = transcribe_word_timestamps(mastered_wav, model_size="base")
        save_json(work_dir / "transcript_words.json", words)

        # Stage 4: RobustVideoMatting Pure White Studio (or studio grade)
        matted_mp4 = public_dir / "presenter_ready.mp4"
        process_presenter_video(
            input_mp4=trimmed_mp4,
            audio_wav=mastered_wav,
            output_mp4=matted_mp4,
            models_dir=MODELS_DIR,
            remove_background=remove_background,
        )
        video_public_rel = "presenter_ready.mp4"

    # Build scene cues & Remotion props
    scene_plan = build_scene_plan(
        duration_sec=duration_sec,
        words=words,
        mode=mode,
        cta_keyword=cta_keyword,
        headline_override=headline_override,
    )
    props = {
        **scene_plan,
        "presenterVideo": video_public_rel,
        "screens": staged_screens,
        "audioAssets": staged_audio,
        "removeBackground": remove_background,
    }
    props_path = work_dir / "ad_props.json"
    save_json(props_path, props)

    # Stage 6: Remotion 1080x1920 @ 30fps render
    stamp = dt.datetime.utcnow().strftime("%Y%m%d_%H%M%S")
    final_name = f"butterfly_ad_{mode}_{stamp}.mp4"
    final_mp4 = out_dir / final_name
    composition_id = COMPOSITION_BY_MODE[mode]

    remotion_cmd = [
        "npx",
        "remotion",
        "render",
        "src/index.ts",
        composition_id,
        str(final_mp4.resolve()),
        "--props",
        str(props_path.resolve()),
        "--codec=h264",
        "--pixel-format=yuv420p",
        "--crf=18",
        "--concurrency=2",
    ]
    print(f"[AD_STUDIO REMOTION] Rendering {composition_id} -> {final_mp4.name}")
    subprocess.run(remotion_cmd, cwd=str(REMOTION_DIR), check=True)

    # Stage 7: Upload to Google Drive + Telegram notification
    if not skip_upload:
        drive_res = upload_rendered_ad(final_mp4, final_name, folder_id=STUDIO_BACKUP_3_FOLDER_ID)
        print(f"[AD_STUDIO DELIVER] Drive upload result: {json.dumps(drive_res)}")
        drive_link = drive_res.get("link") or "(Saved in GitHub Actions Artifacts)"
        tg_msg = (
            f"🎬 <b>AIRA Ad Studio v37.0 — Ad Ready!</b>\n"
            f"• <b>Mode:</b> <code>{mode}</code>\n"
            f"• <b>File:</b> <code>{final_name}</code>\n"
            f"• <b>Duration:</b> {duration_sec:.1f}s (1080×1920 @ 30fps)\n"
            f"• <b>CTA:</b> {cta_keyword}\n"
            f"• <b>Google Drive:</b> {drive_link}"
        )
        tg_res = notify_telegram(tg_msg)
        print(f"[AD_STUDIO DELIVER] Telegram result: {json.dumps(tg_res)}")

    return final_mp4


def main() -> int:
    parser = argparse.ArgumentParser(description="AIRA Studio OS v37.0 — Butterfly Ad Studio")
    parser.add_argument("--drive-source", default="founder_hd.mp4", help="Drive filename, file ID, or share URL")
    parser.add_argument("--mode", default="founder_white", choices=list(COMPOSITION_BY_MODE))
    parser.add_argument("--remove-background", default="true")
    parser.add_argument("--auto-cut-pauses", default="true")
    parser.add_argument("--cta-keyword", default="Butterfly")
    parser.add_argument("--headline-override", default="")
    parser.add_argument("--skip-upload", action="store_true")
    args = parser.parse_args()

    final_path = run_pipeline(
        drive_source=args.drive_source,
        mode=args.mode,
        remove_background=_str_to_bool(args.remove_background),
        auto_cut_pauses=_str_to_bool(args.auto_cut_pauses),
        cta_keyword=args.cta_keyword,
        headline_override=args.headline_override,
        skip_upload=args.skip_upload,
    )
    print(f"[AD_STUDIO DONE] Rendered: {final_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
