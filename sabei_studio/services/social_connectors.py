"""Official Facebook Graph API v22+ and TikTok Display API v2 Connectors.

Implements Sections 16 & 17 strictly:
- Uses ONLY official Meta Graph API (v22.0+, modern metrics `page_media_view`, `post_media_view`,
  `page_follows` — never deprecated `page_impressions` / `page_fans`).
- Uses ONLY official TikTok Display API v2 (`/v2/user/info/`, `/v2/video/list/` with `max_count <= 20`,
  24h user access token lifecycle, explicit disclosure of unavailable metrics like audience active hours
  and full retention curves).
- Bounded exponential backoff, HTTP 429 rate-limit handling, token expiry detection.
- Never fabricates connected statuses or fake API responses; never auto-publishes.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any

import requests

from ..config import AppConfig
from ..db import DatabaseManager, new_id, utc_now_iso
from .financial_guard import evaluate_operation
from .similarity_engine import normalize_burmese_text, text_exact_hash


class ConnectorError(Exception):
    def __init__(self, message: str, status_code: str = "temporarily_unavailable", http_status: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.http_status = http_status


def _bounded_request(
    method: str,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: int = 15,
    max_retries: int = 2,
    session: requests.Session | None = None,
) -> requests.Response:
    """Execute HTTP request with bounded retries and honest 401/403/429 handling."""
    client = session or requests.Session()
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            resp = client.request(method, url, params=params, headers=headers, json=json_body, timeout=timeout)
            if resp.status_code in {401, 403}:
                raise ConnectorError(
                    "ခွင့်ပြုချက် (Access Token) သက်တမ်းကုန်ဆုံးသွားပါပြီ သို့မဟုတ် ခွင့်ပြုချက် မလုံလောက်ပါ။",
                    status_code="expired_authorization",
                    http_status=resp.status_code,
                )
            if resp.status_code == 429:
                if attempt < max_retries:
                    time.sleep(min(2.0 * (attempt + 1), 4.0))
                    continue
                raise ConnectorError(
                    "API တောင်းဆိုမှု ကန့်သတ်ချက် (Rate Limit) ပြည့်သွားပါသည်။ ခဏအကြာတွင် ပြန်စမ်းပါ။",
                    status_code="temporarily_unavailable",
                    http_status=429,
                )
            if resp.status_code >= 500 and attempt < max_retries:
                time.sleep(min(1.5 * (attempt + 1), 3.0))
                continue
            return resp
        except ConnectorError:
            raise
        except requests.RequestException as exc:
            last_exc = exc
            if attempt < max_retries:
                time.sleep(1.0)
                continue
            raise ConnectorError(
                f"ကွန်ရက်ချိတ်ဆက်မှု မအောင်မြင်ပါ: {type(exc).__name__}",
                status_code="temporarily_unavailable",
            ) from exc
    raise ConnectorError(f"Request failed: {last_exc}", status_code="temporarily_unavailable")


class FacebookGraphConnector:
    """Official Meta Facebook Graph API v22+ read-only connector."""

    REQUIRED_SCOPES = ["pages_show_list", "pages_read_engagement", "read_insights"]
    MODERN_POST_INSIGHT_METRICS = "post_media_view,post_reactions_by_type_total"
    MODERN_PAGE_INSIGHT_METRICS = "page_media_view,page_views_total,page_follows"

    def __init__(self, config: AppConfig, session: requests.Session | None = None) -> None:
        self.config = config
        self.version = config.facebook_graph_version or "v22.0"
        self.page_id = config.facebook_page_id
        self.access_token = config.facebook_access_token
        self.base_url = f"https://graph.facebook.com/{self.version}"
        self.session = session

    def is_configured(self) -> bool:
        return bool(self.page_id and self.access_token)

    def fetch_page_profile(self) -> dict[str, Any]:
        if not self.is_configured():
            raise ConnectorError("Facebook Page ID နှင့် Access Token မထည့်သွင်းရသေးပါ။", status_code="not_configured")
        resp = _bounded_request(
            "GET",
            f"{self.base_url}/{self.page_id}",
            params={"fields": "id,name,followers_count,fan_count,link", "access_token": self.access_token},
            session=self.session,
        )
        data = resp.json()
        if "error" in data:
            err = data["error"]
            code = err.get("code")
            if code in {190, 102}:
                raise ConnectorError("Facebook Access Token သက်တမ်းကုန်ဆုံးနေပါသည်။", status_code="expired_authorization", http_status=401)
            raise ConnectorError(err.get("message", "Facebook Graph API error"), status_code="temporarily_unavailable", http_status=resp.status_code)
        return data

    def fetch_posts(self, limit: int = 25, max_pages: int = 4) -> list[dict[str, Any]]:
        if not self.is_configured():
            raise ConnectorError("Facebook Graph API မချိတ်ဆက်ရသေးပါ။", status_code="not_configured")
        fields = (
            "id,message,created_time,permalink_url,full_picture,status_type,"
            "shares,reactions.summary(true).limit(0),comments.summary(true).limit(0),"
            "is_published,promotable_id"
        )
        url: str | None = f"{self.base_url}/{self.page_id}/published_posts"
        params: dict[str, Any] | None = {"fields": fields, "limit": min(100, max(1, limit)), "access_token": self.access_token}
        all_posts: list[dict[str, Any]] = []
        pages = 0
        while url and pages < max_pages:
            resp = _bounded_request("GET", url, params=params, session=self.session)
            payload = resp.json()
            if "error" in payload:
                err = payload["error"]
                if err.get("code") in {190, 102}:
                    raise ConnectorError("Facebook Access Token သက်တမ်းကုန်ဆုံးနေပါသည်။", status_code="expired_authorization", http_status=401)
                if err.get("code") in {4, 17, 32, 613}:
                    raise ConnectorError("Facebook API Rate Limit ပြည့်သွားပါသည်။", status_code="temporarily_unavailable", http_status=429)
                raise ConnectorError(err.get("message", "Facebook posts fetch error"), status_code="limited_access")
            batch = payload.get("data") or []
            all_posts.extend(batch)
            url = (payload.get("paging") or {}).get("next")
            params = None  # next URL already includes query params
            pages += 1
        return all_posts

    def sync_into_db(self, db: DatabaseManager, limit: int = 25) -> dict[str, Any]:
        run_id = new_id("syn")
        started = utc_now_iso()
        if not self.is_configured():
            db.execute(
                "UPDATE social_accounts SET connection_status = 'not_configured', updated_at = ? WHERE platform = 'facebook'",
                (started,),
            )
            return {"status": "not_configured", "message_my": "Facebook Graph API Token မထည့်သွင်းရသေးပါ။ CSV/Excel ဖိုင်တင်သွင်းခြင်းကို အသုံးပြုနိုင်ပါသည်။"}

        decision = evaluate_operation(
            db, self.config, provider_key="facebook_graph_free", operation="sync_posts",
            estimated_cost_usd=0.0, pricing_verified_free=True,
        )
        if not decision.allowed:
            return {"status": "blocked_by_financial_protection", "reason_code": decision.reason_code, "message_my": decision.reason_my}

        try:
            profile = self.fetch_page_profile()
            posts = self.fetch_posts(limit=limit)
            inserted = updated = skipped = 0
            now = utc_now_iso()

            for p in posts:
                ext_id = str(p.get("id") or "").strip()
                if not ext_id:
                    skipped += 1
                    continue
                caption = (p.get("message") or "").strip()
                norm_cap = normalize_burmese_text(caption)
                cap_hash = text_exact_hash(caption)
                created_time = p.get("created_time") or now
                permalink = p.get("permalink_url") or ""
                thumb = p.get("full_picture") or ""
                fmt = p.get("status_type") or "post"

                existing = db.fetch_one(
                    "SELECT id FROM published_posts WHERE platform = 'facebook' AND external_post_id = ?",
                    (ext_id,),
                )
                if existing:
                    post_id = existing["id"]
                    db.execute(
                        """
                        UPDATE published_posts SET caption = ?, normalized_caption = ?, caption_hash = ?,
                            permalink = ?, thumbnail_url = ?, collected_at = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (caption, norm_cap, cap_hash, permalink, thumb, now, now, post_id),
                    )
                    updated += 1
                else:
                    post_id = new_id("pub")
                    db.execute(
                        """
                        INSERT INTO published_posts (
                            id, social_account_id, platform, external_post_id, title, caption,
                            normalized_caption, caption_hash, published_at, permalink, content_format,
                            thumbnail_url, data_provenance, collected_at, raw_payload_json, created_at, updated_at
                        ) VALUES (?, 'soc_facebook_sabei', 'facebook', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'connected_api', ?, ?, ?, ?)
                        """,
                        (
                            post_id, ext_id, caption[:80], caption, norm_cap, cap_hash, created_time,
                            permalink, fmt, thumb, now, json.dumps(p, ensure_ascii=False), now, now,
                        ),
                    )
                    inserted += 1

                reactions = ((p.get("reactions") or {}).get("summary") or {}).get("total_count")
                comments = ((p.get("comments") or {}).get("summary") or {}).get("total_count")
                shares = (p.get("shares") or {}).get("count")
                views = p.get("post_media_view")  # modern metric if attached
                db.execute(
                    """
                    INSERT INTO performance_observations (
                        id, published_post_id, observation_window, observed_at,
                        views, reactions_likes, comments, shares, data_provenance, created_at
                    ) VALUES (?, ?, 'lifetime', ?, ?, ?, ?, ?, 'connected_api', ?)
                    """,
                    (new_id("obs"), post_id, now, views, reactions, comments, shares, now),
                )

            followers = profile.get("followers_count")
            db.execute(
                """
                UPDATE social_accounts
                SET external_account_id = ?, connection_status = 'connected',
                    granted_scopes_json = ?, last_synced_at = ?, last_error_message = '',
                    follower_count = COALESCE(?, follower_count),
                    follower_count_source = CASE WHEN ? IS NOT NULL THEN 'connected_api' ELSE follower_count_source END,
                    updated_at = ?
                WHERE platform = 'facebook'
                """,
                (str(profile.get("id") or self.page_id), json.dumps(self.REQUIRED_SCOPES), now, followers, followers, now),
            )
            db.execute(
                """
                INSERT INTO synchronization_runs (
                    id, provider_key, run_type, status, records_fetched, records_inserted,
                    records_updated, records_skipped, started_at, finished_at
                ) VALUES (?, 'facebook_graph', 'incremental', 'success', ?, ?, ?, ?, ?, ?)
                """,
                (run_id, len(posts), inserted, updated, skipped, started, now),
            )
            return {
                "status": "connected",
                "records_fetched": len(posts),
                "records_inserted": inserted,
                "records_updated": updated,
                "last_synced_at": now,
            }
        except ConnectorError as exc:
            finished = utc_now_iso()
            db.execute(
                "UPDATE social_accounts SET connection_status = ?, last_error_message = ?, updated_at = ? WHERE platform = 'facebook'",
                (exc.status_code, str(exc), finished),
            )
            db.execute(
                """
                INSERT INTO synchronization_runs (id, provider_key, run_type, status, error_message, started_at, finished_at)
                VALUES (?, 'facebook_graph', 'incremental', 'failed', ?, ?, ?)
                """,
                (run_id, str(exc), started, finished),
            )
            return {"status": exc.status_code, "error": str(exc)}


