# ARCHITECTURE.md — SABEI STUDIO v1.0 System Architecture

## 1. High-Level Overview
Sabei Studio uses a clean, modular, zero-bundler web architecture designed to run smoothly on both local Windows/macOS/Linux machines and **\$0/month free HTTPS cloud infrastructure** (Render Free Web Service + Supabase Free Tier PostgreSQL):

```text
Browser (Phone / Tablet / Desktop — Zero Installs)
   │  HTTPS + HttpOnly Session Cookie
   ▼
FastAPI Backend (sabei_studio/web.py)
   ├── Static ES2022 SPA (static/index.html, css/tokens.css, js/views/*)
   ├── Security Middleware (Headers, CORS, Rate Limiting, Server-Side RBAC)
   ├── 5 REST Routers (auth, dashboard, content/calendar, social/analytics, ai/knowledge/media/admin)
   └── 11 Domain Services
        ├── content_service.py      (Lifecycle, Legal Gate, ဂရန် check, ZIP export)
        ├── calendar_service.py     (Month/Agenda views, Rescheduling, Optimizer bridge)
        ├── social_connectors.py    (Official Meta Graph v22+ & TikTok Display v2)
        ├── import_service.py       (CSV / XLSX / JSON column mapping & validation)
        ├── similarity_engine.py    (Burmese N-gram TF-IDF, RapidFuzz, dHash)
        ├── decision_engine.py      (MCDA, TOPSIS, Pareto, Exact 0/1 Knapsack DP)
        ├── analytics_engine.py     (Metrics, Empirical Bayes Timing, Forecasting, Clustering, Experiments)
        ├── recommendation_service.py (Daily 3+ options, Proactive Suggestions)
        ├── ai_service.py           (Modular Providers, Prompt Generator, စံပယ် AI လက်ထောက်)
        ├── knowledge_research_service.py (KB, SSRF-safe Research, Website Sync Review)
        ├── media_service.py        (Pillow Retouching, Official/Smart Logo, FFmpeg Video)
        ├── tutorial_service.py     (9 Burmese Tutorials, Conversational Assistant)
        └── report_backup_service.py (Burmese PDF/XLSX/CSV Reports, Safe ZIP Backup)
   │
   ▼
Persistence Layer (sabei_studio/db.py)
   ├── Production DB: data/sabei_studio.db (SQLite local) or DATABASE_URL (Supabase PostgreSQL)
   ├── Isolated Demo DB: data/sabei_studio_demo.db (physically separate; NEVER mixes with production)
   └── Filesystem Media: data/brand_assets/, data/uploads/ (originals untouched) + processed/
```

## 2. Database Schema (`migrations/001_initial_schema.sql`)
37 normalized relational tables covering Users, Roles, Invitations, Sessions, Business Profiles, Brand Assets, Social Accounts, Published Posts, Performance Observations, Analytics Snapshots, Content Campaigns, Content Drafts, Content Revisions, Calendar Entries, Media Assets, Media Revisions, Recommendations, Recommendation Feedback, Similarity Matches, Knowledge Entries & Revisions, Research Sources & Articles, Tutorials & Steps, Experiments & Observations, Customer Inquiries, Consultation Outcomes, Notifications, Integration Configurations, Synchronization Runs, Audit Events, Application Settings, AI Usage Logs, Website Sync Reviews, and Schema Migrations.

## 3. Replaceability & Modularity
- Every external connector (`FacebookGraphConnector`, `TikTokDisplayConnector`, Gemini REST, Ollama) is isolated behind its own module so providers can be swapped or upgraded independently.
- Frontend uses pure standard ES modules + CSS custom properties (`tokens.css`) — no fragile build pipeline required, while remaining trivially deployable on Cloudflare Pages / Vercel or served directly by FastAPI.
