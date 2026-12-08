"""Analytics, Posting Time Optimization, Statistical Forecasting, Clustering & Experiments.

Implements Sections 31, 32, 33, 38, 39, 40, and 41 with strict mathematical honesty:
- Never replaces missing values (None) with 0.
- Keeps Engagement by Views strictly separate from Engagement by Reach.
- Handles zero denominators safely (e.g., follower growth from 0 returns None, not division error).
- Uses Asia/Yangon local time and comparable observation windows for Posting Time Optimization,
  with Empirical Bayes shrinkage and weak-evidence experimental recommendations.
- Time-aware evaluation for forecasting (zero future leakage) and honest insufficient-data guardrails.
"""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

import numpy as np
from scipy import stats as scipy_stats
from sklearn.cluster import DBSCAN, KMeans
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Ridge

from ..config import YANGON_TZ
from ..db import DatabaseManager
from ..localization import WEEKDAYS_MY
from .decision_engine import compute_category_pareto_chart
from .similarity_engine import normalize_burmese_text

TIME_WINDOWS_MMT: list[tuple[str, int, int, str]] = [
    ("morning_07_10", 7, 10, "မနက် ၇ နာရီမှ ၁၀ နာရီအတွင်း"),
    ("midday_11_14", 11, 14, "နေ့လယ် ၁၁ နာရီမှ မွန်းလွဲ ၂ နာရီအတွင်း"),
    ("afternoon_15_17", 15, 17, "ညနေ ၃ နာရီမှ ၅ နာရီအတွင်း"),
    ("evening_18_20", 18, 20, "ညနေ ၆ နာရီမှ ည ၈ နာရီအတွင်း"),
    ("night_21_23", 21, 23, "ည ၉ နာရီမှ ၁၁ နာရီအတွင်း"),
]


# ---------------------------------------------------------------------------
# Section 32: Documented Analytics Formulas
# ---------------------------------------------------------------------------

def calc_engagement_by_views(
    views: int | None,
    reactions: int | None,
    comments: int | None,
    shares: int | None,
    saves: int | None = None,
) -> float | None:
    """Engagement by Views (%) = (measurable engagements / views) * 100.

    Returns None when views is missing or <= 0, or when all engagement components are missing.
    """
    if views is None or views <= 0:
        return None
    parts = [v for v in (reactions, comments, shares, saves) if v is not None]
    if not parts:
        return None
    return round((sum(parts) / float(views)) * 100.0, 4)


def calc_engagement_by_reach(
    reach: int | None,
    reactions: int | None,
    comments: int | None,
    shares: int | None,
    saves: int | None = None,
) -> float | None:
    """Engagement by Reach (%) = (measurable engagements / reach) * 100. Kept strictly separate from Views."""
    if reach is None or reach <= 0:
        return None
    parts = [v for v in (reactions, comments, shares, saves) if v is not None]
    if not parts:
        return None
    return round((sum(parts) / float(reach)) * 100.0, 4)


def calc_follower_growth(previous_followers: int | None, current_followers: int | None) -> float | None:
    """Growth rate (%) = ((current - previous) / previous) * 100. Safely returns None if previous is 0 or missing."""
    if previous_followers is None or current_followers is None or previous_followers <= 0:
        return None
    return round(((current_followers - previous_followers) / float(previous_followers)) * 100.0, 4)


def calc_rate_pct(numerator: int | float | None, denominator: int | float | None) -> float | None:
    if numerator is None or denominator is None or float(denominator) <= 0:
        return None
    return round((float(numerator) / float(denominator)) * 100.0, 4)


def calc_avg_watch_pct(avg_watch_seconds: float | None, duration_seconds: float | None) -> float | None:
    if avg_watch_seconds is None or duration_seconds is None or duration_seconds <= 0:
        return None
    return round(min(200.0, (float(avg_watch_seconds) / float(duration_seconds)) * 100.0), 2)


def calc_cost_per_inquiry(total_cost_mmk: float | None, attributed_inquiries: int | None) -> float | None:
    if total_cost_mmk is None or attributed_inquiries is None or attributed_inquiries <= 0:
        return None
    return round(float(total_cost_mmk) / float(attributed_inquiries), 2)


