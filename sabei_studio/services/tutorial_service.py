"""Burmese Tutorial Academy & Conversational Tutorial Assistant (Sections 52 & 53).

Supports viewing, searching, and updating tutorials in the database without code changes.
Strictly excludes Google Flow and CapCut tutorials.
"""

from __future__ import annotations

import json
from typing import Any

from ..db import DatabaseManager, new_id, utc_now_iso
from .similarity_engine import compute_char_ngram_cosine, normalize_burmese_text

PROHIBITED_TUTORIAL_TERMS = ("google flow", "capcut")


def list_tutorials(db: DatabaseManager, query: str = "") -> list[dict[str, Any]]:
    rows = db.fetch_all("SELECT * FROM tutorials WHERE is_published = 1 ORDER BY sort_order ASC, title_my ASC")
    hydrated: list[dict[str, Any]] = []
    for r in rows:
        steps = db.fetch_all("SELECT * FROM tutorial_steps WHERE tutorial_id = ? ORDER BY step_number ASC", (r["id"],))
        item = dict(r)
        try:
            item["copyable_prompts"] = json.loads(item.get("copyable_prompts_json") or "[]")
        except Exception:
            item["copyable_prompts"] = []
        item["steps"] = steps
        hydrated.append(item)

    if not query.strip():
        return hydrated

    q_norm = normalize_burmese_text(query)
    corpus = [
        f"{t['tool_name']} {t['title_my']} {t['intro_my']} {t['use_cases_my']} "
        + " ".join(s["title_my"] + " " + s["instruction_my"] for s in t["steps"])
        for t in hydrated
    ]
    sims = compute_char_ngram_cosine(q_norm, corpus)
    scored = []
    for t, sim in zip(hydrated, sims):
        direct = 0.55 if q_norm in normalize_burmese_text(t["tool_name"] + " " + t["title_my"] + " " + t["intro_my"]) else 0.0
        total = round(sim + direct, 4)
        if total > 0.08:
            scored.append({**t, "relevance_score": total})
    scored.sort(key=lambda x: x["relevance_score"], reverse=True)
    return scored


def get_tutorial_by_slug(db: DatabaseManager, slug: str) -> dict[str, Any] | None:
    row = db.fetch_one("SELECT * FROM tutorials WHERE slug = ?", (slug,))
    if not row:
        return None
    item = dict(row)
    try:
        item["copyable_prompts"] = json.loads(item.get("copyable_prompts_json") or "[]")
    except Exception:
        item["copyable_prompts"] = []
    item["steps"] = db.fetch_all("SELECT * FROM tutorial_steps WHERE tutorial_id = ? ORDER BY step_number ASC", (row["id"],))
    return item


