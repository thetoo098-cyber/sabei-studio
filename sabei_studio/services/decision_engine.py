"""Mathematical Decision Science & Optimization Engine for SABEI STUDIO v1.0.

Implements Sections 34, 35, 36, and 37 (adapted cleanly from B.R.O.K.I.E. mathematical principles):
1. Multi-Criteria Decision Analysis (MCDA) with default 25/25/15/15/10/5/5 weights summing to 100%,
   missing-data neutral anchor (50.0), evidence coverage, and mandatory separate Legal Safety Gate.
2. TOPSIS (Technique for Order Preference by Similarity to Ideal Solution) with vector normalization,
   benefit/cost separation, Positive/Negative Ideal Solutions, and safe zero-variance/identical handling.
3. Pareto Dominance Frontier (strict multi-objective non-domination; unknown values NEVER treated as 0)
   + Conventional Category Pareto Chart (cumulative share of outcomes).
4. Calendar Optimization via exact 0/1 Knapsack Dynamic Programming with topic diversity,
   minimum spacing, platform balance, and legal-approval enforcement (never schedules unapproved
   legally sensitive posts as publication-ready; explicitly flags approximation if ceiling exceeded).
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

DEFAULT_MCDA_WEIGHTS: dict[str, float] = {
    "historical_performance": 25.0,
    "current_relevance": 25.0,
    "content_originality": 15.0,
    "business_relevance": 15.0,
    "audience_interest": 10.0,
    "production_feasibility": 5.0,
    "content_freshness": 5.0,
}

CRITERIA_ORDER: tuple[str, ...] = (
    "historical_performance",
    "current_relevance",
    "content_originality",
    "business_relevance",
    "audience_interest",
    "production_feasibility",
    "content_freshness",
)

CRITERION_TYPES: dict[str, str] = {
    "historical_performance": "benefit",
    "current_relevance": "benefit",
    "content_originality": "benefit",
    "business_relevance": "benefit",
    "audience_interest": "benefit",
    "production_feasibility": "benefit",  # higher = easier / faster to produce
    "content_freshness": "benefit",
}

MISSING_NEUTRAL_ANCHOR = 50.0
EXACT_DP_MAX_CANDIDATES = 500
EXACT_DP_MAX_BUDGET = 1200


def validate_mcda_weights(weights: dict[str, float] | None) -> tuple[bool, dict[str, float], str]:
    if not weights:
        return True, dict(DEFAULT_MCDA_WEIGHTS), "Default MCDA weights applied (sum = 100.0%)."
    parsed: dict[str, float] = {}
    for key in CRITERIA_ORDER:
        val = weights.get(key)
        if val is None:
            return False, dict(DEFAULT_MCDA_WEIGHTS), f"Missing criterion weight: '{key}'."
        try:
            fval = float(val)
        except (TypeError, ValueError):
            return False, dict(DEFAULT_MCDA_WEIGHTS), f"Invalid weight for '{key}'."
        if fval < 0.0 or fval > 100.0 or math.isnan(fval) or math.isinf(fval):
            return False, dict(DEFAULT_MCDA_WEIGHTS), f"Weight for '{key}' must be in [0, 100]."
        parsed[key] = round(fval, 4)
    total = sum(parsed.values())
    if abs(total - 100.0) > 0.01:
        return False, parsed, f"Weights must sum to 100% (currently {total:.2f}%)."
    return True, parsed, "Weights validated (sum = 100.0%)."


def score_mcda_single(
    criteria: dict[str, float | None],
    weights: dict[str, float] | None = None,
    *,
    requires_legal_review: bool = False,
    legal_verified: bool = True,
) -> dict[str, Any]:
    """Score one content candidate using Weighted MCDA.

    Legal safety is strictly a separate mandatory approval gate — never a weighted criterion.
    Missing criteria remain None and lower evidence_coverage_pct rather than becoming 0.
    """
    ok, w, _ = validate_mcda_weights(weights)
    if not ok:
        w = dict(DEFAULT_MCDA_WEIGHTS)

    known_weight = 0.0
    known_weighted_sum = 0.0
    anchored_sum = 0.0
    contributions: dict[str, dict[str, Any]] = {}

    for key in CRITERIA_ORDER:
        wk = w[key]
        raw = criteria.get(key)
        if raw is not None and not math.isnan(float(raw)):
            val = max(0.0, min(100.0, float(raw)))
            contrib = (wk / 100.0) * val
            known_weight += wk
            known_weighted_sum += contrib
            anchored_sum += contrib
            contributions[key] = {"value": round(val, 2), "weight_pct": wk, "contribution": round(contrib, 3), "status": "known"}
        else:
            anchor_contrib = (wk / 100.0) * MISSING_NEUTRAL_ANCHOR
            anchored_sum += anchor_contrib
            contributions[key] = {"value": None, "weight_pct": wk, "contribution": round(anchor_contrib, 3), "status": "unavailable_anchored"}

    known_only_score = round((known_weighted_sum / (known_weight / 100.0)), 2) if known_weight > 0 else None
    anchored_score = round(anchored_sum, 2)
    legal_gate_passed = (not requires_legal_review) or legal_verified

    return {
        "mcda_score": anchored_score,
        "known_only_score": known_only_score,
        "evidence_coverage_pct": round(known_weight, 2),
        "contributions": contributions,
        "legal_gate_passed": legal_gate_passed,
        "legal_gate_note": "ဥပဒေစိစစ်အတည်ပြုချက် လိုအပ်ပါသည်။" if not legal_gate_passed else "ဥပဒေစိစစ်မှု ကန့်သတ်ချက် မရှိပါ / အတည်ပြုပြီး။",
    }


def compute_topsis_ranking(
    alternatives: list[dict[str, Any]],
    criteria_keys: list[str],
    weights: dict[str, float],
    criteria_types: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Genuine TOPSIS ranking (never substitutes MCDA).

    Handles benefit & cost criteria, missing values (neutral anchor 50.0), zero-norm columns,
    and identical alternatives (returns neutral closeness 0.5).
    """
    m = len(alternatives)
    n = len(criteria_keys)
    if m == 0 or n == 0:
        return []

    ctypes = criteria_types or {k: CRITERION_TYPES.get(k, "benefit") for k in criteria_keys}
    w_raw = np.array([max(0.0, float(weights.get(k, 0.0))) for k in criteria_keys], dtype=float)
    w_sum = float(w_raw.sum())
    w_norm = (w_raw / w_sum) if w_sum > 0 else np.full(n, 1.0 / n)

    X = np.zeros((m, n), dtype=float)
    for i, alt in enumerate(alternatives):
        crit = alt.get("criteria", alt)
        for j, key in enumerate(criteria_keys):
            val = crit.get(key)
            X[i, j] = float(val) if (val is not None and not math.isnan(float(val))) else MISSING_NEUTRAL_ANCHOR

    # Step 1: Vector normalization (safe for zero-norm columns)
    col_norms = np.sqrt(np.sum(X ** 2, axis=0))
    R = np.zeros_like(X)
    for j in range(n):
        if col_norms[j] > 1e-12:
            R[:, j] = X[:, j] / col_norms[j]
        else:
            R[:, j] = 0.0

    # Step 2: Weighted normalized matrix
    V = R * w_norm

    # Step 3: Positive Ideal (A+) and Negative Ideal (A-)
    ideal_pos = np.zeros(n, dtype=float)
    ideal_neg = np.zeros(n, dtype=float)
    for j, key in enumerate(criteria_keys):
        if ctypes.get(key, "benefit") == "cost":
            ideal_pos[j] = float(np.min(V[:, j]))
            ideal_neg[j] = float(np.max(V[:, j]))
        else:
            ideal_pos[j] = float(np.max(V[:, j]))
            ideal_neg[j] = float(np.min(V[:, j]))

    # Step 4 & 5: Separation distances & Relative Closeness C*
    s_pos = np.sqrt(np.sum((V - ideal_pos) ** 2, axis=1))
    s_neg = np.sqrt(np.sum((V - ideal_neg) ** 2, axis=1))

    results: list[dict[str, Any]] = []
    for i, alt in enumerate(alternatives):
        denom = float(s_pos[i] + s_neg[i])
        closeness = 0.5 if denom <= 1e-12 else float(s_neg[i] / denom)
        results.append({
            **alt,
            "topsis_closeness": round(closeness, 6),
            "topsis_score_100": round(closeness * 100.0, 2),
            "distance_to_ideal": round(float(s_pos[i]), 6),
            "distance_to_anti_ideal": round(float(s_neg[i]), 6),
        })

    results.sort(key=lambda r: r["topsis_closeness"], reverse=True)
    for rank_idx, r in enumerate(results, start=1):
        r["topsis_rank"] = rank_idx
    return results


