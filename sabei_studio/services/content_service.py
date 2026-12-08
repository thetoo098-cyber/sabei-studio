"""Mandatory Content Approval State Machine, Legal Verification Evidence, Concurrency & Exports (v1.1).

Implements Sections 9, 10, 15, 18, 25, 30, and 56 strictly:
- Ordinary draft edits (`update_draft`) CANNOT set privileged states (`approved`, `scheduled`,
  `published`, `rejected`, `archived`) — closes the v1.0 status bypass completely!
- Editing ANY material publication field (`title`, `caption_my`, `alt_platform_caption_my`,
  `video_script_my`, `hashtags`, `cta_my`, `media_ids`, `legal_sources`, `platform`) on an
  `approved` or `scheduled` post IMMEDIATELY invalidates prior approval (and legal verification
  where relevant), preserves the approved revision ID, records who/when invalidated it, and
  returns the post to `awaiting_verification` or `awaiting_approval`.
- Optimistic concurrency (`expected_version`) prevents simultaneous employees from silently
  overwriting each other's changes (raises `ConcurrencyConflictError` -> HTTP 409).
- Legal verification requires supporting evidence (`sources`), verification notes, explicit
  confirmation (`confirmed=True`), zero ဂရန် spelling errors, and binds to the exact revision ID.
- Revision restoration, duplication, calendar operations, and autosave NEVER bypass approval!
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any

from ..db import DatabaseManager, new_id, utc_now_iso
from .similarity_engine import compare_against_history, normalize_burmese_text, text_exact_hash


class IllegalStateTransitionError(PermissionError):
    """Raised when a caller attempts to bypass the mandatory approval state machine."""


class ConcurrencyConflictError(RuntimeError):
    """Raised when an employee edits a stale version of a draft modified by another user."""


VALID_STATUSES = {
    "idea",
    "draft",
    "awaiting_verification",
    "awaiting_approval",
    "approved",
    "scheduled",
    "published",
    "rejected",
    "archived",
    "cancelled",
}

PRIVILEGED_STATUSES = {"approved", "scheduled", "published", "rejected", "archived", "cancelled"}
ORDINARY_EDIT_ALLOWED_STATUSES = {"idea", "draft", "awaiting_verification", "awaiting_approval"}

LEGAL_TRIGGER_KEYWORDS: list[tuple[str, str]] = [
    ("ဂရန်", "ဂရန်မြေနှင့် မြေငှားစာချုပ်ဆိုင်ရာ အချက်အလက်"),
    ("ဘိုးဘွားပိုင်", "ဘိုးဘွားပိုင်မြေ ပိုင်ဆိုင်မှုဆိုင်ရာ အချက်အလက်"),
    ("ပါမစ်", "ပါမစ်မြေ / စလစ်မြေ စာရွက်စာတမ်းဆိုင်ရာ အချက်အလက်"),
    ("အခွန်", "အိမ်ခြံမြေ အခွန်နှုန်းထား / တံဆိပ်ခေါင်းခွန်ဆိုင်ရာ အချက်အလက်"),
    ("တံဆိပ်ခေါင်း", "တံဆိပ်ခေါင်းခွန် စည်းမျဉ်းဆိုင်ရာ အချက်အလက်"),
    ("အမွေ", "အမွေဆက်ခံမှုဆိုင်ရာ ဥပဒေအချက်အလက်"),
    ("စာချုပ်", "စာချုပ်ချုပ်ဆိုမှုနှင့် တရားဝင်စည်းကမ်းချက်များ"),
    ("မှတ်ပုံတင်", "စာချုပ်မှတ်ပုံတင်ခြင်းနှင့် အမည်ပေါက်ပြောင်းလဲခြင်း"),
    ("ကိုယ်စားလှယ်လွှဲစာ", "SP / GP ကိုယ်စားလှယ်လွှဲစာဆိုင်ရာ ဥပဒေအချက်အလက်"),
    ("SP", "အထူးကိုယ်စားလှယ်လွှဲစာ (SP) ဆိုင်ရာ ဥပဒေအချက်အလက်"),
    ("GP", "အထွေထွေကိုယ်စားလှယ်လွှဲစာ (GP) ဆိုင်ရာ ဥပဒေအချက်အလက်"),
    ("အငြင်းပွား", "ပိုင်ဆိုင်မှု အငြင်းပွားမှုဆိုင်ရာ အချက်အလက်"),
    ("ဥပဒေ", "တည်ဆဲဥပဒေ / ဌာနဆိုင်ရာ စည်းမျဉ်းဆိုင်ရာ အချက်အလက်"),
    ("tax", "Tax rate or regulatory claim"),
    ("grant land", "Grant land ownership claim"),
    ("registration", "Official registration requirement claim"),
]

WRONG_GARAN_RE = re.compile(r"ဂရမ်|ဂရံ|ဂရန်း")


def scan_legal_claims(title: str, caption: str, video_script: str = "") -> dict[str, Any]:
    combined = f"{title or ''}\n{caption or ''}\n{video_script or ''}"
    lower = combined.lower()
    flags: list[dict[str, str]] = []
    seen_reasons: set[str] = set()

    for kw, reason_my in LEGAL_TRIGGER_KEYWORDS:
        hit = (kw in combined) if not kw.isascii() else (re.search(rf"\b{re.escape(kw.lower())}\b", lower) is not None)
        if hit and reason_my not in seen_reasons:
            seen_reasons.add(reason_my)
            flags.append({"keyword": kw, "reason_my": reason_my, "severity": "legal_review_required"})

    spelling_warnings: list[dict[str, str]] = []
    for m in WRONG_GARAN_RE.finditer(combined):
        spelling_warnings.append({
            "found": m.group(0),
            "correct": "ဂရန်",
            "message_my": f"စာလုံးပေါင်း သတိပြုရန် — '{m.group(0)}' အစား တရားဝင် မှန်ကန်သော စာလုံးပေါင်း 'ဂရန်' ကိုသာ အသုံးပြုပါ။",
        })

    requires_review = len(flags) > 0 or len(spelling_warnings) > 0
    return {
        "requires_legal_review": requires_review,
        "flags": flags,
        "spelling_warnings": spelling_warnings,
        "summary_my": (
            "ဤပို့စ်တွင် အိမ်ခြံမြေ ဥပဒေ/စာရွက်စာတမ်းဆိုင်ရာ အချက်အလက် ပါဝင်နေသဖြင့် ကိုးကားရင်းမြစ်နှင့်တကွ တာဝန်ရှိသူမှ စိစစ်အတည်ပြုရန် လိုအပ်ပါသည်။"
            if requires_review
            else "ဥပဒေဆိုင်ရာ အထူးသတိပြုရမည့် အချက်အလက် မတွေ့ရပါ။"
        ),
    }


def fix_garan_spelling(text: str) -> str:
    return WRONG_GARAN_RE.sub("ဂရန်", text or "")


def adapt_caption_for_platform(title: str, caption_my: str, target_platform: str, cta_my: str = "") -> dict[str, str]:
    clean_cap = (caption_my or "").strip()
    clean_title = (title or "").strip()
    if target_platform == "tiktok":
        sentences = [s.strip() for s in re.split(r"[။\n]+", clean_cap) if s.strip()]
        hook = f"သင်သိပြီးပြီလား — {clean_title}?" if clean_title else "အိမ်ခြံမြေ ဝယ်မယ့်သူတိုင်း သိထားသင့်တဲ့ အချက်!"
        body_pts = sentences[:3]
        script_lines = [
            f"[အဖွင့် ၀-၅ စက္ကန့်] {hook}",
            *[f"[အချက် {i}] {pt}။" for i, pt in enumerate(body_pts, start=1)],
            f"[အပိတ်] {cta_my or 'အသေးစိတ် တိုင်ပင်ဆွေးနွေးလိုပါက စံပယ်အိမ်ခြံမြေ 09 5032315 သို့ ဆက်သွယ်နိုင်ပါတယ်ရှင်။'}",
        ]
        short_caption = f"{clean_title}\n\n{body_pts[0] + '။' if body_pts else ''}\n#sabei2017 #စံပယ်အိမ်ခြံမြေ #မြန်မာအိမ်ခြံမြေ"
        return {
            "platform": "tiktok",
            "caption_my": short_caption.strip(),
            "video_script_my": "\n".join(script_lines),
            "visual_guidance_my": "9:16 ဒေါင်လိုက်ရိုက်ကူးပါ။ အပေါ်ပိုင်း Safe Zone တွင် စံပယ်အမှတ်တံဆိပ်ထားပြီး အောက်ခြေခလုတ်များ မဖုံးစေရန် စာတန်းထိုးကို အလယ်အောက်နားတွင် ထားပါ။",
        }
    fb_caption = clean_cap
    if cta_my and cta_my not in fb_caption:
        fb_caption = f"{fb_caption}\n\n{cta_my}".strip()
    return {
        "platform": "facebook",
        "caption_my": fb_caption,
        "video_script_my": "",
        "visual_guidance_my": "Facebook အတွက် 1080×1350 (Portrait) သို့မဟုတ် 1080×1080 (Square) ပုံကို စံပယ်တရားဝင် အမှတ်တံဆိပ်ထည့်၍ အသုံးပြုပါ။",
    }


def _latest_revision_id(db: DatabaseManager, draft_id: str) -> str | None:
    row = db.fetch_one("SELECT id FROM content_revisions WHERE draft_id = ? ORDER BY revision_number DESC LIMIT 1", (draft_id,))
    return row["id"] if row else None


def _hydrate_draft(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    out = dict(row)
    for jfield, target in (
        ("hashtags_json", "hashtags"),
        ("media_ids_json", "media_ids"),
        ("legal_flags_json", "legal_flags"),
        ("legal_sources_json", "legal_sources"),
    ):
        try:
            out[target] = json.loads(out.get(jfield) or "[]")
        except Exception:
            out[target] = []
    out["requires_legal_review"] = bool(out.get("requires_legal_review"))
    out["legal_confirmed"] = bool(out.get("legal_confirmed"))
    out["legal_verified"] = bool(out.get("legal_verified_at") and out.get("legal_confirmed"))
    out["version"] = int(out.get("version") or 1)
    return out


def create_draft(db: DatabaseManager, payload: dict[str, Any], user_id: str) -> dict[str, Any]:
    now = utc_now_iso()
    draft_id = new_id("drf")
    rev_id = new_id("rev")
    title = (payload.get("title") or "").strip() or "ခေါင်းစဉ်အသစ်"
    caption = (payload.get("caption_my") or "").strip()
    video_script = (payload.get("video_script_my") or "").strip()
    legal = scan_legal_claims(title, caption, video_script)

    req_status = payload.get("status") or "draft"
    if req_status in PRIVILEGED_STATUSES:
        raise IllegalStateTransitionError("မူကြမ်းအသစ် ဖန်တီးချိန်တွင် အတည်ပြုပြီး/တင်ပြီး အခြေအနေကို တိုက်ရိုက်သတ်မှတ်၍ မရပါ။")
    if req_status not in ORDINARY_EDIT_ALLOWED_STATUSES:
        req_status = "draft"
    if legal["requires_legal_review"] and req_status == "awaiting_approval":
        req_status = "awaiting_verification"

    hashtags = payload.get("hashtags") or []
    media_ids = payload.get("media_ids") or []
    legal_sources = payload.get("legal_sources") or []
    planned_date = payload.get("planned_date")
    planned_time = payload.get("planned_time") or "19:00"
    platform = payload.get("platform") or "facebook"
    assigned_to = payload.get("assigned_to") or user_id

    db.execute(
        """
        INSERT INTO content_drafts (
            id, campaign_id, title, platform, content_format, category,
            caption_my, alt_platform_caption_my, video_script_my, hashtags_json, cta_my,
            tone, media_ids_json, status, planned_date, planned_time, timezone,
            estimated_effort_minutes, ai_original_output, ai_provider_used,
            requires_legal_review, legal_flags_json, legal_sources_json,
            recommendation_id, version, assigned_to, created_by, updated_by, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Asia/Yangon', ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
        """,
        (
            draft_id, payload.get("campaign_id"), title, platform,
            payload.get("content_format") or "educational_article",
            payload.get("category") or "real_estate_legal_education",
            caption, payload.get("alt_platform_caption_my") or "", video_script,
            json.dumps(hashtags, ensure_ascii=False), payload.get("cta_my") or "",
            payload.get("tone") or "educational", json.dumps(media_ids, ensure_ascii=False),
            req_status, planned_date, planned_time,
            int(payload.get("estimated_effort_minutes") or 35),
            payload.get("ai_original_output") or "", payload.get("ai_provider_used") or "manual",
            1 if legal["requires_legal_review"] else 0,
            json.dumps(legal, ensure_ascii=False),
            json.dumps(legal_sources, ensure_ascii=False),
            payload.get("recommendation_id"), assigned_to, user_id, user_id, now, now,
        ),
    )

    db.execute(
        """
        INSERT INTO content_revisions (id, draft_id, revision_number, title, caption_my, hashtags_json, cta_my, change_source, created_by, created_at)
        VALUES (?, ?, 1, ?, ?, ?, ?, 'initial_create', ?, ?)
        """,
        (rev_id, draft_id, title, caption, json.dumps(hashtags, ensure_ascii=False), payload.get("cta_my") or "", user_id, now),
    )

    if planned_date:
        db.execute(
            """
            INSERT INTO calendar_entries (id, draft_id, campaign_id, entry_date, entry_time, timezone, platform, status, created_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'Asia/Yangon', ?, ?, ?, ?, ?)
            """,
            (new_id("cal"), draft_id, payload.get("campaign_id"), planned_date, planned_time, platform, req_status, user_id, now, now),
        )

    db.record_audit("content.create", "content_draft", draft_id, user_id=user_id, details={"title": title, "platform": platform})
    return get_draft_detail(db, draft_id) or {}


def update_draft(
    db: DatabaseManager,
    draft_id: str,
    payload: dict[str, Any],
    user_id: str,
    *,
    autosave: bool = False,
    expected_version: int | None = None,
    change_source_override: str | None = None,
) -> dict[str, Any] | None:
    """Edit draft fields with mandatory approval-state-machine enforcement & optimistic concurrency."""
    now = utc_now_iso()

    with db.transaction(exclusive=True, lock_key=f"content:draft:{draft_id}") as tx:
        tx.lock_row("content_drafts", draft_id)
        existing = tx.fetch_one("SELECT * FROM content_drafts WHERE id = ?", (draft_id,))
        if not existing:
            return None

        current_version = int(existing.get("version") or 1)
        if expected_version is not None and int(expected_version) != current_version:
            raise ConcurrencyConflictError(
                f"ဤမူကြမ်းကို အခြားဝန်ထမ်းတစ်ဦးမှ ပြင်ဆင်ပြီးသွားပါပြီ (version {current_version} != {expected_version})။ စာမျက်နှာကို ပြန်ဖွင့်ပြီး နောက်ဆုံးဗားရှင်းကို ကြည့်ရှုပါ။"
            )

        if existing["status"] == "published":
            raise IllegalStateTransitionError("တင်ပြီးသား (Published) ပို့စ်ကို တိုက်ရိုက်ပြင်ဆင်၍ မရပါ။ မိတ္တူပွား၍ အသစ်ဖန်တီးပါ။")

        # STRICT STATE MACHINE ENFORCEMENT (Section 9):
        # Ordinary edit requests can NEVER assign privileged states!
        requested_status = payload.get("status")
        if requested_status is not None and requested_status != existing["status"]:
            if requested_status in PRIVILEGED_STATUSES:
                raise IllegalStateTransitionError(
                    f"မူကြမ်းပြင်ဆင်ခြင်းမှတစ်ဆင့် '{requested_status}' အခြေအနေသို့ တိုက်ရိုက်ပြောင်းလဲခွင့် မပြုပါ။ သီးသန့် အတည်ပြုခလုတ်ကိုသာ အသုံးပြုပါ။"
                )
            if requested_status not in ORDINARY_EDIT_ALLOWED_STATUSES:
                raise IllegalStateTransitionError(f"မမှန်ကန်သော အခြေအနေ: {requested_status}")

        title = payload.get("title", existing["title"])
        caption = payload.get("caption_my", existing["caption_my"])
        alt_cap = payload.get("alt_platform_caption_my", existing["alt_platform_caption_my"])
        vscript = payload.get("video_script_my", existing["video_script_my"])
        platform = payload.get("platform", existing["platform"])
        cformat = payload.get("content_format", existing["content_format"])
        category = payload.get("category", existing["category"])
        cta = payload.get("cta_my", existing["cta_my"])
        tone = payload.get("tone", existing["tone"])
        planned_date = payload.get("planned_date", existing["planned_date"])
        planned_time = payload.get("planned_time", existing["planned_time"])
        effort = int(payload.get("estimated_effort_minutes", existing["estimated_effort_minutes"] or 35))
        assigned_to = payload.get("assigned_to", existing.get("assigned_to"))

        hashtags = payload.get("hashtags") if "hashtags" in payload else json.loads(existing["hashtags_json"] or "[]")
        media_ids = payload.get("media_ids") if "media_ids" in payload else json.loads(existing["media_ids_json"] or "[]")
        legal_sources = payload.get("legal_sources") if "legal_sources" in payload else json.loads(existing["legal_sources_json"] or "[]")

        old_hashtags = json.loads(existing["hashtags_json"] or "[]")
        old_media = json.loads(existing["media_ids_json"] or "[]")
        old_sources = json.loads(existing["legal_sources_json"] or "[]")

        material_changed = any([
            title != existing["title"],
            caption != existing["caption_my"],
            alt_cap != (existing.get("alt_platform_caption_my") or ""),
            vscript != (existing.get("video_script_my") or ""),
            cta != (existing.get("cta_my") or ""),
            platform != existing["platform"],
            hashtags != old_hashtags,
            media_ids != old_media,
            legal_sources != old_sources,
        ])

        legal = scan_legal_claims(title, caption, vscript)

        # Preserve prior approval/legal fields unless invalidated by material change
        approved_by = existing.get("approved_by")
        approved_at = existing.get("approved_at")
        approved_rev_id = existing.get("approved_revision_id")
        legal_verified_by = existing.get("legal_verified_by")
        legal_verified_at = existing.get("legal_verified_at")
        legal_verified_rev_id = existing.get("legal_verified_revision_id")
        legal_confirmed = int(existing.get("legal_confirmed") or 0)
        inval_reason = existing.get("approval_invalidated_reason") or ""
        inval_at = existing.get("approval_invalidated_at")
        inval_by = existing.get("approval_invalidated_by")

        status = requested_status if (requested_status in ORDINARY_EDIT_ALLOWED_STATUSES) else existing["status"]

        # Section 9: Material modification of approved/scheduled content INVALIDATES prior approval!
        if material_changed and existing["status"] in {"approved", "scheduled"}:
            approved_by = None
            approved_at = None
            inval_reason = "အတည်ပြုပြီးသော အကြောင်းအရာကို ပြင်ဆင်လိုက်သဖြင့် ပြန်လည်စိစစ်အတည်ပြုရန် လိုအပ်ပါသည်။"
            inval_at = now
            inval_by = user_id
            status = "awaiting_verification" if legal["requires_legal_review"] else "awaiting_approval"

        # Section 10: Material change to legally sensitive content invalidates prior legal verification!
        if material_changed and legal["requires_legal_review"]:
            legal_verified_by = None
            legal_verified_at = None
            legal_verified_rev_id = None
            legal_confirmed = 0
            if status in {"approved", "scheduled", "awaiting_approval"}:
                status = "awaiting_verification"

        # Prevent requesting awaiting_approval while legal review is still unverified
        if status == "awaiting_approval" and legal["requires_legal_review"] and not (legal_verified_at and legal_confirmed):
            status = "awaiting_verification"

        next_version = current_version + 1
        tx.execute(
            """
            UPDATE content_drafts SET
                title = ?, platform = ?, content_format = ?, category = ?,
                caption_my = ?, alt_platform_caption_my = ?, video_script_my = ?,
                hashtags_json = ?, cta_my = ?, tone = ?, media_ids_json = ?,
                status = ?, planned_date = ?, planned_time = ?, estimated_effort_minutes = ?,
                requires_legal_review = ?, legal_flags_json = ?, legal_sources_json = ?,
                legal_verified_by = ?, legal_verified_at = ?, legal_verified_revision_id = ?, legal_confirmed = ?,
                approved_by = ?, approved_at = ?, approved_revision_id = ?,
                approval_invalidated_reason = ?, approval_invalidated_at = ?, approval_invalidated_by = ?,
                version = ?, assigned_to = ?, updated_by = ?, updated_at = ?
            WHERE id = ? AND version = ?
            """,
            (
                title, platform, cformat, category, caption, alt_cap, vscript,
                json.dumps(hashtags, ensure_ascii=False), cta, tone, json.dumps(media_ids, ensure_ascii=False),
                status, planned_date, planned_time, effort,
                1 if legal["requires_legal_review"] else 0,
                json.dumps(legal, ensure_ascii=False),
                json.dumps(legal_sources, ensure_ascii=False),
                legal_verified_by, legal_verified_at, legal_verified_rev_id, legal_confirmed,
                approved_by, approved_at, approved_rev_id,
                inval_reason, inval_at, inval_by,
                next_version, assigned_to, user_id, now, draft_id, current_version,
            ),
        )

        if material_changed or not autosave or change_source_override:
            last_rev = tx.fetch_one("SELECT MAX(revision_number) AS mx FROM content_revisions WHERE draft_id = ?", (draft_id,))
            next_num = int((last_rev or {}).get("mx") or 0) + 1
            src_label = change_source_override or ("autosave" if autosave else "user_edit")
            tx.execute(
                """
                INSERT INTO content_revisions (id, draft_id, revision_number, title, caption_my, hashtags_json, cta_my, change_source, created_by, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (new_id("rev"), draft_id, next_num, title, caption, json.dumps(hashtags, ensure_ascii=False), cta, src_label, user_id, now),
            )

        cal = tx.fetch_one("SELECT id FROM calendar_entries WHERE draft_id = ?", (draft_id,))
        if planned_date:
            if cal:
                tx.execute(
                    "UPDATE calendar_entries SET entry_date = ?, entry_time = ?, platform = ?, status = ?, updated_at = ? WHERE id = ?",
                    (planned_date, planned_time or "19:00", platform, status, now, cal["id"]),
                )
            else:
                tx.execute(
                    """
                    INSERT INTO calendar_entries (id, draft_id, entry_date, entry_time, timezone, platform, status, created_by, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'Asia/Yangon', ?, ?, ?, ?, ?)
                    """,
                    (new_id("cal"), draft_id, planned_date, planned_time or "19:00", platform, status, user_id, now, now),
                )
        elif cal:
            tx.execute("DELETE FROM calendar_entries WHERE id = ?", (cal["id"],))

    if material_changed and existing["status"] in {"approved", "scheduled"}:
        db.record_audit("content.approval_invalidated", "content_draft", draft_id, user_id=user_id, details={"new_status": status})

    return get_draft_detail(db, draft_id)


def submit_for_review(db: DatabaseManager, draft_id: str, user_id: str) -> tuple[bool, str, dict[str, Any] | None]:
    """Allow Staff or Owner to submit a draft for Legal Verification or Owner Approval (locked transaction)."""
    now = utc_now_iso()
    with db.transaction(exclusive=True, lock_key=f"content:draft:{draft_id}") as tx:
        tx.lock_row("content_drafts", draft_id)
        existing = tx.fetch_one("SELECT * FROM content_drafts WHERE id = ?", (draft_id,))
        if not existing:
            return False, "မူကြမ်းကို မတွေ့ပါ။", None
        if existing["status"] not in {"idea", "draft", "rejected"}:
            return False, f"လက်ရှိအခြေအနေ ({existing['status']}) မှ စိစစ်ရန် ပေးပို့၍မရပါ။", None
        legal = scan_legal_claims(existing["title"], existing["caption_my"], existing.get("video_script_my") or "")
        target_status = "awaiting_verification" if legal["requires_legal_review"] else "awaiting_approval"
        tx.execute("UPDATE content_drafts SET status = ?, updated_by = ?, updated_at = ? WHERE id = ?", (target_status, user_id, now, draft_id))
        tx.execute("UPDATE calendar_entries SET status = ?, updated_at = ? WHERE draft_id = ?", (target_status, now, draft_id))
    db.record_audit("content.submit_review", "content_draft", draft_id, user_id=user_id, details={"status": target_status})
    return True, "စိစစ်အတည်ပြုရန် ပေးပို့ပြီးပါပြီ။", get_draft_detail(db, draft_id)


def verify_legal_review(
    db: DatabaseManager,
    draft_id: str,
    user_id: str,
    *,
    sources: list[str],
    verification_notes: str = "",
    source_date: str = "",
    confirmed: bool = False,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Section 17: Evidence-backed legal verification pinned to exact revision ID inside locked transaction."""
    clean_sources = [s.strip() for s in (sources or []) if isinstance(s, str) and s.strip()]
    clean_notes = (verification_notes or "").strip()
    if not clean_sources:
        return False, "ဥပဒေအချက်အလက် စိစစ်အတည်ပြုရန် ကိုးကားရင်းမြစ် (အနည်းဆုံး ၁ ခု) ထည့်သွင်းရန် မဖြစ်မနေ လိုအပ်ပါသည်။", None
    if len(clean_notes) < 5:
        return False, "စိစစ်အတည်ပြုချက် မှတ်ချက် (Verification Notes) ထည့်သွင်းရန် လိုအပ်ပါသည်။", None
    if not confirmed:
        return False, "ဥပဒေအချက်အလက် မှန်ကန်ကြောင်း တာဝန်ခံအတည်ပြုချက် (Confirmed) ကို အမှန်ခြစ်ပေးရပါမည်။", None

    now = utc_now_iso()
    with db.transaction(exclusive=True, lock_key=f"content:draft:{draft_id}") as tx:
        tx.lock_row("content_drafts", draft_id)
        existing = tx.fetch_one("SELECT * FROM content_drafts WHERE id = ?", (draft_id,))
        if not existing:
            return False, "မူကြမ်းကို မတွေ့ပါ။", None

        legal = scan_legal_claims(existing["title"], existing["caption_my"], existing.get("video_script_my") or "")
        if legal["spelling_warnings"]:
            return False, legal["spelling_warnings"][0]["message_my"], None

        rev_row = tx.fetch_one("SELECT id FROM content_revisions WHERE draft_id = ? ORDER BY revision_number DESC LIMIT 1", (draft_id,))
        rev_id = rev_row["id"] if rev_row else None
        new_status = "awaiting_approval" if existing["status"] in {"draft", "awaiting_verification", "rejected"} else existing["status"]
        tx.execute(
            """
            UPDATE content_drafts
            SET legal_verified_by = ?, legal_verified_at = ?, legal_verified_revision_id = ?,
                legal_sources_json = ?, legal_verification_notes = ?, legal_source_date = ?,
                legal_confirmed = 1, status = ?, updated_by = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                user_id, now, rev_id, json.dumps(clean_sources, ensure_ascii=False),
                clean_notes, (source_date or "").strip(), new_status, user_id, now, draft_id,
            ),
        )
        tx.execute("UPDATE calendar_entries SET status = ?, updated_at = ? WHERE draft_id = ?", (new_status, now, draft_id))
    db.record_audit(
        "content.legal_verify", "content_draft", draft_id, user_id=user_id,
        details={"revision_id": rev_id, "sources_count": len(clean_sources), "source_date": source_date},
    )
    return True, "ဥပဒေအချက်အလက်ကို ကိုးကားရင်းမြစ်နှင့်တကွ စိစစ်အတည်ပြုပြီးပါပြီ။", get_draft_detail(db, draft_id)


