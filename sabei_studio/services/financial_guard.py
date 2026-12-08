"""Centralized Deny-by-Default Financial Protection Module (Sections 2, 3, 4, 23, 24 & Audit #4).

SUPREME POLICY:
- Maximum authorized additional expenditure is PERMANENTLY USD 0.00.
- No feature, admin action, env override, or fallback pathway may authorize spending.
- Deny-by-default: any provider or operation whose zero-cost free-tier allowance
  or remaining capacity cannot be reliably established is BLOCKED and logged.
- Never displays unverified $0.00 as confirmed actual provider expenditure.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import AppConfig
from ..db import DatabaseManager, new_id, utc_now_iso
from ..localization import now_yangon
from .resource_guard import get_process_memory_metrics

# IMMUTABLE POLICY CONSTANT — NEVER configurable to > 0.00
PERMANENT_MAX_ADDITIONAL_SPEND_USD: float = 0.0

# Explicitly prohibited providers (paid-only or policy-banned)
PROHIBITED_PROVIDERS: frozenset[str] = frozenset({
    "google_flow",
    "flow",
    "openai_api",
    "openai_paid",
    "anthropic_api",
    "anthropic_paid",
    "midjourney",
    "runway",
    "elevenlabs_paid",
    "twilio_sms",
    "sendgrid_paid",
    "aws_paid",
    "gcp_paid_billing",
    "capcut_pro",
    "canva_pro_api",
    "paid_retouch_api",
    "paid_video_gen",
    "paid_fallback",
})

# Explicitly prohibited transaction operations
PROHIBITED_OPERATIONS: frozenset[str] = frozenset({
    "purchase_credits",
    "auto_replenish_credits",
    "upgrade_subscription",
    "enable_billing",
    "activate_cloud_billing",
    "add_payment_method",
    "register_paid_domain",
    "send_paid_sms",
    "send_paid_email",
    "create_paid_ad",
    "boost_post",
    "paid_media_generation",
    "paid_fallback",
    "provision_paid_worker",
    "purchase_storage",
})

# Environment variables that indicate unsupported paid/billing activation attempts
UNSUPPORTED_BILLING_ENV_VARS: tuple[str, ...] = (
    "SABEI_ALLOW_PAID_APIS",
    "SABEI_ENABLE_BILLING",
    "SABEI_PAID_HOSTING",
    "SABEI_PAID_PLAN",
    "SABEI_AUTO_UPGRADE",
    "SABEI_GOOGLE_CLOUD_BILLING_ACCOUNT",
)

# Explicit provider allowlist (deny-by-default for anything outside this map)
ALLOWLISTED_PROVIDERS: dict[str, dict[str, Any]] = {
    "local_functional": {
        "display_name": "Local Functional Intelligence Engine",
        "is_external": False,
        "requires_verified_free_flag": False,
        "max_input_tokens": 12000,
        "max_output_tokens": 4000,
        "max_concurrent": 8,
    },
    "external_prompt_handoff": {
        "display_name": "Manual Prompt Handoff (ChatGPT / Gemini / Canva / NoLang / AI Studio)",
        "is_external": False,
        "requires_verified_free_flag": False,
        "max_input_tokens": 12000,
        "max_output_tokens": 4000,
        "max_concurrent": 8,
    },
    "ollama_local": {
        "display_name": "Local Self-Hosted Ollama LLM",
        "is_external": False,
        "requires_verified_free_flag": False,
        "max_input_tokens": 6000,
        "max_output_tokens": 2000,
        "max_concurrent": 2,
    },
    "gemini_api_free": {
        "display_name": "Google Gemini API (Verified Free Tier Only)",
        "is_external": True,
        "requires_verified_free_flag": True,
        "max_input_tokens": 4000,
        "max_output_tokens": 1500,
        "max_concurrent": 2,
    },
    "ephemeral_local_media": {
        "display_name": "Temporary Local Media Processing (Auto-Cleaned)",
        "is_external": False,
        "requires_verified_free_flag": False,
        "max_concurrent": 2,
    },
    "supabase_free_storage": {
        "display_name": "Supabase Free Private Storage (Optional, 1 GB Cap)",
        "is_external": True,
        "requires_verified_free_flag": False,
        "max_concurrent": 2,
    },
    "google_drive_existing": {
        "display_name": "Google Drive Existing Family Allowance (Optional, Disabled by Default)",
        "is_external": True,
        "requires_verified_free_flag": False,
        "max_concurrent": 1,
    },
    "facebook_graph_free": {
        "display_name": "Meta Facebook Graph API (Official Free Read-Only)",
        "is_external": True,
        "requires_verified_free_flag": False,
        "max_concurrent": 2,
    },
    "tiktok_display_free": {
        "display_name": "TikTok Display API v2 (Official Free Read-Only)",
        "is_external": True,
        "requires_verified_free_flag": False,
        "max_concurrent": 2,
    },
    "google_oauth_free": {
        "display_name": "Google OAuth 2.0 Sign-In (Free Identity Only)",
        "is_external": True,
        "requires_verified_free_flag": False,
        "max_concurrent": 4,
    },
}

_CONCURRENCY_LOCK = threading.Lock()
_IN_FLIGHT_COUNTS: dict[str, int] = {}


@dataclass(frozen=True)
class FinancialDecision:
    allowed: bool
    reason_code: str
    reason_my: str
    reason_en: str
    provider_key: str
    operation: str
    free_alternative_my: str = ""
    next_refresh_at: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


def detect_unsupported_billing_env() -> list[str]:
    """Detect any environment configuration attempting to authorize paid spending or billing."""
    issues: list[str] = []
    for var in UNSUPPORTED_BILLING_ENV_VARS:
        val = os.getenv(var, "").strip().lower()
        if val and val not in {"0", "false", "no", "off", "disabled"}:
            issues.append(
                f"Prohibited billing configuration detected: {var}={val}. "
                "Permanent Zero Spending Policy (USD 0.00 max) rejects all paid/billable activation."
            )
    raw_budget = os.getenv("SABEI_AI_MONTHLY_BUDGET_USD", "").strip()
    if raw_budget:
        try:
            if float(raw_budget) > 0.0:
                issues.append(
                    f"SABEI_AI_MONTHLY_BUDGET_USD={raw_budget} violates Permanent Zero Spending Policy (USD 0.00 max)."
                )
        except ValueError:
            issues.append(f"Invalid SABEI_AI_MONTHLY_BUDGET_USD value: {raw_budget}")
    raw_max_spend = os.getenv("SABEI_MAX_MONTHLY_SPEND_USD", "").strip()
    if raw_max_spend:
        try:
            if float(raw_max_spend) > 0.0:
                issues.append(
                    f"SABEI_MAX_MONTHLY_SPEND_USD={raw_max_spend} violates Permanent Zero Spending Policy (USD 0.00 max)."
                )
        except ValueError:
            issues.append(f"Invalid SABEI_MAX_MONTHLY_SPEND_USD value: {raw_max_spend}")
    return issues


def get_next_quota_refresh_times() -> dict[str, str]:
    """Compute exact next daily and monthly quota refresh timestamps (Yangon MMT)."""
    now_mm = now_yangon()
    next_day = (now_mm + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    if now_mm.month == 12:
        next_month = now_mm.replace(year=now_mm.year + 1, month=1, day=1, hour=0, minute=0, second=0, microsecond=0)
    else:
        next_month = now_mm.replace(month=now_mm.month + 1, day=1, hour=0, minute=0, second=0, microsecond=0)
    return {
        "next_daily_refresh_mmt": next_day.isoformat(),
        "next_monthly_refresh_mmt": next_month.isoformat(),
    }


def get_financial_controls(db: DatabaseManager, config: AppConfig) -> dict[str, Any]:
    """Read runtime emergency switches (spending limit is ALWAYS hardcoded 0.00)."""
    saved = db.get_setting("financial_protection_controls") or {}
    ai_saved = db.get_setting("ai_cost_controls") or {}
    return {
        "permanent_max_additional_spend_usd": PERMANENT_MAX_ADDITIONAL_SPEND_USD,
        "allow_paid_apis": False,  # Immutable
        "allow_google_flow": False,  # Immutable
        "emergency_integrations_disabled": bool(
            saved.get("emergency_integrations_disabled", config.emergency_integrations_disabled)
        ),
        "ai_emergency_disabled": bool(
            ai_saved.get("emergency_disabled", config.ai_emergency_disabled)
        ),
        "google_drive_enabled": bool(config.google_drive_enabled),
        "permanent_storage_enabled": bool(config.permanent_storage_enabled),
    }


def set_emergency_integrations_disabled(
    db: DatabaseManager,
    *,
    disabled: bool,
    user_id: str,
) -> dict[str, Any]:
    curr = db.get_setting("financial_protection_controls") or {}
    curr["emergency_integrations_disabled"] = bool(disabled)
    curr["permanent_max_additional_spend_usd"] = PERMANENT_MAX_ADDITIONAL_SPEND_USD
    curr["allow_paid_apis"] = False
    db.set_setting("financial_protection_controls", curr, user_id=user_id)
    db.record_audit(
        "financial.emergency_switch_update",
        "application_settings",
        "financial_protection_controls",
        user_id=user_id,
        details={"emergency_integrations_disabled": bool(disabled)},
    )
    return curr


def record_blocked_operation(
    db: DatabaseManager,
    *,
    provider_key: str,
    operation: str,
    reason_code: str,
    reason_my: str,
    reason_en: str,
    user_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> str:
    """Persist every financially blocked operation for Technical Admin visibility."""
    bid = new_id("fbl")
    now = utc_now_iso()
    try:
        db.execute(
            """
            INSERT INTO financial_blocked_operations (
                id, provider_key, operation, reason_code, reason_my, reason_en,
                details_json, user_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                bid,
                provider_key[:80],
                operation[:80],
                reason_code[:80],
                reason_my[:500],
                reason_en[:500],
                json.dumps(details or {}, ensure_ascii=False),
                user_id,
                now,
            ),
        )
    except Exception:
        pass
    try:
        db.record_audit(
            "financial.operation_blocked",
            "financial_guard",
            provider_key,
            user_id=user_id,
            details={"operation": operation, "reason_code": reason_code, **(details or {})},
        )
    except Exception:
        pass
    return bid


