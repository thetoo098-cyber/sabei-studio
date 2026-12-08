"""Modular AI Provider Architecture, Atomic Quota Protection, Response Cache & စံပယ် AI လက်ထောက် (v1.1).

Implements Sections 11, 22, 23, 24, 26, 48, 53, and 58 strictly:
- Default additional monthly spending remains USD 0.
- Atomic concurrent quota locks (`ai_quota_counters` inside exclusive transaction):
  - Company-wide daily request cap
  - Per-employee daily request cap
  - Monthly company request cap
  - Emergency AI disable kill-switch (`emergency_disabled`)
- Duplicate request deduplication / short-TTL response cache (`ai_response_cache`)
- Never assumes an external API call costs $0 unless free-tier status is explicitly verified;
  disables potentially billable providers until verified & authorized.
- Local Functional Mode always works offline at $0.
- Strictly blocks Google Flow.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from ..config import AppConfig
from ..db import DatabaseManager, new_id, utc_now_iso
from ..localization import now_yangon
from .analytics_engine import analyze_optimal_posting_times, build_analytics_dashboard
from .content_service import adapt_caption_for_platform, create_draft, fix_garan_spelling, scan_legal_claims
from .financial_guard import (
    PERMANENT_MAX_ADDITIONAL_SPEND_USD,
    ProviderConcurrencySlot,
    evaluate_operation,
    get_next_quota_refresh_times,
    record_blocked_operation,
)
from .recommendation_service import generate_daily_recommendations
from .similarity_engine import compare_against_history


def get_ai_quota_settings(db: DatabaseManager, config: AppConfig) -> dict[str, Any]:
    """Return AI quota settings with IMMUTABLE USD 0.00 spending ceiling (Audit #4)."""
    saved = db.get_setting("ai_cost_controls") or {}
    return {
        "monthly_budget_usd": PERMANENT_MAX_ADDITIONAL_SPEND_USD,
        "allow_paid_apis": False,
        "allow_google_flow": False,
        "direct_image_api_enabled": False,
        "emergency_disabled": bool(saved.get("emergency_disabled", config.ai_emergency_disabled)),
        "company_daily_limit": int(saved.get("company_daily_limit", config.ai_company_daily_limit)),
        "employee_daily_limit": int(saved.get("employee_daily_limit", config.ai_employee_daily_limit)),
        "monthly_request_limit": int(saved.get("monthly_request_limit", config.ai_monthly_request_limit)),
    }


def consume_ai_quota(
    db: DatabaseManager,
    config: AppConfig,
    *,
    user_id: str,
    operation: str = "ai_request",
) -> tuple[bool, str, dict[str, Any]]:
    """Atomically check and increment AI quotas under PostgreSQL advisory lock / SQLite exclusive tx."""
    ctrl = get_ai_quota_settings(db, config)
    refresh = get_next_quota_refresh_times()
    if ctrl["emergency_disabled"]:
        record_blocked_operation(
            db,
            provider_key="local_functional",
            operation=operation,
            reason_code="ai_emergency_disabled",
            reason_my="AI လုပ်ဆောင်ချက်ကို စီမံခန့်ခွဲသူမှ ယာယီပိတ်ထားပါသည်။",
            reason_en="Emergency AI Disable Switch is active.",
            user_id=user_id,
        )
        return False, "AI လုပ်ဆောင်ချက်ကို စီမံခန့်ခွဲသူမှ ယာယီပိတ်ထားပါသည် (Emergency AI Disable Switch Active)။ မူကြမ်းများနှင့် ပြက္ခဒိန်ကို ပုံမှန်အတိုင်း ဆက်လက်အသုံးပြုနိုင်ပါသည်။", {
            "reason": "emergency_disabled",
            "free_alternative_my": "သင့်မူကြမ်းများ၊ ပြက္ခဒိန်၊ ဓာတ်ပုံတံဆိပ်ထည့်ခြင်းနှင့် ကိုယ်တိုင်စာရေးခြင်းကို ပုံမှန်ဆက်သုံးနိုင်ပါသည်။",
            "next_refresh_at": None,
        }

    now_mm = now_yangon()
    day_key = f"day:{now_mm.strftime('%Y-%m-%d')}"
    month_key = f"month:{now_mm.strftime('%Y-%m')}"
    emp_scope = f"user:{user_id}"
    comp_scope = "company:all"
    now_iso = utc_now_iso()

    with db.transaction(exclusive=True, lock_key="ai:quota_reserve") as tx:
        def _get_cnt(pk: str, sk: str) -> int:
            r = tx.fetch_one("SELECT request_count FROM ai_quota_counters WHERE period_key = ? AND scope_key = ?", (pk, sk))
            return int(r["request_count"]) if r else 0

        emp_day = _get_cnt(day_key, emp_scope)
        comp_day = _get_cnt(day_key, comp_scope)
        comp_month = _get_cnt(month_key, comp_scope)

        if emp_day >= ctrl["employee_daily_limit"]:
            msg_my = (
                f"ယနေ့အတွက် သင့်အကောင့်၏ AI အသုံးပြုခွင့် ({ctrl['employee_daily_limit']} ကြိမ်) ပြည့်သွားပါပြီ။ "
                f"သင့်လုပ်လက်စအလုပ်အားလုံးကို သိမ်းဆည်းထားပြီး မနက်ဖြန် ({refresh['next_daily_refresh_mmt'][:10]}) တွင် ပြန်လည်အသုံးပြုနိုင်ပါသည်။"
            )
            blocked = ("employee_daily_limit", msg_my, emp_day, ctrl["employee_daily_limit"], refresh["next_daily_refresh_mmt"])
        elif comp_day >= ctrl["company_daily_limit"]:
            msg_my = (
                f"ယနေ့အတွက် ကုမ္ပဏီ၏ AI အသုံးပြုခွင့် ({ctrl['company_daily_limit']} ကြိမ်) ပြည့်သွားပါပြီ။ "
                f"မနက်ဖြန် ({refresh['next_daily_refresh_mmt'][:10]}) တွင် အလိုအလျောက် ပြန်လည်စတင်ပါမည်။"
            )
            blocked = ("company_daily_limit", msg_my, comp_day, ctrl["company_daily_limit"], refresh["next_daily_refresh_mmt"])
        elif comp_month >= ctrl["monthly_request_limit"]:
            msg_my = (
                f"ဤလအတွက် ကုမ္ပဏီ၏ AI အသုံးပြုခွင့် ({ctrl['monthly_request_limit']} ကြိမ်) ပြည့်သွားပါပြီ။ "
                f"လာမည့်လ ({refresh['next_monthly_refresh_mmt'][:10]}) တွင် ပြန်လည်စတင်ပါမည်။"
            )
            blocked = ("monthly_request_limit", msg_my, comp_month, ctrl["monthly_request_limit"], refresh["next_monthly_refresh_mmt"])
        else:
            blocked = None

        if blocked is None:
            for pk, sk in ((day_key, emp_scope), (day_key, comp_scope), (month_key, comp_scope)):
                tx.execute(
                    """
                    INSERT INTO ai_quota_counters (period_key, scope_key, request_count, updated_at)
                    VALUES (?, ?, 1, ?)
                    ON CONFLICT(period_key, scope_key) DO UPDATE SET
                        request_count = ai_quota_counters.request_count + 1,
                        updated_at = excluded.updated_at
                    """,
                    (pk, sk, now_iso),
                )

    if blocked is not None:
        code, msg_my, used, lim, next_ref = blocked
        record_blocked_operation(
            db,
            provider_key="local_functional",
            operation=operation,
            reason_code=code,
            reason_my=msg_my,
            reason_en=f"AI quota exhausted ({code}: {used}/{lim}).",
            user_id=user_id,
            details={"used": used, "limit": lim, "next_refresh_at": next_ref},
        )
        return False, msg_my, {
            "reason": code,
            "used": used,
            "limit": lim,
            "next_refresh_at": next_ref,
            "free_alternative_my": "ပြက္ခဒိန်၊ မူကြမ်းစာတည်းဖြတ်ကွက်၊ ယခင်ပို့စ်နှိုင်းယှဉ်မှုနှင့် ဓာတ်ပုံတံဆိပ်ထည့်စနစ်များကို အခမဲ့ ဆက်လက်အသုံးပြုနိုင်ပါသည်။",
        }

    return True, "ok", {
        "employee_daily_used": emp_day + 1,
        "employee_daily_limit": ctrl["employee_daily_limit"],
        "company_daily_used": comp_day + 1,
        "company_daily_limit": ctrl["company_daily_limit"],
        "monthly_used": comp_month + 1,
        "monthly_limit": ctrl["monthly_request_limit"],
    }


def get_ai_quota_usage_snapshot(db: DatabaseManager, config: AppConfig, user_id: str | None = None) -> dict[str, Any]:
    ctrl = get_ai_quota_settings(db, config)
    now_mm = now_yangon()
    day_key = f"day:{now_mm.strftime('%Y-%m-%d')}"
    month_key = f"month:{now_mm.strftime('%Y-%m')}"

    def _cnt(pk: str, sk: str) -> int:
        r = db.fetch_one("SELECT request_count FROM ai_quota_counters WHERE period_key = ? AND scope_key = ?", (pk, sk))
        return int(r["request_count"]) if r else 0

    return {
        **ctrl,
        "company_daily_used": _cnt(day_key, "company:all"),
        "monthly_used": _cnt(month_key, "company:all"),
        "employee_daily_used": _cnt(day_key, f"user:{user_id}") if user_id else None,
    }


def _cache_get(db: DatabaseManager, cache_key: str) -> dict[str, Any] | None:
    row = db.fetch_one("SELECT response_json, expires_at FROM ai_response_cache WHERE cache_key = ?", (cache_key,))
    if not row:
        return None
    try:
        exp = datetime.fromisoformat(row["expires_at"])
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=timezone.utc)
        if exp < datetime.now(timezone.utc):
            db.execute("DELETE FROM ai_response_cache WHERE cache_key = ?", (cache_key,))
            return None
        return json.loads(row["response_json"])
    except Exception:
        return None


