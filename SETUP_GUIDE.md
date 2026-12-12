# Reel Studio Agent v1 — Setup Guide (1–3 Year Hands-Free Autopilot)

## Phase 1: Core Engine + Google Drive + Mobile Studio (~45–60 min)

### 1. Create a Private GitHub Repo
1. Create a **Private** repo on GitHub (e.g., `reel-studio-agent`).
2. Upload all files from this zip into the repo root (`studio-config.json`, `psychology.md`, `requirements.txt`, `agents/`, `data/`, `.github/workflows/`, `studio/`).
3. Go to **Settings → Actions → General → Workflow permissions** and enable **Read and write permissions**.

### 2. Add Phase 1 GitHub Secrets (`Settings → Secrets and variables → Actions`)
- `GEMINI_API_KEY` — Free Gemini API key from Google AI Studio (`aistudio.google.com`).
- `CF_ACCOUNT_ID` & `CF_API_TOKEN` — From Cloudflare Dashboard → Workers AI (Free 10,000 neurons/day).
- `HF_API_TOKEN` *(optional fallback)* — Free Hugging Face read token.
- `GOOGLE_SERVICE_ACCOUNT_JSON` — Full JSON of a Google Cloud Service Account (never expires!).
- `DRIVE_FOLDER_DEFAULT` (and optional `DRIVE_FOLDER_BRAND_1` ... `BRAND_6`) — Google Drive folder ID(s) shared with your Service Account email as **Editor**.

### 3. Deploy Mobile Studio Admin Panel (`studio/index.html`)
1. Deploy the `studio/` folder to a **new Cloudflare Pages project** (do NOT touch Butterfly's project or Worker v2.5).
2. Open your Studio URL on your phone, tap **Connect**, and enter:
   - GitHub Repo (`username/reel-studio-agent`)
   - GitHub Fine-Grained Personal Access Token (with `Contents: Read & Write` + `Actions: Read & Write` on this repo only)
   - Gemini API Key (optional — powers the **Agent Boardroom Meeting Room**)
3. Tap **⚡ Generate 1 Reel Now** on Brand 1 — within ~3 minutes your first 1080×1920 `.mp4` Reel + caption will appear in Google Drive!

---

## Phase 2: IG + FB Reels + YouTube Shorts Auto-Upload (~1.5–2 hrs)
Add these secrets whenever you are ready to flip platform switches ON in Studio Admin Panel:
- `META_SYSTEM_USER_TOKEN` — Non-expiring Meta Business Portfolio System User Token (permissions: `instagram_basic`, `instagram_content_publish`, `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`).
- `BRAND_1_IG_USER_ID`, `BRAND_1_FB_PAGE_ID` (repeat for `BRAND_2` ... `BRAND_6`).
- `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_API_KEY`, and `BRAND_1_YT_REFRESH_TOKEN` ... `BRAND_6_YT_REFRESH_TOKEN` (from Google Cloud Console → YouTube Data API v3).
- *(Optional)* `TELEGRAM_BOT_TOKEN` & `TELEGRAM_CHAT_ID` for Agent 3 Watchdog failure alerts.
