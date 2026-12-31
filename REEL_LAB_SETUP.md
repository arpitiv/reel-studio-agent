# Butterfly Lab v2.0 Renderer (`reel-studio-agent`) — One-Time Setup

## 1. Push into `arpitiv/reel-studio-agent` (Termux)
```bash
cd ~/reel-studio-agent && unzip -o "$HOME/storage/downloads/butterfly_lab_reel_studio_pack.zip" -d ~/reel-studio-agent && git add butterfly_lab_renderer.py lab_feed/ .github/workflows/butterfly_lab_renderer.yml REEL_LAB_SETUP.md && git commit -m "feat: add Butterfly Lab 136-chapter 3D + Female AIRA renderer" && git pull --rebase origin main && git push
```

## 2. Optional: Pause Old Reels Cron
In GitHub → `reel-studio-agent` → **Actions**, click your old reels workflow → `⋯` → **Disable workflow** (so 100% of Cloudflare's 10,000 neurons/day free tier goes cleanly to Butterfly's 3D Flux art!).

## 3. Run 1 Test Batch Tonight
In GitHub → **Actions → Butterfly Lab 136-Chapter Renderer (AIRA) → Run workflow** (`chapter_id: m01_2`, `count: 1`).
Within ~30 seconds, Module 1 · Chapter 2 will appear live inside Butterfly App `v141.1` with 3D Flux art + Female AIRA auto-play voice (India + Global)!
After that, daily 8:00 AM IST cron renders **5 chapters/day** → all **136 chapters live in ~27 days** at ₹0/month.
