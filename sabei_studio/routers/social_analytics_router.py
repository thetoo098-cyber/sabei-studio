"""Social Integrations, Historical Archive, Data Import Centre, Analytics, Outcomes, Experiments & Reports Router."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from ..config import AppConfig
from ..db import DatabaseManager, new_id, utc_now_iso
from ..security import get_active_db, require_auth, require_permission
from ..services.analytics_engine import (
    analyze_optimal_posting_times,
    build_analytics_dashboard,
    evaluate_experiment,
    run_statistical_insights,
)
from ..services.import_service import (
    commit_import_records,
    get_csv_template,
    parse_upload_rows,
    preview_and_validate_import,
    suggest_column_mapping,
)
from ..services.recommendation_service import generate_daily_recommendations
from ..services.report_backup_service import (
    build_report_data,
    export_report_csv,
    export_report_pdf,
    export_report_xlsx,
)
from ..services.similarity_engine import normalize_burmese_text, text_exact_hash
from ..services.social_connectors import FacebookGraphConnector, TikTokDisplayConnector

router = APIRouter(prefix="/api", tags=["social_analytics"])


class ManualPostRequest(BaseModel):
    platform: str = "facebook"
    title: str = Field(..., min_length=1, max_length=250)
    caption: str = ""
    published_at: str
    permalink: str = ""
    content_format: str = "post"
    category: str = "general_education"
    views: int | None = None
    reach: int | None = None
    reactions_likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    saves: int | None = None
    video_duration_seconds: float | None = None
    avg_watch_time_seconds: float | None = None
    observation_window: str = "lifetime"


class ImportCommitRequest(BaseModel):
    platform: str = "facebook"
    records: list[dict[str, Any]]
    skip_duplicates: bool = True


class RecordInquiryRequest(BaseModel):
    inquiry_date: str
    inquiry_type: str = "legal_consultation"
    source_platform: str = "facebook"
    related_post_id: str | None = None
    attribution_method: str = "manual_customer_stated"
    inquiry_count: int = Field(default=1, ge=1)
    notes_my: str = ""


class RecordOutcomeRequest(BaseModel):
    outcome_date: str
    consultation_type: str = "legal_consultation"
    source_platform: str = "facebook"
    related_post_id: str | None = None
    appointments_booked: int = Field(default=0, ge=0)
    consultations_completed: int = Field(default=0, ge=0)
    recorded_revenue_mmk: float | None = None
    production_cost_mmk: float | None = None
    notes_my: str = ""


class CreateExperimentRequest(BaseModel):
    title_my: str = Field(..., min_length=1, max_length=200)
    research_question_my: str = Field(..., min_length=1)
    experiment_type: str = "observational"
    comparison_dimension: str = "publishing_window"
    variant_a_label: str = "A"
    variant_b_label: str = "B"
    target_metric: str = "engagement_by_views"
    observation_window: str = "first_7d"
    planned_sample_size: int = Field(default=10, ge=2)
    confounding_factors_my: str = ""


class AddExperimentObsRequest(BaseModel):
    variant: str  # A or B
    metric_value: float
    published_post_id: str | None = None
    notes_my: str = ""


# ---------------------------------------------------------------------------
# Social Accounts & Official Sync
# ---------------------------------------------------------------------------

@router.get("/social/accounts")
def list_social_accounts(
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    accounts = db.fetch_all("SELECT * FROM social_accounts ORDER BY platform")
    runs = db.fetch_all("SELECT * FROM synchronization_runs ORDER BY started_at DESC LIMIT 15")
    return {
        "accounts": accounts,
        "recent_sync_runs": runs,
        "tiktok_limitations_my": TikTokDisplayConnector.EXPLICIT_LIMITATIONS_MY,
    }


@router.post("/social/sync/{platform}")
def trigger_social_sync(
    platform: str,
    request: Request,
    user: dict[str, Any] = Depends(require_permission("analytics.view")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    config: AppConfig = request.app.state.config
    if platform == "facebook":
        return FacebookGraphConnector(config).sync_into_db(db)
    if platform == "tiktok":
        return TikTokDisplayConnector(config).sync_into_db(db)
    raise HTTPException(status_code=400, detail="Unsupported platform.")


# ---------------------------------------------------------------------------
# Historical Content Archive
# ---------------------------------------------------------------------------

@router.get("/social/archive")
def list_historical_archive(
    platform: str = "all",
    category: str = "all",
    q: str = "",
    limit: int = 60,
    user: dict[str, Any] = Depends(require_auth),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    clauses = ["1=1"]
    params: list[Any] = []
    if platform != "all":
        clauses.append("p.platform = ?")
        params.append(platform)
    if category != "all":
        clauses.append("p.category = ?")
        params.append(category)
    if q.strip():
        clauses.append("(p.title LIKE ? OR p.caption LIKE ?)")
        like = f"%{q.strip()}%"
        params.extend([like, like])
    params.append(min(200, max(1, limit)))
    rows = db.fetch_all(
        f"""
        SELECT p.*,
               o.views, o.reach, o.reactions_likes, o.comments, o.shares, o.saves, o.observation_window
        FROM published_posts p
        LEFT JOIN performance_observations o ON o.id = (
            SELECT o2.id FROM performance_observations o2 WHERE o2.published_post_id = p.id ORDER BY o2.observed_at DESC LIMIT 1
        )
        WHERE {' AND '.join(clauses)}
        ORDER BY p.published_at DESC
        LIMIT ?
        """,
        tuple(params),
    )
    return {"posts": rows, "count": len(rows)}


@router.post("/social/archive")
def create_manual_historical_post(
    payload: ManualPostRequest,
    user: dict[str, Any] = Depends(require_permission("analytics.import")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    now = utc_now_iso()
    post_id = new_id("pub")
    acc_id = "soc_facebook_sabei" if payload.platform == "facebook" else "soc_tiktok_sabei"
    caption = payload.caption or payload.title
    db.execute(
        """
        INSERT INTO published_posts (
            id, social_account_id, platform, title, caption, normalized_caption, caption_hash,
            published_at, permalink, content_format, topic, category, video_duration_seconds,
            data_provenance, collected_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual_entry', ?, ?, ?)
        """,
        (
            post_id, acc_id, payload.platform, payload.title, caption,
            normalize_burmese_text(caption), text_exact_hash(caption),
            payload.published_at, payload.permalink, payload.content_format,
            payload.title, payload.category, payload.video_duration_seconds, now, now, now,
        ),
    )
    if any(v is not None for v in (payload.views, payload.reach, payload.reactions_likes, payload.comments, payload.shares, payload.saves, payload.avg_watch_time_seconds)):
        db.execute(
            """
            INSERT INTO performance_observations (
                id, published_post_id, observation_window, observed_at,
                views, reach, reactions_likes, comments, shares, saves, avg_watch_time_seconds,
                data_provenance, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual_entry', ?)
            """,
            (
                new_id("obs"), post_id, payload.observation_window, now,
                payload.views, payload.reach, payload.reactions_likes,
                payload.comments, payload.shares, payload.saves,
                payload.avg_watch_time_seconds, now,
            ),
        )
    db.record_audit("social.manual_post_add", "published_post", post_id, user_id=user["id"])
    return {"id": post_id, "status": "created"}


# ---------------------------------------------------------------------------
# Data Import Centre (CSV / Excel / JSON)
# ---------------------------------------------------------------------------

@router.get("/social/import/template/{platform}")
def download_import_template(platform: str, user: dict[str, Any] = Depends(require_auth)) -> Response:
    csv_text = get_csv_template(platform)
    return Response(
        content=csv_text.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="sabei_{platform}_import_template.csv"'},
    )


@router.post("/social/import/preview")
async def preview_import_upload(
    file: UploadFile = File(...),
    platform: str = Form(default="facebook"),
    column_mapping_json: str = Form(default=""),
    request: Request = None,
    user: dict[str, Any] = Depends(require_permission("analytics.import")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    raw = await file.read()
    max_mb = request.app.state.config.max_import_upload_mb
    if len(raw) > max_mb * 1024 * 1024:
        raise HTTPException(status_code=400, detail=f"ဖိုင်အရွယ်အစား {max_mb} MB ထက် မကျော်ရပါ။")
    try:
        headers, rows = parse_upload_rows(raw, file.filename or "import.csv")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"ဖိုင်ဖတ်၍မရပါ ({type(exc).__name__})။ CSV, XLSX သို့မဟုတ် JSON ဖိုင်မှန်ကန်ကြောင်း စစ်ဆေးပါ။") from exc

    suggested = suggest_column_mapping(headers)
    if column_mapping_json.strip():
        try:
            custom = json.loads(column_mapping_json)
            if isinstance(custom, dict):
                suggested.update({k: v for k, v in custom.items() if v})
        except Exception:
            pass
    validated = preview_and_validate_import(db, rows, platform, suggested)
    return {"headers": headers, "suggested_mapping": suggested, **validated}


@router.post("/social/import/commit")
def commit_import_route(
    payload: ImportCommitRequest,
    user: dict[str, Any] = Depends(require_permission("analytics.import")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return commit_import_records(
        db,
        payload.records,
        platform=payload.platform,
        user_id=user["id"],
        skip_duplicates=payload.skip_duplicates,
    )


# ---------------------------------------------------------------------------
# Analytics, Posting Times, Forecasting, Outcomes, Experiments & Reports
# ---------------------------------------------------------------------------

@router.get("/analytics/dashboard")
def analytics_dashboard_route(
    platform: str = "all",
    category: str = "all",
    content_format: str = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    promoted_only: int | None = None,
    user: dict[str, Any] = Depends(require_permission("analytics.view")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return build_analytics_dashboard(
        db,
        platform=platform,
        category=category,
        content_format=content_format,
        date_from=date_from,
        date_to=date_to,
        promoted_only=promoted_only,
    )


@router.get("/analytics/posting-times")
def analytics_posting_times_route(
    platform: str = "all",
    category: str | None = None,
    user: dict[str, Any] = Depends(require_permission("analytics.view")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return analyze_optimal_posting_times(db, platform=platform, category=category)


@router.get("/analytics/statistical-insights")
def analytics_statistical_route(
    platform: str = "all",
    user: dict[str, Any] = Depends(require_permission("analytics.view")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    return run_statistical_insights(db, platform=platform)


@router.get("/analytics/decisions/compare")
def compare_mcda_topsis_pareto(
    user: dict[str, Any] = Depends(require_permission("analytics.view")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    mcda_res = generate_daily_recommendations(db, ranking_method="mcda", refresh=False)
    return {
        "weights": db.get_setting("mcda_weights"),
        "recommendations": mcda_res["recommendations"],
        "method_notes_en": (
            "MCDA computes anchored weighted linear utility (missing criteria anchored at 50.0, lowering evidence coverage). "
            "TOPSIS computes Euclidean closeness to Positive/Negative Ideal Solutions across the active candidate set (set-dependent). "
            "Pareto identifies strictly non-dominated tradeoffs across business relevance, originality, effort, and historical performance. "
            "Legal verification is always enforced as a separate mandatory gate outside all mathematical scores."
        ),
    }


@router.post("/analytics/outcomes/inquiries")
def record_customer_inquiry(
    payload: RecordInquiryRequest,
    user: dict[str, Any] = Depends(require_permission("outcomes.record")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    iid = new_id("inq")
    db.execute(
        """
        INSERT INTO customer_inquiry_summaries (
            id, inquiry_date, inquiry_type, source_platform, related_post_id,
            attribution_method, inquiry_count, notes_my, recorded_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (iid, payload.inquiry_date, payload.inquiry_type, payload.source_platform, payload.related_post_id, payload.attribution_method, payload.inquiry_count, payload.notes_my, user["id"], utc_now_iso()),
    )
    return {"id": iid, "status": "recorded"}


@router.post("/analytics/outcomes/consultations")
def record_consultation_outcome(
    payload: RecordOutcomeRequest,
    user: dict[str, Any] = Depends(require_permission("outcomes.record")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    oid = new_id("out")
    db.execute(
        """
        INSERT INTO consultation_outcomes (
            id, outcome_date, consultation_type, source_platform, related_post_id,
            appointments_booked, consultations_completed, recorded_revenue_mmk, production_cost_mmk,
            notes_my, recorded_by, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (oid, payload.outcome_date, payload.consultation_type, payload.source_platform, payload.related_post_id, payload.appointments_booked, payload.consultations_completed, payload.recorded_revenue_mmk, payload.production_cost_mmk, payload.notes_my, user["id"], utc_now_iso()),
    )
    return {"id": oid, "status": "recorded"}


@router.get("/analytics/experiments")
def list_experiments(
    user: dict[str, Any] = Depends(require_permission("analytics.view")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    exps = db.fetch_all("SELECT * FROM experiments ORDER BY created_at DESC")
    detailed = [evaluate_experiment(db, e["id"]) for e in exps]
    return {"experiments": [d for d in detailed if d]}


@router.post("/analytics/experiments")
def create_experiment(
    payload: CreateExperimentRequest,
    user: dict[str, Any] = Depends(require_permission("experiments.manage")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    eid = new_id("exp")
    now = utc_now_iso()
    db.execute(
        """
        INSERT INTO experiments (
            id, title_my, research_question_my, experiment_type, comparison_dimension,
            variant_a_label, variant_b_label, target_metric, observation_window,
            planned_sample_size, confounding_factors_my, status, created_by, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)
        """,
        (
            eid, payload.title_my, payload.research_question_my, payload.experiment_type,
            payload.comparison_dimension, payload.variant_a_label, payload.variant_b_label,
            payload.target_metric, payload.observation_window, payload.planned_sample_size,
            payload.confounding_factors_my, user["id"], now, now,
        ),
    )
    return {"experiment": evaluate_experiment(db, eid)}


@router.post("/analytics/experiments/{experiment_id}/observations")
def add_experiment_observation(
    experiment_id: str,
    payload: AddExperimentObsRequest,
    user: dict[str, Any] = Depends(require_permission("experiments.manage")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    if payload.variant not in {"A", "B"}:
        raise HTTPException(status_code=400, detail="Variant must be 'A' or 'B'.")
    now = utc_now_iso()
    db.execute(
        "INSERT INTO experiment_observations (id, experiment_id, published_post_id, variant, metric_value, notes_my, observed_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (new_id("eob"), experiment_id, payload.published_post_id, payload.variant, payload.metric_value, payload.notes_my, now, now),
    )
    res = evaluate_experiment(db, experiment_id)
    if not res:
        raise HTTPException(status_code=404, detail="Experiment not found.")
    return res


@router.patch("/analytics/experiments/{experiment_id}/status")
def toggle_experiment_status(
    experiment_id: str,
    status: str,
    user: dict[str, Any] = Depends(require_permission("experiments.manage")),
    db: DatabaseManager = Depends(get_active_db),
) -> dict[str, Any]:
    if status not in {"active", "stopped", "completed"}:
        raise HTTPException(status_code=400, detail="Invalid status.")
    db.execute("UPDATE experiments SET status = ?, updated_at = ? WHERE id = ?", (status, utc_now_iso(), experiment_id))
    return {"status": status}


@router.get("/reports/{report_type}")
def export_business_report(
    report_type: str,
    format: str = "json",
    user: dict[str, Any] = Depends(require_permission("reports.export")),
    db: DatabaseManager = Depends(get_active_db),
) -> Any:
    if report_type not in {"daily", "weekly", "monthly"}:
        raise HTTPException(status_code=400, detail="Invalid report_type (daily|weekly|monthly).")
    report = build_report_data(db, report_type=report_type)
    if format == "csv":
        return Response(
            content=export_report_csv(report),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="sabei_{report_type}_report.csv"'},
        )
    if format == "xlsx":
        return Response(
            content=export_report_xlsx(report),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="sabei_{report_type}_report.xlsx"'},
        )
    if format == "pdf":
        return Response(
            content=export_report_pdf(report),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="sabei_{report_type}_report.pdf"'},
        )
    return report
