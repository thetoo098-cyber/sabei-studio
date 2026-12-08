"""Lightweight Image Studio, Official Logo Placement & Ephemeral Temporary Image Processing (v1.2).

Server-side video transcoding/watermarking & FFmpeg have been removed (Section 3):
Mother edits videos directly using her preferred video app with the official downloadable
Sabei PNG logo, while Sabei Studio handles video scripts, ideas, TikTok analytics, and browser image branding.
"""

from __future__ import annotations

import hashlib
import io
import json
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from ..config import AppConfig
from ..db import DatabaseManager, new_id, utc_now_iso
from ..security import sanitize_filename, validate_image_bytes
from .financial_guard import evaluate_operation
from .resource_guard import MAX_SERVER_IMAGE_DIMENSION
from .similarity_engine import compute_image_dhash
from .storage_service import LocalStorageBackend, StorageBackend, StorageLimitExceededError, create_storage_backend

EXPORT_PRESETS: dict[str, dict[str, Any]] = {
    "fb_portrait": {"label_my": "Facebook ပို့စ် (4:5 Portrait — 1080×1350)", "width": 1080, "height": 1350, "platform": "facebook"},
    "fb_square": {"label_my": "Facebook စတုရန်းပုံ (1:1 Square — 1080×1080)", "width": 1080, "height": 1080, "platform": "facebook"},
    "fb_landscape": {"label_my": "Facebook အလျားလိုက် (16:9 — 1280×720)", "width": 1280, "height": 720, "platform": "facebook"},
    "tiktok_vertical": {"label_my": "TikTok / Reels / Story (9:16 — 1080×1920)", "width": 1080, "height": 1920, "platform": "tiktok"},
    "thumbnail_hd": {"label_my": "ဗီဒီယို မျက်နှာဖုံး (1280×720)", "width": 1280, "height": 720, "platform": "all"},
}

LOGO_POSITIONS = {"top_left", "top_right", "bottom_left", "bottom_right", "top_center", "auto_smart"}


def cleanup_expired_ephemeral_media(
    db: DatabaseManager,
    storage: StorageBackend,
    *,
    ttl_minutes: int | None = None,
) -> dict[str, int]:
    """Purge expired temporary media files from disk while preserving lightweight metadata in DB (Section 12)."""
    res = storage.cleanup_expired_files(ttl_minutes=ttl_minutes)
    if res.get("removed_files", 0) > 0:
        now = utc_now_iso()
        db.execute(
            "UPDATE media_assets SET file_cleaned_at = ?, updated_at = ? WHERE is_ephemeral = 1 AND file_cleaned_at IS NULL AND expires_at IS NOT NULL AND expires_at <= ?",
            (now, now, now),
        )
    return res


def get_official_logo_path(db: DatabaseManager, config: AppConfig, variant_id: str | None = None) -> Path | None:
    if variant_id:
        row = db.fetch_one("SELECT file_path FROM brand_assets WHERE id = ? AND is_archived = 0", (variant_id,))
        if row and row.get("file_path") and Path(row["file_path"]).exists():
            return Path(row["file_path"])
    row = db.fetch_one(
        "SELECT file_path FROM brand_assets WHERE is_official_default = 1 AND asset_type IN ('logo_transparent', 'logo_original') AND is_archived = 0 ORDER BY asset_type DESC LIMIT 1"
    )
    if row and row.get("file_path") and Path(row["file_path"]).exists():
        return Path(row["file_path"])
    fallback = config.brand_assets_dir / "sabei_official_logo_transparent.png"
    if fallback.exists():
        return fallback
    fallback_jpg = config.brand_assets_dir / "sabei_official_logo.jpg"
    return fallback_jpg if fallback_jpg.exists() else None


