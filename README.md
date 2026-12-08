# SABEI STUDIO v1.2 (`THET SUITE · PRODUCT 002`) — Final Production Release

**Burmese Name:** စံပယ် လူမှုကွန်ရက်နှင့် အကြောင်းအရာ စီမံခန့်ခွဲရေးစနစ်  
**Organization:** စံပယ် အိမ်ခြံမြေအကျိုးဆောင်နှင့် ဥပဒေကုမ္ပဏီ (Sabei Real Estate & Legal — est. 2017, North Dagon, Yangon)  
**Official Channels:** [Website](https://sabei-real-estate.ai.studio/) · [Facebook](https://www.facebook.com/sabei.realestate1) · [TikTok](https://www.tiktok.com/@sabei2017)

> **PERMANENT ZERO SPENDING POLICY:** Maximum authorized additional expenditure is **USD 0.00** across all development, testing, hosting, storage, and integrations. If the choice is between an unavailable feature and an unexpected charge, Sabei Studio always chooses the unavailable feature.

**SABEI STUDIO v1.2** is a lightweight, secure, independently hosted HTTPS Burmese marketing intelligence and content management platform prepared for its initial two-user release to **Thet** (Technical Administrator) and **Mother** (Business Owner & Founder). It is completely isolated from B.R.O.K.I.E. (`C:\Projects\job-bot`) and the public Sabei Real Estate website.

---

## What's New in v1.2 Final Production Release
- **Primary "Continue with Google" Sign-In (Exact Two-User Allowlist):** Neither Thet nor Mother needs a separate Sabei Studio password or manual invitation. Configure `SABEI_THET_GOOGLE_EMAIL` and `SABEI_MOTHER_GOOGLE_EMAIL` alongside free Google OAuth 2.0 (`openid email profile`, PKCE `S256`, ID token & subject-ID validation). Roles and default languages auto-assign cleanly (`Thet` → Technical Administrator / `en`, `Mother` → Business Owner / `my`); all other Google accounts (including Google One family members) are strictly denied (`403`). Emergency Admin Recovery remains tucked safely behind a collapsed disclosure.
- **Server-Side Video Processing Removed:** Removed FFmpeg, video transcoding, video upload endpoints, and video processing queues to cut container size and RAM usage. Mother edits videos directly in her own video app using the downloadable official Sabei PNG logo, while Sabei Studio preserves full TikTok analytics, video scripts, content ideas, and historical video link tracking.
- **Lightweight Browser-First Image Studio:** Official Sabei logo placement (never distorted), adjustable size & opacity, position, Facebook (`4:5`, `1:1`, `16:9`) & TikTok (`9:16`) aspect-ratio cropping/resizing, Cover vs Fit Frame, Brightness, Contrast, Saturation, Sharpness, Before/After preview, Reset, Batch branding, and direct download — running 100% inside the browser with **0 MB** server RAM/storage impact.
- **Minimal Storage Strategy & DB-Persisted Storage Accounting:** Structured business data lives in PostgreSQL (Supabase Free Tier). Permanent cloud media storage and optional Google Drive remain **disabled by default**. Optional Supabase storage accounting now queries the database under advisory locks rather than relying on volatile in-memory counters.
- **Privacy-Safe `/api/health` & Slimmer Container:** Public `/api/health` returns only `{"status":"ok","app":"SABEI STUDIO","version":"1.2.0"}`. Removed unused heavy packages (`pandas`, `networkx`, `itsdangerous`) and added `.dockerignore`. Measured active RAM is **~220–224 MB** (less than half of Render Free Tier's 512 MB limit).
- **Verified End-to-End:** **40 / 40 automated tests passing** (including live PostgreSQL 16.8 concurrency, migration, backup restore, and restart persistence) and **6-viewport Browser QA** (`1920×1080`, `1440×900`, `1280×720`, `768×1024`, `390×844`, `360×800`) passing with **0 console errors**, **0 HTTP 5xx**, and **0px horizontal overflow**.

---

## Quick Start (Local Development)

```powershell
# 1. Install genuinely free dependencies
pip install -r requirements.txt

# 2. Run local development server (SQLite + browser Image Studio)
python app.py serve --host 127.0.0.1 --port 8080

# 3. Verify production readiness before cloud deployment
python app.py check-production --verify-live

# 4. Run full automated regression suite (40 tests; set SABEI_TEST_POSTGRES_URL for live Postgres)
python -m unittest discover -s tests -v
```

---

## Documentation Index
- [`DEPLOYMENT.md`](DEPLOYMENT.md) — Complete 12-step beginner-friendly HTTPS deployment & Google OAuth setup guide (USD 0.00)
- [`SECURITY.md`](SECURITY.md) — Permanent USD 0.00 financial protection, Google OAuth allowlist, CSRF, RBAC, and privacy architecture
- [`TESTING.md`](TESTING.md) — 40/40 automated tests (SQLite + live PostgreSQL 16.8), resource benchmarks, and 6-viewport Browser QA
- [`USER_GUIDE_MY.md`](USER_GUIDE_MY.md) — Natural Burmese daily guide for Mother
- [`ADMIN_GUIDE_EN.md`](ADMIN_GUIDE_EN.md) — Technical Administrator operations, backup/recovery, and future update guide for Thet
- [`ARCHITECTURE.md`](ARCHITECTURE.md) — System design and 43-table relational schema
- [`API_INTEGRATIONS.md`](API_INTEGRATIONS.md) — Official free Facebook Graph v22+, TikTok Display v2, and AI guardrails
- [`ALGORITHMS.md`](ALGORITHMS.md) — MCDA, TOPSIS, Pareto, Knapsack DP, Burmese similarity, Empirical Bayes, and statistical guardrails
- [`PROGRESS.md`](PROGRESS.md) — Full v1.0 → v1.1 → v1.2 milestone log
- [`AGENTS.md`](AGENTS.md) — Permanent zero-spending policy and coding agent boundaries
