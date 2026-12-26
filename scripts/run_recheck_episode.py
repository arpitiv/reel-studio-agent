"""CLI runner: AIRA Studio OS v26.1 — True Full Episode Re-render (Fresh 2D Manga Images + Synced Voice + Kaliyuga MP4)."""
import os
import sys
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from anime_engine.bridge import rerender_specific_episode
from anime_engine.key_pool import send_telegram_message


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season-id", required=True)
    ap.add_argument("--ep", type=int, required=True)
    ap.add_argument("--feedback", default="")
    args = ap.parse_args()

    res = rerender_specific_episode(args.season_id, args.ep, args.feedback)
    print(
        f"[Re-render v26.1] COMPLETE {args.season_id} EP {args.ep:02d}: "
        f"{res.get('title')} | {res.get('real_panels_count')}/{res.get('panels_count')} real panels | "
        f"{res.get('short_duration_s')}s | {res.get('short_9x16_url')}"
    )
    send_telegram_message(
        f"Re-render Complete (v26.1 Kaliyuga) — {args.season_id} EP {args.ep:02d}\n"
        f"Title: {res.get('title')}\n"
        f"Panels: {res.get('real_panels_count')}/{res.get('panels_count')} fresh 2D manga panels\n"
        f"Duration: {res.get('short_duration_s')}s\n"
        f"Watch: {res.get('short_9x16_url') or 'Updated in Studio Catalog'}"
    )


if __name__ == "__main__":
    main()
