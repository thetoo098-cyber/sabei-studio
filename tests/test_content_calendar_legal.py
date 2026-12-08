"""Automated Tests: Content Lifecycle, Revisions, Mandatory Legal Gate (ဂရန်), Calendar & ZIP Export."""

from __future__ import annotations

import io
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from sabei_studio.config import AppConfig
from sabei_studio.localization import format_yangon_date, to_numerals
from sabei_studio.security import rate_limiter
from sabei_studio.web import create_app


class TestContentCalendarLegal(unittest.TestCase):
    def setUp(self) -> None:
        rate_limiter.reset()
        self.tmp = Path(tempfile.mkdtemp(prefix="sabei_content_"))
        self.app = create_app(AppConfig(data_dir=self.tmp))
        self.client = TestClient(self.app)
        self.client.post("/api/auth/bootstrap", json={
            "email": "owner@sabei.test", "password": "StrongPassword!123",
            "display_name": "Founder", "preferred_address": "မေမေ"
        })

    def test_legal_review_gate_garan_spelling_revisions_and_export(self) -> None:
        # Create draft with WRONG spelling of ဂရန် ('ဂရမ်') and legal keywords
        res = self.client.post("/api/content/drafts", json={
            "title": "ဂရမ်မြေ ဝယ်ယူရာတွင် အခွန်စစ်ဆေးခြင်း",
            "platform": "facebook",
            "category": "real_estate_legal_education",
            "caption_my": "ဂရမ်မြေ ဝယ်ယူမီ စာချုပ်နှင့် အခွန်အချက်အလက် စစ်ဆေးပါ။",
            "planned_date": "2026-12-15",
            "planned_time": "19:00",
        })
        self.assertEqual(res.status_code, 200)
        draft = res.json()["draft"]
        did = draft["id"]
        self.assertTrue(draft["requires_legal_review"])
        self.assertGreater(len(draft["legal_scan"]["spelling_warnings"]), 0)

        # Approval MUST fail because of wrong ဂရမ် spelling AND unverified legal claims
        r_app_fail = self.client.post(f"/api/content/drafts/{did}/approve")
        self.assertEqual(r_app_fail.status_code, 400)

        # Fix spelling to mandatory ဂရန်
        r_fix = self.client.post(f"/api/content/drafts/{did}/fix-garan")
        self.assertEqual(r_fix.status_code, 200)
        self.assertIn("ဂရန်မြေ", r_fix.json()["draft"]["title"])
        self.assertNotIn("ဂရမ်", r_fix.json()["draft"]["caption_my"])

        # Still cannot approve until explicit legal verification is recorded
        self.assertEqual(self.client.post(f"/api/content/drafts/{did}/approve").status_code, 400)

        # Perform evidence-backed legal verification
        r_lv = self.client.post(f"/api/content/drafts/{did}/legal-verify", json={
            "sources": ["Sabei Legal Team 2026"],
            "source_date": "2026-12-01",
            "verification_notes": "Verified against current YCDC grant land checklist.",
            "confirmed": True,
        })
        self.assertEqual(r_lv.status_code, 200)

        # Now approval succeeds -> scheduled because planned_date is set
        r_app = self.client.post(f"/api/content/drafts/{did}/approve")
        self.assertEqual(r_app.status_code, 200)
        self.assertEqual(r_app.json()["draft"]["status"], "scheduled")

        # Edit caption creates a new revision and resets legal verification on legal content
        r_upd = self.client.put(f"/api/content/drafts/{did}", json={
            "title": "ဂရန်မြေ ဝယ်ယူရာတွင် စစ်ဆေးရမည့် အချက်များ",
            "caption_my": "ဂရန်မြေ မူရင်းစာချုပ်နှင့် အမည်ပေါက် စစ်ဆေးပါ။",
            "planned_date": "2026-12-16",
            "planned_time": "19:30",
        })
        self.assertEqual(r_upd.status_code, 200)
        revs = r_upd.json()["draft"]["revisions"]
        self.assertGreaterEqual(len(revs), 3)

        # Restore previous revision works
        old_rev = revs[-1]["id"]
        r_rest = self.client.post(f"/api/content/drafts/{did}/restore/{old_rev}")
        self.assertEqual(r_rest.status_code, 200)

        # Re-fix, re-verify with evidence, approve, export ZIP, and record manual publication
        self.client.post(f"/api/content/drafts/{did}/fix-garan")
        self.client.post(f"/api/content/drafts/{did}/legal-verify", json={
            "sources": ["Verified Sabei Legal Checklist"],
            "verification_notes": "Re-verified after revision restore.",
            "confirmed": True,
        })
        self.assertEqual(self.client.post(f"/api/content/drafts/{did}/approve").status_code, 200)

        r_zip = self.client.get(f"/api/content/drafts/{did}/export-zip")
        self.assertEqual(r_zip.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(r_zip.content), "r") as zf:
            self.assertIn("caption_burmese.txt", zf.namelist())
            self.assertIn("package_metadata.json", zf.namelist())
            txt = zf.read("caption_burmese.txt").decode("utf-8")
            self.assertIn("ဂရန်", txt)

        r_pub = self.client.post(f"/api/content/drafts/{did}/manual-publish", json={
            "permalink": "https://www.facebook.com/sabei.realestate1/posts/123456"
        })
        self.assertEqual(r_pub.status_code, 200)
        self.assertEqual(r_pub.json()["draft"]["status"], "published")

    def test_calendar_reschedule_duplicate_and_yangon_timezone(self) -> None:
        self.client.post("/api/content/drafts", json={
            "title": "Calendar Post", "platform": "facebook", "caption_my": "မင်္ဂလာပါ", "planned_date": "2026-12-10"
        })
        cal = self.client.get("/api/calendar?year=2026&month=12").json()
        self.assertEqual(len(cal["entries"]), 1)
        eid = cal["entries"][0]["id"]
        did = cal["entries"][0]["draft_id"]

        r_mv = self.client.patch(f"/api/calendar/{eid}/reschedule", json={"new_date": "2026-12-20", "new_time": "20:00"})
        self.assertEqual(r_mv.status_code, 200)
        self.assertEqual(r_mv.json()["entry"]["entry_date"], "2026-12-20")

        r_dup = self.client.post(f"/api/calendar/duplicate/{did}", json={"target_date": "2026-12-22"})
        self.assertEqual(r_dup.status_code, 200)
        self.assertIn("မိတ္တူ", r_dup.json()["draft"]["title"])

        # Asia/Yangon UTC+6:30 timezone conversion check (12:30 UTC -> 19:00 MMT)
        mmt = format_yangon_date("2026-12-08T12:30:00Z", numeral_style="arabic")
        self.assertIn("19:00 MMT", mmt)
        self.assertEqual(to_numerals("2026", "burmese"), "၂၀၂၆")


if __name__ == "__main__":
    unittest.main()