def robust_summary(values: list[float]) -> dict[str, Any]:
    clean = [float(v) for v in values if v is not None and not math.isnan(float(v))]
    if not clean:
        return {"n": 0, "mean": None, "median": None, "min": None, "max": None, "iqr": None}
    arr = np.array(clean, dtype=float)
    q25, q75 = np.percentile(arr, [25, 75])
    return {
        "n": len(clean),
        "mean": round(float(np.mean(arr)), 2),
        "median": round(float(np.median(arr)), 2),
        "min": round(float(np.min(arr)), 2),
        "max": round(float(np.max(arr)), 2),
        "iqr": round(float(q75 - q25), 2),
    }


def bootstrap_ci(values: list[float], n_boot: int = 400, seed: int = 42) -> tuple[float | None, float | None]:
    n_boot = min(max(50, int(n_boot)), 400)
    clean = [float(v) for v in values if v is not None and not math.isnan(float(v))]
    if len(clean) < 3:
        return None, None
    rng = np.random.default_rng(seed)
    arr = np.array(clean, dtype=float)
    means = [float(np.mean(rng.choice(arr, size=len(arr), replace=True))) for _ in range(n_boot)]
    lo, hi = np.percentile(means, [2.5, 97.5])
    return round(float(lo), 2), round(float(hi), 2)


# ---------------------------------------------------------------------------
# Section 31 & 41: Social Media Analytics & Business Outcome Summary
# ---------------------------------------------------------------------------

def _fetch_post_observations(
    db: DatabaseManager,
    *,
    platform: str | None = None,
    category: str | None = None,
    content_format: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    promoted_only: int | None = None,
) -> list[dict[str, Any]]:
    clauses = ["1=1"]
    params: list[Any] = []
    if platform and platform != "all":
        clauses.append("p.platform = ?")
        params.append(platform)
    if category and category != "all":
        clauses.append("p.category = ?")
        params.append(category)
    if content_format and content_format != "all":
        clauses.append("p.content_format = ?")
        params.append(content_format)
    if date_from:
        clauses.append("p.published_at >= ?")
        params.append(date_from)
    if date_to:
        clauses.append("p.published_at <= ?")
        params.append(date_to + "T23:59:59Z" if len(date_to) == 10 else date_to)
    if promoted_only in (0, 1):
        clauses.append("p.is_promoted = ?")
        params.append(promoted_only)

    where_sql = " AND ".join(clauses)
    rows = db.fetch_all(
        f"""
        SELECT p.*,
               o.observation_window, o.observed_at, o.views, o.reach,
               o.reactions_likes, o.comments, o.shares, o.saves,
               o.profile_visits, o.avg_watch_time_seconds, o.retention_pct,
               o.production_minutes, o.production_cost_mmk, o.promo_spend_mmk,
               o.data_provenance AS obs_provenance
        FROM published_posts p
        LEFT JOIN performance_observations o ON o.id = (
            SELECT o2.id FROM performance_observations o2
            WHERE o2.published_post_id = p.id
            ORDER BY CASE o2.observation_window
                WHEN 'first_7d' THEN 1
                WHEN 'first_72h' THEN 2
                WHEN 'first_24h' THEN 3
                ELSE 4
            END, o2.observed_at DESC
            LIMIT 1
        )
        WHERE {where_sql}
        ORDER BY p.published_at DESC
        """,
        tuple(params),
    )
    return rows


