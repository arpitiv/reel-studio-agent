"""CLI runner: Manual AI Recheck for a single episode beat."""
import os
import sys
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from anime_engine.showrunner import recheck_single_episode
from anime_engine.key_pool import send_telegram_message


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--season-id", required=True)
    ap.add_argument("--ep", type=int, required=True)
    ap.add_argument("--feedback", default="")
    args = ap.parse_args()

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(root, "data")
    updated = recheck_single_episode(args.season_id, args.ep, args.feedback, data_dir)
    print(f"[Recheck] Updated {args.season_id} EP {args.ep}: {updated.get('title')}")
    send_telegram_message(
        f"🔄 AI Recheck Complete — {args.season_id} EP {args.ep:02d}\n"
        f"Title: {updated.get('title')}\n"
        f"New Twist Cut: {updated.get('cliffhanger_cut')}"
    )


if __name__ == "__main__":
    main()
