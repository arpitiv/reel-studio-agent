"""
AIRA Studio OS v11.0 — Studio Vault Client (Hugging Face Private Dataset Hub)
Manages `vault_manifest.json`, selective on-demand asset downloads (~5-15 MB per run),
and batched auto-grow uploads to `airastudieo/aira-studio-vault` without hitting HF rate limits.
"""

import json
import os
import random
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
LOCAL_CACHE_DIR = ROOT / "data" / "vault_cache"
MANIFEST_FILENAME = "vault_manifest.json"


def _get_hf_credentials() -> tuple[str, str]:
    token = (os.environ.get("HF_TOKEN") or os.environ.get("HF_API_TOKEN") or "").strip()
    repo_id = (os.environ.get("HF_VAULT_REPO") or "").strip()
    return token, repo_id


def empty_manifest(repo_id: str = "") -> Dict[str, Any]:
    return {
        "version": "11.0",
        "repo_id": repo_id,
        "total_files": 0,
        "total_bytes": 0,
        "zones": {
            "brand_1_suspense": {"backgrounds": [], "poses": [], "props": []},
            "brand_2_whatif": {"backgrounds": [], "poses": [], "props": []},
            "brand_3_thriller": {"backgrounds": [], "poses": [], "props": []},
            "brand_4_paisa": {"backgrounds": [], "poses": [], "props": []},
            "brand_5_cinedecode": {"backgrounds": [], "poses": [], "props": []},
            "brand_6_world_en": {"backgrounds": [], "poses": [], "props": []},
            "shared": {"broll": [], "bgm": [], "sfx": [], "overlays": []},
        },
    }