def approve_draft(db: DatabaseManager, draft_id: str, user_id: str) -> tuple[bool, str, dict[str, Any] | None]:
    now = utc_now_iso()
    with db.transaction(exclusive=True, lock_key=f"content:draft:{draft_id}") as tx:
        tx.lock_row("content_drafts", draft_id)
        existing = tx.fetch_one("SELECT * FROM content_drafts WHERE id = ?", (draft_id,))
        if not existing:
            return False, "မူကြမ်းကို မတွေ့ပါ။", None
        if existing["status"] in {"published", "archived"}:
            return False, "ဤအခြေအနေရှိ ပို့စ်ကို ထပ်မံအတည်ပြု၍ မရပါ။", None

        legal = scan_legal_claims(existing["title"], existing["caption_my"], existing.get("video_script_my") or "")
        if legal["spelling_warnings"]:
            return False, legal["spelling_warnings"][0]["message_my"], None

        rev_row = tx.fetch_one("SELECT id FROM content_revisions WHERE draft_id = ? ORDER BY revision_number DESC LIMIT 1", (draft_id,))
        latest_rev = rev_row["id"] if rev_row else None
        if legal["requires_legal_review"]:
            has_valid_legal = (
                bool(existing.get("legal_verified_at"))
                and bool(existing.get("legal_confirmed"))
                and (existing.get("legal_verified_revision_id") == latest_rev or not latest_rev)
            )
            if not has_valid_legal:
                return False, "ဤပို့စ်တွင် ဥပဒေဆိုင်ရာ အချက်အလက် ပါဝင်နေသဖြင့် လက်ရှိဗားရှင်းအတွက် ကိုးကားရင်းမြစ်နှင့်တကွ ဥပဒေစိစစ်အတည်ပြုခြင်းကို အရင်ပြုလုပ်ရပါမည်။", None

        next_status = "scheduled" if existing.get("planned_date") else "approved"
        tx.execute(
            """
            UPDATE content_drafts
            SET status = ?, approved_by = ?, approved_at = ?, approved_revision_id = ?,
                approval_invalidated_reason = '', approval_invalidated_at = NULL, approval_invalidated_by = NULL,
                rejected_reason = '', updated_by = ?, updated_at = ?
            WHERE id = ?
            """,
            (next_status, user_id, now, latest_rev, user_id, now, draft_id),
        )
        tx.execute("UPDATE calendar_entries SET status = ?, updated_at = ? WHERE draft_id = ?", (next_status, now, draft_id))
    db.record_audit("content.approve", "content_draft", draft_id, user_id=user_id, details={"status": next_status, "approved_revision_id": latest_rev})
    return True, "အကြောင်းအရာကို အတည်ပြုပြီးပါပြီ။", get_draft_detail(db, draft_id)


