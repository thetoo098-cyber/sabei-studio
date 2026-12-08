"""Comprehensive Financial Protection (Section 28), Security (Section 27) & Audit Corrections Test Suite.

Proves all 15 mandatory Financial Protection regression requirements + all independent audit fixes:
- USD 0.00 immutable spending cap & removal of all paid AI pathways
- Deny-by-default FinancialGuard (paid providers, unknown pricing, quota exhaustion, concurrency)
- Enforced storage byte caps BEFORE writing uploads (Audit #2)
- Strict production credential & billing-env validation (Audit #3)
- Complete Production vs Demo storage isolation (Audit #6)
- Ephemeral media default & TTL auto-cleanup (Audit #5)
- Optional Google Drive disabled by default & storage-capacity guard (Sections 13 & 14)
- Genuine PostgreSQL advisory lock SQL emission (Audit #1)
- Process RSS memory measurement well under 512 MB free host limit (Audit #7)
- Two-user initial release (Thet & Mother), exact personalized greetings, Google OAuth strict allowlist
"""

from __future__ import annotations

import io
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from PIL import Image

from sabei_studio.config import AppConfig
from sabei_studio.db import DatabaseManager, migrate_sqlite_to_target, new_id, utc_now_iso
from sabei_studio.routers.auth_router import resolve_allowlisted_google_user
from sabei_studio.security import ROLE_BUSINESS_OWNER, ROLE_STAFF_MEMBER, ROLE_TECHNICAL_ADMIN
from sabei_studio.services.ai_service import consume_ai_quota, generate_content_draft_with_ai
from sabei_studio.services.analytics_engine import build_analytics_dashboard
from sabei_studio.services.financial_guard import (
    PERMANENT_MAX_ADDITIONAL_SPEND_USD,
    evaluate_operation,
    set_emergency_integrations_disabled,
)
from sabei_studio.services.google_drive_service import archive_bytes_to_google_drive, get_google_drive_status
from sabei_studio.services.media_service import cleanup_expired_ephemeral_media, process_image_asset, save_uploaded_media
from sabei_studio.services.recommendation_service import generate_daily_recommendations
from sabei_studio.services.resource_guard import get_process_memory_metrics
from sabei_studio.services.storage_service import LocalStorageBackend, StorageLimitExceededError
from sabei_studio.web import create_app


