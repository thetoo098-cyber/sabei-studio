"""Real PostgreSQL Integration Test Suite (Audit Correction #8).

Exercises a LIVE PostgreSQL server when `SABEI_TEST_POSTGRES_URL` is set:
1. Full schema migrations (001, 002, 003) & idempotent re-application on PostgreSQL
2. Concurrent initial admin bootstrap race protected by `pg_advisory_xact_lock`
3. Concurrent AI quota exhaustion race protected by `pg_advisory_xact_lock`
4. Concurrent content draft editing & approval state machine transitions
5. End-to-end SQLite -> PostgreSQL migration preserving FK order & integrity
6. Safe Backup ZIP export & isolated restoration verification
7. Complete application restart persistence against PostgreSQL
"""

from __future__ import annotations

import os
import tempfile
import threading
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from sabei_studio.config import AppConfig
from sabei_studio.db import DatabaseManager, migrate_sqlite_to_target
from sabei_studio.seed_data import initialize_database
from sabei_studio.services.ai_service import consume_ai_quota
from sabei_studio.services.content_service import approve_draft, create_draft, update_draft
from sabei_studio.services.report_backup_service import (
    create_safe_backup_zip,
    restore_backup_into_isolated_db,
    validate_backup_archive,
)
from sabei_studio.web import create_app


