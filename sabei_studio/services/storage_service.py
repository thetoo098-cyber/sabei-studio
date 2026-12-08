"""Minimal Ephemeral & Optional Permanent Media Storage Abstraction (Sections 12, 22 & Audits #2, #5, #6).

- Permanent storage is DISABLED by default (`SABEI_PERMANENT_STORAGE_ENABLED=0`).
- Default mode is Ephemeral Temporary Processing (`data/tmp_media/`) with automatic TTL cleanup
  and direct browser downloads.
- Production storage and Demo storage (`data/demo_media/`) are physically isolated with independent
  byte ceilings so demo activity NEVER consumes production storage allowances.
- Actual storage byte limits are STRICTLY ENFORCED BEFORE writing any file bytes (`StorageLimitExceededError`).
- Strict path-traversal protection on all object keys (`validate_storage_key`).
"""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path
from typing import Any

import requests

from ..config import AppConfig

SAFE_KEY_RE = re.compile(r"^[A-Za-z0-9/_\-.]{1,240}$")


class StorageLimitExceededError(RuntimeError):
    """Raised BEFORE writing bytes when an upload/output would exceed configured storage limits."""

    def __init__(self, message: str, *, used_bytes: int, incoming_bytes: int, limit_bytes: int) -> None:
        super().__init__(message)
        self.used_bytes = used_bytes
        self.incoming_bytes = incoming_bytes
        self.limit_bytes = limit_bytes


class StorageBackendDisabledError(RuntimeError):
    """Raised when attempting to enable an optional cloud storage backend that is disabled by policy/safety."""


def validate_storage_key(key: str) -> str:
    raw = (key or "").strip()
    if not raw or raw.startswith(("/", "\\")) or ":" in raw:
        raise ValueError("Invalid or unsafe storage key (absolute path blocked).")
    clean = raw.replace("\\", "/")
    if ".." in clean.split("/") or not SAFE_KEY_RE.match(clean):
        raise ValueError("Invalid or unsafe storage key (path traversal blocked).")
    return clean


class StorageBackend:
    backend_name: str = "base"
    is_ephemeral: bool = True
    is_demo: bool = False
    limit_bytes: int = 120 * 1024 * 1024

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        raise NotImplementedError

    def get_bytes(self, key: str) -> bytes | None:
        raise NotImplementedError

    def delete(self, key: str) -> bool:
        raise NotImplementedError

    def exists(self, key: str) -> bool:
        raise NotImplementedError

    def create_signed_url(self, key: str, expires_seconds: int = 300) -> str | None:
        return None

    def available_bytes(self) -> int:
        stats = self.usage_stats()
        return max(0, int(stats.get("limit_bytes", self.limit_bytes)) - int(stats.get("used_bytes", 0)))

    def cleanup_expired_files(self, ttl_minutes: int | None = None) -> dict[str, int]:
        return {"removed_files": 0, "freed_bytes": 0}

    def usage_stats(self) -> dict[str, Any]:
        raise NotImplementedError


