"""Role-Personalized Home Control Center, Proactive Recommendations & Company Profile Router (v1.1)."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from ..db import DatabaseManager, new_id, utc_now_iso
from ..localization import greeting_for_yangon_time, now_yangon
from ..security import (
    ROLE_BUSINESS_OWNER,
    ROLE_STAFF_MEMBER,
    ROLE_TECHNICAL_ADMIN,
    get_active_db,
    require_auth,
    require_permission,
)
from ..services.ai_service import get_ai_quota_usage_snapshot
from ..services.analytics_engine import build_analytics_dashboard
from ..services.recommendation_service import build_proactive_suggestions, generate_daily_recommendations

router = APIRouter(prefix="/api", tags=["dashboard"])


class RecommendationFeedbackRequest(BaseModel):
    recommendation_id: str | None = None
    suggestion_key: str = ""
    category: str = ""
    action: str
    reason_my: str = ""


class UpdateCompanyProfileRequest(BaseModel):
    company_name_my: str | None = None
    company_name_en: str | None = None
    tagline_my: str | None = None
    tagline_en: str | None = None
    history_my: str | None = None
    mission_my: str | None = None
    office_address_my: str | None = None
    office_address_en: str | None = None
    contact_info: dict[str, Any] | None = None
    strategy_priorities: list[str] | None = None
    allow_property_listings: bool | None = None
    weekly_post_target: int | None = None


@router.get("/dashboard/home")
def get_home_dashboard(
    request: Request,
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    now_mm = now_yangon()
    today_str = now_mm.strftime("%Y-%m-%d")
    week_end = (now_mm + timedelta(days=7)).strftime("%Y-%m-%d")

    # Section 9: Personalized greeting for Thet, Mother, and future staff
    own_name = (user.get("preferred_address") or user.get("display_name") or "မိတ်ဆွေ").strip()
    role = user.get("role_key") or ROLE_STAFF_MEMBER
    greeting = greeting_for_yangon_time(preferred_address=own_name, lang=user.get("language") or "my", role_key=role)

    posts_today = (db.fetch_one(
        "SELECT COUNT(*) AS c FROM calendar_entries WHERE entry_date = ? AND status NOT IN ('cancelled', 'archived')",
        (today_str,),
    ) or {}).get("c", 0)
    posts_this_week = (db.fetch_one(
        "SELECT COUNT(*) AS c FROM calendar_entries WHERE entry_date >= ? AND entry_date <= ? AND status NOT IN ('cancelled', 'archived')",
        (today_str, week_end),
    ) or {}).get("c", 0)
    awaiting_approval = (db.fetch_one(
        "SELECT COUNT(*) AS c FROM content_drafts WHERE status IN ('draft', 'awaiting_verification', 'awaiting_approval')"
    ) or {}).get("c", 0)

    upcoming = db.fetch_all(
        """
        SELECT c.id, c.draft_id, c.entry_date, c.entry_time, c.platform, c.status, d.title, d.category
        FROM calendar_entries c
        LEFT JOIN content_drafts d ON d.id = c.draft_id
        WHERE c.entry_date >= ? AND c.status NOT IN ('cancelled', 'archived')
        ORDER BY c.entry_date ASC, c.entry_time ASC
        LIMIT 6
        """,
        (today_str,),
    )

    # Role 1: Staff Member Dashboard (clean, friendly, focused on daily assigned work & preparation)
    if role == ROLE_STAFF_MEMBER:
        my_drafts = db.fetch_all(
            """
            SELECT id, title, platform, category, status, planned_date, planned_time, updated_at
            FROM content_drafts
            WHERE (assigned_to = ? OR created_by = ?) AND status NOT IN ('archived', 'cancelled')
            ORDER BY updated_at DESC
            LIMIT 8
            """,
            (user["id"], user["id"]),
        )
        media_count = (db.fetch_one("SELECT COUNT(*) AS c FROM media_assets WHERE is_archived = 0") or {}).get("c", 0)
        tutorials_preview = db.fetch_all("SELECT slug, tool_name, title_my FROM tutorials WHERE is_published = 1 ORDER BY sort_order ASC LIMIT 4")
        greeting["subtitle"] = "ယနေ့ပြင်ဆင်ရန် တာဝန်များ၊ မူကြမ်းများနှင့် သင်ခန်းစာများကို အောက်တွင် ကြည့်ရှုနိုင်ပါသည်။"
        return {
            "dashboard_role": ROLE_STAFF_MEMBER,
            "is_demo_mode": db.is_demo,
            "today_mmt": today_str,
            "greeting": greeting,
            "kpis": {
                "my_active_drafts": len(my_drafts),
                "posts_today": posts_today,
                "posts_this_week": posts_this_week,
                "media_library_count": media_count,
            },
            "assigned_drafts": my_drafts,
            "upcoming_schedule": upcoming,
            "quick_tutorials": tutorials_preview,
        }

    # Role 2 & 3: Business Owner & Technical Administrator shared operational core
    recs_bundle = generate_daily_recommendations(db, target_date=today_str)
    primary_rec = recs_bundle["recommendations"][0] if recs_bundle["recommendations"] else None
    time_opt = recs_bundle["posting_time_analysis"]
    analytics = build_analytics_dashboard(db)
    recent_views = analytics["combined"]["views_total"]

    pending_queue = db.fetch_all(
        """
        SELECT id, title, platform, category, status, planned_date, planned_time,
               requires_legal_review, legal_verified_at, legal_confirmed, updated_at
        FROM content_drafts
        WHERE status IN ('draft', 'awaiting_verification', 'awaiting_approval')
        ORDER BY updated_at DESC
        LIMIT 8
        """
    )

    # Employee activity feed for Business Owner & Admin
    employee_activity = request.app.state.prod_db.fetch_all(
        """
        SELECT a.action, a.entity_type, a.created_at, u.display_name, u.role_key
        FROM audit_events a
        LEFT JOIN users u ON u.id = a.user_id
        WHERE a.action IN ('content.create', 'content.submit_review', 'content.approve', 'content.legal_verify', 'media.upload', 'media.process', 'content.manual_publish_recorded')
        ORDER BY a.created_at DESC
        LIMIT 8
        """
    )

    suggestions = build_proactive_suggestions(db)
    social_accounts = db.fetch_all("SELECT platform, handle, connection_status, last_synced_at FROM social_accounts ORDER BY platform")

    cfg = request.app.state.config
    payload: dict[str, Any] = {
        "dashboard_role": role,
        "is_demo_mode": db.is_demo,
        "staff_onboarding_enabled": cfg.allow_staff_onboarding,
        "today_mmt": today_str,
        "greeting": greeting,
        "primary_recommendation": primary_rec,
        "daily_recommendations": recs_bundle["recommendations"],
        "posting_time": time_opt,
        "kpis": {
            "posts_today": posts_today,
            "posts_this_week": posts_this_week,
            "recent_views": recent_views,
            "recent_views_note_my": "ဒေတာ မချိတ်ဆက်ရသေးပါ" if recent_views is None else f"ပို့စ် {analytics['observation_count']} ခု၏ မှတ်တမ်း",
            "awaiting_approval": awaiting_approval,
        },
        "pending_approvals": pending_queue,
        "upcoming_schedule": upcoming,
        "employee_activity": employee_activity if (cfg.allow_staff_onboarding or role == ROLE_TECHNICAL_ADMIN) else [],
        "alerts_and_suggestions": suggestions,
        "social_accounts": social_accounts,
    }

    # Role 3: Technical Administrator system health, financial protection & security summary
    if role == ROLE_TECHNICAL_ADMIN:
        from ..services.resource_guard import get_process_memory_metrics
        prod_db = request.app.state.prod_db
        active_users = (prod_db.fetch_one("SELECT COUNT(*) AS c FROM users WHERE is_active = 1") or {}).get("c", 0)
        blocked_ops = (prod_db.fetch_one("SELECT COUNT(*) AS c FROM financial_blocked_operations") or {}).get("c", 0)
        payload["admin_summary"] = {
            "database": prod_db.health_check(),
            "storage": request.app.state.prod_storage.usage_stats(),
            "ai_quota": get_ai_quota_usage_snapshot(db, cfg, user_id=user["id"]),
            "active_users": active_users,
            "environment": cfg.env,
            "csrf_enabled": cfg.csrf_enabled,
            "permanent_max_spend_usd": 0.0,
            "blocked_financial_ops": blocked_ops,
            "memory": get_process_memory_metrics(cfg.host_memory_limit_mb),
            "staff_onboarding_enabled": cfg.allow_staff_onboarding,
        }

    return payload


@router.post("/recommendations/refresh")
def refresh_recommendations(
    request: Request,
    ranking_method: str = "mcda",
    target_date: str | None = None,
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return generate_daily_recommendations(db, target_date=target_date, ranking_method=ranking_method, refresh=True)


@router.post("/recommendations/feedback")
def record_recommendation_feedback(
    payload: RecommendationFeedbackRequest,
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    now = utc_now_iso()
    db.execute(
        """
        INSERT INTO recommendation_feedback (id, recommendation_id, suggestion_key, category, action, reason_my, user_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (new_id("rfb"), payload.recommendation_id, payload.suggestion_key, payload.category, payload.action, payload.reason_my, user["id"], now),
    )
    if payload.recommendation_id and payload.action in {"accepted", "rejected", "dismissed"}:
        db.execute("UPDATE recommendations SET status = ?, updated_at = ? WHERE id = ?", (payload.action, now, payload.recommendation_id))
    return {"status": "ok"}


