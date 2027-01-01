"""Google Drive I/O & Telegram delivery for AIRA Ad Studio v37.0.

Reuses existing repository secrets ONLY:
  - DRIVE_CLIENT_ID / DRIVE_CLIENT_SECRET / DRIVE_REFRESH_TOKEN / DRIVE_FOLDER_DEFAULT
  - TELEGRAM_BOT_TOKEN / TELEGRAM_HQ_CHAT_ID / TELEGRAM_CHAT_ID
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

import requests

STUDIO_BACKUP_3_FOLDER_ID = "1hsYW19JN3gpx7WOZHVjJ5L04xjFXZeB0"
KNOWN_DRIVE_ALIASES = {
    "founder_hd.mp4": "1h20oupIoErWoor40wER7o59ilPsOSVB8",
    "founder_8mb.mp4": "1b_rClY0NsyjklbjcYGJ5SbHAW4FeVexq",
}

_DRIVE_ID_PATTERNS = [
    re.compile(r"/file/d/([a-zA-Z0-9_-]{20,})"),
    re.compile(r"[?&]id=([a-zA-Z0-9_-]{20,})"),
    re.compile(r"^([a-zA-Z0-9_-]{25,})$"),
]


def extract_drive_file_id(source: str) -> Optional[str]:
    """Extract a Google Drive file ID from a URL, raw ID, or known alias."""
    raw = (source or "").strip()
    if not raw:
        return None
    if raw in KNOWN_DRIVE_ALIASES:
        return KNOWN_DRIVE_ALIASES[raw]
    for pat in _DRIVE_ID_PATTERNS:
        m = pat.search(raw)
        if m:
            return m.group(1)
    return None


def _get_oauth_access_token() -> Optional[str]:
    cid = os.environ.get("DRIVE_CLIENT_ID", "").strip() or os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("DRIVE_CLIENT_SECRET", "").strip() or os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("DRIVE_REFRESH_TOKEN", "").strip()
    if not (cid and csec and rtok):
        return None
    try:
        resp = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": cid,
                "client_secret": csec,
                "refresh_token": rtok,
                "grant_type": "refresh_token",
            },
            timeout=30,
        )
        if resp.status_code == 200:
            return resp.json().get("access_token")
    except Exception as exc:
        print(f"[AD_STUDIO DRIVE] OAuth token fetch warning: {exc}")
    return None


def _search_drive_file_by_name(filename: str, access_token: str) -> Optional[str]:
    """Search Google Drive by filename (prefers Studio chat backup 3 folder)."""
    safe_name = filename.replace("'", "\\'")
    queries = [
        f"name = '{safe_name}' and '{STUDIO_BACKUP_3_FOLDER_ID}' in parents and trashed = false",
        f"name = '{safe_name}' and trashed = false",
        f"name contains '{safe_name}' and trashed = false",
    ]
    headers = {"Authorization": f"Bearer {access_token}"}
    for q in queries:
        try:
            resp = requests.get(
                "https://www.googleapis.com/drive/v3/files",
                headers=headers,
                params={
                    "q": q,
                    "fields": "files(id,name,size,modifiedTime)",
                    "orderBy": "modifiedTime desc",
                    "pageSize": 5,
                },
                timeout=30,
            )
            if resp.status_code == 200:
                files = resp.json().get("files", [])
                if files:
                    print(f"[AD_STUDIO DRIVE] Found '{files[0]['name']}' -> {files[0]['id']}")
                    return files[0]["id"]
        except Exception as exc:
            print(f"[AD_STUDIO DRIVE] Search query warning: {exc}")
    return None


def _is_valid_video_file(path: Path) -> bool:
    if not path.exists() or path.stat().st_size < 4096:
        return False
    head = path.read_bytes()[:64]
    if b"<!DOCTYPE html" in head or b"<html" in head.lower():
        return False
    return True


def download_source_video(drive_source: str, dest_path: Path) -> Path:
    """Download input video from local path, direct URL, Drive filename, or Drive ID/link.

    Supports unlimited file sizes (100+ MB) via Drive OAuth API and usercontent bypass.
    """
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    raw = (drive_source or "").strip()
    if not raw:
        raise ValueError("drive_source is empty")

    # Local path support (useful for unit tests / local runs)
    local_candidate = Path(raw)
    if local_candidate.exists() and local_candidate.is_file():
        if local_candidate.resolve() != dest_path.resolve():
            dest_path.write_bytes(local_candidate.read_bytes())
        return dest_path

    # Direct non-Drive HTTP(S) URL
    if raw.startswith(("http://", "https://")) and "drive.google.com" not in raw:
        print(f"[AD_STUDIO DRIVE] Downloading direct URL -> {dest_path.name}")
        with requests.get(raw, stream=True, timeout=300) as r:
            r.raise_for_status()
            with open(dest_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
        if _is_valid_video_file(dest_path):
            return dest_path
        raise RuntimeError("Direct URL did not return a valid video file.")

    access_token = _get_oauth_access_token()
    file_id = extract_drive_file_id(raw)
    if not file_id and access_token:
        file_id = _search_drive_file_by_name(raw, access_token)

    if not file_id:
        raise RuntimeError(
            f"Could not resolve Google Drive file '{raw}'. "
            "Pass a Drive File ID or share link (Anyone with link -> Viewer), "
            "or ensure DRIVE_REFRESH_TOKEN can access the file."
        )

    # Tier 1: Google Drive OAuth API (works for private files)
    if access_token:
        try:
            print(f"[AD_STUDIO DRIVE] Downloading file_id={file_id} via Drive OAuth API...")
            with requests.get(
                f"https://www.googleapis.com/drive/v3/files/{file_id}?alt=media",
                headers={"Authorization": f"Bearer {access_token}"},
                stream=True,
                timeout=300,
            ) as r:
                if r.status_code == 200:
                    with open(dest_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1024 * 1024):
                            if chunk:
                                f.write(chunk)
                    if _is_valid_video_file(dest_path):
                        print(f"[AD_STUDIO DRIVE] Downloaded {dest_path.stat().st_size / (1024*1024):.1f} MB via OAuth.")
                        return dest_path
                else:
                    print(f"[AD_STUDIO DRIVE] OAuth download HTTP {r.status_code}, trying usercontent link...")
        except Exception as exc:
            print(f"[AD_STUDIO DRIVE] OAuth download fallback: {exc}")

    # Tier 2: Direct Google Drive usercontent download (handles large-file confirm interstitial)
    sess = requests.Session()
    hdrs = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36"}
    url = f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t"
    with sess.get(url, headers=hdrs, stream=True, timeout=300, allow_redirects=True) as r:
        ct = r.headers.get("Content-Type", "").lower()
        if r.status_code == 200 and "text/html" not in ct:
            with open(dest_path, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        f.write(chunk)
            if _is_valid_video_file(dest_path):
                print(f"[AD_STUDIO DRIVE] Downloaded {dest_path.stat().st_size / (1024*1024):.1f} MB via direct Drive link.")
                return dest_path
        else:
            html_txt = r.text[:25000]
            m_uuid = re.search(r'name="uuid"\s+value="([^"]+)"', html_txt)
            if m_uuid:
                url2 = f"https://drive.usercontent.google.com/download?id={file_id}&export=download&confirm=t&uuid={m_uuid.group(1)}"
                with sess.get(url2, headers=hdrs, stream=True, timeout=300) as r2:
                    if r2.status_code == 200:
                        with open(dest_path, "wb") as f:
                            for chunk in r2.iter_content(chunk_size=1024 * 1024):
                                if chunk:
                                    f.write(chunk)
                        if _is_valid_video_file(dest_path):
                            print(f"[AD_STUDIO DRIVE] Downloaded {dest_path.stat().st_size / (1024*1024):.1f} MB via confirm bypass.")
                            return dest_path

    raise RuntimeError(
        f"Failed to download Drive file '{raw}' (id={file_id}). "
        "Make sure the file is shared as 'Anyone with the link (Viewer)' or accessible by DRIVE_REFRESH_TOKEN."
    )


def upload_rendered_ad(mp4_path: Path, title: str, folder_id: Optional[str] = None) -> dict:
    """Upload finished Full-HD ad MP4 to Google Drive via existing OAuth secrets."""
    target_folder = (
        (folder_id or "").strip()
        or STUDIO_BACKUP_3_FOLDER_ID
        or os.environ.get("DRIVE_FOLDER_DEFAULT", "").strip()
    )
    cid = os.environ.get("DRIVE_CLIENT_ID", "").strip() or os.environ.get("YT_CLIENT_ID", "").strip()
    csec = os.environ.get("DRIVE_CLIENT_SECRET", "").strip() or os.environ.get("YT_CLIENT_SECRET", "").strip()
    rtok = os.environ.get("DRIVE_REFRESH_TOKEN", "").strip()
    if not (cid and csec and rtok):
        return {"status": "skipped", "reason": "DRIVE OAuth secrets not set"}

    try:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload

        creds = Credentials(
            token=None,
            refresh_token=rtok,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=cid,
            client_secret=csec,
            scopes=["https://www.googleapis.com/auth/drive.file"],
        )
        service = build("drive", "v3", credentials=creds, cache_discovery=False)
        meta = {"name": title if title.endswith(".mp4") else f"{title}.mp4"}
        if target_folder:
            meta["parents"] = [target_folder]
        media = MediaFileUpload(str(mp4_path), mimetype="video/mp4", resumable=True)
        uploaded = service.files().create(
            body=meta, media_body=media, fields="id,webViewLink", supportsAllDrives=True
        ).execute()
        return {
            "status": "ok",
            "file_id": uploaded.get("id"),
            "link": uploaded.get("webViewLink"),
        }
    except Exception as exc:
        return {"status": "error", "reason": str(exc)[:240]}


def notify_telegram(message: str) -> dict:
    """Send completion alert to existing Telegram HQ / personal chat."""
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = (
        os.environ.get("TELEGRAM_HQ_CHAT_ID", "").strip()
        or os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    )
    if not (token and chat_id):
        return {"status": "skipped", "reason": "Telegram secrets not configured"}
    try:
        resp = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": message,
                "parse_mode": "HTML",
                "disable_web_page_preview": False,
            },
            timeout=25,
        )
        return {"status": "ok" if resp.status_code == 200 else "error", "code": resp.status_code}
    except Exception as exc:
        return {"status": "error", "reason": str(exc)[:200]}
