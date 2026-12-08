# AGENTS.md — SABEI STUDIO v1.2 Permanent Rules & Agent Handoff

## Supreme Financial Policy (PERMANENT & NONNEGOTIABLE)
- **Maximum Authorized Additional Expenditure: USD 0.00.**
- This rule takes precedence over every other feature, deadline, or technical instruction across all current and future versions of Sabei Studio.
- **Zero Paid Pathways:** Never reintroduce `allow_paid_apis`, variable spending budgets, paid fallback models, credit purchases, paid hosting, paid domains, paid email/SMS, paid plugins, paid retouching APIs, or cloud billing activation.
- **Deny-by-Default Financial Guard:** Every external operation must pass `sabei_studio/services/financial_guard.py` (`evaluate_operation`). If pricing, billing status, or remaining free capacity cannot be reliably established, block the operation and offer a free local alternative.
- **External AI Disabled by Default:** Never represent a config flag as independent verification of an external provider's billing status. Never display an unverified external invoice as confirmed USD 0.00.
- **If the choice is between an unavailable feature and an unexpected charge, ALWAYS choose the unavailable feature.**

## Strict Workspace & Architecture Boundaries
1. **Exclusive Directory:** All development and file modifications must occur strictly within `C:\Projects\sabei-studio`.
2. **B.R.O.K.I.E. Read-Only:** Never modify any file, database, config, or scheduled task in `C:\Projects\job-bot`.
3. **Public Website Untouched:** Never modify or redeploy `https://sabei-real-estate.ai.studio/`.
4. **Recovery Checkpoints:** `.recovery_checkpoint/` holds local recovery snapshots and is excluded from Git & Docker images via `.gitignore` and `.dockerignore`.
5. **No Server Video Processing:** Server-side FFmpeg, video transcoding, video uploads, and video queues are permanently removed in v1.2. Do not reintroduce them. Keep browser-side Canvas image branding as the primary Image Studio workflow.
6. **Primary Google OAuth Two-User Release:** Keep `SABEI_ALLOW_STAFF_ONBOARDING=0` by default (Thet & Mother only via `SABEI_THET_GOOGLE_EMAIL` and `SABEI_MOTHER_GOOGLE_EMAIL`), preserving `staff_member` role architecture for future expansion.
7. **Minimal Storage Default:** Keep `SABEI_PERMANENT_STORAGE_ENABLED=0` and `SABEI_GOOGLE_DRIVE_ENABLED=0` by default. Keep Demo storage (`data/demo_media/`) physically isolated from production storage (`data/tmp_media/`).
8. **Public Health Privacy:** Public `/api/health` must return only minimal liveness metadata (`status`, `app`, `version`) — never internal DB, storage, or business details.
9. **Never Weaken Security or Locking Guards:** Preserve PostgreSQL `pg_advisory_xact_lock` + `FOR UPDATE` locks, OIDC ID token & `google_sub` validation, approval state machine, legal evidence checks, CSRF, and non-fallback production PostgreSQL checks.

## Key Entrypoints & Commands
- `app.py` — CLI: `serve`, `bootstrap-admin`, `invite`, `seed-demo`, `migrate-to-postgres`, `check-production [--verify-live]`
- `migrations/` — `001_initial_schema.sql`, `002_v11_production_upgrade.sql`, `003_v11_zero_spend_and_drive.sql`, `supabase_postgres.sql`
- `tests/` — 40 automated tests (`python -m unittest discover -s tests -v`; set `SABEI_TEST_POSTGRES_URL` for live PostgreSQL integration testing)