class LocalStorageBackend(StorageBackend):
    """Thread-safe local storage (ephemeral temporary processing or persistent local disk) with hard byte caps."""

    def __init__(
        self,
        root_dir: Path,
        *,
        max_storage_mb: int = 120,
        max_storage_bytes: int | None = None,
        is_ephemeral: bool = True,
        is_demo: bool = False,
        ttl_minutes: int = 30,
    ) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.max_storage_mb = max(1, int(max_storage_mb))
        self.limit_bytes = int(max_storage_bytes) if max_storage_bytes is not None else self.max_storage_mb * 1024 * 1024
        self.is_ephemeral = bool(is_ephemeral)
        self.is_demo = bool(is_demo)
        self.ttl_minutes = max(1, int(ttl_minutes))
        self.backend_name = "demo_ephemeral" if is_demo else ("ephemeral" if is_ephemeral else "local")
        self._io_lock = threading.RLock()

    def _resolve_safe(self, key: str) -> Path:
        clean = validate_storage_key(key)
        target = (self.root_dir / clean).resolve()
        if not target.is_relative_to(self.root_dir):
            raise ValueError("Path traversal attempt detected.")
        return target

    def _current_used_bytes_unlocked(self) -> tuple[int, int]:
        total_bytes = 0
        file_count = 0
        for p in self.root_dir.rglob("*"):
            if p.is_file():
                file_count += 1
                try:
                    total_bytes += p.stat().st_size
                except OSError:
                    pass
        return total_bytes, file_count

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        """Enforce hard storage ceiling BEFORE writing a single byte to disk (Audit #2)."""
        target = self._resolve_safe(key)
        incoming = len(data)
        with self._io_lock:
            used_bytes, _ = self._current_used_bytes_unlocked()
            existing_size = target.stat().st_size if target.is_file() else 0
            projected = (used_bytes - existing_size) + incoming
            if projected > self.limit_bytes:
                raise StorageLimitExceededError(
                    f"Storage limit exceeded ({projected} > {self.limit_bytes} bytes). "
                    "Upload rejected before writing to protect free hosting allowance.",
                    used_bytes=used_bytes,
                    incoming_bytes=incoming,
                    limit_bytes=self.limit_bytes,
                )
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        return validate_storage_key(key)

    def get_bytes(self, key: str) -> bytes | None:
        try:
            target = self._resolve_safe(key)
        except ValueError:
            return None
        return target.read_bytes() if target.is_file() else None

    def delete(self, key: str) -> bool:
        try:
            target = self._resolve_safe(key)
        except ValueError:
            return False
        with self._io_lock:
            if target.is_file():
                target.unlink(missing_ok=True)
                return True
        return False

    def exists(self, key: str) -> bool:
        try:
            return self._resolve_safe(key).is_file()
        except ValueError:
            return False

    def resolve_local_path(self, key: str) -> Path:
        return self._resolve_safe(key)

    def cleanup_expired_files(self, ttl_minutes: int | None = None) -> dict[str, int]:
        """Automatically purge expired temporary files when running in ephemeral mode (Section 12)."""
        if not self.is_ephemeral:
            return {"removed_files": 0, "freed_bytes": 0}
        ttl = self.ttl_minutes if ttl_minutes is None else max(0, int(ttl_minutes))
        cutoff = time.time() - (ttl * 60)
        removed = 0
        freed = 0
        with self._io_lock:
            for p in list(self.root_dir.rglob("*")):
                if not p.is_file():
                    continue
                try:
                    st = p.stat()
                    if st.st_mtime <= cutoff:
                        sz = st.st_size
                        p.unlink(missing_ok=True)
                        removed += 1
                        freed += sz
                except OSError:
                    pass
        return {"removed_files": removed, "freed_bytes": freed}

    def usage_stats(self) -> dict[str, Any]:
        with self._io_lock:
            total_bytes, file_count = self._current_used_bytes_unlocked()
        avail = max(0, self.limit_bytes - total_bytes)
        return {
            "backend": self.backend_name,
            "is_ephemeral": self.is_ephemeral,
            "is_demo": self.is_demo,
            "is_ephemeral_tmp": self.is_ephemeral or "/tmp/" in str(self.root_dir).replace("\\", "/").lower(),
            "ttl_minutes": self.ttl_minutes if self.is_ephemeral else None,
            "file_count": file_count,
            "used_bytes": total_bytes,
            "limit_bytes": self.limit_bytes,
            "available_bytes": avail,
            "used_mb": round(total_bytes / (1024 * 1024), 2),
            "limit_mb": round(self.limit_bytes / (1024 * 1024), 2),
            "utilization_pct": round(min(100.0, (total_bytes / max(1, self.limit_bytes)) * 100.0), 2),
        }


