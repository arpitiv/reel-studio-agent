import base64
import json
import os
import time
import requests
from google.oauth2 import service_account
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaInMemoryUpload



def _run_with_retry(fn, attempts: int = 3, base_delay: float = 3.0):
    last_exc = None
    for i in range(attempts):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            msg = str(exc).lower()
            # Do not retry hard auth/quota errors
            if any(k in msg for k in ("invalid_grant", "unauthorized", "storagequotaexceeded", "forbidden", "quotaexceeded")):
                raise
            if i < attempts - 1:
                time.sleep(base_delay * (2 ** i))
    raise last_exc

def _ensure_media_vault_branch(repo: str, headers: dict, branch: str = "media-vault") -> bool:
    r = requests.get(f"https://api.github.com/repos/{repo}/git/ref/heads/{branch}", headers=headers, timeout=20)
    if r.status_code == 200:
        return True
    main_ref = requests.get(f"https://api.github.com/repos/{repo}/git/ref/heads/main", headers=headers, timeout=20)
    if main_ref.status_code != 200:
        return False
    sha = main_ref.json()["object"]["sha"]
    cr = requests.post(
        f"https://api.github.com/repos/{repo}/git/refs",
        headers=headers,
        json={"ref": f"refs/heads/{branch}", "sha": sha},
        timeout=20,
    )
    return cr.status_code in (200, 201)


def upload_to_github_vault(mp4_path: str, caption_text: str, base_title: str, max_assets: int = 60) -> dict:
    """Uploads rendered Reel MP4 to BOTH:
    1) Private GitHub Release ('reels-vault') for direct browser download & 2GB capacity
    2) Dedicated 'media-vault' branch blob (returns blob_sha) for 100% CORS-free in-app streaming in AIRA Studio OS."""
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not token or not repo:
        return {"status": "skipped", "reason": "Missing GITHUB_TOKEN or GITHUB_REPOSITORY"}

    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    tag = "reels-vault"
    filename = f"{base_title}.mp4"
    mp4_bytes = open(mp4_path, "rb").read()

    # 1. Persistent Release Vault
    rel_resp = requests.get(f"https://api.github.com/repos/{repo}/releases/tags/{tag}", headers=headers, timeout=25)
    if rel_resp.status_code == 200:
        rel = rel_resp.json()
    else:
        create_resp = requests.post(
            f"https://api.github.com/repos/{repo}/releases",
            headers=headers,
            json={
                "tag_name": tag,
                "name": "AIRA Studio Reels Vault",
                "body": "Private storage for rendered Reels (managed automatically by Agent 1).",
                "prerelease": True,
                "draft": False,
            },
            timeout=25,
        )
        if create_resp.status_code not in (200, 201):
            return {"status": "error", "reason": f"Vault release create failed: {create_resp.text[:180]}"}
        rel = create_resp.json()

    import datetime as _dt
    existing_assets = rel.get("assets") or []
    cutoff_utc = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(hours=24)
    to_delete = []
    for a in existing_assets:
        cat = str(a.get("created_at") or "").replace("Z", "+00:00")
        try:
            if cat and _dt.datetime.fromisoformat(cat) < cutoff_utc:
                to_delete.append(a)
        except Exception:
            pass
    if len(existing_assets) - len(to_delete) >= max_assets:
        rem = [a for a in existing_assets if a not in to_delete]
        rem.sort(key=lambda a: a.get("created_at", ""))
        to_delete.extend(rem[: max(1, len(rem) - max_assets + 1)])
    for old in to_delete:
        try:
            requests.delete(
                f"https://api.github.com/repos/{repo}/releases/assets/{old['id']}",
                headers=headers,
                timeout=15,
            )
            old_name = old.get("name", "")
            if old_name:
                b_info = requests.get(
                    f"https://api.github.com/repos/{repo}/contents/reels/{old_name}?ref=media-vault",
                    headers=headers,
                    timeout=15,
                )
                if b_info.status_code == 200 and b_info.json().get("sha"):
                    requests.delete(
                        f"https://api.github.com/repos/{repo}/contents/reels/{old_name}",
                        headers=headers,
                        json={"message": f"vault: auto-expire >24h {old_name}", "sha": b_info.json()["sha"], "branch": "media-vault"},
                        timeout=15,
                    )
        except Exception:
            pass

    upload_url = rel["upload_url"].split("{")[0]
    up_resp = requests.post(
        f"{upload_url}?name={filename}",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"},
        data=mp4_bytes,
        timeout=180,
    )
    if up_resp.status_code not in (200, 201):
        return {"status": "error", "reason": f"Vault upload failed: {up_resp.text[:180]}"}
    asset = up_resp.json()

    # 2. CORS-free Blob copy on dedicated 'media-vault' branch (keeps main lightweight!)
    blob_sha = ""
    try:
        if len(mp4_bytes) <= 25 * 1024 * 1024 and _ensure_media_vault_branch(repo, headers, "media-vault"):
            put_r = requests.put(
                f"https://api.github.com/repos/{repo}/contents/reels/{filename}",
                headers=headers,
                json={
                    "message": f"vault: add {filename}",
                    "content": base64.b64encode(mp4_bytes).decode("ascii"),
                    "branch": "media-vault",
                },
                timeout=120,
            )
            if put_r.status_code in (200, 201):
                blob_sha = put_r.json().get("content", {}).get("sha", "")
    except Exception:
        pass

    return {
        "status": "ok",
        "asset_id": asset.get("id"),
        "blob_sha": blob_sha,
        "filename": filename,
        "asset_api_url": asset.get("url"),
        "download_url": asset.get("browser_download_url"),
        "size_bytes": asset.get("size", 0),
    }