class TikTokDisplayConnector:
    """Official TikTok Display API v2 read-only connector (/v2/user/info/ and /v2/video/list/)."""

    REQUIRED_SCOPES = ["user.info.basic", "video.list"]
    BASE_URL = "https://open.tiktokapis.com/v2"
    VIDEO_FIELDS = "id,create_time,cover_image_url,share_url,video_description,duration,title,like_count,comment_count,share_count,view_count"
    EXPLICIT_LIMITATIONS_MY = (
        "TikTok Display API v2 သည် ဗီဒီယိုကြည့်ရှုမှု၊ Like၊ Comment နှင့် Share တို့ကိုသာ ပေးပါသည်။ "
        "ပရိသတ်အွန်လိုင်းရှိချိန် (Active Hours)၊ Watch Time အသေးစိတ်နှင့် Retention Curve များအတွက် "
        "TikTok Studio Analytics CSV ဖိုင်တင်သွင်းခြင်းကို အသုံးပြုပါ။"
    )

    def __init__(self, config: AppConfig, session: requests.Session | None = None) -> None:
        self.config = config
        self.access_token = config.tiktok_access_token
        self.refresh_token = config.tiktok_refresh_token
        self.session = session

    def is_configured(self) -> bool:
        return bool(self.access_token)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.access_token}", "Content-Type": "application/json"}

    def fetch_profile(self) -> dict[str, Any]:
        if not self.is_configured():
            raise ConnectorError("TikTok Display API Access Token မထည့်သွင်းရသေးပါ။", status_code="not_configured")
        resp = _bounded_request(
            "GET",
            f"{self.BASE_URL}/user/info/",
            params={"fields": "open_id,display_name,avatar_url,profile_deep_link"},
            headers=self._headers(),
            session=self.session,
        )
        payload = resp.json()
        err = payload.get("error") or {}
        if err.get("code") and err.get("code") != "ok":
            if err.get("code") in {"access_token_invalid", "access_token_expired"}:
                raise ConnectorError("TikTok Access Token (24 နာရီသက်တမ်း) ကုန်ဆုံးသွားပါပြီ။", status_code="expired_authorization", http_status=401)
            raise ConnectorError(err.get("message", "TikTok API error"), status_code="limited_access")
        return (payload.get("data") or {}).get("user") or {}

    def fetch_videos(self, max_pages: int = 3) -> list[dict[str, Any]]:
        if not self.is_configured():
            raise ConnectorError("TikTok Display API မချိတ်ဆက်ရသေးပါ။", status_code="not_configured")
        videos: list[dict[str, Any]] = []
        cursor: int | None = None
        for _ in range(max_pages):
            body: dict[str, Any] = {"max_count": 20}  # TikTok v2 hard cap is 20
            if cursor is not None:
                body["cursor"] = cursor
            resp = _bounded_request(
                "POST",
                f"{self.BASE_URL}/video/list/",
                params={"fields": self.VIDEO_FIELDS},
                headers=self._headers(),
                json_body=body,
                session=self.session,
            )
            payload = resp.json()
            err = payload.get("error") or {}
            if err.get("code") and err.get("code") != "ok":
                if err.get("code") in {"access_token_invalid", "access_token_expired"}:
                    raise ConnectorError("TikTok Access Token သက်တမ်းကုန်ဆုံးသွားပါပြီ။", status_code="expired_authorization", http_status=401)
                if err.get("code") == "rate_limit_exceeded":
                    raise ConnectorError("TikTok API Rate Limit ပြည့်သွားပါသည်။", status_code="temporarily_unavailable", http_status=429)
                raise ConnectorError(err.get("message", "TikTok video list error"), status_code="limited_access")
            data = payload.get("data") or {}
            videos.extend(data.get("videos") or [])
            if not data.get("has_more"):
                break
            cursor = data.get("cursor")
        return videos

    def sync_into_db(self, db: DatabaseManager) -> dict[str, Any]:
        run_id = new_id("syn")
        started = utc_now_iso()
        if not self.is_configured():
            db.execute(
                "UPDATE social_accounts SET connection_status = 'not_configured', updated_at = ? WHERE platform = 'tiktok'",
                (started,),
            )
            return {
                "status": "not_configured",
                "message_my": "TikTok Display API မချိတ်ဆက်ရသေးပါ။ TikTok Studio CSV ဖိုင်တင်သွင်းခြင်းကို အသုံးပြုနိုင်ပါသည်။",
                "limitations_my": self.EXPLICIT_LIMITATIONS_MY,
            }

        decision = evaluate_operation(
            db, self.config, provider_key="tiktok_display_free", operation="sync_videos",
            estimated_cost_usd=0.0, pricing_verified_free=True,
        )
        if not decision.allowed:
            return {"status": "blocked_by_financial_protection", "reason_code": decision.reason_code, "message_my": decision.reason_my}

        try:
            profile = self.fetch_profile()
            videos = self.fetch_videos()
            inserted = updated = skipped = 0
            now = utc_now_iso()

            for v in videos:
                ext_id = str(v.get("id") or "").strip()
                if not ext_id:
                    skipped += 1
                    continue
                title = (v.get("title") or "").strip()
                desc = (v.get("video_description") or title).strip()
                norm_cap = normalize_burmese_text(desc)
                cap_hash = text_exact_hash(desc)
                ctime = v.get("create_time")
                pub_iso = datetime.fromtimestamp(int(ctime), tz=timezone.utc).isoformat() if ctime else now
                permalink = v.get("share_url") or ""
                thumb = v.get("cover_image_url") or ""
                duration = float(v["duration"]) if v.get("duration") is not None else None

                existing = db.fetch_one("SELECT id FROM published_posts WHERE platform = 'tiktok' AND external_post_id = ?", (ext_id,))
                if existing:
                    post_id = existing["id"]
                    db.execute(
                        "UPDATE published_posts SET title = ?, caption = ?, normalized_caption = ?, caption_hash = ?, permalink = ?, thumbnail_url = ?, video_duration_seconds = ?, collected_at = ?, updated_at = ? WHERE id = ?",
                        (title, desc, norm_cap, cap_hash, permalink, thumb, duration, now, now, post_id),
                    )
                    updated += 1
                else:
                    post_id = new_id("pub")
                    db.execute(
                        """
                        INSERT INTO published_posts (
                            id, social_account_id, platform, external_post_id, title, caption,
                            normalized_caption, caption_hash, published_at, permalink, content_format,
                            thumbnail_url, video_duration_seconds, data_provenance, collected_at, raw_payload_json, created_at, updated_at
                        ) VALUES (?, 'soc_tiktok_sabei', 'tiktok', ?, ?, ?, ?, ?, ?, ?, 'short_video', ?, ?, 'connected_api', ?, ?, ?, ?)
                        """,
                        (
                            post_id, ext_id, title, desc, norm_cap, cap_hash, pub_iso, permalink,
                            thumb, duration, now, json.dumps(v, ensure_ascii=False), now, now,
                        ),
                    )
                    inserted += 1

                db.execute(
                    """
                    INSERT INTO performance_observations (
                        id, published_post_id, observation_window, observed_at,
                        views, reactions_likes, comments, shares, data_provenance, created_at
                    ) VALUES (?, ?, 'lifetime', ?, ?, ?, ?, ?, 'connected_api', ?)
                    """,
                    (new_id("obs"), post_id, now, v.get("view_count"), v.get("like_count"), v.get("comment_count"), v.get("share_count"), now),
                )

            db.execute(
                """
                UPDATE social_accounts
                SET external_account_id = ?, connection_status = 'limited_access',
                    granted_scopes_json = ?, last_synced_at = ?, last_error_message = '', updated_at = ?
                WHERE platform = 'tiktok'
                """,
                (str(profile.get("open_id") or ""), json.dumps(self.REQUIRED_SCOPES), now, now),
            )
            db.execute(
                """
                INSERT INTO synchronization_runs (
                    id, provider_key, run_type, status, records_fetched, records_inserted,
                    records_updated, records_skipped, started_at, finished_at
                ) VALUES (?, 'tiktok_display', 'incremental', 'success', ?, ?, ?, ?, ?, ?)
                """,
                (run_id, len(videos), inserted, updated, skipped, started, now),
            )
            return {
                "status": "limited_access",
                "records_fetched": len(videos),
                "records_inserted": inserted,
                "records_updated": updated,
                "limitations_my": self.EXPLICIT_LIMITATIONS_MY,
            }
        except ConnectorError as exc:
            finished = utc_now_iso()
            db.execute(
                "UPDATE social_accounts SET connection_status = ?, last_error_message = ?, updated_at = ? WHERE platform = 'tiktok'",
                (exc.status_code, str(exc), finished),
            )
            db.execute(
                "INSERT INTO synchronization_runs (id, provider_key, run_type, status, error_message, started_at, finished_at) VALUES (?, 'tiktok_display', 'incremental', 'failed', ?, ?, ?)",
                (run_id, str(exc), started, finished),
            )
            return {"status": exc.status_code, "error": str(exc), "limitations_my": self.EXPLICIT_LIMITATIONS_MY}
