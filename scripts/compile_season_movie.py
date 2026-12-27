"""CLI runner: One-Tap 10-Episode 16:9 YouTube Season Movie Compiler."""
import os
import sys
import json
import argparse
import tempfile
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from anime_engine.movie_compiler import compile_season_movie
from anime_engine.categories import CATEGORIES


def _download_if_url(url: str, dst: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "AIRA-Studio-OS/27.1"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dst, "wb") as f:
        f.write(resp.read())
    return dst


def main():
    ap = argparse.ArgumentParser(description="Compile a Season's 16:9 episodes into a single 10-min YouTube Movie.")
    ap.add_argument("--season-id", required=True)
    ap.add_argument("--out", default="", help="Output MP4 path (default: data/seasons/<season_id>/<season_id>_FULL_MOVIE_16x9.mp4)")
    ap.add_argument("--no-chapter-cards", action="store_true")
    args = ap.parse_args()

    root = Path(__file__).resolve().parent.parent
    season_dir = root / "data" / "seasons" / args.season_id
    bible_path = season_dir / "season_bible.json"
    if not bible_path.exists():
        raise FileNotFoundError(f"Season bible not found: {bible_path}")

    bible = json.loads(bible_path.read_text(encoding="utf-8"))
    season_title = bible.get("title") or args.season_id
    cat = CATEGORIES.get(bible.get("category", "action_romance"), CATEGORIES["action_romance"])
    accent_rgb = tuple(cat.get("accent_rgb", [255, 196, 54]))

    episodes = bible.get("episodes", [])
    ep_titles = [e.get("title") or f"Episode {int(e.get('ep', i + 1)):02d}" for i, e in enumerate(episodes)]

    # Locate local 16:9 episode files or download from data/catalog.json (with legacy anime_catalog.json fallback)
    url_map = {}
    for cpath in (root / "data" / "catalog.json", root / "data" / "anime_catalog.json"):
        if not cpath.exists():
            continue
        try:
            cat_doc = json.loads(cpath.read_text(encoding="utf-8"))
            # Primary schema: {"seasons": {season_id: {"episodes": [...]}}}
            s_obj = (cat_doc.get("seasons") or {}).get(args.season_id) or {}
            for item in s_obj.get("episodes", []):
                if item.get("movie_16x9_url"):
                    url_map[int(item["ep"])] = item["movie_16x9_url"]
            # Legacy flat schema fallback
            for item in cat_doc.get("episodes", []):
                if item.get("season_id") == args.season_id and item.get("movie_16x9_url"):
                    url_map[int(item["ep"])] = item["movie_16x9_url"]
        except Exception:
            pass

    out_mp4 = args.out or str(season_dir / f"{args.season_id}_FULL_MOVIE_16x9.mp4")

    with tempfile.TemporaryDirectory() as td:
        ep_files = []
        ep_titles_used = []
        total_eps = len(episodes) or 10
        for ep_num in range(1, total_eps + 1):
            local_candidates = [
                season_dir / f"{args.season_id}_ep{ep_num:02d}_16x9.mp4",
                season_dir / f"ep_{ep_num:02d}_16x9.mp4",
            ]
            found = next((str(p) for p in local_candidates if p.exists()), None)
            if not found and ep_num in url_map:
                dst = os.path.join(td, f"ep_{ep_num:02d}_16x9.mp4")
                print(f"[Movie] Downloading EP {ep_num:02d} 16:9 cut...")
                found = _download_if_url(url_map[ep_num], dst)
            if found:
                ep_files.append(found)
                ep_titles_used.append(ep_titles[ep_num - 1] if ep_num - 1 < len(ep_titles) else f"Episode {ep_num:02d}")
            else:
                print(f"[Movie] Skipping EP {ep_num:02d} (16:9 file not found yet)")

        meta = compile_season_movie(
            season_title=season_title,
            episode_paths=ep_files,
            out_movie_mp4=out_mp4,
            episode_titles=ep_titles_used,
            accent_rgb=accent_rgb,
            include_chapter_cards=not args.no_chapter_cards,
        )
        print(json.dumps(meta, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