@unittest.skipUnless(
    os.getenv("SABEI_TEST_POSTGRES_URL", "").startswith(("postgresql://", "postgres://")),
    "Set SABEI_TEST_POSTGRES_URL=postgresql://... to execute live PostgreSQL integration tests.",
)
class TestRealPostgresIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.pg_url = os.environ["SABEI_TEST_POSTGRES_URL"].strip()
        self.tmp = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.tmp.name)
        # Reset public schema cleanly for an isolated integration run
        import psycopg
        with psycopg.connect(self.pg_url, autocommit=True) as conn:
            with conn.cursor() as cur:
                cur.execute("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_full_live_postgres_concurrency_migration_backup_and_restart_persistence(self) -> None:
        cfg = AppConfig(
            env="development",
            data_dir=self.data_dir,
            database_url=self.pg_url,
            cookie_secure=False,
            csrf_enabled=False,
            ai_employee_daily_limit=3,
            ai_company_daily_limit=10,
            ai_monthly_request_limit=50,
            pg_pool_min=2,
            pg_pool_max=8,
        )
        app = create_app(cfg)
        try:
            pg_db: DatabaseManager = app.state.prod_db
            self.assertEqual(pg_db.engine, "postgresql")

            # 1. Verify migrations & idempotent re-run
            health = pg_db.health_check()
            self.assertEqual(health["status"], "healthy")
            self.assertEqual(health["engine"], "postgresql")
            self.assertGreaterEqual(health["table_count"], 43)
            self.assertTrue(health.get("advisory_locks_enabled"))
            self.assertEqual(pg_db.apply_migrations(), [])

            # 2. Concurrent initial admin bootstrap race (6 simultaneous threads!)
            boot_codes: list[int] = []
            boot_lock = threading.Lock()

            def _boot(idx: int) -> None:
                c = TestClient(app)
                resp = c.post(
                    "/api/auth/bootstrap",
                    json={
                        "email": f"thet{idx}@sabei.test",
                        "password": "StrongAdminPassword123!",
                        "display_name": "Thet",
                        "preferred_address": "Thet",
                    },
                )
                with boot_lock:
                    boot_codes.append(resp.status_code)

            threads = [threading.Thread(target=_boot, args=(i,)) for i in range(6)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()

            self.assertEqual(boot_codes.count(200), 1, f"Expected strictly 1 admin bootstrap win, got {boot_codes}")
            self.assertEqual(boot_codes.count(403), 5)
            admin_row = pg_db.fetch_one("SELECT * FROM users LIMIT 1")
            self.assertIsNotNone(admin_row)
            admin_id = admin_row["id"]

            # 3. Concurrent AI quota reservation race (10 threads vs employee daily limit = 3)
            q_results: list[bool] = []
            q_lock = threading.Lock()

            def _quota() -> None:
                ok, _, _ = consume_ai_quota(pg_db, cfg, user_id=admin_id, operation="pg_race")
                with q_lock:
                    q_results.append(ok)

            q_threads = [threading.Thread(target=_quota) for _ in range(10)]
            for t in q_threads:
                t.start()
            for t in q_threads:
                t.join()

            self.assertEqual(q_results.count(True), 3, f"PostgreSQL advisory lock failed: {q_results}")
            self.assertEqual(q_results.count(False), 7)

            # 4. Concurrent sensitive content draft updates & approval transition
            drf = create_draft(
                pg_db,
                {
                    "title": "PostgreSQL Concurrency Test Post",
                    "caption_my": "ရန်ကုန် အိမ်ကြည့်ရာတွင် အလင်းရောင်နှင့် ပတ်ဝန်းကျင် စစ်ဆေးပါ။",
                    "platform": "facebook",
                },
                user_id=admin_id,
            )
            draft_id = drf["id"]
            edit_outcomes: list[str] = []
            e_lock = threading.Lock()

            def _edit(i: int) -> None:
                try:
                    update_draft(
                        pg_db,
                        draft_id,
                        {"caption_my": f"Updated version {i} — အိမ်ကြည့် အကြံပြုချက်"},
                        user_id=admin_id,
                        expected_version=1,
                    )
                    outcome = "ok"
                except Exception as exc:
                    outcome = type(exc).__name__
                with e_lock:
                    edit_outcomes.append(outcome)

            e_threads = [threading.Thread(target=_edit, args=(i,)) for i in range(5)]
            for t in e_threads:
                t.start()
            for t in e_threads:
                t.join()

            self.assertEqual(edit_outcomes.count("ok"), 1, f"Expected strictly 1 version=1 edit win, got {edit_outcomes}")
            self.assertEqual(edit_outcomes.count("ConcurrencyConflictError"), 4)

            ok_app, _, approved = approve_draft(pg_db, draft_id, user_id=admin_id)
            self.assertTrue(ok_app)
            self.assertEqual(approved["status"], "approved")

            # 5. Backup ZIP export from PostgreSQL & isolated restoration verification
            zip_bytes, _ = create_safe_backup_zip(pg_db)
            val = validate_backup_archive(zip_bytes)
            self.assertTrue(val["valid"], val)
            restored_db_path = self.data_dir / "restored_from_pg.db"
            restored_db = DatabaseManager(restored_db_path, is_demo=False)
            restored_res = restore_backup_into_isolated_db(zip_bytes, restored_db)
            self.assertTrue(restored_res.get("restored"), restored_res)
            self.assertGreaterEqual((restored_res.get("restored_counts") or restored_res.get("table_counts") or {}).get("content_drafts", 0), 1)
            self.assertIsNotNone(restored_db.fetch_one("SELECT id FROM content_drafts WHERE id = ?", (draft_id,)))

            # 6. SQLite -> PostgreSQL migration verification (merge extra draft from a SQLite DB)
            sqlite_src = DatabaseManager(self.data_dir / "source_local.db", is_demo=False)
            initialize_database(sqlite_src, cfg)
            # Insert a draft referencing the same admin user id (mirror user into sqlite first)
            sqlite_src.execute(
                "INSERT INTO users (id, email, password_hash, display_name, preferred_address, role_key, language, theme, numeral_style, is_active, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'my', 'light', 'arabic', 1, ?, ?)",
                (admin_id, admin_row["email"], admin_row["password_hash"], "Thet", "Thet", "technical_admin", admin_row["created_at"], admin_row["updated_at"]),
            )
            sq_draft = create_draft(
                sqlite_src,
                {"title": "Migrated From SQLite Draft", "caption_my": "SQLite မှ PostgreSQL သို့ ပြောင်းရွှေ့ထားသော မူကြမ်း"},
                user_id=admin_id,
            )
            mig_counts = migrate_sqlite_to_target(sqlite_src, pg_db)
            self.assertGreaterEqual(mig_counts.get("content_drafts", 0), 1)
            self.assertIsNotNone(pg_db.fetch_one("SELECT id FROM content_drafts WHERE id = ?", (sq_draft["id"],)))

            # 7. Complete application restart persistence check (close pool, boot fresh app!)
            pg_db.close()
        finally:
            try:
                app.state.prod_db.close()
            except Exception:
                pass

        restarted_app = create_app(cfg)
        try:
            r_db: DatabaseManager = restarted_app.state.prod_db
            self.assertEqual(r_db.engine, "postgresql")
            persisted_user = r_db.fetch_one("SELECT id, email FROM users WHERE id = ?", (admin_id,))
            self.assertIsNotNone(persisted_user)
            persisted_draft = r_db.fetch_one("SELECT id, status FROM content_drafts WHERE id = ?", (draft_id,))
            self.assertIsNotNone(persisted_draft)
            self.assertEqual(persisted_draft["status"], "approved")
            persisted_mig = r_db.fetch_one("SELECT id FROM content_drafts WHERE id = ?", (sq_draft["id"],))
            self.assertIsNotNone(persisted_mig)
        finally:
            restarted_app.state.prod_db.close()


if __name__ == "__main__":
    unittest.main()