class SupabaseStorageBackend(StorageBackend):
    """Optional private-bucket Supabase Storage client (disabled by default in v1.2).

    Section 5 Audit Fix:
    Uses database-persisted byte accounting (`media_assets` table inside an advisory-locked
    transaction) whenever `db` is provided, so storage limits survive server restarts and
    concurrent operations cannot exceed configured caps.
    """

    backend_name = "supabase"
    is_ephemeral = False
    is_demo = False

    def __init__(
        self,
        *,
        supabase_url: str,
        service_role_key: str,
        bucket: str = "sabei-private-media",
        max_storage_mb: int = 800,
        max_storage_bytes: int | None = None,
        session: requests.Session | None = None,
        db: Any = None,
    ) -> None:
        if not supabase_url or not service_role_key:
            raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required for SupabaseStorageBackend.")
        self.base_url = supabase_url.rstrip("/")
        self.service_role_key = service_role_key
        self.bucket = bucket
        self.max_storage_mb = max(1, int(max_storage_mb))
        self.limit_bytes = int(max_storage_bytes) if max_storage_bytes is not None else self.max_storage_mb * 1024 * 1024
        self.session = session or requests.Session()
        self._db = db
        self._tracked_bytes: dict[str, int] = {}
        self._lock = threading.RLock()

    def _query_persisted_usage(self) -> tuple[int, int]:
        if self._db is not None:
            row = self._db.fetch_one(
                """
                SELECT COALESCE(SUM(file_size_bytes), 0) AS total_bytes, COUNT(*) AS cnt
                FROM media_assets
                WHERE is_archived = 0 AND storage_backend = 'supabase' AND file_cleaned_at IS NULL
                """
            ) or {"total_bytes": 0, "cnt": 0}
            return int(row["total_bytes"] or 0), int(row["cnt"] or 0)
        with self._lock:
            return sum(self._tracked_bytes.values()), len(self._tracked_bytes)

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        h = {
            "Authorization": f"Bearer {self.service_role_key}",
            "apikey": self.service_role_key,
        }
        if extra:
            h.update(extra)
        return h

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        clean = validate_storage_key(key)
        incoming = len(data)
        if self._db is not None:
            with self._db.transaction(exclusive=True, lock_key="storage:supabase_quota") as tx:
                row = tx.fetch_one(
                    """
                    SELECT COALESCE(SUM(file_size_bytes), 0) AS total_bytes
                    FROM media_assets
                    WHERE is_archived = 0 AND storage_backend = 'supabase' AND file_cleaned_at IS NULL
                    """
                ) or {"total_bytes": 0}
                used = int(row["total_bytes"] or 0)
                if used + incoming > self.limit_bytes:
                    raise StorageLimitExceededError(
                        f"Supabase free storage cap exceeded ({used + incoming} > {self.limit_bytes} bytes).",
                        used_bytes=used,
                        incoming_bytes=incoming,
                        limit_bytes=self.limit_bytes,
                    )
        else:
            with self._lock:
                used = sum(self._tracked_bytes.values())
                existing = self._tracked_bytes.get(clean, 0)
                projected = (used - existing) + incoming
                if projected > self.limit_bytes:
                    raise StorageLimitExceededError(
                        f"Supabase free storage cap exceeded ({projected} > {self.limit_bytes} bytes).",
                        used_bytes=used,
                        incoming_bytes=incoming,
                        limit_bytes=self.limit_bytes,
                    )
        url = f"{self.base_url}/storage/v1/object/{self.bucket}/{clean}"
        resp = self.session.post(
            url,
            data=data,
            headers=self._headers({"Content-Type": content_type, "x-upsert": "true"}),
            timeout=30,
        )
        resp.raise_for_status()
        with self._lock:
            self._tracked_bytes[clean] = incoming
        return clean

    def get_bytes(self, key: str) -> bytes | None:
        clean = validate_storage_key(key)
        url = f"{self.base_url}/storage/v1/object/authenticated/{self.bucket}/{clean}"
        resp = self.session.get(url, headers=self._headers(), timeout=30)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        return resp.content

    def delete(self, key: str) -> bool:
        clean = validate_storage_key(key)
        url = f"{self.base_url}/storage/v1/object/{self.bucket}/{clean}"
        resp = self.session.delete(url, headers=self._headers(), timeout=15)
        if resp.status_code in {200, 204}:
            with self._lock:
                self._tracked_bytes.pop(clean, None)
            return True
        return False

    def exists(self, key: str) -> bool:
        return self.get_bytes(key) is not None

    def create_signed_url(self, key: str, expires_seconds: int = 300) -> str | None:
        clean = validate_storage_key(key)
        url = f"{self.base_url}/storage/v1/object/sign/{self.bucket}/{clean}"
        resp = self.session.post(
            url,
            json={"expiresIn": max(60, min(3600, int(expires_seconds)))},
            headers=self._headers({"Content-Type": "application/json"}),
            timeout=15,
        )
        if resp.status_code >= 400:
            return None
        payload = resp.json()
        signed = payload.get("signedURL") or payload.get("signedUrl")
        if not signed:
            return None
        return signed if signed.startswith("http") else f"{self.base_url}/storage/v1{signed}"

    def usage_stats(self) -> dict[str, Any]:
        used, cnt = self._query_persisted_usage()
        return {
            "backend": "supabase",
            "bucket": self.bucket,
            "is_ephemeral": False,
            "is_demo": False,
            "is_ephemeral_tmp": False,
            "accounting_mode": "database_persisted" if self._db is not None else "process_memory_fallback",
            "file_count": cnt,
            "used_bytes": used,
            "limit_bytes": self.limit_bytes,
            "available_bytes": max(0, self.limit_bytes - used),
            "used_mb": round(used / (1024 * 1024), 2),
            "limit_mb": round(self.limit_bytes / (1024 * 1024), 2),
            "note": "Private Supabase Storage bucket with DB-persisted usage accounting (disabled by default in v1.2).",
        }


def create_storage_backend(config: AppConfig, *, is_demo: bool = False, db: Any = None) -> StorageBackend:
    """Create isolated production or demo StorageBackend.

    - Demo mode ALWAYS gets its own physically isolated ephemeral directory (`data/demo_media/`).
    - Production defaults to Ephemeral Temporary Processing (`data/tmp_media/`) with TTL auto-cleanup
      unless `SABEI_PERMANENT_STORAGE_ENABLED=1` is explicitly enabled.
    """
    if is_demo:
        return LocalStorageBackend(
            config.demo_media_dir,
            max_storage_mb=config.max_demo_storage_mb,
            is_ephemeral=True,
            is_demo=True,
            ttl_minutes=config.ephemeral_media_ttl_minutes,
        )
    if not config.permanent_storage_enabled:
        return LocalStorageBackend(
            config.ephemeral_media_dir,
            max_storage_mb=config.max_ephemeral_storage_mb,
            is_ephemeral=True,
            is_demo=False,
            ttl_minutes=config.ephemeral_media_ttl_minutes,
        )
    if config.resolved_storage_backend == "supabase":
        raise StorageBackendDisabledError(
            "Optional Supabase permanent cloud storage backend is disabled in v1.2 until transactional "
            "capacity reservation and upload accounting are implemented. Keep SABEI_PERMANENT_STORAGE_ENABLED=0."
        )
    return LocalStorageBackend(
        config.uploads_dir,
        max_storage_mb=config.max_storage_mb,
        is_ephemeral=False,
        is_demo=False,
    )