def evaluate_operation(
    db: DatabaseManager,
    config: AppConfig,
    *,
    provider_key: str,
    operation: str,
    user_id: str | None = None,
    estimated_cost_usd: float | None = None,
    pricing_verified_free: bool | None = None,
    required_storage_bytes: int = 0,
    available_storage_bytes: int | None = None,
    input_tokens: int = 0,
    max_output_tokens: int = 0,
    check_concurrency: bool = False,
) -> FinancialDecision:
    """Deny-by-default 6-step Financial Protection gate shared across ALL services."""
    prov = (provider_key or "").strip().lower()
    op = (operation or "").strip().lower()
    refresh = get_next_quota_refresh_times()

    def _block(
        code: str,
        msg_my: str,
        msg_en: str,
        alt_my: str = "စနစ်တွင်း အခမဲ့လုပ်ဆောင်ချက် (Local Functional Mode / Manual Download) ကို ဆက်လက်အသုံးပြုနိုင်ပါသည်။",
        next_ref: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> FinancialDecision:
        record_blocked_operation(
            db,
            provider_key=prov or "unknown",
            operation=op or "unknown",
            reason_code=code,
            reason_my=msg_my,
            reason_en=msg_en,
            user_id=user_id,
            details=extra,
        )
        return FinancialDecision(
            allowed=False,
            reason_code=code,
            reason_my=msg_my,
            reason_en=msg_en,
            provider_key=prov,
            operation=op,
            free_alternative_my=alt_my,
            next_refresh_at=next_ref,
            details=extra or {},
        )

    # 1. Hard block prohibited financial transactions & paid providers
    if op in PROHIBITED_OPERATIONS or any(tok in op for tok in ("purchase", "billing", "payment", "upgrade", "paid_")):
        return _block(
            "prohibited_financial_transaction",
            "အပိုကုန်ကျစရိတ် $0.00 မူဝါဒအရ ငွေပေးချေမှု သို့မဟုတ် အခပေးဝန်ဆောင်မှု ဖွင့်လှစ်ခြင်းကို အမြဲတမ်း ပိတ်ပင်ထားပါသည်။",
            f"Operation '{op}' is permanently prohibited under the USD 0.00 Zero Spending Policy.",
        )

    if prov in PROHIBITED_PROVIDERS or "flow" in prov or "paid" in prov:
        return _block(
            "prohibited_provider",
            "ဤပြင်ပဝန်ဆောင်မှုသည် အခပေး သို့မဟုတ် မူဝါဒအရ ခွင့်မပြုသော ဝန်ဆောင်မှုဖြစ်၍ ပိတ်ထားပါသည်။",
            f"Provider '{prov}' is prohibited under the USD 0.00 Zero Spending Policy.",
        )

    # 2. Explicit allowlist check (deny-by-default)
    spec = ALLOWLISTED_PROVIDERS.get(prov)
    if not spec:
        return _block(
            "provider_not_allowlisted",
            "ခွင့်ပြုစာရင်းတွင် မပါဝင်သော ပြင်ပဝန်ဆောင်မှုကို ကုန်ကျစရိတ်ကာကွယ်ရေးအရ ပိတ်ထားပါသည်။",
            f"Provider '{prov}' is not in the verified free-tier allowlist (deny-by-default).",
        )

    # 3. Emergency integration disable switch blocks all external integrations immediately
    ctrls = get_financial_controls(db, config)
    if spec["is_external"] and ctrls["emergency_integrations_disabled"]:
        return _block(
            "emergency_integrations_disabled",
            "ပြင်ပချိတ်ဆက်မှုအားလုံးကို စီမံခန့်ခွဲသူမှ အရေးပေါ် ပိတ်ထားပါသည်။ စနစ်တွင်း အခမဲ့လုပ်ဆောင်ချက်များကို ပုံမှန်ဆက်သုံးနိုင်ပါသည်။",
            "Emergency Integration Disable Switch is active; all optional external integrations are stopped.",
        )

    # 4. Billing environment check
    env_issues = detect_unsupported_billing_env()
    if spec["is_external"] and env_issues:
        return _block(
            "unsupported_billing_configuration",
            "ငွေကြေးကုန်ကျနိုင်သော စနစ်ဆက်တင် တွေ့ရှိသဖြင့် ပြင်ပချိတ်ဆက်မှုကို ဘေးကင်းရေးအရ ပိတ်ထားပါသည်။",
            env_issues[0],
            extra={"issues": env_issues},
        )

    # 5. Pricing & verified free allowance check (never assume unknown = free!)
    if estimated_cost_usd is not None and float(estimated_cost_usd) > PERMANENT_MAX_ADDITIONAL_SPEND_USD:
        return _block(
            "nonzero_cost_blocked",
            "အပိုကုန်ကျစရိတ် $0.00 ထက် ကျော်လွန်နိုင်သဖြင့် ဤလုပ်ဆောင်ချက်ကို ပိတ်ထားပါသည်။",
            f"Estimated cost USD {estimated_cost_usd} exceeds permanent USD 0.00 limit.",
            extra={"estimated_cost_usd": estimated_cost_usd},
        )

    if spec["is_external"]:
        if pricing_verified_free is not True:
            return _block(
                "unknown_pricing_blocked",
                "ဤပြင်ပဝန်ဆောင်မှု၏ အခမဲ့ကန့်သတ်ချက်ကို တိကျစွာ အတည်မပြုနိုင်သေးသဖြင့် ကုန်ကျစရိတ်မှ ကာကွယ်ရန် ပိတ်ထားပါသည်။",
                f"External provider '{prov}' pricing/free-tier allowance could not be reliably verified; blocked by default.",
            )
        if spec["requires_verified_free_flag"] and not config.gemini_free_tier_verified:
            return _block(
                "unverified_free_tier_blocked",
                "Gemini API ၏ အခမဲ့ကန့်သတ်ချက်ကို စိစစ်အတည်မပြုရသေးသဖြင့် ပိတ်ထားပါသည်။ စနစ်တွင်း အခမဲ့လက်ထောက်ကို အသုံးပြုနိုင်ပါသည်။",
                "Gemini API requires explicit SABEI_GEMINI_FREE_TIER_VERIFIED=1 confirmation; blocked to prevent accidental charges.",
            )

    # 6. Optional Google Drive explicit authorization check
    if prov == "google_drive_existing" and not config.google_drive_enabled:
        return _block(
            "google_drive_disabled_by_default",
            "Google Drive သိမ်းဆည်းမှုကို ပုံမှန်အားဖြင့် ပိတ်ထားပါသည်။ ဖိုင်များကို သင့်စက်ထဲသို့ တိုက်ရိုက်ဒေါင်းလုဒ်ဆွဲ၍ အသုံးပြုနိုင်ပါသည်။",
            "Optional Google Drive integration is disabled by default until explicitly justified and authorized.",
            alt_my="ပြင်ပြီးသား ဓာတ်ပုံ/ဗီဒီယိုနှင့် Backup ဖိုင်များကို သင့်ဖုန်း သို့မဟုတ် ကွန်ပျူတာသို့ တိုက်ရိုက်ဒေါင်းလုဒ်ဆွဲနိုင်ပါသည်။",
        )

    # 7. Storage capacity check (BEFORE accepting uploads!)
    if required_storage_bytes > 0 and available_storage_bytes is not None:
        if required_storage_bytes > available_storage_bytes:
            return _block(
                "insufficient_storage_capacity",
                "လက်ရှိ အခမဲ့သိုလှောင်မှုပမာဏ ပြည့်နေပါပြီ။ ယာယီဖိုင်ဟောင်းများကို ရှင်းလင်းပြီးမှ ပြန်လည်တင်သွင်းပါ သို့မဟုတ် ဘရောက်ဇာတွင်း တိုက်ရိုက်တံဆိပ်ထည့်၍ ဒေါင်းလုဒ်ဆွဲပါ။",
                f"Upload ({required_storage_bytes} bytes) exceeds available free storage ({available_storage_bytes} bytes).",
                alt_my="ဘရောက်ဇာတွင်း တိုက်ရိုက်တံဆိပ်ထည့်စနစ် (Browser Branding) ကိုသုံးပါက ဆာဗာနေရာ လုံးဝမကုန်ဘဲ ချက်ချင်းဒေါင်းလုဒ်ဆွဲနိုင်ပါသည်။",
                extra={"required_bytes": required_storage_bytes, "available_bytes": available_storage_bytes},
            )

    # 8. Input / output token caps
    max_in = spec.get("max_input_tokens")
    max_out = spec.get("max_output_tokens")
    if max_in and input_tokens > max_in:
        return _block(
            "input_token_limit_exceeded",
            "စာသားပမာဏသည် အခမဲ့ကန့်သတ်ချက်ထက် ကျော်လွန်နေပါသည်။ စာသားကို အတိုချုံး၍ ပြန်စမ်းပါ။",
            f"Input tokens ({input_tokens}) exceed free-tier cap ({max_in}).",
            next_ref=refresh["next_daily_refresh_mmt"],
        )
    if max_out and max_output_tokens > max_out:
        return _block(
            "output_token_limit_exceeded",
            "တောင်းဆိုသော စာသားအရှည်သည် အခမဲ့ကန့်သတ်ချက်ထက် ကျော်လွန်နေပါသည်။",
            f"Requested max_output_tokens ({max_output_tokens}) exceed free-tier cap ({max_out}).",
        )

    # 9. Concurrency cap
    if check_concurrency:
        max_conc = int(spec.get("max_concurrent") or 2)
        with _CONCURRENCY_LOCK:
            cur = _IN_FLIGHT_COUNTS.get(prov, 0)
            if cur >= max_conc:
                return _block(
                    "concurrency_limit_exceeded",
                    "တစ်ပြိုင်နက် လုပ်ဆောင်မှု များနေသဖြင့် ခဏစောင့်ပြီး ပြန်စမ်းပါ။",
                    f"Provider '{prov}' reached max concurrent operations ({max_conc}).",
                )

    return FinancialDecision(
        allowed=True,
        reason_code="allowed_zero_spend",
        reason_my="အပိုကုန်ကျစရိတ် $0.00 မူဝါဒနှင့် ကိုက်ညီပါသည်။",
        reason_en="Operation permitted under USD 0.00 Zero Spending Policy.",
        provider_key=prov,
        operation=op,
        next_refresh_at=refresh["next_daily_refresh_mmt"],
    )


class ProviderConcurrencySlot:
    """Context manager enforcing per-provider concurrent request caps."""

    def __init__(self, provider_key: str) -> None:
        self.provider_key = provider_key.lower()
        self.acquired = False

    def __enter__(self) -> "ProviderConcurrencySlot":
        max_conc = int((ALLOWLISTED_PROVIDERS.get(self.provider_key) or {}).get("max_concurrent") or 2)
        with _CONCURRENCY_LOCK:
            cur = _IN_FLIGHT_COUNTS.get(self.provider_key, 0)
            if cur >= max_conc:
                self.acquired = False
                return self
            _IN_FLIGHT_COUNTS[self.provider_key] = cur + 1
            self.acquired = True
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self.acquired:
            with _CONCURRENCY_LOCK:
                cur = _IN_FLIGHT_COUNTS.get(self.provider_key, 0)
                _IN_FLIGHT_COUNTS[self.provider_key] = max(0, cur - 1)


def get_financial_dashboard_summary(
    db: DatabaseManager,
    config: AppConfig,
    *,
    prod_storage: Any,
    demo_storage: Any,
    ai_quota_snapshot: dict[str, Any],
    google_drive_status: dict[str, Any],
) -> dict[str, Any]:
    """Admin-only Financial Protection Dashboard payload (Section 23).

    Explicitly separates verified provider charges (unavailable when no billing API is connected)
    from estimated application-initiated charges (USD 0.00). Never misrepresents unverified $0 as verified!
    """
    ctrls = get_financial_controls(db, config)
    refresh = get_next_quota_refresh_times()
    blocked_rows = db.fetch_all(
        "SELECT id, provider_key, operation, reason_code, reason_my, reason_en, created_at FROM financial_blocked_operations ORDER BY created_at DESC LIMIT 25"
    )
    blocked_total = (db.fetch_one("SELECT COUNT(*) AS c FROM financial_blocked_operations") or {}).get("c", 0)
    db_health = db.health_check()
    mem = get_process_memory_metrics(host_limit_mb=config.host_memory_limit_mb)
    prod_st = prod_storage.usage_stats()
    demo_st = demo_storage.usage_stats()

    integrations = [
        {
            "key": "local_functional",
            "name": "Local Functional AI & Analytics",
            "status": "active_zero_cost",
            "cost_tier": "USD 0.00 (In-Process)",
        },
        {
            "key": "gemini_api_free",
            "name": "Google Gemini API (Free Tier Only)",
            "status": (
                "emergency_disabled"
                if ctrls["emergency_integrations_disabled"] or ctrls["ai_emergency_disabled"]
                else (
                    "enabled_verified_free"
                    if (config.gemini_enabled and config.gemini_api_key and config.gemini_free_tier_verified)
                    else "disabled_by_financial_protection"
                )
            ),
            "cost_tier": "Free Tier Only (Blocked if unverified)",
        },
        {
            "key": "google_drive_existing",
            "name": "Google Drive Business Archive (Existing Family Storage)",
            "status": (
                "emergency_disabled"
                if ctrls["emergency_integrations_disabled"]
                else (
                    "enabled_awaiting_oauth"
                    if config.google_drive_enabled and not google_drive_status.get("authorized")
                    else ("enabled_authorized" if google_drive_status.get("authorized") else "disabled_by_default")
                )
            ),
            "cost_tier": "Existing 5 TB Google One Allowance (No Additional Purchases)",
        },
        {
            "key": "facebook_graph_free",
            "name": "Facebook Graph API (Official Read-Only)",
            "status": (
                "emergency_disabled"
                if ctrls["emergency_integrations_disabled"]
                else ("configured" if config.facebook_access_token else "awaiting_authorization")
            ),
            "cost_tier": "Official Free Tier / Manual CSV Available",
        },
        {
            "key": "tiktok_display_free",
            "name": "TikTok Display API v2 (Official Read-Only)",
            "status": (
                "emergency_disabled"
                if ctrls["emergency_integrations_disabled"]
                else ("configured" if config.tiktok_access_token else "awaiting_authorization")
            ),
            "cost_tier": "Official Free Tier / Manual CSV Available",
        },
        {
            "key": "google_oauth_free",
            "name": "Google OAuth 2.0 Sign-In (Allowlisted Accounts Only)",
            "status": (
                "emergency_disabled"
                if ctrls["emergency_integrations_disabled"]
                else ("configured" if (config.google_oauth_client_id and config.google_oauth_client_secret) else "awaiting_authorization")
            ),
            "cost_tier": "USD 0.00 (Identity Only)",
        },
        {
            "key": "google_flow",
            "name": "Google Flow / Paid Media APIs",
            "status": "permanently_blocked",
            "cost_tier": "Prohibited by Policy",
        },
    ]

    return {
        "policy_status": "ENFORCED — PERMANENT ZERO SPENDING POLICY",
        "configured_monthly_spending_limit_usd": PERMANENT_MAX_ADDITIONAL_SPEND_USD,
        "spending_limit_immutable": True,
        "verified_provider_charges": {
            "available": False,
            "verified_amount_usd": None,
            "note": "External provider billing APIs are not connected; Sabei Studio never fabricates or assumes an unverified $0.00 external invoice.",
        },
        "estimated_app_initiated_charges": {
            "estimated_amount_usd": 0.0,
            "is_verified_invoice": False,
            "note": "Application-side estimate only (zero billable providers or paid fallback routes are enabled).",
        },
        "emergency_integrations_disabled": ctrls["emergency_integrations_disabled"],
        "ai_emergency_disabled": ctrls["ai_emergency_disabled"],
        "ai_quotas": {
            "company_daily_used": ai_quota_snapshot.get("company_daily_used", 0),
            "company_daily_limit": ai_quota_snapshot.get("company_daily_limit", config.ai_company_daily_limit),
            "company_daily_remaining": max(
                0,
                int(ai_quota_snapshot.get("company_daily_limit", config.ai_company_daily_limit))
                - int(ai_quota_snapshot.get("company_daily_used", 0)),
            ),
            "monthly_used": ai_quota_snapshot.get("monthly_used", 0),
            "monthly_limit": ai_quota_snapshot.get("monthly_request_limit", config.ai_monthly_request_limit),
            "monthly_remaining": max(
                0,
                int(ai_quota_snapshot.get("monthly_request_limit", config.ai_monthly_request_limit))
                - int(ai_quota_snapshot.get("monthly_used", 0)),
            ),
            **refresh,
        },
        "database_consumption": db_health,
        "storage_consumption": {
            "permanent_storage_enabled": config.permanent_storage_enabled,
            "production_storage": prod_st,
            "demo_isolated_storage": demo_st,
            "google_drive": google_drive_status,
        },
        "hosting_resources": mem,
        "integrations": integrations,
        "blocked_operations_count": blocked_total,
        "recent_blocked_operations": blocked_rows,
        "billing_env_violations": detect_unsupported_billing_env(),
    }