def reject_draft(db: DatabaseManager, draft_id: str, user_id: str, reason: str = "") -> dict[str, Any] | None:
    now = utc_now_iso()
    with db.transaction(exclusive=True, lock_key=f"content:draft:{draft_id}") as tx:
        tx.lock_row("content_drafts", draft_id)
        existing = tx.fetch_one("SELECT * FROM content_drafts WHERE id = ?", (draft_id,))
        if not existing:
            return None
        tx.execute(
            """
            UPDATE content_drafts
            SET status = 'rejected', rejected_reason = ?, approved_by = NULL, approved_at = NULL,
                updated_by = ?, updated_at = ?
            WHERE id = ?
            """,
            (reason, user_id, now, draft_id),
        )
        tx.execute("UPDATE calendar_entries SET status = 'rejected', updated_at = ? WHERE draft_id = ?", (now, draft_id))
    db.record_audit("content.reject", "content_draft", draft_id, user_id=user_id, details={"reason": reason})
    return get_draft_detail(db, draft_id)


def restore_revision(db: DatabaseManager, draft_id: str, revision_id: str, user_id: str) -> dict[str, Any] | None:
    """Restore an older revision — strictly invalidates approval & legal verification so restore NEVER bypasses review!"""
    rev = db.fetch_one("SELECT * FROM content_revisions WHERE id = ? AND draft_id = ?", (revision_id, draft_id))
    if not rev:
        return None
    return update_draft(
        db,
        draft_id,
        {
            "title": rev["title"],
            "caption_my": rev["caption_my"],
            "hashtags": json.loads(rev["hashtags_json"] or "[]"),
            "cta_my": rev["cta_my"],
        },
        user_id=user_id,
        autosave=False,
        change_source_override=f"restore_revision_{rev['revision_number']}",
    )


