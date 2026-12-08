"""Section 68: Complete 20-Step Founder Acceptance Test (End-to-End API Workflow)."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from PIL import Image

from sabei_studio.config import AppConfig
from sabei_studio.security import rate_limiter
from sabei_studio.web import create_app


class TestFounderAcceptance20Steps(unittest.TestCase):
    def setUp(self) -> None:
        rate_limiter.reset()
        self.tmp = Path(tempfile.mkdtemp(prefix="sabei_e2e_"))
        self.app = create_app(AppConfig(data_dir=self.tmp))
        self.admin_client = TestClient(self.app)
        self.admin_client.post("/api/auth/bootstrap", json={
            "email": "thet@sabei.test", "password": "ThetStrongPassword!123",
            "display_name": "Thet", "preferred_address": "Thet"
        })
        inv = self.admin_client.post("/api/auth/invitations", json={
            "invitee_name": "Daw Sabei", "preferred_address": "မေမေ",
            "invitee_email": "maymay@sabei.test", "role_key": "business_owner"
        }).json()
        self.founder = TestClient(self.app)
        self.founder.post("/api/auth/invitations/redeem", json={
            "token": inv["invite_token"], "email": "maymay@sabei.test", "password": "MayMayStrongPassword!123"
        })
        # Seed 1 historical post so Step 5 comparison retrieves a real match
        self.founder.post("/api/social/archive", json={
            "platform": "facebook",
            "title": "ဂရန်မြေ ဝယ်ယူရာတွင် စရန်မချမီ စစ်ဆေးရမည့် အချက်များ",
            "caption": "ဂရန်မြေ ဝယ်ယူတော့မည်ဆိုပါက စရန်ငွေမပေးမီ မူရင်းဂရန်စာချုပ် စစ်မှန်မှုနှင့် အမည်ပေါက် စစ်ဆေးပါ။",
            "published_at": "2026-10-15T12:30:00Z",
            "views": 11500, "reactions_likes": 520, "comments": 45, "shares": 98,
        })

    def test_founder_20_step_daily_journey(self) -> None:
        # 1. Sign in verified (Business Owner greeting 'မင်္ဂလာပါ မေမေ ❤️')
        home = self.founder.get("/api/dashboard/home").json()
        self.assertIn("မေမေ", home["greeting"]["headline"])

        # 2 & 3. Understand today's recommendation & suggested publishing window
        rec = home["primary_recommendation"]
        self.assertIsNotNone(rec)
        self.assertTrue(len(rec["suggested_time_window"]) > 5)

        # 4. Open proposed caption as draft
        outline = (rec.get("criteria_breakdown") or {}).get("draft_outline_my") or rec["reason_my"]
        draft = self.founder.post("/api/content/drafts", json={
            "title": rec["title_my"], "platform": rec["platform"], "category": rec["category"],
            "caption_my": outline, "planned_date": "2026-12-09", "planned_time": "19:00",
        }).json()["draft"]
        did = draft["id"]

        # 5. Compare proposal against historical post
        sim = self.founder.post("/api/content/similarity-check", json={
            "title": draft["title"], "caption": draft["caption_my"], "draft_id": did
        }).json()
        self.assertIn("matches", sim)

        # 6. Edit Burmese caption
        upd = self.founder.put(f"/api/content/drafts/{did}", json={
            "title": draft["title"], "platform": "facebook",
            "caption_my": outline + "\n\nစံပယ်အိမ်ခြံမြေ Hotline 09 5032315 သို့ ဆက်သွယ်နိုင်ပါသည်။",
            "planned_date": "2026-12-10", "planned_time": "19:30",
        }).json()["draft"]

        # 7, 8, 9. Upload image, auto-apply official logo, preview branded image
        img_buf = io.BytesIO()
        Image.new("RGB", (1080, 1080), color=(240, 236, 228)).save(img_buf, format="JPEG")
        media = self.founder.post(
            "/api/media/upload",
            files={"file": ("daily_post.jpg", io.BytesIO(img_buf.getvalue()), "image/jpeg")},
            data={"auto_brand": "true"},
        ).json()["asset"]
        self.assertEqual(media["has_official_logo"], 1)
        self.assertEqual(self.founder.get(f"/api/media/{media['id']}/file?version=processed").status_code, 200)

        # 10, 11, 12. Attach image, select platform, change publication date
        self.founder.put(f"/api/content/drafts/{did}", json={
            "title": upd["title"], "platform": "facebook", "caption_my": upd["caption_my"],
            "media_ids": [media["id"]], "planned_date": "2026-12-11", "planned_time": "19:00",
        })

        # 13. Complete evidence-backed legal review (if triggered) & approve content
        if upd["requires_legal_review"]:
            self.assertEqual(self.founder.post(f"/api/content/drafts/{did}/legal-verify", json={
                "sources": ["Sabei Legal Department Reference"],
                "source_date": "2026-12-01",
                "verification_notes": "Verified by founder against official grant land procedures.",
                "confirmed": True,
            }).status_code, 200)
        app_res = self.founder.post(f"/api/content/drafts/{did}/approve")
        self.assertEqual(app_res.status_code, 200)

        # 14, 15, 16. Export package (caption + branded media) & external tool link present
        detail = self.founder.get(f"/api/content/drafts/{did}").json()["draft"]
        self.assertTrue(detail["publication_safety_review"]["ready_for_manual_publish"])
        self.assertEqual(self.founder.get(f"/api/content/drafts/{did}/export-zip").status_code, 200)

        # 17. Record successful manual publication
        pub_res = self.founder.post(f"/api/content/drafts/{did}/manual-publish", json={
            "permalink": "https://www.facebook.com/sabei.realestate1/posts/999"
        })
        self.assertEqual(pub_res.status_code, 200)
        self.assertEqual(pub_res.json()["draft"]["status"], "published")

        # 18. View recent analytics
        ana = self.founder.get("/api/analytics/dashboard").json()
        self.assertTrue(ana["has_data"])
        self.assertGreaterEqual(ana["observation_count"], 2)

        # 19. Ask AI assistant for help
        ai = self.founder.post("/api/ai/assistant", json={"message": "ဘယ်အချိန်တင်ရင် ကောင်းမလဲ။"}).json()
        self.assertEqual(ai["tool_used"], "analyze_optimal_posting_times")

        # 20. Open relevant Burmese tutorial
        tut = self.founder.post("/api/tutorials/ask", json={"question": "Facebook မှာ တင်ချိန် ဘယ်လိုသတ်မှတ်ရမလဲ။"}).json()
        self.assertTrue(tut["found"])
        self.assertEqual(tut["matched_tutorial"]["slug"], "meta-business-suite")


if __name__ == "__main__":
    unittest.main()