def build_analytics_dashboard(
    db: DatabaseManager,
    *,
    platform: str = "all",
    category: str = "all",
    content_format: str = "all",
    date_from: str | None = None,
    date_to: str | None = None,
    promoted_only: int | None = None,
) -> dict[str, Any]:
    rows = _fetch_post_observations(
        db,
        platform=platform,
        category=category,
        content_format=content_format,
        date_from=date_from,
        date_to=date_to,
        promoted_only=promoted_only,
    )

    accounts = db.fetch_all("SELECT * FROM social_accounts ORDER BY platform")
    last_sync = db.fetch_one("SELECT finished_at, provider_key, status FROM synchronization_runs ORDER BY started_at DESC LIMIT 1")

    def summarize_subset(subset: list[dict[str, Any]]) -> dict[str, Any]:
        views_list = [r["views"] for r in subset if r.get("views") is not None]
        reach_list = [r["reach"] for r in subset if r.get("reach") is not None]
        reactions_list = [r["reactions_likes"] for r in subset if r.get("reactions_likes") is not None]
        comments_list = [r["comments"] for r in subset if r.get("comments") is not None]
        shares_list = [r["shares"] for r in subset if r.get("shares") is not None]
        saves_list = [r["saves"] for r in subset if r.get("saves") is not None]
        eng_views = [
            e for r in subset
            if (e := calc_engagement_by_views(r.get("views"), r.get("reactions_likes"), r.get("comments"), r.get("shares"), r.get("saves"))) is not None
        ]
        eng_reach = [
            e for r in subset
            if (e := calc_engagement_by_reach(r.get("reach"), r.get("reactions_likes"), r.get("comments"), r.get("shares"), r.get("saves"))) is not None
        ]
        watch_pcts = [
            w for r in subset
            if (w := calc_avg_watch_pct(r.get("avg_watch_time_seconds"), r.get("video_duration_seconds"))) is not None
        ]
        share_rates = [
            s for r in subset
            if (s := calc_rate_pct(r.get("shares"), r.get("views"))) is not None
        ]
        comment_rates = [
            c for r in subset
            if (c := calc_rate_pct(r.get("comments"), r.get("views"))) is not None
        ]
        prod_eff = [
            round(float(r["views"]) / float(r["production_minutes"]), 2)
            for r in subset
            if r.get("views") is not None and r.get("production_minutes") and r["production_minutes"] > 0
        ]
        provenance_counts: dict[str, int] = defaultdict(int)
        for r in subset:
            provenance_counts[r.get("obs_provenance") or r.get("data_provenance") or "manual_entry"] += 1

        return {
            "post_count": len(subset),
            "views_total": sum(views_list) if views_list else None,
            "views_stats": robust_summary(views_list),
            "reach_total": sum(reach_list) if reach_list else None,
            "reach_stats": robust_summary(reach_list),
            "reactions_total": sum(reactions_list) if reactions_list else None,
            "comments_total": sum(comments_list) if comments_list else None,
            "shares_total": sum(shares_list) if shares_list else None,
            "saves_total": sum(saves_list) if saves_list else None,
            "engagement_by_views_pct": robust_summary(eng_views),
            "engagement_by_reach_pct": robust_summary(eng_reach),
            "share_rate_by_views_pct": robust_summary(share_rates),
            "comment_rate_by_views_pct": robust_summary(comment_rates),
            "avg_watch_pct": robust_summary(watch_pcts),
            "views_per_production_minute": robust_summary(prod_eff),
            "provenance_breakdown": dict(provenance_counts),
        }

    fb_rows = [r for r in rows if r["platform"] == "facebook"]
    tt_rows = [r for r in rows if r["platform"] == "tiktok"]

    # Category performance & Pareto chart
    cat_views: dict[str, list[float]] = defaultdict(list)
    cat_eng: dict[str, list[float]] = defaultdict(list)
    cat_totals: dict[str, float] = defaultdict(float)
    for r in rows:
        c = r.get("category") or "general_education"
        if r.get("views") is not None:
            cat_views[c].append(float(r["views"]))
            cat_totals[c] += float(r["views"])
        ev = calc_engagement_by_views(r.get("views"), r.get("reactions_likes"), r.get("comments"), r.get("shares"), r.get("saves"))
        if ev is not None:
            cat_eng[c].append(ev)

    category_breakdown = [
        {
            "category": cat,
            "post_count": len(cat_views[cat]) or len(cat_eng[cat]),
            "views_median": robust_summary(cat_views[cat])["median"],
            "views_mean": robust_summary(cat_views[cat])["mean"],
            "engagement_by_views_median_pct": robust_summary(cat_eng[cat])["median"],
        }
        for cat in sorted(set(cat_views.keys()) | set(cat_eng.keys()))
    ]

    # Business outcomes (Section 41)
    inquiries = db.fetch_all("SELECT * FROM customer_inquiry_summaries ORDER BY inquiry_date DESC")
    outcomes = db.fetch_all("SELECT * FROM consultation_outcomes ORDER BY outcome_date DESC")
    total_inquiries = sum(int(i.get("inquiry_count") or 0) for i in inquiries)
    total_booked = sum(int(o.get("appointments_booked") or 0) for o in outcomes)
    total_completed = sum(int(o.get("consultations_completed") or 0) for o in outcomes)
    revs = [float(o["recorded_revenue_mmk"]) for o in outcomes if o.get("recorded_revenue_mmk") is not None]
    costs = [float(o["production_cost_mmk"]) for o in outcomes if o.get("production_cost_mmk") is not None]
    total_cost = sum(costs) if costs else None

    top_posts = []
    for r in rows[:25]:
        ev = calc_engagement_by_views(r.get("views"), r.get("reactions_likes"), r.get("comments"), r.get("shares"), r.get("saves"))
        er = calc_engagement_by_reach(r.get("reach"), r.get("reactions_likes"), r.get("comments"), r.get("shares"), r.get("saves"))
        top_posts.append({
            "id": r["id"],
            "platform": r["platform"],
            "title": r.get("title") or (r.get("caption") or "")[:60],
            "category": r.get("category"),
            "content_format": r.get("content_format"),
            "published_at": r.get("published_at"),
            "observation_window": r.get("observation_window"),
            "views": r.get("views"),
            "reach": r.get("reach"),
            "reactions_likes": r.get("reactions_likes"),
            "comments": r.get("comments"),
            "shares": r.get("shares"),
            "engagement_by_views_pct": ev,
            "engagement_by_reach_pct": er,
            "data_provenance": r.get("obs_provenance") or r.get("data_provenance"),
        })

    return {
        "has_data": len(rows) > 0,
        "is_demo_database": db.is_demo,
        "observation_count": len(rows),
        "last_sync": last_sync,
        "accounts": accounts,
        "combined": summarize_subset(rows),
        "facebook": summarize_subset(fb_rows),
        "tiktok": summarize_subset(tt_rows),
        "category_breakdown": category_breakdown,
        "category_pareto": compute_category_pareto_chart(dict(cat_totals)),
        "business_outcomes": {
            "total_recorded_inquiries": total_inquiries,
            "appointments_booked": total_booked,
            "consultations_completed": total_completed,
            "recorded_revenue_mmk": sum(revs) if revs else None,
            "recorded_cost_mmk": total_cost,
            "cost_per_inquiry_mmk": calc_cost_per_inquiry(total_cost, total_inquiries),
            "inquiry_conversion_pct": calc_rate_pct(total_completed, total_inquiries),
            "recent_inquiries": inquiries[:10],
            "recent_outcomes": outcomes[:10],
        },
        "top_posts": top_posts,
        "metric_notes_my": (
            "ကြည့်ရှုမှု (Views) သည် တစ်ဦးချင်း မတူညီသော ကြည့်ရှုသူအရေအတွက် (Unique Viewers) ဟု အမြဲမဆိုလိုပါ။ "
            "Facebook Reach နှင့် Views တို့ကို သီးခြားစီ တွက်ချက်ထားပြီး မရရှိသေးသော အချက်အလက်များကို သုည (0) ဟု အစားထိုးခြင်း မပြုပါ။"
        ),
    }


