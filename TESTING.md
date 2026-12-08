# TESTING.md — SABEI STUDIO v1.2 Final Verification, Benchmarks & Six-Viewport QA Report

> **PERMANENT ZERO SPENDING POLICY:** All tests, benchmarks, live PostgreSQL 16.8 integration runs, and browser QA executed locally at **USD 0.00**. No paid APIs or external accounts were touched.

## 1. Automated Regression Suite — 40 / 40 PASSING (`47.95s`)

Command executed:
```powershell
$env:SABEI_TEST_POSTGRES_URL = "postgresql://postgres:<test-pass>@127.0.0.1:55432/postgres"
python -m unittest discover -s tests -v
```

| Test Module | Tests | Coverage | Result |
| :--- | :---: | :--- | :---: |
| `tests/test_v12_final_release.py` | 5 | Privacy-safe `/api/health` (`v1.2.0`), official `google-auth` RS256 cryptographic ID token verification (real 2048-bit RSA test keypair: valid cert passes; wrong key, tampered payload, missing `exp`, expired token, wrong `aud`, wrong `iss`, unverified email, missing `id_token` all rejected), PKCE `S256` & OAuth state checks, zero-invite auto-provisioning for Thet (`en`, `technical_admin`) & Mother (`my`, `business_owner`), unauthorized/family rejection (`403`), emergency admin recovery, removal of server video endpoints, and hard block (`StorageBackendDisabledError` + readiness failure) on optional Supabase permanent storage | **PASS** |
| `tests/test_financial_protection_and_audit.py` | 11 | All 15 Section 28 Financial Protection regression tests, pre-write storage caps (`HTTP 507`), ephemeral temp cleanup, Demo vs Production storage isolation, PostgreSQL advisory lock SQL emission, emergency disable switch, and live RSS memory check | **PASS** |
| `tests/test_real_postgres_integration.py` | 1 | **Live PostgreSQL 16.8 Integration Test:** full migrations (`001`–`003`, 43 tables) + idempotency, 6-thread concurrent bootstrap race, 10-thread concurrent AI quota race, 5-thread concurrent draft edit (`ConcurrencyConflictError`), approval transition, SQLite → PostgreSQL migration, Backup ZIP export & isolated restore, and full restart persistence | **PASS** |
| `tests/test_v11_production_regressions.py` | 9 | All 18 v1.1 approval state machine, evidence-backed legal review, optimistic concurrency, CSRF, future staff expansion RBAC, final admin protection, and private storage tests | **PASS** |
| `tests/test_auth_and_security.py` | 2 | Private login gate, scrypt auth, RBAC, SSRF, and prompt-injection defenses | **PASS** |
| `tests/test_content_calendar_legal.py` | 2 | Legal gate, **ဂရန်** spelling enforcement, revisions, Yangon TZ calendar | **PASS** |
| `tests/test_e2e_founder_workflow.py` | 1 | Complete 20-step founder daily workflow | **PASS** |
| `tests/test_similarity_decisions_ai_media.py` | 5 | Burmese similarity, MCDA/TOPSIS/Pareto/Knapsack DP, image branding, tutorials, backup | **PASS** |
| `tests/test_social_imports_analytics.py` | 4 | CSV/Excel imports, missing-value honesty, connectors, Empirical Bayes posting times | **PASS** |
| **Total** | **40** | **All Automated Suites (SQLite + Live PostgreSQL 16.8)** | **40 / 40 OK** |

## 2. Measured Resource & Latency Benchmarks (Section 20 — Target: Render Free 512 MB RAM)

| Metric | Measured Value | Target / Ceiling |
| :--- | :---: | :---: |
| Cold startup RSS memory | **219.98 MB** | `< 512 MB` (43.0%) |
| Normal application RSS memory | **222.89 MB** | `< 512 MB` (43.5%) |
| Peak memory during analytics (demo corpus) | **223.09 MB** (`+0.20 MB`) | `< 512 MB` (43.6%) |
| Server Pillow 1600×1200 image delta | **`+0.68 MB`** (223.77 MB total) | Browser Canvas uses **0 MB** server RAM |
| PostgreSQL connection pool | `min=1`, `max=6` | Safe for Supabase Free pool limits |
| Typical response time — `/api/health` | **54.0 ms** (first call) | Sub-second |
| Typical response time — `/api/calendar` | **9.0 ms** | Sub-second |
| Typical response time — `/api/analytics/dashboard` | **22.2 ms** | Sub-second |
| Typical response time — `/api/dashboard/home` | **110.3 ms** | Sub-second |

## 3. Six-Viewport Live Browser QA (`http://127.0.0.1:8091` — Both Roles)
- **Viewports Tested:** `1920×1080`, `1440×900`, `1280×720`, `768×1024`, `390×844`, `360×800`
- **JS Console Errors:** `0` | **HTTP 5xx Responses:** `0` | **Horizontal Overflow:** `0px` across all 6 viewports
- **Primary Google OAuth Login Screen:** Prominent two-line `Continue with Google` button fits cleanly with 0px overflow at both `360×800` and `1440×900`; Emergency Admin Recovery neatly collapsed; zero public registration controls.
- **Mother (`business_owner`):** Exact greeting `မင်္ဂလာပါ မေမေ ❤️`, progressive disclosure on Home, Browser-Side Image Studio with aspect presets/crop/brightness/contrast/saturation/sharpness/reset/download and zero server video controls, Calendar year header clean (`2026 - 12`), Burmese tutorials with free-vs-paid warnings and zero Google Flow/CapCut tutorials.
- **Thet (`technical_admin`):** Exact greeting `Hello, Thet! What problems are we creating today?`, Financial Protection dashboard separating `Verified Provider Charges: Unverified` from `Estimated App Charges: USD 0.00`, Diagnostics confirming `Server Video Processing: Removed`.

## 4. Not Yet Live-Verified (Awaiting External Credentials / Hosting)
- Live Google Cloud OAuth round-trip against Google's production OAuth servers (verified locally via mocked PKCE + `id_token` + `/v1/userinfo` flows).
- Live Render Free Docker build & HTTPS wake-up + live Supabase Free PostgreSQL project connection (verified locally against live PostgreSQL 16.8).
- Live Meta Facebook Graph API v22+ & TikTok Display API v2 sync (manual CSV/Excel imports verified).
