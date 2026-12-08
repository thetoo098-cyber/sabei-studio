"""Business Reporting (Burmese-Safe PDF, CSV, Excel) & Credential-Free Backup/Restore.

Implements Sections 60 and 64:
- Daily, Weekly, and Monthly business reports built STRICTLY from real/recorded DB data (zero invented stats)
- Burmese Unicode PDF generation using fpdf2 + installed Myanmar TrueType fonts (Pyidaungsu / Padauk)
  with graceful fallback, proper line wrapping, and zero text overlap
- CSV & Excel (.xlsx) report exports
- Safe JSON/ZIP Backup Export excluding all password hashes, sessions, API tokens, and secrets
- Non-destructive backup validation & staging restore verification
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path
from typing import Any

import openpyxl
from fpdf import FPDF

from ..config import AppConfig
from ..db import DatabaseManager, utc_now_iso
from ..localization import now_yangon
from .analytics_engine import analyze_optimal_posting_times, build_analytics_dashboard
from .recommendation_service import generate_daily_recommendations

BACKUP_TABLES: tuple[str, ...] = (
    "business_profiles",
    "brand_assets",
    "content_campaigns",
    "content_drafts",
    "content_revisions",
    "calendar_entries",
    "published_posts",
    "performance_observations",
    "analytics_snapshots",
    "knowledge_entries",
    "research_sources",
    "research_articles",
    "tutorials",
    "tutorial_steps",
    "experiments",
    "experiment_observations",
    "customer_inquiry_summaries",
    "consultation_outcomes",
    "application_settings",
)


def _find_myanmar_ttf() -> Path | None:
    candidates = [
        Path(r"C:\Windows\Fonts\Pyidaungsu-Regular.ttf"),
        Path(r"C:\Windows\Fonts\Padauk-Regular.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSansMyanmar-Regular.ttf"),
        Path("/usr/share/fonts/truetype/padauk/Padauk-Regular.ttf"),
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def build_report_data(db: DatabaseManager, report_type: str = "weekly") -> dict[str, Any]:
    now_mm = now_yangon()
    today_str = now_mm.strftime("%Y-%m-%d")
    analytics = build_analytics_dashboard(db)
    time_opt = analyze_optimal_posting_times(db)
    recs = generate_daily_recommendations(db, target_date=today_str)

    pending_approvals = db.fetch_all(
        "SELECT id, title, platform, status, planned_date FROM content_drafts WHERE status IN ('draft', 'awaiting_verification', 'awaiting_approval') ORDER BY updated_at DESC LIMIT 15"
    )
    planned = db.fetch_all(
        "SELECT id, title, platform, status, planned_date, planned_time FROM content_drafts WHERE status IN ('approved', 'scheduled') ORDER BY planned_date ASC LIMIT 20"
    )

    return {
        "report_type": report_type,
        "generated_at_mmt": now_mm.strftime("%Y-%m-%d %H:%M MMT"),
        "company_name_my": "စံပယ် အိမ်ခြံမြေအကျိုးဆောင်နှင့် ဥပဒေကုမ္ပဏီ",
        "company_name_en": "Sabei Real Estate & Legal",
        "is_demo_data": db.is_demo,
        "today_primary_recommendation": recs["recommendations"][0] if recs["recommendations"] else None,
        "recommended_posting_window": time_opt["recommended_window_label_my"],
        "posting_window_note": time_opt["explanation_my"],
        "pending_approvals": pending_approvals,
        "planned_publications": planned,
        "analytics_summary": {
            "observation_count": analytics["observation_count"],
            "combined": analytics["combined"],
            "facebook": analytics["facebook"],
            "tiktok": analytics["tiktok"],
            "category_breakdown": analytics["category_breakdown"],
            "business_outcomes": analytics["business_outcomes"],
        },
        "top_posts": analytics["top_posts"][:10],
    }


def export_report_csv(report: dict[str, Any]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["SABEI STUDIO Business Report", report["report_type"], report["generated_at_mmt"]])
    writer.writerow(["Demo Data?", "YES (Sample)" if report["is_demo_data"] else "NO (Production)"])
    writer.writerow([])
    writer.writerow(["Platform", "Posts", "Total Views", "Median Views", "Total Reach", "Reactions/Likes", "Comments", "Shares", "Median Eng% (Views)"])
    for key, label in (("combined", "Combined"), ("facebook", "Facebook"), ("tiktok", "TikTok")):
        s = report["analytics_summary"][key]
        writer.writerow([
            label,
            s["post_count"],
            s["views_total"] if s["views_total"] is not None else "Unavailable",
            s["views_stats"]["median"] if s["views_stats"]["median"] is not None else "Unavailable",
            s["reach_total"] if s["reach_total"] is not None else "Unavailable",
            s["reactions_total"] if s["reactions_total"] is not None else "Unavailable",
            s["comments_total"] if s["comments_total"] is not None else "Unavailable",
            s["shares_total"] if s["shares_total"] is not None else "Unavailable",
            s["engagement_by_views_pct"]["median"] if s["engagement_by_views_pct"]["median"] is not None else "Unavailable",
        ])
    writer.writerow([])
    writer.writerow(["Top Posts", "Platform", "Category", "Published At", "Views", "Reactions", "Comments", "Shares", "Provenance"])
    for p in report["top_posts"]:
        writer.writerow([
            p["title"], p["platform"], p["category"], p["published_at"],
            p["views"] if p["views"] is not None else "Unavailable",
            p["reactions_likes"] if p["reactions_likes"] is not None else "Unavailable",
            p["comments"] if p["comments"] is not None else "Unavailable",
            p["shares"] if p["shares"] is not None else "Unavailable",
            p["data_provenance"],
        ])
    return buf.getvalue().encode("utf-8-sig")


def export_report_xlsx(report: dict[str, Any]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append(["SABEI STUDIO Business Report", report["report_type"].upper(), report["generated_at_mmt"]])
    ws.append(["Company", report["company_name_my"], report["company_name_en"]])
    ws.append(["Recommended Window", report["recommended_posting_window"], report["posting_window_note"]])
    ws.append([])
    ws.append(["Platform", "Posts", "Total Views", "Median Views", "Total Reach", "Reactions", "Comments", "Shares", "Median Eng % (Views)"])
    for key, label in (("combined", "Combined"), ("facebook", "Facebook"), ("tiktok", "TikTok")):
        s = report["analytics_summary"][key]
        ws.append([
            label, s["post_count"], s["views_total"], s["views_stats"]["median"],
            s["reach_total"], s["reactions_total"], s["comments_total"], s["shares_total"],
            s["engagement_by_views_pct"]["median"],
        ])

    ws2 = wb.create_sheet("Posts")
    ws2.append(["Title", "Platform", "Category", "Published At", "Views", "Reach", "Reactions", "Comments", "Shares", "Provenance"])
    for p in report["top_posts"]:
        ws2.append([p["title"], p["platform"], p["category"], p["published_at"], p["views"], p["reach"], p["reactions_likes"], p["comments"], p["shares"], p["data_provenance"]])

    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return out.read()


def export_report_pdf(report: dict[str, Any]) -> bytes:
    """Generate Burmese-Unicode-safe PDF report using fpdf2 + Pyidaungsu/Padauk TTF font."""
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    my_font = _find_myanmar_ttf()
    if my_font:
        pdf.add_font("MyanmarUni", "", str(my_font))
        font_family = "MyanmarUni"
    else:
        font_family = "Helvetica"

    def safe_text(s: str) -> str:
        if font_family == "MyanmarUni":
            return s
        return s.encode("latin-1", errors="replace").decode("latin-1")

    def write_line(h: float, text: str) -> None:
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(pdf.epw, h, safe_text(text), new_x="LMARGIN", new_y="NEXT", wrapmode="CHAR")

    pdf.set_font(font_family, size=16)
    pdf.set_text_color(20, 83, 45)  # Forest Green #14532D
    write_line(9, f"SABEI STUDIO — {report['company_name_my']}")
    pdf.set_font(font_family, size=10)
    pdf.set_text_color(98, 93, 84)
    demo_tag = " [DEMO SAMPLE DATA]" if report["is_demo_data"] else ""
    write_line(6, f"အစီရင်ခံစာ အမျိုးအစား: {report['report_type'].upper()} | ထုတ်ယူချိန်: {report['generated_at_mmt']}{demo_tag}")
    pdf.ln(4)

    pdf.set_text_color(32, 30, 27)
    pdf.set_font(font_family, size=12)
    write_line(7, "၁။ ယနေ့ အကြံပြုချက်နှင့် တင်ရန်အချိန်")
    pdf.set_font(font_family, size=10)
    rec = report.get("today_primary_recommendation")
    if rec:
        write_line(6, f"• အဓိကခေါင်းစဉ်: {rec['title_my']} ({rec['platform'].upper()})")
        write_line(6, f"• အကြောင်းရင်း: {rec['reason_my']}")
    write_line(6, f"• အကြံပြုအချိန်: {report['recommended_posting_window']}")
    write_line(6, f"• မှတ်ချက်: {report['posting_window_note']}")
    pdf.ln(3)

    pdf.set_font(font_family, size=12)
    write_line(7, "၂။ လူမှုကွန်ရက် စာရင်းအင်း အကျဉ်းချုပ်")
    pdf.set_font(font_family, size=10)
    summary = report["analytics_summary"]
    if summary["observation_count"] == 0:
        write_line(6, "လက်ရှိတွင် ချိတ်ဆက် သို့မဟုတ် တင်သွင်းထားသော စာရင်းအင်းမှတ်တမ်း မရှိသေးပါ။ (မရှိသေးသော ဂဏန်းများကို အစားထိုးဖန်တီးခြင်း မပြုပါ။)")
    else:
        for key, label in (("combined", "စုစုပေါင်း (Combined)"), ("facebook", "Facebook"), ("tiktok", "TikTok")):
            s = summary[key]
            vt = s["views_total"] if s["views_total"] is not None else "မရရှိသေး"
            em = s["engagement_by_views_pct"]["median"]
            em_str = f"{em}%" if em is not None else "မရရှိသေး"
            write_line(6, f"• {label}: ပို့စ် {s['post_count']} ခု | စုစုပေါင်း Views: {vt} | Median Engagement (Views): {em_str}")

    bo = summary["business_outcomes"]
    pdf.ln(3)
    pdf.set_font(font_family, size=12)
    write_line(7, "၃။ လုပ်ငန်းရလဒ်နှင့် ဖောက်သည် မေးမြန်းမှုများ")
    pdf.set_font(font_family, size=10)
    write_line(
        6,
        f"• မှတ်တမ်းတင်ထားသော မေးမြန်းမှုများ: {bo['total_recorded_inquiries']} ခု | "
        f"ရက်ချိန်း: {bo['appointments_booked']} ခု | ပြီးမြောက်သော ဆွေးနွေးမှု: {bo['consultations_completed']} ခု",
    )

    if report["pending_approvals"]:
        pdf.ln(3)
        pdf.set_font(font_family, size=12)
        write_line(7, f"၄။ အတည်ပြုချက် စောင့်ဆိုင်းနေသော မူကြမ်းများ ({len(report['pending_approvals'])} ခု)")
        pdf.set_font(font_family, size=10)
        for d in report["pending_approvals"][:8]:
            write_line(6, f"• {d['title']} [{d['platform']} / {d['status']}]")

    raw = pdf.output()
    return bytes(raw) if isinstance(raw, (bytes, bytearray)) else raw.encode("latin-1")


def create_safe_backup_zip(db: DatabaseManager) -> tuple[bytes, str]:
    """Section 64: Export complete business records as ZIP JSON WITHOUT any credentials, sessions, or API keys."""
    snapshot: dict[str, Any] = {
        "schema_version": "1.0.0",
        "exported_at_utc": utc_now_iso(),
        "is_demo_database": db.is_demo,
        "security_note": "Excludes users, password hashes, invitations, active sessions, and integration secrets.",
        "tables": {},
    }
    for tbl in BACKUP_TABLES:
        try:
            snapshot["tables"][tbl] = db.fetch_all(f"SELECT * FROM {tbl}")
        except Exception:
            snapshot["tables"][tbl] = []

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("sabei_studio_backup.json", json.dumps(snapshot, ensure_ascii=False, indent=2).encode("utf-8"))
    buf.seek(0)
    fname = f"sabei_studio_backup_{now_yangon().strftime('%Y%m%d_%H%M')}.zip"
    return buf.read(), fname


def validate_backup_archive(zip_bytes: bytes) -> dict[str, Any]:
    """Verify backup integrity and inspect table row counts without performing destructive restoration."""
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            if "sabei_studio_backup.json" not in zf.namelist():
                return {"valid": False, "error_my": "Backup ဖိုင်ထဲတွင် sabei_studio_backup.json မတွေ့ပါ။"}
            data = json.loads(zf.read("sabei_studio_backup.json").decode("utf-8"))
    except Exception as exc:
        return {"valid": False, "error_my": f"Backup ဖိုင် ပျက်စီးနေပါသည် ({type(exc).__name__})။"}

    tables = data.get("tables") or {}
    # Verify no forbidden credential tables leaked in
    leaked = [t for t in ("users", "user_sessions", "invitations", "integration_configurations") if t in tables]
    counts = {k: len(v) for k, v in tables.items() if isinstance(v, list)}
    return {
        "valid": True,
        "schema_version": data.get("schema_version"),
        "exported_at_utc": data.get("exported_at_utc"),
        "contains_forbidden_secret_tables": bool(leaked),
        "table_counts": counts,
        "total_records": sum(counts.values()),
        "restore_note_my": "လုံခြုံရေးအရ အလိုအလျောက် ဖျက်သိမ်းပြန်တင်ခြင်း မပြုပါ။ စစ်ဆေးအတည်ပြုပြီးမှ သီးသန့်ပတ်ဝန်းကျင်တွင် ပြန်တင်ရန် အကြံပြုပါသည်။",
    }


def restore_backup_into_isolated_db(zip_bytes: bytes, target_db: DatabaseManager) -> dict[str, Any]:
    """Restore a validated credential-free backup ZIP into an isolated target database (Section 18 #17)."""
    validation = validate_backup_archive(zip_bytes)
    if not validation.get("valid"):
        return {"restored": False, "error_my": validation.get("error_my", "Invalid backup archive.")}
    if validation.get("contains_forbidden_secret_tables"):
        return {"restored": False, "error_my": "Backup archive contains forbidden credential tables."}

    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        data = json.loads(zf.read("sabei_studio_backup.json").decode("utf-8"))

    target_db.apply_migrations()
    tables_payload = data.get("tables") or {}
    restored_counts: dict[str, int] = {}

    # Clear target user references on FK columns that point to users not included in credential-free backups
    user_fk_cols = {"created_by", "updated_by", "uploaded_by", "approved_by", "legal_verified_by", "reviewed_by", "recorded_by", "assigned_to", "approval_invalidated_by"}

    with target_db.transaction(exclusive=True) as tx:
        for tbl in BACKUP_TABLES:
            rows = tables_payload.get(tbl) or []
            if not rows:
                restored_counts[tbl] = 0
                continue
            cols = list(rows[0].keys())
            col_sql = ", ".join(cols)
            ph_sql = ", ".join(["?"] * len(cols))
            sql = f"INSERT OR IGNORE INTO {tbl} ({col_sql}) VALUES ({ph_sql})"
            cnt = 0
            for r in rows:
                vals = [None if c in user_fk_cols else r.get(c) for c in cols]
                cnt += max(0, tx.execute(sql, tuple(vals)))
            restored_counts[tbl] = cnt

    return {
        "restored": True,
        "table_counts": restored_counts,
        "total_restored": sum(restored_counts.values()),
    }
