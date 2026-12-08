"""Content Management, Approval State Machine, Evidence-Backed Legal Review & Calendar Router (v1.1)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from ..db import DatabaseManager, utc_now_iso
from ..localization import now_yangon
from ..security import get_active_db, require_auth, require_permission
from ..services.calendar_service import (
    duplicate_calendar_draft,
    get_calendar_view,
    propose_optimized_week_schedule,
    reschedule_calendar_entry,
)
from ..services.content_service import (
    ConcurrencyConflictError,
    IllegalStateTransitionError,
    adapt_caption_for_platform,
    approve_draft,
    build_export_package_zip,
    create_draft,
    fix_garan_spelling,
    get_draft_detail,
    record_manual_publication,
    reject_draft,
    restore_revision,
    scan_legal_claims,
    submit_for_review,
    update_draft,
    verify_legal_review,
)
from ..services.similarity_engine import compare_against_history

router = APIRouter(prefix="/api", tags=["content_calendar"])


class DraftPayload(BaseModel):
    title: str = Field(..., min_length=1, max_length=250)
    platform: str = Field(default="facebook")
    content_format: str = Field(default="educational_article")
    category: str = Field(default="real_estate_legal_education")
    caption_my: str = Field(default="")
    alt_platform_caption_my: str = Field(default="")
    video_script_my: str = Field(default="")
    hashtags: list[str] = Field(default_factory=list)
    cta_my: str = Field(default="")
    tone: str = Field(default="educational")
    media_ids: list[str] = Field(default_factory=list)
    status: str | None = None
    planned_date: str | None = None
    planned_time: str | None = "19:00"
    estimated_effort_minutes: int = 35
    legal_sources: list[str] = Field(default_factory=list)
    recommendation_id: str | None = None
    assigned_to: str | None = None
    ai_original_output: str = ""
    ai_provider_used: str = "manual"
    autosave: bool = False
    expected_version: int | None = None


class LegalVerifyRequest(BaseModel):
    sources: list[str] = Field(default_factory=list)
    verification_notes: str = Field(default="")
    source_date: str = Field(default="")
    confirmed: bool = Field(default=False)


class RejectRequest(BaseModel):
    reason: str = ""


class ManualPublishRequest(BaseModel):
    permalink: str = ""
    published_at: str | None = None


class SimilarityCheckRequest(BaseModel):
    title: str = ""
    caption: str = ""
    category: str = ""
    draft_id: str | None = None
    is_legal_update: bool = False


class PlatformAdaptRequest(BaseModel):
    title: str = ""
    caption_my: str = ""
    target_platform: str = "tiktok"
    cta_my: str = ""


class RescheduleRequest(BaseModel):
    new_date: str
    new_time: str | None = None


class DuplicateDraftRequest(BaseModel):
    target_date: str


class OptimizeCalendarRequest(BaseModel):
    start_date: str
    weekly_time_budget_minutes: int = 180
    weekly_post_target: int = 4


@router.get("/content/drafts")
def list_drafts(
    status: str = "all",
    platform: str = "all",
    category: str = "all",
    q: str = "",
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    clauses = ["1=1"]
    params: list[Any] = []
    if status != "all":
        clauses.append("status = ?")
        params.append(status)
    if platform != "all":
        clauses.append("platform = ?")
        params.append(platform)
    if category != "all":
        clauses.append("category = ?")
        params.append(category)
    if q.strip():
        clauses.append("(title LIKE ? OR caption_my LIKE ?)")
        like = f"%{q.strip()}%"
        params.extend([like, like])
    rows = db.fetch_all(
        f"SELECT * FROM content_drafts WHERE {' AND '.join(clauses)} ORDER BY updated_at DESC LIMIT 100",
        tuple(params),
    )
    items = []
    for r in rows:
        item = dict(r)
        item["hashtags"] = json.loads(item.get("hashtags_json") or "[]")
        item["media_ids"] = json.loads(item.get("media_ids_json") or "[]")
        item["requires_legal_review"] = bool(item.get("requires_legal_review"))
        item["legal_verified"] = bool(item.get("legal_verified_at") and item.get("legal_confirmed"))
        item["version"] = int(item.get("version") or 1)
        items.append(item)
    return {"drafts": items}


@router.post("/content/drafts")
def create_content_draft(
    payload: DraftPayload,
    user: dict[str, Any] = Depends(require_permission("content.create")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    try:
        draft = create_draft(db, payload.model_dump(exclude_none=True), user_id=user["id"])
        return {"draft": draft}
    except IllegalStateTransitionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.get("/content/drafts/{draft_id}")
def read_content_draft(
    draft_id: str,
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    draft = get_draft_detail(db, draft_id)
    if not draft:
        raise HTTPException(status_code=404, detail="မူကြမ်းကို မတွေ့ပါ။")
    return {"draft": draft}


@router.put("/content/drafts/{draft_id}")
def edit_content_draft(
    draft_id: str,
    payload: DraftPayload,
    user: dict[str, Any] = Depends(require_permission("content.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    data = payload.model_dump(exclude_unset=True)
    autosave = bool(data.pop("autosave", False))
    expected_version = data.pop("expected_version", None)
    try:
        draft = update_draft(
            db, draft_id, data, user_id=user["id"],
            autosave=autosave, expected_version=expected_version,
        )
    except IllegalStateTransitionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ConcurrencyConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if not draft:
        raise HTTPException(status_code=404, detail="မူကြမ်းကို မတွေ့ပါ။")
    return {"draft": draft, "saved_at": utc_now_iso()}


@router.post("/content/drafts/{draft_id}/submit-review")
def submit_draft_for_review_route(
    draft_id: str,
    user: dict[str, Any] = Depends(require_permission("content.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    ok, msg, draft = submit_for_review(db, draft_id, user_id=user["id"])
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "ok", "message_my": msg, "draft": draft}


@router.delete("/content/drafts/{draft_id}")
def archive_or_delete_draft(
    draft_id: str,
    user: dict[str, Any] = Depends(require_permission("content.delete")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    existing = db.fetch_one("SELECT id FROM content_drafts WHERE id = ?", (draft_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="မူကြမ်းကို မတွေ့ပါ။")
    now = utc_now_iso()
    db.execute("UPDATE content_drafts SET status = 'archived', updated_by = ?, updated_at = ? WHERE id = ?", (user["id"], now, draft_id))
    db.execute("UPDATE calendar_entries SET status = 'archived', updated_at = ? WHERE draft_id = ?", (now, draft_id))
    db.record_audit("content.archive", "content_draft", draft_id, user_id=user["id"])
    return {"status": "archived"}


@router.post("/content/drafts/{draft_id}/legal-verify")
def legal_verify_route(
    draft_id: str,
    payload: LegalVerifyRequest,
    user: dict[str, Any] = Depends(require_permission("content.legal_verify")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    ok, msg, draft = verify_legal_review(
        db,
        draft_id,
        user_id=user["id"],
        sources=payload.sources,
        verification_notes=payload.verification_notes,
        source_date=payload.source_date,
        confirmed=payload.confirmed,
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "ok", "message_my": msg, "draft": draft}


@router.post("/content/drafts/{draft_id}/fix-garan")
def fix_garan_route(
    draft_id: str,
    user: dict[str, Any] = Depends(require_permission("content.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    existing = db.fetch_one("SELECT * FROM content_drafts WHERE id = ?", (draft_id,))
    if not existing:
        raise HTTPException(status_code=404, detail="မူကြမ်းကို မတွေ့ပါ။")
    fixed = update_draft(
        db,
        draft_id,
        {
            "title": fix_garan_spelling(existing["title"]),
            "caption_my": fix_garan_spelling(existing["caption_my"]),
            "video_script_my": fix_garan_spelling(existing.get("video_script_my") or ""),
        },
        user_id=user["id"],
    )
    return {"status": "ok", "draft": fixed}


@router.post("/content/drafts/{draft_id}/approve")
def approve_draft_route(
    draft_id: str,
    user: dict[str, Any] = Depends(require_permission("content.approve")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    ok, msg, draft = approve_draft(db, draft_id, user_id=user["id"])
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "ok", "message_my": msg, "draft": draft}


@router.post("/content/drafts/{draft_id}/reject")
def reject_draft_route(
    draft_id: str,
    payload: RejectRequest,
    user: dict[str, Any] = Depends(require_permission("content.reject")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    draft = reject_draft(db, draft_id, user_id=user["id"], reason=payload.reason)
    if not draft:
        raise HTTPException(status_code=404, detail="မူကြမ်းကို မတွေ့ပါ။")
    return {"status": "ok", "draft": draft}


@router.post("/content/drafts/{draft_id}/restore/{revision_id}")
def restore_revision_route(
    draft_id: str,
    revision_id: str,
    user: dict[str, Any] = Depends(require_permission("content.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    try:
        draft = restore_revision(db, draft_id, revision_id, user_id=user["id"])
    except IllegalStateTransitionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not draft:
        raise HTTPException(status_code=404, detail="ယခင်မူကြမ်းဗားရှင်းကို မတွေ့ပါ။")
    return {"status": "ok", "draft": draft}


@router.post("/content/drafts/{draft_id}/manual-publish")
def manual_publish_route(
    draft_id: str,
    payload: ManualPublishRequest,
    user: dict[str, Any] = Depends(require_permission("content.publish_record")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    ok, msg, draft = record_manual_publication(db, draft_id, user_id=user["id"], permalink=payload.permalink, published_at=payload.published_at)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    return {"status": "ok", "message_my": msg, "draft": draft}


@router.get("/content/drafts/{draft_id}/export-zip")
def export_draft_zip_route(
    draft_id: str,
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> Response:
    pkg = build_export_package_zip(db, draft_id)
    if not pkg:
        raise HTTPException(status_code=404, detail="မူကြမ်းကို မတွေ့ပါ။")
    raw_bytes, filename = pkg
    return Response(
        content=raw_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/content/similarity-check")
def check_similarity_route(
    payload: SimilarityCheckRequest,
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return compare_against_history(
        db,
        payload.title,
        payload.caption,
        category=payload.category,
        draft_id=payload.draft_id,
        is_legal_update=payload.is_legal_update,
        top_k=5,
    )


@router.post("/content/adapt-platform")
def adapt_platform_route(
    payload: PlatformAdaptRequest,
    user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    return adapt_caption_for_platform(payload.title, payload.caption_my, payload.target_platform, cta_my=payload.cta_my)


@router.post("/content/legal-scan")
def legal_scan_route(
    payload: SimilarityCheckRequest,
    user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    return scan_legal_claims(payload.title, payload.caption)


@router.get("/calendar")
def calendar_view_route(
    year: int | None = None,
    month: int | None = None,
    platform: str = "all",
    status: str = "all",
    category: str = "all",
    user: dict[str, Any] = Depends(require_permission("calendar.view")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    now_mm = now_yangon()
    return get_calendar_view(
        db,
        year=year or now_mm.year,
        month=month or now_mm.month,
        platform=platform,
        status=status,
        category=category,
    )


@router.patch("/calendar/{entry_id}/reschedule")
def calendar_reschedule_route(
    entry_id: str,
    payload: RescheduleRequest,
    user: dict[str, Any] = Depends(require_permission("calendar.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    try:
        updated = reschedule_calendar_entry(db, entry_id, payload.new_date, payload.new_time, user_id=user["id"])
    except IllegalStateTransitionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="ပြက္ခဒိန်မှတ်တမ်းကို မတွေ့ပါ။")
    return {"entry": updated}


@router.post("/calendar/duplicate/{draft_id}")
def calendar_duplicate_route(
    draft_id: str,
    payload: DuplicateDraftRequest,
    user: dict[str, Any] = Depends(require_permission("content.create")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    dup = duplicate_calendar_draft(db, draft_id, payload.target_date, user_id=user["id"])
    if not dup:
        raise HTTPException(status_code=404, detail="မူရင်းမူကြမ်းကို မတွေ့ပါ။")
    return {"draft": dup}


@router.post("/calendar/optimize")
def calendar_optimize_route(
    payload: OptimizeCalendarRequest,
    user: dict[str, Any] = Depends(require_permission("calendar.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return propose_optimized_week_schedule(
        db,
        start_date_str=payload.start_date,
        weekly_time_budget_minutes=payload.weekly_time_budget_minutes,
        weekly_post_target=payload.weekly_post_target,
    )