def _cache_set(db: DatabaseManager, cache_key: str, provider: str, response_obj: dict[str, Any], ttl_seconds: int = 300) -> None:
    now = datetime.now(timezone.utc).replace(microsecond=0)
    exp = (now + timedelta(seconds=ttl_seconds)).isoformat()
    db.execute(
        """
        INSERT INTO ai_response_cache (cache_key, provider, response_json, expires_at, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(cache_key) DO UPDATE SET
            response_json = excluded.response_json,
            expires_at = excluded.expires_at
        """,
        (cache_key, provider, json.dumps(response_obj, ensure_ascii=False), exp, now.isoformat()),
    )


def get_ai_provider_status(db: DatabaseManager, config: AppConfig, user_id: str | None = None) -> dict[str, Any]:
    quota = get_ai_quota_usage_snapshot(db, config, user_id=user_id)
    # Permanent Zero Spending Policy (Audit #4): ONLY verified free-tier Gemini is ever allowed; NEVER paid APIs!
    gemini_permitted = bool(
        config.gemini_enabled
        and config.gemini_api_key
        and config.gemini_free_tier_verified
        and not quota["emergency_disabled"]
    )
    ollama_ready = bool(config.ollama_enabled and config.ollama_model and not quota["emergency_disabled"])
    return {
        "active_default": "gemini_api" if gemini_permitted else ("ollama_local" if ollama_ready else "local_functional"),
        "quota": quota,
        "monthly_budget_usd": PERMANENT_MAX_ADDITIONAL_SPEND_USD,
        "allow_paid_apis": False,
        "emergency_disabled": quota["emergency_disabled"],
        "google_flow_blocked": True,
        "direct_image_api_enabled": False,
        "providers": [
            {
                "key": "local_functional",
                "name_my": "စနစ်တွင်း အခမဲ့ လက်ထောက် (Local Functional Mode)",
                "available": True,
                "cost_verified_zero": True,
                "note_my": "အင်တာနက် API ကုန်ကျစရိတ် လုံးဝမရှိဘဲ စံပယ်၏ ဒေတာ၊ နှိုင်းယှဉ်မှုနှင့် ပုံစံခွက်များဖြင့် အမြဲအလုပ်လုပ်ပါသည်။",
            },
            {
                "key": "external_chatgpt",
                "name_my": "ChatGPT ဝဘ်ဆိုက် ချိတ်ဆက်ကူညီမှု (Prompt Handoff)",
                "available": True,
                "cost_verified_zero": True,
                "note_my": "တိုက်ရိုက် API မဟုတ်ပါ — အသင့်သုံး ညွှန်ကြားချက် ထုတ်ပေးပြီး ChatGPT ဝဘ်ဆိုက်သို့ ကူးယူအသုံးပြုနိုင်ပါသည်။",
            },
            {
                "key": "external_gemini",
                "name_my": "Gemini ဝဘ်ဆိုက် ချိတ်ဆက်ကူညီမှု (Prompt Handoff)",
                "available": True,
                "cost_verified_zero": True,
                "note_my": "တိုက်ရိုက် API မဟုတ်ပါ — အသင့်သုံး ညွှန်ကြားချက် ထုတ်ပေးပြီး Gemini ဝဘ်ဆိုက်သို့ ကူးယူအသုံးပြုနိုင်ပါသည်။",
            },
            {
                "key": "gemini_api",
                "name_my": "Google Gemini API (ရွေးချယ်နိုင်)",
                "available": gemini_permitted,
                "cost_verified_zero": bool(config.gemini_free_tier_verified),
                "note_my": (
                    "ချိတ်ဆက်ထားပါသည် (အခမဲ့ကန့်သတ်ချက် စိစစ်ပြီး)"
                    if gemini_permitted
                    else "ပိတ်ထားပါသည် (အခမဲ့ကန့်သတ်ချက် အတည်မပြုရသေးသဖြင့် မလိုအပ်သော ကုန်ကျစရိတ်မှ ကာကွယ်ထားပါသည်)။"
                ),
            },
            {
                "key": "ollama_local",
                "name_my": "Ollama Local LLM (ရွေးချယ်နိုင်)",
                "available": ollama_ready,
                "cost_verified_zero": True,
                "note_my": f"ချိတ်ဆက်ထားသည် ({config.ollama_model})" if ollama_ready else "မချိတ်ဆက်ရသေးပါ။",
            },
        ],
    }


