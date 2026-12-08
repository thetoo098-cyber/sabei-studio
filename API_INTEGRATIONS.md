# API_INTEGRATIONS.md — Official External Integrations & Guardrails

## 1. Facebook Graph API (Official Meta API — v22.0+)
- **Target Official Page:** `https://www.facebook.com/sabei.realestate1`
- **Connector Module:** `sabei_studio/services/social_connectors.py` (`FacebookGraphConnector`)
- **Required Read-Only Scopes:** `pages_show_list`, `pages_read_engagement`, `read_insights`
- **Current Modern Metrics (v22+ Verified):**
  - Uses `post_media_view`, `page_media_view`, `page_views_total`, and `page_follows` (avoiding deprecated legacy `page_impressions`, `post_impressions`, and `page_fans` which raise `(#100) Invalid metric error` on v22+).
- **Reliability & Safety:** Pagination (`paging.next`), bounded retries, HTTP `401/403` and Graph code `190/102` expiry handling (`expired_authorization`), HTTP `429` rate-limit handling, and zero automatic external publishing.
- **Current Status:** Implemented and unit-tested against controlled fixtures; **awaiting owner Meta Developer App Review & Page Admin OAuth token** in environment variables (`FACEBOOK_PAGE_ID`, `FACEBOOK_ACCESS_TOKEN`).
- **Working Fallback Today:** Export CSV/Excel from Meta Business Suite (`Insights -> Content -> Export`) and import in Sabei Studio's **Data Import Centre**.

## 2. TikTok Display API v2 (Official)
- **Target Official Account:** `https://www.tiktok.com/@sabei2017`
- **Connector Module:** `sabei_studio/services/social_connectors.py` (`TikTokDisplayConnector`)
- **Endpoints & Scopes:**
  - `GET https://open.tiktokapis.com/v2/user/info/` (`user.info.basic`)
  - `POST https://open.tiktokapis.com/v2/video/list/` (`video.list`, `max_count: 20` hard cap, cursor pagination)
- **Documented Platform Limitations:**
  - User Access Tokens expire every **24 hours** (Refresh Tokens last 365 days).
  - Standard Display API v2 returns public video metadata + `view_count`, `like_count`, `comment_count`, `share_count`, and does **not** return audience active hours, full watch-time analytics, or retention curves.
  - Connected TikTok accounts are therefore honestly labeled `limited_access`.
- **Current Status:** Implemented and unit-tested against controlled fixtures; **awaiting TikTok Developer App approval & OAuth tokens** (`TIKTOK_ACCESS_TOKEN`, `TIKTOK_REFRESH_TOKEN`).
- **Working Fallback Today:** Export CSV from **TikTok Studio → Analytics → Download Data** and upload via the Data Import Centre.

## 3. AI Provider Architecture (`$0` Monthly Budget Default)
- **Local Functional Mode (Always Active, `$0`):** Deterministic Burmese writing templates, real DB RAG retrieval, historical similarity comparison, analytics summarization, and tutorial guidance. Works 100% offline.
- **External ChatGPT & Gemini Prompt Handoff (Always Active, `$0`):** Auto-generates complete Burmese-explained prompts (writing, property-safe photo enhancement, Canva, NoLang, Google AI Studio) with copy + external website link. Explicitly labeled as manual handoff, never disguised as direct API access.
- **Optional Google Gemini API (`SABEI_GEMINI_ENABLED=1` + `GEMINI_API_KEY`):** Disabled by default (`SABEI_AI_MONTHLY_BUDGET_USD=0`). Handles HTTP `429` quota exhaustion gracefully by falling back to Local Functional Mode with a clear Burmese notice.
- **Optional Local Ollama (`SABEI_OLLAMA_ENABLED=1`):** Optional developer/local host integration; never required for the founder.
- **Permanently Excluded:** **Google Flow** is strictly blocked in code, UI, tutorials, and prompt generation. Direct paid image generation APIs remain disabled by default.

## 4. Official Sabei Website Resource Sync (`https://sabei-real-estate.ai.studio/`)
- **Read-Only Discovery:** Initialized official logo (`512x512` JPG + outer-margin transparent PNG), brand palette, company history, 6 services, 6 core values, 4 phone lines, and North Dagon office address with exact provenance timestamps.
- **Non-Destructive Updates:** `/api/website-sync/check` queues proposed diffs into `website_sync_reviews` without ever overwriting manually approved company info or modifying the public website.