def record_manual_publication(
    db: DatabaseManager,
    draft_id: str,
    user_id: str,
    *,
    permalink: str = "",
    published_at: str | None = None,
) -> tuple[bool, str, dict[str, Any] | None]:
    existing = db.fetch_one("SELECT * FROM content_drafts WHERE id = ?", (draft_id,))
    if not existing:
        return False, "မူကြမ်းကို မတွေ့ပါ။", None
    if existing["status"] not in {"approved", "scheduled", "published"} or not existing.get("approved_at"):
        return False, "အတည်ပြုပြီးသော အကြောင်းအရာကိုသာ တင်ပြီးကြောင်း မှတ်တမ်းတင်နိုင်ပါသည်။", None

    now = utc_now_iso()
    pub_time = published_at or now
    pub_id = existing.get("published_post_id") or new_id("pub")
    norm_cap = normalize_burmese_text(existing["caption_my"])
    cap_hash = text_exact_hash(existing["caption_my"])
    acc_id = "soc_facebook_sabei" if existing["platform"] == "facebook" else "soc_tiktok_sabei"

    if not existing.get("published_post_id"):
        db.execute(
            """
            INSERT INTO published_posts (
                id, social_account_id, platform, title, caption, normalized_caption, caption_hash,
                published_at, permalink, content_format, topic, category, hashtags_json,
                data_provenance, collected_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual_entry', ?, ?, ?)
            """,
            (
                pub_id, acc_id, existing["platform"], existing["title"], existing["caption_my"],
                norm_cap, cap_hash, pub_time, permalink, existing["content_format"],
                existing["title"], existing["category"], existing["hashtags_json"], now, now, now,
            ),
        )
    db.execute(
        """
        UPDATE content_drafts
        SET status = 'published', published_post_id = ?, manual_published_url = ?, manual_published_at = ?,
            updated_by = ?, updated_at = ?
        WHERE id = ?
        """,
        (pub_id, permalink, pub_time, user_id, now, draft_id),
    )
    db.execute("UPDATE calendar_entries SET status = 'published', updated_at = ? WHERE draft_id = ?", (now, draft_id))
    db.record_audit("content.manual_publish_recorded", "content_draft", draft_id, user_id=user_id, details={"published_post_id": pub_id, "permalink": permalink})
    return True, "တင်ပြီးကြောင်း မှတ်တမ်းတင်ပြီးပါပြီ။", get_draft_detail(db, draft_id)


