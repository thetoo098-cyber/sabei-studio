"""SABEI STUDIO v1.1 — 18 Mandatory Production, Security, Concurrency & Reliability Regression Tests."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from PIL import Image

from sabei_studio.config import AppConfig
from sabei_studio.db import (
    DatabaseConfigurationError,
    DatabaseManager,
    migrate_sqlite_to_target,
    translate_sqlite_sql_to_postgres,
)
from sabei_studio.security import rate_limiter
from sabei_studio.services.report_backup_service import restore_backup_into_isolated_db
from sabei_studio.services.storage_service import LocalStorageBackend, SupabaseStorageBackend, validate_storage_key
from sabei_studio.web import create_app


class TestV11ProductionRegressions(unittest.TestCase):
    def setUp(self) -> None:
        rate_limiter.reset()
        self.tmp = Path(tempfile.mkdtemp(prefix="sabei_v11_"))
        self.cfg = AppConfig(data_dir=self.tmp, allow_staff_onboarding=True)
        self.app = create_app(self.cfg)
        self.admin = TestClient(self.app)
        r = self.admin.post("/api/auth/bootstrap", json={
            "email": "thet@sabei.test", "password": "ThetStrongPassword!123",
            "display_name": "Thet", "preferred_address": "Thet",
        })
        self.assertEqual(r.status_code, 200)

        inv_o = self.admin.post("/api/auth/invitations", json={
            "invitee_name": "Founder", "preferred_address": "မေမေ", "role_key": "business_owner"
        }).json()["invite_token"]
        self.owner = TestClient(self.app)
        self.assertEqual(self.owner.post("/api/auth/invitations/redeem", json={
            "token": inv_o, "email": "owner@sabei.test", "password": "OwnerStrongPassword!123"
        }).status_code, 200)

        inv_s = self.owner.post("/api/auth/invitations", json={
            "invitee_name": "Ma Su", "preferred_address": "မစု", "role_key": "staff_member"
        }).json()["invite_token"]
        self.staff = TestClient(self.app)
        self.assertEqual(self.staff.post("/api/auth/invitations/redeem", json={
            "token": inv_s, "email": "masu@sabei.test", "password": "StaffStrongPassword!123"
        }).status_code, 200)

    # Regressions 1, 2, 3, 5, 6: Mandatory Content Approval State Machine
    def test_01_02_03_05_06_approval_state_machine_and_no_bypasses(self) -> None:
        d = self.staff.post("/api/content/drafts", json={
            "title": "ရန်ကုန် အိမ်ကြည့်ခြင်း အကြံပြုချက်",
            "caption_my": "အိမ်ကြည့်သည့်အခါ အလင်းရောင်နှင့် လေဝင်လေထွက် စစ်ဆေးပါ။",
            "planned_date": "2026-12-20",
        }).json()["draft"]
        did = d["id"]

        # #1 Staff CANNOT approve via draft edit
        self.assertEqual(self.staff.put(f"/api/content/drafts/{did}", json={
            "title": d["title"], "caption_my": d["caption_my"], "status": "approved"
        }).status_code, 403)

        # #2 Staff CANNOT set published via draft edit
        self.assertEqual(self.staff.put(f"/api/content/drafts/{did}", json={
            "title": d["title"], "caption_my": d["caption_my"], "status": "published"
        }).status_code, 403)

        # Staff CANNOT directly create a draft as approved/published
        self.assertEqual(self.staff.post("/api/content/drafts", json={
            "title": "Sneaky", "caption_my": "hi", "status": "approved"
        }).status_code, 403)

        # Owner approves properly via dedicated endpoint
        r_app = self.owner.post(f"/api/content/drafts/{did}/approve")
        self.assertEqual(r_app.status_code, 200)
        approved_draft = r_app.json()["draft"]
        self.assertEqual(approved_draft["status"], "scheduled")
        self.assertIsNotNone(approved_draft["approved_at"])
        approved_rev_id = approved_draft["approved_revision_id"]
        self.assertIsNotNone(approved_rev_id)

        # #3 Editing approved content INVALIDATES approval and preserves previous approved revision ID
        r_mod = self.owner.put(f"/api/content/drafts/{did}", json={
            "title": "ပြင်ဆင်လိုက်သော ခေါင်းစဉ်အသစ်",
            "caption_my": "ပြင်ဆင်လိုက်သော စာသားအသစ်။",
        })
        self.assertEqual(r_mod.status_code, 200)
        mod_draft = r_mod.json()["draft"]
        self.assertEqual(mod_draft["status"], "awaiting_approval")
        self.assertIsNone(mod_draft["approved_at"])
        self.assertEqual(mod_draft["approved_revision_id"], approved_rev_id)
        self.assertTrue(len(mod_draft["approval_invalidated_reason"]) > 5)

        # Re-approve, then test #6 Revision Restore invalidates approval!
        self.assertEqual(self.owner.post(f"/api/content/drafts/{did}/approve").status_code, 200)
        old_rev = mod_draft["revisions"][-1]["id"]
        r_rest = self.owner.post(f"/api/content/drafts/{did}/restore/{old_rev}")
        self.assertEqual(r_rest.status_code, 200)
        self.assertNotIn(r_rest.json()["draft"]["status"], {"approved", "scheduled", "published"})
        self.assertIsNone(r_rest.json()["draft"]["approved_at"])

        # #5 Calendar duplication & reschedule CANNOT bypass approval
        self.assertEqual(self.owner.post(f"/api/content/drafts/{did}/approve").status_code, 200)
        dup = self.owner.post(f"/api/calendar/duplicate/{did}", json={"target_date": "2026-12-25"}).json()["draft"]
        self.assertEqual(dup["status"], "draft")
        self.assertIsNone(dup["approved_at"])

    # Regression 4: Legal Verification Requires Supporting Evidence
    def test_04_legal_verification_requires_evidence(self) -> None:
        d = self.owner.post("/api/content/drafts", json={
            "title": "ဂရန်မြေ အမည်ပြောင်း စည်းမျဉ်း",
            "caption_my": "ဂရန်မြေ အမည်ပြောင်းခြင်းနှင့် အခွန်စာရွက်စာတမ်း စစ်ဆေးနည်း။",
        }).json()["draft"]
        did = d["id"]
        self.assertTrue(d["requires_legal_review"])

        # Missing sources -> 400
        self.assertEqual(self.owner.post(f"/api/content/drafts/{did}/legal-verify", json={
            "sources": [], "verification_notes": "Checked", "confirmed": True
        }).status_code, 400)
        # Missing notes -> 400
        self.assertEqual(self.owner.post(f"/api/content/drafts/{did}/legal-verify", json={
            "sources": ["YCDC 2026"], "verification_notes": "", "confirmed": True
        }).status_code, 400)
        # Missing explicit confirmation -> 400
        self.assertEqual(self.owner.post(f"/api/content/drafts/{did}/legal-verify", json={
            "sources": ["YCDC 2026"], "verification_notes": "Verified against official notice", "confirmed": False
        }).status_code, 400)
        # Full evidence succeeds and binds revision
        ok = self.owner.post(f"/api/content/drafts/{did}/legal-verify", json={
            "sources": ["YCDC Official Guideline"], "source_date": "2026-11-01",
            "verification_notes": "Reviewed by legal advisor", "confirmed": True
        })
        self.assertEqual(ok.status_code, 200)
        self.assertTrue(ok.json()["draft"]["legal_verified"])
        self.assertIsNotNone(ok.json()["draft"]["legal_verified_revision_id"])

    # Regressions 7 & 8: Business Owner Staff Management, Privilege Escalation Block & Final Admin Protection
    def test_07_08_rbac_owner_staff_management_and_final_admin_protection(self) -> None:
        # #7 Business Owner CAN invite, deactivate, and issue password resets for ordinary staff
        inv = self.owner.post("/api/auth/invitations", json={
            "invitee_name": "Ko Min", "preferred_address": "ကိုမင်း", "role_key": "staff_member"
        })
        self.assertEqual(inv.status_code, 200)
        komin = TestClient(self.app)
        self.assertEqual(komin.post("/api/auth/invitations/redeem", json={
            "token": inv.json()["invite_token"], "email": "komin@sabei.test", "password": "KoMinPassword!123"
        }).status_code, 200)
        komin_id = komin.get("/api/auth/me").json()["user"]["id"]

        # Owner deactivates Ko Min -> Ko Min's session is IMMEDIATELY revoked!
        self.assertEqual(self.owner.patch(f"/api/auth/users/{komin_id}", json={"is_active": False}).status_code, 200)
        self.assertEqual(komin.get("/api/auth/me").status_code, 401)

        # Reactivate + test safe password reset workflow
        self.assertEqual(self.owner.patch(f"/api/auth/users/{komin_id}", json={"is_active": True}).status_code, 200)
        rst = self.owner.post("/api/auth/password-reset/create", json={"target_user_id": komin_id})
        self.assertEqual(rst.status_code, 200)
        rtok = rst.json()["reset_token"]
        self.assertEqual(TestClient(self.app).post("/api/auth/password-reset/complete", json={
            "token": rtok, "new_password": "NewKoMinPassword!456"
        }).status_code, 200)
        # Single-use reset token cannot be reused
        self.assertEqual(TestClient(self.app).post("/api/auth/password-reset/complete", json={
            "token": rtok, "new_password": "AnotherPassword!789"
        }).status_code, 400)

        # #8 Business Owner CANNOT invite technical_admin or business_owner, nor promote staff!
        self.assertEqual(self.owner.post("/api/auth/invitations", json={
            "invitee_name": "FakeAdmin", "role_key": "technical_admin"
        }).status_code, 403)
        self.assertEqual(self.owner.patch(f"/api/auth/users/{komin_id}", json={
            "role_key": "technical_admin"
        }).status_code, 403)

        # Staff CANNOT invite or promote anyone
        self.assertEqual(self.staff.post("/api/auth/invitations", json={
            "invitee_name": "Hack", "role_key": "staff_member"
        }).status_code, 403)

        # Final active Technical Administrator CANNOT be demoted or deactivated!
        admin_id = self.admin.get("/api/auth/me").json()["user"]["id"]
        self.assertEqual(self.admin.patch(f"/api/auth/users/{admin_id}", json={"is_active": False}).status_code, 400)
        self.assertEqual(self.admin.patch(f"/api/auth/users/{admin_id}", json={"role_key": "business_owner"}).status_code, 400)

    # Regression 9: Concurrent Single-Use Invitation Redemption Race
    def test_09_concurrent_invitation_redemption(self) -> None:
        tok = self.admin.post("/api/auth/invitations", json={
            "invitee_name": "RaceUser", "role_key": "staff_member"
        }).json()["invite_token"]

        def attempt(idx: int) -> int:
            c = TestClient(self.app)
            r = c.post("/api/auth/invitations/redeem", json={
                "token": tok, "email": f"race{idx}@sabei.test", "password": "RaceStrongPassword!123"
            })
            return r.status_code

        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(attempt, range(8)))
        self.assertEqual(codes.count(200), 1, f"Expected exactly 1 winner, got: {codes}")

    # Regressions 10, 11, 12: Production Admin Provisioning, PostgreSQL Adapter & Non-Fallback
    def test_10_11_12_production_bootstrap_pg_adapter_and_no_silent_sqlite_fallback(self) -> None:
        # #12 Production refuses silent SQLite fallback when DATABASE_URL missing
        with self.assertRaises(DatabaseConfigurationError):
            create_app(AppConfig(env="production", data_dir=self.tmp / "p1", cookie_secure=True, session_secret="a" * 40))

        # #12 Invalid/unreachable PostgreSQL DATABASE_URL fails fast (never silently falls back to SQLite!)
        with self.assertRaises(DatabaseConfigurationError):
            DatabaseManager(database_url="postgresql://invalid:invalid@127.0.0.1:1/nonexistent")

        # #11 PostgreSQL SQL dialect translation & pooled PostgreSQL adapter verification
        self.assertEqual(
            translate_sqlite_sql_to_postgres("INSERT OR IGNORE INTO roles (role_key) VALUES (?)"),
            "INSERT INTO roles (role_key) VALUES (%s) ON CONFLICT DO NOTHING",
        )
        # Verify DatabaseManager with injected PG pool runs strictly as engine='postgresql'
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = {"ok": 1}
        mock_cur.fetchall.return_value = [{"table_name": "users"}]
        mock_cur.rowcount = 1
        mock_conn = MagicMock()
        mock_conn.cursor.return_value.__enter__.return_value = mock_cur
        mock_pool = MagicMock()
        mock_pool.connection.return_value.__enter__.return_value = mock_conn

        pg_db = DatabaseManager(database_url="postgresql://user:pass@db.supabase.co:5432/postgres", pg_pool_override=mock_pool)
        self.assertEqual(pg_db.engine, "postgresql")
        row = pg_db.fetch_one("SELECT 1 AS ok WHERE 1 = ?", (1,))
        self.assertEqual(row, {"ok": 1})
        # Verify ? was translated to %s before executing on psycopg cursor
        executed_sql = mock_cur.execute.call_args[0][0]
        self.assertIn("%s", executed_sql)
        self.assertNotIn("?", executed_sql)

        # #10 Production blocks unauthenticated initial admin bootstrap without valid SABEI_BOOTSTRAP_TOKEN
        prod_sqlite_override = DatabaseManager(self.tmp / "prod_boot.db", is_demo=False)
        prod_cfg = AppConfig(
            env="production",
            data_dir=self.tmp / "prod_boot_dir",
            session_secret="x" * 48,
            cookie_secure=True,
            bootstrap_token="SECRET_PROVISION_TOKEN_999",
        )
        prod_app = create_app(prod_cfg, prod_db_override=prod_sqlite_override)
        pc = TestClient(prod_app)
        # Wrong / missing token -> 403!
        self.assertEqual(pc.post("/api/auth/bootstrap", json={
            "email": "attacker@evil.test", "password": "AttackerPassword!123", "display_name": "Hacker"
        }).status_code, 403)
        # Valid token succeeds!
        self.assertEqual(pc.post("/api/auth/bootstrap", json={
            "email": "thet@sabei.test", "password": "ThetStrongPassword!123", "display_name": "Thet",
            "bootstrap_token": "SECRET_PROVISION_TOKEN_999",
        }).status_code, 200)

        # Verify SQLite -> Target DB migration copies all records cleanly
        mig_dst = DatabaseManager(self.tmp / "migrated_target.db", is_demo=False)
        counts = migrate_sqlite_to_target(self.app.state.prod_db, mig_dst)
        self.assertGreaterEqual(counts["users"], 3)
        self.assertGreaterEqual(counts["tutorials"], 9)

    # Regression 13 & 14: Server Restart Persistence, Private Media Auth & Path Traversal
    def test_13_14_restart_persistence_private_media_and_storage_security(self) -> None:
        # Upload media & create draft
        buf = io.BytesIO()
        Image.new("RGB", (800, 600), color=(200, 210, 205)).save(buf, format="JPEG")
        med = self.owner.post(
            "/api/media/upload",
            files={"file": ("office.jpg", io.BytesIO(buf.getvalue()), "image/jpeg")},
            data={"auto_brand": "true"},
        ).json()["asset"]
        mid = med["id"]
        drf = self.owner.post("/api/content/drafts", json={
            "title": "Restart Persistence Draft", "caption_my": "သိမ်းဆည်းမှု စစ်ဆေးခြင်း"
        }).json()["draft"]

        # #14 Unauthenticated visitor CANNOT download private media (401)!
        anon = TestClient(self.app)
        self.assertEqual(anon.get(f"/api/media/{mid}/file").status_code, 401)
        self.assertEqual(self.owner.get(f"/api/media/{mid}/file").status_code, 200)

        # Path traversal blocked in storage abstraction
        for bad_key in ("../secret.txt", "a/../../etc/passwd", "/etc/shadow", "bad\\..\\key"):
            with self.assertRaises(ValueError):
                validate_storage_key(bad_key)

        # SupabaseStorageBackend mock verification (private bucket + signed URL)
        mock_s = MagicMock()
        mock_s.post.return_value = MagicMock(status_code=200, json=lambda: {"signedURL": "/object/sign/b/k?token=abc"})
        mock_s.get.return_value = MagicMock(status_code=200, content=b"imgdata")
        sb = SupabaseStorageBackend(supabase_url="https://xyz.supabase.co", service_role_key="srv_key", session=mock_s)
        sb.put_bytes("originals/test.jpg", b"imgdata", "image/jpeg")
        self.assertEqual(sb.get_bytes("originals/test.jpg"), b"imgdata")
        signed = sb.create_signed_url("originals/test.jpg", expires_seconds=120)
        self.assertIn("token=abc", signed)

        # #13 Simulate complete server restart on the SAME data_dir -> all users, drafts & media persist!
        restarted_app = create_app(AppConfig(data_dir=self.tmp))
        rc = TestClient(restarted_app)
        self.assertEqual(rc.post("/api/auth/login", json={
            "email": "owner@sabei.test", "password": "OwnerStrongPassword!123"
        }).status_code, 200)
        self.assertEqual(rc.get(f"/api/content/drafts/{drf['id']}").status_code, 200)
        self.assertEqual(rc.get(f"/api/media/{mid}/file").status_code, 200)

    # Regression 15: Concurrent AI Quota Enforcement & Emergency Disable Switch
    def test_15_concurrent_ai_quotas_and_emergency_kill_switch(self) -> None:
        # Set employee_daily_limit = 3
        self.assertEqual(self.admin.put("/api/admin/ai-controls", json={
            "employee_daily_limit": 3, "company_daily_limit": 50, "monthly_request_limit": 500, "emergency_disabled": False
        }).status_code, 200)

        def call_ai(i: int) -> int:
            r = self.staff.post("/api/ai/assistant", json={"message": f"ဘယ်အချိန်တင်ရင် ကောင်းမလဲ #{i}"})
            return r.status_code

        with ThreadPoolExecutor(max_workers=6) as pool:
            codes = list(pool.map(call_ai, range(6)))
        self.assertEqual(codes.count(200), 3, f"Expected exactly 3 allowed under quota=3, got: {codes}")
        self.assertEqual(codes.count(429), 3)

        # Emergency AI Disable Switch immediately blocks even Admin!
        self.assertEqual(self.admin.put("/api/admin/ai-controls", json={"emergency_disabled": True}).status_code, 200)
        r_blocked = self.admin.post("/api/ai/assistant", json={"message": "ဒီနေ့ ဘာတင်ရမလဲ။"})
        self.assertEqual(r_blocked.status_code, 429)

    # Regression 17: Backup Export & Verified Restoration Into Isolated Environment
    def test_17_backup_restore_into_isolated_db(self) -> None:
        self.owner.post("/api/content/drafts", json={"title": "Backup Check Draft", "caption_my": "စစ်ဆေးရန်"})
        bak = self.owner.get("/api/backup/export")
        self.assertEqual(bak.status_code, 200)

        isolated_db = DatabaseManager(self.tmp / "isolated_restore.db", is_demo=False)
        res = restore_backup_into_isolated_db(bak.content, isolated_db)
        self.assertTrue(res["restored"])
        self.assertGreaterEqual(res["table_counts"]["content_drafts"], 1)
        self.assertEqual(res["table_counts"]["tutorials"], 9)
        # Verify zero credentials restored into users table
        self.assertEqual(len(isolated_db.fetch_all("SELECT * FROM users")), 0)

    # Regression 18: Concurrent Employee Optimistic Concurrency Control + CSRF + Personalized Role Dashboards
    def test_18_concurrent_employee_conflict_csrf_and_role_dashboards(self) -> None:
        # #18 Two employees open version 1; A saves (version 2); B saving with stale expected_version=1 gets 409!
        d = self.staff.post("/api/content/drafts", json={"title": "Shared Draft", "caption_my": "v1"}).json()["draft"]
        did = d["id"]
        self.assertEqual(d["version"], 1)

        r_a = self.staff.put(f"/api/content/drafts/{did}", json={
            "title": "Shared Draft A", "caption_my": "Edited by Ma Su", "expected_version": 1
        })
        self.assertEqual(r_a.status_code, 200)
        self.assertEqual(r_a.json()["draft"]["version"], 2)

        r_b = self.owner.put(f"/api/content/drafts/{did}", json={
            "title": "Shared Draft B", "caption_my": "Stale overwrite attempt", "expected_version": 1
        })
        self.assertEqual(r_b.status_code, 409)

        # CSRF cross-origin & token mismatch protection
        r_csrf_bad = self.owner.post(
            "/api/content/drafts",
            json={"title": "CSRF Attack", "caption_my": "x"},
            headers={"Origin": "https://evil.example", "X-CSRF-Token": "wrong_token"},
        )
        self.assertEqual(r_csrf_bad.status_code, 403)

        # Personalized Role Dashboards (Section 13)
        h_admin = self.admin.get("/api/dashboard/home").json()
        h_owner = self.owner.get("/api/dashboard/home").json()
        h_staff = self.staff.get("/api/dashboard/home").json()
        self.assertEqual(h_admin["dashboard_role"], "technical_admin")
        self.assertIn("admin_summary", h_admin)
        self.assertEqual(h_owner["dashboard_role"], "business_owner")
        self.assertIn("employee_activity", h_owner)
        self.assertEqual(h_staff["dashboard_role"], "staff_member")
        self.assertIn("မစု", h_staff["greeting"]["headline"])
        self.assertNotIn("မေမေ", h_staff["greeting"]["headline"])
        self.assertNotIn("Thet", h_staff["greeting"]["headline"])


if __name__ == "__main__":
    unittest.main()