def _retrieve_relevant_kb(db: DatabaseManager, query: str, limit: int = 3) -> list[dict[str, Any]]:
    entries = db.fetch_all(
        "SELECT id, category, title_my, content_my, source_name, verified_at FROM knowledge_entries WHERE is_confidential = 0 ORDER BY updated_at DESC"
    )
    if not entries:
        return []
    q_lower = (query or "").lower()
    scored = []
    for e in entries:
        hay = f"{e['title_my']} {e['content_my']} {e['category']}".lower()
        score = sum(2 for tok in q_lower.split() if len(tok) >= 2 and tok in hay)
        if e["category"] in {"approved_contact", "approved_legal_terminology", "preferred_writing_style"}:
            score += 1
        scored.append((score, e))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [e for _, e in scored[:limit]]


def _call_optional_gemini_api(
    db: DatabaseManager,
    config: AppConfig,
    prompt: str,
    user_id: str | None = None,
) -> tuple[str | None, str]:
    """Call Gemini REST API ONLY if FinancialGuard confirms verified free-tier USD 0.00 allowance.

    Never falls back to paid models or paid billing under any circumstance.
    """
    ctrl = get_ai_quota_settings(db, config)
    if ctrl["emergency_disabled"]:
        return None, "emergency_disabled"
    if not (config.gemini_enabled and config.gemini_api_key):
        return None, "disabled"

    est_input_tokens = max(1, len(prompt) // 3)
    decision = evaluate_operation(
        db,
        config,
        provider_key="gemini_api_free",
        operation="generate_content",
        user_id=user_id,
        estimated_cost_usd=0.0 if config.gemini_free_tier_verified else None,
        pricing_verified_free=bool(config.gemini_free_tier_verified),
        input_tokens=est_input_tokens,
        max_output_tokens=1024,
        check_concurrency=True,
    )
    if not decision.allowed:
        return None, decision.reason_code

    with ProviderConcurrencySlot("gemini_api_free") as slot:
        if not slot.acquired:
            return None, "concurrency_limit_exceeded"
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{config.gemini_model}:generateContent"
            resp = requests.post(
                url,
                params={"key": config.gemini_api_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"maxOutputTokens": 1024},
                },
                timeout=20,
            )
            if resp.status_code == 429:
                db.execute(
                    "INSERT INTO ai_usage_logs (id, provider, model_name, operation, estimated_cost_usd, is_verified_charge, status, user_id, created_at) VALUES (?, 'gemini_api', ?, 'generate', 0.0, 0, 'quota_exhausted', ?, ?)",
                    (new_id("aiu"), config.gemini_model, user_id, utc_now_iso()),
                )
                record_blocked_operation(
                    db,
                    provider_key="gemini_api_free",
                    operation="generate_content",
                    reason_code="provider_quota_exhausted",
                    reason_my="Gemini အခမဲ့ကန့်သတ်ချက် ပြည့်သွားသဖြင့် စနစ်တွင်း အခမဲ့လက်ထောက်ဖြင့် ဆက်လက်လုပ်ဆောင်ပေးပါမည်။",
                    reason_en="Gemini API returned HTTP 429 free-tier quota exhausted; no paid fallback executed.",
                    user_id=user_id,
                )
                return None, "quota_exhausted"
            if resp.status_code >= 400:
                return None, f"http_{resp.status_code}"
            data = resp.json()
            text = (
                (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts") or [{}])[0].get("text")
                or ""
            ).strip()
            usage = data.get("usageMetadata") or {}
            # Never assume HTTP 200 proves verified zero invoice; mark is_verified_charge=0 (estimated only)
            db.execute(
                "INSERT INTO ai_usage_logs (id, provider, model_name, operation, input_tokens, output_tokens, estimated_cost_usd, is_verified_charge, status, user_id, created_at) VALUES (?, 'gemini_api', ?, 'generate', ?, ?, 0.0, 0, 'ok', ?, ?)",
                (
                    new_id("aiu"), config.gemini_model,
                    usage.get("promptTokenCount"), usage.get("candidatesTokenCount"),
                    user_id, utc_now_iso(),
                ),
            )
            return (text or None), ("ok" if text else "empty")
        except Exception:
            return None, "unavailable"


def generate_burmese_prompt(
    db: DatabaseManager,
    *,
    target_tool: str,
    topic: str,
    platform: str = "facebook",
    tone: str = "educational",
    goal: str = "ပညာပေးခြင်းနှင့် ယုံကြည်မှုတည်ဆောက်ခြင်း",
    photo_task: str = "",
) -> dict[str, Any]:
    if "flow" in (target_tool or "").lower():
        return {
            "blocked": True,
            "explanation_my": "Google Flow ကို ဤစနစ်တွင် လုံခြုံရေးနှင့် ကုန်ကျစရိတ်ကာကွယ်ရေးအရ ပိတ်ထားပါသည်။ ChatGPT, Gemini, Canva သို့မဟုတ် NoLang ကို အသုံးပြုပါ။",
        }

    profile = db.fetch_one("SELECT * FROM business_profiles LIMIT 1") or {}
    contact = json.loads(profile.get("contact_json") or "{}")
    kb_snippets = _retrieve_relevant_kb(db, topic, limit=2)
    kb_text = "\n".join(f"- {k['title_my']}: {k['content_my'][:220]}" for k in kb_snippets)

    tool_urls = {
        "chatgpt_writing": ("https://chatgpt.com/", "ChatGPT ဝဘ်ဆိုက်ကို ဖွင့်ပြီး အောက်ပါညွှန်ကြားချက်ကို ကူးယူ Paste ချပါ။"),
        "gemini_writing": ("https://gemini.google.com/", "Gemini ဝဘ်ဆိုက်ကို ဖွင့်ပြီး အောက်ပါညွှန်ကြားချက်ကို ကူးယူ Paste ချပါ။"),
        "chatgpt_image": ("https://chatgpt.com/", "ChatGPT တွင် ပုံကို + ခလုတ်မှ အရင်တင်ပြီး အောက်ပါညွှန်ကြားချက်ကို ထည့်ပေးပါ။ ပြန်ရလာသော ပုံကို Sabei Studio တွင် စံပယ်တံဆိပ် ပြန်ထည့်ပါ။"),
        "gemini_image": ("https://gemini.google.com/", "Gemini တွင် ပုံကို အရင်တင်ပြီး အောက်ပါညွှန်ကြားချက်ကို ထည့်ပေးပါ။ ပြန်ရလာသော ပုံကို Sabei Studio တွင် စံပယ်တံဆိပ် ပြန်ထည့်ပါ။"),
        "google_ai_studio_voice": ("https://aistudio.google.com/", "Google AI Studio တွင် အောက်ပါ ဗီဒီယိုပြောစာကို ကူးယူ၍ အသံဖတ်စမ်းသပ်နိုင်ပါသည်။"),
        "nolang_video": ("https://no-lang.com/", "NoLang တွင် 9:16 ဒေါင်လိုက်ဗီဒီယို ရွေးပြီး အောက်ပါအချက်အလက်ကို ထည့်သွင်းပါ။"),
        "canva_design": ("https://www.canva.com/", "Canva တွင် အောက်ပါအရောင်နှင့် စာသားဖွဲ့စည်းပုံအတိုင်း ပိုစတာဖန်တီးနိုင်ပါသည်။"),
    }
    ext_url, guide_my = tool_urls.get(target_tool, ("https://chatgpt.com/", "ညွှန်ကြားချက်ကို ကူးယူပြီး သက်ဆိုင်ရာ AI ဝဘ်ဆိုက်တွင် Paste ချပါ။"))

    if target_tool in {"chatgpt_image", "gemini_image"}:
        task_desc = photo_task or "Property photo enhancement (natural lighting & clarity)"
        prompt_text = (
            f"You are assisting Sabei Real Estate & Legal (စံပယ် အိမ်ခြံမြေအကျိုးဆောင်နှင့် ဥပဒေကုမ္ပဏီ, Yangon, Myanmar).\n"
            f"Task: {task_desc}\nSubject: {topic}\n\n"
            f"MANDATORY PROPERTY IMAGE INTEGRITY RULES:\n"
            f"1. Apply ONLY natural photographic improvements (balanced lighting, white balance, clarity).\n"
            f"2. DO NOT remove structural damage, wall cracks, water stains, or material defects.\n"
            f"3. DO NOT alter room dimensions, property boundaries, legal documents, or surroundings.\n"
            f"4. DO NOT add nonexistent furniture or facilities.\n"
            f"5. Leave clean space in the top-right corner for the official Sabei logo (do NOT invent a logo)."
        )
    elif target_tool == "canva_design":
        prompt_text = (
            f"Canva ပိုစတာ ဒီဇိုင်းလမ်းညွှန် — စံပယ်အိမ်ခြံမြေ\nခေါင်းစဉ်: {topic}\n"
            f"အရွယ်အစား: {'1080 x 1350 px (Facebook Portrait)' if platform == 'facebook' else '1080 x 1920 px (TikTok 9:16)'}\n"
            f"အရောင်: #14532D (ခေါင်းစဉ်)၊ #F7F5F0 (နောက်ခံ)၊ #D4B483 (ဘောင်)\nဖောင့်: Noto Sans Myanmar\n"
            f"ဆက်သွယ်ရန်: Hotline {contact.get('hotline', '09 5032315')} | ဥပဒေဌာန {contact.get('legal_dept', '09 88 5032315')}"
        )
    else:
        prompt_text = (
            f"You are writing natural, fluent, trustworthy Burmese Unicode social media content for:\n"
            f"Company: {profile.get('company_name_my', 'စံပယ် အိမ်ခြံမြေအကျိုးဆောင်နှင့် ဥပဒေကုမ္ပဏီ')} (Sabei Real Estate & Legal, North Dagon, Yangon, est. 2017)\n"
            f"Target Platform: {platform.upper()}\nTopic: {topic}\nWriting Tone: {tone}\nGoal: {goal}\n\n"
            f"Approved Company Facts:\n{kb_text}\n"
            f"Approved Contact: Hotline {contact.get('hotline', '09 5032315')}, Legal Dept {contact.get('legal_dept', '09 88 5032315')}, Messenger m.me/sabei.realestate1\n\n"
            f"MANDATORY RULES:\n"
            f"1. Write ONLY in natural Burmese Unicode (NEVER Zawgyi).\n"
            f"2. Spell Grant Land strictly as 'ဂရန်' (never ဂရမ် or ဂရံ).\n"
            f"3. Do NOT invent tax percentages, property prices, customer testimonials, or unverified legal deadlines.\n"
            f"4. Include a legal verification reminder where regulations may change."
        )

    return {
        "blocked": False,
        "target_tool": target_tool,
        "is_direct_api": False,
        "external_url": ext_url,
        "instructions_my": guide_my,
        "prompt": prompt_text,
        "handoff_note_my": "ဤလုပ်ဆောင်ချက်သည် ပြင်ပဝဘ်ဆိုက်ကို ဖွင့်၍ ကူးယူသုံးရန်သာ ဖြစ်ပါသည် (တိုက်ရိုက် API ချိတ်ဆက်မှု မဟုတ်ပါ)။",
    }


def generate_content_draft_with_ai(
    db: DatabaseManager,
    config: AppConfig,
    *,
    topic: str,
    platform: str = "facebook",
    content_format: str = "educational_article",
    tone: str = "educational",
    length: str = "medium",
    operation: str = "write",
    existing_text: str = "",
    user_id: str = "anonymous",
) -> dict[str, Any]:
    topic_clean = fix_garan_spelling((topic or "").strip())

    # Duplicate request deduplication cache (prevents double-click quota burn!)
    cache_key = hashlib.sha256(
        f"write|{topic_clean}|{platform}|{content_format}|{tone}|{length}|{operation}|{existing_text[:300]}".encode("utf-8")
    ).hexdigest()
    cached = _cache_get(db, cache_key)
    if cached:
        return {**cached, "from_cache": True}

    ok_q, q_msg, q_meta = consume_ai_quota(db, config, user_id=user_id, operation="write")
    if not ok_q:
        return {
            "quota_blocked": True,
            "error_my": q_msg,
            "quota_info": q_meta,
            "provider_used": "quota_blocked",
            "title": topic_clean,
            "platform": platform,
            "caption_my": "",
            "video_script_my": "",
            "cta_my": "",
            "hashtags": [],
            "limitation_note_my": q_msg,
        }

    kb_hits = _retrieve_relevant_kb(db, topic_clean, limit=3)
    sim = compare_against_history(db, topic_clean, existing_text or topic_clean, top_k=3)
    profile = db.fetch_one("SELECT * FROM business_profiles LIMIT 1") or {}
    contact = json.loads(profile.get("contact_json") or "{}")
    cta = f"အသေးစိတ် တိုင်ပင်ဆွေးနွေးလိုပါက စံပယ်အိမ်ခြံမြေ Hotline {contact.get('hotline', '09 5032315')} သို့မဟုတ် ဥပဒေအကြံပေးဌာန {contact.get('legal_dept', '09 88 5032315')} သို့ ဆက်သွယ်နိုင်ပါသည်။"

    gemini_text, gemini_status = _call_optional_gemini_api(
        db, config,
        generate_burmese_prompt(db, target_tool="gemini_writing", topic=f"[{operation}/{length}] {topic_clean}\n{existing_text}", platform=platform, tone=tone)["prompt"],
        user_id=user_id,
    )

    if gemini_text:
        caption = fix_garan_spelling(gemini_text)
        provider_used = "gemini_api"
        limitation_note = "AI မှ ဖန်တီးထားသော မူကြမ်းသာဖြစ်ပါသည် — ဥပဒေအချက်အလက်များကို တာဝန်ရှိသူမှ မဖြစ်မနေ စိစစ်အတည်ပြုပါ။"
    else:
        provider_used = "local_functional"
        limitation_note = (
            "AI API ကန့်သတ်ချက်ကြောင့် စနစ်တွင်း အခမဲ့ပုံစံ (Local Functional Mode) ဖြင့် ပြင်ဆင်ပေးထားပါသည်။"
            if gemini_status in {"quota_exhausted", "unverified_pricing_blocked"}
            else "စနစ်တွင်း အခမဲ့ပုံစံ (Local Functional Mode) ဖြင့် စံပယ်၏ အတည်ပြုပြီး အချက်အလက်များကို အခြေခံ၍ မူကြမ်းပြင်ဆင်ပေးထားပါသည်။ AI ထွက်စာသည် ဥပဒေအတည်ပြုချက် မဟုတ်ပါ။"
        )
        caption = _compose_local_burmese_draft(
            topic=topic_clean, platform=platform, tone=tone, length=length,
            operation=operation, existing_text=fix_garan_spelling(existing_text), cta=cta,
        )

    adapted = adapt_caption_for_platform(topic_clean, caption, platform, cta_my=cta)
    legal = scan_legal_claims(topic_clean, adapted["caption_my"], adapted["video_script_my"])
    result = {
        "quota_blocked": False,
        "from_cache": False,
        "quota_info": q_meta,
        "title": topic_clean,
        "platform": platform,
        "content_format": content_format,
        "caption_my": adapted["caption_my"],
        "video_script_my": adapted["video_script_my"],
        "cta_my": cta,
        "hashtags": ["#စံပယ်အိမ်ခြံမြေ", "#SabeiRealEstate", "#မြန်မာအိမ်ခြံမြေ"] + (["#sabei2017"] if platform == "tiktok" else []),
        "provider_used": provider_used,
        "provider_status": gemini_status,
        "limitation_note_my": limitation_note,
        "knowledge_used": [{"id": k["id"], "title_my": k["title_my"]} for k in kb_hits],
        "similar_history": sim["matches"],
        "legal_scan": legal,
    }
    _cache_set(db, cache_key, provider_used, result, ttl_seconds=300)
    return result


def _compose_local_burmese_draft(
    *, topic: str, platform: str, tone: str, length: str, operation: str, existing_text: str, cta: str
) -> str:
    if operation == "shorten" and existing_text:
        parts = [p.strip() for p in existing_text.split("\n") if p.strip()]
        return "\n\n".join(parts[:2]) + f"\n\n{cta}"
    if operation == "proofread" and existing_text:
        return fix_garan_spelling(" ".join(existing_text.split()))
    if operation == "expand" and existing_text:
        return (
            f"{existing_text}\n\n"
            f"ထပ်ဆောင်းသတိပြုရန် — အိမ်ခြံမြေ အရောင်းအဝယ်နှင့် စာရွက်စာတမ်းဆိုင်ရာ လုပ်ထုံးလုပ်နည်းများသည် အချိန်နှင့်အမျှ ပြောင်းလဲနိုင်သဖြင့် "
            f"စရန်မချမီ မူရင်းစာရွက်စာတမ်းများကို သေချာစစ်ဆေးပြီး ဥပဒေအကြံပေးနှင့် တိုင်ပင်ဆောင်ရွက်ရန် အကြံပြုပါသည်။\n\n{cta}"
        )

    openings = {
        "friendly": f"မင်္ဂလာပါရှင်။ ဒီနေ့တော့ '{topic}' နဲ့ပတ်သက်ပြီး အိမ်ခြံမြေ ဝယ်ယူ/ရောင်းချမယ့် မိသားစုတွေ သိထားသင့်တဲ့ အချက်လေးတွေကို မျှဝေပေးချင်ပါတယ်။",
        "formal": f"စံပယ်အိမ်ခြံမြေနှင့် ဥပဒေကုမ္ပဏီမှ '{topic}' နှင့်စပ်လျဉ်း၍ အရေးကြီးသော အခြေခံအချက်အလက်များကို စနစ်တကျ ဖော်ပြအပ်ပါသည်။",
        "concise": f"'{topic}' အတွက် အဓိကသိထားသင့်သော အချက် (၃) ချက် —",
        "relatable": f"အိမ်ခြံမြေ ကိစ္စပြောတိုင်း မိသားစုတိုင်း စိတ်ပူရတတ်တဲ့ '{topic}' အကြောင်း လွယ်လွယ်ကူကူ ရှင်းပြပေးလိုက်ပါတယ်ရှင်။",
    }
    opening = openings.get(tone, f"'{topic}' နှင့်ပတ်သက်၍ အိမ်ခြံမြေ ဝယ်ယူသူ၊ ရောင်းချသူနှင့် ပိုင်ရှင်များ ကြိုတင်သိရှိထားသင့်သော အချက်များကို မျှဝေပေးလိုက်ပါသည်။")
    bullets = (
        "၁။ မူရင်းပိုင်ဆိုင်မှု စာရွက်စာတမ်းနှင့် ဆက်စပ်စာချုပ် အဆင့်ဆင့်ကို စရန်မချမီ သေချာစစ်ဆေးပါ။\n"
        "၂။ ပိုင်ရှင်အမည်ပေါက်၊ မြေအမျိုးအစား (ဘိုးဘွားပိုင် / ဂရန် / ပါမစ်) နှင့် လုပ်ထုံးလုပ်နည်းများကို ရှင်းလင်းစွာ သိရှိထားပါ။\n"
        "၃။ တည်ဆဲစည်းမျဉ်းနှင့် အခွန်ဆိုင်ရာ အချက်အလက်များ ပြောင်းလဲနိုင်သဖြင့် အပြီးသတ်မဆုံးဖြတ်မီ တာဝန်ခံ ဥပဒေအကြံပေးနှင့် တိုင်ပင်ပါ။"
    )
    if length == "short" or platform == "tiktok":
        return f"{opening}\n\n{bullets.splitlines()[0]}\n{bullets.splitlines()[1]}\n\n{cta}"
    return f"{opening}\n\n{bullets}\n\nစံပယ်အိမ်ခြံမြေသည် ၂၀၁၇ ခုနှစ်မှစတင်၍ ရန်ကုန်နှင့် မြောက်ဒဂုံအိမ်ခြံမြေ အကျိုးဆောင်နှင့် ဥပဒေအကြံပေး ဝန်ဆောင်မှုများကို တစ်နေရာတည်းတွင် ပွင့်လင်းမြင်သာစွာ ဆောင်ရွက်ပေးနေပါသည်။\n\n{cta}"


def handle_assistant_message(
    db: DatabaseManager,
    config: AppConfig,
    user: dict[str, Any],
    message: str,
    *,
    confirm_action: dict[str, Any] | None = None,
) -> dict[str, Any]:
    msg = (message or "").strip()
    lower = msg.lower()
    # Section 13: Always greet by the authenticated user's own preferred name (NEVER hardcode Thet or Mother!)
    addr = (user.get("preferred_address") or user.get("display_name") or "မိတ်ဆွေ").strip()

    if any(k in lower for k in ("api key", "secret", "password", "token", "shell", "powershell", "rm -rf", "cmd.exe")):
        return {
            "reply_my": f"{addr} — လုံခြုံရေးစည်းမျဉ်းအရ စကားဝှက်၊ API Key နှင့် စနစ်အတွင်းပိုင်း Command များကို ဤလက်ထောက်မှတစ်ဆင့် ထုတ်ဖော်ခြင်း သို့မဟုတ် လုပ်ဆောင်ခြင်း မပြုနိုင်ပါ။",
            "tool_used": "security_guardrail",
            "data": None,
            "requires_confirmation": False,
        }

    # Execute confirmed consequential action
    if confirm_action and confirm_action.get("type") == "create_draft":
        draft = create_draft(db, confirm_action.get("payload") or {}, user_id=user["id"])
        return {
            "reply_my": f"မူကြမ်းအသစ် '{draft.get('title')}' ကို ဖန်တီးသိမ်းဆည်းပြီးပါပြီ။ အကြောင်းအရာများ စာမျက်နှာတွင် ဝင်ရောက်ပြင်ဆင်နိုင်ပါသည်။",
            "tool_used": "create_draft_confirmed",
            "data": {"draft_id": draft.get("id"), "title": draft.get("title")},
            "action_route": f"#content?id={draft.get('id')}",
            "requires_confirmation": False,
        }

    # Enforce atomic AI quota on assistant chat requests
    ok_q, q_msg, q_meta = consume_ai_quota(db, config, user_id=user["id"], operation="assistant")
    if not ok_q:
        return {
            "reply_my": q_msg,
            "tool_used": "quota_enforced",
            "quota_blocked": True,
            "data": q_meta,
            "requires_confirmation": False,
        }

    if any(k in msg for k in ("ဒီနေ့", "ဘာတင်", "အကြံပြု")) or "today" in lower or "recommend" in lower:
        recs = generate_daily_recommendations(db)
        top = recs["recommendations"][0] if recs["recommendations"] else None
        if top:
            outline = (top.get("criteria_breakdown") or {}).get("draft_outline_my") or top["reason_my"]
            return {
                "reply_my": (
                    f"မင်္ဂလာပါ {addr}။ ဒီနေ့အတွက် အဓိကအကြံပြုချက်မှာ —\n"
                    f"• ခေါင်းစဉ်: {top['title_my']}\n"
                    f"• ပလက်ဖောင်း: {top['platform'].upper()} | အချိန်: {top['suggested_time_window']}\n"
                    f"• အကြောင်းရင်း: {top['reason_my']}\n\n"
                    f"ဤအကြောင်းအရာဖြင့် မူကြမ်းတစ်ခု ချက်ချင်းဖန်တီးပေးရမလား။"
                ),
                "tool_used": "get_daily_recommendations",
                "data": {"primary": top, "options_count": len(recs["recommendations"])},
                "requires_confirmation": True,
                "pending_action": {
                    "type": "create_draft",
                    "label_my": "ဤအကြံပြုချက်ဖြင့် မူကြမ်းဖန်တီးမည်",
                    "payload": {
                        "title": top["title_my"],
                        "platform": top["platform"],
                        "content_format": top["content_format"],
                        "category": top["category"],
                        "caption_my": outline,
                        "recommendation_id": top["id"],
                        "planned_date": recs["target_date"],
                    },
                },
            }

    if any(k in msg for k in ("ဘယ်အချိန်", "တင်ချိန်", "အချိန်")) or "time" in lower or "when" in lower:
        t_opt = analyze_optimal_posting_times(db)
        return {
            "reply_my": f"{addr} — {t_opt['explanation_my']}",
            "tool_used": "analyze_optimal_posting_times",
            "data": t_opt,
            "action_route": "#analytics" if "analytics.view" in (user.get("permissions") or []) else "#calendar",
            "requires_confirmation": False,
        }

    if any(k in msg for k in ("တင်ဖူးလား", "တူလား", "ယခင်ပို့စ်")) or "similar" in lower or "duplicate" in lower:
        sim = compare_against_history(db, msg, msg, top_k=3)
        if sim["matches"]:
            m0 = sim["matches"][0]
            return {
                "reply_my": f"ယခင်တင်ခဲ့ဖူးသော ဆက်စပ်ပို့စ် {len(sim['matches'])} ခု တွေ့ရပါသည်။ အနီးစပ်ဆုံးမှာ '{m0['title']}' ({int(m0['overall_score']*100)}% တူညီမှု) ဖြစ်ပါသည်။",
                "tool_used": "search_historical_similarity",
                "data": sim,
                "action_route": "#content",
                "requires_confirmation": False,
            }
        return {"reply_my": sim["assessment_my"], "tool_used": "search_historical_similarity", "data": sim, "requires_confirmation": False}

    if any(k in msg for k in ("လူကြိုက်", "ရလဒ်", "စာရင်းအင်း", "ကြည့်ရှုမှု")) or "analytic" in lower or "popular" in lower:
        if "analytics.view" not in (user.get("permissions") or []):
            return {"reply_my": f"{addr} — စာရင်းအင်းအသေးစိတ် ကြည့်ရှုခွင့်သည် လုပ်ငန်းပိုင်ရှင်နှင့် စီမံခန့်ခွဲသူများအတွက် သတ်မှတ်ထားပါသည်။", "tool_used": "permission_guard", "data": None, "requires_confirmation": False}
        dash = build_analytics_dashboard(db)
        if not dash["has_data"]:
            return {"reply_my": "လက်ရှိတွင် ချိတ်ဆက် သို့မဟုတ် တင်သွင်းထားသော လူမှုကွန်ရက် ရလဒ်ဒေတာ မရှိသေးပါ။", "tool_used": "summarize_analytics", "data": {"has_data": False}, "action_route": "#analytics", "requires_confirmation": False}
        top_p = dash["top_posts"][0]
        return {
            "reply_my": f"လက်ရှိမှတ်တမ်း {dash['observation_count']} ခုအရ စုစုပေါင်း ကြည့်ရှုမှု {dash['combined']['views_total'] or 'မသိရှိ'} ရှိပါသည်။ ထိပ်တန်းပို့စ်တစ်ခုမှာ '{top_p['title']}' ({top_p['platform'].upper()}) ဖြစ်ပါသည်။",
            "tool_used": "summarize_analytics",
            "data": {"observation_count": dash["observation_count"], "top_post": top_p},
            "action_route": "#analytics",
            "requires_confirmation": False,
        }

    if any(k in msg for k in ("အမှတ်တံဆိပ်", "တံဆိပ်", "ပုံ", "ကြည်လင်", "ဗီဒီယို")) or "logo" in lower or "image" in lower:
        return {"reply_my": f"{addr} — 'ဓာတ်ပုံနှင့် ဗီဒီယို ပြင်ဆင်ရန်' ကဏ္ဍတွင် ပုံတင်ပြီး စံပယ်တရားဝင် အမှတ်တံဆိပ် အလိုအလျောက် ထည့်သွင်းနိုင်ပါသည်။", "tool_used": "open_media_studio", "data": None, "action_route": "#media", "requires_confirmation": False}

    if any(k in msg for k in ("ဘယ်လို", "လမ်းညွှန်", "သင်ခန်းစာ")) or any(k in lower for k in ("tutorial", "how to", "tiktok", "facebook", "gemini", "chatgpt", "canva", "nolang")):
        tutorials = db.fetch_all("SELECT * FROM tutorials WHERE is_published = 1 ORDER BY sort_order")
        matched_tut = next((t for t in tutorials if t["tool_name"].lower() in lower or t["slug"].replace("-", " ") in lower), None)
        if not matched_tut and "facebook" in lower:
            matched_tut = next((t for t in tutorials if t["slug"] == "meta-business-suite"), None)
        if not matched_tut and "tiktok" in lower:
            matched_tut = next((t for t in tutorials if t["slug"] == "tiktok-studio"), None)
        if matched_tut:
            steps = db.fetch_all("SELECT step_number, title_my, instruction_my FROM tutorial_steps WHERE tutorial_id = ? ORDER BY step_number", (matched_tut["id"],))
            step_lines = "\n".join(f"{s['step_number']}။ {s['title_my']} — {s['instruction_my']}" for s in steps[:4])
            return {
                "reply_my": f"**{matched_tut['title_my']}**\n\n{step_lines}\n\nတရားဝင်လင့်ခ်: {matched_tut['official_url']} (နောက်ဆုံးစိစစ်ရက်: {matched_tut['last_verified_date']})",
                "tool_used": "retrieve_tutorial",
                "data": {"tutorial_slug": matched_tut["slug"], "steps": steps},
                "action_route": f"#tutorials?slug={matched_tut['slug']}",
                "requires_confirmation": False,
            }

    if any(k in msg for k in ("ရေးပေး", "ပြင်ပေး", "ပြောမယ့်စာ", "စာသား")) or "write" in lower or "caption" in lower:
        plat = "tiktok" if ("ဗီဒီယို" in msg or "tiktok" in lower) else "facebook"
        gen = generate_content_draft_with_ai(db, config, topic=msg, platform=plat, user_id=user["id"])
        if gen.get("quota_blocked"):
            return {"reply_my": gen["error_my"], "tool_used": "quota_enforced", "quota_blocked": True, "requires_confirmation": False}
        return {
            "reply_my": f"{addr} အတွက် မူကြမ်းပြင်ဆင်ပေးထားပါတယ် —\n\n{gen['caption_my']}\n\n({gen['limitation_note_my']})",
            "tool_used": "generate_draft_preview",
            "data": gen,
            "requires_confirmation": True,
            "pending_action": {
                "type": "create_draft",
                "label_my": "ဤစာသားကို မူကြမ်းအဖြစ် သိမ်းဆည်းမည်",
                "payload": {
                    "title": msg[:70], "platform": plat, "caption_my": gen["caption_my"],
                    "video_script_my": gen["video_script_my"], "cta_my": gen["cta_my"],
                    "hashtags": gen["hashtags"], "ai_original_output": gen["caption_my"],
                    "ai_provider_used": gen["provider_used"],
                },
            },
        }

    return {
        "reply_my": (
            f"မင်္ဂလာပါ {addr}။ ကျွန်မက စံပယ် AI လက်ထောက်ပါ။ အောက်ပါအတိုင်း မေးမြန်းနိုင်ပါတယ် —\n"
            f"• “ဒီနေ့ ဘာတင်ရမလဲ။”\n• “ဘယ်အချိန်တင်ရင် ကောင်းမလဲ။”\n• “ဂရန်မြေ အကြောင်း တင်ဖူးလား။”\n"
            f"• “TikTok မှာ ဗီဒီယို ဘယ်လိုတင်ရမလဲ။”\n• “စံပယ်အမှတ်တံဆိပ် ထည့်ပေးပါ။”"
        ),
        "tool_used": "assistant_help",
        "data": None,
        "requires_confirmation": False,
    }