def update_tutorial(db: DatabaseManager, slug: str, payload: dict[str, Any], user_id: str) -> tuple[bool, str, dict[str, Any] | None]:
    combined = f"{payload.get('tool_name', '')} {payload.get('title_my', '')}".lower()
    if any(term in combined for term in PROHIBITED_TUTORIAL_TERMS):
        return False, "Google Flow နှင့် CapCut သင်ခန်းစာများကို မူဝါဒအရ ထည့်သွင်းခွင့် မပြုပါ။", None

    existing = db.fetch_one("SELECT * FROM tutorials WHERE slug = ?", (slug,))
    if not existing:
        return False, "သင်ခန်းစာကို မတွေ့ပါ။", None
    now = utc_now_iso()
    db.execute(
        """
        UPDATE tutorials SET
            title_my = ?, intro_my = ?, use_cases_my = ?, limitations_my = ?,
            common_errors_my = ?, troubleshooting_my = ?, expected_result_my = ?,
            copyable_prompts_json = ?, official_url = ?, last_verified_date = ?,
            updated_by = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            payload.get("title_my", existing["title_my"]),
            payload.get("intro_my", existing["intro_my"]),
            payload.get("use_cases_my", existing["use_cases_my"]),
            payload.get("limitations_my", existing["limitations_my"]),
            payload.get("common_errors_my", existing["common_errors_my"]),
            payload.get("troubleshooting_my", existing["troubleshooting_my"]),
            payload.get("expected_result_my", existing["expected_result_my"]),
            json.dumps(payload.get("copyable_prompts") if "copyable_prompts" in payload else json.loads(existing["copyable_prompts_json"] or "[]"), ensure_ascii=False),
            payload.get("official_url", existing["official_url"]),
            payload.get("last_verified_date", now[:10]),
            user_id, now, existing["id"],
        ),
    )
    if "steps" in payload and isinstance(payload["steps"], list):
        db.execute("DELETE FROM tutorial_steps WHERE tutorial_id = ?", (existing["id"],))
        for idx, s in enumerate(payload["steps"], start=1):
            db.execute(
                "INSERT INTO tutorial_steps (id, tutorial_id, step_number, title_my, instruction_my, example_my, illustration_note_my) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (new_id("tst"), existing["id"], idx, s.get("title_my", ""), s.get("instruction_my", ""), s.get("example_my", ""), s.get("illustration_note_my", "")),
            )
    db.record_audit("tutorial.update", "tutorial", existing["id"], user_id=user_id)
    return True, "သင်ခန်းစာကို ပြင်ဆင်သိမ်းဆည်းပြီးပါပြီ။", get_tutorial_by_slug(db, slug)


def answer_tutorial_question(db: DatabaseManager, question: str) -> dict[str, Any]:
    q = (question or "").strip()
    lower = q.lower()
    if "google flow" in lower or "flow" == lower:
        return {
            "found": False,
            "answer_my": "Google Flow ကို ဤစနစ်တွင် အသုံးပြုခွင့်နှင့် သင်ခန်းစာ မပါဝင်ပါ။ ဗီဒီယိုတိုအတွက် NoLang သို့မဟုတ် Canva ကို အသုံးပြုနိုင်ပါသည်။",
            "matched_tutorial": None,
        }
    if "capcut" in lower:
        return {
            "found": False,
            "answer_my": "မူဝါဒအရ CapCut သင်ခန်းစာကို ချန်လှပ်ထားပါသည်။ စံပယ်တံဆိပ် PNG ကို ဒေါင်းလုဒ်ဆွဲ၍ မိမိအသုံးပြုနေကျ ဗီဒီယိုတည်းဖြတ်ကိရိယာတွင် အခမဲ့ တိုက်ရိုက်သုံးနိုင်ပါသည်။ (အခပေး Pro/Upgrade များကို မဖွင့်ပါနှင့်။)",
            "matched_tutorial": None,
        }

    # Keyword boost for Burmese common queries
    slug_hint = None
    if "tiktok" in lower:
        slug_hint = "tiktok-studio"
    elif "facebook" in lower or "meta" in lower or "အချိန်သတ်မှတ်" in q:
        slug_hint = "meta-business-suite"
    elif "gemini" in lower:
        slug_hint = "gemini"
    elif "chatgpt" in lower:
        slug_hint = "chatgpt"
    elif "canva" in lower:
        slug_hint = "canva"
    elif "nolang" in lower:
        slug_hint = "nolang"
    elif "ai studio" in lower or "အသံ" in q:
        slug_hint = "google-ai-studio"
    elif "ဝဘ်ဆိုက်" in q or "website" in lower:
        slug_hint = "sabei-website-updates"

    tut = get_tutorial_by_slug(db, slug_hint) if slug_hint else None
    if not tut:
        hits = list_tutorials(db, query=q)
        tut = hits[0] if hits else None

    if not tut:
        return {
            "found": False,
            "answer_my": "သက်ဆိုင်ရာ သင်ခန်းစာကို အတိအကျ မတွေ့ပါ။ အသုံးပြုနည်း လမ်းညွှန်စာရင်းထဲမှ ရွေးချယ်ကြည့်ရှုနိုင်ပါသည်။",
            "matched_tutorial": None,
        }

    steps_text = "\n".join(f"{s['step_number']}။ {s['title_my']} — {s['instruction_my']}" for s in tut["steps"])
    return {
        "found": True,
        "answer_my": (
            f"**{tut['title_my']}**\n\n{steps_text}\n\n"
            f"သတိပြုရန်: {tut['limitations_my']}\n"
            f"တရားဝင်လင့်ခ်: {tut['official_url']} (စိစစ်ရက်: {tut['last_verified_date']})"
        ),
        "copyable_prompts": tut["copyable_prompts"],
        "official_url": tut["official_url"],
        "matched_tutorial": {"slug": tut["slug"], "tool_name": tut["tool_name"], "title_my": tut["title_my"]},
    }
