"""Automated Tests: Social Connectors (Mocked FB/TikTok), CSV/Excel Imports, Duplicate Prevention & Analytics Formulas."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from sabei_studio.config import AppConfig
from sabei_studio.db import DatabaseManager
from sabei_studio.security import rate_limiter
from sabei_studio.seed_data import initialize_database, seed_isolated_demo_database
from sabei_studio.services.analytics_engine import (
    analyze_optimal_posting_times,
    calc_avg_watch_pct,
    calc_cost_per_inquiry,
    calc_engagement_by_reach,
    calc_engagement_by_views,
    calc_follower_growth,
    run_statistical_insights,
)
from sabei_studio.services.social_connectors import FacebookGraphConnector, TikTokDisplayConnector
from sabei_studio.web import create_app


class TestSocialImportsAndAnalytics(unittest.TestCase):
    def setUp(self) -> None:
        rate_limiter.reset()
        self.tmp = Path(tempfile.mkdtemp(prefix="sabei_soc_"))
        self.cfg = AppConfig(data_dir=self.tmp)
        self.app = create_app(self.cfg)
        self.client = TestClient(self.app)
        self.client.post("/api/auth/bootstrap", json={
            "email": "admin@sabei.test", "password": "StrongPassword!123", "display_name": "Thet"
        })

    def test_hand_verified_analytics_formulas(self) -> None:
        # Engagement by Views vs Reach kept strictly separate
        self.assertAlmostEqual(calc_engagement_by_views(1000, 40, 10, 5), 5.5, places=4)
        self.assertAlmostEqual(calc_engagement_by_reach(800, 40, 10, 5), 6.875, places=4)
        # Missing views or missing engagements return None (NEVER 0!)
        self.assertIsNone(calc_engagement_by_views(None, 40, 10, 5))
        self.assertIsNone(calc_engagement_by_views(0, 40, 10, 5))
        self.assertIsNone(calc_engagement_by_views(1000, None, None, None))
        # Follower growth handles 0 previous safely
        self.assertAlmostEqual(calc_follower_growth(50000, 56000), 12.0, places=4)
        self.assertIsNone(calc_follower_growth(0, 100))
        self.assertIsNone(calc_follower_growth(None, 100))
        # Watch percentage & cost per inquiry
        self.assertAlmostEqual(calc_avg_watch_pct(30.0, 60.0), 50.0, places=2)
        self.assertAlmostEqual(calc_cost_per_inquiry(90000.0, 6), 15000.0, places=2)
        self.assertIsNone(calc_cost_per_inquiry(90000.0, 0))

    def test_csv_import_missing_values_and_duplicate_prevention(self) -> None:
        # Row 2 deliberately omits Reach and Shares -> MUST remain None, NEVER 0!
        csv_bytes = (
            "post_id,title,caption,published_at,views,reach,reactions,comments,shares\n"
            "fb_101,ဂရန်မြေ စစ်ဆေးနည်း,ဂရန်မြေ မူရင်းစစ်ဆေးပါ,2026-11-10 12:30:00,10000,8000,500,50,100\n"
            "fb_102,ပါမစ်မြေ သိကောင်းစရာ,ပါမစ်မြေ စာရွက်စာတမ်း,2026-11-12 13:00:00,6000,,240,20,\n"
        ).encode("utf-8")

        prev = self.client.post(
            "/api/social/import/preview",
            files={"file": ("fb_export.csv", io.BytesIO(csv_bytes), "text/csv")},
            data={"platform": "facebook"},
        )
        self.assertEqual(prev.status_code, 200)
        pdata = prev.json()
        self.assertEqual(pdata["valid_rows"], 2)
        self.assertEqual(pdata["duplicate_rows"], 0)
        # Missing values preserved strictly as None
        self.assertIsNone(pdata["normalized_records"][1]["reach"])
        self.assertIsNone(pdata["normalized_records"][1]["shares"])

        # Commit import
        c1 = self.client.post("/api/social/import/commit", json={
            "platform": "facebook", "records": pdata["normalized_records"], "skip_duplicates": True
        }).json()
        self.assertEqual(c1["inserted"], 2)

        # Re-importing the exact same CSV prevents duplicates!
        prev2 = self.client.post(
            "/api/social/import/preview",
            files={"file": ("fb_export.csv", io.BytesIO(csv_bytes), "text/csv")},
            data={"platform": "facebook"},
        ).json()
        self.assertEqual(prev2["duplicate_rows"], 2)
        c2 = self.client.post("/api/social/import/commit", json={
            "platform": "facebook", "records": prev2["normalized_records"], "skip_duplicates": True
        }).json()
        self.assertEqual(c2["inserted"], 0)
        self.assertEqual(c2["skipped"], 2)

    def test_facebook_and_tiktok_connectors_success_auth_fail_and_rate_limit(self) -> None:
        db = self.app.state.prod_db

        # 1. Facebook connector mocked success
        fb_cfg = AppConfig(data_dir=self.tmp, facebook_page_id="sabei123", facebook_access_token="fake_tok")
        mock_sess = MagicMock()
        r_prof = MagicMock(status_code=200)
        r_prof.json.return_value = {"id": "sabei123", "name": "Sabei Real Estate", "followers_count": 58400}
        r_posts = MagicMock(status_code=200)
        r_posts.json.return_value = {
            "data": [{
                "id": "p_1", "message": "ဂရန်မြေ စစ်ဆေးခြင်း", "created_time": "2026-11-25T12:30:00+0000",
                "permalink_url": "https://www.facebook.com/sabei.realestate1/posts/p_1",
                "reactions": {"summary": {"total_count": 320}},
                "comments": {"summary": {"total_count": 25}},
                "shares": {"count": 40},
                "post_media_view": 8400,
            }],
            "paging": {},
        }
        mock_sess.request.side_effect = [r_prof, r_posts]
        res_fb = FacebookGraphConnector(fb_cfg, session=mock_sess).sync_into_db(db)
        self.assertEqual(res_fb["status"], "connected")
        self.assertEqual(res_fb["records_inserted"], 1)

        # 2. Facebook auth expiry (HTTP 401)
        mock_401 = MagicMock()
        mock_401.request.return_value = MagicMock(status_code=401)
        res_exp = FacebookGraphConnector(fb_cfg, session=mock_401).sync_into_db(db)
        self.assertEqual(res_exp["status"], "expired_authorization")

        # 3. TikTok Display API v2 mocked success + limited_access status
        tt_cfg = AppConfig(data_dir=self.tmp, tiktok_access_token="tt_tok")
        mock_tt = MagicMock()
        r_u = MagicMock(status_code=200)
        r_u.json.return_value = {"data": {"user": {"open_id": "open_sabei", "display_name": "Sabei"}}, "error": {"code": "ok"}}
        r_v = MagicMock(status_code=200)
        r_v.json.return_value = {
            "data": {
                "videos": [{
                    "id": "v_1", "title": "ဂရန် ၃ ချက်", "video_description": "ဂရန်မြေ စစ်ဆေးနည်း",
                    "create_time": 1764073800, "duration": 45, "view_count": 15200, "like_count": 720, "comment_count": 35, "share_count": 80,
                }],
                "has_more": False,
            },
            "error": {"code": "ok"},
        }
        mock_tt.request.side_effect = [r_u, r_v]
        res_tt = TikTokDisplayConnector(tt_cfg, session=mock_tt).sync_into_db(db)
        self.assertEqual(res_tt["status"], "limited_access")
        self.assertEqual(res_tt["records_inserted"], 1)

        # 4. TikTok rate limit (HTTP 429) handled cleanly with bounded retries
        mock_429 = MagicMock()
        mock_429.request.return_value = MagicMock(status_code=429)
        res_rl = TikTokDisplayConnector(tt_cfg, session=mock_429).sync_into_db(db)
        self.assertEqual(res_rl["status"], "temporarily_unavailable")

    def test_posting_times_and_statistical_insights_on_isolated_demo_db(self) -> None:
        demo_db = DatabaseManager(self.tmp / "demo_only.db", is_demo=True)
        seed_isolated_demo_database(demo_db, self.cfg)
        pt = analyze_optimal_posting_times(demo_db)
        self.assertEqual(pt["sample_count"], 10)
        self.assertIn("MMT", pt["recommended_hour_range"])
        st = run_statistical_insights(demo_db)
        self.assertEqual(st["forecasting"]["status"], "ready")
        self.assertGreater(st["forecasting"]["train_size"], 0)
        self.assertEqual(st["clusters"]["status"], "exploratory_ready")

        # Verify production DB remains completely uncontaminated!
        prod_posts = self.app.state.prod_db.fetch_all("SELECT * FROM published_posts")
        self.assertEqual(len(prod_posts), 0)


if __name__ == "__main__":
    unittest.main()
