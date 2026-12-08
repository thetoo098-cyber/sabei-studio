"""Initial verified seed data from https://sabei-real-estate.ai.studio/ and isolated Demo DB seeder.

Production database receives ONLY:
- System roles & default configuration (MCDA weights, AI $0 cost limit)
- Verified public Sabei company profile, services, contact info, and official logo asset
- Verified official Sabei knowledge entries (with exact source URL & verification timestamp)
- 9 practical Burmese tutorials (strictly excluding Google Flow and CapCut)
- Unconfigured social account records (honest 'not_configured' status — ZERO fabricated metrics)

Demonstration sample data is written ONLY to the physically separate demo database
(`sabei_studio_demo.db`) and strictly tagged `data_provenance = 'demo_sample'`.
"""

from __future__ import annotations

import hashlib
import json
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from PIL import Image

from .config import AppConfig, PROJECT_ROOT
from .db import DatabaseManager, new_id, utc_now_iso
from .security import ROLE_DEFINITIONS

OFFICIAL_WEBSITE_URL = "https://sabei-real-estate.ai.studio/"
OFFICIAL_LOGO_SOURCE_URL = (
    "https://sabei-real-estate.ai.studio/assets/aistudio/"
    "332760485_179141158170000_5933955143583070100_n_a08ec8ae.jpg"
)
OFFICIAL_RETRIEVED_AT = "2026-12-08T07:40:44Z"


OFFICIAL_SABEI_SERVICES = [
    {
        "id": "brokerage",
        "title_my": "အိမ်ခြံမြေ အကျိုးဆောင် ဝန်ဆောင်မှု",
        "title_en": "Real Estate Brokerage",
        "summary_my": "ရန်ကုန်မြို့နှင့် ဒဂုံမြို့သစ် (မြောက်ပိုင်း) အတွင်း လူနေအိမ်၊ မြေကွက်နှင့် တိုက်ခန်းများ ရောင်းချခြင်း၊ ဝယ်ယူခြင်းနှင့် ငှားရမ်းခြင်းများကို ပွင့်လင်းမြင်သာစွာ ချိတ်ဆက်ညှိနှိုင်းပေးခြင်း ဖြစ်ပါသည်။",
        "summary_en": "Consultative representation for buying, selling, and leasing residential houses, land plots, and apartments in North Dagon Township and across Yangon.",
        "limitation_my": "အရောင်းအဝယ် ပြီးမြောက်မှုနှင့် စျေးနှုန်းသဘောတူညီချက်သည် နှစ်ဦးနှစ်ဖက်၏ ဆုံးဖြတ်ချက်နှင့် ဈေးကွက်အခြေအနေအပေါ် မူတည်ပါသည်။",
    },
    {
        "id": "verification",
        "title_my": "ပိုင်ဆိုင်မှုနှင့် စာရွက်စာတမ်း စစ်ဆေးခြင်း",
        "title_en": "Property Ownership and Document Verification",
        "summary_my": "စရန်မပေးမီ သို့မဟုတ် အရောင်းအဝယ် မပြုလုပ်မီ မြေအမျိုးအစား၊ မူရင်းစာရွက်စာတမ်းနှင့် ဆက်စပ်စာချုပ် အဆင့်ဆင့်ကို စနစ်တကျ စိစစ်ပေးခြင်း ဖြစ်ပါသည်။",
        "summary_en": "Methodical inspection of ownership records, historical transfer chains, and supporting paperwork prior to entering binding transaction commitments.",
        "limitation_my": "စစ်ဆေးမှုသည် တင်ပြလာသော စာရွက်စာတမ်းနှင့် သက်ဆိုင်ရာ ဌာနမှတ်တမ်းများအပေါ်သာ အခြေခံပြီး အကြွင်းမဲ့ ပိုင်ဆိုင်မှု အာမခံချက် မဟုတ်ပါ။",
    },
    {
        "id": "legal",
        "title_my": "အိမ်ခြံမြေဆိုင်ရာ ဥပဒေအကြံပေး ဝန်ဆောင်မှု",
        "title_en": "Property Legal Consultancy",
        "summary_my": "အရောင်းအဝယ်၊ အမည်လွှဲပြောင်းခြင်း၊ အမွေဆက်ခံခြင်းနှင့် ကိုယ်စားလှယ်လွှဲစာ (SP / GP) ဆိုင်ရာ လုပ်ထုံးလုပ်နည်းများကို တာဝန်ယူ ဆွေးနွေးအကြံပေးခြင်း ဖြစ်ပါသည်။",
        "summary_en": "Dedicated legal consultation helping buyers, sellers, and families understand Myanmar property transfer procedures, succession paperwork, and Power of Attorney matters.",
        "limitation_my": "ဥပဒေအကြံပေးမှုသည် အမှုကိစ္စ တစ်ခုချင်းစီ၏ အချက်အလက်နှင့် တည်ဆဲဥပဒေများအပေါ် မူတည်ပြီး ဌာနဆိုင်ရာ သို့မဟုတ် တရားရုံး ဆုံးဖြတ်ချက်ကို အာမမခံနိုင်ပါ။",
    },
    {
        "id": "tax",
        "title_my": "အိမ်ခြံမြေ အခွန်နှင့် တန်ဖိုးသတ်မှတ်မှုဆိုင်ရာ အကြံပေးခြင်း",
        "title_en": "Property Tax and Valuation Advisory",
        "summary_my": "အရောင်းအဝယ်နှင့် လွှဲပြောင်းရာတွင် ကျသင့်နိုင်သော အခွန်အမျိုးအစားများ၊ တံဆိပ်ခေါင်းခွန်၊ စံနှုန်းတန်ဖိုးသတ်မှတ်မှု လုပ်ငန်းစဉ်နှင့် တင်ပြရမည့် အဆင့်များကို ရှင်းလင်းတိုင်ပင်ပေးခြင်း ဖြစ်ပါသည်။",
        "summary_en": "Practical guidance explaining property transaction tax categories, stamp duty formalities, official valuation procedures, and documentation steps under current rules.",
        "limitation_my": "အခွန်နှုန်းထားနှင့် စံနှုန်းတန်ဖိုး သတ်မှတ်ချက်များသည် သက်ဆိုင်ရာ အစိုးရဌာန၏ လတ်တလော ထုတ်ပြန်ချက်အပေါ် မူတည်၍ ပြောင်းလဲနိုင်ပါသည်။",
    },
    {
        "id": "contracts",
        "title_my": "စာချုပ်ချုပ်ဆိုခြင်းနှင့် မှတ်ပုံတင်ခြင်းဆိုင်ရာ ဝန်ဆောင်မှု",
        "title_en": "Contract Preparation and Registration Assistance",
        "summary_my": "စရန်ပေးစာချုပ်၊ အပြီးအပိုင် အရောင်းအဝယ် စာချုပ်နှင့် အိမ်ငှားစာချုပ်များ ပြင်ဆင်စစ်ဆေးပေးခြင်းအပြင် မှတ်ပုံတင်ခြင်းနှင့် အမည်ပေါက်ပြောင်းလဲခြင်း လုပ်ငန်းစဉ်များ ကူညီပေးခြင်း ဖြစ်ပါသည်။",
        "summary_en": "Drafting and reviewing clear property agreements alongside practical assistance through deed registration and ownership name-transfer procedures.",
        "limitation_my": "ဌာနဆိုင်ရာ အတည်ပြုချက်နှင့် မှတ်ပုံတင် ကြာမြင့်ချိန်သည် သက်ဆိုင်ရာ ရုံးဌာန၏ လုပ်ထုံးလုပ်နည်းနှင့် စာရွက်စာတမ်း ပြည့်စုံမှုအပေါ် မူတည်ပါသည်။",
    },
    {
        "id": "consultation",
        "title_my": "အိမ်ခြံမြေ ရောင်းဝယ်မှုဆိုင်ရာ အကြံပေး ဝန်ဆောင်မှု",
        "title_en": "Property Transaction Consultancy",
        "summary_my": "ဝယ်ယူခြင်း သို့မဟုတ် ရောင်းချခြင်း မပြုလုပ်မီ လုပ်ငန်းစဉ် အဆင့်ဆင့်၊ ပြင်ဆင်ရမည့် စာရွက်စာတမ်းနှင့် ဖြစ်နိုင်ခြေရှိသော အန္တရာယ်များကို ကြိုတင်ဆွေးနွေးတိုင်ပင်နိုင်ခြင်း ဖြစ်ပါသည်။",
        "summary_en": "Structured one-on-one consultations for individuals and families seeking practical clarity on transaction sequence, documentation readiness, and next steps before acting.",
        "limitation_my": "ကနဦး ဆွေးနွေးတိုင်ပင်မှုသည် ယေဘုယျ လမ်းညွှန်အကြံပြုချက်အတွက်သာ ဖြစ်ပြီး အပြီးသတ် ဆုံးဖြတ်ချက်မချမီ မူရင်းစာရွက်စာတမ်း စစ်ဆေးမှု လိုအပ်ပါသည်။",
    },
]

OFFICIAL_CORE_VALUES = [
    {"my": "ပရော်ဖက်ရှင်နယ် ကျင့်ဝတ်နှင့် သမာဓိ", "en": "Professional Integrity"},
    {"my": "ပွင့်လင်းမြင်သာမှု", "en": "Transparency"},
    {"my": "ဖောက်သည်များ၏ အကျိုးစီးပွား", "en": "Customer Interests"},
    {"my": "လုပ်ငန်းအတွေ့အကြုံ", "en": "Industry Experience"},
    {"my": "ဥပဒေဆိုင်ရာ နားလည်သိရှိမှု", "en": "Legal Awareness"},
    {"my": "တစ်နေရာတည်း စုံလင်သော ဝန်ဆောင်မှု", "en": "Comprehensive Service"},
]

OFFICIAL_CONTACT_INFO = {
    "hotline": "09 5032315",
    "real_estate_dept_1": "09 76 5032315",
    "legal_dept": "09 88 5032315",
    "real_estate_dept_2": "09 95 5032315",
    "messenger_url": "https://m.me/sabei.realestate1",
    "facebook_url": "https://www.facebook.com/sabei.realestate1",
    "facebook_reviews_url": "https://www.facebook.com/sabei.realestate1/reviews",
    "tiktok_url": "https://www.tiktok.com/@sabei2017",
    "website_url": OFFICIAL_WEBSITE_URL,
}


