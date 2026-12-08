"""Monthly / Weekly / Daily Content Calendar Service with Approval Guardrails (v1.1)."""

from __future__ import annotations

import calendar as pycal
import json
from datetime import date, timedelta
from typing import Any

from ..db import DatabaseManager, utc_now_iso
from .content_service import IllegalStateTransitionError, create_draft
from .decision_engine import optimize_calendar_knapsack


def get_calendar_view(
    db: DatabaseManager,
    *,
    year: int,
    month: int,
    platform: str = "all",
    status: str = "all",
    category: str = "all",
) -> dict[str, Any]:
    _, last_day = pycal.monthrange(year, month)
    start_str = f"{year:04d}-{month:02d}-01"
    end_str = f"{year:04d}-{month:02d}-{last_day:02d}"

    clauses = ["c.entry_date >= ?", "c.entry_date <= ?"]
    params: list[Any] = [start_str, end_str]
    if platform != "all":
        clauses.append("c.platform = ?")
        params.append(platform)
    if status != "all":
        clauses.append("c.status = ?")
        params.append(status)
    if category != "all":
        clauses.append("d.category = ?")
        params.append(category)

    entries = db.fetch_all(
        f"""
        SELECT c.*, d.title, d.category, d.content_format, d.caption_my,
               d.requires_legal_review, d.legal_verified_at, d.approved_at,
               d.media_ids_json, d.estimated_effort_minutes
        FROM calendar_entries c
        LEFT JOIN content_drafts d ON d.id = c.draft_id
        WHERE {' AND '.join(clauses)}
        ORDER BY c.entry_date ASC, c.entry_time ASC
        """,
        tuple(params),
    )

    profile = db.fetch_one("SELECT weekly_post_target FROM business_profiles LIMIT 1")
    weekly_target = int((profile or {}).get("weekly_post_target") or 4)

    return {
        "year": year,
        "month": month,
        "days_in_month": last_day,
        "first_weekday": date(year, month, 1).weekday(),
        "weekly_post_target": weekly_target,
        "entries": entries,
    }


def reschedule_calendar_entry(
    db: DatabaseManager,
    entry_id: str,
    new_date: str,
    new_time: str | None,
    user_id: str,
) -> dict[str, Any] | None:
    """Reschedule date/time WITHOUT ever promoting unapproved content to approved/scheduled."""
    entry = db.fetch_one("SELECT * FROM calendar_entries WHERE id = ?", (entry_id,))
    if not entry:
        return None
    if entry.get("draft_id"):
        draft = db.fetch_one("SELECT status, approved_at FROM content_drafts WHERE id = ?", (entry["draft_id"],))
        if draft and draft["status"] == "published":
            raise IllegalStateTransitionError("တင်ပြီးသား ပို့စ်၏ ရက်စွဲကို ပြောင်းလဲ၍ မရပါ။")

    now = utc_now_iso()
    t = new_time or entry["entry_time"] or "19:00"
    db.execute(
        "UPDATE calendar_entries SET entry_date = ?, entry_time = ?, updated_at = ? WHERE id = ?",
        (new_date, t, now, entry_id),
    )
    if entry.get("draft_id"):
        # Strictly preserve existing approval status — rescheduling NEVER grants approval!
        db.execute(
            "UPDATE content_drafts SET planned_date = ?, planned_time = ?, updated_by = ?, updated_at = ? WHERE id = ?",
            (new_date, t, user_id, now, entry["draft_id"]),
        )
    db.record_audit("calendar.reschedule", "calendar_entry", entry_id, user_id=user_id, details={"new_date": new_date, "new_time": t})
    return db.fetch_one("SELECT * FROM calendar_entries WHERE id = ?", (entry_id,))


def duplicate_calendar_draft(db: DatabaseManager, draft_id: str, target_date: str, user_id: str) -> dict[str, Any] | None:
    """Duplicate a draft cleanly as an unapproved 'draft' — NEVER inherits prior approval or legal verification."""
    orig = db.fetch_one("SELECT * FROM content_drafts WHERE id = ?", (draft_id,))
    if not orig:
        return None
    return create_draft(
        db,
        {
            "campaign_id": orig.get("campaign_id"),
            "title": f"{orig['title']} (မိတ္တူ)",
            "platform": orig["platform"],
            "content_format": orig["content_format"],
            "category": orig["category"],
            "caption_my": orig["caption_my"],
            "alt_platform_caption_my": orig.get("alt_platform_caption_my") or "",
            "video_script_my": orig.get("video_script_my") or "",
            "hashtags": json.loads(orig.get("hashtags_json") or "[]"),
            "cta_my": orig.get("cta_my") or "",
            "tone": orig.get("tone") or "educational",
            "media_ids": json.loads(orig.get("media_ids_json") or "[]"),
            "planned_date": target_date,
            "planned_time": orig.get("planned_time") or "19:00",
            "estimated_effort_minutes": orig.get("estimated_effort_minutes") or 35,
            "status": "draft",
        },
        user_id=user_id,
    )


def propose_optimized_week_schedule(
    db: DatabaseManager,
    *,
    start_date_str: str,
    weekly_time_budget_minutes: int = 180,
    weekly_post_target: int = 4,
) -> dict[str, Any]:
    drafts = db.fetch_all(
        """
        SELECT * FROM content_drafts
        WHERE status IN ('idea', 'draft', 'awaiting_verification', 'awaiting_approval', 'approved')
        ORDER BY updated_at DESC
        LIMIT 60
        """
    )
    candidates = []
    for d in drafts:
        base_utility = 75.0 if d["status"] == "approved" else 65.0
        if d["category"] in {"real_estate_legal_education", "property_documentation", "scam_prevention"}:
            base_utility += 12.0
        candidates.append({
            "id": d["id"],
            "title": d["title"],
            "platform": d["platform"],
            "category": d["category"],
            "effort_minutes": int(d.get("estimated_effort_minutes") or 35),
            "utility": base_utility,
            "requires_legal_review": bool(d.get("requires_legal_review")),
            "legal_verified": bool(d.get("legal_verified_at") and d.get("legal_confirmed")),
        })

    opt = optimize_calendar_knapsack(
        candidates,
        time_budget_minutes=weekly_time_budget_minutes,
        target_posts=weekly_post_target,
        max_per_category=2,
        platform_balance=True,
        exclude_unverified_legal=True,
    )

    start_d = date.fromisoformat(start_date_str)
    day_offsets = [0, 2, 4, 6, 1, 3, 5]
    proposals = []
    for idx, item in enumerate(opt["selected"]):
        offset = day_offsets[idx % len(day_offsets)] + (idx // 7) * 7
        target_day = (start_d + timedelta(days=offset)).isoformat()
        proposals.append({
            **item,
            "proposed_date": target_day,
            "proposed_time": "19:00",
        })

    return {
        "start_date": start_date_str,
        "weekly_post_target": weekly_post_target,
        "proposals": proposals,
        "excluded_unverified_legal": opt["excluded_unverified_legal"],
        "total_minutes_used": opt["total_minutes_used"],
        "capacity_minutes": opt["capacity_minutes"],
        "total_utility": opt["total_utility"],
        "solver": opt["solver"],
        "is_approximate": opt["is_approximate"],
        "note_my": opt["note_my"],
    }