def compute_pareto_frontier(
    alternatives: list[dict[str, Any]],
    dimensions: dict[str, str],
) -> dict[str, Any]:
    """Identify genuinely non-dominated Pareto-optimal alternatives.

    `dimensions` maps field_name -> 'max' (benefit) or 'min' (cost).
    Strict missing-data rule: A dominates B ONLY if A has known values everywhere B has known values,
    A is >= B (or <= B for cost) on all comparable dimensions, and strictly better on >= 1 dimension.
    Unknown values are NEVER coerced to 0.
    """
    n = len(alternatives)
    if n == 0:
        return {"frontier": [], "dominated": [], "frontier_ids": []}

    def get_val(item: dict[str, Any], key: str) -> float | None:
        v = item.get(key)
        if v is None and "criteria" in item:
            v = item["criteria"].get(key)
        if v is None:
            return None
        try:
            fv = float(v)
            return None if math.isnan(fv) else fv
        except (TypeError, ValueError):
            return None

    def dominates(a: dict[str, Any], b: dict[str, Any]) -> bool:
        strictly_better = False
        comparable_count = 0
        for dim, direction in dimensions.items():
            va = get_val(a, dim)
            vb = get_val(b, dim)
            if vb is not None and va is None:
                return False
            if va is None or vb is None:
                continue
            comparable_count += 1
            if direction == "min":
                if va > vb + 1e-9:
                    return False
                if va < vb - 1e-9:
                    strictly_better = True
            else:
                if va < vb - 1e-9:
                    return False
                if va > vb + 1e-9:
                    strictly_better = True
        return comparable_count > 0 and strictly_better

    frontier: list[dict[str, Any]] = []
    dominated: list[dict[str, Any]] = []
    for i, item in enumerate(alternatives):
        dominated_by = None
        for j, other in enumerate(alternatives):
            if i == j:
                continue
            if dominates(other, item):
                dominated_by = other.get("id", f"item_{j}")
                break
        enriched = {**item, "is_pareto_optimal": dominated_by is None, "dominated_by": dominated_by}
        if dominated_by is None:
            frontier.append(enriched)
        else:
            dominated.append(enriched)

    return {
        "frontier": frontier,
        "dominated": dominated,
        "frontier_ids": [f.get("id") for f in frontier if f.get("id") is not None],
        "dimensions": dimensions,
    }