class StudioVault:
    def __init__(self, cache_dir: Optional[Path] = None):
        self.token, self.repo_id = _get_hf_credentials()
        self.cache_dir = Path(cache_dir or LOCAL_CACHE_DIR)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.staging_dir = self.cache_dir / "_staging"
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        self._manifest: Optional[Dict[str, Any]] = None
        self._api = None

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.repo_id)

    def _get_api(self):
        if self._api is None:
            from huggingface_hub import HfApi
            self._api = HfApi(token=self.token)
        return self._api

    def load_manifest(self, force_refresh: bool = False) -> Dict[str, Any]:
        if self._manifest is not None and not force_refresh:
            return self._manifest

        local_manifest = self.cache_dir / MANIFEST_FILENAME
        if self.enabled:
            try:
                from huggingface_hub import hf_hub_download
                dl_path = hf_hub_download(
                    repo_id=self.repo_id,
                    filename=MANIFEST_FILENAME,
                    repo_type="dataset",
                    token=self.token,
                    local_dir=str(self.cache_dir),
                    force_download=force_refresh,
                )
                with open(dl_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and "zones" in data:
                    self._manifest = data
                    return self._manifest
            except Exception as exc:
                print(f"[StudioVault] Manifest not found or unavailable ({exc}); starting fresh manifest.")

        if local_manifest.exists():
            try:
                with open(local_manifest, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict) and "zones" in data:
                    self._manifest = data
                    return self._manifest
            except Exception:
                pass

        self._manifest = empty_manifest(self.repo_id)
        return self._manifest

    def save_manifest_local(self, manifest: Optional[Dict[str, Any]] = None) -> Path:
        m = manifest or self._manifest or empty_manifest(self.repo_id)
        total_files = 0
        total_bytes = 0
        for z_data in m.get("zones", {}).values():
            for bucket in z_data.values():
                if isinstance(bucket, list):
                    total_files += len(bucket)
                    total_bytes += sum(int(item.get("size_bytes", 0)) for item in bucket)
        m["total_files"] = total_files
        m["total_bytes"] = total_bytes
        m["repo_id"] = self.repo_id or m.get("repo_id", "")
        out = self.staging_dir / MANIFEST_FILENAME
        with open(out, "w", encoding="utf-8") as f:
            json.dump(m, f, indent=2, ensure_ascii=False)
        local_copy = self.cache_dir / MANIFEST_FILENAME
        with open(local_copy, "w", encoding="utf-8") as f:
            json.dump(m, f, indent=2, ensure_ascii=False)
        self._manifest = m
        return out

    def has_entry(self, zone: str, category: str, entry_id: str) -> bool:
        m = self.load_manifest()
        bucket = m.get("zones", {}).get(zone, {}).get(category, [])
        return any(item.get("id") == entry_id for item in bucket)

    def register_entry(self, zone: str, category: str, entry: Dict[str, Any]) -> None:
        m = self.load_manifest()
        zones = m.setdefault("zones", {})
        zone_dict = zones.setdefault(zone, {})
        bucket = zone_dict.setdefault(category, [])
        entry_id = entry.get("id")
        bucket[:] = [item for item in bucket if item.get("id") != entry_id]
        bucket.append(entry)

    def download_asset(self, vault_path: str, local_dest: Optional[Path] = None) -> Optional[Path]:
        if not vault_path:
            return None
        import shutil
        local_path = self.cache_dir / vault_path
        if local_path.exists() and local_path.stat().st_size > 0:
            if local_dest is not None:
                dest = Path(local_dest)
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.resolve() != local_path.resolve():
                    shutil.copy2(local_path, dest)
                return dest
            return local_path
        if not self.enabled:
            return None
        try:
            from huggingface_hub import hf_hub_download
            dl = Path(hf_hub_download(
                repo_id=self.repo_id,
                filename=vault_path,
                repo_type="dataset",
                token=self.token,
                local_dir=str(self.cache_dir),
            ))
            if local_dest is not None:
                dest = Path(local_dest)
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.resolve() != dl.resolve():
                    shutil.copy2(dl, dest)
                return dest
            return dl
        except Exception as exc:
            print(f"[StudioVault] Download failed for {vault_path}: {exc}")
            return None

    def upload_asset(self, local_path: Path, remote_path: str, commit_message: str = "Update AIRA Vault asset") -> bool:
        if not self.enabled:
            return False
        lp = Path(local_path)
        if not lp.exists():
            return False
        try:
            api = self._get_api()
            api.upload_file(
                path_or_fileobj=str(lp),
                path_in_repo=str(remote_path).lstrip("/"),
                repo_id=self.repo_id,
                repo_type="dataset",
                commit_message=commit_message,
            )
            return True
        except Exception as exc:
            print(f"[StudioVault] upload_asset failed for {remote_path}: {exc}")
            return False

    def upload_folder_path(self, folder_path: Path, path_in_repo: str = "", commit_message: str = "Batch upload AIRA Media Vault") -> bool:
        if not self.enabled:
            return False
        fp = Path(folder_path)
        if not fp.exists():
            return False
        try:
            api = self._get_api()
            api.upload_folder(
                folder_path=str(fp),
                path_in_repo=str(path_in_repo).strip("/"),
                repo_id=self.repo_id,
                repo_type="dataset",
                commit_message=commit_message,
            )
            return True
        except Exception as exc:
            print(f"[StudioVault] upload_folder_path failed: {exc}")
            return False

    def _score_tags(self, item_tags: List[str], query_tags: List[str]) -> int:
        if not query_tags:
            return 0
        s_item = {t.lower().strip() for t in item_tags if t}
        s_query = {t.lower().strip() for t in query_tags if t}
        overlap = len(s_item & s_query)
        partial = sum(1 for q in s_query for it in s_item if q in it or it in q)
        return overlap * 3 + partial

    def select_backgrounds(
        self,
        brand_id: str,
        tags: Optional[List[str]] = None,
        count: int = 3,
    ) -> List[Path]:
        m = self.load_manifest()
        bucket = m.get("zones", {}).get(brand_id, {}).get("backgrounds", [])
        if not bucket:
            return []
        q_tags = tags or []
        scored = sorted(
            bucket,
            key=lambda it: (self._score_tags(it.get("tags", []), q_tags), random.random()),
            reverse=True,
        )
        paths: List[Path] = []
        for item in scored[:count]:
            p = self.download_asset(item.get("path", ""))
            if p:
                paths.append(p)
        return paths

    def select_broll(
        self,
        tags: Optional[List[str]] = None,
        count: int = 2,
    ) -> List[Path]:
        m = self.load_manifest()
        bucket = m.get("zones", {}).get("shared", {}).get("broll", [])
        if not bucket:
            return []
        q_tags = tags or []
        scored = sorted(
            bucket,
            key=lambda it: (self._score_tags(it.get("tags", []), q_tags), random.random()),
            reverse=True,
        )
        paths: List[Path] = []
        for item in scored[:count]:
            p = self.download_asset(item.get("path", ""))
            if p:
                paths.append(p)
        return paths

    def select_pose(
        self,
        brand_id: str,
        character_name: str,
        emotion: str = "explaining",
    ) -> Optional[Path]:
        m = self.load_manifest()
        bucket = m.get("zones", {}).get(brand_id, {}).get("poses", [])
        if not bucket:
            return None
        char_low = (character_name or "").lower().strip()
        emo_low = (emotion or "explaining").lower().strip()

        def _pose_score(it: Dict[str, Any]) -> int:
            score = 0
            if char_low and char_low in str(it.get("character", "")).lower():
                score += 10
            if emo_low == str(it.get("emotion", "")).lower():
                score += 5
            elif emo_low in [t.lower() for t in it.get("tags", [])]:
                score += 3
            return score

        ranked = sorted(bucket, key=_pose_score, reverse=True)
        for item in ranked:
            if _pose_score(item) >= 10:
                p = self.download_asset(item.get("path", ""))
                if p:
                    return p
        return None

    def flush_staging(self, commit_message: str = "Update AIRA Studio Vault") -> bool:
        if not self.enabled:
            print("[StudioVault] HF_TOKEN or HF_VAULT_REPO missing; skipping upload.")
            return False
        self.save_manifest_local()
        files = [p for p in self.staging_dir.rglob("*") if p.is_file()]
        if not files:
            return True
        try:
            api = self._get_api()
            api.upload_folder(
                folder_path=str(self.staging_dir),
                repo_id=self.repo_id,
                repo_type="dataset",
                commit_message=commit_message,
            )
            print(f"[StudioVault] Batch uploaded {len(files)} files to {self.repo_id}.")
            return True
        except Exception as exc:
            print(f"[StudioVault] Batch upload failed: {exc}")
            return False
