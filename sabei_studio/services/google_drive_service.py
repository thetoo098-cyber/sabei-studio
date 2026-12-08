"""Optional Google Drive Business Archive Integration (Sections 13 & 14, Audit #5).

STRICT POLICY:
- DISABLED BY DEFAULT (`SABEI_GOOGLE_DRIVE_ENABLED=0`).
- Basic Sabei Studio functionality NEVER depends on Google Drive authorization.
- Uses minimal OAuth scope (`https://www.googleapis.com/auth/drive.file`) strictly inside
  ONE dedicated Sabei Studio business folder — NEVER indexes personal Drive, NEVER accesses
  unrelated personal files, NEVER exposes files publicly.
- Uses existing Google One family storage allowance ONLY — checks remaining quota BEFORE upload
  and blocks if space is insufficient. NEVER purchases additional storage or activates billing.
- Explicit user action required before permanently archiving any media or backup.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

import requests

from ..config import AppConfig
from ..db import DatabaseManager, new_id, utc_now_iso
from .financial_guard import evaluate_operation

MINIMAL_DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"

DEDICATED_SUBFOLDERS: dict[str, str] = {
    "brand_assets": "01_Brand_Assets",
    "approved_photos": "02_Approved_Photos",
    "approved_videos": "03_Approved_Videos",
    "published_content": "04_Published_Content",
    "reports": "05_Reports",
    "database_backups": "06_Database_Backups",
}

SAFETY_FREE_MARGIN_BYTES = 10 * 1024 * 1024  # Leave at least 10 MB safety margin


def get_google_drive_status(db: DatabaseManager, config: AppConfig) -> dict[str, Any]:
    """Honest status of optional Google Drive integration."""
    archived_row = db.fetch_one(
        "SELECT COUNT(*) AS cnt, COALESCE(SUM(file_size_bytes), 0) AS total_bytes FROM google_drive_files"
    ) or {"cnt": 0, "total_bytes": 0}
    authorized = bool(
        config.google_drive_enabled
        and config.google_drive_folder_id
        and config.google_drive_access_token
    )
    return {
        "enabled": bool(config.google_drive_enabled),
        "authorized": authorized,
        "minimal_scope": MINIMAL_DRIVE_SCOPE,
        "dedicated_folder_configured": bool(config.google_drive_folder_id),
        "subfolders": DEDICATED_SUBFOLDERS,
        "archived_file_count": int(archived_row["cnt"] or 0),
        "archived_bytes": int(archived_row["total_bytes"] or 0),
        "note_my": (
            "Google Drive သိမ်းဆည်းမှုကို ချိတ်ဆက်ဖွင့်ထားပါသည် (သတ်မှတ်ထားသော Sabei Studio ဖိုင်တွဲတစ်ခုတည်းသာ အသုံးပြုပါသည်)။"
            if authorized
            else "Google Drive ချိတ်ဆက်မှုကို ပုံမှန်အားဖြင့် ပိတ်ထားပါသည်။ ဓာတ်ပုံ၊ ဗီဒီယိုနှင့် Backup ဖိုင်များကို သင့်စက်ထဲသို့ တိုက်ရိုက်ဒေါင်းလုဒ်ဆွဲ၍ အခမဲ့အသုံးပြုနိုင်ပါသည်။"
        ),
        "note_en": (
            "Optional Google Drive archive authorized for dedicated Sabei Studio business folder only."
            if authorized
            else "Disabled by default. Manual device download workflow is active at USD 0.00."
        ),
    }


def _fetch_drive_quota_bytes(
    access_token: str,
    *,
    session: requests.Session | None = None,
) -> tuple[int | None, int | None]:
    """Fetch existing Google Drive quota (limit_bytes, used_bytes) without purchasing anything."""
    sess = session or requests.Session()
    resp = sess.get(
        "https://www.googleapis.com/drive/v3/about",
        params={"fields": "storageQuota"},
        headers={"Authorization": f"Bearer {access_token}"},
        timeout=15,
    )
    if resp.status_code >= 400:
        return None, None
    sq = (resp.json() or {}).get("storageQuota") or {}
    limit = int(sq["limit"]) if sq.get("limit") is not None else None
    usage = int(sq["usage"]) if sq.get("usage") is not None else None
    return limit, usage


def archive_bytes_to_google_drive(
    db: DatabaseManager,
    config: AppConfig,
    *,
    data: bytes,
    filename: str,
    mime_type: str,
    category_folder: str,
    user_id: str,
    media_asset_id: str | None = None,
    session: requests.Session | None = None,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Explicitly archive an approved business asset or backup to the single dedicated Google Drive folder."""
    if category_folder not in DEDICATED_SUBFOLDERS:
        return False, f"Invalid Google Drive archive category: {category_folder}", None

    # Step 1: Financial Protection gate (blocks immediately if disabled by default or emergency switch active)
    pre_decision = evaluate_operation(
        db,
        config,
        provider_key="google_drive_existing",
        operation="archive_to_drive",
        user_id=user_id,
        estimated_cost_usd=0.0,
        pricing_verified_free=True,
        required_storage_bytes=len(data),
    )
    if not pre_decision.allowed:
        return False, pre_decision.reason_my, {"reason_code": pre_decision.reason_code}

    if not (config.google_drive_folder_id and config.google_drive_access_token):
        return (
            False,
            "Google Drive OAuth ခွင့်ပြုချက် သို့မဟုတ် သီးသန့် Sabei ဖိုင်တွဲ ID မသတ်မှတ်ရသေးပါ။",
            {"reason_code": "google_drive_awaiting_authorization"},
        )

    # Step 2: SHA-256 duplicate prevention
    sha = hashlib.sha256(data).hexdigest()
    existing = db.fetch_one("SELECT * FROM google_drive_files WHERE sha256 = ? AND category_folder = ?", (sha, category_folder))
    if existing:
        return True, "ဤဖိုင်ကို Google Drive တွင် သိမ်းဆည်းပြီးသား ဖြစ်ပါသည် (မိတ္တူထပ်မပွားပါ)။", {"duplicate": True, "record": existing}

    # Step 3: Verify existing Google One storage capacity BEFORE uploading (never purchase storage!)
    sess = session or requests.Session()
    limit_b, used_b = _fetch_drive_quota_bytes(config.google_drive_access_token, session=sess)
    if limit_b is None or used_b is None:
        return False, "Google Drive လက်ကျန်သိုလှောင်မှုပမာဏကို စစ်ဆေး၍မရသဖြင့် ဘေးကင်းရေးအရ Upload ကို ရပ်တန့်ထားပါသည်။", {"reason_code": "quota_check_failed"}

    available_b = max(0, (limit_b - used_b) - SAFETY_FREE_MARGIN_BYTES)
    cap_decision = evaluate_operation(
        db,
        config,
        provider_key="google_drive_existing",
        operation="archive_to_drive_upload",
        user_id=user_id,
        estimated_cost_usd=0.0,
        pricing_verified_free=True,
        required_storage_bytes=len(data),
        available_storage_bytes=available_b,
    )
    if not cap_decision.allowed:
        return False, cap_decision.reason_my, {"reason_code": cap_decision.reason_code, "available_bytes": available_b}

    # Step 4: Upload privately into dedicated Sabei folder with YYYY-MM date prefix
    date_prefix = datetime.now(timezone.utc).strftime("%Y-%m")
    organized_name = f"{DEDICATED_SUBFOLDERS[category_folder]}_{date_prefix}_{filename}"
    meta = {
        "name": organized_name,
        "parents": [config.google_drive_folder_id],
        "appProperties": {"sabei_category": category_folder, "sabei_sha256": sha[:32]},
    }
    boundary = "sabei_drive_multipart_boundary"
    body = (
        f"--{boundary}\r\n"
        f"Content-Type: application/json; charset=UTF-8\r\n\r\n"
        f"{json.dumps(meta)}\r\n"
        f"--{boundary}\r\n"
        f"Content-Type: {mime_type}\r\n\r\n"
    ).encode("utf-8") + data + f"\r\n--{boundary}--".encode("utf-8")

    resp = sess.post(
        "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,size",
        data=body,
        headers={
            "Authorization": f"Bearer {config.google_drive_access_token}",
            "Content-Type": f"multipart/related; boundary={boundary}",
        },
        timeout=45,
    )
    if resp.status_code >= 400:
        return False, f"Google Drive သိမ်းဆည်းမှု မအောင်မြင်ပါ (HTTP {resp.status_code})။", {"reason_code": f"http_{resp.status_code}"}

    payload = resp.json()
    drive_file_id = payload.get("id", "")
    rec_id = new_id("gdf")
    now = utc_now_iso()
    db.execute(
        """
        INSERT INTO google_drive_files (
            id, media_asset_id, category_folder, drive_file_id, drive_folder_id,
            file_name, mime_type, file_size_bytes, sha256, archived_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (rec_id, media_asset_id, category_folder, drive_file_id, config.google_drive_folder_id, organized_name, mime_type, len(data), sha, user_id, now),
    )
    if media_asset_id:
        db.execute("UPDATE media_assets SET google_drive_file_id = ?, is_ephemeral = 0, updated_at = ? WHERE id = ?", (drive_file_id, now, media_asset_id))
    db.record_audit("gdrive.archive", "google_drive_file", rec_id, user_id=user_id, details={"category": category_folder, "drive_file_id": drive_file_id})
    return True, "Google Drive ရှိ သီးသန့် Sabei ဖိုင်တွဲထဲသို့ လုံခြုံစွာ သိမ်းဆည်းပြီးပါပြီ။", {
        "duplicate": False,
        "record": db.fetch_one("SELECT * FROM google_drive_files WHERE id = ?", (rec_id,)),
    }