@router.get("/notifications")
def list_notifications(
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    stored = db.fetch_all("SELECT * FROM notifications WHERE is_dismissed = 0 ORDER BY created_at DESC LIMIT 30")
    live_suggestions = build_proactive_suggestions(db)
    return {"notifications": stored, "proactive_alerts": live_suggestions}


@router.get("/company/profile")
def get_company_profile(
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    row = db.fetch_one("SELECT * FROM business_profiles LIMIT 1")
    if not row:
        return {"profile": None}
    out = dict(row)
    for jf, tgt in (
        ("services_json", "services"),
        ("core_values_json", "core_values"),
        ("contact_json", "contact_info"),
        ("strategy_priorities_json", "strategy_priorities"),
    ):
        try:
            out[tgt] = json.loads(out.get(jf) or "[]")
        except Exception:
            out[tgt] = []
    out["allow_property_listings"] = bool(out.get("allow_property_listings"))
    return {"profile": out}


@router.patch("/company/profile")
def update_company_profile(
    payload: UpdateCompanyProfileRequest,
    user: dict[str, Any] = Depends(require_permission("company.edit")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    existing = db.fetch_one("SELECT * FROM business_profiles LIMIT 1")
    if not existing:
        return {"status": "not_found"}
    now = utc_now_iso()
    db.execute(
        """
        UPDATE business_profiles SET
            company_name_my = ?, company_name_en = ?, tagline_my = ?, tagline_en = ?,
            history_my = ?, mission_my = ?, office_address_my = ?, office_address_en = ?,
            contact_json = ?, strategy_priorities_json = ?, allow_property_listings = ?,
            weekly_post_target = ?, updated_by = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            payload.company_name_my if payload.company_name_my is not None else existing["company_name_my"],
            payload.company_name_en if payload.company_name_en is not None else existing["company_name_en"],
            payload.tagline_my if payload.tagline_my is not None else existing["tagline_my"],
            payload.tagline_en if payload.tagline_en is not None else existing["tagline_en"],
            payload.history_my if payload.history_my is not None else existing["history_my"],
            payload.mission_my if payload.mission_my is not None else existing["mission_my"],
            payload.office_address_my if payload.office_address_my is not None else existing["office_address_my"],
            payload.office_address_en if payload.office_address_en is not None else existing["office_address_en"],
            json.dumps(payload.contact_info, ensure_ascii=False) if payload.contact_info is not None else existing["contact_json"],
            json.dumps(payload.strategy_priorities, ensure_ascii=False) if payload.strategy_priorities is not None else existing["strategy_priorities_json"],
            (1 if payload.allow_property_listings else 0) if payload.allow_property_listings is not None else existing["allow_property_listings"],
            max(1, min(14, payload.weekly_post_target)) if payload.weekly_post_target is not None else existing["weekly_post_target"],
            user["id"], now, existing["id"],
        ),
    )
    db.record_audit("company.profile_update", "business_profile", existing["id"], user_id=user["id"])
    return get_company_profile(user=user, db=db)