def upload_to_drive(mp4_path: str, caption_text: str, base_title: str, folder_id: str) -> dict:
    """Uploads to Google Drive via personal OAuth Refresh Token (recommended — uses 15 GB Gmail quota)
    or Service Account (for Workspace Shared Drives). Never crashes the pipeline on SA quota error."""
    if not folder_id:
        return {"status": "skipped", "reason": "No Drive folder_id configured"}

    creds = None
    client_id = os.environ.get("DRIVE_CLIENT_ID", "").strip() or os.environ.get("YT_CLIENT_ID", "").strip()
    client_secret = os.environ.get("DRIVE_CLIENT_SECRET", "").strip() or os.environ.get("YT_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("DRIVE_REFRESH_TOKEN", "").strip()

    if client_id and client_secret and refresh_token:
        creds = Credentials(
            token=None,
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=client_id,
            client_secret=client_secret,
            scopes=["https://www.googleapis.com/auth/drive.file"],
        )
    else:
        sa_raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
        if not sa_raw:
            return {"status": "skipped", "reason": "Drive OAuth not configured (using Private GitHub Vault)"}
        try:
            sa_info = json.loads(sa_raw)
            creds = service_account.Credentials.from_service_account_info(
                sa_info, scopes=["https://www.googleapis.com/auth/drive.file"]
            )
        except Exception as exc:
            return {"status": "skipped", "reason": f"Invalid Service Account JSON: {str(exc)[:100]}"}

    try:
        service = build("drive", "v3", credentials=creds, cache_discovery=False)
        mp4_meta = {"name": f"{base_title}.mp4", "parents": [folder_id]}
        media = MediaFileUpload(mp4_path, mimetype="video/mp4", resumable=True)
        uploaded_vid = _run_with_retry(
            lambda: service.files().create(
                body=mp4_meta, media_body=media, fields="id, webViewLink", supportsAllDrives=True
            ).execute(),
            attempts=3,
            base_delay=3.0,
        )

        txt_meta = {"name": f"{base_title}_caption.txt", "parents": [folder_id]}
        txt_media = MediaInMemoryUpload(caption_text.encode("utf-8"), mimetype="text/plain")
        service.files().create(
            body=txt_meta, media_body=txt_media, fields="id", supportsAllDrives=True
        ).execute()

        return {
            "status": "ok",
            "file_id": uploaded_vid.get("id"),
            "link": uploaded_vid.get("webViewLink"),
        }
    except Exception as exc:
        msg = str(exc)
        if "storage quota" in msg.lower() or "storageQuotaExceeded" in msg:
            return {
                "status": "skipped",
                "reason": "Personal Gmail Drive blocks Service Account uploads; video saved safely in Private Vault. Add DRIVE_REFRESH_TOKEN for Drive copy.",
            }
        return {"status": "error", "reason": msg[:200]}


def upload_temp_github_release(mp4_path: str, tag_name: str) -> dict:
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not token or not repo:
        return {"status": "error", "reason": "Missing GITHUB_TOKEN or GITHUB_REPOSITORY"}

    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    rel_resp = requests.post(
        f"https://api.github.com/repos/{repo}/releases",
        headers=headers,
        json={"tag_name": tag_name, "name": tag_name, "prerelease": True, "draft": False},
        timeout=30,
    )
    if rel_resp.status_code not in (200, 201):
        return {"status": "error", "reason": f"Release create failed: {rel_resp.text[:200]}"}

    rel = rel_resp.json()
    upload_url = rel["upload_url"].split("{")[0]
    filename = os.path.basename(mp4_path)
    with open(mp4_path, "rb") as f:
        up_resp = requests.post(
            f"{upload_url}?name={filename}",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"},
            data=f.read(),
            timeout=120,
        )
    if up_resp.status_code not in (200, 201):
        return {"status": "error", "reason": f"Asset upload failed: {up_resp.text[:200]}"}

    asset = up_resp.json()
    return {
        "status": "ok",
        "release_id": rel["id"],
        "tag_name": tag_name,
        "download_url": asset["browser_download_url"],
    }


def delete_temp_github_release(release_id: int, tag_name: str):
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not token or not repo:
        return
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    try:
        requests.delete(f"https://api.github.com/repos/{repo}/releases/{release_id}", headers=headers, timeout=20)
        requests.delete(f"https://api.github.com/repos/{repo}/git/refs/tags/{tag_name}", headers=headers, timeout=20)
    except Exception:
        pass



def upload_temp_public_mp4(mp4_path: str) -> dict:
    """Uploads rendered Reel MP4 to a public AWS CloudFront-backed Hugging Face temp dataset
    (<hf_owner>/aira-ig-temp) using the existing HF_TOKEN so Meta/Instagram Graph API (via Make.com)
    downloads the raw .mp4 in <2s with HTTP 200 + Accept-Ranges: bytes (fixes tmpfiles text/html & litterbox 5-min timeout)."""
    import re as _re
    import time as _time
    filename = os.path.basename(mp4_path)
    safe_name = _re.sub(r"[^a-zA-Z0-9._-]+", "_", filename)
    if not safe_name.lower().endswith(".mp4"):
        safe_name += ".mp4"
    remote_path = f"reels/{int(_time.time())}_{safe_name}"
    errors = []

    # Primary: Hugging Face Public Temp Dataset (AWS CloudFront CDN, 100% Meta-compatible, zero new secrets)
    hf_token = (os.environ.get("HF_TOKEN") or os.environ.get("HF_API_TOKEN") or "").strip()
    if hf_token:
        try:
            from huggingface_hub import HfApi
            api = HfApi(token=hf_token)
            vault_repo = (os.environ.get("HF_VAULT_REPO") or "").strip()
            if "/" in vault_repo:
                owner = vault_repo.split("/", 1)[0].strip()
            else:
                owner = (api.whoami() or {}).get("name", "").strip()
            if owner:
                temp_repo = f"{owner}/aira-ig-temp"
                api.create_repo(repo_id=temp_repo, repo_type="dataset", private=False, exist_ok=True)
                api.upload_file(
                    path_or_fileobj=mp4_path,
                    path_in_repo=remote_path,
                    repo_id=temp_repo,
                    repo_type="dataset",
                    commit_message=f"ig temp reel: {safe_name}",
                )
                # Best-effort cleanup: keep only latest 10 temp reels
                try:
                    files = sorted([f for f in api.list_repo_files(repo_id=temp_repo, repo_type="dataset") if f.startswith("reels/") and f.endswith(".mp4")])
                    for stale in files[:-10]:
                        api.delete_file(path_in_repo=stale, repo_id=temp_repo, repo_type="dataset", commit_message="cleanup old ig temp reel")
                except Exception:
                    pass
                public_url = f"https://huggingface.co/datasets/{temp_repo}/resolve/main/{remote_path}"
                return {"status": "ok", "url": public_url, "host": "hf_cloudfront_cdn"}
            errors.append("hf_cdn:no_owner")
        except Exception as exc:
            errors.append(f"hf_cdn:{str(exc)[:120]}")
    else:
        errors.append("hf_cdn:missing_HF_TOKEN")

    # Fallback: Litterbox (only if HF_TOKEN missing/unavailable)
    try:
        ua = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
        with open(mp4_path, "rb") as f:
            r = requests.post(
                "https://litterbox.catbox.moe/resources/internals/api.php",
                data={"reqtype": "fileupload", "time": "1h"},
                files={"fileToUpload": (safe_name, f, "video/mp4")},
                headers=ua,
                timeout=120,
            )
        url = (r.text or "").strip()
        if r.status_code == 200 and url.startswith("https://") and url.endswith(".mp4"):
            return {"status": "ok", "url": url, "host": "litterbox"}
        errors.append(f"litterbox:{r.status_code}:{url[:80]}")
    except Exception as exc:
        errors.append(f"litterbox:{str(exc)[:80]}")

    return {"status": "error", "error": "; ".join(errors) or "All public MP4 hosts failed"}


def publish_instagram_via_make(
    video_url: str,
    caption: str,
    ig_user_id: str,
    webhook_url: str,
    brand_id: str = "",
    title: str = "",
) -> dict:
    """Publishes an Instagram Reel via Make.com Custom Webhook (official Meta Graph API, zero Meta Dev Portal)."""
    if not webhook_url or not ig_user_id or not video_url:
        return {"status": "skipped", "reason": "Missing MAKE_IG_WEBHOOK_URL, IG_USER_ID, or public video_url"}

    payload = {
        "ig_user_id": str(ig_user_id).strip(),
        "video_url": str(video_url).strip(),
        "caption": (caption or "")[:2100],
        "brand_id": str(brand_id or ""),
        "title": str(title or "")[:120],
    }

    def _post():
        r = requests.post(webhook_url.strip(), json=payload, timeout=120)
        if r.status_code not in (200, 201, 202, 204):
            raise RuntimeError(f"Make webhook HTTP {r.status_code}: {r.text[:180]}")
        return r

    resp = _run_with_retry(_post, attempts=3, base_delay=4.0)
    return {
        "status": "ok",
        "provider": "make_webhook",
        "ig_user_id": payload["ig_user_id"],
        "response": (resp.text or "Accepted").strip()[:160],
    }


def publish_instagram_reel(video_url: str, caption: str, ig_user_id: str, meta_token: str) -> dict:
    if not ig_user_id or not meta_token or not video_url:
        return {"status": "skipped", "reason": "Missing IG credentials or public video_url"}

    base = "https://graph.instagram.com/v21.0" if str(meta_token).startswith("IG") else "https://graph.facebook.com/v21.0"
    create = requests.post(
        f"{base}/{ig_user_id}/media",
        data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption[:2100],
            "share_to_feed": "true",
            "access_token": meta_token,
        },
        timeout=45,
    ).json()

    creation_id = create.get("id")
    if not creation_id:
        return {"status": "error", "reason": f"IG container failed: {create}"}

    for _ in range(24):
        time.sleep(5)
        st = requests.get(
            f"{base}/{creation_id}",
            params={"fields": "status_code,status", "access_token": meta_token},
            timeout=20,
        ).json()
        code = st.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            return {"status": "error", "reason": f"IG processing failed: {st}"}

    pub = requests.post(
        f"{base}/{ig_user_id}/media_publish",
        data={"creation_id": creation_id, "access_token": meta_token},
        timeout=45,
    ).json()

    if "id" in pub:
        return {"status": "ok", "media_id": pub["id"]}
    return {"status": "error", "reason": f"IG publish failed: {pub}"}


