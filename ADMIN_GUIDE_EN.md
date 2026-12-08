# ADMIN_GUIDE_EN.md — SABEI STUDIO v1.2 Technical Administrator Guide (Thet)

## 1. Permanent Zero-Spending Policy (USD 0.00 Max)
- Additional authorized expenditure is permanently locked at **USD 0.00**. Technical Administrator privileges do **not** authorize spending or enabling paid APIs/plans.
- Open **Settings → 🛡️ Financial Protection (\$0.00)** to monitor:
  - Immutable spending cap (`USD 0.00`)
  - **Verified Provider Charges** (`Unverified — no external billing API connected`) separated cleanly from **Estimated App-Initiated Charges** (`USD 0.00`)
  - Daily/monthly free AI quotas and next MMT refresh time
  - Database tables/size, ephemeral temp storage usage, isolated Demo storage usage, and live process RSS memory vs Render's 512 MB ceiling
  - Blocked financial operations log and the one-click **Emergency Disable All External Integrations** kill-switch

## 2. Primary Authentication (Continue with Google) & Emergency Recovery
- Production access is controlled strictly by two environment variables:
  - `SABEI_THET_GOOGLE_EMAIL` → auto-provisions `technical_admin` (default language `en`, greeting `"Hello, Thet! What problems are we creating today?"`)
  - `SABEI_MOTHER_GOOGLE_EMAIL` → auto-provisions `business_owner` (default language `my`, greeting `"မင်္ဂလာပါ မေမေ ❤️"`)
- Neither user needs an invitation or separate password. All other Google accounts (including Google One family members) are rejected with `403 Forbidden`.
- **Emergency Admin Recovery:** Local password sign-in remains tucked inside a collapsed `<details>` block on `/` (or provision via `SABEI_ADMIN_EMAIL`/`SABEI_ADMIN_PASSWORD` or `python app.py bootstrap-admin`).
- **Future Staff Expansion:** Keep `SABEI_ALLOW_STAFF_ONBOARDING=0` during the two-user release. Staff roles and approval workflows remain preserved in the codebase if ever authorized later.

## 3. Database Maintenance, Backups & Recovery
- **Supabase Free Inactivity Notice:** Supabase Free pauses databases after 7 consecutive days of zero queries (data is preserved; resume with one click in Supabase dashboard).
- **Manual Downloadable Backups:** Download credential-free ZIP archives regularly from **Settings → Backup & Demo Mode** (`/api/backup/export`). Never commit backups to Git.
- **Validating & Restoring Backups:** Validate any backup archive via `POST /api/backup/validate` before restoring into an isolated staging DB using `restore_backup_into_isolated_db()`. Never destructively overwrite live production records without a verified snapshot first.
- **Isolated Demo Mode:** Toggleable cleanly by Technical Admin only (`data/sabei_studio_demo.db` + `data/demo_media/`), physically isolated from production PostgreSQL and production storage.

## 4. Updating the Website in the Future
1. Test all changes locally in `C:\Projects\sabei-studio` and run `python -m unittest discover -s tests -v`.
2. Confirm `python app.py check-production` passes with zero billing violations.
3. Push to your private GitHub repository — Render auto-deploys the updated Docker image (`Dockerfile` excludes `ffmpeg` and unused heavy packages) and applies additive SQL migrations automatically on boot.

## 5. Removed & Optional Features
- **Removed in v1.2:** All server-side video uploads, FFmpeg watermarking, and video job queues. (Mother uses her preferred video app with the downloadable official Sabei PNG logo; video scripts & TikTok analytics remain active.)
- **Optional (Disabled by Default):** External Gemini Free Tier API (`SABEI_GEMINI_ENABLED=0`), Facebook Graph API v22+, TikTok Display API v2 (manual CSV/Excel imports work immediately), and Google Drive Archive (`SABEI_GOOGLE_DRIVE_ENABLED=0`).
