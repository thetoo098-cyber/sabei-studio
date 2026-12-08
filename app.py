"""CLI & Uvicorn server entrypoint for SABEI STUDIO v1.1 (THET SUITE · PRODUCT 002)."""

from __future__ import annotations

import argparse
import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

import uvicorn

from sabei_studio.config import AppConfig
from sabei_studio.db import DatabaseManager, create_production_db, migrate_sqlite_to_target, new_id, utc_now_iso
from sabei_studio.security import ROLE_BUSINESS_OWNER, ROLE_DEFINITIONS, ROLE_TECHNICAL_ADMIN, hash_password, hash_token
from sabei_studio.seed_data import initialize_database, seed_isolated_demo_database
from sabei_studio.web import create_app


def cmd_serve(args: argparse.Namespace) -> None:
    cfg = AppConfig(host=args.host, port=args.port, data_dir=Path(args.data_dir).resolve())
    app = create_app(cfg)
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="info")


def cmd_bootstrap_admin(args: argparse.Namespace) -> None:
    cfg = AppConfig(data_dir=Path(args.data_dir).resolve())
    db = create_production_db(cfg)
    initialize_database(db, cfg)
    email = args.email.strip().lower()
    if db.fetch_one("SELECT id FROM users WHERE email = ?", (email,)):
        print(f"Admin user already exists: {email}")
        return
    now = utc_now_iso()
    uid = new_id("usr")
    db.execute(
        """
        INSERT INTO users (id, email, password_hash, display_name, preferred_address, role_key, language, theme, numeral_style, is_active, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, 'my', 'light', 'arabic', 1, ?, ?)
        """,
        (uid, email, hash_password(args.password), args.name, args.address or args.name, ROLE_TECHNICAL_ADMIN, now, now),
    )
    print(f"Bootstrapped Technical Administrator: {args.name} ({email}) on engine={db.engine}")


def cmd_invite(args: argparse.Namespace) -> None:
    cfg = AppConfig(data_dir=Path(args.data_dir).resolve())
    db = create_production_db(cfg)
    initialize_database(db, cfg)
    role = args.role if args.role in ROLE_DEFINITIONS else ROLE_BUSINESS_OWNER
    raw_token = secrets.token_urlsafe(28)
    exp = (datetime.now(timezone.utc) + timedelta(days=args.days)).replace(microsecond=0).isoformat()
    db.execute(
        """
        INSERT INTO invitations (id, token_hash, invitee_name, preferred_address, invitee_email, role_key, expires_at, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (new_id("inv"), hash_token(raw_token), args.name, args.address, args.email or None, role, exp, utc_now_iso()),
    )
    base = args.base_url.rstrip("/")
    print(f"Single-use invitation created for {args.name} ({role}):")
    print(f"{base}/?invite={raw_token}")


def cmd_seed_demo(args: argparse.Namespace) -> None:
    cfg = AppConfig(data_dir=Path(args.data_dir).resolve())
    demo_db = DatabaseManager(cfg.demo_sqlite_path, is_demo=True)
    seed_isolated_demo_database(demo_db, cfg)
    print(f"Isolated demo database initialized at: {cfg.demo_sqlite_path}")


def cmd_migrate_to_postgres(args: argparse.Namespace) -> None:
    src = DatabaseManager(Path(args.source_sqlite).resolve(), is_demo=False)
    dst = DatabaseManager(database_url=args.target_url, is_demo=False)
    counts = migrate_sqlite_to_target(src, dst)
    print(json.dumps({"status": "ok", "migrated_tables": counts, "total_rows": sum(counts.values())}, indent=2))
    dst.close()


def cmd_check_production(args: argparse.Namespace) -> None:
    cfg = AppConfig(data_dir=Path(args.data_dir).resolve())
    ok, errs, warns = cfg.validate_production_prerequisites(check_live_db=bool(getattr(args, "verify_live", False)))
    print(json.dumps({
        "env": cfg.env,
        "ready": ok,
        "permanent_max_additional_spend_usd": 0.0,
        "database_engine": "postgresql" if cfg.uses_postgresql else "sqlite",
        "permanent_storage_enabled": cfg.permanent_storage_enabled,
        "storage_backend": cfg.resolved_storage_backend,
        "google_drive_enabled": cfg.google_drive_enabled,
        "allow_staff_onboarding": cfg.allow_staff_onboarding,
        "errors": errs,
        "warnings": warns,
    }, indent=2))
    if not ok:
        raise SystemExit(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="SABEI STUDIO v1.1 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Run SABEI STUDIO web server")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8080)
    p_serve.add_argument("--data-dir", default="./data")
    p_serve.set_defaults(func=cmd_serve)

    p_boot = sub.add_parser("bootstrap-admin", help="Bootstrap initial Technical Administrator")
    p_boot.add_argument("--email", required=True)
    p_boot.add_argument("--password", required=True)
    p_boot.add_argument("--name", default="Thet")
    p_boot.add_argument("--address", default="Thet")
    p_boot.add_argument("--data-dir", default="./data")
    p_boot.set_defaults(func=cmd_bootstrap_admin)

    p_inv = sub.add_parser("invite", help="Create single-use invite link")
    p_inv.add_argument("--name", required=True)
    p_inv.add_argument("--address", default="မေမေ")
    p_inv.add_argument("--email", default="")
    p_inv.add_argument("--role", default=ROLE_BUSINESS_OWNER)
    p_inv.add_argument("--days", type=int, default=7)
    p_inv.add_argument("--base-url", default="http://127.0.0.1:8080")
    p_inv.add_argument("--data-dir", default="./data")
    p_inv.set_defaults(func=cmd_invite)

    p_demo = sub.add_parser("seed-demo", help="Initialize isolated demo database")
    p_demo.add_argument("--data-dir", default="./data")
    p_demo.set_defaults(func=cmd_seed_demo)

    p_mig = sub.add_parser("migrate-to-postgres", help="Migrate local SQLite database into PostgreSQL")
    p_mig.add_argument("--source-sqlite", default="./data/sabei_studio.db")
    p_mig.add_argument("--target-url", required=True)
    p_mig.set_defaults(func=cmd_migrate_to_postgres)

    p_chk = sub.add_parser("check-production", help="Verify production hosting prerequisites")
    p_chk.add_argument("--data-dir", default="./data")
    p_chk.add_argument("--verify-live", action="store_true", help="Also probe live PostgreSQL connectivity")
    p_chk.set_defaults(func=cmd_check_production)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
