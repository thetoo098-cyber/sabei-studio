"""AI Assistant, Knowledge Base, Research Centre, Private Storage Media Studio, Tutorials & Admin Router (v1.1)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .. import __version__
from ..config import AppConfig
from ..db import DatabaseManager, new_id, utc_now_iso
from ..security import get_active_db, get_active_storage, require_auth, require_permission, validate_image_bytes
from ..seed_data import seed_isolated_demo_database
from ..services.ai_service import (
    generate_burmese_prompt,
    generate_content_draft_with_ai,
    get_ai_provider_status,
    get_ai_quota_settings,
    get_ai_quota_usage_snapshot,
    handle_assistant_message,
)
from ..services.decision_engine import validate_mcda_weights
from ..services.financial_guard import (
    PERMANENT_MAX_ADDITIONAL_SPEND_USD,
    get_financial_dashboard_summary,
    record_blocked_operation,
    set_emergency_integrations_disabled,
)
from ..services.google_drive_service import archive_bytes_to_google_drive, get_google_drive_status
from ..services.knowledge_research_service import (
    check_official_website_sync,
    create_research_article,
    list_knowledge,
    safe_fetch_url_metadata,
    upsert_knowledge,
)
from ..services.media_service import (
    EXPORT_PRESETS,
    cleanup_expired_ephemeral_media,
    get_official_logo_path,
    process_image_asset,
    read_media_asset_bytes,
    reset_media_to_original,
    save_uploaded_media,
)
from ..services.report_backup_service import create_safe_backup_zip, validate_backup_archive
from ..services.resource_guard import MAX_BATCH_BRAND_ITEMS, get_process_memory_metrics
from ..services.storage_service import StorageBackend
from ..services.tutorial_service import answer_tutorial_question, get_tutorial_by_slug, list_tutorials, update_tutorial

router = APIRouter(prefix="/api", tags=["ai_knowledge_media_admin"])


class AssistantChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    confirm_action: dict[str, Any] | None = None


class AIWriteRequest(BaseModel):
    topic: str = Field(..., min_length=1, max_length=500)
    platform: str = "facebook"
    content_format: str = "educational_article"
    tone: str = "educational"
    length: str = "medium"
    operation: str = "write"
    existing_text: str = ""


class PromptGenRequest(BaseModel):
    target_tool: str = "chatgpt_writing"
    topic: str = Field(..., min_length=1, max_length=500)
    platform: str = "facebook"
    tone: str = "educational"
    goal: str = "ပညာပေးခြင်းနှင့် ယုံကြည်မှုတည်ဆောက်ခြင်း"
    photo_task: str = ""


class KnowledgePayload(BaseModel):
    category: str = "educational_topics"
    title_my: str = Field(..., min_length=1, max_length=250)
    title_en: str = ""
    content_my: str = Field(..., min_length=1)
    content_en: str = ""
    tags: list[str] = Field(default_factory=list)
    source_name: str = ""
    source_url: str = ""
    verification_status: str = "verified"
    is_confidential: bool = False
    allow_external_ai: bool = False


class ResearchPayload(BaseModel):
    source_title: str = Field(..., min_length=1, max_length=300)
    publisher: str = Field(..., min_length=1, max_length=200)
    source_url: str = ""
    publication_date: str = ""
    jurisdiction: str = "Yangon Region"
    classification: str = "reported_information"
    verification_status: str = "unverified"
    summary_my: str = Field(..., min_length=1)
    applicability_notes_my: str = ""
    related_topics: list[str] = Field(default_factory=list)


class FetchUrlRequest(BaseModel):
    url: str


class ImageProcessRequest(BaseModel):
    brightness: float = 1.0
    contrast: float = 1.0
    saturation: float = 1.0
    sharpness: float = 1.0
    warmth: float = 0.0
    denoise: bool = False
    auto_enhance: bool = False
    rotate_degrees: float = 0.0
    export_preset: str | None = None
    pad_instead_of_crop: bool = False
    apply_logo: bool = True
    logo_position: str = "auto_smart"
    logo_scale_pct: float = 14.0
    logo_opacity: float = 0.92
    margin_pct: float = 3.5
    platform_hint: str = "facebook"
    logo_variant_id: str | None = None
    quality_jpeg: int = 90


class BatchBrandRequest(BaseModel):
    media_ids: list[str]
    logo_position: str = "auto_smart"
    logo_scale_pct: float = 14.0
    logo_opacity: float = 0.92
    platform_hint: str = "facebook"


class TutorialQuestionRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)


class WeightsUpdateRequest(BaseModel):
    weights: dict[str, float]


class AIControlsUpdateRequest(BaseModel):
    emergency_disabled: bool | None = None
    company_daily_limit: int | None = Field(default=None, ge=1, le=5000)
    employee_daily_limit: int | None = Field(default=None, ge=1, le=1000)
    monthly_request_limit: int | None = Field(default=None, ge=1, le=50000)
    allow_paid_apis: bool | None = None
    monthly_budget_usd: float | None = None


class EmergencySwitchRequest(BaseModel):
    emergency_integrations_disabled: bool


class ArchiveDriveRequest(BaseModel):
    category_folder: str = "approved_photos"


class DemoToggleRequest(BaseModel):
    enabled: bool


# ---------------------------------------------------------------------------
# AI Assistant, Writing Studio & Burmese Prompt Generator
# ---------------------------------------------------------------------------

@router.get("/ai/providers")
def ai_providers_route(
    request: Request,
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return get_ai_provider_status(db, request.app.state.config, user_id=user["id"])


@router.post("/ai/assistant")
def ai_assistant_route(
    payload: AssistantChatRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission("ai.use")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    res = handle_assistant_message(db, request.app.state.config, user, payload.message, confirm_action=payload.confirm_action)
    if res.get("quota_blocked"):
        raise HTTPException(status_code=429, detail=res["reply_my"])
    return res


@router.post("/ai/write")
def ai_write_route(
    payload: AIWriteRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission("ai.use")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    res = generate_content_draft_with_ai(
        db,
        request.app.state.config,
        topic=payload.topic,
        platform=payload.platform,
        content_format=payload.content_format,
        tone=payload.tone,
        length=payload.length,
        operation=payload.operation,
        existing_text=payload.existing_text,
        user_id=user["id"],
    )
    if res.get("quota_blocked"):
        raise HTTPException(status_code=429, detail=res["error_my"])
    return res


@router.post("/ai/prompt-generator")
def ai_prompt_gen_route(
    payload: PromptGenRequest,
    user: dict[str, Any] = Depends(require_permission("ai.use")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return generate_burmese_prompt(
        db,
        target_tool=payload.target_tool,
        topic=payload.topic,
        platform=payload.platform,
        tone=payload.tone,
        goal=payload.goal,
        photo_task=payload.photo_task,
    )


# ---------------------------------------------------------------------------
# Knowledge Base, Research Centre & Website Sync
# ---------------------------------------------------------------------------

@router.get("/knowledge")
def knowledge_list_route(
    q: str = "",
    category: str = "all",
    user: dict[str, Any] = Depends(require_permission("knowledge.view")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return {"entries": list_knowledge(db, query=q, category=category)}


@router.post("/knowledge")
def knowledge_create_route(
    payload: KnowledgePayload,
    user: dict[str, Any] = Depends(require_permission("knowledge.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return {"entry": upsert_knowledge(db, payload.model_dump(), user_id=user["id"])}


@router.put("/knowledge/{entry_id}")
def knowledge_update_route(
    entry_id: str,
    payload: KnowledgePayload,
    user: dict[str, Any] = Depends(require_permission("knowledge.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return {"entry": upsert_knowledge(db, payload.model_dump(), user_id=user["id"], entry_id=entry_id)}


@router.delete("/knowledge/{entry_id}")
def knowledge_delete_route(
    entry_id: str,
    user: dict[str, Any] = Depends(require_permission("knowledge.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    db.execute("DELETE FROM knowledge_entries WHERE id = ?", (entry_id,))
    db.record_audit("knowledge.delete", "knowledge_entry", entry_id, user_id=user["id"])
    return {"status": "deleted"}


@router.get("/research")
def research_list_route(
    verification_status: str = "all",
    user: dict[str, Any] = Depends(require_permission("research.view")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    sources = db.fetch_all("SELECT * FROM research_sources ORDER BY name")
    if verification_status != "all":
        articles = db.fetch_all("SELECT * FROM research_articles WHERE verification_status = ? ORDER BY retrieved_at DESC", (verification_status,))
    else:
        articles = db.fetch_all("SELECT * FROM research_articles ORDER BY retrieved_at DESC")
    return {"sources": sources, "articles": articles}


@router.post("/research")
def research_create_route(
    payload: ResearchPayload,
    user: dict[str, Any] = Depends(require_permission("research.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    ok, msg, art = create_research_article(db, payload.model_dump(), user_id=user["id"])
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "ok", "message_my": msg, "article": art}


@router.patch("/research/{article_id}/verify")
def research_verify_route(
    article_id: str,
    verification_status: str = "verified",
    user: dict[str, Any] = Depends(require_permission("research.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    if verification_status not in {"verified", "needs_review", "unverified", "outdated"}:
        raise HTTPException(status_code=400, detail="Invalid status.")
    db.execute(
        "UPDATE research_articles SET verification_status = ?, reviewed_by = ?, reviewed_at = ? WHERE id = ?",
        (verification_status, user["id"], utc_now_iso(), article_id),
    )
    return {"status": verification_status}


@router.post("/research/fetch-url")
def research_fetch_url_route(
    payload: FetchUrlRequest,
    user: dict[str, Any] = Depends(require_permission("research.edit")),
) -> dict[str, Any]:
    ok, msg, data = safe_fetch_url_metadata(payload.url)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "ok", "metadata": data}


@router.post("/website-sync/check")
def website_sync_check_route(
    user: dict[str, Any] = Depends(require_permission("company.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return check_official_website_sync(db, user_id=user["id"])


@router.get("/website-sync/reviews")
def website_sync_reviews_route(
    user: dict[str, Any] = Depends(require_permission("company.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    rows = db.fetch_all("SELECT * FROM website_sync_reviews ORDER BY fetched_at DESC LIMIT 10")
    return {"reviews": rows}


# ---------------------------------------------------------------------------
# Private Storage Media Studio & Brand Asset Library
# ---------------------------------------------------------------------------

@router.get("/media")
def list_media_assets(
    media_type: str = "all",
    q: str = "",
    request: Request = None,
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
    storage: StorageBackend = Depends(get_active_storage),
) -> dict[str, Any]:
    cleanup_expired_ephemeral_media(db, storage)
    clauses = ["is_archived = 0"]
    params: list[Any] = []
    if media_type != "all":
        clauses.append("media_type = ?")
        params.append(media_type)
    if q.strip():
        clauses.append("(original_filename LIKE ? OR alt_text_my LIKE ?)")
        like = f"%{q.strip()}%"
        params.extend([like, like])
    rows = db.fetch_all(f"SELECT * FROM media_assets WHERE {' AND '.join(clauses)} ORDER BY created_at DESC LIMIT 100", tuple(params))
    return {
        "assets": rows,
        "export_presets": EXPORT_PRESETS,
        "server_video_processing_removed": True,
        "storage": storage.usage_stats(),
        "permanent_storage_enabled": request.app.state.config.permanent_storage_enabled,
        "google_drive": get_google_drive_status(db, request.app.state.config),
    }


@router.post("/media/upload")
async def upload_media_route(
    file: UploadFile = File(...),
    is_property_photo: bool = Form(default=False),
    alt_text_my: str = Form(default=""),
    auto_brand: bool = Form(default=False),
    request: Request = None,
    user: dict[str, Any] = Depends(require_permission("media.upload")),
    db: DatabaseManager = Depends(get_active_db),
    storage: StorageBackend = Depends(get_active_storage),
) -> dict[str, Any]:
    raw = await file.read()
    config: AppConfig = request.app.state.config
    ok, msg, asset = save_uploaded_media(
        db, config, file_bytes=raw, filename=file.filename or "upload.jpg",
        user_id=user["id"], storage=storage, is_property_photo=is_property_photo, alt_text_my=alt_text_my,
    )
    if not ok or not asset:
        if isinstance(asset, dict) and asset.get("storage_limit_exceeded"):
            raise HTTPException(status_code=507, detail=msg)
        raise HTTPException(status_code=400, detail=msg)
    if auto_brand and asset["media_type"] == "image":
        ok_b, msg_b, res_b = process_image_asset(db, config, asset["id"], user_id=user["id"], storage=storage, apply_logo=True, logo_position="auto_smart")
        if ok_b and res_b:
            asset = res_b["asset"]
    return {"status": "ok", "message_my": msg, "asset": asset, "storage": storage.usage_stats()}


@router.post("/media/cleanup-temp")
def cleanup_temp_media_route(
    ttl_minutes: int = 0,
    user: dict[str, Any] = Depends(require_permission("media.edit")),
    db: DatabaseManager = Depends(get_active_db),
    storage: StorageBackend = Depends(get_active_storage),
) -> dict[str, Any]:
    """Explicitly purge temporary processed/uploaded media files to free hosting space."""
    res = cleanup_expired_ephemeral_media(db, storage, ttl_minutes=max(0, int(ttl_minutes)))
    return {
        "status": "ok",
        **res,
        "storage": storage.usage_stats(),
        "message_my": f"ယာယီဖိုင် {res['removed_files']} ခုကို ရှင်းလင်းပြီးပါပြီ။",
    }


@router.get("/media/google-drive/status")
def google_drive_status_route(
    request: Request,
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return get_google_drive_status(db, request.app.state.config)


@router.post("/media/{media_id}/archive-to-drive")
def archive_media_to_drive_route(
    media_id: str,
    payload: ArchiveDriveRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission("media.edit")),
    db: DatabaseManager = Depends(get_active_db),
    storage: StorageBackend = Depends(get_active_storage),
) -> dict[str, Any]:
    asset = db.fetch_one("SELECT * FROM media_assets WHERE id = ? AND is_archived = 0", (media_id,))
    if not asset:
        raise HTTPException(status_code=404, detail="Media not found.")
    data, mime = read_media_asset_bytes(asset, storage, version="processed")
    if data is None:
        raise HTTPException(status_code=404, detail="Media file is no longer in temporary storage.")
    ok, msg, res = archive_bytes_to_google_drive(
        db, request.app.state.config,
        data=data, filename=asset["original_filename"], mime_type=mime,
        category_folder=payload.category_folder, user_id=user["id"], media_asset_id=media_id,
    )
    if not ok:
        raise HTTPException(status_code=403, detail=msg)
    return {"status": "ok", "message_my": msg, **(res or {})}


@router.get("/media/official-logo")
def serve_official_logo(
    variant: str = "transparent",
    request: Request = None,
    db: DatabaseManager = Depends(get_active_db),
) -> FileResponse:
    config: AppConfig = request.app.state.config
    if variant == "original":
        p = config.brand_assets_dir / "sabei_official_logo.jpg"
        if p.exists():
            return FileResponse(p, media_type="image/jpeg")
    p = get_official_logo_path(db, config)
    if not p or not p.exists():
        raise HTTPException(status_code=404, detail="Official logo not found.")
    return FileResponse(p, media_type="image/png" if p.suffix.lower() == ".png" else "image/jpeg")


@router.get("/media/{media_id}/file")
def serve_media_file(
    media_id: str,
    version: str = "processed",
    request: Request = None,
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
    storage: StorageBackend = Depends(get_active_storage),
) -> Response:
    """Strictly authenticated private media retrieval via active StorageBackend (prod/demo isolated)."""
    asset = db.fetch_one("SELECT * FROM media_assets WHERE id = ? AND is_archived = 0", (media_id,))
    if not asset:
        raise HTTPException(status_code=404, detail="Media not found.")
    data, mime = read_media_asset_bytes(asset, storage, version=version)
    if data is None:
        raise HTTPException(status_code=404, detail="Media file expired or missing in storage.")
    return Response(content=data, media_type=mime, headers={"Cache-Control": "private, max-age=300"})


@router.post("/media/{media_id}/process")
def process_media_route(
    media_id: str,
    payload: ImageProcessRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission("media.edit")),
    db: DatabaseManager = Depends(get_active_db),
    storage: StorageBackend = Depends(get_active_storage),
) -> dict[str, Any]:
    ok, msg, res = process_image_asset(
        db, request.app.state.config, media_id, user_id=user["id"],
        storage=storage, **payload.model_dump(),
    )
    if not ok:
        if isinstance(res, dict) and res.get("storage_limit_exceeded"):
            raise HTTPException(status_code=507, detail=msg)
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "ok", "message_my": msg, **(res or {})}


@router.post("/media/batch-brand")
def batch_brand_route(
    payload: BatchBrandRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission("media.edit")),
    db: DatabaseManager = Depends(get_active_db),
    storage: StorageBackend = Depends(get_active_storage),
) -> dict[str, Any]:
    results = []
    for mid in payload.media_ids[:MAX_BATCH_BRAND_ITEMS]:
        ok, msg, _ = process_image_asset(
            db, request.app.state.config, mid, user_id=user["id"],
            storage=storage, apply_logo=True,
            logo_position=payload.logo_position, logo_scale_pct=payload.logo_scale_pct,
            logo_opacity=payload.logo_opacity, platform_hint=payload.platform_hint,
        )
        results.append({"media_id": mid, "ok": ok, "message_my": msg})
    return {"results": results, "processed_count": sum(1 for r in results if r["ok"])}


@router.post("/media/{media_id}/reset")
def reset_media_route(
    media_id: str,
    user: dict[str, Any] = Depends(require_permission("media.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    asset = reset_media_to_original(db, media_id, user_id=user["id"])
    if not asset:
        raise HTTPException(status_code=404, detail="Media not found.")
    return {"status": "ok", "asset": asset}


@router.delete("/media/{media_id}")
def archive_media_route(
    media_id: str,
    user: dict[str, Any] = Depends(require_permission("media.delete")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    db.execute("UPDATE media_assets SET is_archived = 1, updated_at = ? WHERE id = ?", (utc_now_iso(), media_id))
    return {"status": "archived"}


@router.get("/brand-assets")
def list_brand_assets(
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    rows = db.fetch_all("SELECT * FROM brand_assets WHERE is_archived = 0 ORDER BY is_official_default DESC, created_at ASC")
    return {"brand_assets": rows}


@router.post("/brand-assets/upload-logo")
async def upload_brand_logo(
    file: UploadFile = File(...),
    name_my: str = Form(default="စံပယ် အမှတ်တံဆိပ် အသစ်"),
    name_en: str = Form(default="Approved Sabei Logo Variant"),
    set_as_default: bool = Form(default=False),
    request: Request = None,
    user: dict[str, Any] = Depends(require_permission("brand.manage")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    raw = await file.read()
    ok, err, mime = validate_image_bytes(raw, file.filename or "logo.png", max_mb=10)
    if not ok:
        raise HTTPException(status_code=400, detail=err)
    config: AppConfig = request.app.state.config
    bid = new_id("brd")
    ext = Path(file.filename or "logo.png").suffix.lower()
    dest = config.brand_assets_dir / f"{bid}{ext}"
    dest.write_bytes(raw)
    now = utc_now_iso()
    if set_as_default:
        db.execute("UPDATE brand_assets SET is_official_default = 0 WHERE asset_type IN ('logo_transparent', 'logo_original')")
    db.execute(
        """
        INSERT INTO brand_assets (
            id, asset_type, name_my, name_en, file_path, mime_type, sha256,
            version, is_official_default, provenance_note, uploaded_by, created_at, updated_at
        ) VALUES (?, 'logo_transparent', ?, ?, ?, ?, ?, 1, ?, 'Uploaded by authorized Business Owner', ?, ?, ?)
        """,
        (bid, name_my, name_en, str(dest), mime, hashlib.sha256(raw).hexdigest(), 1 if set_as_default else 0, user["id"], now, now),
    )
    db.record_audit("brand.logo_upload", "brand_asset", bid, user_id=user["id"])
    return {"status": "ok", "id": bid}


# ---------------------------------------------------------------------------
# Burmese Tutorial Academy
# ---------------------------------------------------------------------------

@router.get("/tutorials")
def tutorials_list_route(
    q: str = "",
    user: dict[str, Any] = Depends(require_permission("tutorials.view")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return {"tutorials": list_tutorials(db, query=q)}


@router.get("/tutorials/{slug}")
def tutorials_detail_route(
    slug: str,
    user: dict[str, Any] = Depends(require_permission("tutorials.view")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    tut = get_tutorial_by_slug(db, slug)
    if not tut:
        raise HTTPException(status_code=404, detail="သင်ခန်းစာကို မတွေ့ပါ။")
    return {"tutorial": tut}


@router.put("/tutorials/{slug}")
def tutorials_update_route(
    slug: str,
    payload: dict[str, Any],
    user: dict[str, Any] = Depends(require_permission("tutorials.manage")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    ok, msg, tut = update_tutorial(db, slug, payload, user_id=user["id"])
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "ok", "message_my": msg, "tutorial": tut}


@router.post("/tutorials/ask")
def tutorials_ask_route(
    payload: TutorialQuestionRequest,
    user: dict[str, Any] = Depends(require_permission("tutorials.view")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return answer_tutorial_question(db, payload.question)


# ---------------------------------------------------------------------------
# Technical Administrator Diagnostics, AI Quota Controls, Audit & Backups
# ---------------------------------------------------------------------------

@router.get("/admin/diagnostics")
def admin_diagnostics_route(
    request: Request,
    user: dict[str, Any] = Depends(require_permission("admin.diagnostics")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    config: AppConfig = request.app.state.config
    prod_health = request.app.state.prod_db.health_check()
    ok_prod, prod_errs, prod_warns = config.validate_production_prerequisites()
    integrations = db.fetch_all("SELECT provider_key, display_name, status, permissions_json, last_checked_at, last_error, updated_at FROM integration_configurations")
    sync_runs = db.fetch_all("SELECT * FROM synchronization_runs ORDER BY started_at DESC LIMIT 20")
    ai_logs = db.fetch_all("SELECT * FROM ai_usage_logs ORDER BY created_at DESC LIMIT 20")
    media_stats = db.fetch_one("SELECT COUNT(*) AS count, COALESCE(SUM(file_size_bytes), 0) AS total_bytes FROM media_assets WHERE is_archived = 0")
    return {
        "software_version": __version__,
        "environment": config.env,
        "database_health": prod_health,
        "storage_health": request.app.state.prod_storage.usage_stats(),
        "demo_storage_health": request.app.state.demo_storage.usage_stats(),
        "production_readiness": {"ready": ok_prod, "errors": prod_errs, "warnings": prod_warns},
        "hosting_memory": get_process_memory_metrics(config.host_memory_limit_mb),
        "financial_protection": get_financial_dashboard_summary(
            request.app.state.prod_db,
            config,
            prod_storage=request.app.state.prod_storage,
            demo_storage=request.app.state.demo_storage,
            ai_quota_snapshot=get_ai_quota_usage_snapshot(db, config, user_id=user["id"]),
            google_drive_status=get_google_drive_status(db, config),
        ),
        "is_viewing_demo_db": db.is_demo,
        "mcda_weights": db.get_setting("mcda_weights"),
        "similarity_thresholds": db.get_setting("similarity_thresholds"),
        "ai_cost_controls": get_ai_quota_settings(db, config),
        "ai_providers": get_ai_provider_status(db, config, user_id=user["id"]),
        "integrations": integrations,
        "recent_sync_runs": sync_runs,
        "recent_ai_logs": ai_logs,
        "media_storage": media_stats,
        "server_video_processing_removed": True,
        "secrets_safe_summary": {
            "facebook_token_configured": bool(config.facebook_access_token),
            "tiktok_token_configured": bool(config.tiktok_access_token),
            "gemini_key_configured": bool(config.gemini_api_key),
            "database_url_configured": bool(config.database_url),
            "supabase_storage_configured": bool(config.supabase_url and config.supabase_service_role_key),
            "google_oauth_configured": config.google_oauth_configured,
            "google_drive_enabled": config.google_drive_enabled,
        },
    }


@router.get("/admin/financial-protection")
def admin_financial_protection_dashboard(
    request: Request,
    user: dict[str, Any] = Depends(require_permission("admin.cost_controls")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    """Admin-only Financial Protection Dashboard (Section 23 — NEVER accessible to Mother)."""
    config: AppConfig = request.app.state.config
    return get_financial_dashboard_summary(
        request.app.state.prod_db,
        config,
        prod_storage=request.app.state.prod_storage,
        demo_storage=request.app.state.demo_storage,
        ai_quota_snapshot=get_ai_quota_usage_snapshot(db, config, user_id=user["id"]),
        google_drive_status=get_google_drive_status(db, config),
    )


@router.put("/admin/financial-protection/emergency-switch")
def admin_emergency_integration_switch(
    payload: EmergencySwitchRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission("admin.cost_controls")),
) -> dict[str, Any]:
    """Immediately disable or re-enable optional external integrations (never authorizes spending)."""
    res = set_emergency_integrations_disabled(
        request.app.state.prod_db,
        disabled=payload.emergency_integrations_disabled,
        user_id=user["id"],
    )
    return {"status": "ok", "controls": res}


@router.put("/admin/ai-controls")
def admin_update_ai_controls(
    payload: AIControlsUpdateRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission("admin.cost_controls")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    # Audit #4: Permanently reject any attempt to activate paid AI or raise USD 0.00 spending limit!
    if payload.allow_paid_apis is True or (payload.monthly_budget_usd is not None and float(payload.monthly_budget_usd) > 0.0):
        record_blocked_operation(
            request.app.state.prod_db,
            provider_key="paid_fallback",
            operation="enable_billing",
            reason_code="zero_spend_policy_immutable",
            reason_my="အပိုကုန်ကျစရိတ် $0.00 မူဝါဒအရ အခပေး AI သို့မဟုတ် ငွေပေးချေမှု ဖွင့်လှစ်၍ မရပါ။",
            reason_en="Attempt to enable paid AI or nonzero monthly budget rejected under Permanent USD 0.00 Policy.",
            user_id=user["id"],
        )
        raise HTTPException(
            status_code=403,
            detail="Permanent Zero Spending Policy (USD 0.00 max): paid API activation and nonzero spending budgets are permanently disabled.",
        )

    curr = get_ai_quota_settings(db, request.app.state.config)
    curr["monthly_budget_usd"] = PERMANENT_MAX_ADDITIONAL_SPEND_USD
    curr["allow_paid_apis"] = False
    if payload.emergency_disabled is not None:
        curr["emergency_disabled"] = bool(payload.emergency_disabled)
    if payload.company_daily_limit is not None:
        curr["company_daily_limit"] = int(payload.company_daily_limit)
    if payload.employee_daily_limit is not None:
        curr["employee_daily_limit"] = int(payload.employee_daily_limit)
    if payload.monthly_request_limit is not None:
        curr["monthly_request_limit"] = int(payload.monthly_request_limit)
    db.set_setting("ai_cost_controls", curr, user_id=user["id"])
    db.record_audit("admin.ai_controls_update", "application_settings", "ai_cost_controls", user_id=user["id"], details=curr)
    return {"status": "ok", "ai_cost_controls": curr}


@router.put("/admin/weights")
def admin_update_weights(
    payload: WeightsUpdateRequest,
    user: dict[str, Any] = Depends(require_permission("admin.algorithms")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    ok, normalized, msg = validate_mcda_weights(payload.weights)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    db.set_setting("mcda_weights", normalized, user_id=user["id"])
    db.record_audit("admin.mcda_weights_update", "application_settings", "mcda_weights", user_id=user["id"], details=normalized)
    return {"status": "ok", "weights": normalized, "message": msg}


@router.get("/admin/audit-logs")
def admin_audit_logs(
    limit: int = 80,
    user: dict[str, Any] = Depends(require_permission("admin.audit_logs")),
    request: Request = None,
) -> dict[str, Any]:
    db: DatabaseManager = request.app.state.prod_db
    rows = db.fetch_all("SELECT * FROM audit_events ORDER BY created_at DESC LIMIT ?", (min(200, max(1, limit)),))
    return {"audit_events": rows}


@router.get("/backup/export")
def export_backup_route(
    user: dict[str, Any] = Depends(require_permission("backup.export")),
    db: DatabaseManager = Depends(get_active_db),
) -> Response:
    raw, fname = create_safe_backup_zip(db)
    db.record_audit("backup.export", "database", "sabei_studio", user_id=user["id"])
    return Response(
        content=raw,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/backup/validate")
async def validate_backup_route(
    file: UploadFile = File(...),
    user: dict[str, Any] = Depends(require_permission("admin.backup_restore")),
) -> dict[str, Any]:
    raw = await file.read()
    return validate_backup_archive(raw)


@router.post("/admin/demo-mode")
def toggle_demo_mode(
    payload: DemoToggleRequest,
    request: Request,
    response: Response,
    user: dict[str, Any] = Depends(require_permission("admin.demo_mode")),
) -> dict[str, Any]:
    """Toggle physically isolated demonstration database (Admin/Demo testing only — never mixes with production!)."""
    config: AppConfig = request.app.state.config
    if payload.enabled:
        demo_db: DatabaseManager = request.app.state.demo_db
        seed_isolated_demo_database(demo_db, config)
        response.set_cookie("sabei_demo_mode", "1", httponly=False, samesite="lax", secure=config.cookie_secure, path="/")
        return {
            "demo_mode": True,
            "message_my": "သီးသန့် စမ်းသပ်ပြသမှုစနစ် (Demo Mode) ကို ဖွင့်လိုက်ပါပြီ။ လုပ်ငန်းဒေတာအစစ်များကို လုံးဝ မထိခိုက်စေပါ။",
        }
    response.delete_cookie("sabei_demo_mode", path="/")
    return {
        "demo_mode": False,
        "message_my": "စံပယ် လုပ်ငန်းဒေတာအစစ် (Production Mode) သို့ ပြန်လည်ရောက်ရှိပါပြီ။",
    }