def compute_image_quality_metrics(image_path: Path) -> dict[str, Any]:
    with Image.open(image_path) as img:
        w, h = img.size
        gray = img.convert("L")
        arr = np.asarray(gray, dtype=np.float32)
        gx = np.diff(arr, axis=1)
        gy = np.diff(arr, axis=0)
        sharpness = float(np.var(gx) + np.var(gy))
        brightness = float(np.mean(arr))
        hist_counts, _ = np.histogram(arr, bins=8, range=(0, 256))
    return {
        "width": w,
        "height": h,
        "mean_brightness": round(brightness, 1),
        "sharpness_index": round(sharpness, 1),
        "is_low_resolution": w < 720 or h < 720,
        "is_possibly_blurry": sharpness < 65.0,
        "histogram_8bin": [int(c) for c in hist_counts],
    }


def read_media_asset_bytes(asset: dict[str, Any], storage: StorageBackend, version: str = "processed") -> tuple[bytes | None, str]:
    """Retrieve original, processed, or thumbnail bytes cleanly via StorageBackend (cloud or local)."""
    key_candidates: list[tuple[str | None, str | None, str]] = []
    if version == "thumbnail":
        key_candidates.append((asset.get("thumbnail_storage_key"), asset.get("thumbnail_path"), "image/jpeg"))
    elif version == "processed":
        proc_mime = "image/jpeg" if asset["media_type"] == "image" else asset["mime_type"]
        key_candidates.append((asset.get("processed_storage_key"), asset.get("processed_path"), proc_mime))
    key_candidates.append((asset.get("storage_key"), asset.get("stored_path"), asset["mime_type"]))

    for skey, lpath, mime in key_candidates:
        if skey:
            data = storage.get_bytes(skey)
            if data is not None:
                return data, mime
        if lpath and Path(lpath).is_file():
            return Path(lpath).read_bytes(), mime
    return None, asset["mime_type"]


