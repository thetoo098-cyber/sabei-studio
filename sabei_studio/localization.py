"""Burmese (my) and English (en) localization helpers for SABEI STUDIO v1.0.

Enforces Burmese Unicode (never Zawgyi), Asia/Yangon timezone formatting,
optional Burmese/Arabic numeral rendering, and natural non-technical Burmese wording.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .config import YANGON_TZ

MYANMAR_DIGITS = str.maketrans("0123456789", "၀၁၂၃၄၅၆၇၈၉")

CONTENT_STATUS_LABELS: dict[str, dict[str, str]] = {
    "idea": {"my": "စိတ်ကူးအဆင့်", "en": "Idea"},
    "draft": {"my": "မူကြမ်း", "en": "Draft"},
    "awaiting_verification": {"my": "ဥပဒေအချက်အလက် စိစစ်ရန်", "en": "Awaiting Legal Verification"},
    "awaiting_approval": {"my": "အတည်ပြုချက် စောင့်ဆိုင်းနေသည်", "en": "Awaiting Approval"},
    "approved": {"my": "အတည်ပြုပြီး", "en": "Approved"},
    "scheduled": {"my": "တင်ရန်အချိန် သတ်မှတ်ပြီး", "en": "Scheduled"},
    "published": {"my": "တင်ပြီးပါပြီ", "en": "Published"},
    "archived": {"my": "သိမ်းဆည်းထားသည်", "en": "Archived"},
    "cancelled": {"my": "ပယ်ဖျက်ပြီး", "en": "Cancelled"},
}

CONTENT_CATEGORIES: dict[str, dict[str, str]] = {
    "real_estate_legal_education": {"my": "အိမ်ခြံမြေ ဥပဒေပညာပေး", "en": "Real Estate Legal Education"},
    "property_documentation": {"my": "ပိုင်ဆိုင်မှု စာရွက်စာတမ်း အသိပညာ", "en": "Property Documentation Awareness"},
    "buyer_education": {"my": "ဝယ်ယူသူများအတွက် လမ်းညွှန်", "en": "Buyer Education"},
    "seller_education": {"my": "ရောင်းချသူများအတွက် လမ်းညွှန်", "en": "Seller Education"},
    "market_developments": {"my": "ဈေးကွက်သတင်းနှင့် အပြောင်းအလဲများ", "en": "Market Developments"},
    "ownership_concepts": {"my": "မြေယာပိုင်ဆိုင်မှု အမျိုးအစားများ", "en": "Property Ownership Concepts"},
    "scam_prevention": {"my": "အလိမ်အညာ ကာကွယ်ရေး အသိပညာ", "en": "Scam Prevention"},
    "customer_questions": {"my": "ဖောက်သည်များ အမေးများသော မေးခွန်းများ", "en": "Customer Questions"},
    "consultation_awareness": {"my": "ဥပဒေနှင့် အကြံပေး ဝန်ဆောင်မှု", "en": "Consultation Service Awareness"},
    "educational_quiz": {"my": "ဗဟုသုတ မေးခွန်းလေးများ", "en": "Educational Quizzes"},
    "relatable_humor": {"my": "အိမ်ခြံမြေ ပေါ့ပေါ့ပါးပါး ဟာသ", "en": "Relatable Property Humor"},
    "seasonal_cultural": {"my": "ရာသီအလိုက်နှင့် ယဉ်ကျေးမှု အကြောင်းအရာ", "en": "Seasonal & Cultural Content"},
    "company_announcement": {"my": "ကုမ္ပဏီ အသိပေးချက်", "en": "Company Announcements"},
    "property_listing": {"my": "အိမ်ခြံမြေ ရောင်း/ငှား စာရင်း", "en": "Property Listings (Owner Opt-In)"},
}

CONTENT_FORMATS: dict[str, dict[str, str]] = {
    "educational_article": {"my": "ပညာပေး စာတို/ဆောင်းပါး", "en": "Educational Article"},
    "short_caption": {"my": "ပုံနှင့် စာတို", "en": "Short Caption & Image"},
    "carousel": {"my": "ပုံတွဲ ပညာပေး (Carousel)", "en": "Carousel"},
    "infographic": {"my": "အချက်အလက် ပုံပြ (Infographic)", "en": "Infographic"},
    "short_video": {"my": "ဗီဒီယိုတို (TikTok / Reels)", "en": "Short Video"},
    "discussion_question": {"my": "မေးခွန်းနှင့် ဆွေးနွေးမှု", "en": "Customer Discussion"},
    "quiz": {"my": "ဗဟုသုတ မေးခွန်း", "en": "Educational Quiz"},
}

INTEGRATION_STATUS_LABELS: dict[str, dict[str, str]] = {
    "connected": {"my": "ချိတ်ဆက်ပြီး", "en": "Connected"},
    "pending_authorization": {"my": "ခွင့်ပြုချက် စောင့်ဆိုင်းနေသည်", "en": "Pending Authorization"},
    "pending_platform_approval": {"my": "ပလက်ဖောင်း အတည်ပြုချက် စောင့်ဆိုင်းနေသည်", "en": "Pending Platform Approval"},
    "limited_access": {"my": "အချက်အလက် အကန့်အသတ်ဖြင့် ချိတ်ဆက်ထားသည်", "en": "Limited Access"},
    "expired_authorization": {"my": "ခွင့်ပြုချက် သက်တမ်းကုန်ဆုံးသွားပါပြီ", "en": "Expired Authorization"},
    "temporarily_unavailable": {"my": "ယာယီ မရရှိနိုင်သေးပါ", "en": "Temporarily Unavailable"},
    "not_configured": {"my": "မချိတ်ဆက်ရသေးပါ", "en": "Not Configured"},
}

DATA_PROVENANCE_LABELS: dict[str, dict[str, str]] = {
    "connected_api": {"my": "တရားဝင် API မှ တိုက်ရိုက်ရယူထားသော ဒေတာ", "en": "Connected Official API Data"},
    "imported_file": {"my": "ဖိုင်မှ တင်သွင်းထားသော ဒေတာ", "en": "Imported File Data"},
    "manual_entry": {"my": "ကိုယ်တိုင် ထည့်သွင်းထားသော ဒေတာ", "en": "Manually Entered Data"},
    "demo_sample": {"my": "စမ်းသပ်ပြသရန် နမူနာဒေတာ (အစစ်မဟုတ်ပါ)", "en": "Sample Demonstration Data (Not Real)"},
    "estimated": {"my": "ခန့်မှန်းတွက်ချက်မှု", "en": "Estimated"},
    "unavailable": {"my": "အချက်အလက် မရရှိသေးပါ", "en": "Unavailable"},
}

WEEKDAYS_MY = ["တနင်္လာ", "အင်္ဂါ", "ဗုဒ္ဓဟူး", "ကြာသပတေး", "သောကြာ", "စနေ", "တနင်္ဂနွေ"]


def to_numerals(value: Any, style: str = "arabic") -> str:
    text = str(value)
    return text.translate(MYANMAR_DIGITS) if style == "burmese" else text


def now_yangon() -> datetime:
    return datetime.now(YANGON_TZ)


def format_yangon_date(iso_str: str | None, numeral_style: str = "arabic") -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local_dt = dt.astimezone(YANGON_TZ)
        wd = WEEKDAYS_MY[local_dt.weekday()]
        formatted = f"{local_dt.strftime('%Y-%m-%d %H:%M')} MMT ({wd})"
        return to_numerals(formatted, numeral_style)
    except Exception:
        return iso_str


def greeting_for_yangon_time(
    preferred_address: str = "မေမေ",
    lang: str = "my",
    role_key: str = "",
) -> dict[str, str]:
    """Return personalized greeting strictly matching Section 9 for Thet & Mother."""
    addr = (preferred_address or "မေမေ").strip()

    # Exact Section 9 personalized greeting for Thet (Technical Administrator)
    if role_key == "technical_admin" or addr.lower() == "thet":
        return {
            "headline": "Hello, Thet! What problems are we creating today?",
            "subtitle": "Zero-Spend Financial Protection ($0.00 max) active · Security, database, and business intelligence ready.",
        }

    # Exact Section 9 personalized greeting for Mother (Business Owner)
    if role_key == "business_owner" or addr == "မေမေ":
        return {
            "headline": "မင်္ဂလာပါ မေမေ ❤️",
            "subtitle": "ဒီနေ့အတွက် အကြောင်းအရာတွေ ပြင်ဆင်ထားပါတယ်။",
        }

    hour = now_yangon().hour
    if lang == "en":
        if hour < 12:
            salutation = f"Good morning, {addr}"
        elif hour < 17:
            salutation = f"Good afternoon, {addr}"
        else:
            salutation = f"Good evening, {addr}"
        return {
            "headline": salutation,
            "subtitle": "Today's content recommendations and schedule are ready for review.",
        }
    return {
        "headline": f"မင်္ဂလာပါ {addr} ❤️",
        "subtitle": "ဒီနေ့အတွက် အကြောင်းအရာတွေ ပြင်ဆင်ထားပါတယ်။",
    }
