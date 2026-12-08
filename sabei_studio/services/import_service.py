"""Data Import Centre for SABEI STUDIO v1.0 (Section 18).

Supports CSV, Excel (.xlsx), and JSON analytics/historical post imports with:
- Automatic & custom column mapping
- Validation & preview before commit
- Duplicate detection (by platform+external_post_id or exact normalized caption+date)
- Strict preservation of None vs 0 (missing cells NEVER silently become 0!)
- Provenance tracking & platform templates
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from typing import Any

import openpyxl

from ..db import DatabaseManager, new_id, utc_now_iso
from .similarity_engine import normalize_burmese_text, text_exact_hash

STANDARD_COLUMN_ALIASES: dict[str, list[str]] = {
    "external_post_id": ["post id", "post_id", "video id", "video_id", "id", "external_post_id"],
    "title": ["title", "headline", "post title", "video title", "ခေါင်းစဉ်"],
    "caption": ["description", "caption", "message", "post message", "text", "video_description", "စာသား"],
    "published_at": ["publish time", "published_at", "date", "created_time", "post time", "create time", "ရက်စွဲ"],
    "permalink": ["permalink", "url", "link", "post link", "video link"],
    "content_format": ["post type", "content_format", "format", "type"],
    "category": ["category", "topic", "အမျိုးအစား"],
    "views": ["views", "video views", "media views", "post_media_view", "plays", "3-second video views"],
    "reach": ["reach", "accounts reached", "people reached"],
    "reactions_likes": ["reactions", "likes", "reactions_likes", "total likes", "like_count"],
    "comments": ["comments", "comment_count", "total comments"],
    "shares": ["shares", "share_count", "total shares"],
    "saves": ["saves", "bookmarks", "saved"],
    "video_duration_seconds": ["duration", "video_duration_seconds", "length (sec)"],
    "avg_watch_time_seconds": ["average watch time", "avg_watch_time_seconds", "avg watch time"],
    "observation_window": ["observation_window", "window"],
}


def _parse_optional_int(val: Any) -> int | None:
    if val is None:
        return None
    s = str(val).strip().replace(",", "")
    if s == "" or s.lower() in {"n/a", "na", "null", "none", "-", "—"}:
        return None
    try:
        return int(round(float(s)))
    except ValueError:
        return None


def _parse_optional_float(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip().replace(",", "").replace("%", "")
    if s == "" or s.lower() in {"n/a", "na", "null", "none", "-", "—"}:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _parse_iso_or_date(val: Any) -> str:
    s = str(val or "").strip()
    if not s:
        return utc_now_iso()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%m/%d/%Y %H:%M", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            dt = datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
            return dt.isoformat()
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.isoformat()
    except Exception:
        return utc_now_iso()


def parse_upload_rows(file_bytes: bytes, filename: str) -> tuple[list[str], list[dict[str, Any]]]:
    lower = (filename or "").lower()
    if lower.endswith(".json"):
        data = json.loads(file_bytes.decode("utf-8-sig"))
        rows = data if isinstance(data, list) else data.get("records") or data.get("posts") or []
        if not rows:
            return [], []
        cols = list(rows[0].keys())
        return cols, [dict(r) for r in rows]

    if lower.endswith(".xlsx"):
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=True)
        ws = wb.active
        all_rows = list(ws.iter_rows(values_only=True))
        if not all_rows:
            return [], []
        headers = [str(h or f"col_{i}").strip() for i, h in enumerate(all_rows[0])]
        records = []
        for row in all_rows[1:]:
            if all(v is None or str(v).strip() == "" for v in row):
                continue
            records.append({headers[i]: (row[i] if i < len(row) else None) for i in range(len(headers))})
        return headers, records

    # Default: CSV (UTF-8 with optional BOM)
    text = file_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    headers = list(reader.fieldnames or [])
    return headers, [dict(r) for r in reader]


def suggest_column_mapping(headers: list[str]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    lower_headers = {h.strip().lower(): h for h in headers}
    for canonical, aliases in STANDARD_COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in lower_headers:
                mapping[canonical] = lower_headers[alias]
                break
    return mapping


def preview_and_validate_import(
    db: DatabaseManager,
    rows: list[dict[str, Any]],
    platform: str,
    column_mapping: dict[str, str],
) -> dict[str, Any]:
    normalized_records: list[dict[str, Any]] = []
    duplicates = 0
    invalid = 0

    for idx, raw in enumerate(rows, start=1):
        def get_col(key: str) -> Any:
            col = column_mapping.get(key)
            return raw.get(col) if col else None

        ext_id = str(get_col("external_post_id") or "").strip()
        title = str(get_col("title") or "").strip()
        caption = str(get_col("caption") or "").strip()
        if not title and not caption:
            invalid += 1
            continue
        if not title:
            title = caption[:80]
        if not caption:
            caption = title
        pub_at = _parse_iso_or_date(get_col("published_at"))
        cap_hash = text_exact_hash(caption)

        is_dup = False
        if ext_id:
            if db.fetch_one("SELECT id FROM published_posts WHERE platform = ? AND external_post_id = ?", (platform, ext_id)):
                is_dup = True
        if not is_dup:
            if db.fetch_one("SELECT id FROM published_posts WHERE platform = ? AND caption_hash = ? AND substr(published_at, 1, 10) = ?", (platform, cap_hash, pub_at[:10])):
                is_dup = True
        if is_dup:
            duplicates += 1

        normalized_records.append({
            "row_number": idx,
            "external_post_id": ext_id,
            "title": title,
            "caption": caption,
            "published_at": pub_at,
            "permalink": str(get_col("permalink") or "").strip(),
            "content_format": str(get_col("content_format") or ("short_video" if platform == "tiktok" else "post")).strip(),
            "category": str(get_col("category") or "general_education").strip(),
            "views": _parse_optional_int(get_col("views")),
            "reach": _parse_optional_int(get_col("reach")),
            "reactions_likes": _parse_optional_int(get_col("reactions_likes")),
            "comments": _parse_optional_int(get_col("comments")),
            "shares": _parse_optional_int(get_col("shares")),
            "saves": _parse_optional_int(get_col("saves")),
            "video_duration_seconds": _parse_optional_float(get_col("video_duration_seconds")),
            "avg_watch_time_seconds": _parse_optional_float(get_col("avg_watch_time_seconds")),
            "observation_window": str(get_col("observation_window") or "lifetime").strip() or "lifetime",
            "is_duplicate": is_dup,
        })

    return {
        "total_rows": len(rows),
        "valid_rows": len(normalized_records),
        "duplicate_rows": duplicates,
        "invalid_rows": invalid,
        "preview": normalized_records[:20],
        "normalized_records": normalized_records,
    }


def commit_import_records(
    db: DatabaseManager,
    records: list[dict[str, Any]],
    *,
    platform: str,
    user_id: str,
    skip_duplicates: bool = True,
    source_label: str = "imported_file",
) -> dict[str, Any]:
    now = utc_now_iso()
    acc_id = "soc_facebook_sabei" if platform == "facebook" else "soc_tiktok_sabei"
    inserted = skipped = updated = 0

    for rec in records:
        ext_id = rec.get("external_post_id") or ""
        caption = rec.get("caption") or ""
        norm_cap = normalize_burmese_text(caption)
        cap_hash = text_exact_hash(caption)
        pub_at = rec.get("published_at") or now

        existing = None
        if ext_id:
            existing = db.fetch_one("SELECT id FROM published_posts WHERE platform = ? AND external_post_id = ?", (platform, ext_id))
        if not existing:
            existing = db.fetch_one(
                "SELECT id FROM published_posts WHERE platform = ? AND caption_hash = ? AND substr(published_at, 1, 10) = ?",
                (platform, cap_hash, pub_at[:10]),
            )

        if existing:
            if skip_duplicates:
                skipped += 1
                continue
            post_id = existing["id"]
            db.execute(
                "UPDATE published_posts SET title = ?, caption = ?, normalized_caption = ?, permalink = ?, category = ?, collected_at = ?, updated_at = ? WHERE id = ?",
                (rec["title"], caption, norm_cap, rec.get("permalink") or "", rec.get("category") or "general_education", now, now, post_id),
            )
            updated += 1
        else:
            post_id = new_id("pub")
            db.execute(
                """
                INSERT INTO published_posts (
                    id, social_account_id, platform, external_post_id, title, caption,
                    normalized_caption, caption_hash, published_at, permalink, content_format,
                    topic, category, video_duration_seconds, data_provenance, collected_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    post_id, acc_id, platform, ext_id or None, rec["title"], caption,
                    norm_cap, cap_hash, pub_at, rec.get("permalink") or "",
                    rec.get("content_format") or "post", rec["title"],
                    rec.get("category") or "general_education",
                    rec.get("video_duration_seconds"), source_label, now, now, now,
                ),
            )
            inserted += 1

        # Insert observation ONLY when at least one metric is actually provided (missing stays None, never 0!)
        has_any_metric = any(
            rec.get(k) is not None
            for k in ("views", "reach", "reactions_likes", "comments", "shares", "saves", "avg_watch_time_seconds")
        )
        if has_any_metric:
            db.execute(
                """
                INSERT INTO performance_observations (
                    id, published_post_id, observation_window, observed_at,
                    views, reach, reactions_likes, comments, shares, saves,
                    avg_watch_time_seconds, data_provenance, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("obs"), post_id, rec.get("observation_window") or "lifetime", now,
                    rec.get("views"), rec.get("reach"), rec.get("reactions_likes"),
                    rec.get("comments"), rec.get("shares"), rec.get("saves"),
                    rec.get("avg_watch_time_seconds"), source_label, now,
                ),
            )

    db.execute(
        """
        INSERT INTO synchronization_runs (
            id, provider_key, run_type, status, records_fetched, records_inserted,
            records_updated, records_skipped, started_at, finished_at
        ) VALUES (?, ?, 'file_import', 'success', ?, ?, ?, ?, ?, ?)
        """,
        (new_id("syn"), f"{platform}_import", len(records), inserted, updated, skipped, now, now),
    )
    db.record_audit("social.import_commit", "published_post", platform, user_id=user_id, details={"inserted": inserted, "updated": updated, "skipped": skipped})
    return {"inserted": inserted, "updated": updated, "skipped": skipped, "total": len(records)}


def get_csv_template(platform: str) -> str:
    if platform == "tiktok":
        return (
            "video_id,title,caption,published_at,permalink,category,views,likes,comments,shares,saves,video_duration_seconds,avg_watch_time_seconds,observation_window\n"
            "tt_example_1,ဂရန်မြေ စစ်ဆေးနည်း ၃ ချက်,ဂရန်မြေ ဝယ်ယူမီ စစ်ဆေးသင့်သည်များ,2026-11-20 19:00:00,https://www.tiktok.com/@sabei2017,property_documentation,12500,640,42,95,88,45,31.2,first_7d\n"
        )
    return (
        "post_id,title,caption,published_at,permalink,content_format,category,views,reach,reactions,comments,shares,observation_window\n"
        "fb_example_1,စရန်မချမီ စစ်ဆေးသင့်သည့် စာရွက်စာတမ်းများ,အိမ်ခြံမြေ စရန်မချမီ မူရင်းစာရွက်စာတမ်း စစ်ဆေးပါ။,2026-11-20 19:00:00,https://www.facebook.com/sabei.realestate1,educational_article,property_documentation,9400,7800,410,36,84,first_7d\n"
    )
