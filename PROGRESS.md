# PROGRESS.md — SABEI STUDIO v1.2 Final Production Release Log

**Date:** 2026-12-08  
**Project Directory:** `C:\Projects\sabei-studio`  
**Version:** `1.2.0` (`THET SUITE · PRODUCT 002`)  
**Supreme Financial Policy:** Permanent **USD 0.00** maximum additional expenditure (immutable).  
**Recovery Checkpoints:** `.recovery_checkpoint/v1.0/`, `.recovery_checkpoint/v1.1_pre_zero_spend/`, and `.recovery_checkpoint/v1.1_final/` (all gitignored and dockerignored).

## Completed in v1.2 Final Production Release
- [x] Created clean pre-v1.2 recovery checkpoint `.recovery_checkpoint/v1.1_final/`.
- [x] Bumped application version to `1.2.0`.
- [x] **Removed all server-side video processing:** removed `ffmpeg` from `Dockerfile`, removed video transcoding/queues/video upload endpoints (`/api/media/{id}/video-brand`, `/api/media/video-jobs/{id}`), removed `validate_video_bytes`, and updated Image Studio & Diagnostics UI while preserving video scripts, ideas, and TikTok analytics.
- [x] **Upgraded Lightweight Browser-Side Image Studio (`static/js/views/media.js`):** added aspect-ratio cropping & resizing presets (Facebook `4:5`, `1:1`, `16:9` and TikTok `9:16`), Cover vs Fit Frame toggle, Brightness, Contrast, Saturation, real 3×3 unsharp-mask Sharpness, official non-distorted logo controls, Before/After preview, Reset button, Batch branding, and direct download (0 MB server impact).
- [x] **Fixed Supabase Storage Accounting Weakness (`storage_service.py`):** optional `SupabaseStorageBackend` now queries persisted `media_assets` byte totals inside an advisory-locked database transaction rather than volatile in-memory counters; permanent cloud storage & Google Drive remain disabled by default.
- [x] **Made Continue with Google the Primary Authentication Method (`auth_router.py`, `app.js`):** exact two-user server allowlist (`SABEI_THET_GOOGLE_EMAIL` → `technical_admin` / `en`, `SABEI_MOTHER_GOOGLE_EMAIL` → `business_owner` / `my`) with zero-invite auto-provisioning, PKCE `S256`, `openid email profile` scopes only, OIDC `id_token` claim validation, `google_sub` impersonation guard, strict rejection (`403`) of unauthorized/family accounts, and collapsed Emergency Admin Recovery.
- [x] **Hardened Public Privacy & Container Packaging:** stripped all internal DB/storage metadata from public `/api/health`; removed unused heavy dependencies (`pandas`, `networkx`, `itsdangerous`); created `.dockerignore`; added Singapore region + v1.2 Google OAuth env vars to `render.yaml` and `.env.example`; added friendly Burmese cold-start recovery messages to `api.js`.
- [x] **Verified End-to-End:** **40 / 40 automated tests passing** (including live PostgreSQL 16.8 integration), measured active RSS **220–224 MB / 512 MB**, and passed **6-viewport Browser QA** (`1920×1080`, `1440×900`, `1280×720`, `768×1024`, `390×844`, `360×800`) after fixing login button wrapping and calendar year formatting.
- [x] **Final Pre-Deployment Security Correction (Development Frozen):** Replaced payload-only ID token check with official `google-auth` (`verify_oauth2_token`) cryptographic RS256 signature, issuer, audience, mandatory `exp`, `email_verified`, and `sub` verification; strictly blocked enabling optional Supabase permanent cloud storage (`StorageBackendDisabledError` + readiness check) until transactional capacity reservation exists; added real RSA cryptographic regression tests and verified all suites pass.
- [x] Updated all 8 project docs (`README.md`, `AGENTS.md`, `PROGRESS.md`, `SECURITY.md`, `DEPLOYMENT.md`, `TESTING.md`, `USER_GUIDE_MY.md`, `ADMIN_GUIDE_EN.md`) with exact Google OAuth instructions and the 12-step beginner-friendly Manual Deployment Checklist.

## Remaining External Authorization Actions (Manual Deployment Only)
- Publish `C:\Projects\sabei-studio` to a private GitHub repository.
- Provision Supabase Free PostgreSQL (Singapore) and Render Free Web Service (Docker, Singapore).
- Configure free Google Cloud OAuth Web Client ID/Secret with exact Render HTTPS redirect URI and add Thet & Mother as Test Users.
- Verify live Google sign-in from both devices, shared PostgreSQL persistence, unauthorized account rejection, and USD 0.00 plan verification.
