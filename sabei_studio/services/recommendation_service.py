"""Proactive Daily Content Recommendations & AI Suggestion Engine (Sections 13 & 27).

Combines:
- Business priorities & owner opt-in rules (never recommends property listings unless enabled!)
- Historical performance by category (from real/imported data when available)
- Burmese similarity check against historical posts (originality & freshness)
- Verified MCDA + TOPSIS + Pareto frontier analysis
- Posting time optimization in Asia/Yangon time
- Owner feedback learning (accepted/rejected/dismissed adjustments)
- Mandatory separate Legal Safety Gate
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from ..db import DatabaseManager, new_id, utc_now_iso
from ..localization import now_yangon
from .analytics_engine import analyze_optimal_posting_times, build_analytics_dashboard
from .content_service import scan_legal_claims
from .decision_engine import (
    CRITERIA_ORDER,
    DEFAULT_MCDA_WEIGHTS,
    compute_pareto_frontier,
    compute_topsis_ranking,
    score_mcda_single,
)
from .similarity_engine import compare_against_history

CURATED_TOPIC_BANK: list[dict[str, Any]] = [
    {
        "slug": "garan_deposit_check",
        "title_my": "ဂရန်မြေ ဝယ်ယူရာတွင် စရန်မချမီ စစ်ဆေးသင့်သည့် အရေးကြီးအချက် (၄) ချက်",
        "platform": "facebook",
        "content_format": "educational_article",
        "category": "property_documentation",
        "effort_minutes": 35,
        "business_relevance": 96.0,
        "current_relevance": 90.0,
        "production_req_my": "ပညာပေး ပိုစတာပုံ (၁) ပုံ + စံပယ်တရားဝင် အမှတ်တံဆိပ်",
        "draft_outline_my": "ဂရန်မြေ ဝယ်ယူတော့မည်ဆိုပါက စရန်ငွေမပေးမီ မူရင်းဂရန်စာချုပ် စစ်မှန်မှု၊ အမည်ပေါက်နှင့် ရောင်းချသူ ကိုက်ညီမှု၊ ဂရန်သက်တမ်း ကျန်ရှိမှုနှင့် ဆက်စပ်စာချုပ် အဆင့်ဆင့်ကို စနစ်တကျ စစ်ဆေးရန် အရေးကြီးပါသည်။\n\nစရန်မချမီ စာရွက်စာတမ်း စစ်ဆေးလိုပါက စံပယ်အိမ်ခြံမြေနှင့် ဥပဒေကုမ္ပဏီ (Hotline: 09 5032315 / ဥပဒေအကြံပေးဌာန: 09 88 5032315) သို့ ဆက်သွယ်တိုင်ပင်နိုင်ပါသည်။",
    },
    {
        "slug": "scam_red_flags_short_video",
        "title_my": "အိမ်ခြံမြေ အရောင်းအဝယ်တွင် အလိမ်မခံရအောင် ရှောင်ကြဉ်ရမည့် သတိပေးလက္ခဏာ (၃) ချက်",
        "platform": "tiktok",
        "content_format": "short_video",
        "category": "scam_prevention",
        "effort_minutes": 45,
        "business_relevance": 94.0,
        "current_relevance": 92.0,
        "production_req_my": "၄၅ စက္ကန့် ဒေါင်လိုက်ဗီဒီယို (9:16) + စံပယ်တံဆိပ် (အပေါ်ပိုင်း Safe Zone)",
        "draft_outline_my": "ဈေးကွက်ပေါက်ဈေးထက် အလွန်နည်းနေသော မြေကွက်များ၊ မူရင်းစာရွက်စာတမ်း မပြဘဲ စရန်အမြန်တောင်းခြင်းနှင့် ပိုင်ရှင်အစစ်မဟုတ်ဘဲ ကိုယ်စားလှယ်လွှဲစာ မပြည့်စုံဘဲ ရောင်းချခြင်းတို့ကို အထူးသတိပြုပါ။",
    },
    {
        "slug": "permit_vs_garan_carousel",
        "title_my": "ပါမစ်မြေနှင့် ဂရန်မြေ — မိသားစုအိမ်ဝယ်မည့်သူများ သိထားသင့်သည့် ကွာခြားချက်",
        "platform": "facebook",
        "content_format": "carousel",
        "category": "ownership_concepts",
        "effort_minutes": 50,
        "business_relevance": 92.0,
        "current_relevance": 86.0,
        "production_req_my": "ပုံတွဲ (Carousel) ၄-၅ ပုံ (1080×1350) + စံပယ်အမှတ်တံဆိပ်",
        "draft_outline_my": "ရန်ကုန်နှင့် မြောက်ဒဂုံဘက်တွင် အိမ်မြေဝယ်ယူမည့် မိသားစုများအတွက် ပါမစ်မြေနှင့် ဂရန်မြေ၏ အခြေခံစာရွက်စာတမ်း ကွာခြားချက်နှင့် ကြိုတင်စိစစ်သင့်သော အချက်များကို ရှင်းလင်းဖော်ပြထားပါသည်။",
    },
    {
        "slug": "sp_gp_overseas_families",
        "title_my": "ပြည်ပရောက် မိသားစုများ အိမ်ခြံမြေဝယ်ယူရာတွင် SP နှင့် GP ကိုယ်စားလှယ်လွှဲစာ သိကောင်းစရာ",
        "platform": "facebook",
        "content_format": "educational_article",
        "category": "real_estate_legal_education",
        "effort_minutes": 40,
        "business_relevance": 93.0,
        "current_relevance": 88.0,
        "production_req_my": "ပညာပေး ပုံ (၁) ပုံ + တရားဝင် ဆက်သွယ်ရန် ဖုန်းနံပါတ်",
        "draft_outline_my": "ပြည်ပတွင် ရောက်ရှိနေသော မိသားစုဝင်များအနေဖြင့် မြန်မာနိုင်ငံတွင် အိမ်ခြံမြေ ရောင်းဝယ်လွှဲပြောင်းလိုပါက အထူးကိုယ်စားလှယ်လွှဲစာ (SP) နှင့် အထွေထွေကိုယ်စားလှယ်လွှဲစာ (GP) တို့၏ လုပ်ထုံးလုပ်နည်းကို ကြိုတင်နားလည်ထားရန် လိုအပ်ပါသည်။",
    },
    {
        "slug": "first_time_buyer_checklist_quiz",
        "title_my": "ဗဟုသုတ မေးခွန်း — တိုက်ခန်းဝယ်ယူရာတွင် စရန်မချမီ ဘယ်စာရွက်ကို အရင်ဆုံး စစ်ဆေးသင့်သလဲ",
        "platform": "facebook",
        "content_format": "quiz",
        "category": "educational_quiz",
        "effort_minutes": 25,
        "business_relevance": 84.0,
        "current_relevance": 82.0,
        "production_req_my": "မေးခွန်းပိုစတာပုံ (1080×1080) + စံပယ်တံဆိပ်",
        "draft_outline_my": "တိုက်ခန်းဝယ်ယူတော့မယ်ဆိုရင် အောက်ပါအချက်တွေထဲက ဘယ်အချက်ကို အရင်ဆုံး စစ်ဆေးသင့်သလဲ။ (က) BCC နှင့် မူရင်းဆက်စပ်စာချုပ် (ခ) အခန်းဆေးအရောင် (ဂ) ဓာတ်ပုံလှပမှု — ကွန်မန့်မှာ ဖြေကြည့်ကြပါဦးရှင်။",
    },
    {
        "slug": "seller_preparation_guide",
        "title_my": "မိမိအိမ်ခြံမြေကို စိတ်ချလက်ချ ရောင်းချနိုင်ရန် ပိုင်ရှင်များ ကြိုတင်စုစည်းထားသင့်သည့် စာရွက်စာတမ်းများ",
        "platform": "facebook",
        "content_format": "short_caption",
        "category": "seller_education",
        "effort_minutes": 30,
        "business_relevance": 86.0,
        "current_relevance": 80.0,
        "production_req_my": "စာရင်းပုံပြ (Checklist) ၁ ပုံ + စံပယ်တံဆိပ်",
        "draft_outline_my": "အိမ်ခြံမြေ ရောင်းချလိုသော ပိုင်ရှင်များအနေဖြင့် ဝယ်သူဘက်မှ စစ်ဆေးလာချိန်တွင် အဆင်သင့်ဖြစ်စေရန် မူရင်းပိုင်ဆိုင်မှုစာချုပ်၊ အခွန်ပြေစာများနှင့် မိသားစုသဘောတူညီချက်များကို ကြိုတင်ပြင်ဆင်ထားသင့်ပါသည်။",
    },
    {
        "slug": "consultation_one_roof_video",
        "title_my": "အိမ်ခြံမြေ အကျိုးဆောင်နှင့် ဥပဒေအကြံပေး တစ်နေရာတည်းမှာ ဘာကြောင့် အရေးကြီးသလဲ",
        "platform": "tiktok",
        "content_format": "short_video",
        "category": "consultation_awareness",
        "effort_minutes": 35,
        "business_relevance": 90.0,
        "current_relevance": 84.0,
        "production_req_my": "၃၀-၄၅ စက္ကန့် ရုံးခန်းမိတ်ဆက်/ရှင်းပြ ဗီဒီယို + စံပယ်တံဆိပ်",
        "draft_outline_my": "အိမ်ခြံမြေ အရောင်းအဝယ်တစ်ခုမှာ ဝယ်ဖို့ရောင်းဖို့တင်မကဘဲ စာရွက်စာတမ်းစစ်ဆေးခြင်း၊ ဥပဒေအကြံပေးခြင်းနဲ့ စာချုပ်ချုပ်ဆိုခြင်းအားလုံး စနစ်တကျ ဖြစ်ဖို့ လိုအပ်ပါတယ်။ စံပယ်အိမ်ခြံမြေ (မြောက်ဒဂုံ) တွင် တစ်နေရာတည်း စုံလင်စွာ ဆွေးနွေးနိုင်ပါသည်။",
    },
    {
        "slug": "relatable_viewing_humor",
        "title_my": "အိမ်လိုက်ကြည့်တဲ့အခါ မိသားစုတိုင်း ကြုံရတတ်တဲ့ ပျော်စရာအခိုက်အတန့်လေးများ",
        "platform": "facebook",
        "content_format": "discussion_question",
        "category": "relatable_humor",
        "effort_minutes": 20,
        "business_relevance": 72.0,
        "current_relevance": 78.0,
        "production_req_my": "ပေါ့ပါးသော ပုံ (၁) ပုံ + စံပယ်တံဆိပ်",
        "draft_outline_my": "အိမ်အသစ်လိုက်ကြည့်တဲ့အခါ အဖေက မြေအကျယ်ကို အရင်တိုင်း၊ အမေက မီးဖိုချောင်ကို အရင်ကြည့်၊ သားသမီးတွေက Wi-Fi လိုင်းမိမမိ အရင်စမ်းကြတာ ဟုတ်ရဲ့လားရှင်။ သင့်မိသားစုမှာရော အိမ်ကြည့်ရင် ဘာကိုအရင်ဆုံး ကြည့်တတ်ကြလဲ။",
    },
]


def generate_daily_recommendations(
    db: DatabaseManager,
    *,
    target_date: str | None = None,
    ranking_method: str = "mcda",
    refresh: bool = False,
) -> dict[str, Any]:
    """Generate at least 3 ranked daily content recommendations with 1 primary pick."""
    t_date = target_date or now_yangon().strftime("%Y-%m-%d")
    if not refresh:
        existing = db.fetch_all(
            "SELECT * FROM recommendations WHERE target_date = ? AND status != 'dismissed' ORDER BY rank_position ASC",
            (t_date,),
        )
        if len(existing) >= 3:
            return {
                "target_date": t_date,
                "ranking_method": ranking_method,
                "recommendations": [_hydrate_rec(r) for r in existing],
                "posting_time_analysis": analyze_optimal_posting_times(db),
            }

    profile = db.fetch_one("SELECT * FROM business_profiles LIMIT 1") or {}
    allow_listings = bool(profile.get("allow_property_listings"))
    priorities = set(json.loads(profile.get("strategy_priorities_json") or "[]"))
    weights = db.get_setting("mcda_weights") or DEFAULT_MCDA_WEIGHTS

    analytics = build_analytics_dashboard(db)
    time_opt = analyze_optimal_posting_times(db)
    cat_perf_map: dict[str, float] = {}
    max_med = max((c["views_median"] or 0.0 for c in analytics["category_breakdown"]), default=0.0)
    for c in analytics["category_breakdown"]:
        if c["views_median"] is not None and max_med > 0:
            cat_perf_map[c["category"]] = round(min(100.0, (c["views_median"] / max_med) * 95.0), 2)

    # Incorporate owner recommendation feedback history (accepted boosts, rejected dampens)
    fb_rows = db.fetch_all("SELECT category, action FROM recommendation_feedback ORDER BY created_at DESC LIMIT 60")
    fb_adjust: dict[str, float] = {}
    for fb in fb_rows:
        cat = fb.get("category") or ""
        if not cat:
            continue
        delta = 6.0 if fb["action"] in {"accepted", "approved"} else (-10.0 if fb["action"] in {"rejected", "dismissed"} else 0.0)
        fb_adjust[cat] = max(-20.0, min(15.0, fb_adjust.get(cat, 0.0) + delta))

    # Include verified recent research topics if any exist
    verified_research = db.fetch_all(
        "SELECT * FROM research_articles WHERE verification_status = 'verified' ORDER BY retrieved_at DESC LIMIT 3"
    )

    candidate_pool = list(CURATED_TOPIC_BANK)
    for art in verified_research:
        candidate_pool.append({
            "slug": f"research_{art['id']}",
            "title_my": f"ဈေးကွက်နှင့် စည်းမျဉ်းအသိပညာ — {art['source_title'][:60]}",
            "platform": "facebook",
            "content_format": "educational_article",
            "category": "market_developments",
            "effort_minutes": 40,
            "business_relevance": 92.0,
            "current_relevance": 97.0,
            "production_req_my": "သတင်းအကျဉ်း ပိုစတာ + မူရင်းသတင်းရင်းမြစ် ဖော်ပြချက် + စံပယ်တံဆိပ်",
            "draft_outline_my": f"{art['summary_my']}\n\nရင်းမြစ် — {art['publisher']} ({art.get('jurisdiction') or 'Myanmar'})",
            "source_refs": [{"title": art["source_title"], "publisher": art["publisher"], "url": art["source_url"]}],
        })

    evaluated: list[dict[str, Any]] = []
    for item in candidate_pool:
        if item["category"] == "property_listing" and not allow_listings:
            continue

        sim = compare_against_history(db, item["title_my"], item["draft_outline_my"], category=item["category"], top_k=3)
        originality = round(max(15.0, (1.0 - sim["highest_score"]) * 100.0), 2)
        recent_age = sim["matches"][0]["age_days"] if sim["matches"] and sim["matches"][0].get("age_days") is not None else None
        freshness = 100.0 if recent_age is None else min(100.0, max(20.0, (recent_age / 45.0) * 100.0))

        hist_perf = cat_perf_map.get(item["category"])  # Stays None when no historical data!
        biz_rel = min(100.0, max(10.0, item["business_relevance"] + (5.0 if item["category"] in priorities else 0.0) + fb_adjust.get(item["category"], 0.0)))
        aud_interest = hist_perf if hist_perf is not None else None
        feasibility = round(max(20.0, min(100.0, 115.0 - item["effort_minutes"])), 2)

        criteria = {
            "historical_performance": hist_perf,
            "current_relevance": item["current_relevance"],
            "content_originality": originality,
            "business_relevance": biz_rel,
            "audience_interest": aud_interest,
            "production_feasibility": feasibility,
            "content_freshness": freshness,
        }
        legal = scan_legal_claims(item["title_my"], item["draft_outline_my"])
        mcda = score_mcda_single(criteria, weights, requires_legal_review=legal["requires_legal_review"], legal_verified=False)

        evaluated.append({
            "id": item["slug"],
            "item": item,
            "criteria": criteria,
            "effort_minutes": item["effort_minutes"],
            "mcda": mcda,
            "mcda_score": mcda["mcda_score"],
            "evidence_coverage_pct": mcda["evidence_coverage_pct"],
            "legal": legal,
            "similarity": sim,
        })

    # Genuine TOPSIS ranking alongside MCDA
    topsis_ranked = compute_topsis_ranking(evaluated, list(CRITERIA_ORDER), weights)
    topsis_by_id = {r["id"]: r["topsis_score_100"] for r in topsis_ranked}

    # Genuine Pareto dominance check (expected value vs originality vs low effort)
    pareto_input = [
        {
            "id": e["id"],
            "business_relevance": e["criteria"]["business_relevance"],
            "content_originality": e["criteria"]["content_originality"],
            "effort_minutes": e["effort_minutes"],
            "historical_performance": e["criteria"]["historical_performance"],
        }
        for e in evaluated
    ]
    pareto = compute_pareto_frontier(
        pareto_input,
        {
            "business_relevance": "max",
            "content_originality": "max",
            "effort_minutes": "min",
            "historical_performance": "max",
        },
    )
    pareto_ids = set(pareto["frontier_ids"])

    for e in evaluated:
        e["topsis_score"] = topsis_by_id.get(e["id"], 50.0)
        e["is_pareto_optimal"] = e["id"] in pareto_ids

    if ranking_method == "topsis":
        evaluated.sort(key=lambda x: (x["topsis_score"], x["mcda_score"]), reverse=True)
    else:
        evaluated.sort(key=lambda x: (x["mcda_score"], x["topsis_score"]), reverse=True)

    # Save top 5 recommendations for target_date
    now = utc_now_iso()
    db.execute("DELETE FROM recommendations WHERE target_date = ? AND status = 'proposed'", (t_date,))
    saved: list[dict[str, Any]] = []

    for idx, e in enumerate(evaluated[:5], start=1):
        it = e["item"]
        sim = e["similarity"]
        cov = e["evidence_coverage_pct"]
        conf = "high" if cov >= 85 else ("moderate" if cov >= 60 else "exploratory")

        reason_parts = []
        if e["criteria"]["historical_performance"] is not None:
            reason_parts.append("ယခင်တင်ခဲ့သော အလားတူပို့စ်များတွင် ပရိသတ်စိတ်ဝင်စားမှု ကောင်းမွန်ခဲ့ပါသည်။")
        else:
            reason_parts.append("စံပယ်၏ အဓိက ပညာပေးနှင့် ယုံကြည်မှုတည်ဆောက်ရေး မဟာဗျူဟာနှင့် ကိုက်ညီပါသည်။")
        if sim["matches"]:
            age = sim["matches"][0].get("age_days")
            reason_parts.append(f"ဆက်စပ်ပို့စ်တစ်ခု ရှိဖူးသော်လည်း ({age} ရက်ခန့်အကြာ) ရှုထောင့်အသစ်ဖြင့် ပြန်လည်တင်ဆက်ရန် သင့်လျော်ပါသည်။")
        else:
            reason_parts.append("မကြာသေးမီက မတင်ရသေးသော အကြောင်းအရာအသစ် ဖြစ်ပါသည်။")
        if e["legal"]["requires_legal_review"]:
            reason_parts.append("ဥပဒေ/စာရွက်စာတမ်းအချက်အလက် ပါဝင်သဖြင့် ပိုင်ရှင်မှ စိစစ်အတည်ပြုပြီးမှ တင်ရန် လိုအပ်ပါသည်။")

        rec_id = new_id("rec")
        time_window = f"{time_opt['recommended_window_label_my']} ({time_opt.get('recommended_hour_range', '18:00 - 20:00 MMT')})"
        db.execute(
            """
            INSERT INTO recommendations (
                id, target_date, rank_position, is_primary, title_my, platform, content_format,
                category, suggested_time_window, reason_my, production_requirements_my,
                confidence_level, requires_legal_review, mcda_score, topsis_score,
                is_pareto_optimal, criteria_breakdown_json, evidence_coverage_pct,
                source_refs_json, related_post_ids_json, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'proposed', ?, ?)
            """,
            (
                rec_id, t_date, idx, 1 if idx == 1 else 0, it["title_my"], it["platform"],
                it["content_format"], it["category"], time_window, " ".join(reason_parts),
                it["production_req_my"], conf, 1 if e["legal"]["requires_legal_review"] else 0,
                e["mcda_score"], e["topsis_score"], 1 if e["is_pareto_optimal"] else 0,
                json.dumps({
                    "contributions": e["mcda"]["contributions"],
                    "draft_outline_my": it["draft_outline_my"],
                    "effort_minutes": it["effort_minutes"],
                    "similarity_preview": sim["matches"][:2],
                }, ensure_ascii=False),
                cov,
                json.dumps(it.get("source_refs") or [], ensure_ascii=False),
                json.dumps([m["published_post_id"] for m in sim["matches"]], ensure_ascii=False),
                now, now,
            ),
        )
        row = db.fetch_one("SELECT * FROM recommendations WHERE id = ?", (rec_id,))
        if row:
            saved.append(_hydrate_rec(row))

    return {
        "target_date": t_date,
        "ranking_method": ranking_method,
        "recommendations": saved,
        "posting_time_analysis": time_opt,
    }


def _hydrate_rec(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for jf, tgt in (
        ("criteria_breakdown_json", "criteria_breakdown"),
        ("source_refs_json", "source_refs"),
        ("related_post_ids_json", "related_post_ids"),
    ):
        try:
            out[tgt] = json.loads(out.get(jf) or "{}")
        except Exception:
            out[tgt] = {} if tgt == "criteria_breakdown" else []
    out["is_primary"] = bool(out.get("is_primary"))
    out["requires_legal_review"] = bool(out.get("requires_legal_review"))
    out["is_pareto_optimal"] = bool(out.get("is_pareto_optimal"))
    return out


def build_proactive_suggestions(db: DatabaseManager) -> list[dict[str, Any]]:
    """Generate prioritized proactive suggestions strictly from real application state (Section 27)."""
    dismissed = {
        r["suggestion_key"]
        for r in db.fetch_all("SELECT suggestion_key FROM recommendation_feedback WHERE action = 'dismissed' AND suggestion_key != ''")
    }
    suggestions: list[dict[str, Any]] = []

    # 1. Approved drafts still missing images
    no_img_drafts = db.fetch_all(
        "SELECT id, title FROM content_drafts WHERE status IN ('approved', 'scheduled') AND (media_ids_json = '[]' OR media_ids_json IS NULL) LIMIT 3"
    )
    for d in no_img_drafts:
        key = f"missing_media_{d['id']}"
        if key not in dismissed:
            suggestions.append({
                "key": key,
                "priority": "high",
                "title_my": "အတည်ပြုပြီး ပို့စ်အတွက် ပုံ/ဗီဒီယို မထည့်ရသေးပါ",
                "message_my": f"'{d['title'][:50]}' အတွက် ဓာတ်ပုံ သို့မဟုတ် ဗီဒီယို ထည့်သွင်းပြီး စံပယ်အမှတ်တံဆိပ် တပ်ဆင်ရန် လိုအပ်ပါသည်။",
                "action_label_my": "ပုံထည့်ရန်",
                "action_route": f"#content?id={d['id']}",
            })

    # 2. Drafts requiring legal verification
    legal_pending = db.fetch_all(
        "SELECT id, title FROM content_drafts WHERE requires_legal_review = 1 AND legal_verified_at IS NULL AND status NOT IN ('archived', 'cancelled') LIMIT 3"
    )
    for d in legal_pending:
        key = f"legal_review_{d['id']}"
        if key not in dismissed:
            suggestions.append({
                "key": key,
                "priority": "high",
                "title_my": "ဥပဒေအချက်အလက် စိစစ်အတည်ပြုရန် လိုအပ်သည်",
                "message_my": f"'{d['title'][:50]}' တွင် အိမ်ခြံမြေ ဥပဒေ/စာရွက်စာတမ်း အချက်အလက် ပါဝင်နေပါသည်။",
                "action_label_my": "စိစစ်ရန်",
                "action_route": f"#content?id={d['id']}",
            })

    # 3. Uploaded media without official Sabei logo
    unbranded = db.fetch_all(
        "SELECT id, original_filename FROM media_assets WHERE media_type = 'image' AND has_official_logo = 0 AND (logo_override_reason IS NULL OR logo_override_reason = '') AND is_archived = 0 LIMIT 3"
    )
    for m in unbranded:
        key = f"unbranded_media_{m['id']}"
        if key not in dismissed:
            suggestions.append({
                "key": key,
                "priority": "medium",
                "title_my": "စံပယ်အမှတ်တံဆိပ် မထည့်ရသေးသော ပုံရှိနေပါသည်",
                "message_my": f"'{m['original_filename']}' တွင် စံပယ်တရားဝင် အမှတ်တံဆိပ် အလိုအလျောက် ထည့်သွင်းနိုင်ပါသည်။",
                "action_label_my": "တံဆိပ်ထည့်ရန်",
                "action_route": f"#media?id={m['id']}",
            })

    # 4. No historical data imported yet
    post_cnt = (db.fetch_one("SELECT COUNT(*) AS c FROM published_posts") or {}).get("c", 0)
    if post_cnt == 0 and "import_first_data" not in dismissed:
        suggestions.append({
            "key": "import_first_data",
            "priority": "medium",
            "title_my": "ယခင်တင်ခဲ့ဖူးသော ပို့စ်စာရင်းများ တင်သွင်းပါ",
            "message_my": "Meta Business Suite သို့မဟုတ် TikTok Studio မှ CSV ဖိုင်တင်သွင်းလိုက်ပါက အကောင်းဆုံးတင်ချိန်နှင့် အလားတူပို့စ် နှိုင်းယှဉ်မှုများ ပိုမိုတိကျလာပါမည်။",
            "action_label_my": "ဒေတာတင်သွင်းရန်",
            "action_route": "#analytics?tab=import",
        })

    return suggestions[:6]
