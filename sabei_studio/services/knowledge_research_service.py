"""Sabei Knowledge Base, Myanmar Real Estate Research Centre & Website Sync Service.

Implements Sections 28, 29, and 74:
- Editable Knowledge Base with revision history, confidentiality controls, and local Burmese search
- Myanmar Real Estate Research Centre distinguishing confirmed facts / reported info / estimates /
  unverified / outdated, with explicit township/region jurisdiction & SSRF-safe external URL retrieval
- Untrusted-data prompt-injection scrubbing on retrieved web content
- Non-destructive Website Resource Synchronization review queue for https://sabei-real-estate.ai.studio/
"""

from __future__ import annotations

import json
import re
from typing import Any

import requests
from bs4 import BeautifulSoup

from ..db import DatabaseManager, new_id, utc_now_iso
from ..security import sanitize_untrusted_text, validate_safe_external_url
from .similarity_engine import compute_char_ngram_cosine, normalize_burmese_text

VALID_RESEARCH_CLASSIFICATIONS = {
    "confirmed_fact",
    "reported_information",
    "analytical_observation",
    "estimate",
    "opinion",
    "unverified_claim",
    "outdated_information",
}

VALID_VERIFICATION_STATUSES = {"verified", "needs_review", "unverified", "outdated"}


def list_knowledge(db: DatabaseManager, query: str = "", category: str = "all") -> list[dict[str, Any]]:
    clauses = ["1=1"]
    params: list[Any] = []
    if category and category != "all":
        clauses.append("category = ?")
        params.append(category)
    rows = db.fetch_all(
        f"SELECT * FROM knowledge_entries WHERE {' AND '.join(clauses)} ORDER BY updated_at DESC",
        tuple(params),
    )
    if not query.strip():
        return [_hydrate_kb(r) for r in rows]
    q_norm = normalize_burmese_text(query)
    corpus = [f"{r['title_my']} {r.get('title_en') or ''} {r['content_my']} {r.get('tags_json') or ''}" for r in rows]
    sims = compute_char_ngram_cosine(q_norm, corpus)
    scored = []
    for r, s in zip(rows, sims):
        direct = 0.5 if q_norm in normalize_burmese_text(r["title_my"] + " " + r["content_my"]) else 0.0
        total = round(s + direct, 4)
        if total > 0.08:
            item = _hydrate_kb(r)
            item["relevance_score"] = total
            scored.append(item)
    scored.sort(key=lambda x: x["relevance_score"], reverse=True)
    return scored