def publish_facebook_reel(video_url: str, description: str, fb_page_id: str, meta_token: str) -> dict:
    if not fb_page_id or not meta_token or not video_url:
        return {"status": "skipped", "reason": "Missing FB Page credentials or video_url"}

    base = "https://graph.facebook.com/v21.0"
    start = requests.post(
        f"{base}/{fb_page_id}/video_reels",
        data={"upload_phase": "start", "access_token": meta_token},
        timeout=30,
    ).json()
    video_id = start.get("video_id")
    upload_url = start.get("upload_url")
    if not video_id or not upload_url:
        return {"status": "error", "reason": f"FB start failed: {start}"}

    up = requests.post(
        upload_url,
        headers={"Authorization": f"OAuth {meta_token}", "file_url": video_url},
        timeout=90,
    ).json()
    if not up.get("success"):
        return {"status": "error", "reason": f"FB upload failed: {up}"}

    fin = requests.post(
        f"{base}/{fb_page_id}/video_reels",
        data={
            "upload_phase": "finish",
            "video_id": video_id,
            "video_state": "PUBLISHED",
            "description": description[:2100],
            "access_token": meta_token,
        },
        timeout=45,
    ).json()
    if fin.get("success") or fin.get("post_id"):
        return {"status": "ok", "video_id": video_id, "post_id": fin.get("post_id")}
    return {"status": "error", "reason": f"FB finish failed: {fin}"}


def publish_youtube_short(
    mp4_path: str, title: str, description: str, tags: list, client_id: str, client_secret: str, refresh_token: str, category_id: str = "24", contains_synthetic_media: bool = True
) -> dict:
    if not (client_id and client_secret and refresh_token):
        return {"status": "skipped", "reason": "Missing YouTube OAuth credentials"}

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)

    clean_title = title.strip()[:90]
    if "#shorts" not in clean_title.lower():
        clean_title = f"{clean_title} #Shorts"[:100]

    body = {
        "snippet": {
            "title": clean_title,
            "description": description[:4800],
            "tags": [str(t).lstrip("#").strip() for t in (tags or []) if str(t).lstrip("#").strip()][:15],
            "categoryId": str(category_id or "24"),
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }
    def _do_yt_upload():
        media = MediaFileUpload(mp4_path, mimetype="video/mp4", chunksize=-1, resumable=True)
        req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
        return req.execute()
    resp = _run_with_retry(_do_yt_upload, attempts=3, base_delay=4.0)
    return {"status": "ok", "video_id": resp.get("id")}