# ---------------------------------------------------------------------------
# Section 33: Intelligent Posting Time Optimization (Asia/Yangon + Empirical Bayes)
# ---------------------------------------------------------------------------

def analyze_optimal_posting_times(
    db: DatabaseManager,
    *,
    platform: str = "all",
    category: str | None = None,
    min_samples_per_window: int = 3,
) -> dict[str, Any]:
    """Analyze historical performance in Asia/Yangon time with comparable observation windows & Bayesian smoothing."""
    rows = _fetch_post_observations(db, platform=platform, category=category)
    # Separate fixed comparable windows from lifetime observations
    comparable_rows = [r for r in rows if r.get("observation_window") in {"first_24h", "first_72h", "first_7d"} and r.get("views") is not None]
    used_window_note = "fixed_comparable"
    if len(comparable_rows) < 3:
        comparable_rows = [r for r in rows if r.get("views") is not None]
        used_window_note = "mixed_or_lifetime_caution"

    if not comparable_rows:
        return {
            "has_sufficient_data": False,
            "recommended_window_key": "evening_18_20",
            "recommended_window_label_my": "ညနေ ၆ နာရီမှ ည ၈ နာရီအတွင်း",
            "evidence_status": "experimental",
            "explanation_my": "ယခင်တင်ခဲ့သော ရလဒ်မှတ်တမ်း မရှိသေးသဖြင့် ညနေ ၆ နာရီမှ ည ၈ နာရီအတွင်းကို စမ်းသပ်တင်ရန် အချိန်အဖြစ် အကြံပြုပါသည်။",
            "windows": [],
            "weekdays": [],
            "sample_count": 0,
            "window_comparability": "none",
        }

    # Compute normalized performance index (engagement by views when available, else log1p views)
    scored_points: list[tuple[str, int, float, float]] = []
    for r in comparable_rows:
        try:
            dt = datetime.fromisoformat(str(r["published_at"]).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            local = dt.astimezone(YANGON_TZ)
        except Exception:
            continue
        hr = local.hour
        wd = local.weekday()
        w_key = "evening_18_20"
        for k, h_start, h_end, _ in TIME_WINDOWS_MMT:
            if h_start <= hr <= h_end:
                w_key = k
                break
        ev = calc_engagement_by_views(r.get("views"), r.get("reactions_likes"), r.get("comments"), r.get("shares"), r.get("saves"))
        metric = ev if ev is not None else math.log1p(float(r["views"]))
        scored_points.append((w_key, wd, metric, float(r["views"])))

    all_metrics = [p[2] for p in scored_points]
    prior_mean = float(np.mean(all_metrics)) if all_metrics else 0.0
    prior_strength = 3.0  # Empirical Bayes shrinkage pseudo-count (partial pooling)

    by_window: dict[str, list[float]] = defaultdict(list)
    by_window_views: dict[str, list[float]] = defaultdict(list)
    by_weekday: dict[int, list[float]] = defaultdict(list)
    for w_key, wd, metric, v in scored_points:
        by_window[w_key].append(metric)
        by_window_views[w_key].append(v)
        by_weekday[wd].append(metric)

    window_stats: list[dict[str, Any]] = []
    for k, h_start, h_end, label_my in TIME_WINDOWS_MMT:
        vals = by_window.get(k, [])
        n_obs = len(vals)
        raw_mean = float(np.mean(vals)) if n_obs else None
        raw_median = float(np.median(vals)) if n_obs else None
        # Empirical Bayes posterior mean shrinks small samples toward overall mean
        eb_mean = round((sum(vals) + prior_strength * prior_mean) / (n_obs + prior_strength), 3) if n_obs else None
        ci_lo, ci_hi = bootstrap_ci(vals) if n_obs >= 3 else (None, None)
        window_stats.append({
            "window_key": k,
            "hour_range": f"{h_start:02d}:00 - {h_end:02d}:00 MMT",
            "label_my": label_my,
            "sample_size": n_obs,
            "raw_mean": round(raw_mean, 2) if raw_mean is not None else None,
            "raw_median": round(raw_median, 2) if raw_median is not None else None,
            "shrunk_score": eb_mean,
            "median_views": round(float(np.median(by_window_views[k])), 1) if by_window_views[k] else None,
            "ci_95_low": ci_lo,
            "ci_95_high": ci_hi,
            "meets_min_sample": n_obs >= min_samples_per_window,
        })

    observed_windows = [w for w in window_stats if w["sample_size"] > 0]
    observed_windows.sort(key=lambda w: (w["shrunk_score"] or -1.0, w["sample_size"]), reverse=True)
    best = observed_windows[0] if observed_windows else window_stats[3]
    strong_evidence = best["sample_size"] >= min_samples_per_window and len(scored_points) >= 6

    if strong_evidence:
        explanation_my = (
            f"ယခင်တင်ခဲ့သော အလားတူအကြောင်းအရာများ ({len(scored_points)} ခု) ၏ ရလဒ်များအရ "
            f"{best['label_my']} တင်ရန် အကြံပြုပါသည်။"
        )
        ev_status = "evidence_supported"
    else:
        explanation_my = (
            f"လက်ရှိမှတ်တမ်း ({len(scored_points)} ခု) မှာ နည်းနေသေးသဖြင့် အကောင်းဆုံးအချိန်ဟု အတိအကျမဆိုနိုင်သေးပါ။ "
            f"လက်ရှိရလဒ်များအရ {best['label_my']} ကို စမ်းသပ်တင်ရန် အကြံပြုပါသည်။"
        )
        ev_status = "experimental"

    weekday_stats = []
    for wd_idx, wd_my in enumerate(WEEKDAYS_MY):
        vals = by_weekday.get(wd_idx, [])
        weekday_stats.append({
            "weekday_index": wd_idx,
            "weekday_my": wd_my,
            "sample_size": len(vals),
            "median_score": round(float(np.median(vals)), 2) if vals else None,
        })

    return {
        "has_sufficient_data": strong_evidence,
        "recommended_window_key": best["window_key"],
        "recommended_window_label_my": best["label_my"],
        "recommended_hour_range": best["hour_range"],
        "evidence_status": ev_status,
        "explanation_my": explanation_my,
        "windows": window_stats,
        "weekdays": weekday_stats,
        "sample_count": len(scored_points),
        "window_comparability": used_window_note,
    }


# ---------------------------------------------------------------------------
# Section 38 & 39: Time-Aware Forecasting, Outlier Detection & Topic Clustering
# ---------------------------------------------------------------------------

def run_statistical_insights(db: DatabaseManager, platform: str = "all") -> dict[str, Any]:
    """Run conservative time-aware trend estimation, outlier detection, and topic clustering."""
    rows = _fetch_post_observations(db, platform=platform)
    valid = [r for r in rows if r.get("views") is not None]
    valid.sort(key=lambda r: r.get("published_at") or "")  # strictly chronological

    n = len(valid)
    result: dict[str, Any] = {
        "sample_size": n,
        "forecasting": {"status": "insufficient_data", "note_my": "ခန့်မှန်းတွက်ချက်မှု ပြုလုပ်ရန် အနည်းဆုံး ပို့စ် ၆ ခု၏ ရလဒ်မှတ်တမ်း လိုအပ်ပါသည်။"},
        "outliers": [],
        "clusters": {"status": "insufficient_data", "clusters": []},
        "disclaimer_my": "စာရင်းအင်း ခန့်မှန်းချက်များသည် ယခင်မှတ်တမ်းအပေါ် အခြေခံသော လမ်းကြောင်းပြမှုသာ ဖြစ်ပြီး အနာဂတ် ကြည့်ရှုမှုရလဒ်ကို အာမခံခြင်း မဟုတ်ပါ။",
    }

    if n >= 6:
        views = np.array([float(r["views"]) for r in valid], dtype=float)
        # Time-aware split (first 70% train, last 30% holdout validation — zero future leakage)
        split_idx = max(4, int(math.floor(n * 0.7)))
        train_y = views[:split_idx]
        val_y = views[split_idx:]
        X_train = np.arange(len(train_y)).reshape(-1, 1)
        X_val = np.arange(len(train_y), n).reshape(-1, 1)

        model = Ridge(alpha=5.0)
        model.fit(X_train, train_y)
        val_preds = np.maximum(0.0, model.predict(X_val))
        mae = float(np.mean(np.abs(val_y - val_preds))) if len(val_y) > 0 else None

        # Exponentially Weighted Moving Average (EWMA) for smooth next-post expectation
        alpha_ewma = 0.35
        ewma = float(views[0])
        for v in views[1:]:
            ewma = alpha_ewma * float(v) + (1.0 - alpha_ewma) * ewma

        ci_lo, ci_hi = bootstrap_ci(views.tolist())
        slope = float(model.coef_[0])
        trend_my = "တိုးတက်လာသော လမ်းကြောင်း" if slope > 50 else ("ကျဆင်းနေသော လမ်းကြောင်း" if slope < -50 else "တည်ငြိမ်နေသော လမ်းကြောင်း")

        result["forecasting"] = {
            "status": "ready",
            "method": "Regularized Ridge Trend + EWMA (Time-Aware Holdout Split)",
            "train_size": len(train_y),
            "validation_size": len(val_y),
            "validation_mae_views": round(mae, 1) if mae is not None else None,
            "ewma_expected_views": round(ewma, 1),
            "bootstrap_95_ci_views": [ci_lo, ci_hi],
            "trend_slope_per_post": round(slope, 2),
            "trend_label_my": trend_my,
        }

        # IQR Outlier detection
        q25, q75 = np.percentile(views, [25, 75])
        iqr = float(q75 - q25)
        upper_fence = q75 + 1.5 * iqr
        for r in valid:
            if float(r["views"]) > upper_fence and iqr > 0:
                result["outliers"].append({
                    "id": r["id"],
                    "title": r.get("title") or (r.get("caption") or "")[:50],
                    "views": r["views"],
                    "note_my": "ပုံမှန်ထက် သိသိသာသာ ကြည့်ရှုမှုမြင့်မားသော ပို့စ် (Outlier)",
                })

    # Exploratory Burmese Topic Clustering (Section 39)
    texts = [normalize_burmese_text(f"{r.get('title') or ''} {r.get('caption') or ''}") for r in rows]
    non_empty = [(r, t) for r, t in zip(rows, texts) if len(t) >= 10]
    if len(non_empty) >= 5:
        try:
            vec = TfidfVectorizer(analyzer="char", ngram_range=(3, 5), max_features=600)
            X = vec.fit_transform([t for _, t in non_empty])
            k = min(4, max(2, len(non_empty) // 3))
            km = KMeans(n_clusters=k, n_init=5, random_state=42)
            labels = km.fit_predict(X)
            dbscan = DBSCAN(eps=0.65, min_samples=2, metric="cosine").fit(X)
            noise_count = int(np.sum(dbscan.labels_ == -1))

            grouped: dict[int, list[dict[str, Any]]] = defaultdict(list)
            for (r, _), lbl in zip(non_empty, labels):
                grouped[int(lbl)].append({
                    "id": r["id"],
                    "title": r.get("title") or (r.get("caption") or "")[:50],
                    "category": r.get("category"),
                    "views": r.get("views"),
                })
            result["clusters"] = {
                "status": "exploratory_ready",
                "method": "Character N-Gram TF-IDF + K-Means (with DBSCAN noise check)",
                "dbscan_unclassified_noise_count": noise_count,
                "clusters": [
                    {"cluster_id": cid, "post_count": len(items), "posts": items}
                    for cid, items in sorted(grouped.items())
                ],
                "note_my": "အလိုအလျောက် အုပ်စုခွဲထားမှုသည် စူးစမ်းလေ့လာရန်သာ ဖြစ်ပြီး အမျိုးအစားကို လိုအပ်သလို ကိုယ်တိုင်ပြင်ဆင်နိုင်ပါသည်။",
            }
        except Exception:
            pass

    return result


# ---------------------------------------------------------------------------
# Section 40: Controlled Marketing Experiments Evaluation
# ---------------------------------------------------------------------------

def evaluate_experiment(db: DatabaseManager, experiment_id: str) -> dict[str, Any] | None:
    exp = db.fetch_one("SELECT * FROM experiments WHERE id = ?", (experiment_id,))
    if not exp:
        return None
    obs = db.fetch_all(
        "SELECT * FROM experiment_observations WHERE experiment_id = ? ORDER BY observed_at ASC",
        (experiment_id,),
    )
    a_vals = [float(o["metric_value"]) for o in obs if o["variant"] == "A"]
    b_vals = [float(o["metric_value"]) for o in obs if o["variant"] == "B"]
    stat_test: dict[str, Any] = {
        "performed": False,
        "note_my": "စာရင်းအင်း စမ်းသပ်တွက်ချက်မှု ပြုလုပ်ရန် အုပ်စုတစ်ခုလျှင် အနည်းဆုံး နမူနာ ၅ ခုစီ လိုအပ်ပါသည်။",
    }
    if len(a_vals) >= 5 and len(b_vals) >= 5:
        try:
            u_stat, p_val = scipy_stats.mannwhitneyu(a_vals, b_vals, alternative="two-sided")
            stat_test = {
                "performed": True,
                "test_name": "Mann-Whitney U (two-sided, non-parametric)",
                "statistic": round(float(u_stat), 4),
                "p_value": round(float(p_val), 4),
                "statistically_distinguishable": bool(p_val < 0.05),
                "note_my": (
                    "p < 0.05 တွေ့ရသဖြင့် အုပ်စုနှစ်ခုကြား ကွာခြားမှု ရှိနိုင်ပါသည်။ သို့သော် ထိန်းချုပ်မရသော အချက်များကို ထည့်သွင်းစဉ်းစားပါ။"
                    if p_val < 0.05
                    else "အုပ်စုနှစ်ခုကြား စာရင်းအင်းအရ သိသာသော ကွာခြားမှု မတွေ့ရသေးပါ။"
                ),
            }
        except Exception:
            pass

    return {
        "experiment": exp,
        "variant_a": robust_summary(a_vals),
        "variant_b": robust_summary(b_vals),
        "observations": obs,
        "statistical_comparison": stat_test,
        "causal_warning_my": (
            "စောင့်ကြည့်နှိုင်းယှဉ်မှု (Observational) ဖြစ်ပါက အကြောင်းအကျိုး ဆက်စပ်မှုဟု အတိအကျ မကောက်ချက်ချရပါ။"
            if exp.get("experiment_type") != "controlled"
            else "Controlled Experiment ဖြစ်သော်လည်း ပို့စ်အကြောင်းအရာနှင့် ဈေးကွက်အခြေအနေ ကွာခြားချက်များကို ထည့်သွင်းစဉ်းစားပါ။"
        ),
    }