def _hydrate_kb(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    try:
        out["tags"] = json.loads(out.get("tags_json") or "[]")
    except Exception:
        out["tags"] = []
    out["is_confidential"] = bool(out.get("is_confidential"))
    out["allow_external_ai"] = bool(out.get("allow_external_ai"))
    return out


def upsert_knowledge(db: DatabaseManager, payload: dict[str, Any], user_id: str, entry_id: str | None = None) -> dict[str, Any]:
    now = utc_now_iso()
    title_my = (payload.get("title_my") or "").strip()
    content_my = (payload.get("content_my") or "").strip()
    tags_json = json.dumps(payload.get("tags") or [], ensure_ascii=False)
    is_conf = 1 if payload.get("is_confidential") else 0
    # Confidential entries can NEVER be marked allow_external_ai=1 without explicit override
    allow_ext = 0 if is_conf else (1 if payload.get("allow_external_ai") else 0)

    if entry_id:
        existing = db.fetch_one("SELECT * FROM knowledge_entries WHERE id = ?", (entry_id,))
        if existing:
            new_ver = int(existing.get("version") or 1) + 1
            db.execute(
                "INSERT INTO knowledge_revisions (id, knowledge_entry_id, version, title_my, content_my, updated_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (new_id("kbr"), entry_id, existing["version"], existing["title_my"], existing["content_my"], user_id, now),
            )
            db.execute(
                """
                UPDATE knowledge_entries SET
                    category = ?, title_my = ?, title_en = ?, content_my = ?, content_en = ?,
                    tags_json = ?, source_name = ?, source_url = ?, verification_status = ?,
                    verified_at = ?, is_confidential = ?, allow_external_ai = ?,
                    version = ?, updated_by = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    payload.get("category", existing["category"]), title_my or existing["title_my"],
                    payload.get("title_en", existing["title_en"]), content_my or existing["content_my"],
                    payload.get("content_en", existing["content_en"]), tags_json,
                    payload.get("source_name", existing["source_name"]), payload.get("source_url", existing["source_url"]),
                    payload.get("verification_status", existing["verification_status"]),
                    payload.get("verified_at") or (now if payload.get("verification_status") == "verified" else existing["verified_at"]),
                    is_conf, allow_ext, new_ver, user_id, now, entry_id,
                ),
            )
            db.record_audit("knowledge.update", "knowledge_entry", entry_id, user_id=user_id, details={"version": new_ver})
            return _hydrate_kb(db.fetch_one("SELECT * FROM knowledge_entries WHERE id = ?", (entry_id,)) or {})

    new_kid = new_id("kb")
    db.execute(
        """
        INSERT INTO knowledge_entries (
            id, category, title_my, title_en, content_my, content_en, tags_json,
            source_name, source_url, verification_status, verified_at,
            is_confidential, allow_external_ai, version, updated_by, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
        """,
        (
            new_kid, payload.get("category") or "educational_topics", title_my,
            payload.get("title_en") or "", content_my, payload.get("content_en") or "",
            tags_json, payload.get("source_name") or "Owner Entered", payload.get("source_url") or "",
            payload.get("verification_status") or "verified", now,
            is_conf, allow_ext, user_id, now, now,
        ),
    )
    db.record_audit("knowledge.create", "knowledge_entry", new_kid, user_id=user_id)
    return _hydrate_kb(db.fetch_one("SELECT * FROM knowledge_entries WHERE id = ?", (new_kid,)) or {})


def create_research_article(db: DatabaseManager, payload: dict[str, Any], user_id: str) -> tuple[bool, str, dict[str, Any] | None]:
    url = (payload.get("source_url") or "").strip()
    if url:
        ok, err = validate_safe_external_url(url)
        if not ok:
            return False, err, None

    summary_clean, inj_flags = sanitize_untrusted_text(payload.get("summary_my") or "")
    title_clean, _ = sanitize_untrusted_text(payload.get("source_title") or "")
    classification = payload.get("classification") or "reported_information"
    if classification not in VALID_RESEARCH_CLASSIFICATIONS:
        classification = "reported_information"
    v_status = payload.get("verification_status") or "unverified"
    if v_status not in VALID_VERIFICATION_STATUSES:
        v_status = "unverified"

    now = utc_now_iso()
    art_id = new_id("res")
    db.execute(
        """
        INSERT INTO research_articles (
            id, source_id, source_title, publisher, source_url, publication_date, retrieved_at,
            jurisdiction, classification, verification_status, summary_my, applicability_notes_my,
            related_topics_json, reviewed_by, reviewed_at, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            art_id, payload.get("source_id"), title_clean,
            (payload.get("publisher") or "").strip() or "Unknown Publisher",
            url, payload.get("publication_date") or "", now,
            (payload.get("jurisdiction") or "Yangon Region").strip(),
            classification, v_status, summary_clean,
            (payload.get("applicability_notes_my") or "").strip(),
            json.dumps(payload.get("related_topics") or [], ensure_ascii=False),
            user_id if v_status == "verified" else None,
            now if v_status == "verified" else None,
            now,
        ),
    )
    db.record_audit("research.create", "research_article", art_id, user_id=user_id, details={"injection_filtered": len(inj_flags)})
    return True, "သုတေသနအချက်အလက် သိမ်းဆည်းပြီးပါပြီ။", db.fetch_one("SELECT * FROM research_articles WHERE id = ?", (art_id,))


def safe_fetch_url_metadata(url: str) -> tuple[bool, str, dict[str, Any] | None]:
    """Safely retrieve public URL title & short excerpt (SSRF protected, untrusted prompt-injection scrubbed)."""
    ok, err = validate_safe_external_url(url, resolve_dns=True)
    if not ok:
        return False, err, None
    try:
        resp = requests.get(
            url,
            timeout=10,
            headers={"User-Agent": "SabeiStudioResearchBot/1.0 (+https://sabei-real-estate.ai.studio/)"},
            allow_redirects=True,
        )
        # Re-validate final redirect destination against SSRF
        ok_final, err_final = validate_safe_external_url(resp.url, resolve_dns=True)
        if not ok_final:
            return False, err_final, None
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text[:200_000], "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        raw_title = (soup.title.string if soup.title and soup.title.string else "").strip()
        meta_desc = ""
        md = soup.find("meta", attrs={"name": "description"})
        if md and md.get("content"):
            meta_desc = str(md["content"]).strip()
        body_excerpt = " ".join(soup.get_text(" ", strip=True).split())[:420]
        clean_title, f1 = sanitize_untrusted_text(raw_title)
        clean_desc, f2 = sanitize_untrusted_text(meta_desc or body_excerpt)
        return True, "ok", {
            "final_url": resp.url,
            "title": clean_title,
            "summary_excerpt": clean_desc,
            "injection_flags_filtered": len(f1) + len(f2),
            "retrieved_at": utc_now_iso(),
        }
    except Exception as exc:
        return False, f"ဝဘ်ဆိုက်မှ အချက်အလက် ယာယီမရယူနိုင်ပါ ({type(exc).__name__})။ ကိုယ်တိုင် အကျဉ်းချုပ်ထည့်သွင်းနိုင်ပါသည်။", None


def check_official_website_sync(db: DatabaseManager, user_id: str) -> dict[str, Any]:
    """Section 74: Non-destructively check https://sabei-real-estate.ai.studio/ and queue review diff."""
    profile = db.fetch_one("SELECT * FROM business_profiles LIMIT 1") or {}
    website_url = profile.get("website_url") or "https://sabei-real-estate.ai.studio/"
    ok, msg, fetched = safe_fetch_url_metadata(website_url)
    now = utc_now_iso()
    if not ok or not fetched:
        return {
            "status": "unavailable",
            "source_url": website_url,
            "message_my": msg,
        }

    # Check if website title/description differs from stored profile; NEVER overwrite automatically!
    diff = {
        "fetched_title": fetched["title"],
        "fetched_description": fetched["summary_excerpt"],
        "stored_company_name_my": profile.get("company_name_my"),
        "stored_last_verified_at": profile.get("last_verified_at"),
        "note_my": "ကိုယ်တိုင်ပြင်ဆင်ထားသော အချက်အလက်များကို အလိုအလျောက် မဖျက်ပါ — အတည်ပြုမှသာ အသုံးပြုပါမည်။",
    }
    rev_id = new_id("wsy")
    db.execute(
        """
        INSERT INTO website_sync_reviews (id, source_url, fetched_at, diff_summary_json, proposed_payload_json, status)
        VALUES (?, ?, ?, ?, ?, 'pending_review')
        """,
        (rev_id, website_url, now, json.dumps(diff, ensure_ascii=False), json.dumps(fetched, ensure_ascii=False)),
    )
    db.record_audit("website.sync_check", "website_sync_review", rev_id, user_id=user_id)
    return {"status": "pending_review", "review_id": rev_id, "diff": diff}
