"""₹0 Permanent Storage via GitHub Releases + App-Ready catalog.json Updater."""
import os
import json
import requests
from datetime import datetime, timezone


def _gh_headers() -> dict:
    tok = os.environ.get("GITHUB_TOKEN", "").strip()
    if not tok:
        raise RuntimeError("GITHUB_TOKEN is required for GitHub Releases storage.")
    return {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}


def ensure_season_release(repo: str, season_id: str, season_title: str) -> dict:
    tag = f"season-{season_id}"
    url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
    r = requests.get(url, headers=_gh_headers(), timeout=30)
    if r.status_code == 200:
        return r.json()
    create_url = f"https://api.github.com/repos/{repo}/releases"
    payload = {
        "tag_name": tag,
        "name": f"{season_title} ({season_id})",
        "body": f"Permanent ₹0 episode & 16:9 full movie storage for {season_title}.",
        "draft": False,
        "prerelease": False,
    }
    cr = requests.post(create_url, headers=_gh_headers(), json=payload, timeout=30)
    cr.raise_for_status()
    return cr.json()


def upload_release_asset(repo: str, release: dict, file_path: str, asset_name: str) -> str:
    # Delete existing asset with same name if re-rendering an episode
    for asset in release.get("assets", []):
        if asset.get("name") == asset_name:
            requests.delete(
                f"https://api.github.com/repos/{repo}/releases/assets/{asset['id']}",
                headers=_gh_headers(),
                timeout=30,
            )

    upload_url = release["upload_url"].split("{")[0] + f"?name={asset_name}"
    headers = _gh_headers()
    headers["Content-Type"] = "video/mp4"
    with open(file_path, "rb") as f:
        r = requests.post(upload_url, headers=headers, data=f, timeout=300)
    r.raise_for_status()
    return r.json()["browser_download_url"]


def update_catalog(data_dir: str, season_id: str, season_title: str, category: str, entry: dict, is_movie: bool = False):
    cat_path = os.path.join(data_dir, "catalog.json")
    catalog = {"updated_at": "", "seasons": {}}
    if os.path.exists(cat_path):
        with open(cat_path, "r", encoding="utf-8") as f:
            catalog = json.load(f)

    s_obj = catalog.setdefault("seasons", {}).setdefault(
        season_id,
        {"season_id": season_id, "title": season_title, "category": category, "episodes": [], "full_movie": None},
    )
    if is_movie:
        s_obj["full_movie"] = entry
    else:
        eps = [e for e in s_obj.get("episodes", []) if int(e.get("ep", 0)) != int(entry["ep"])]
        eps.append(entry)
        eps.sort(key=lambda x: int(x.get("ep", 0)))
        s_obj["episodes"] = eps

    catalog["updated_at"] = datetime.now(timezone.utc).isoformat()
    os.makedirs(os.path.dirname(cat_path), exist_ok=True)
    with open(cat_path, "w", encoding="utf-8") as f:
        json.dump(catalog, f, indent=2, ensure_ascii=False)
    return catalog
