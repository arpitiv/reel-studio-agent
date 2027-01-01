"""Live mobile screenshot capture of Butterfly (https://butterfly-markets.pages.dev) via Playwright."""
from __future__ import annotations

from pathlib import Path
from typing import List

import cv2
import numpy as np

BUTTERFLY_URL = "https://butterfly-markets.pages.dev"


def _make_fallback_screen(path: Path, title: str, subtitle: str, badge: str) -> None:
    """Clean white/emerald fallback card if Playwright cannot reach the live URL."""
    img = np.full((1688, 780, 3), 255, dtype=np.uint8)
    # Soft slate header bar
    cv2.rectangle(img, (0, 0), (780, 150), (248, 250, 252), -1)
    cv2.rectangle(img, (48, 210), (732, 620), (241, 245, 249), -1)
    cv2.rectangle(img, (48, 670), (732, 1080), (236, 253, 245), -1)
    cv2.putText(img, "BUTTERFLY", (56, 98), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (15, 23, 42), 4, cv2.LINE_AA)
    cv2.putText(img, badge, (56, 300), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (5, 150, 105), 3, cv2.LINE_AA)
    cv2.putText(img, title[:26], (56, 405), cv2.FONT_HERSHEY_SIMPLEX, 1.35, (15, 23, 42), 3, cv2.LINE_AA)
    cv2.putText(img, subtitle[:34], (56, 480), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (71, 85, 105), 2, cv2.LINE_AA)
    cv2.putText(img, "butterfly-markets.pages.dev", (56, 1580), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (100, 116, 139), 2, cv2.LINE_AA)
    cv2.imwrite(str(path), img)


def capture_butterfly_screens(output_dir: Path, url: str = BUTTERFLY_URL) -> List[str]:
    """Capture 3 live mobile UI screens (390x844 @ 2x) from Butterfly web app."""
    output_dir.mkdir(parents=True, exist_ok=True)
    filenames = ["butterfly_screen_1.png", "butterfly_screen_2.png", "butterfly_screen_3.png"]
    paths = [output_dir / name for name in filenames]

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={"width": 390, "height": 844},
                device_scale_factor=2,
                is_mobile=True,
                has_touch=True,
            )
            page = context.new_page()
            page.set_default_timeout(25000)

            print(f"[AD_STUDIO UI] Opening {url} in mobile Chromium (390x844 @2x)...")
            page.goto(url, wait_until="networkidle")
            page.wait_for_timeout(1800)
            page.screenshot(path=str(paths[0]), full_page=False)

            # Scroll smoothly to capture Academy / Modules section
            page.evaluate("window.scrollBy(0, 620)")
            page.wait_for_timeout(900)
            page.screenshot(path=str(paths[1]), full_page=False)

            # Try clicking Learn / Replay / Academy tab if present, else scroll further
            clicked = False
            for label in ["Learn", "Replay", "Academy", "Modules", "Start"]:
                try:
                    btn = page.get_by_text(label, exact=False).first
                    if btn.is_visible(timeout=1200):
                        btn.click(timeout=2000)
                        page.wait_for_timeout(1400)
                        clicked = True
                        break
                except Exception:
                    continue
            if not clicked:
                page.evaluate("window.scrollBy(0, 700)")
                page.wait_for_timeout(800)
            page.screenshot(path=str(paths[2]), full_page=False)

            browser.close()
            print("[AD_STUDIO UI] Captured 3 live Butterfly mobile screens successfully.")
            return filenames
    except Exception as exc:
        print(f"[AD_STUDIO UI] Playwright live capture fallback ({exc}); generating clean UI cards.")
        _make_fallback_screen(paths[0], "17 Modules - 136 Chapters", "Zero to Institutional Finance", "FREE ACADEMY")
        _make_fallback_screen(paths[1], "Market Replay Lab", "Practice Real Charts Risk-Free", "LIVE SIMULATOR")
        _make_fallback_screen(paths[2], "Market Detective", "Spot Traps & Fakeouts Fast", "PRO SKILL")
        return filenames