def save_uploaded_media(
    db: DatabaseManager,
    config: AppConfig,
    *,
    file_bytes: bytes,
    filename: str,
    user_id: str,
    storage: StorageBackend | None = None,
    is_property_photo: bool = False,
    alt_text_my: str = "",
) -> tuple[bool, str, dict[str, Any] | None]:
    store = storage or create_storage_backend(config, is_demo=db.is_demo)
    # Clean expired temporary files first so expired media does not occupy free allowance
    cleanup_expired_ephemeral_media(db, store)

    clean_name = sanitize_filename(filename)
    ext = Path(clean_name).suffix.lower()

    # Section 3: Server-side video uploads & rendering removed; images only
    if ext in {".mp4", ".mov", ".webm", ".m4v", ".avi", ".mkv"}:
        return (
            False,
            "ဆာဗာပေါ်တွင် ဗီဒီယိုဖိုင် တင်သွင်းပြင်ဆင်ခြင်း မပြုလုပ်တော့ပါ။ တရားဝင် စံပယ် PNG အမှတ်တံဆိပ်ကို ဒေါင်းလုဒ်ဆွဲ၍ သင့်ဗီဒီယိုအက်ပ်တွင် တိုက်ရိုက်ထည့်သွင်းနိုင်ပါသည်။",
            None,
        )

    ok, err, mime = validate_image_bytes(file_bytes, clean_name, max_mb=config.max_image_upload_mb)
    media_type = "image"

    if not ok:
        return False, err, None

    # Audit #2: Enforce ACTUAL storage limit via FinancialGuard BEFORE writing a single byte!
    avail_bytes = store.available_bytes()
    prov_key = "supabase_free_storage" if store.backend_name == "supabase" else "ephemeral_local_media"
    fin_decision = evaluate_operation(
        db,
        config,
        provider_key=prov_key,
        operation="media_upload",
        user_id=user_id,
        estimated_cost_usd=0.0,
        pricing_verified_free=True,
        required_storage_bytes=len(file_bytes),
        available_storage_bytes=avail_bytes,
    )
    if not fin_decision.allowed:
        return False, fin_decision.reason_my, {"storage_limit_exceeded": True, "reason_code": fin_decision.reason_code}

    sha = hashlib.sha256(file_bytes).hexdigest()
    media_id = new_id("med")
    orig_key = f"originals/{media_id}_orig{ext}"
    try:
        store.put_bytes(orig_key, file_bytes, content_type=mime)
    except StorageLimitExceededError as exc:
        return False, "လက်ရှိ သိုလှောင်မှုပမာဏ ပြည့်နေသဖြင့် ဖိုင်မတင်နိုင်ပါ။ ယာယီဖိုင်ဟောင်းများကို ရှင်းလင်းပြီးမှ ပြန်စမ်းပါ။", {
            "storage_limit_exceeded": True,
            "reason_code": "storage_limit_exceeded",
            "detail": str(exc),
        }

    local_orig_path = (
        str(store.resolve_local_path(orig_key))
        if isinstance(store, LocalStorageBackend)
        else ""
    )

    width = height = None
    thumb_key = ""
    thumb_path = None
    dhash = None
    meta: dict[str, Any] = {}

    if media_type == "image":
        try:
            with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
                tf.write(file_bytes)
                tmp_path = Path(tf.name)
            try:
                with Image.open(tmp_path) as img:
                    img = ImageOps.exif_transpose(img)
                    width, height = img.size
                    thumb = img.copy()
                    thumb.thumbnail((420, 420), Image.Resampling.LANCZOS)
                    tbuf = io.BytesIO()
                    thumb.convert("RGB").save(tbuf, format="JPEG", quality=82)
                    thumb_key = f"thumbnails/{media_id}_thumb.jpg"
                    try:
                        store.put_bytes(thumb_key, tbuf.getvalue(), content_type="image/jpeg")
                    except StorageLimitExceededError:
                        thumb_key = ""
                    if thumb_key and isinstance(store, LocalStorageBackend):
                        thumb_path = str(store.resolve_local_path(thumb_key))
                dhash = compute_image_dhash(tmp_path)
                meta["quality"] = compute_image_quality_metrics(tmp_path)
            finally:
                tmp_path.unlink(missing_ok=True)
        except Exception:
            store.delete(orig_key)
            return False, "ပုံဖိုင်ကို ဖွင့်၍မရပါ။ ပျက်စီးနေသော ဖိုင်ဖြစ်နိုင်ပါသည်။", None

    now = utc_now_iso()
    expires_at = (
        (datetime.now(timezone.utc) + timedelta(minutes=config.ephemeral_media_ttl_minutes)).replace(microsecond=0).isoformat()
        if store.is_ephemeral
        else None
    )
    db.execute(
        """
        INSERT INTO media_assets (
            id, media_type, original_filename, stored_path, thumbnail_path, mime_type,
            file_size_bytes, width, height, sha256, perceptual_hash,
            has_official_logo, is_property_photo, integrity_verified, alt_text_my,
            metadata_json, storage_backend, storage_key, thumbnail_storage_key, retention_days,
            is_ephemeral, expires_at, uploaded_by, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            media_id, media_type, clean_name, local_orig_path, thumb_path, mime,
            len(file_bytes), width, height, sha, dhash,
            1 if is_property_photo else 0, alt_text_my, json.dumps(meta, ensure_ascii=False),
            store.backend_name, orig_key, thumb_key, config.media_retention_days,
            1 if store.is_ephemeral else 0, expires_at,
            user_id, now, now,
        ),
    )
    db.record_audit("media.upload", "media_asset", media_id, user_id=user_id, details={"filename": clean_name, "type": media_type, "storage": store.backend_name})
    return True, "ဖိုင်တင်သွင်းပြီးပါပြီ။", db.fetch_one("SELECT * FROM media_assets WHERE id = ?", (media_id,))


def choose_smart_logo_position(image: Image.Image, platform: str = "facebook", logo_w: int = 120, logo_h: int = 120, margin: int = 24) -> dict[str, Any]:
    w, h = image.size
    gray = np.asarray(image.convert("L"), dtype=np.float32)
    if platform == "tiktok" and h > w:
        candidates = {
            "top_left": (margin, max(margin, int(h * 0.08))),
            "top_right": (max(margin, w - logo_w - margin), max(margin, int(h * 0.08))),
            "top_center": (max(margin, (w - logo_w) // 2), max(margin, int(h * 0.08))),
        }
    else:
        candidates = {
            "top_right": (max(margin, w - logo_w - margin), margin),
            "top_left": (margin, margin),
            "bottom_right": (max(margin, w - logo_w - margin), max(margin, h - logo_h - margin)),
            "bottom_left": (margin, max(margin, h - logo_h - margin)),
        }

    scores: dict[str, dict[str, Any]] = {}
    for pos, (x, y) in candidates.items():
        x2 = min(w, x + logo_w)
        y2 = min(h, y + logo_h)
        patch = gray[max(0, y):max(1, y2), max(0, x):max(1, x2)]
        if patch.size < 4:
            busy, mean_lum = 9999.0, 128.0
        else:
            gx, gy = np.diff(patch, axis=1), np.diff(patch, axis=0)
            busy = float(np.mean(np.abs(gx)) + np.mean(np.abs(gy)))
            mean_lum = float(np.mean(patch))
        pos_bias = -1.5 if pos == "top_right" else (-0.8 if pos == "top_left" else 0.0)
        scores[pos] = {"x": int(x), "y": int(y), "busyness": round(busy, 2), "mean_brightness": round(mean_lum, 1), "cost": round(busy + pos_bias, 2)}

    best_pos = min(scores.keys(), key=lambda k: scores[k]["cost"])
    return {
        "selected_position": best_pos,
        "coords": (scores[best_pos]["x"], scores[best_pos]["y"]),
        "candidates": scores,
        "platform_safe_zone": "tiktok_9_16_top" if (platform == "tiktok" and h > w) else "standard_margins",
        "reason_my": f"ပုံ၏ အဓိကအစိတ်အပိုင်းများကို မဖုံးအုပ်စေရန် အရှင်းလင်းဆုံးထောင့် ({best_pos}) ကို အလိုအလျောက် ရွေးချယ်ထားပါသည်။",
    }


def process_image_asset(
    db: DatabaseManager,
    config: AppConfig,
    media_id: str,
    user_id: str,
    *,
    storage: StorageBackend | None = None,
    brightness: float = 1.0,
    contrast: float = 1.0,
    saturation: float = 1.0,
    sharpness: float = 1.0,
    warmth: float = 0.0,
    denoise: bool = False,
    auto_enhance: bool = False,
    rotate_degrees: float = 0.0,
    export_preset: str | None = None,
    pad_instead_of_crop: bool = False,
    apply_logo: bool = True,
    logo_position: str = "auto_smart",
    logo_scale_pct: float = 14.0,
    logo_opacity: float = 0.92,
    margin_pct: float = 3.5,
    platform_hint: str = "facebook",
    logo_variant_id: str | None = None,
    quality_jpeg: int = 90,
) -> tuple[bool, str, dict[str, Any] | None]:
    store = storage or create_storage_backend(config)
    asset = db.fetch_one("SELECT * FROM media_assets WHERE id = ? AND is_archived = 0", (media_id,))
    if not asset or asset["media_type"] != "image":
        return False, "ဓာတ်ပုံဖိုင်ကို မတွေ့ပါ။", None

    orig_bytes, _ = read_media_asset_bytes(asset, store, version="original")
    if orig_bytes is None:
        return False, "မူရင်းပုံဖိုင် ပျောက်ဆုံးနေပါသည်။", None

    with Image.open(io.BytesIO(orig_bytes)) as src:
        img = ImageOps.exif_transpose(src).convert("RGBA")
        # Protect 512 MB free host RAM by safely downscaling oversized raw camera images
        if max(img.size) > MAX_SERVER_IMAGE_DIMENSION:
            img.thumbnail((MAX_SERVER_IMAGE_DIMENSION, MAX_SERVER_IMAGE_DIMENSION), Image.Resampling.LANCZOS)

    if abs(float(rotate_degrees)) > 0.01:
        img = img.rotate(-float(rotate_degrees), resample=Image.Resampling.BICUBIC, expand=True, fillcolor=(247, 245, 240, 255))

    if export_preset and export_preset in EXPORT_PRESETS:
        preset = EXPORT_PRESETS[export_preset]
        tw, th = preset["width"], preset["height"]
        img = ImageOps.pad(img, (tw, th), method=Image.Resampling.LANCZOS, color=(247, 245, 240, 255)) if pad_instead_of_crop else ImageOps.fit(img, (tw, th), method=Image.Resampling.LANCZOS)

    rgb = img.convert("RGB")
    if auto_enhance:
        rgb = ImageOps.autocontrast(rgb, cutoff=1)
        rgb = ImageEnhance.Contrast(rgb).enhance(1.06)
        rgb = ImageEnhance.Color(rgb).enhance(1.05)
        rgb = ImageEnhance.Sharpness(rgb).enhance(1.12)

    if abs(brightness - 1.0) > 0.01:
        rgb = ImageEnhance.Brightness(rgb).enhance(max(0.5, min(1.6, float(brightness))))
    if abs(contrast - 1.0) > 0.01:
        rgb = ImageEnhance.Contrast(rgb).enhance(max(0.5, min(1.6, float(contrast))))
    if abs(saturation - 1.0) > 0.01:
        rgb = ImageEnhance.Color(rgb).enhance(max(0.2, min(1.8, float(saturation))))
    if abs(sharpness - 1.0) > 0.01:
        rgb = ImageEnhance.Sharpness(rgb).enhance(max(0.5, min(2.0, float(sharpness))))
    if abs(warmth) > 0.01:
        arr = np.asarray(rgb, dtype=np.float32)
        shift = max(-25.0, min(25.0, float(warmth) * 20.0))
        arr[:, :, 0] = np.clip(arr[:, :, 0] + shift, 0, 255)
        arr[:, :, 2] = np.clip(arr[:, :, 2] - shift, 0, 255)
        rgb = Image.fromarray(arr.astype(np.uint8), mode="RGB")
    if denoise:
        rgb = rgb.filter(ImageFilter.MedianFilter(size=3))

    out_rgba = rgb.convert("RGBA")

    logo_info: dict[str, Any] = {"applied": False}
    if apply_logo:
        logo_path = get_official_logo_path(db, config, variant_id=logo_variant_id)
        if not logo_path:
            return False, "စံပယ် တရားဝင် အမှတ်တံဆိပ်ဖိုင် မတွေ့ပါ။", None
        with Image.open(logo_path) as logo_src:
            logo = logo_src.convert("RGBA")
        w, h = out_rgba.size
        target_logo_w = max(48, int(round(min(w, h) * (max(6.0, min(28.0, float(logo_scale_pct))) / 100.0))))
        target_logo_h = max(48, int(round(target_logo_w * (logo.height / max(1, logo.width)))))
        logo_resized = logo.resize((target_logo_w, target_logo_h), Image.Resampling.LANCZOS)

        op = max(0.2, min(1.0, float(logo_opacity)))
        if op < 0.999:
            alpha = logo_resized.getchannel("A").point(lambda p: int(round(p * op)))
            logo_resized.putalpha(alpha)

        margin = max(12, int(round(min(w, h) * (max(1.0, min(10.0, float(margin_pct))) / 100.0))))
        pos_req = logo_position if logo_position in LOGO_POSITIONS else "auto_smart"
        if pos_req == "auto_smart":
            smart = choose_smart_logo_position(out_rgba, platform=platform_hint, logo_w=target_logo_w, logo_h=target_logo_h, margin=margin)
            px, py = smart["coords"]
            chosen_pos = smart["selected_position"]
            logo_info["smart_analysis"] = smart
        else:
            chosen_pos = pos_req
            pos_map = {
                "top_left": (margin, margin),
                "top_right": (max(margin, w - target_logo_w - margin), margin),
                "bottom_left": (margin, max(margin, h - target_logo_h - margin)),
                "bottom_right": (max(margin, w - target_logo_w - margin), max(margin, h - target_logo_h - margin)),
                "top_center": (max(margin, (w - target_logo_w) // 2), margin),
            }
            px, py = pos_map[chosen_pos]

        out_rgba.alpha_composite(logo_resized, dest=(px, py))
        logo_info.update({"applied": True, "position": chosen_pos, "logo_size": [target_logo_w, target_logo_h], "opacity": op, "logo_source": logo_path.name})

    last_rev = db.fetch_one("SELECT MAX(version_number) AS mx FROM media_revisions WHERE media_asset_id = ?", (media_id,))
    next_ver = int((last_rev or {}).get("mx") or 0) + 1
    out_buf = io.BytesIO()
    out_rgba.convert("RGB").save(out_buf, format="JPEG", quality=max(60, min(98, int(quality_jpeg))), optimize=True)
    proc_key = f"processed/{media_id}_v{next_ver}.jpg"
    try:
        store.put_bytes(proc_key, out_buf.getvalue(), content_type="image/jpeg")
    except StorageLimitExceededError:
        return False, "သိုလှောင်မှုပမာဏ ပြည့်နေသဖြင့် ပြင်ပြီးပုံ မသိမ်းနိုင်ပါ။ ယာယီဖိုင်ဟောင်းများကို ရှင်းလင်းပါ။", {"storage_limit_exceeded": True}
    local_proc_path = str(store.resolve_local_path(proc_key)) if isinstance(store, LocalStorageBackend) else ""

    now = utc_now_iso()
    params_record = {
        "brightness": brightness, "contrast": contrast, "saturation": saturation,
        "sharpness": sharpness, "warmth": warmth, "denoise": denoise,
        "auto_enhance": auto_enhance, "rotate_degrees": rotate_degrees,
        "export_preset": export_preset, "logo": logo_info,
    }
    integrity_note = (
        "Property photo integrity preserved: natural photographic adjustments + official Sabei logo only."
        if asset.get("is_property_photo")
        else "Standard marketing image processing + official Sabei branding."
    )
    db.execute(
        """
        INSERT INTO media_revisions (id, media_asset_id, version_number, operation_type, parameters_json, output_path, integrity_note, created_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (new_id("mrv"), media_id, next_ver, "enhance_and_brand" if apply_logo else "enhance_only", json.dumps(params_record, ensure_ascii=False), local_proc_path or proc_key, integrity_note, user_id, now),
    )
    db.execute(
        "UPDATE media_assets SET processed_path = ?, processed_storage_key = ?, has_official_logo = ?, updated_at = ? WHERE id = ?",
        (local_proc_path, proc_key, 1 if apply_logo else 0, now, media_id),
    )
    db.record_audit("media.process", "media_asset", media_id, user_id=user_id, details={"version": next_ver, "logo_applied": apply_logo})
    updated = db.fetch_one("SELECT * FROM media_assets WHERE id = ?", (media_id,))
    return True, "ပုံပြင်ဆင်ခြင်းနှင့် အမှတ်တံဆိပ်ထည့်ခြင်း ပြီးဆုံးပါပြီ။", {"asset": updated, "logo_info": logo_info, "version": next_ver}


def reset_media_to_original(db: DatabaseManager, media_id: str, user_id: str) -> dict[str, Any] | None:
    asset = db.fetch_one("SELECT * FROM media_assets WHERE id = ?", (media_id,))
    if not asset:
        return None
    db.execute("UPDATE media_assets SET processed_path = NULL, processed_storage_key = '', has_official_logo = 0, updated_at = ? WHERE id = ?", (utc_now_iso(), media_id))
    db.record_audit("media.reset_original", "media_asset", media_id, user_id=user_id)
    return db.fetch_one("SELECT * FROM media_assets WHERE id = ?", (media_id,))