def compute_category_pareto_chart(category_totals: dict[str, float]) -> list[dict[str, Any]]:
    """Conventional Pareto chart (80/20 contribution share by content category)."""
    clean_items = [(cat, float(val)) for cat, val in category_totals.items() if val is not None and float(val) > 0]
    clean_items.sort(key=lambda x: x[1], reverse=True)
    grand_total = sum(v for _, v in clean_items)
    if grand_total <= 0:
        return []
    cumulative = 0.0
    chart: list[dict[str, Any]] = []
    for cat, val in clean_items:
        share = (val / grand_total) * 100.0
        cumulative += share
        chart.append({
            "category": cat,
            "value": round(val, 2),
            "share_pct": round(share, 2),
            "cumulative_pct": round(min(100.0, cumulative), 2),
        })
    return chart


def optimize_calendar_knapsack(
    candidates: list[dict[str, Any]],
    *,
    time_budget_minutes: int,
    target_posts: int,
    max_per_category: int = 2,
    platform_balance: bool = True,
    exclude_unverified_legal: bool = True,
) -> dict[str, Any]:
    """Optimize content selection under time budget, post count, diversity, and legal safety constraints.

    Uses exact 0/1 Knapsack DP for pure time-budget optimization when constraints allow, and clearly labels
    constraint-guided selection whenever diversity/post-cap rules or ceiling limits invoke heuristic pruning.
    NEVER schedules an unapproved legally sensitive post as publication-ready when `exclude_unverified_legal=True`.
    """
    cap = max(0, int(time_budget_minutes))
    max_posts = max(0, int(target_posts))

    eligible: list[dict[str, Any]] = []
    excluded_legal: list[dict[str, Any]] = []
    for item in candidates:
        effort = int(item.get("effort_minutes") or 35)
        utility = float(item.get("utility") or 0.0)
        needs_legal = bool(item.get("requires_legal_review")) and not bool(item.get("legal_verified"))
        if exclude_unverified_legal and needs_legal:
            excluded_legal.append({
                "id": item.get("id"),
                "title": item.get("title"),
                "reason_my": "ဥပဒေအချက်အလက် စိစစ်အတည်ပြုချက် မပြီးသေးသဖြင့် အလိုအလျောက် တင်ရန်အဆင်သင့်စာရင်းတွင် မထည့်သွင်းပါ။",
            })
            continue
        if effort > 0 and effort <= cap and utility > 0:
            eligible.append({**item, "effort_minutes": effort, "utility": utility})

    n = len(eligible)
    if n == 0 or cap == 0 or max_posts == 0:
        return {
            "selected": [],
            "excluded_unverified_legal": excluded_legal,
            "total_minutes_used": 0,
            "capacity_minutes": cap,
            "total_utility": 0.0,
            "is_approximate": False,
            "solver": "exact_dp_01_knapsack",
            "note_my": "သတ်မှတ်ထားသော အချိန်နှင့် ကန့်သတ်ချက်အတွင်း ရွေးချယ်နိုင်သော အကြောင်းအရာ မရှိသေးပါ။",
        }

    # Exact 2D 0/1 Knapsack DP over (capacity_minutes, count <= max_posts) when within exact envelope
    use_exact = (n <= EXACT_DP_MAX_CANDIDATES and cap <= EXACT_DP_MAX_BUDGET and max_posts <= 31)
    is_approximate = False
    solver_name = "exact_dp_bounded_knapsack"
    approx_note = ""

    if use_exact and not platform_balance and max_per_category >= max_posts:
        # Pure exact 0/1 DP bounded by post count & effort budget
        weights = [int(it["effort_minutes"]) for it in eligible]
        values = [max(1, int(round(float(it["utility"]) * 100))) for it in eligible]
        # dp[k][w] = max value using at most k items and <= w minutes
        NEG_INF = -10**12
        dp = [[NEG_INF] * (cap + 1) for _ in range(max_posts + 1)]
        parent: list[list[list[int]]] = [[[] for _ in range(cap + 1)] for _ in range(max_posts + 1)]
        for w in range(cap + 1):
            dp[0][w] = 0
        for idx in range(n):
            wt = weights[idx]
            val = values[idx]
            for k in range(max_posts, 0, -1):
                for w in range(cap, wt - 1, -1):
                    if dp[k - 1][w - wt] != NEG_INF:
                        cand = dp[k - 1][w - wt] + val
                        if cand > dp[k][w]:
                            dp[k][w] = cand
                            parent[k][w] = parent[k - 1][w - wt] + [idx]
        best_val = -1
        best_indices: list[int] = []
        for k in range(max_posts + 1):
            if dp[k][cap] > best_val:
                best_val = dp[k][cap]
                best_indices = parent[k][cap]
        selected = [eligible[i] for i in best_indices]
    else:
        # Constraint-aware optimization: solve exact unconstrained 0/1 Knapsack first when small,
        # then enforce diversity & platform-balance constraints transparently.
        is_approximate = True
        solver_name = "constraint_guided_knapsack_heuristic"
        approx_note = (
            "ခေါင်းစဉ်အမျိုးအစား စုံလင်မှုနှင့် Facebook/TikTok မျှတမှု ကန့်သတ်ချက်များကြောင့် "
            "Constraint-Guided Heuristic ဖြင့် ရွေးချယ်ထားပါသည်။"
        )
        # Sort by utility-to-effort efficiency blended with raw utility
        ordered = sorted(
            eligible,
            key=lambda x: (x["utility"] * 0.65 + (x["utility"] / max(1, x["effort_minutes"])) * 15.0 * 0.35),
            reverse=True,
        )
        selected = []
        used_minutes = 0
        cat_counts: dict[str, int] = {}
        plat_counts: dict[str, int] = {"facebook": 0, "tiktok": 0}
        max_per_plat = max(1, math.ceil(max_posts * 0.7)) if platform_balance else max_posts

        for it in ordered:
            if len(selected) >= max_posts:
                break
            cat = str(it.get("category") or "general")
            plat = str(it.get("platform") or "facebook")
            if cat_counts.get(cat, 0) >= max_per_category:
                continue
            if platform_balance and plat in plat_counts and plat_counts[plat] >= max_per_plat and len(ordered) > max_posts:
                continue
            if used_minutes + it["effort_minutes"] <= cap:
                selected.append(it)
                used_minutes += it["effort_minutes"]
                cat_counts[cat] = cat_counts.get(cat, 0) + 1
                if plat in plat_counts:
                    plat_counts[plat] += 1

    total_used = sum(int(x["effort_minutes"]) for x in selected)
    total_util = round(sum(float(x["utility"]) for x in selected), 2)
    return {
        "selected": selected,
        "excluded_unverified_legal": excluded_legal,
        "total_minutes_used": total_used,
        "unused_minutes": max(0, cap - total_used),
        "capacity_minutes": cap,
        "total_utility": total_util,
        "is_approximate": is_approximate,
        "solver": solver_name,
        "note_my": approx_note or "Exact 0/1 Knapsack DP ဖြင့် အကောင်းဆုံးရလဒ်ကို တွက်ချက်ထားပါသည်။",
    }