def _make_png_bytes(width: int = 320, height: int = 240, color=(40, 110, 75)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _csrf(client: TestClient) -> dict[str, str]:
    tok = client.cookies.get("sabei_csrf") or ""
    return {"X-CSRF-Token": tok}


class TestFinancialProtectionAndAudit(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name)
        self.cfg = AppConfig(
            env="development",
            data_dir=self.data_dir,
            database_url="",
            cookie_secure=False,
            csrf_enabled=True,
            allow_staff_onboarding=False,  # Two-user initial release default!
            permanent_storage_enabled=False,  # Ephemeral default!
            google_drive_enabled=False,  # Disabled by default!
            ai_employee_daily_limit=3,
            ai_company_daily_limit=5,
            ai_monthly_request_limit=20,
        )
        self.app = create_app(self.cfg)
        self.client = TestClient(self.app)
        self._bootstrap_two_users()

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _bootstrap_two_users(self) -> None:
        r = self.client.post(
            "/api/auth/bootstrap",
            json={
                "email": "thet@sabei.test",
                "password": "ThetPassword123!",
                "display_name": "Thet",
                "preferred_address": "Thet",
            },
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.thet_user = r.json()["user"]
        self.thet_cookies = dict(self.client.cookies)

        # Thet invites Mother (Business Owner — 2nd authorized user)
        inv = self.client.post(
            "/api/auth/invitations",
            headers=_csrf(self.client),
            json={
                "invitee_name": "Mother",
                "preferred_address": "မေမေ",
                "invitee_email": "mother@sabei.test",
                "role_key": ROLE_BUSINESS_OWNER,
            },
        )
        self.assertEqual(inv.status_code, 200, inv.text)
        mother_client = TestClient(self.app)
        m_res = mother_client.post(
            "/api/auth/invitations/redeem",
            json={
                "token": inv.json()["invite_token"],
                "email": "mother@sabei.test",
                "password": "MotherPassword123!",
                "display_name": "Mother",
                "preferred_address": "မေမေ",
            },
        )
        self.assertEqual(m_res.status_code, 200, m_res.text)
        self.mother_user = m_res.json()["user"]
        self.mother_client = mother_client

    # ------------------------------------------------------------------
    # Section 28 Tests 1, 2, 4, 5, 8, 13: FinancialGuard & Zero-Spend Policy
    # ------------------------------------------------------------------

    def test_01_02_paid_providers_and_unknown_pricing_blocked(self) -> None:
        db = self.app.state.prod_db
        # (1) Paid & banned providers strictly rejected
        for prov in ("openai_paid", "google_flow", "midjourney", "paid_retouch_api", "unknown_vendor"):
            dec = evaluate_operation(db, self.cfg, provider_key=prov, operation="generate", user_id=self.thet_user["id"])
            self.assertFalse(dec.allowed, f"{prov} must be blocked")

        # (2) Unknown pricing on allowlisted external provider causes block (deny-by-default!)
        dec_unk = evaluate_operation(
            db, self.cfg, provider_key="gemini_api_free", operation="generate_content",
            user_id=self.thet_user["id"], estimated_cost_usd=None, pricing_verified_free=None,
        )
        self.assertFalse(dec_unk.allowed)
        self.assertEqual(dec_unk.reason_code, "unknown_pricing_blocked")

        # Nonzero estimated cost rejected even for allowlisted provider
        dec_cost = evaluate_operation(
            db, self.cfg, provider_key="gemini_api_free", operation="generate_content",
            user_id=self.thet_user["id"], estimated_cost_usd=0.01, pricing_verified_free=True,
        )
        self.assertFalse(dec_cost.allowed)
        self.assertEqual(dec_cost.reason_code, "nonzero_cost_blocked")

        # Prohibited financial transactions rejected
        for op in ("purchase_credits", "upgrade_subscription", "enable_billing", "boost_post"):
            dec_op = evaluate_operation(db, self.cfg, provider_key="local_functional", operation=op)
            self.assertFalse(dec_op.allowed)
            self.assertEqual(dec_op.reason_code, "prohibited_financial_transaction")

        # Verify blocked operations recorded in DB
        cnt = db.fetch_one("SELECT COUNT(*) AS c FROM financial_blocked_operations")["c"]
        self.assertGreaterEqual(cnt, 10)

    def test_04_05_08_paid_fallback_and_billing_controls_impossible(self) -> None:
        self.assertEqual(PERMANENT_MAX_ADDITIONAL_SPEND_USD, 0.0)
        self.assertEqual(self.cfg.ai_monthly_budget_usd, 0.0)

        # (5) Even Technical Admin cannot activate paid APIs or nonzero budget via API
        r_paid = self.client.put(
            "/api/admin/ai-controls",
            headers=_csrf(self.client),
            json={"allow_paid_apis": True, "monthly_budget_usd": 10.0},
        )
        self.assertEqual(r_paid.status_code, 403)

        # (8) Mother cannot access Financial Protection dashboard or modify controls
        self.assertEqual(self.mother_client.get("/api/admin/financial-protection").status_code, 403)
        self.assertEqual(
            self.mother_client.put(
                "/api/admin/financial-protection/emergency-switch",
                headers=_csrf(self.mother_client),
                json={"emergency_integrations_disabled": True},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.mother_client.put(
                "/api/admin/ai-controls",
                headers=_csrf(self.mother_client),
                json={"company_daily_limit": 500},
            ).status_code,
            403,
        )

        # (4) Gemini with key set but unverified free tier cannot fire external call or paid fallback
        cfg_unv = AppConfig(
            env="development", data_dir=self.data_dir,
            gemini_enabled=True, gemini_api_key="fake-key", gemini_free_tier_verified=False,
        )
        with patch("sabei_studio.services.ai_service.requests.post") as mock_post:
            res = generate_content_draft_with_ai(
                self.app.state.prod_db, cfg_unv, topic="ဂရန်မြေ စစ်ဆေးခြင်း", user_id=self.thet_user["id"]
            )
            mock_post.assert_not_called()
            self.assertEqual(res["provider_used"], "local_functional")

    def test_03_06_07_14_15_quota_exhaustion_concurrency_and_core_usability(self) -> None:
        db = self.app.state.prod_db
        # Save unfinished draft before exhausting quota (Test 14: existing work must survive!)
        drf = self.mother_client.post(
            "/api/content/drafts",
            headers=_csrf(self.mother_client),
            json={"title": "မေမေ၏ လုပ်လက်စ မူကြမ်း", "platform": "facebook", "caption_my": "အရေးကြီးမှတ်စု"},
        )
        self.assertEqual(drf.status_code, 200)
        draft_id = drf.json()["draft"]["id"]

        # (7) Concurrent AI quota reservation: 10 threads race against employee daily cap = 3
        results: list[bool] = []
        lock = threading.Lock()

        def worker() -> None:
            ok, _, _ = consume_ai_quota(db, self.cfg, user_id=self.mother_user["id"], operation="concurrent_test")
            with lock:
                results.append(ok)

        threads = [threading.Thread(target=worker) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(results.count(True), 3, f"Expected strictly 3 successes, got {results}")
        self.assertEqual(results.count(False), 7)

        # (3) Exhausted quota blocks further requests with clear refresh time & free alternative
        ok_after, msg_after, meta_after = consume_ai_quota(db, self.cfg, user_id=self.mother_user["id"])
        self.assertFalse(ok_after)
        self.assertIn("next_refresh_at", meta_after)
        self.assertTrue(meta_after.get("free_alternative_my"))

        # (14) Unfinished draft survived intact!
        got = self.mother_client.get(f"/api/content/drafts/{draft_id}")
        self.assertEqual(got.status_code, 200)
        self.assertEqual(got.json()["draft"]["caption_my"], "အရေးကြီးမှတ်စု")

        # (15) Core platform remains 100% functional even with Emergency AI Disable Switch ON!
        self.client.put(
            "/api/admin/ai-controls",
            headers=_csrf(self.client),
            json={"emergency_disabled": True},
        )
        home_r = self.mother_client.get("/api/dashboard/home")
        self.assertEqual(home_r.status_code, 200)
        self.assertTrue(len(home_r.json()["daily_recommendations"]) >= 1)
        cal_r = self.mother_client.get("/api/calendar")
        self.assertEqual(cal_r.status_code, 200)
        bkp_r = self.mother_client.get("/api/backup/export")
        self.assertEqual(bkp_r.status_code, 200)

    def test_13_emergency_integrations_disable_switch(self) -> None:
        db = self.app.state.prod_db
        r = self.client.put(
            "/api/admin/financial-protection/emergency-switch",
            headers=_csrf(self.client),
            json={"emergency_integrations_disabled": True},
        )
        self.assertEqual(r.status_code, 200)

        for ext_prov in ("gemini_api_free", "google_oauth_free", "facebook_graph_free", "tiktok_display_free", "google_drive_existing"):
            dec = evaluate_operation(
                db, self.cfg, provider_key=ext_prov, operation="test",
                estimated_cost_usd=0.0, pricing_verified_free=True,
            )
            self.assertFalse(dec.allowed)
            self.assertEqual(dec.reason_code, "emergency_integrations_disabled")

        # Financial Protection dashboard accurately separates Verified (None) vs Estimated (0.0)
        fp = self.client.get("/api/admin/financial-protection").json()
        self.assertEqual(fp["configured_monthly_spending_limit_usd"], 0.0)
        self.assertFalse(fp["verified_provider_charges"]["available"])
        self.assertIsNone(fp["verified_provider_charges"]["verified_amount_usd"])
        self.assertEqual(fp["estimated_app_initiated_charges"]["estimated_amount_usd"], 0.0)
        self.assertTrue(fp["emergency_integrations_disabled"])

    # ------------------------------------------------------------------
    # Audit #2, #5, #6 & Section 28 Tests 9, 10, 11: Storage Caps, Demo Isolation, TTL & Google Drive
    # ------------------------------------------------------------------

    def test_09_11_enforced_storage_limit_before_upload_and_temp_cleanup(self) -> None:
        # Audit #2: Hard byte cap enforced BEFORE writing bytes!
        tiny_storage = LocalStorageBackend(
            self.data_dir / "tiny_tmp", max_storage_bytes=1200, is_ephemeral=True, is_demo=False, ttl_minutes=30
        )
        self.app.state.prod_storage = tiny_storage
        self.app.state.storage = tiny_storage

        png_bytes = _make_png_bytes(600, 600)
        self.assertGreater(len(png_bytes), 1200)

        r = self.mother_client.post(
            "/api/media/upload",
            headers=_csrf(self.mother_client),
            files={"file": ("big_house.png", png_bytes, "image/png")},
        )
        self.assertEqual(r.status_code, 507, r.text)
        # Zero files written to disk!
        self.assertEqual(tiny_storage.usage_stats()["used_bytes"], 0)

        # Direct StorageBackend.put_bytes also raises StorageLimitExceededError before write
        with self.assertRaises(StorageLimitExceededError):
            tiny_storage.put_bytes("originals/test.bin", b"X" * 2000)

        # (11) Ephemeral TTL cleanup deletes temp files while preserving metadata
        ok_storage = LocalStorageBackend(
            self.data_dir / "ephem_tmp", max_storage_mb=10, is_ephemeral=True, is_demo=False, ttl_minutes=30
        )
        self.app.state.prod_storage = ok_storage
        self.app.state.storage = ok_storage
        r_ok = self.mother_client.post(
            "/api/media/upload",
            headers=_csrf(self.mother_client),
            files={"file": ("house.png", png_bytes, "image/png")},
        )
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        self.assertGreater(ok_storage.usage_stats()["used_bytes"], 0)

        clean_r = self.mother_client.post("/api/media/cleanup-temp?ttl_minutes=0", headers=_csrf(self.mother_client))
        self.assertEqual(clean_r.status_code, 200)
        self.assertGreaterEqual(clean_r.json()["removed_files"], 1)
        self.assertEqual(ok_storage.usage_stats()["used_bytes"], 0)

    def test_audit_06_complete_demo_and_production_storage_isolation(self) -> None:
        # Production storage starts empty
        prod_before = self.app.state.prod_storage.usage_stats()["used_bytes"]
        self.assertEqual(prod_before, 0)

        # Enable Demo Mode as Technical Admin
        r_demo = self.client.post("/api/admin/demo-mode", headers=_csrf(self.client), json={"enabled": True})
        self.assertEqual(r_demo.status_code, 200)

        png_bytes = _make_png_bytes(400, 300)
        up_demo = self.client.post(
            "/api/media/upload",
            headers={**_csrf(self.client), "X-Sabei-Demo": "1"},
            files={"file": ("demo_sample.png", png_bytes, "image/png")},
        )
        self.assertEqual(up_demo.status_code, 200, up_demo.text)
        # Demo storage consumed bytes, Production storage remains STRICTLY 0 bytes!
        self.assertGreater(self.app.state.demo_storage.usage_stats()["used_bytes"], 0)
        self.assertEqual(self.app.state.prod_storage.usage_stats()["used_bytes"], 0)

    def test_10_optional_google_drive_disabled_by_default_and_quota_guarded(self) -> None:
        db = self.app.state.prod_db
        st = get_google_drive_status(db, self.cfg)
        self.assertFalse(st["enabled"])
        self.assertFalse(st["authorized"])

        # Attempting to archive when disabled is blocked by FinancialGuard
        ok, msg, meta = archive_bytes_to_google_drive(
            db, self.cfg, data=b"hello", filename="test.jpg", mime_type="image/jpeg",
            category_folder="approved_photos", user_id=self.thet_user["id"],
        )
        self.assertFalse(ok)
        self.assertEqual((meta or {}).get("reason_code"), "google_drive_disabled_by_default")

        # Even if explicitly enabled & authorized, insufficient Drive space blocks upload (never buys storage!)
        cfg_gd = AppConfig(
            env="development", data_dir=self.data_dir,
            google_drive_enabled=True,
            google_drive_client_id="real-client-id-1234567890",
            google_drive_client_secret="real-secret-1234567890",
            google_drive_folder_id="folder_sabei_dedicated_123",
            google_drive_access_token="tok_valid_abc",
        )
        mock_sess = MagicMock()
        quota_resp = MagicMock(status_code=200)
        # Limit 100 MB, Usage 99 MB -> below 10 MB safety margin!
        quota_resp.json.return_value = {"storageQuota": {"limit": str(100 * 1024 * 1024), "usage": str(99 * 1024 * 1024)}}
        mock_sess.get.return_value = quota_resp

        ok_low, _, meta_low = archive_bytes_to_google_drive(
            db, cfg_gd, data=b"X" * 5000, filename="photo.jpg", mime_type="image/jpeg",
            category_folder="approved_photos", user_id=self.thet_user["id"], session=mock_sess,
        )
        self.assertFalse(ok_low)
        self.assertEqual((meta_low or {}).get("reason_code"), "insufficient_storage_capacity")
        mock_sess.post.assert_not_called()

    # ------------------------------------------------------------------
    # Audit #3 & Section 28 Test 12: Production Readiness & Billing Env Validation
    # ------------------------------------------------------------------

    def test_12_audit_03_production_readiness_rejects_incomplete_or_billable_config(self) -> None:
        # Placeholder DATABASE_URL rejected
        cfg_bad_db = AppConfig(
            env="production", data_dir=self.data_dir,
            database_url="postgresql://postgres:YOUR_PASSWORD@db.example.com:5432/postgres",
            session_secret="a" * 48, cookie_secure=True, permanent_storage_enabled=False,
        )
        ok, errs, _ = cfg_bad_db.validate_production_prerequisites()
        self.assertFalse(ok)
        self.assertTrue(any("DATABASE_URL" in e for e in errs))

        # Optional Supabase permanent storage is strictly blocked until transactional upload accounting exists
        cfg_bad_supa = AppConfig(
            env="production", data_dir=self.data_dir,
            database_url="postgresql://sabei_user:Str0ngPass99!@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres",
            session_secret="z" * 48, cookie_secure=True,
            permanent_storage_enabled=True, storage_backend="supabase",
            supabase_url="https://your-project.supabase.co", supabase_service_role_key="short",
        )
        ok_s, errs_s, _ = cfg_bad_supa.validate_production_prerequisites()
        self.assertFalse(ok_s)
        self.assertTrue(any("Supabase" in e for e in errs_s))

        # Valid zero-spend production config (Postgres + ephemeral media + secure cookies + strong secret) PASSES
        cfg_good = AppConfig(
            env="production", data_dir=self.data_dir,
            database_url="postgresql://sabei_user:Str0ngPass99!@aws-0-ap-southeast-1.pooler.supabase.com:5432/postgres",
            session_secret="9f8e7d6c5b4a32109f8e7d6c5b4a32109f8e7d6c",
            cookie_secure=True, permanent_storage_enabled=False,
        )
        ok_g, errs_g, _ = cfg_good.validate_production_prerequisites()
        self.assertTrue(ok_g, errs_g)

        # Unsupported billing environment variable causes hard failure!
        with patch.dict(os.environ, {"SABEI_ALLOW_PAID_APIS": "1"}):
            ok_b, errs_b, _ = cfg_good.validate_production_prerequisites()
            self.assertFalse(ok_b)
            self.assertTrue(any("Zero Spending Policy" in e for e in errs_b))

    # ------------------------------------------------------------------
    # Section 7, 8, 9 & Audit #1, #7: Two-User Release, Greetings, OAuth Allowlist, PG Locks & RAM
    # ------------------------------------------------------------------

    def test_two_user_release_greetings_and_google_oauth_allowlist(self) -> None:
        # Exact personalized greetings (Section 9)
        thet_dash = self.client.get("/api/dashboard/home").json()
        self.assertEqual(thet_dash["greeting"]["headline"], "Hello, Thet! What problems are we creating today?")

        mother_dash = self.mother_client.get("/api/dashboard/home").json()
        self.assertEqual(mother_dash["greeting"]["headline"], "မင်္ဂလာပါ မေမေ ❤️")

        # Initial two-user release blocks staff onboarding by default (Section 7)
        inv_staff = self.client.post(
            "/api/auth/invitations",
            headers=_csrf(self.client),
            json={"invitee_name": "Extra Staff", "role_key": ROLE_STAFF_MEMBER},
        )
        self.assertEqual(inv_staff.status_code, 403)

        # Google OAuth allowlist: allowlisted user succeeds; unauthorized/family member is REJECTED
        db = self.app.state.prod_db
        ok_u = resolve_allowlisted_google_user(db, self.cfg, verified_email="mother@sabei.test", google_sub="sub_mother_1")
        self.assertIsNotNone(ok_u)
        self.assertEqual(ok_u["role_key"], ROLE_BUSINESS_OWNER)

        denied_u = resolve_allowlisted_google_user(db, self.cfg, verified_email="google_one_family_stranger@gmail.com", google_sub="sub_other")
        self.assertIsNone(denied_u)

        # Subject mismatch protection on already-bound account
        spoof_u = resolve_allowlisted_google_user(db, self.cfg, verified_email="mother@sabei.test", google_sub="sub_attacker_999")
        self.assertIsNone(spoof_u)

    def test_audit_01_postgres_advisory_lock_sql_emitted(self) -> None:
        executed_sql: list[tuple[str, tuple]] = []

        class _FakeCursor:
            rowcount = 1
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def execute(self, sql, params=()):
                executed_sql.append((sql, params))
            def fetchone(self): return {"ok": 1}
            def fetchall(self): return []

        class _FakeConn:
            def cursor(self): return _FakeCursor()
            def commit(self): pass
            def rollback(self): pass

        class _FakePool:
            def connection(self):
                class _Ctx:
                    def __enter__(self): return _FakeConn()
                    def __exit__(self, *a): pass
                return _Ctx()

        pg_db = DatabaseManager(
            database_url="postgresql://user:pass@localhost:5432/sabei_test",
            pg_pool_override=_FakePool(),
        )
        with pg_db.transaction(exclusive=True, lock_key="auth:bootstrap_admin") as tx:
            tx.lock_row("users", "usr_123")
            tx.execute("SELECT 1")

        self.assertTrue(
            any("pg_advisory_xact_lock(hashtext(%s))" in s and p == ("auth:bootstrap_admin",) for s, p in executed_sql),
            f"Expected pg_advisory_xact_lock call in {executed_sql}",
        )
        self.assertTrue(
            any("FOR UPDATE" in s for s, _ in executed_sql),
            f"Expected FOR UPDATE row lock in {executed_sql}",
        )

    def test_audit_07_memory_consumption_within_free_host_ceiling(self) -> None:
        # Exercise analytics + recommendations + Pillow branding and verify RSS < 512 MB ceiling
        db = self.app.state.prod_db
        generate_daily_recommendations(db)
        build_analytics_dashboard(db)
        ok, _, asset = save_uploaded_media(
            db, self.cfg, file_bytes=_make_png_bytes(1200, 900), filename="mem_check.png",
            user_id=self.thet_user["id"], storage=self.app.state.prod_storage,
        )
        self.assertTrue(ok)
        ok_p, _, _ = process_image_asset(
            db, self.cfg, asset["id"], user_id=self.thet_user["id"],
            storage=self.app.state.prod_storage, apply_logo=True,
        )
        self.assertTrue(ok_p)
        mem = get_process_memory_metrics(host_limit_mb=512)
        self.assertIsNotNone(mem["rss_mb"])
        self.assertLess(mem["rss_mb"], 420.0, f"Process memory too high for 512 MB Render Free Tier: {mem}")


if __name__ == "__main__":
    unittest.main()
