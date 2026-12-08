"""Application configuration & strict production prerequisite validation for SABEI STUDIO v1.1.

SUPREME FINANCIAL POLICY:
- Maximum authorized additional expenditure is PERMANENTLY USD 0.00.
- All paid/billable activation pathways have been removed.
- Permanent media storage & Google Drive are DISABLED by default (minimal ephemeral processing + direct download).
- Initial production release is restricted to TWO authorized accounts (Thet & Mother);
  staff onboarding is disabled by default while preserving staff role architecture for future expansion.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass

PROJECT_ROOT = Path(__file__).resolve().parent.parent
YANGON_TZ = ZoneInfo("Asia/Yangon")

_PLACEHOLDER_MARKERS = (
    "change-me",
    "replace-with",
    "your_",
    "your-",
    "<password>",
    "example.com",
    "placeholder",
    "secret123",
    "changeme",
)


def _looks_placeholder(val: str) -> bool:
    low = (val or "").strip().lower()
    if not low:
        return True
    return any(m in low for m in _PLACEHOLDER_MARKERS)


@dataclass
class AppConfig:
    env: str = field(default_factory=lambda: os.getenv("SABEI_ENV", "development").strip().lower())
    host: str = field(default_factory=lambda: os.getenv("SABEI_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: int(os.getenv("SABEI_PORT", "8080")))
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("SABEI_DATA_DIR", str(PROJECT_ROOT / "data"))).resolve())
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "").strip())
    allow_sqlite_in_production: bool = field(default_factory=lambda: os.getenv("SABEI_ALLOW_SQLITE_IN_PROD", "0") == "1")
    pg_pool_min: int = field(default_factory=lambda: int(os.getenv("SABEI_PG_POOL_MIN", "1")))
    pg_pool_max: int = field(default_factory=lambda: int(os.getenv("SABEI_PG_POOL_MAX", "6")))
    host_memory_limit_mb: int = field(default_factory=lambda: int(os.getenv("SABEI_HOST_MEMORY_LIMIT_MB", "512")))

    # Minimal Media Storage Strategy (Permanent storage DISABLED by default — Section 12 & Audit #5)
    permanent_storage_enabled: bool = field(default_factory=lambda: os.getenv("SABEI_PERMANENT_STORAGE_ENABLED", "0") == "1")
    storage_backend: str = field(default_factory=lambda: os.getenv("SABEI_STORAGE_BACKEND", "ephemeral").strip().lower())
    ephemeral_media_ttl_minutes: int = field(default_factory=lambda: int(os.getenv("SABEI_EPHEMERAL_MEDIA_TTL_MINUTES", "30")))
    max_ephemeral_storage_mb: int = field(default_factory=lambda: int(os.getenv("SABEI_MAX_EPHEMERAL_STORAGE_MB", "120")))
    max_demo_storage_mb: int = field(default_factory=lambda: int(os.getenv("SABEI_MAX_DEMO_STORAGE_MB", "50")))
    supabase_url: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", "").strip().rstrip("/"))
    supabase_service_role_key: str = field(default_factory=lambda: os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip())
    supabase_storage_bucket: str = field(default_factory=lambda: os.getenv("SUPABASE_STORAGE_BUCKET", "sabei-private-media").strip())
    media_retention_days: int = field(default_factory=lambda: int(os.getenv("SABEI_MEDIA_RETENTION_DAYS", "30")))
    max_storage_mb: int = field(default_factory=lambda: int(os.getenv("SABEI_MAX_STORAGE_MB", "800")))

    # Optional Google Drive Integration (Disabled by Default — Sections 13 & 14)
    google_drive_enabled: bool = field(default_factory=lambda: os.getenv("SABEI_GOOGLE_DRIVE_ENABLED", "0") == "1")
    google_drive_client_id: str = field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_CLIENT_ID", "").strip())
    google_drive_client_secret: str = field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_CLIENT_SECRET", "").strip())
    google_drive_folder_id: str = field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_FOLDER_ID", "").strip())
    google_drive_access_token: str = field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_ACCESS_TOKEN", "").strip())
    google_drive_refresh_token: str = field(default_factory=lambda: os.getenv("GOOGLE_DRIVE_REFRESH_TOKEN", "").strip())

    # Initial Two-User Release Controls (Thet & Mother only; staff onboarding disabled by default — Section 7 & 26)
    allow_staff_onboarding: bool = field(default_factory=lambda: os.getenv("SABEI_ALLOW_STAFF_ONBOARDING", "0") == "1")
    initial_max_users: int = 2

    # Auth, Primary Google OAuth (Exact Two-User Allowlist), CSRF & Emergency Admin Provisioning
    session_secret: str = field(default_factory=lambda: os.getenv("SABEI_SESSION_SECRET", "").strip())
    bootstrap_token: str = field(default_factory=lambda: os.getenv("SABEI_BOOTSTRAP_TOKEN", "").strip())
    cookie_secure: bool = field(default_factory=lambda: os.getenv("SABEI_COOKIE_SECURE", "0") == "1")
    csrf_enabled: bool = field(default_factory=lambda: os.getenv("SABEI_CSRF_ENABLED", "1") == "1")
    google_oauth_client_id: str = field(default_factory=lambda: os.getenv("GOOGLE_OAUTH_CLIENT_ID", "").strip())
    google_oauth_client_secret: str = field(default_factory=lambda: os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "").strip())
    google_oauth_redirect_uri: str = field(default_factory=lambda: os.getenv("GOOGLE_OAUTH_REDIRECT_URI", "").strip())
    thet_google_email: str = field(default_factory=lambda: os.getenv("SABEI_THET_GOOGLE_EMAIL", "").strip().lower())
    mother_google_email: str = field(default_factory=lambda: os.getenv("SABEI_MOTHER_GOOGLE_EMAIL", "").strip().lower())
    allowed_emails: list[str] = field(default_factory=lambda: [
        e.strip().lower() for e in os.getenv("SABEI_ALLOWED_EMAILS", "").split(",") if e.strip()
    ])
    cors_origins: list[str] = field(default_factory=lambda: [
        o.strip() for o in os.getenv("SABEI_CORS_ORIGINS", "http://127.0.0.1:8080,http://localhost:8080").split(",") if o.strip()
    ])
    session_ttl_hours: int = 72
    max_image_upload_mb: int = 10
    max_import_upload_mb: int = 10

    # Permanent Zero-Spending AI & Integration Controls (USD 0.00 immutable max)
    emergency_integrations_disabled: bool = field(default_factory=lambda: os.getenv("SABEI_EMERGENCY_INTEGRATIONS_DISABLED", "0") == "1")
    ai_company_daily_limit: int = field(default_factory=lambda: int(os.getenv("SABEI_AI_COMPANY_DAILY_LIMIT", "120")))
    ai_employee_daily_limit: int = field(default_factory=lambda: int(os.getenv("SABEI_AI_EMPLOYEE_DAILY_LIMIT", "30")))
    ai_monthly_request_limit: int = field(default_factory=lambda: int(os.getenv("SABEI_AI_MONTHLY_REQUEST_LIMIT", "1500")))
    ai_emergency_disabled: bool = field(default_factory=lambda: os.getenv("SABEI_AI_EMERGENCY_DISABLED", "0") == "1")
    gemini_enabled: bool = field(default_factory=lambda: os.getenv("SABEI_GEMINI_ENABLED", "0") == "1")
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", "").strip())
    gemini_model: str = field(default_factory=lambda: os.getenv("SABEI_GEMINI_MODEL", "gemini-2.5-flash").strip())
    gemini_free_tier_verified: bool = field(default_factory=lambda: os.getenv("SABEI_GEMINI_FREE_TIER_VERIFIED", "0") == "1")
    ollama_enabled: bool = field(default_factory=lambda: os.getenv("SABEI_OLLAMA_ENABLED", "0") == "1")
    ollama_base_url: str = field(default_factory=lambda: os.getenv("SABEI_OLLAMA_BASE_URL", "http://127.0.0.1:11434").strip())
    ollama_model: str = field(default_factory=lambda: os.getenv("SABEI_OLLAMA_MODEL", "").strip())

    # Official Social Integrations (Free Read-Only Only; Never Hardcoded)
    facebook_graph_version: str = field(default_factory=lambda: os.getenv("FACEBOOK_GRAPH_VERSION", "v22.0").strip())
    facebook_app_id: str = field(default_factory=lambda: os.getenv("FACEBOOK_APP_ID", "").strip())
    facebook_app_secret: str = field(default_factory=lambda: os.getenv("FACEBOOK_APP_SECRET", "").strip())
    facebook_page_id: str = field(default_factory=lambda: os.getenv("FACEBOOK_PAGE_ID", "").strip())
    facebook_access_token: str = field(default_factory=lambda: os.getenv("FACEBOOK_ACCESS_TOKEN", "").strip())

    tiktok_client_key: str = field(default_factory=lambda: os.getenv("TIKTOK_CLIENT_KEY", "").strip())
    tiktok_client_secret: str = field(default_factory=lambda: os.getenv("TIKTOK_CLIENT_SECRET", "").strip())
    tiktok_access_token: str = field(default_factory=lambda: os.getenv("TIKTOK_ACCESS_TOKEN", "").strip())
    tiktok_refresh_token: str = field(default_factory=lambda: os.getenv("TIKTOK_REFRESH_TOKEN", "").strip())

    def __post_init__(self) -> None:
        self._secret_was_explicit = bool(self.session_secret and not _looks_placeholder(self.session_secret))
        if not self._secret_was_explicit:
            secret_file = self.data_dir / ".session_secret"
            self.data_dir.mkdir(parents=True, exist_ok=True)
            if secret_file.exists():
                self.session_secret = secret_file.read_text(encoding="utf-8").strip()
            else:
                self.session_secret = secrets.token_hex(32)
                try:
                    secret_file.write_text(self.session_secret, encoding="utf-8")
                except OSError:
                    pass
        for sub in (
            "tmp_media",
            "demo_media",
            "uploads",
            "uploads/thumbnails",
            "uploads/processed",
            "brand_assets",
            "exports",
            "backups",
            "temp",
        ):
            (self.data_dir / sub).mkdir(parents=True, exist_ok=True)

    @property
    def ai_monthly_budget_usd(self) -> float:
        """IMMUTABLE permanent maximum additional expenditure: USD 0.00."""
        return 0.0

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    @property
    def uses_postgresql(self) -> bool:
        return self.database_url.startswith(("postgresql://", "postgres://"))

    @property
    def google_oauth_configured(self) -> bool:
        return bool(self.google_oauth_client_id and self.google_oauth_client_secret)

    @property
    def google_role_allowlist(self) -> dict[str, str]:
        """Exact two-user Google OAuth email -> role allowlist (Section 6)."""
        mapping: dict[str, str] = {}
        if self.thet_google_email:
            mapping[self.thet_google_email] = "technical_admin"
        if self.mother_google_email:
            mapping[self.mother_google_email] = "business_owner"
        return mapping

    @property
    def resolved_storage_backend(self) -> str:
        """Default to ephemeral temporary processing unless permanent storage is explicitly enabled."""
        if not self.permanent_storage_enabled:
            return "ephemeral"
        if self.storage_backend == "supabase":
            return "supabase"
        if self.storage_backend == "auto" and self.supabase_url and self.supabase_service_role_key:
            return "supabase"
        return "local"

    @property
    def data_dir_is_ephemeral_tmp(self) -> bool:
        s = str(self.data_dir).replace("\\", "/").lower()
        return s.startswith("/tmp/") or s == "/tmp" or "/appdata/local/temp/" in s

    def validate_database_url_format(self) -> tuple[bool, str]:
        if not self.database_url:
            return False, "DATABASE_URL is empty."
        if not self.uses_postgresql:
            return False, "DATABASE_URL must begin with postgresql:// or postgres://."
        parsed = urlparse(self.database_url)
        if not parsed.hostname or _looks_placeholder(parsed.hostname):
            return False, "DATABASE_URL is missing a valid PostgreSQL hostname."
        if not parsed.username or _looks_placeholder(parsed.username):
            return False, "DATABASE_URL is missing a valid PostgreSQL username."
        if not parsed.password or _looks_placeholder(parsed.password):
            return False, "DATABASE_URL is missing a valid non-placeholder PostgreSQL password."
        db_name = (parsed.path or "").lstrip("/")
        if not db_name or _looks_placeholder(db_name):
            return False, "DATABASE_URL is missing a database name."
        return True, "ok"

    def validate_production_prerequisites(self, *, check_live_db: bool = False) -> tuple[bool, list[str], list[str]]:
        """Validate ALL mandatory database, storage, security, and zero-spending requirements (Audit #3)."""
        from .services.financial_guard import detect_unsupported_billing_env

        errors: list[str] = []
        warnings: list[str] = []

        # Permanent Zero-Spending Policy applies in EVERY environment (dev & production)
        billing_violations = detect_unsupported_billing_env()
        if billing_violations:
            errors.extend(billing_violations)

        # Partial Google OAuth config & exact two-account allowlist check
        if bool(self.google_oauth_client_id) != bool(self.google_oauth_client_secret):
            errors.append("Google OAuth is partially configured: both GOOGLE_OAUTH_CLIENT_ID and GOOGLE_OAUTH_CLIENT_SECRET are required.")
        if self.google_oauth_configured and self.thet_google_email and self.mother_google_email and self.thet_google_email == self.mother_google_email:
            errors.append("SABEI_THET_GOOGLE_EMAIL and SABEI_MOTHER_GOOGLE_EMAIL must be two distinct Google accounts.")

        # Block enabling optional Supabase permanent cloud storage until transactional capacity reservation exists
        if self.storage_backend == "supabase" or (self.permanent_storage_enabled and self.resolved_storage_backend == "supabase"):
            errors.append(
                "Optional Supabase permanent cloud storage is disabled in v1.2 until transactional upload capacity "
                "reservation is implemented. Keep SABEI_PERMANENT_STORAGE_ENABLED=0 and SABEI_STORAGE_BACKEND=ephemeral."
            )

        # Optional Google Drive credential completeness check when explicitly enabled
        if self.google_drive_enabled:
            if _looks_placeholder(self.google_drive_client_id) or _looks_placeholder(self.google_drive_client_secret):
                errors.append("SABEI_GOOGLE_DRIVE_ENABLED=1 requires non-placeholder GOOGLE_DRIVE_CLIENT_ID and GOOGLE_DRIVE_CLIENT_SECRET.")
            if _looks_placeholder(self.google_drive_folder_id):
                errors.append("SABEI_GOOGLE_DRIVE_ENABLED=1 requires a dedicated business folder ID (GOOGLE_DRIVE_FOLDER_ID).")

        if not self.is_production:
            return len(errors) == 0, errors, warnings

        # Production database validation (NEVER silently fall back to SQLite)
        if not self.allow_sqlite_in_production:
            ok_db, db_err = self.validate_database_url_format()
            if not ok_db:
                errors.append(
                    f"Invalid or missing PostgreSQL DATABASE_URL in production ({db_err}). "
                    "Production refuses to silently fall back to local SQLite."
                )
            elif check_live_db:
                try:
                    import psycopg
                    with psycopg.connect(self.database_url, connect_timeout=4) as conn:
                        with conn.cursor() as cur:
                            cur.execute("SELECT 1")
                            cur.fetchone()
                except Exception as exc:
                    errors.append(f"Live PostgreSQL connectivity check failed: {type(exc).__name__}: {exc}")

        if self.google_oauth_configured:
            if not (self.thet_google_email and self.mother_google_email):
                errors.append(
                    "Production Google OAuth requires BOTH SABEI_THET_GOOGLE_EMAIL and SABEI_MOTHER_GOOGLE_EMAIL "
                    "to enforce the exact two-user allowlist."
                )

        # Permanent storage credential validation (Supabase permanent storage remains blocked above)
        if self.permanent_storage_enabled:
            if self.resolved_storage_backend == "local" and self.data_dir_is_ephemeral_tmp:
                errors.append(
                    "Permanent local media storage cannot use ephemeral /tmp in production. "
                    "Keep SABEI_PERMANENT_STORAGE_ENABLED=0 for browser-side Image Studio + direct downloads."
                )

        if not self._secret_was_explicit or len(self.session_secret) < 32:
            errors.append("SABEI_SESSION_SECRET must be explicitly set to at least 32 random non-placeholder characters in production.")
        if not self.cookie_secure:
            errors.append("SABEI_COOKIE_SECURE=1 is required in production for HTTPS-only session cookies.")
        if not (os.getenv("SABEI_ADMIN_EMAIL") and os.getenv("SABEI_ADMIN_PASSWORD")) and not self.bootstrap_token:
            warnings.append(
                "Neither SABEI_ADMIN_EMAIL/PASSWORD nor SABEI_BOOTSTRAP_TOKEN is set; "
                "interactive initial admin bootstrap will be blocked in production until provisioned."
            )
        return len(errors) == 0, errors, warnings

    @property
    def sqlite_path(self) -> Path:
        return self.data_dir / "sabei_studio.db"

    @property
    def demo_sqlite_path(self) -> Path:
        return self.data_dir / "sabei_studio_demo.db"

    @property
    def ephemeral_media_dir(self) -> Path:
        return self.data_dir / "tmp_media"

    @property
    def demo_media_dir(self) -> Path:
        return self.data_dir / "demo_media"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def brand_assets_dir(self) -> Path:
        return self.data_dir / "brand_assets"

    @property
    def exports_dir(self) -> Path:
        return self.data_dir / "exports"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"