def get_draft_detail(db: DatabaseManager, draft_id: str) -> dict[str, Any] | None:
    row = db.fetch_one("SELECT * FROM content_drafts WHERE id = ?", (draft_id,))
    if not row:
        return None
    draft = _hydrate_draft(row)
    assert draft is not None
    revs = db.fetch_all(
        "SELECT * FROM content_revisions WHERE draft_id = ? ORDER BY revision_number DESC LIMIT 25",
        (draft_id,),
    )
    draft["revisions"] = revs
    latest_rev = revs[0]["id"] if revs else None
    media_ids = draft.get("media_ids") or []
    media_items = []
    for mid in media_ids:
        m = db.fetch_one("SELECT * FROM media_assets WHERE id = ? AND is_archived = 0", (mid,))
        if m:
            media_items.append(m)
    draft["media_items"] = media_items
    has_media = len(media_items) > 0
    all_branded = all(bool(m.get("has_official_logo") or m.get("logo_override_reason")) for m in media_items) if has_media else False
    legal_check = scan_legal_claims(draft["title"], draft["caption_my"], draft.get("video_script_my") or "")
    sim = compare_against_history(db, draft["title"], draft["caption_my"], category=draft["category"], top_k=5)
    legal_rev_matches = (draft.get("legal_verified_revision_id") == latest_rev) if latest_rev else True
    legal_ok = (not legal_check["requires_legal_review"]) or (bool(draft.get("legal_verified_at")) and bool(draft.get("legal_confirmed")) and legal_rev_matches)

    draft["legal_scan"] = legal_check
    draft["legal_verified"] = bool(draft.get("legal_verified_at") and draft.get("legal_confirmed") and legal_rev_matches)
    draft["similarity"] = sim
    draft["publication_safety_review"] = {
        "platform": draft["platform"],
        "planned_date": draft.get("planned_date"),
        "planned_time": draft.get("planned_time"),
        "timezone": "Asia/Yangon",
        "legal_verified": legal_ok,
        "has_media": has_media,
        "branding_verified": all_branded,
        "duplicate_warning": sim["assessment_level"] in {"high", "exact_duplicate"},
        "ready_for_manual_publish": (
            draft["status"] in {"approved", "scheduled"} and bool(draft.get("approved_at")) and legal_ok
        ),
        "external_tool_url": (
            "https://business.facebook.com/" if draft["platform"] == "facebook" else "https://www.tiktok.com/tiktokstudio"
        ),
    }
    return draft


