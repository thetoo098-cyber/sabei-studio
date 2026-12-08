"""Burmese Content Similarity & Duplicate Comparison Engine for SABEI STUDIO v1.0.

Implements Section 20 & Section 21:
- Burmese Unicode normalization (NFC, zero-width cleanup, Zawgyi heuristic detection)
- Exact normalized text SHA-256 hash matching
- Character N-gram (3..5) TF-IDF cosine similarity (no English whitespace assumption)
- Fuzzy matching via RapidFuzz
- Cryptographic SHA-256 + Perceptual dHash image similarity
- Time-decay relevance (with legal-update protection so recent legal changes stay surfaced)
- Explainable Burmese match summaries, shared phrase extraction, and differences
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from rapidfuzz import fuzz
from sklearn.feature_extraction.text import TfidfVectorizer

from ..db import DatabaseManager, new_id, utc_now_iso

# Heuristic indicators commonly found in legacy Zawgyi encoding rather than Unicode 5.1+
ZAWGYI_SIGNATURES = re.compile(r"[\u103B\u103C\u103D\u103E]{2}|[\u1031][\u1000-\u1021]|[\u1060-\u1097]")
WHITESPACE_RE = re.compile(r"\s+")
PUNCT_NOISE_RE = re.compile(r"[#*•·—–\-_=~`|<>\"'“”‘’()\[\]{}?!.,;:/\\]+")


def detect_possible_zawgyi(text: str) -> bool:
    """Conservative heuristic to flag legacy Zawgyi strings without corrupting valid Unicode."""
    if not text:
        return False
    # In Unicode, medial U+1031 (ေ) follows the consonant; in Zawgyi, U+1031 precedes it.
    if re.search(r"\u1031[\u1000-\u1021]", text):
        return True
    # Zawgyi-specific codepoints (U+1060..U+1097) rarely appear in standard Burmese Unicode prose
    zg_hits = len(re.findall(r"[\u1060-\u1097]", text))
    return zg_hits >= 3


def normalize_burmese_text(text: str) -> str:
    """Normalize Burmese Unicode text cleanly while preserving semantic meaning."""
    if not text:
        return ""
    norm = unicodedata.normalize("NFC", text)
    # Remove zero-width space/joiners that break exact hashes while preserving visible text
    norm = norm.replace("\u200b", "").replace("\ufeff", "")
    # Canonicalize Burmese punctuation spacing and whitespace
    norm = WHITESPACE_RE.sub(" ", norm).strip().lower()
    return norm


def text_exact_hash(text: str) -> str:
    return hashlib.sha256(normalize_burmese_text(text).encode("utf-8")).hexdigest()


def compute_image_dhash(image_path: Path, hash_size: int = 8) -> str | None:
    """Compute 64-bit difference hash (dHash) for perceptual visual similarity."""
    try:
        with Image.open(image_path) as img:
            gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
            pixels = np.asarray(gray, dtype=np.int16)
            diff = pixels[:, 1:] > pixels[:, :-1]
            bits = "".join("1" if b else "0" for b in diff.flatten())
            return f"{int(bits, 2):0{hash_size * hash_size // 4}x}"
    except Exception:
        return None


def image_dhash_similarity(hash_a: str | None, hash_b: str | None) -> float | None:
    """Return perceptual similarity in [0.0, 1.0] from two hex dHashes."""
    if not hash_a or not hash_b or len(hash_a) != len(hash_b):
        return None
    try:
        val_a = int(hash_a, 16)
        val_b = int(hash_b, 16)
        total_bits = len(hash_a) * 4
        hamming = (val_a ^ val_b).bit_count()
        return round(max(0.0, 1.0 - (hamming / total_bits)), 4)
    except Exception:
        return None


def compute_char_ngram_cosine(query_text: str, corpus_texts: list[str]) -> list[float]:
    """Character N-gram (3..5) TF-IDF cosine similarity suited for Myanmar script without whitespace splitting."""
    q = normalize_burmese_text(query_text)
    if not q or not corpus_texts:
        return [0.0] * len(corpus_texts)
    cleaned_corpus = [normalize_burmese_text(t) for t in corpus_texts]
    all_docs = [q] + cleaned_corpus
    if all(len(d) < 3 for d in all_docs):
        return [1.0 if (d == q and q) else 0.0 for d in cleaned_corpus]
    try:
        vec = TfidfVectorizer(analyzer="char", ngram_range=(3, 5), min_df=1, sublinear_tf=True)
        mat = vec.fit_transform(all_docs)
        q_vec = mat[0]
        c_mat = mat[1:]
        sims = (c_mat @ q_vec.T).toarray().ravel()
        return [round(float(max(0.0, min(1.0, s))), 4) for s in sims]
    except Exception:
        return [0.0] * len(corpus_texts)


def extract_shared_phrases(text_a: str, text_b: str, max_phrases: int = 5) -> list[str]:
    """Extract meaningful shared Burmese/English phrases without splitting Burmese syllables awkwardly."""
    a_clean = PUNCT_NOISE_RE.sub(" ", normalize_burmese_text(text_a))
    b_clean = PUNCT_NOISE_RE.sub(" ", normalize_burmese_text(text_b))
    a_tokens = [tok for tok in a_clean.split() if len(tok) >= 3]
    b_set = set(tok for tok in b_clean.split() if len(tok) >= 3)
    shared = []
    seen = set()
    for tok in a_tokens:
        if tok in b_set and tok not in seen:
            seen.add(tok)
            shared.append(tok)
        if len(shared) >= max_phrases:
            break
    # Fallback substring overlap for continuous Burmese lines without spaces
    if not shared and len(a_clean) >= 8 and len(b_clean) >= 8:
        step = 4
        for start in range(0, min(len(a_clean) - 6, 120), step):
            chunk = a_clean[start:start + 8].strip()
            if len(chunk) >= 6 and chunk in b_clean and chunk not in seen:
                seen.add(chunk)
                shared.append(chunk)
            if len(shared) >= max_phrases:
                break
    return shared


def compute_time_decay_factor(
    published_at_iso: str | None,
    cooldown_days: int = 45,
    is_legal_update: bool = False,
    now_utc: datetime | None = None,
) -> tuple[float, int | None]:
    """Compute recency weight for duplicate caution without hiding older legally relevant content."""
    if not published_at_iso:
        return 1.0, None
    try:
        dt = datetime.fromisoformat(published_at_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        ref = now_utc or datetime.now(timezone.utc)
        age_days = max(0, int((ref - dt).total_seconds() // 86400))
    except Exception:
        return 1.0, None

    if is_legal_update:
        # Legal updates keep high relevance regardless of historical post age
        return 1.0, age_days

    # Smooth exponential decay: 1.0 for very recent posts, ~0.72 at cooldown_days, floor 0.55
    decay = 0.55 + 0.45 * math.exp(-age_days / max(7.0, float(cooldown_days) * 1.5))
    return round(decay, 4), age_days


def compare_against_history(
    db: DatabaseManager,
    title: str,
    caption: str,
    *,
    category: str = "",
    image_sha256: str | None = None,
    image_dhash: str | None = None,
    is_legal_update: bool = False,
    top_k: int = 5,
    draft_id: str | None = None,
) -> dict[str, Any]:
    """Compare a proposed post against all stored historical published_posts and return up to top_k matches."""
    thresholds = db.get_setting("similarity_thresholds") or {
        "high_similarity": 0.72,
        "moderate_similarity": 0.42,
        "low_similarity": 0.25,
        "cooldown_days": 45,
    }
    cooldown_days = int(thresholds.get("cooldown_days", 45))
    query_combined = f"{title or ''} {caption or ''}".strip()
    q_norm = normalize_burmese_text(query_combined)
    q_hash = text_exact_hash(caption or title)
    possible_zawgyi = detect_possible_zawgyi(query_combined)

    posts = db.fetch_all(
        """
        SELECT p.*,
               (SELECT o.views FROM performance_observations o WHERE o.published_post_id = p.id ORDER BY o.observed_at DESC LIMIT 1) AS obs_views,
               (SELECT o.reach FROM performance_observations o WHERE o.published_post_id = p.id ORDER BY o.observed_at DESC LIMIT 1) AS obs_reach,
               (SELECT o.reactions_likes FROM performance_observations o WHERE o.published_post_id = p.id ORDER BY o.observed_at DESC LIMIT 1) AS obs_reactions,
               (SELECT o.comments FROM performance_observations o WHERE o.published_post_id = p.id ORDER BY o.observed_at DESC LIMIT 1) AS obs_comments,
               (SELECT o.shares FROM performance_observations o WHERE o.published_post_id = p.id ORDER BY o.observed_at DESC LIMIT 1) AS obs_shares
        FROM published_posts p
        ORDER BY p.published_at DESC
        LIMIT 250
        """
    )

    if not posts or not q_norm:
        return {
            "matches": [],
            "highest_score": 0.0,
            "assessment_level": "no_history" if not posts else "distinct",
            "assessment_my": "ယခင်တင်ခဲ့ဖူးသော ပို့စ်မှတ်တမ်း မရှိသေးပါ (သို့မဟုတ်) နှိုင်းယှဉ်ရန် စာသားမရှိသေးပါ။" if not posts else "အကြောင်းအရာအသစ် ဖြစ်ပါသည်။",
            "possible_zawgyi_detected": possible_zawgyi,
            "thresholds": thresholds,
            "model_disclaimer_my": "တူညီမှု ရမှတ်သည် စာသားနှင့် ပုံပိုင်းဆိုင်ရာ တွက်ချက်မှုသာ ဖြစ်ပြီး အဓိပ္ပာယ်တူညီမှုကို အကြွင်းမဲ့ အာမခံခြင်း မဟုတ်ပါ။",
        }

    corpus_texts = [
        f"{p.get('title') or ''} {p.get('caption') or ''} {p.get('transcript_text') or ''} {p.get('ocr_text') or ''}".strip()
        for p in posts
    ]
    ngram_scores = compute_char_ngram_cosine(query_combined, corpus_texts)

    scored_matches: list[dict[str, Any]] = []
    for post, ngram_cos in zip(posts, ngram_scores):
        p_text = f"{post.get('title') or ''} {post.get('caption') or ''}".strip()
        p_norm = normalize_burmese_text(p_text)
        exact = 1 if (q_hash == post.get("caption_hash") and q_hash) or (q_norm == p_norm and q_norm) else 0
        fuzzy_raw = max(
            fuzz.ratio(q_norm, p_norm),
            fuzz.token_set_ratio(q_norm, p_norm),
            fuzz.partial_ratio(q_norm[:200], p_norm[:400]) * 0.85,
        ) / 100.0
        fuzzy_score = round(min(1.0, max(0.0, fuzzy_raw)), 4)

        # Optional image duplicate/perceptual similarity
        img_sim: float | None = None
        try:
            mmeta = json.loads(post.get("media_metadata_json") or "{}")
        except Exception:
            mmeta = {}
        if image_sha256 and mmeta.get("sha256") and image_sha256 == mmeta.get("sha256"):
            img_sim = 1.0
        elif image_dhash and mmeta.get("perceptual_hash"):
            img_sim = image_dhash_similarity(image_dhash, mmeta.get("perceptual_hash"))

        # Weighted blend (exact overrides to 1.0)
        if exact:
            base_score = 1.0
        else:
            text_score = 0.58 * ngram_cos + 0.42 * fuzzy_score
            if img_sim is not None:
                base_score = 0.78 * text_score + 0.22 * img_sim
            else:
                base_score = text_score
            if category and post.get("category") == category:
                base_score = min(1.0, base_score + 0.04)

        decay_factor, age_days = compute_time_decay_factor(
            post.get("published_at"), cooldown_days=cooldown_days, is_legal_update=is_legal_update
        )
        overall = round(min(1.0, base_score), 4)
        caution_score = round(min(1.0, base_score * decay_factor), 4)

        if overall < float(thresholds.get("low_similarity", 0.25)) and not exact:
            continue

        shared_phrases = extract_shared_phrases(query_combined, p_text)

        # Compute honest engagement by views ONLY when both views > 0 and engagements exist
        views = post.get("obs_views")
        reactions = post.get("obs_reactions")
        comments = post.get("obs_comments")
        shares = post.get("obs_shares")
        eng_rate: float | None = None
        if views and views > 0 and any(v is not None for v in (reactions, comments, shares)):
            total_eng = (reactions or 0) + (comments or 0) + (shares or 0)
            eng_rate = round((total_eng / views) * 100.0, 2)

        # Burmese explanation & differences
        if exact:
            level = "exact_duplicate"
            expl_my = "ယခင်တင်ခဲ့ဖူးသော ပို့စ်နှင့် စာသားတူညီနေပါသည်။"
        elif overall >= float(thresholds.get("high_similarity", 0.72)):
            level = "high"
            expl_my = f"ယခင်တင်ခဲ့ဖူးသော ပို့စ်နှင့် အကြောင်းအရာ တူညီမှု မြင့်မားပါသည် ({int(overall * 100)}%)။"
        elif overall >= float(thresholds.get("moderate_similarity", 0.42)):
            level = "moderate"
            expl_my = f"ယခင်ပို့စ်နှင့် ဆက်စပ်တူညီသော အချက်များ ရှိနေပါသည် ({int(overall * 100)}%)။"
        else:
            level = "low"
            expl_my = f"ခေါင်းစဉ် သို့မဟုတ် အသုံးအနှုန်း အနည်းငယ် ဆက်စပ်နေပါသည် ({int(overall * 100)}%)။"

        if age_days is not None:
            if age_days >= cooldown_days:
                diff_my = f"ယခင်ပို့စ်မှာ လွန်ခဲ့သော {age_days} ရက်က တင်ခဲ့ခြင်းဖြစ်၍ ရှုထောင့်အသစ် သို့မဟုတ် အချက်အလက်အသစ်ဖြင့် ပြန်လည်တင်ရန် သင့်လျော်နိုင်ပါသည်။"
            else:
                diff_my = f"ယခင်ပို့စ်မှာ လွန်ခဲ့သော {age_days} ရက်အတွင်း မကြာသေးမီက တင်ထားသဖြင့် ထပ်တူမကျစေရန် ဖော်ပြပုံပြောင်းလဲရန် အကြံပြုပါသည်။"
        else:
            diff_my = "ယခင်တင်ခဲ့သည့် ရက်စွဲ မပြည့်စုံပါ။"

        scored_matches.append({
            "published_post_id": post["id"],
            "platform": post["platform"],
            "title": post.get("title") or "",
            "caption": post.get("caption") or "",
            "published_at": post.get("published_at"),
            "age_days": age_days,
            "permalink": post.get("permalink") or "",
            "content_format": post.get("content_format") or "",
            "category": post.get("category") or "",
            "thumbnail_url": post.get("thumbnail_url") or "",
            "data_provenance": post.get("data_provenance") or "manual_entry",
            "metrics": {
                "views": views,
                "reach": post.get("obs_reach"),
                "reactions_likes": reactions,
                "comments": comments,
                "shares": shares,
                "engagement_rate_by_views_pct": eng_rate,
            },
            "overall_score": overall,
            "caution_score": caution_score,
            "exact_match": bool(exact),
            "ngram_cosine": ngram_cos,
            "fuzzy_ratio": fuzzy_score,
            "image_similarity": img_sim,
            "time_decay_factor": decay_factor,
            "similarity_level": level,
            "matched_phrases": shared_phrases,
            "explanation_my": expl_my,
            "differences_my": diff_my,
        })

    scored_matches.sort(key=lambda m: (m["overall_score"], m["caution_score"]), reverse=True)
    top_matches = scored_matches[:top_k]

    # Persist comparison snapshot if tied to a saved draft
    if draft_id and top_matches:
        now = utc_now_iso()
        db.execute("DELETE FROM similarity_matches WHERE draft_id = ?", (draft_id,))
        for m in top_matches:
            db.execute(
                """
                INSERT INTO similarity_matches (
                    id, draft_id, published_post_id, overall_score, exact_match,
                    ngram_cosine, fuzzy_ratio, image_similarity, time_decay_factor,
                    matched_phrases_json, explanation_my, differences_my, computed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("sim"), draft_id, m["published_post_id"], m["overall_score"],
                    1 if m["exact_match"] else 0, m["ngram_cosine"], m["fuzzy_ratio"],
                    m["image_similarity"], m["time_decay_factor"],
                    json.dumps(m["matched_phrases"], ensure_ascii=False),
                    m["explanation_my"], m["differences_my"], now,
                ),
            )

    highest = top_matches[0]["overall_score"] if top_matches else 0.0
    if not top_matches:
        level, msg = "distinct", "ယခင်တင်ခဲ့ဖူးသော ပို့စ်များနှင့် တူညီမှု မတွေ့ရပါ — အကြောင်းအရာအသစ် ဖြစ်ပါသည်။"
    elif top_matches[0]["exact_match"] or highest >= float(thresholds.get("high_similarity", 0.72)):
        level, msg = "high", "ယခင်တင်ခဲ့ဖူးသော ပို့စ်နှင့် အလွန်တူညီနေပါသည်။ ဘေးချင်းယှဉ်ကြည့်ပြီး ဆက်တင်မည် သို့မဟုတ် ရှုထောင့်အသစ်ပြောင်းမည်ကို ရွေးချယ်ပါ။"
    elif highest >= float(thresholds.get("moderate_similarity", 0.42)):
        level, msg = "moderate", "ဆက်စပ်တူညီသော ယခင်ပို့စ်များ တွေ့ရပါသည်။ အချက်အလက်အသစ် သို့မဟုတ် ဗီဒီယိုပုံစံဖြင့် ပြန်လည်ဖန်တီးနိုင်ပါသည်။"
    else:
        level, msg = "low", "အနည်းငယ်သာ ဆက်စပ်နေပါသည်။"

    return {
        "matches": top_matches,
        "highest_score": highest,
        "assessment_level": level,
        "assessment_my": msg,
        "possible_zawgyi_detected": possible_zawgyi,
        "thresholds": thresholds,
        "model_disclaimer_my": "တူညီမှု ရမှတ်သည် စာသားနှင့် ပုံပိုင်းဆိုင်ရာ တွက်ချက်မှုသာ ဖြစ်ပြီး အဓိပ္ပာယ်တူညီမှုကို အကြွင်းမဲ့ အာမခံခြင်း မဟုတ်ပါ။",
    }
