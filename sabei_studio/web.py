"""FastAPI application factory with strict production startup validation for SABEI STUDIO v1.1."""

from __future__ import annotations

import os
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import APP_NAME_EN, APP_NAME_MY, PRODUCT_CODE, __version__
from .config import AppConfig, PROJECT_ROOT
from .db import DatabaseConfigurationError, DatabaseManager, create_production_db, new_id, utc_now_iso
from .routers import (
    ai_knowledge_media_router,
    auth_router,
    content_router,
    dashboard_router,
    social_analytics_router,
)
from .security import ROLE_TECHNICAL_ADMIN, hash_password
from .seed_data import initialize_database
from .services.storage_service import create_storage_backend


def create_app(config: AppConfig | None = None, *, prod_db_override: DatabaseManager | None = None) -> FastAPI:
    cfg = config or AppConfig()

    # Section 21: Strict production prerequisite checks BEFORE booting in production mode!
    if prod_db_override is None:
        ok_prod, prod_errors, prod_warnings = cfg.validate_production_prerequisites()
        if not ok_prod:
            raise DatabaseConfigurationError("Production startup check failed:\n- " + "\n- ".join(prod_errors))
        prod_db = create_production_db(cfg)
    else:
        prod_warnings = []
        prod_db = prod_db_override

    demo_db = DatabaseManager(cfg.demo_sqlite_path, is_demo=True)
    prod_storage = create_storage_backend(cfg, is_demo=False, db=prod_db)
    demo_storage = create_storage_backend(cfg, is_demo=True)

    initialize_database(prod_db, cfg)

    # Pre-provision Technical Administrator from environment variables when 0 users exist
    env_email = os.getenv("SABEI_ADMIN_EMAIL", "").strip().lower()
    env_pass = os.getenv("SABEI_ADMIN_PASSWORD", "").strip()
    env_name = os.getenv("SABEI_ADMIN_NAME", "Thet").strip() or "Thet"
    if env_email and len(env_pass) >= 10:
        with prod_db.transaction(exclusive=True, lock_key="auth:bootstrap_admin") as tx:
            existing_cnt = (tx.fetch_one("SELECT COUNT(*) AS c FROM users") or {}).get("c", 0)
            if existing_cnt == 0:
                now = utc_now_iso()
                tx.execute(
                    """
                    INSERT INTO users (id, email, password_hash, display_name, preferred_address, role_key, language, theme, numeral_style, is_active, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, 'en', 'light', 'arabic', 1, ?, ?)
                    """,
                    (new_id("usr"), env_email, hash_password(env_pass), env_name, env_name, ROLE_TECHNICAL_ADMIN, now, now),
                )

    app = FastAPI(
        title=f"{APP_NAME_EN} ({PRODUCT_CODE})",
        version=__version__,
        docs_url="/api/docs" if not cfg.is_production else None,
        redoc_url=None,
    )
    app.state.config = cfg
    app.state.prod_db = prod_db
    app.state.demo_db = demo_db
    app.state.prod_storage = prod_storage
    app.state.demo_storage = demo_storage
    app.state.storage = prod_storage  # Backwards-compatible alias for production storage
    app.state.production_warnings = prod_warnings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Sabei-Demo", "X-CSRF-Token"],
    )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if cfg.is_production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    app.include_router(auth_router.router)
    app.include_router(dashboard_router.router)
    app.include_router(content_router.router)
    app.include_router(social_analytics_router.router)
    app.include_router(ai_knowledge_media_router.router)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        """Minimal privacy-safe public liveness check (Section 19: zero internal DB/storage/business details)."""
        return {
            "status": "ok",
            "app": APP_NAME_EN,
            "version": __version__,
        }

    static_dir = PROJECT_ROOT / "static"
    if static_dir.exists():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

        @app.get("/")
        def serve_index() -> FileResponse:
            return FileResponse(static_dir / "index.html")

    return app