def build_export_package_zip(db: DatabaseManager, draft_id: str) -> tuple[bytes, str] | None:
    draft = get_draft_detail(db, draft_id)
    if not draft:
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        hashtags_str = " ".join(draft.get("hashtags") or [])
        caption_txt = (
            f"SABEI STUDIO — Content Package\n"
            f"Platform: {draft['platform']}\n"
            f"Planned: {draft.get('planned_date') or 'TBD'} {draft.get('planned_time') or ''} (Asia/Yangon)\n"
            f"Status: {draft['status']}\n"
            f"{'=' * 50}\n\n"
            f"{draft['title']}\n\n"
            f"{draft['caption_my']}\n\n"
            f"{draft.get('cta_my') or ''}\n\n"
            f"{hashtags_str}\n"
        )
        zf.writestr("caption_burmese.txt", caption_txt.encode("utf-8"))
        if draft.get("video_script_my"):
            zf.writestr("video_script_burmese.txt", draft["video_script_my"].encode("utf-8"))
        meta = {
            "draft_id": draft["id"],
            "title": draft["title"],
            "platform": draft["platform"],
            "category": draft["category"],
            "status": draft["status"],
            "version": draft["version"],
            "planned_date": draft.get("planned_date"),
            "planned_time": draft.get("planned_time"),
            "legal_verified_at": draft.get("legal_verified_at"),
            "legal_verified_revision_id": draft.get("legal_verified_revision_id"),
            "approved_at": draft.get("approved_at"),
            "approved_revision_id": draft.get("approved_revision_id"),
            "exported_at_utc": utc_now_iso(),
        }
        zf.writestr("package_metadata.json", json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"))
        for idx, m in enumerate(draft.get("media_items") or [], start=1):
            src = Path(m.get("processed_path") or m.get("stored_path") or "")
            if src.exists():
                zf.write(src, arcname=f"media/{idx:02d}_{src.name}")
    buf.seek(0)
    return buf.read(), f"sabei_content_{draft_id}.zip"