def ensure_transparent_official_logo(config: AppConfig) -> tuple[Path | None, Path | None]:
    """Ensure official logo is present in config.brand_assets_dir and create an outer-margin-trimmed transparent PNG.

    Never redraws or alters the official logo artwork; only removes contiguous outer white pixels
    outside the green rounded square border via corner flood-fill.
    """
    repo_logo = PROJECT_ROOT / "data" / "brand_assets" / "sabei_official_logo.jpg"
    dest_jpg = config.brand_assets_dir / "sabei_official_logo.jpg"
    dest_png = config.brand_assets_dir / "sabei_official_logo_transparent.png"

    if not dest_jpg.exists() and repo_logo.exists():
        dest_jpg.write_bytes(repo_logo.read_bytes())

    if not dest_jpg.exists():
        return None, None

    if not dest_png.exists():
        try:
            img = Image.open(dest_jpg).convert("RGBA")
            w, h = img.size
            px = img.load()
            visited = [[False] * w for _ in range(h)]
            q: deque[tuple[int, int]] = deque()

            def is_outer_white(x: int, y: int) -> bool:
                r, g, b, _ = px[x, y]
                return r >= 242 and g >= 242 and b >= 242

            for sx, sy in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]:
                if is_outer_white(sx, sy) and not visited[sy][sx]:
                    visited[sy][sx] = True
                    q.append((sx, sy))

            while q:
                cx, cy = q.popleft()
                px[cx, cy] = (255, 255, 255, 0)
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if 0 <= nx < w and 0 <= ny < h and not visited[ny][nx] and is_outer_white(nx, ny):
                        visited[ny][nx] = True
                        q.append((nx, ny))

            bbox = img.getbbox()
            if bbox:
                pad = 6
                left = max(0, bbox[0] - pad)
                top = max(0, bbox[1] - pad)
                right = min(w, bbox[2] + pad)
                bottom = min(h, bbox[3] + pad)
                img = img.crop((left, top, right, bottom))
            img.save(dest_png, format="PNG")
        except Exception:
            return dest_jpg, None

    return dest_jpg, dest_png if dest_png.exists() else None


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def initialize_database(db: DatabaseManager, config: AppConfig) -> None:
    """Apply migrations and idempotently seed official Sabei baseline data (zero fabricated stats)."""
    db.apply_migrations()
    now = utc_now_iso()

    # 1. Roles
    for role_key, meta in ROLE_DEFINITIONS.items():
        db.execute(
            """
            INSERT OR IGNORE INTO roles (role_key, name_my, name_en, description_my, description_en, permissions_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                role_key,
                meta["name_my"],
                meta["name_en"],
                meta["description_my"],
                meta["description_en"],
                json.dumps(meta["permissions"], ensure_ascii=False),
                now,
            ),
        )

    # 2. Official Sabei Business Profile (verbatim from https://sabei-real-estate.ai.studio/)
    existing_profile = db.fetch_one("SELECT id FROM business_profiles LIMIT 1")
    if not existing_profile:
        db.execute(
            """
            INSERT INTO business_profiles (
                id, company_name_my, company_name_en, tagline_my, tagline_en,
                history_my, history_en, mission_my, mission_en,
                services_json, core_values_json, contact_json,
                office_address_my, office_address_en,
                facebook_url, tiktok_url, website_url,
                historical_follower_note, strategy_priorities_json,
                allow_property_listings, weekly_post_target, timezone,
                source_url, last_verified_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "sabei_primary_profile",
                "စံပယ် အိမ်ခြံမြေအကျိုးဆောင်နှင့် ဥပဒေကုမ္ပဏီ",
                "Sabei Real Estate & Legal",
                "အိမ်ခြံမြေနှင့် ဥပဒေဆိုင်ရာ ဝန်ဆောင်မှုများ တစ်နေရာတည်းမှာ",
                "One Company. Complete Property Solutions.",
                "စံပယ်အိမ်ခြံမြေသည် ၂၀၁၇ ခုနှစ်မှစတင်၍ ရန်ကုန်မြို့၊ ဒဂုံမြို့သစ် (မြောက်ပိုင်း) မြို့နယ်တွင် အခြေစိုက်ပြီး အိမ်ခြံမြေ ရောင်းဝယ်ငှား ဝန်ဆောင်မှုများနှင့် အိမ်ခြံမြေဆိုင်ရာ ဥပဒေအကြံပေး ဝန်ဆောင်မှုများကို တစ်နေရာတည်းတွင် ပွင့်လင်းမြင်သာစွာ ဆောင်ရွက်ပေးနေသည့် ကုမ္ပဏီတစ်ခု ဖြစ်ပါသည်။",
                "Established in 2017 and based in North Dagon Township, Yangon, Sabei Real Estate combines property brokerage and professional property legal consultancy under one roof.",
                "အိမ်ခြံမြေ အရောင်းအဝယ်တိုင်းတွင် မှန်ကန်သော သတင်းအချက်အလက်၊ စနစ်ကျသော ပိုင်ဆိုင်မှု စာရွက်စာတမ်း စစ်ဆေးမှုနှင့် တာဝန်ယူမှုရှိသော ဥပဒေအကြံပေးမှုများမှတစ်ဆင့် ဖောက်သည်များ၏ အကျိုးစီးပွားနှင့် ပိုင်ဆိုင်မှု လုံခြုံစိတ်ချရမှုကို အဓိကထား ကာကွယ်ပေးရန် ဖြစ်ပါသည်။",
                "To safeguard client interests through transparent brokerage practices, careful ownership verification, and responsible legal and tax guidance at every stage of a property transaction.",
                json.dumps(OFFICIAL_SABEI_SERVICES, ensure_ascii=False),
                json.dumps(OFFICIAL_CORE_VALUES, ensure_ascii=False),
                json.dumps(OFFICIAL_CONTACT_INFO, ensure_ascii=False),
                "အမှတ် (၇၂၇)၊ ပြည်ထောင်စုလမ်းမကြီး၊ (၃၇) ရပ်ကွက်၊ ဒဂုံမြို့သစ် (မြောက်ပိုင်း) မြို့နယ်၊ ရန်ကုန်မြို့။",
                "No. 727, Pyidaungsu Main Road, Ward 37, North Dagon Township, Yangon, Myanmar.",
                "https://www.facebook.com/sabei.realestate1",
                "https://www.tiktok.com/@sabei2017",
                OFFICIAL_WEBSITE_URL,
                "လုပ်ငန်းပိုင်ရှင်၏ ပြောကြားချက်အရ Facebook တွင် စောင့်ကြည့်သူ ခန့်မှန်းခြေ ၆၀,၀၀၀ ခန့် (တရားဝင်ဝဘ်ဆိုက်တွင် 56K+ ဟုဖော်ပြ) ရှိခဲ့ဖူးပါသည်။ တရားဝင် API သို့မဟုတ် ဖိုင်တင်သွင်းမှုဖြင့် အတည်ပြုပြီးသည်အထိ သမိုင်းမှတ်တမ်းအဖြစ်သာ သတ်မှတ်ထားပါသည်။",
                json.dumps([
                    "real_estate_legal_education",
                    "property_documentation",
                    "scam_prevention",
                    "buyer_education",
                    "consultation_awareness",
                    "market_developments",
                ], ensure_ascii=False),
                0,
                4,
                "Asia/Yangon",
                OFFICIAL_WEBSITE_URL,
                OFFICIAL_RETRIEVED_AT,
                now,
                now,
            ),
        )

    # 3. Official Brand Assets (Official Logo + Transparent Variant + Brand Palette)
    logo_jpg, logo_png = ensure_transparent_official_logo(config)
    if logo_png and not db.fetch_one("SELECT id FROM brand_assets WHERE id = 'brand_official_logo_transparent'"):
        with Image.open(logo_png) as im:
            w, h = im.size
        db.execute(
            """
            INSERT INTO brand_assets (
                id, asset_type, name_my, name_en, file_path, mime_type, width, height, sha256,
                metadata_json, version, is_official_default, is_archived, source_url, provenance_note, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "brand_official_logo_transparent",
                "logo_transparent",
                "စံပယ် တရားဝင် အမှတ်တံဆိပ် (နောက်ခံကြည် PNG)",
                "Official Sabei Logo (Transparent PNG)",
                str(logo_png),
                "image/png",
                w,
                h,
                _file_sha256(logo_png),
                json.dumps({"default_position": "top_right", "default_scale_pct": 14, "default_opacity": 0.92, "margin_pct": 3.5}, ensure_ascii=False),
                1,
                1,
                0,
                OFFICIAL_LOGO_SOURCE_URL,
                "Derived purely by trimming outer white margin from the official website logo without altering trademark artwork.",
                now,
                now,
            ),
        )

    if logo_jpg and not db.fetch_one("SELECT id FROM brand_assets WHERE id = 'brand_official_logo_original'"):
        with Image.open(logo_jpg) as im:
            w, h = im.size
        db.execute(
            """
            INSERT INTO brand_assets (
                id, asset_type, name_my, name_en, file_path, mime_type, width, height, sha256,
                metadata_json, version, is_official_default, is_archived, source_url, provenance_note, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "brand_official_logo_original",
                "logo_original",
                "စံပယ် တရားဝင် အမှတ်တံဆိပ် (မူရင်း JPG)",
                "Official Sabei Logo (Original Website JPG)",
                str(logo_jpg),
                "image/jpeg",
                w,
                h,
                _file_sha256(logo_jpg),
                json.dumps({"natural_size": f"{w}x{h}"}, ensure_ascii=False),
                1,
                0,
                0,
                OFFICIAL_LOGO_SOURCE_URL,
                "Exact unmodified file retrieved from https://sabei-real-estate.ai.studio/.",
                now,
                now,
            ),
        )

    if not db.fetch_one("SELECT id FROM brand_assets WHERE id = 'brand_palette_official'"):
        db.execute(
            """
            INSERT INTO brand_assets (
                id, asset_type, name_my, name_en, metadata_json, version, is_official_default,
                source_url, provenance_note, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "brand_palette_official",
                "brand_palette",
                "စံပယ် တရားဝင် အရောင်သတ်မှတ်ချက်များ",
                "Sabei Official Color Palette & Typography",
                json.dumps({
                    "forest_green": "#14532D",
                    "emerald_green": "#15803D",
                    "warm_ivory": "#F7F5F0",
                    "white": "#FFFFFF",
                    "champagne_accent": "#D4B483",
                    "website_gold": "#C5A572",
                    "primary_text": "#201E1B",
                    "secondary_text": "#625D54",
                    "subtle_border": "#DED8CE",
                    "fonts": ["Noto Sans Myanmar", "Plus Jakarta Sans", "Pyidaungsu", "Padauk"],
                }, ensure_ascii=False),
                1,
                1,
                OFFICIAL_WEBSITE_URL,
                "Aligned with Master Instruction Section 10 and sabei-real-estate.ai.studio CSS tokens.",
                now,
                now,
            ),
        )

    if not db.fetch_one("SELECT id FROM brand_assets WHERE id = 'brand_cta_approved'"):
        db.execute(
            """
            INSERT INTO brand_assets (
                id, asset_type, name_my, name_en, metadata_json, version, is_official_default,
                source_url, provenance_note, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "brand_cta_approved",
                "approved_cta",
                "စံပယ် တရားဝင် ဆက်သွယ်ရန် စာသားများ (CTA)",
                "Approved Calls to Action",
                json.dumps({
                    "consultation_cta_my": "အိမ်ခြံမြေ စာရွက်စာတမ်း စစ်ဆေးခြင်းနှင့် ဥပဒေဆိုင်ရာ တိုင်ပင်ဆွေးနွေးလိုပါက စံပယ်အိမ်ခြံမြေ Hotline 09 5032315 (သို့မဟုတ်) ဥပဒေအကြံပေးဌာန 09 88 5032315 သို့ ဆက်သွယ်မေးမြန်းနိုင်ပါသည်။",
                    "messenger_cta_my": "Messenger (m.me/sabei.realestate1) မှတစ်ဆင့်လည်း တိုက်ရိုက် မေးမြန်းဆွေးနွေးနိုင်ပါသည်။",
                    "office_cta_my": "ရုံးခန်းလိပ်စာ — အမှတ် (၇၂၇)၊ ပြည်ထောင်စုလမ်းမကြီး၊ (၃၇) ရပ်ကွက်၊ ဒဂုံမြို့သစ် (မြောက်ပိုင်း) မြို့နယ်၊ ရန်ကုန်မြို့။",
                }, ensure_ascii=False),
                1,
                1,
                OFFICIAL_WEBSITE_URL,
                "Verified from https://sabei-real-estate.ai.studio/contact",
                now,
                now,
            ),
        )

    # 4. Official Social Accounts (Honest 'not_configured' initial status — ZERO fabricated stats)
    for acc_id, platform, name, handle, url in [
        ("soc_facebook_sabei", "facebook", "Sabei Real Estate Facebook Page", "sabei.realestate1", "https://www.facebook.com/sabei.realestate1"),
        ("soc_tiktok_sabei", "tiktok", "Sabei Real Estate TikTok", "@sabei2017", "https://www.tiktok.com/@sabei2017"),
    ]:
        db.execute(
            """
            INSERT OR IGNORE INTO social_accounts (
                id, platform, account_name, handle, profile_url, connection_status,
                granted_scopes_json, follower_count, follower_count_source, metadata_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                acc_id, platform, name, handle, url, "not_configured", "[]", None, "unverified_historical",
                json.dumps({"historical_owner_estimate": 60000 if platform == "facebook" else None}, ensure_ascii=False),
                now, now,
            ),
        )

    # 5. Integration Configurations (Honest default state)
    for pkey, dname, perms in [
        ("facebook_graph", "Facebook Graph API (Official Meta)", ["pages_show_list", "pages_read_engagement", "read_insights"]),
        ("tiktok_display", "TikTok Display API v2 (Official)", ["user.info.basic", "video.list"]),
        ("gemini_api", "Google Gemini API (Optional, $0 Budget Default)", []),
        ("ollama_local", "Ollama Local LLM (Optional)", []),
    ]:
        db.execute(
            """
            INSERT OR IGNORE INTO integration_configurations (
                provider_key, display_name, status, config_json, permissions_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (pkey, dname, "not_configured", "{}", json.dumps(perms), now),
        )

    # 6. Default Application Settings (MCDA weights summing to 100%, similarity thresholds, $0 AI budget)
    if db.get_setting("mcda_weights") is None:
        db.set_setting("mcda_weights", {
            "historical_performance": 25.0,
            "current_relevance": 25.0,
            "content_originality": 15.0,
            "business_relevance": 15.0,
            "audience_interest": 10.0,
            "production_feasibility": 5.0,
            "content_freshness": 5.0,
        })
    if db.get_setting("similarity_thresholds") is None:
        db.set_setting("similarity_thresholds", {
            "high_similarity": 0.72,
            "moderate_similarity": 0.42,
            "low_similarity": 0.25,
            "cooldown_days": 45,
        })
    if db.get_setting("ai_cost_controls") is None:
        db.set_setting("ai_cost_controls", {
            "monthly_budget_usd": config.ai_monthly_budget_usd,
            "allow_paid_apis": False,
            "allow_google_flow": False,
            "direct_image_api_enabled": False,
        })

    # 7. Verified Official Knowledge Base Entries (from https://sabei-real-estate.ai.studio/)
    _seed_verified_knowledge(db, now)

    # 8. Burmese Tutorial Academy (9 practical Burmese tutorials; strictly NO Google Flow, NO CapCut)
    _seed_burmese_tutorials(db, now)

    # 9. Default Reputable Myanmar Research Sources (metadata only; articles fetched/entered with verification)
    for src_id, name, pub, url, stype, juris in [
        ("src_sabei_web", "Sabei Real Estate Official Website", "Sabei Real Estate & Legal", OFFICIAL_WEBSITE_URL, "company_research", "Yangon Region"),
        ("src_ird_mm", "Internal Revenue Department (Myanmar)", "Ministry of Planning and Finance", "https://www.ird.gov.mm/", "official_tax", "Myanmar"),
        ("src_ycdc_mm", "Yangon City Development Committee (YCDC)", "YCDC", "https://www.ycdc.gov.mm/", "official_government", "Yangon Region"),
    ]:
        db.execute(
            """
            INSERT OR IGNORE INTO research_sources (id, name, publisher, base_url, source_type, jurisdiction, is_enabled, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (src_id, name, pub, url, stype, juris, now),
        )


def _seed_verified_knowledge(db: DatabaseManager, now: str) -> None:
    if db.fetch_one("SELECT id FROM knowledge_entries LIMIT 1"):
        return
    entries = [
        (
            "kb_company_intro", "company_history",
            "စံပယ်အိမ်ခြံမြေနှင့် ဥပဒေကုမ္ပဏီ မိတ်ဆက်နှင့် သမိုင်းကြောင်း",
            "Sabei Real Estate & Legal — Company Profile",
            "စံပယ်အိမ်ခြံမြေသည် ၂၀၁၇ ခုနှစ်မှစတင်၍ ရန်ကုန်မြို့၊ ဒဂုံမြို့သစ် (မြောက်ပိုင်း) မြို့နယ်တွင် အခြေစိုက်ပြီး အိမ်ခြံမြေ ရောင်းဝယ်ငှား ဝန်ဆောင်မှုများနှင့် အိမ်ခြံမြေဆိုင်ရာ ဥပဒေအကြံပေး ဝန်ဆောင်မှုများကို တစ်နေရာတည်းတွင် ပွင့်လင်းမြင်သာစွာ ဆောင်ရွက်ပေးနေသော ကုမ္ပဏီဖြစ်ပါသည်။",
            "Established in 2017 in North Dagon Township, Yangon, providing integrated real estate brokerage and property legal consultancy.",
            ["စံပယ်", "ကုမ္ပဏီ", "မြောက်ဒဂုံ", "သမိုင်းကြောင်း"],
            "Sabei Official Website", OFFICIAL_WEBSITE_URL, "verified", OFFICIAL_RETRIEVED_AT, 0, 1,
        ),
        (
            "kb_contact_official", "approved_contact",
            "စံပယ် တရားဝင် ဆက်သွယ်ရန် ဖုန်းနံပါတ်များနှင့် ရုံးခန်းလိပ်စာ",
            "Official Sabei Contact Details & Office Address",
            "Hotline (အမြန်ဆက်သွယ်ရန်): 09 5032315\nအိမ်ခြံမြေဌာန (၁): 09 76 5032315\nဥပဒေအကြံပေးဌာန: 09 88 5032315\nအိမ်ခြံမြေဌာန (၂): 09 95 5032315\nMessenger: https://m.me/sabei.realestate1\nFacebook: https://www.facebook.com/sabei.realestate1\nTikTok: https://www.tiktok.com/@sabei2017\nရုံးခန်းလိပ်စာ: အမှတ် (၇၂၇)၊ ပြည်ထောင်စုလမ်းမကြီး၊ (၃၇) ရပ်ကွက်၊ ဒဂုံမြို့သစ် (မြောက်ပိုင်း) မြို့နယ်၊ ရန်ကုန်မြို့။",
            "Hotline: 09 5032315 | Legal Dept: 09 88 5032315 | No. 727, Pyidaungsu Main Road, Ward 37, North Dagon Township, Yangon.",
            ["ဖုန်းနံပါတ်", "လိပ်စာ", "ဆက်သွယ်ရန်", "Hotline"],
            "Sabei Official Website (/contact)", OFFICIAL_WEBSITE_URL + "contact", "verified", OFFICIAL_RETRIEVED_AT, 0, 1,
        ),
        (
            "kb_services_all", "services",
            "စံပယ်၏ တရားဝင် ဝန်ဆောင်မှု (၆) မျိုး",
            "Six Official Sabei Services",
            "၁။ အိမ်ခြံမြေ အကျိုးဆောင် ဝန်ဆောင်မှု\n၂။ ပိုင်ဆိုင်မှုနှင့် စာရွက်စာတမ်း စစ်ဆေးခြင်း (ဘိုးဘွားပိုင်၊ ဂရန်မြေ၊ ပါမစ်/စလစ်မြေ၊ တိုက်ခန်း)\n၃။ အိမ်ခြံမြေဆိုင်ရာ ဥပဒေအကြံပေး ဝန်ဆောင်မှု (ရောင်းဝယ်၊ ပေးကမ်း၊ အမွေဆက်ခံ၊ SP/GP)\n၄။ အိမ်ခြံမြေ အခွန်နှင့် တန်ဖိုးသတ်မှတ်မှုဆိုင်ရာ အကြံပေးခြင်း\n၅။ စာချုပ်ချုပ်ဆိုခြင်းနှင့် မှတ်ပုံတင်ခြင်းဆိုင်ရာ ဝန်ဆောင်မှု\n၆။ အိမ်ခြံမြေ ရောင်းဝယ်မှုဆိုင်ရာ အကြံပေး ဝန်ဆောင်မှု",
            "Brokerage, Ownership & Document Verification, Legal Consultancy, Tax & Valuation Advisory, Contract & Registration Assistance, Transaction Consultancy.",
            ["ဝန်ဆောင်မှု", "စာရွက်စာတမ်း", "ဥပဒေ", "အခွန်", "စာချုပ်"],
            "Sabei Official Website (/services)", OFFICIAL_WEBSITE_URL + "services", "verified", OFFICIAL_RETRIEVED_AT, 0, 1,
        ),
        (
            "kb_legal_terminology", "approved_legal_terminology",
            "မှန်ကန်သော မြန်မာအိမ်ခြံမြေ ဥပဒေအသုံးအနှုန်းများ (ဂရန် စသည်)",
            "Approved Burmese Real Estate Legal Terminology",
            "• မြေငှားစာချုပ် (Grant Land) ကို အမြဲတမ်း 'ဂရန်' ဟုသာ မှန်ကန်စွာ စာလုံးပေါင်းရမည်။\n• မြေအမျိုးအစားများ — ဘိုးဘွားပိုင်မြေ၊ ဂရန်မြေ၊ ပါမစ်မြေ / စလစ်မြေ၊ တိုက်ခန်း (BCC နှင့် ဆက်စပ်စာချုပ်)။\n• ကိုယ်စားလှယ်လွှဲစာ — အထူးကိုယ်စားလှယ်လွှဲစာ (SP) နှင့် အထွေထွေကိုယ်စားလှယ်လွှဲစာ (GP)။\n• သတိပြုရန် — အခွန်နှုန်းထားများ၊ စံနှုန်းတန်ဖိုးများနှင့် ဌာနဆိုင်ရာ လုပ်ထုံးလုပ်နည်းများသည် အချိန်နှင့်အမျှ ပြောင်းလဲနိုင်သဖြင့် တရားဝင် ထုတ်ပြန်ချက်အသစ်ဖြင့် စိစစ်ပြီးမှသာ ဖော်ပြရမည်။",
            "Always spell Grant Land correctly as ဂရန်. Never state static tax rates or regulatory deadlines without fresh verification.",
            ["ဂရန်", "ဘိုးဘွားပိုင်", "ပါမစ်", "SP", "GP", "ဥပဒေအသုံးအနှုန်း"],
            "Sabei Official Website & Master Instruction Section 30", OFFICIAL_WEBSITE_URL, "verified", OFFICIAL_RETRIEVED_AT, 0, 1,
        ),
        (
            "kb_writing_style", "preferred_writing_style",
            "စံပယ်၏ စာရေးသားမှု စတိုင်နှင့် တားမြစ်ချက်များ",
            "Preferred Writing Style & Prohibited Content",
            "• ယုံကြည်စိတ်ချရပြီး နွေးထွေးသော မြန်မာစကားပြေကို အသုံးပြုပါ။\n• အင်္ဂလိပ်နည်းပညာစကားလုံး မလိုအပ်ဘဲ မရောပါနှင့်။\n• အီမိုဂျီ (Emoji) များကို အလွန်အကျွံ မသုံးပါနှင့်။\n• တားမြစ်ချက်များ — ဖောက်သည် သုံးသပ်ချက်အတု မဖန်တီးရ၊ မသေချာသော အခွန်နှုန်းထားနှင့် ဥပဒေအချက်အလက် မထည့်ရ၊ ပိုင်ရှင်မခွင့်ပြုဘဲ အိမ်ခြံမြေအရောင်းစာရင်း အလိုအလျောက် မတင်ရ၊ ပိုင်ဆိုင်မှုဓာတ်ပုံများမှ အပျက်အစီးများကို လှည့်ဖြားဖျောက်ဖျက်ခြင်း မပြုရ။",
            "Warm, trustworthy natural Burmese. No fabricated testimonials, no unverified legal/tax claims, no deceptive property photo alterations.",
            ["စာရေးသားမှု", "တားမြစ်ချက်", "Brand Voice"],
            "Master Instruction Sections 24, 30, 47", OFFICIAL_WEBSITE_URL, "verified", OFFICIAL_RETRIEVED_AT, 0, 1,
        ),
        (
            "kb_marketing_strategy", "marketing_strategy",
            "စံပယ်၏ အကြောင်းအရာ မဟာဗျူဟာ (ပညာပေးနှင့် ယုံကြည်မှုတည်ဆောက်ရေး)",
            "Content Marketing Strategy",
            "စံပယ်သည် လက်ရှိဈေးကွက်အခြေအနေတွင် အိမ်ခြံမြေ ပညာပေးခြင်း၊ ပိုင်ဆိုင်မှု စာရွက်စာတမ်း အသိပညာ၊ ဥပဒေအကြံပေးခြင်း၊ အလိမ်အညာ ကာကွယ်ရေးနှင့် ဖောက်သည်များ၏ ရေရှည်ယုံကြည်မှု တည်ဆောက်ခြင်းကို အဓိကဦးစားပေးပါသည်။ တစ်ပတ်လျှင် အရည်အသွေးမီ ပို့စ် (၄) ခုကို ပုံမှန်အကြံပြုထားပြီး ပိုင်ရှင်မှ အချိန်မရွေး ပြောင်းလဲသတ်မှတ်နိုင်ပါသည်။",
            "Focus on real estate education, document awareness, scam prevention, legal consultation awareness, and long-term trust (default 4 quality posts/week).",
            ["မဟာဗျူဟာ", "ပညာပေး", "ယုံကြည်မှု"],
            "Master Instruction Sections 2 & 14", OFFICIAL_WEBSITE_URL, "verified", OFFICIAL_RETRIEVED_AT, 0, 1,
        ),
    ]
    for row in entries:
        db.execute(
            """
            INSERT INTO knowledge_entries (
                id, category, title_my, title_en, content_my, content_en, tags_json,
                source_name, source_url, verification_status, verified_at,
                is_confidential, allow_external_ai, version, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                row[0], row[1], row[2], row[3], row[4], row[5],
                json.dumps(row[6], ensure_ascii=False),
                row[7], row[8], row[9], row[10], row[11], row[12], now, now,
            ),
        )


def _seed_burmese_tutorials(db: DatabaseManager, now: str) -> None:
    """Seed 9 practical Burmese tutorials (STRICTLY excluding Google Flow and CapCut)."""
    if db.fetch_one("SELECT id FROM tutorials LIMIT 1"):
        return
    tutorials_spec = [
        {
            "slug": "sabei-studio",
            "tool_name": "Sabei Studio",
            "title_my": "Sabei Studio နေ့စဉ် အသုံးပြုနည်း လမ်းညွှန်",
            "intro_my": "မနက်တိုင်း Sabei Studio ကို ဖွင့်ပြီး ဘာတင်ရမလဲ၊ ဘယ်အချိန်တင်ရမလဲ၊ ပုံမှာ စံပယ်အမှတ်တံဆိပ် ဘယ်လိုထည့်မလဲဆိုတာ ၅ မိနစ်အတွင်း လုပ်ဆောင်နိုင်ပါတယ်။",
            "use_cases_my": "နေ့စဉ်ပို့စ် အကြံပြုချက်ကြည့်ရန်၊ ယခင်တင်ခဲ့ဖူးသော ပို့စ်များနှင့် နှိုင်းယှဉ်ရန်၊ စာပြင်ရန်၊ ပုံပေါ် စံပယ်တံဆိပ် အလိုအလျောက်ထည့်ရန်နှင့် ပြက္ခဒိန်စီစဉ်ရန်။",
            "limitations_my": "Sabei Studio သည် ပိုင်ရှင်အတည်ပြုချက်မပါဘဲ Facebook သို့မဟုတ် TikTok သို့ အလိုအလျောက် မတင်ပါ။",
            "common_errors_my": "ဥပဒေဆိုင်ရာ အချက်အလက်ပါနေလျှင် အတည်ပြုခလုတ် ပိတ်နေတတ်ပါသည်။",
            "troubleshooting_my": "ဥပဒေအချက်အလက် စိစစ်အတည်ပြုခြင်း ခလုတ်ကို အရင်နှိပ်ပြီးမှ ပို့စ်အတည်ပြုပါ။",
            "expected_result_my": "စံပယ်တံဆိပ်ပါပြီး အတည်ပြုထားသော ပုံနှင့် စာသားအစုံကို ကူးယူ၍ တင်ရန် အသင့်ဖြစ်သွားပါမည်။",
            "official_url": "https://sabei-real-estate.ai.studio/",
            "prompts": ["ဒီနေ့ ဘာတင်ရမလဲ။", "ဒီအကြောင်းအရာ တင်ဖူးလား။"],
            "steps": [
                ("ပင်မစာမျက်နှာတွင် ဒီနေ့အကြံပြုချက် ကြည့်ပါ", "စနစ်ထဲဝင်လိုက်သည်နှင့် ဒီနေ့တင်သင့်သော အကြောင်းအရာနှင့် အချိန်ကို အပေါ်ဆုံးတွင် မြင်ရပါမည်။", "ဥပမာ — 'ဂရန်မြေ ဝယ်ယူရာတွင် စစ်ဆေးသင့်သည့် အချက် (၃) ချက်'", "ပုံစံပြလမ်းညွှန် — ပင်မစာမျက်နှာ၏ အပေါ်ဆုံးကတ်"),
                ("ယခင်တင်ဖူးသော ပို့စ်နှင့် နှိုင်းယှဉ်စစ်ဆေးပါ", "'အကြောင်းအရာ ပြင်ဆင်ရန်' ကိုနှိပ်ပြီး ညာဘက်ရှိ 'ယခင်တင်ဖူးသော အလားတူပို့စ်များ' ကို ကြည့်ပါ။", "အကြောင်းအရာတူနေလျှင် 'ရှုထောင့်အသစ်ဖြင့် ပြန်ရေးမည်' ကို ရွေးနိုင်ပါသည်။", "ပုံစံပြလမ်းညွှန် — ဘေးချင်းယှဉ် နှိုင်းယှဉ်ကွက်"),
                ("ပုံတင်ပြီး စံပယ်တံဆိပ် အလိုအလျောက် ထည့်ပါ", "'ဓာတ်ပုံနှင့် ဗီဒီယို' ကဏ္ဍတွင် ပုံတင်ပြီး 'စံပယ်အမှတ်တံဆိပ် ထည့်ရန်' ကို နှိပ်ပါ။", "တံဆိပ်အရွယ်အစားနှင့် နေရာကို စိတ်ကြိုက် ရွှေ့နိုင်ပါသည်။", "ပုံစံပြလမ်းညွှန် — မူရင်းနှင့် ပြင်ပြီးပုံ နှိုင်းယှဉ်ဘား"),
                ("အတည်ပြုပြီး စာသားကူးယူ၍ တင်ပါ", "အားလုံးစိတ်ကျေနပ်လျှင် 'အတည်ပြုမည်' ကိုနှိပ်ပါ။ ထို့နောက် 'စာသားကူးယူရန်' နှင့် 'ပုံဒေါင်းလုဒ်ဆွဲရန်' ကိုသုံးပြီး Facebook/TikTok တွင် တင်ပါ။", "တင်ပြီးပါက 'တင်ပြီးကြောင်း မှတ်တမ်းတင်ရန်' ကို နှိပ်ထားပါ။", "ပုံစံပြလမ်းညွှန် — နောက်ဆုံးစစ်ဆေးမှု စာမျက်နှာ"),
            ],
        },
        {
            "slug": "chatgpt",
            "tool_name": "ChatGPT",
            "title_my": "ChatGPT ဖြင့် အိမ်ခြံမြေစာသားနှင့် ပုံပြင်ဆင်နည်း",
            "intro_my": "ChatGPT ကို အသုံးပြု၍ မြန်မာဘာသာ ပညာပေးစာတိုများ ရေးသားခြင်းနှင့် ပိုစတာပုံများ အရည်အသွေးမြှင့်တင်ခြင်းကို အလွယ်တကူ လုပ်ဆောင်နိုင်ပါသည်။",
            "use_cases_my": "Facebook ပညာပေးစာသား ရေးသားခြင်း၊ TikTok ဗီဒီယို ပြောစာရေးခြင်း၊ စာသားအမှားပြင်ခြင်းနှင့် ကြော်ငြာပုံ ကြည်လင်အောင် ပြင်ခြင်း။",
            "limitations_my": "အခမဲ့ (Free) အပိုင်းတွင် နေ့စဉ်မေးခွန်းနှင့် ပုံဖန်တီးနိုင်မှု ကန့်သတ်ချက်ရှိပြီး Plus/Pro သည် အခပေးဖြစ်ပါသည်။ အပိုငွေပေးချေခြင်း သို့မဟုတ် Upgrade ဖွင့်ခြင်း မပြုလုပ်ပါနှင့်။ ဥပဒေနှင့် အခွန်နှုန်းထားများကို ChatGPT ၏ အဖြေအတိုင်း မစစ်ဆေးဘဲ မတင်ရပါ။",
            "common_errors_my": "မြန်မာစာ အသုံးအနှုန်း တောင့်တင်းနေခြင်း သို့မဟုတ် အိမ်ပုံမှ အပျက်အစီးများကို ပြောင်းလဲပစ်ခြင်း။",
            "troubleshooting_my": "Sabei Studio ၏ 'AI ညွှန်ကြားချက် ဖန်တီးရန်' မှ ကူးယူထားသော ညွှန်ကြားချက်ကို အသုံးပြုပါ။",
            "expected_result_my": "စံပယ်၏ ဟန်နှင့် ကိုက်ညီသော သဘာဝကျသည့် မြန်မာစာသား သို့မဟုတ် ပိုမိုကြည်လင်သော ပုံ ရရှိပါမည်။",
            "official_url": "https://chatgpt.com/",
            "prompts": ["Sabei Studio မှ ပြင်ဆင်ပေးသော ChatGPT ညွှန်ကြားချက်ကို ကူးယူပြီး စာရိုက်ကွက်တွင် Paste ချပါ။"],
            "steps": [
                ("Sabei Studio မှ ညွှန်ကြားချက်ကို ကူးယူပါ", "'အကြောင်းအရာများ' > 'AI ညွှန်ကြားချက်' တွင် ခေါင်းစဉ်ရွေးပြီး 'ကူးယူရန်' ကို နှိပ်ပါ။", "ကိုယ်တိုင် အင်္ဂလိပ်လို စဉ်းစားရေးစရာ မလိုပါ။", "ပုံစံပြလမ်းညွှန် — ညွှန်ကြားချက် ကူးယူခလုတ်"),
                ("ChatGPT ဝဘ်ဆိုက်ကို ဖွင့်ပါ", "chatgpt.com သို့ ဝင်ရောက်ပြီး အောက်ခြေစာရိုက်ကွက်တွင် Paste ချ၍ ပို့ပါ။", "ပုံပြင်မည်ဆိုပါက + သင်္ကေတမှ ပုံကို အရင်တွဲတင်ပါ။", "ပုံစံပြလမ်းညွှန် — ChatGPT စာရိုက်ကွက်"),
                ("ရလာသော စာသားကို Sabei Studio သို့ ပြန်ကူးထည့်ပါ", "ရလာသော မြန်မာစာကို Sabei Studio စာတည်းဖြတ်ကွက်သို့ ပြန်ထည့်ပြီး ဥပဒေအချက်အလက်နှင့် ဖုန်းနံပါတ်များကို စစ်ဆေးပါ။", "စံပယ်ဖုန်းနံပါတ် 09 5032315 မှန်ကန်ကြောင်း အမြဲစစ်ပါ။", "ပုံစံပြလမ်းညွှန် — စာတည်းဖြတ်ကွက်"),
            ],
        },
        {
            "slug": "gemini",
            "tool_name": "Gemini",
            "title_my": "Google Gemini ဖြင့် မြန်မာစာရေးသားခြင်းနှင့် ပုံပြင်ဆင်နည်း",
            "intro_my": "Google Gemini သည် မြန်မာဘာသာ နားလည်မှု ကောင်းမွန်ပြီး စာသားပြန်လည်ပြင်ဆင်ခြင်း၊ အကျဉ်းချုပ်ခြင်းနှင့် ပုံကြည်လင်အောင် ပြင်ဆင်ခြင်းတို့အတွက် အသုံးဝင်ပါသည်။",
            "use_cases_my": "မြန်မာပညာပေးစာ ရေးသားခြင်း၊ ရှည်လျားသော သတင်းကို အကျဉ်းချုပ်ခြင်းနှင့် စာသားကို ဖတ်ရလွယ်အောင် ပြန်ပြင်ခြင်း။",
            "limitations_my": "အခမဲ့ (Free) ဗားရှင်းဖြင့် စာရေး/ပုံပြင်နိုင်ပြီး Gemini Advanced/Pro သည် အခပေးဖြစ်ပါသည်။ အပိုငွေပေးချေခြင်း သို့မဟုတ် အခပေးအစီအစဉ် မဖွင့်ပါနှင့်။ နောက်ဆုံးရ မြန်မာအခွန်ဥပဒေ အပြောင်းအလဲများကို တရားဝင်စာဖြင့် အမြဲတိုက်ဆိုင်စစ်ဆေးပါ။",
            "common_errors_my": "တစ်ခါတစ်ရံ အင်္ဂလိပ်စကားလုံးများ ညှပ်ပါလာတတ်ပါသည်။",
            "troubleshooting_my": "'အင်္ဂလိပ်စကားလုံးမရောဘဲ သဘာဝကျသော မြန်မာစကားပြေဖြင့် ပြန်ရေးပေးပါ' ဟု ဆက်ပြောပါ။",
            "expected_result_my": "ဖတ်ရှုရလွယ်ကူပြီး ယုံကြည်စိတ်ချရသော မြန်မာစာသား ရရှိပါမည်။",
            "official_url": "https://gemini.google.com/",
            "prompts": ["အောက်ပါ အိမ်ခြံမြေ အကြောင်းအရာကို စံပယ်အိမ်ခြံမြေ Facebook စာမျက်နှာအတွက် နွေးထွေးပြီး နားလည်လွယ်သော မြန်မာစာဖြင့် ရေးပေးပါ။"],
            "steps": [
                ("Gemini ဝဘ်ဆိုက်ကို ဖွင့်ပါ", "gemini.google.com သို့ Google အကောင့်ဖြင့် ဝင်ရောက်ပါ။", "ဖုန်းတွင် Gemini အက်ပ်ဖြင့်လည်း သုံးနိုင်ပါသည်။", "ပုံစံပြလမ်းညွှန် — Gemini ပင်မမျက်နှာပြင်"),
                ("Sabei Studio မှ ပြင်ဆင်ထားသော ညွှန်ကြားချက်ကို ထည့်ပါ", "ကူးယူထားသော ညွှန်ကြားချက်ကို Paste ချ၍ ပို့ပါ။", "ပုံပြင်မည်ဆိုပါက + ခလုတ်မှ ဓာတ်ပုံကို ထည့်ပေးပါ။", "ပုံစံပြလမ်းညွှန် — Gemini ညွှန်ကြားချက်ကွက်"),
                ("စစ်ဆေးပြီး Sabei Studio တွင် သိမ်းဆည်းပါ", "ရလာသော စာသားကို Sabei Studio တွင် ထည့်သွင်းပြီး ဥပဒေစိစစ်မှု ပြုလုပ်ပါ။", "အိမ်ခြံမြေပုံ ပြင်ထားပါက မူရင်းအခြေအနေ မပျက်စီးကြောင်း စစ်ဆေးပါ။", "ပုံစံပြလမ်းညွှန် — မူရင်းနှင့် နှိုင်းယှဉ်စစ်ဆေးခြင်း"),
            ],
        },
        {
            "slug": "google-ai-studio",
            "tool_name": "Google AI Studio",
            "title_my": "Google AI Studio ဖြင့် စာသားနှင့် အသံ (Voice) ပြင်ဆင်နည်း",
            "intro_my": "Google AI Studio သည် ဗီဒီယိုနောက်ခံအသံ စမ်းသပ်ခြင်းနှင့် ရှည်လျားသော စာရွက်စာတမ်းများကို အကျဉ်းချုပ်ရန် အသုံးဝင်သော Google ၏ တရားဝင် ကိရိယာဖြစ်ပါသည်။",
            "use_cases_my": "TikTok ဗီဒီယိုအတွက် အသံဖတ်စမ်းသပ်ခြင်း (ရရှိနိုင်သည့်နေရာတွင်) နှင့် စာရွက်စာတမ်း အကျဉ်းချုပ်ခြင်း။",
            "limitations_my": "အခမဲ့ (Free) အပိုင်းကိုသာ အသုံးပြုပါ — ငွေပေးချေကတ် (Billing) ထည့်ခြင်း သို့မဟုတ် အခပေး API ဖွင့်ခြင်း မပြုလုပ်ပါနှင့်။ ဖောက်သည်များ၏ လျှို့ဝှက်ပိုင်ဆိုင်မှု စာရွက်စာတမ်းများကို မတင်ရပါ။",
            "common_errors_my": "အသံထွက် မြန်မာစာလုံးအချို့ လွဲမှားဖတ်မိခြင်း။",
            "troubleshooting_my": "စာကြောင်းတိုတိုများ ခွဲရေးပြီး ပုဒ်မ (။) များကို ရှင်းလင်းစွာ ထည့်ပါ။",
            "expected_result_my": "ဗီဒီယိုအတွက် ရှင်းလင်းသော စာသား သို့မဟုတ် အသံဖိုင် နမူနာ ရရှိပါမည်။",
            "official_url": "https://aistudio.google.com/",
            "prompts": ["အောက်ပါ TikTok ဗီဒီယိုပြောစာကို စက္ကန့် ၄၅ အတွင်း ဖတ်နိုင်အောင် တိုတိုရှင်းရှင်း ပြန်စီပေးပါ။"],
            "steps": [
                ("aistudio.google.com သို့ ဝင်ရောက်ပါ", "Google အကောင့်ဖြင့် ဝင်ရောက်ပြီး 'Create Prompt' သို့မဟုတ် Voice/Speech ကဏ္ဍကို ရွေးပါ။", "ငွေပေးချေကတ် ထည့်ရန် မလိုဘဲ အခမဲ့အပိုင်းကိုသာ အသုံးပြုပါ။", "ပုံစံပြလမ်းညွှန် — Google AI Studio"),
                ("လျှို့ဝှက်အချက်အလက် မပါသော စာသားကိုသာ ထည့်ပါ", "ဖောက်သည်အမည်၊ မှတ်ပုံတင်၊ မြေကွက်အမှတ် အစစ်များကို ဖယ်ထုတ်ပြီး ပညာပေးစာသားကိုသာ ထည့်ပါ။", "ဥပမာ — ယေဘုယျ ဂရန်မြေ စစ်ဆေးနည်း", "ပုံစံပြလမ်းညွှန် — ကိုယ်ရေးလုံခြုံမှု စစ်ဆေးချက်"),
                ("ရလဒ်ကို ဒေါင်းလုဒ်ဆွဲ၍ စံပယ်ဗီဒီယိုတွင် အသုံးပြုပါ", "အသံထွက်ကို နားထောင်စစ်ဆေးပြီးမှ ဗီဒီယိုတွင် ထည့်သွင်းပါ။", "အသံမသဘာဝလျှင် မိမိကိုယ်တိုင် အသံသွင်းခြင်းက ပိုမိုယုံကြည်မှု ရရှိစေပါသည်။", "ပုံစံပြလမ်းညွှန် — ဒေါင်းလုဒ်ခလုတ်"),
            ],
        },
        {
            "slug": "nolang",
            "tool_name": "NoLang",
            "title_my": "NoLang ဖြင့် ပညာပေး ဗီဒီယိုတို ဖန်တီးနည်း",
            "intro_my": "NoLang သည် စာသားမှ ပညာပေးဗီဒီယိုတိုများ အမြန်ဖန်တီးနိုင်သော ဝဘ်ဆိုက်ဖြစ်ပြီး အချိန်မရှိသည့်နေ့များတွင် ဗဟုသုတဗီဒီယို ပြင်ဆင်ရန် အထောက်အကူပြုပါသည်။",
            "use_cases_my": "အိမ်ခြံမြေ ဗဟုသုတ အချက်တိုများကို ပုံနှင့် စာတန်းထိုးပါသော ဗီဒီယိုတိုအဖြစ် ပြောင်းလဲခြင်း။",
            "limitations_my": "အခမဲ့ (Free) အကောင့်တွင် လစဉ်ဗီဒီယိုအရေအတွက် ကန့်သတ်ချက်ရှိပြီး Pro/Credit ဝယ်ယူခြင်းသည် အခပေးဖြစ်ပါသည်။ Credit ဝယ်ယူခြင်း သို့မဟုတ် Upgrade ဖွင့်ခြင်း မပြုလုပ်ပါနှင့်။ မြန်မာဖောင့်နှင့် အသံထွက်ကို အမြဲစစ်ဆေးရပါမည်။",
            "common_errors_my": "မြန်မာစာလုံး ပြတ်တောက်နေခြင်း သို့မဟုတ် ပုံနှင့် အကြောင်းအရာ မကိုက်ညီခြင်း။",
            "troubleshooting_my": "စာကြောင်းတစ်ကြောင်းလျှင် စကားလုံးတိုတိုသာ ထည့်ပြီး Sabei Studio တွင် စံပယ်အမှတ်တံဆိပ် ထပ်ထည့်ပါ။",
            "expected_result_my": "TikTok နှင့် Facebook Reels တွင် တင်နိုင်သော ပညာပေးဗီဒီယိုတိုတစ်ခု ရရှိပါမည်။",
            "official_url": "https://no-lang.com/",
            "prompts": ["Sabei Studio ၏ NoLang ညွှန်ကြားချက်ကို ကူးယူအသုံးပြုပါ။"],
            "steps": [
                ("Sabei Studio တွင် ဗီဒီယိုစာသား ပြင်ဆင်ပါ", "စက္ကန့် ၃၀ မှ ၆၀ စာ ပညာပေးအချက် (၃) ချက်ကို ရေးသားပါ။", "ဥပမာ — 'စရန်မချမီ စစ်ဆေးရမည့် (၃) ချက်'", "ပုံစံပြလမ်းညွှန် — ဗီဒီယိုပြောစာကွက်"),
                ("NoLang တွင် ဗီဒီယိုအရွယ်အစား (9:16 ဒေါင်လိုက်) ရွေးပါ", "TikTok/Reels အတွက် ဒေါင်လိုက်ပုံစံကို ရွေးပြီး စာသားကို ထည့်ပါ။", "အခမဲ့အကောင့် ကန့်သတ်ချက်ကို ကြိုတင်စစ်ဆေးပါ။", "ပုံစံပြလမ်းညွှန် — 9:16 ဗီဒီယိုရွေးချယ်မှု"),
                ("ဒေါင်းလုဒ်ဆွဲပြီး Sabei Studio ဖြင့် စံပယ်တံဆိပ် ထည့်ပါ", "ရလာသော ဗီဒီယိုကို Sabei Studio 'ဓာတ်ပုံနှင့် ဗီဒီယို' တွင် တင်ပြီး စံပယ်တံဆိပ်ထည့်၍ စစ်ဆေးပါ။", "တင်မည်မပြုမီ စာတန်းထိုး မှန်ကန်မှုကို အစအဆုံး ကြည့်ရှုပါ။", "ပုံစံပြလမ်းညွှန် — ဗီဒီယို တံဆိပ်ထည့်ခြင်း"),
            ],
        },
        {
            "slug": "canva",
            "tool_name": "Canva",
            "title_my": "Canva ဖြင့် စံပယ် ပညာပေးပိုစတာနှင့် ပုံတွဲ (Carousel) လုပ်နည်း",
            "intro_my": "Canva ကိုသုံး၍ စံပယ်၏ အစိမ်းရင့်ရောင် (#14532D) နှင့် ရွှေနုရောင် (#D4B483) ဒီဇိုင်းပုံစံအတိုင်း သပ်ရပ်သော ပညာပေးပိုစတာများ ဖန်တီးနိုင်ပါသည်။",
            "use_cases_my": "Facebook ပညာပေးပိုစတာ၊ အချက်အလက် ပုံပြ (Infographic) နှင့် ပုံတွဲ (Carousel) များ ဖန်တီးခြင်း။",
            "limitations_my": "အခမဲ့ (Free) ဒီဇိုင်းများကိုသာ ရွေးချယ်အသုံးပြုပါ — Pro သရဖူပုံပါသော ဒီဇိုင်းများနှင့် Pro Trial များသည် အခကြေးငွေ ကျသင့်နိုင်သဖြင့် ငွေပေးချေကတ် မထည့်ပါနှင့်၊ Upgrade မဖွင့်ပါနှင့်။",
            "common_errors_my": "မြန်မာဖောင့် မမှန်ဘဲ စာလုံးပျက်နေခြင်း။",
            "troubleshooting_my": "Canva ဖောင့်ရှာဖွေကွက်တွင် 'Noto Sans Myanmar' သို့မဟုတ် 'Padauk' ကို ရွေးချယ်အသုံးပြုပါ။",
            "expected_result_my": "ဖတ်ရှုရရှင်းလင်းပြီး စံပယ်အရောင်နှင့် ကိုက်ညီသော ပိုစတာ PNG/JPG ဖိုင် ရရှိပါမည်။",
            "official_url": "https://www.canva.com/",
            "prompts": ["အရွယ်အစား: Facebook Post (1080x1350 သို့မဟုတ် 1080x1080) | အရောင်: #14532D, #F7F5F0, #D4B483 | ဖောင့်: Noto Sans Myanmar"],
            "steps": [
                ("အရွယ်အစား ရွေးချယ်ပါ", "Canva တွင် 'Create a design' နှိပ်ပြီး 1080 × 1350 px (Portrait) သို့မဟုတ် 1080 × 1080 px (Square) ကို ရွေးပါ။", "ဖုန်းတွင် ကြည့်သူများအတွက် 1080 × 1350 က ပိုမိုထင်ရှားပါသည်။", "ပုံစံပြလမ်းညွှန် — Canva အရွယ်အစား"),
                ("စံပယ်အရောင်နှင့် Noto Sans Myanmar ဖောင့်သုံးပါ", "နောက်ခံကို နို့နှစ်ရောင် (#F7F5F0) နှင့် ခေါင်းစဉ်ကို စံပယ်အစိမ်းရင့် (#14532D) ထားပြီး ဖောင့်ကို Noto Sans Myanmar ရွေးပါ။", "စာသားများကို တစ်ပုံတည်းတွင် ပြွတ်သိပ်မနေအောင် ထားပါ။", "ပုံစံပြလမ်းညွှန် — စံပယ်အရောင်ကုဒ်များ"),
                ("PNG ဖြင့် ဒေါင်းလုဒ်ဆွဲပြီး Sabei Studio တွင် စံပယ်တံဆိပ်ထည့်ပါ", "Share > Download > PNG ဖြင့် သိမ်းပြီး Sabei Studio တွင် တရားဝင် စံပယ်အမှတ်တံဆိပ် ထည့်နိုင်ပါသည်။", "တံဆိပ် နှစ်ထပ်မဖြစ်အောင် သတိပြုပါ။", "ပုံစံပြလမ်းညွှန် — PNG ဒေါင်းလုဒ်"),
            ],
        },
        {
            "slug": "meta-business-suite",
            "tool_name": "Meta Business Suite",
            "title_my": "Meta Business Suite ဖြင့် Facebook ပို့စ်တင်ခြင်းနှင့် အချိန်သတ်မှတ်နည်း",
            "intro_my": "Meta Business Suite သည် Facebook စာမျက်နှာတွင် ပို့စ်တင်ခြင်း၊ ကြိုတင်အချိန်သတ်မှတ် (Schedule) ခြင်းနှင့် စာရင်းအင်းဖိုင် ဒေါင်းလုဒ်ဆွဲခြင်းအတွက် Meta ၏ တရားဝင် ကိရိယာဖြစ်ပါသည်။",
            "use_cases_my": "Sabei Studio မှ အတည်ပြုပြီးသော ပို့စ်များကို Facebook တွင် တင်ခြင်း၊ အချိန်ကြိုသတ်မှတ်ခြင်းနှင့် Insights CSV/Excel ဒေါင်းလုဒ်ဆွဲခြင်း။",
            "limitations_my": "ပုံမှန်ပို့စ်တင်ခြင်းနှင့် Schedule လုပ်ခြင်းသည် အခမဲ့ဖြစ်ပါသည်။ အခပေးကြော်ငြာ (Boost Post / Ads) ခလုတ်ကို လုံးဝ မဖွင့်မိစေရန် အထူးသတိပြုပါ။",
            "common_errors_my": "အချိန်ဇုန် (Timezone) လွဲနေခြင်းကြောင့် ပို့စ်တင်ချိန် မှားသွားခြင်း။",
            "troubleshooting_my": "မြန်မာစံတော်ချိန် (Asia/Yangon, GMT+6:30) ဖြစ်ကြောင်း အမြဲစစ်ဆေးပါ။",
            "expected_result_my": "Facebook စာမျက်နှာတွင် ပို့စ်မှန်ကန်စွာ တင်ပြီး သို့မဟုတ် အချိန်သတ်မှတ်ပြီး ဖြစ်သွားပါမည်။",
            "official_url": "https://business.facebook.com/",
            "prompts": ["Insights > Content > Export Data (CSV) မှတစ်ဆင့် စာရင်းအင်းဖိုင် ဒေါင်းလုဒ်ဆွဲပြီး Sabei Studio သို့ တင်သွင်းနိုင်ပါသည်။"],
            "steps": [
                ("Meta Business Suite ကို ဖွင့်ပြီး Sabei Page ကို ရွေးပါ", "business.facebook.com သို့ ဝင်၍ ဘယ်ဘက်အပေါ်တွင် 'Sabei Real Estate' စာမျက်နှာဖြစ်ကြောင်း စစ်ဆေးပါ။", "ဖုန်းတွင် Meta Business Suite အက်ပ်ဖြင့်လည်း လုပ်နိုင်ပါသည်။", "ပုံစံပြလမ်းညွှန် — စာမျက်နှာ ရွေးချယ်မှု"),
                ("Create Post နှိပ်ပြီး ပုံနှင့် စာသားထည့်ပါ", "Sabei Studio မှ ဒေါင်းလုဒ်ဆွဲထားသော တံဆိပ်ပါပုံကို ထည့်ပြီး ကူးယူထားသော မြန်မာစာသားကို Paste ချပါ။", "Preview တွင် စာကြောင်းနှင့် ပုံအပြည့်အစုံ ပေါ်/မပေါ် စစ်ပါ။", "ပုံစံပြလမ်းညွှန် — Create Post"),
                ("Publish သို့မဟုတ် Schedule ကို ရွေးပါ", "ချက်ချင်းတင်လိုလျှင် Publish နှိပ်ပါ။ ကြိုတင်ချိန်လိုလျှင် 'Set date and time' ကိုဖွင့်ပြီး Sabei Studio အကြံပြုချိန်ကို ထည့်ပါ။", "ပြီးလျှင် Sabei Studio တွင် 'တင်ပြီးကြောင်း မှတ်တမ်းတင်ရန်' ကို နှိပ်ထားပါ။", "ပုံစံပြလမ်းညွှန် — Schedule ခလုတ်"),
                ("စာရင်းအင်း CSV ဒေါင်းလုဒ်ဆွဲပြီး Sabei Studio သို့ တင်သွင်းပါ", "Insights > Content > Export မှ CSV ဖိုင်ယူပြီး Sabei Studio 'စာရင်းအင်း' > 'ဒေတာတင်သွင်းရန်' တွင် ထည့်ပါ။", "ဤနည်းဖြင့် API မချိတ်ရသေးခင်ကတည်းက တိကျသော ခွဲခြမ်းစိတ်ဖြာမှု ရရှိနိုင်ပါသည်။", "ပုံစံပြလမ်းညွှန် — Export CSV"),
            ],
        },
        {
            "slug": "tiktok-studio",
            "tool_name": "TikTok Studio",
            "title_my": "TikTok Studio ဖြင့် ဗီဒီယိုတင်နည်းနှင့် စာရင်းအင်းကြည့်နည်း",
            "intro_my": "TikTok Studio သည် @sabei2017 အကောင့်သို့ ဗီဒီယိုတင်ခြင်း၊ မျက်နှာဖုံးပုံ (Cover) ရွေးခြင်းနှင့် ကြည့်ရှုမှုစာရင်းအင်းများ ဒေါင်းလုဒ်ဆွဲခြင်းအတွက် TikTok ၏ တရားဝင် ဝဘ်ဆိုက်ဖြစ်ပါသည်။",
            "use_cases_my": "စံပယ်တံဆိပ်ပါပြီး ဗီဒီယိုတင်ခြင်း၊ စာတန်းထိုး/Hashtag ထည့်ခြင်းနှင့် TikTok Analytics CSV ဒေါင်းလုဒ်ဆွဲခြင်း။",
            "limitations_my": "ပုံမှန်ဗီဒီယိုတင်ခြင်းနှင့် Analytics ကြည့်ရှုခြင်းသည် အခမဲ့ဖြစ်ပါသည်။ အခပေး Promote / Coins ဝယ်ယူခြင်းများကို မပြုလုပ်ပါနှင့်။ TikTok Studio Analytics မှ CSV တင်သွင်းခြင်းက ပိုမိုပြည့်စုံပါသည်။",
            "common_errors_my": "ဗီဒီယိုအောက်ခြေ စာတန်းများကို TikTok ခလုတ်များက ဖုံးသွားခြင်း။",
            "troubleshooting_my": "Sabei Studio ၏ TikTok 9:16 Safe Zone လမ်းညွှန်ဖြင့် တံဆိပ်နေရာကို အပေါ်ပိုင်းတွင် ထားပါ။",
            "expected_result_my": "@sabei2017 တွင် စနစ်ကျပြီး ကြည့်ရှုရလွယ်ကူသော ပညာပေးဗီဒီယို တင်ပြီးသွားပါမည်။",
            "official_url": "https://www.tiktok.com/tiktokstudio",
            "prompts": ["TikTok Studio > Analytics > Download Data (CSV) မှတစ်ဆင့် Sabei Studio သို့ တင်သွင်းပါ။"],
            "steps": [
                ("TikTok Studio သို့ @sabei2017 အကောင့်ဖြင့် ဝင်ပါ", "tiktok.com/tiktokstudio သို့ ဝင်ရောက်ပြီး 'Upload' ကို နှိပ်ပါ။", "ကွန်ပျူတာနှင့် ဖုန်း TikTok အက်ပ် နှစ်မျိုးလုံးမှ တင်နိုင်ပါသည်။", "ပုံစံပြလမ်းညွှန် — TikTok Studio Upload"),
                ("စံပယ်တံဆိပ်ပါ ဗီဒီယိုနှင့် စာသားထည့်ပါ", "Sabei Studio မှ ပြင်ထားသော ဗီဒီယိုကို ရွေးပြီး TikTok အတွက် ပြင်ထားသော စာသားနှင့် Hashtag များကို Paste ချပါ။", "မျက်နှာဖုံးပုံ (Edit cover) တွင် ခေါင်းစဉ်ရှင်းလင်းသော နေရာကို ရွေးပါ။", "ပုံစံပြလမ်းညွှန် — Caption နှင့် Cover"),
                ("တင်ပြီးနောက် Analytics ကို Sabei Studio သို့ တင်သွင်းပါ", "Post နှိပ်ပြီးနောက် ရက်အနည်းငယ်အကြာတွင် Analytics မှ CSV ဒေါင်းလုဒ်ဆွဲ၍ Sabei Studio သို့ တင်သွင်းပါ။", "ကြည့်ရှုမှုအများဆုံး အချိန်ကို Sabei Studio မှ အလိုအလျောက် တွက်ချက်ပေးပါမည်။", "ပုံစံပြလမ်းညွှန် — TikTok Analytics Export"),
            ],
        },
        {
            "slug": "sabei-website-updates",
            "tool_name": "Sabei Website",
            "title_my": "စံပယ် တရားဝင်ဝဘ်ဆိုက် (sabei-real-estate.ai.studio) နှင့် ချိတ်ဆက်အသုံးပြုနည်း",
            "intro_my": "Sabei Studio သည် စံပယ်၏ တရားဝင်ဝဘ်ဆိုက်ကို အလိုအလျောက် ပြောင်းလဲခြင်းမပြုဘဲ ဝဘ်ဆိုက်မှ အတည်ပြုပြီး အချက်အလက်များကို ဘေးကင်းစွာ ရယူအသုံးပြုပါသည်။",
            "use_cases_my": "ဝဘ်ဆိုက်ပေါ်ရှိ ဖုန်းနံပါတ်၊ ဝန်ဆောင်မှုနှင့် ကုမ္ပဏီအချက်အလက်များ ပြောင်းလဲသည့်အခါ Sabei Studio သို့ ပြန်လည်စစ်ဆေးတင်သွင်းခြင်း။",
            "limitations_my": "ဝဘ်ဆိုက်ကိုယ်တိုင်ကို တိုက်ရိုက်ပြင်ဆင်မည်ဆိုပါက သီးသန့်ခွင့်ပြုထားသော Google AI Studio / ဝဘ်ဆိုက်စီမံခန့်ခွဲမှု လုပ်ငန်းစဉ်ဖြင့်သာ ဆောင်ရွက်ရပါမည်။",
            "common_errors_my": "ဝဘ်ဆိုက်တွင် ဖုန်းနံပါတ်အသစ် ပြောင်းထားသော်လည်း ပို့စ်ဟောင်းထဲတွင် နံပါတ်အဟောင်း ကျန်နေခြင်း။",
            "troubleshooting_my": "Sabei Studio 'အသိပညာဘဏ်' > 'ဝဘ်ဆိုက်အချက်အလက် စစ်ဆေးတင်သွင်းရန်' ကိုနှိပ်ပြီး အပြောင်းအလဲများကို အတည်ပြုပါ။",
            "expected_result_my": "Sabei Studio နှင့် တရားဝင်ဝဘ်ဆိုက်ကြား ကုမ္ပဏီအချက်အလက်များ အမြဲကိုက်ညီနေပါမည်။",
            "official_url": OFFICIAL_WEBSITE_URL,
            "prompts": ["တရားဝင်ဝဘ်ဆိုက် လိပ်စာ — https://sabei-real-estate.ai.studio/"],
            "steps": [
                ("ဝဘ်ဆိုက်အချက်အလက် ပြောင်းလဲလိုလျှင် Thet သို့မဟုတ် ဝဘ်ဆိုက်စီမံခန့်ခွဲသူနှင့် ညှိနှိုင်းပါ", "Sabei Studio သည် သီးသန့်လုပ်ငန်းအတွင်းသုံး စနစ်ဖြစ်သဖြင့် အများပြည်သူသုံး ဝဘ်ဆိုက်ကို မထိခိုက်စေပါ။", "ဝဘ်ဆိုက်တွင် ဆောင်းပါးအသစ်ထည့်လိုလျှင် Sabei Studio တွင် အရင်အတည်ပြုပြီး စာသားကူးယူနိုင်ပါသည်။", "ပုံစံပြလမ်းညွှန် — သီးသန့်ခွဲခြားထားမှု"),
                ("ဝဘ်ဆိုက်အပြောင်းအလဲများကို Sabei Studio သို့ စစ်ဆေးတင်သွင်းပါ", "'အသိပညာဘဏ်' တွင် 'ဝဘ်ဆိုက်မှ အချက်အလက် စစ်ဆေးရန်' ကိုနှိပ်ပြီး အပြောင်းအလဲစာရင်းကို ကြည့်၍ အတည်ပြုမှသာ သိမ်းဆည်းပါ။", "ပိုင်ရှင်ကိုယ်တိုင် ပြင်ထားသော အချက်အလက်များကို အလိုအလျောက် ဖျက်မပစ်ပါ။", "ပုံစံပြလမ်းညွှန် — ဝဘ်ဆိုက် စစ်ဆေးတင်သွင်းမှု"),
            ],
        },
    ]

    for idx, t in enumerate(tutorials_spec, start=1):
        tid = f"tut_{t['slug'].replace('-', '_')}"
        db.execute(
            """
            INSERT INTO tutorials (
                id, slug, tool_name, title_my, intro_my, use_cases_my, limitations_my,
                common_errors_my, troubleshooting_my, expected_result_my,
                copyable_prompts_json, official_url, last_verified_date,
                sort_order, is_published, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                tid, t["slug"], t["tool_name"], t["title_my"], t["intro_my"], t["use_cases_my"],
                t["limitations_my"], t["common_errors_my"], t["troubleshooting_my"], t["expected_result_my"],
                json.dumps(t["prompts"], ensure_ascii=False), t["official_url"], "2026-12-08",
                idx, now, now,
            ),
        )
        for s_idx, (stitle, sinst, sex, sill) in enumerate(t["steps"], start=1):
            db.execute(
                """
                INSERT INTO tutorial_steps (id, tutorial_id, step_number, title_my, instruction_my, example_my, illustration_note_my)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (f"{tid}_step_{s_idx}", tid, s_idx, stitle, sinst, sex, sill),
            )


def seed_isolated_demo_database(demo_db: DatabaseManager, config: AppConfig) -> None:
    """Populate ONLY the physically isolated demo database with clearly labeled sample records.

    Production database is NEVER touched by this function.
    """
    initialize_database(demo_db, config)
    if demo_db.fetch_one("SELECT id FROM published_posts LIMIT 1"):
        return

    now_dt = datetime.now(timezone.utc).replace(microsecond=0)
    now = now_dt.isoformat()

    demo_posts = [
        ("demo_fb_01", "facebook", "ဂရန်မြေ ဝယ်ယူရာတွင် စရန်မချမီ စစ်ဆေးရမည့် အချက် (၅) ချက်",
         "ဂရန်မြေ ဝယ်ယူတော့မယ်ဆိုရင် စရန်မချခင် မူရင်းဂရန်စာချုပ်၊ အမည်ပေါက်တူညီမှု၊ သက်တမ်းကျန်ရှိမှုနဲ့ ဆက်စပ်စာချုပ်တွေကို စနစ်တကျ စစ်ဆေးဖို့ လိုအပ်ပါတယ်။ စံပယ်အိမ်ခြံမြေနှင့် ဥပဒေကုမ္ပဏီတွင် စာရွက်စာတမ်း စစ်ဆေးခြင်းနှင့် ဥပဒေအကြံပေး ဝန်ဆောင်မှု ရယူနိုင်ပါတယ်။ #စံပယ်အိမ်ခြံမြေ #ဂရန်မြေ",
         "property_documentation", "educational_article", 24, 19, 14200, 11800, 620, 84, 195, 72, 45, 0),
        ("demo_fb_02", "facebook", "ပါမစ်မြေနှင့် ဂရန်မြေ ဘာကွာခြားသလဲ",
         "မြောက်ဒဂုံဘက်မှာ မြေကွက်ဝယ်မယ့် မိသားစုတွေ အမေးများဆုံး မေးခွန်းက ပါမစ်မြေနဲ့ ဂရန်မြေ ဘာကွာလဲဆိုတာပါ။ ပိုင်ဆိုင်မှု ခိုင်မာမှုနဲ့ စာရွက်စာတမ်း အဆင့်ဆင့်ကို နားလည်ထားမှ အန္တရာယ်ကင်းမှာ ဖြစ်ပါတယ်။",
         "ownership_concepts", "carousel", 19, 19, 18500, 15200, 890, 112, 260, 110, 60, 0),
        ("demo_fb_03", "facebook", "အိမ်ခြံမြေ အလိမ်အညာ မခံရအောင် သတိပြုရမည့် အချက်များ",
         "ဈေးအရမ်းသက်သာလွန်းနေတဲ့ မြေကွက်တွေ၊ မူရင်းစာရွက်စာတမ်း မပြနိုင်တဲ့ အရောင်းအဝယ်တွေမှာ အထူးသတိထားသင့်ပါတယ်။ စရန်ငွေမပေးမီ ဥပဒေအကြံပေးနှင့် တိုင်ပင်ပါ။",
         "scam_prevention", "infographic", 14, 20, 21400, 17900, 1040, 146, 380, 155, 50, 0),
        ("demo_fb_04", "facebook", "SP နှင့် GP ကိုယ်စားလှယ်လွှဲစာ ကွာခြားချက်",
         "ပြည်ပရောက် မိသားစုဝင်များ အိမ်ခြံမြေ ရောင်းဝယ်ရာတွင် အသုံးများသော အထူးကိုယ်စားလှယ်လွှဲစာ (SP) နှင့် အထွေထွေကိုယ်စားလှယ်လွှဲစာ (GP) အကြောင်း အခြေခံ သိထားသင့်သည်များ။",
         "real_estate_legal_education", "educational_article", 10, 18, 12800, 10300, 510, 63, 140, 68, 40, 0),
        ("demo_fb_05", "facebook", "တိုက်ခန်းဝယ်ယူရာတွင် BCC နှင့် ဆက်စပ်စာချုပ် စစ်ဆေးနည်း",
         "တိုက်ခန်းအရောင်းအဝယ်တွင် BCC စာရွက်၊ မြေရှင်သဘောတူညီချက်နှင့် ဆက်စပ်စာချုပ် အဆင့်ဆင့် ပြည့်စုံမှုရှိမရှိ ကြိုတင်စစ်ဆေးခြင်းသည် အရေးကြီးပါသည်။",
         "buyer_education", "short_caption", 6, 13, 7600, 6100, 230, 28, 52, 21, 30, 0),
        ("demo_tt_01", "tiktok", "စရန်မချခင် ၃၀ စက္ကန့်အတွင်း စစ်ရမယ့် ဂရန်အချက် (၃) ချက်",
         "ဂရန်မြေ ဝယ်မယ်ဆိုရင် ဒီ ၃ ချက်ကို မဖြစ်မနေ စစ်ပါ။ #sabei2017 #မြန်မာအိမ်ခြံမြေ #ဂရန်မြေ",
         "property_documentation", "short_video", 16, 20, 28900, None, 1420, 96, 310, 240, 45, 0),
        ("demo_tt_02", "tiktok", "အိမ်ငှားစာချုပ် ချုပ်တဲ့အခါ မေ့တတ်တဲ့ အချက် (၃) ချက်",
         "အိမ်ရှင်ရော အိမ်ငှားပါ အငြင်းပွားမှု မဖြစ်အောင် စာချုပ်ထဲမှာ ဒီအချက်တွေ ထည့်ရေးထားပါ။ #sabei2017",
         "real_estate_legal_education", "short_video", 11, 19, 19600, None, 980, 64, 185, 142, 40, 0),
        ("demo_tt_03", "tiktok", "ဘိုးဘွားပိုင်မြေဆိုတာ တကယ်ပဲ ဘာမှစစ်စရာမလိုဘူးလား",
         "ဘိုးဘွားပိုင်မြေ ဖြစ်နေရင်တောင် အမွေဆက်ခံမှုနဲ့ ပူးတွဲပိုင်ရှင် ရှိမရှိ စစ်ဆေးဖို့ အရမ်းအရေးကြီးပါတယ်။",
         "ownership_concepts", "short_video", 5, 19, 24100, None, 1180, 88, 220, 190, 35, 0),
        ("demo_fb_06", "facebook", "အိမ်ရောင်းမည့် ပိုင်ရှင်များ ကြိုတင်ပြင်ဆင်ထားသင့်သည့် စာရွက်စာတမ်းများ",
         "မိမိအိမ်ခြံမြေကို စျေးကောင်းရပြီး အမြန်ရောင်းထွက်စေဖို့ စာရွက်စာတမ်းတွေ ကြိုတင်စုစည်းထားသင့်တဲ့ အချက်များ။",
         "seller_education", "educational_article", 3, 18, 9800, 8200, 410, 42, 95, 50, 35, 0),
        ("demo_tt_04", "tiktok", "အိမ်ခြံမြေ အမေးများဆုံး မေးခွန်း — ဂရန်အမည်ပြောင်း ဘယ်လိုစလုပ်ရမလဲ",
         "ဂရန်အမည်ပြောင်း လုပ်ငန်းစဉ်အတွက် ကြိုတင်ပြင်ဆင်ထားရမယ့် အခြေခံစာရွက်စာတမ်းတွေကို တိုတိုရှင်းရှင်း ရှင်းပြပေးထားပါတယ်။",
         "customer_questions", "short_video", 2, 20, 16400, None, 820, 74, 160, 128, 35, 0),
    ]

    for pid, plat, title, cap, cat, fmt, days_ago, mm_hour, views, reach, likes, comments, shares, saves, prod_min, is_promo in demo_posts:
        # Convert Myanmar hour (UTC+6:30) to UTC timestamp
        pub_dt = (now_dt - timedelta(days=days_ago)).replace(hour=(mm_hour - 6) % 24, minute=0, second=0)
        pub_iso = pub_dt.isoformat()
        norm_cap = " ".join(cap.split())
        cap_hash = hashlib.sha256(norm_cap.encode("utf-8")).hexdigest()
        demo_db.execute(
            """
            INSERT INTO published_posts (
                id, social_account_id, platform, external_post_id, title, caption,
                normalized_caption, caption_hash, published_at, permalink, content_format,
                topic, category, hashtags_json, video_duration_seconds, is_promoted,
                data_provenance, collected_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'demo_sample', ?, ?, ?)
            """,
            (
                pid,
                "soc_facebook_sabei" if plat == "facebook" else "soc_tiktok_sabei",
                plat, f"demo_ext_{pid}", title, cap, norm_cap, cap_hash, pub_iso,
                f"https://www.facebook.com/sabei.realestate1" if plat == "facebook" else "https://www.tiktok.com/@sabei2017",
                fmt, title, cat, json.dumps(["#စံပယ်အိမ်ခြံမြေ", "#SabeiRealEstate"], ensure_ascii=False),
                42.0 if plat == "tiktok" else None, is_promo, now, now, now,
            ),
        )
        # Fixed 7-day comparable observation + lifetime observation
        demo_db.execute(
            """
            INSERT INTO performance_observations (
                id, published_post_id, observation_window, observed_at,
                views, reach, reactions_likes, comments, shares, saves,
                avg_watch_time_seconds, production_minutes, production_cost_mmk,
                data_provenance, created_at
            ) VALUES (?, ?, 'first_7d', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'demo_sample', ?)
            """,
            (
                f"obs_{pid}_7d", pid, now, views, reach, likes, comments, shares, saves,
                29.5 if plat == "tiktok" else None, prod_min, 15000.0, now,
            ),
        )

    # Demo consultation inquiries & outcomes (strictly labeled demo_sample in notes)
    demo_db.execute(
        """
        INSERT INTO customer_inquiry_summaries (
            id, inquiry_date, inquiry_type, source_platform, related_post_id,
            attribution_method, inquiry_count, notes_my, created_at
        ) VALUES
            ('demo_inq_1', ?, 'legal_consultation', 'facebook', 'demo_fb_01', 'manual_customer_stated', 6, '[DEMO SAMPLE] ဂရန်စစ်ဆေးရန် Messenger မှ မေးမြန်းမှုများ', ?),
            ('demo_inq_2', ?, 'property_consultation', 'facebook', 'demo_fb_03', 'manual_customer_stated', 8, '[DEMO SAMPLE] အလိမ်အညာကာကွယ်ရေး ပို့စ်မှတစ်ဆင့် စာရွက်စာတမ်းစစ်ဆေးရန် မေးမြန်းမှုများ', ?),
            ('demo_inq_3', ?, 'legal_consultation', 'tiktok', 'demo_tt_01', 'manual_customer_stated', 5, '[DEMO SAMPLE] TikTok ဗီဒီယိုကြည့်ပြီး ဖုန်းဆက်မေးမြန်းမှုများ', ?)
        """,
        (
            (now_dt - timedelta(days=12)).strftime("%Y-%m-%d"), now,
            (now_dt - timedelta(days=7)).strftime("%Y-%m-%d"), now,
            (now_dt - timedelta(days=4)).strftime("%Y-%m-%d"), now,
        ),
    )
    demo_db.execute(
        """
        INSERT INTO consultation_outcomes (
            id, outcome_date, consultation_type, source_platform, related_post_id,
            appointments_booked, consultations_completed, recorded_revenue_mmk, production_cost_mmk, notes_my, created_at
        ) VALUES
            ('demo_out_1', ?, 'legal_consultation', 'facebook', 'demo_fb_01', 4, 3, 450000, 15000, '[DEMO SAMPLE] ဥပဒေအကြံပေး တွေ့ဆုံမှု ပြီးမြောက်', ?),
            ('demo_out_2', ?, 'document_verification', 'tiktok', 'demo_tt_01', 3, 2, 300000, 15000, '[DEMO SAMPLE] စာရွက်စာတမ်း စစ်ဆေးမှု ပြီးမြောက်', ?)
        """,
        (
            (now_dt - timedelta(days=10)).strftime("%Y-%m-%d"), now,
            (now_dt - timedelta(days=3)).strftime("%Y-%m-%d"), now,
        ),
    )

    # Seed 2 sample drafts in Demo DB so Content Editor & Side-by-Side Comparison work immediately in Demo Mode
    demo_draft_cap = (
        "ဂရန်မြေ ဝယ်ယူတော့မည်ဆိုပါက စရန်မချမီ မူရင်းဂရန်စာချုပ် စစ်မှန်မှု၊ အမည်ပေါက်နှင့် ဆက်စပ်စာချုပ်များကို "
        "သေချာစစ်ဆေးသင့်ပါသည်။ စံပယ်အိမ်ခြံမြေ Hotline 09 5032315 သို့ ဆက်သွယ်တိုင်ပင်နိုင်ပါသည်။"
    )
    demo_db.execute(
        """
        INSERT OR IGNORE INTO content_drafts (
            id, title, platform, content_format, category, caption_my, hashtags_json, cta_my,
            status, planned_date, planned_time, requires_legal_review, created_at, updated_at
        ) VALUES (?, ?, 'facebook', 'educational_article', 'property_documentation', ?, ?, ?, 'awaiting_verification', ?, '19:00', 1, ?, ?)
        """,
        (
            "demo_draft_01",
            "[DEMO] ဂရန်မြေ ဝယ်ယူရာတွင် စရန်မချမီ စစ်ဆေးသင့်သည့် အချက် (၄) ချက်",
            demo_draft_cap,
            json.dumps(["#စံပယ်အိမ်ခြံမြေ", "#ဂရန်မြေ"], ensure_ascii=False),
            "Hotline 09 5032315 သို့ ဆက်သွယ်နိုင်ပါသည်။",
            now_dt.strftime("%Y-%m-%d"),
            now, now,
        ),
    )
    demo_db.execute(
        """
        INSERT OR IGNORE INTO calendar_entries (id, draft_id, entry_date, entry_time, timezone, platform, status, created_at, updated_at)
        VALUES ('demo_cal_01', 'demo_draft_01', ?, '19:00', 'Asia/Yangon', 'facebook', 'awaiting_verification', ?, ?)
        """,
        (now_dt.strftime("%Y-%m-%d"), now, now),
    )
