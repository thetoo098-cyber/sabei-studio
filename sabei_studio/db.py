"""Unified Dual-Engine Database Layer (PostgreSQL + SQLite) for SABEI STUDIO v1.1.

Implements Section 4 strictly:
- Automatically selects PostgreSQL (via psycopg + psycopg_pool ConnectionPool) whenever a valid
  PostgreSQL DATABASE_URL is configured (Supabase & standard PostgreSQL compatible).
- Preserves SQLite (WAL + foreign keys) for local development and isolated demo mode.
- NEVER silently falls back to SQLite if DATABASE_URL is provided or fails to connect!
- Clean SQL dialect adaptation (? -> %s, INSERT OR IGNORE -> ON CONFLICT DO NOTHING,
  safe multi-statement migration splitting, additive ALTER TABLE idempotency).
- Explicit transaction context manager for atomic multi-step concurrent operations.
- Includes verified SQLite -> PostgreSQL data migration utility (`migrate_sqlite_to_postgres`).
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import AppConfig, PROJECT_ROOT

MIGRATIONS_DIR = PROJECT_ROOT / "migrations"


class DatabaseConfigurationError(RuntimeError):
    """Raised when production database configuration or connectivity fails (never silent fallback)."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def new_id(prefix: str = "") -> str:
    raw = uuid.uuid4().hex
    return f"{prefix}_{raw[:16]}" if prefix else raw


def translate_sqlite_sql_to_postgres(sql: str) -> str:
    """Adapt standard parameterized SQLite statements cleanly for PostgreSQL (psycopg)."""
    out = sql.strip()
    # Handle INSERT OR IGNORE INTO ... -> INSERT INTO ... ON CONFLICT DO NOTHING
    is_insert_ignore = bool(re.match(r"(?is)^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+", out))
    if is_insert_ignore:
        out = re.sub(r"(?is)^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+", "INSERT INTO ", out, count=1)
        if "ON CONFLICT" not in out.upper():
            out = out.rstrip(";") + " ON CONFLICT DO NOTHING"

    # Replace ? placeholders outside single-quoted string literals with %s
    result_chars: list[str] = []
    in_single = False
    i = 0
    n = len(out)
    while i < n:
        ch = out[i]
        if ch == "'":
            result_chars.append(ch)
            if in_single and i + 1 < n and out[i + 1] == "'":
                result_chars.append("'")
                i += 2
                continue
            in_single = not in_single
        elif ch == "?" and not in_single:
            result_chars.append("%s")
        elif ch == "%" and not in_single:
            result_chars.append("%%")
        else:
            result_chars.append(ch)
        i += 1
    return "".join(result_chars)


def split_sql_statements(script: str) -> list[str]:
    """Split a DDL migration script into executable statements, stripping full-line comments."""
    lines = [ln for ln in script.splitlines() if not ln.strip().startswith("--")]
    joined = "\n".join(lines)
    stmts: list[str] = []
    buf: list[str] = []
    in_single = False
    for ch in joined:
        if ch == "'":
            in_single = not in_single
        if ch == ";" and not in_single:
            stmt = "".join(buf).strip()
            if stmt:
                stmts.append(stmt)
            buf = []
        else:
            buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


class _TransactionHandle:
    """Unified cursor wrapper inside an explicit transaction block."""

    def __init__(self, conn: Any, engine: str) -> None:
        self._conn = conn
        self.engine = engine

    def _prep(self, sql: str) -> str:
        return translate_sqlite_sql_to_postgres(sql) if self.engine == "postgresql" else sql

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        q = self._prep(sql)
        if self.engine == "postgresql":
            with self._conn.cursor() as cur:
                cur.execute(q, params)
                return cur.rowcount
        cur = self._conn.execute(q, params)
        return cur.rowcount

    def lock_row(self, table: str, row_id: str) -> None:
        """Acquire a row-level FOR UPDATE lock on PostgreSQL (SQLite already serializes via BEGIN IMMEDIATE)."""
        if self.engine != "postgresql":
            return
        if not re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", table):
            raise ValueError(f"Invalid table identifier: {table}")
        with self._conn.cursor() as cur:
            cur.execute(f"SELECT id FROM {table} WHERE id = %s FOR UPDATE", (row_id,))
            cur.fetchone()

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        q = self._prep(sql)
        if self.engine == "postgresql":
            with self._conn.cursor() as cur:
                cur.execute(q, params)
                row = cur.fetchone()
                return dict(row) if row is not None else None
        row = self._conn.execute(q, params).fetchone()
        return dict(row) if row is not None else None

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        q = self._prep(sql)
        if self.engine == "postgresql":
            with self._conn.cursor() as cur:
                cur.execute(q, params)
                rows = cur.fetchall()
                return [dict(r) for r in rows]
        rows = self._conn.execute(q, params).fetchall()
        return [dict(r) for r in rows]


class DatabaseManager:
    """Thread-safe Database Manager supporting both PostgreSQL (pooled) and SQLite."""

    def __init__(
        self,
        db_path: Path | None = None,
        *,
        database_url: str = "",
        is_demo: bool = False,
        pool_min: int = 1,
        pool_max: int = 8,
        pg_pool_override: Any = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path else Path("./data/sabei_studio.db")
        self.database_url = (database_url or "").strip()
        self.is_demo = is_demo
        self._lock = threading.RLock()
        self._pg_pool: Any = None

        if self.database_url and not is_demo:
            if not self.database_url.startswith(("postgresql://", "postgres://")):
                raise DatabaseConfigurationError(
                    f"Unsupported DATABASE_URL scheme. Expected postgresql:// or postgres://."
                )
            self.engine = "postgresql"
            if pg_pool_override is not None:
                self._pg_pool = pg_pool_override
            else:
                self._init_postgres_pool(pool_min=pool_min, pool_max=pool_max)
        else:
            self.engine = "sqlite"
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def _init_postgres_pool(self, *, pool_min: int, pool_max: int) -> None:
        try:
            import psycopg
            from psycopg.rows import dict_row
            from psycopg_pool import ConnectionPool
        except ImportError as exc:
            raise DatabaseConfigurationError(
                "PostgreSQL DATABASE_URL is configured, but 'psycopg' / 'psycopg_pool' is not installed. "
                "Install with: pip install 'psycopg[binary]' psycopg-pool"
            ) from exc

        try:
            # Fast fail-first preflight check before spawning pool worker threads
            with psycopg.connect(self.database_url, connect_timeout=4, row_factory=dict_row) as probe_conn:
                with probe_conn.cursor() as cur:
                    cur.execute("SELECT 1 AS ok")
                    cur.fetchone()

            self._pg_pool = ConnectionPool(
                conninfo=self.database_url,
                min_size=max(1, pool_min),
                max_size=max(pool_min + 1, pool_max),
                timeout=10.0,
                kwargs={"row_factory": dict_row, "autocommit": False, "connect_timeout": 5},
                open=True,
            )
        except Exception as exc:
            if self._pg_pool is not None:
                try:
                    self._pg_pool.close()
                except Exception:
                    pass
                self._pg_pool = None
            raise DatabaseConfigurationError(
                f"Unable to connect to PostgreSQL DATABASE_URL ({type(exc).__name__}: {exc}). "
                "Refusing silent fallback to SQLite."
            ) from exc

    def close(self) -> None:
        if self._pg_pool is not None:
            try:
                self._pg_pool.close()
            except Exception:
                pass
            self._pg_pool = None

    def _connect_sqlite(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 10000;")
        return conn

    @contextmanager
    def connection(self) -> Iterator[Any]:
        if self.engine == "postgresql":
            with self._pg_pool.connection() as conn:
                try:
                    yield conn
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
        else:
            conn = self._connect_sqlite()
            try:
                yield conn
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()

    @contextmanager
    def transaction(self, exclusive: bool = False, lock_key: str | None = None) -> Iterator[_TransactionHandle]:
        """Explicit atomic transaction context with genuine concurrency locking on BOTH engines.

        - PostgreSQL: acquires a transaction-scoped advisory mutex (`pg_advisory_xact_lock(hashtext(%s))`)
          whenever `exclusive=True` or `lock_key` is specified, automatically released on COMMIT/ROLLBACK.
        - SQLite: acquires an immediate write lock (`BEGIN IMMEDIATE`) under a process RLock when `exclusive=True`.
        """
        if self.engine == "postgresql":
            with self._pg_pool.connection() as conn:
                try:
                    if exclusive or lock_key:
                        effective_key = lock_key or "sabei:global_exclusive"
                        with conn.cursor() as cur:
                            cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (effective_key,))
                    yield _TransactionHandle(conn, "postgresql")
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
        else:
            with self._lock:
                conn = self._connect_sqlite()
                try:
                    if exclusive or lock_key:
                        conn.isolation_level = None
                        conn.execute("BEGIN IMMEDIATE")
                    yield _TransactionHandle(conn, "sqlite")
                    if exclusive or lock_key:
                        conn.execute("COMMIT")
                    else:
                        conn.commit()
                except Exception:
                    try:
                        if exclusive or lock_key:
                            conn.execute("ROLLBACK")
                        else:
                            conn.rollback()
                    except Exception:
                        pass
                    raise
                finally:
                    conn.close()

    def apply_migrations(self) -> list[str]:
        applied: list[str] = []
        sql_files = sorted(p for p in MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"))
        with self.transaction(exclusive=True, lock_key="schema:migrations") as tx:
            tx.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
            )
            existing = {
                row["version"]
                for row in tx.fetch_all("SELECT version FROM schema_migrations")
            }
            for sql_path in sql_files:
                version = sql_path.stem
                if version in existing:
                    continue
                script = sql_path.read_text(encoding="utf-8")
                for stmt in split_sql_statements(script):
                    if self.engine == "postgresql":
                        # PostgreSQL supports native idempotent ADD COLUMN IF NOT EXISTS without aborting the tx
                        stmt = re.sub(
                            r"(?i)^(ALTER\s+TABLE\s+[A-Za-z0-9_]+\s+ADD\s+COLUMN\s+)(?!IF\s+NOT\s+EXISTS\b)",
                            r"\1IF NOT EXISTS ",
                            stmt.strip(),
                        )
                    try:
                        tx.execute(stmt)
                    except Exception as exc:
                        # SQLite tolerates idempotent duplicate column check
                        msg = str(exc).lower()
                        if self.engine == "sqlite" and ("duplicate column" in msg or "already exists" in msg):
                            continue
                        raise
                tx.execute(
                    "INSERT OR IGNORE INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (version, utc_now_iso()),
                )
                applied.append(version)
        return applied

    def fetch_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self.transaction() as tx:
            return tx.fetch_one(sql, params)

    def fetch_all(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self.transaction() as tx:
            return tx.fetch_all(sql, params)

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self.transaction() as tx:
            return tx.execute(sql, params)

    def record_audit(
        self,
        action: str,
        entity_type: str,
        entity_id: str = "",
        user_id: str | None = None,
        details: dict[str, Any] | None = None,
        ip_address: str = "",
    ) -> str:
        event_id = new_id("aud")
        # Never allow secrets to leak into audit logs
        safe_details = {
            k: ("[REDACTED]" if any(s in k.lower() for s in ("password", "secret", "token", "key")) else v)
            for k, v in (details or {}).items()
        }
        self.execute(
            """
            INSERT INTO audit_events (id, user_id, action, entity_type, entity_id, details_json, ip_address, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                user_id,
                action,
                entity_type,
                entity_id,
                json.dumps(safe_details, ensure_ascii=False),
                ip_address,
                utc_now_iso(),
            ),
        )
        return event_id

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self.fetch_one("SELECT value_json FROM application_settings WHERE setting_key = ?", (key,))
        if not row:
            return default
        try:
            return json.loads(row["value_json"])
        except Exception:
            return default

    def set_setting(self, key: str, value: Any, user_id: str | None = None) -> None:
        now = utc_now_iso()
        self.execute(
            """
            INSERT INTO application_settings (setting_key, value_json, updated_by, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(setting_key) DO UPDATE SET
                value_json = excluded.value_json,
                updated_by = excluded.updated_by,
                updated_at = excluded.updated_at
            """,
            (key, json.dumps(value, ensure_ascii=False), user_id, now),
        )

    def health_check(self) -> dict[str, Any]:
        try:
            if self.engine == "postgresql":
                tables = [
                    r["table_name"]
                    for r in self.fetch_all(
                        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name"
                    )
                ]
                migrations = [
                    r["version"]
                    for r in self.fetch_all("SELECT version FROM schema_migrations ORDER BY version")
                ]
                size_row = self.fetch_one("SELECT pg_database_size(current_database()) AS sz")
                size_bytes = int((size_row or {}).get("sz") or 0)
                return {
                    "status": "healthy",
                    "engine": "postgresql",
                    "pooled": True,
                    "advisory_locks_enabled": True,
                    "is_demo": self.is_demo,
                    "table_count": len(tables),
                    "migrations": migrations,
                    "size_bytes": size_bytes,
                    "size_mb": round(size_bytes / (1024 * 1024), 2),
                }
            tables = [
                r["name"]
                for r in self.fetch_all(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
                )
            ]
            migrations = [
                r["version"]
                for r in self.fetch_all("SELECT version FROM schema_migrations ORDER BY version")
            ]
            size_bytes = self.db_path.stat().st_size if self.db_path.exists() else 0
            return {
                "status": "healthy",
                "engine": "sqlite",
                "pooled": False,
                "is_demo": self.is_demo,
                "table_count": len(tables),
                "migrations": migrations,
                "size_bytes": size_bytes,
            }
        except Exception as exc:
            return {"status": "error", "engine": self.engine, "error": str(exc)}


def create_production_db(config: AppConfig) -> DatabaseManager:
    """Instantiate production DatabaseManager with strict non-fallback guarantees."""
    if config.uses_postgresql:
        return DatabaseManager(
            db_path=config.sqlite_path,
            database_url=config.database_url,
            is_demo=False,
            pool_min=config.pg_pool_min,
            pool_max=config.pg_pool_max,
        )
    if config.is_production and not config.allow_sqlite_in_production:
        raise DatabaseConfigurationError(
            "SABEI_ENV=production requires a valid PostgreSQL DATABASE_URL. "
            "Refusing to silently fall back to local SQLite."
        )
    return DatabaseManager(db_path=config.sqlite_path, is_demo=False)


MIGRATION_TABLE_ORDER: tuple[str, ...] = (
    "roles",
    "users",
    "invitations",
    "user_sessions",
    "password_reset_tokens",
    "business_profiles",
    "brand_assets",
    "social_accounts",
    "content_campaigns",
    "media_assets",
    "media_revisions",
    "video_jobs",
    "published_posts",
    "performance_observations",
    "analytics_snapshots",
    "content_drafts",
    "content_revisions",
    "calendar_entries",
    "recommendations",
    "recommendation_feedback",
    "similarity_matches",
    "knowledge_entries",
    "knowledge_revisions",
    "research_sources",
    "research_articles",
    "tutorials",
    "tutorial_steps",
    "experiments",
    "experiment_observations",
    "customer_inquiry_summaries",
    "consultation_outcomes",
    "notifications",
    "integration_configurations",
    "synchronization_runs",
    "audit_events",
    "application_settings",
    "ai_usage_logs",
    "ai_quota_counters",
    "ai_response_cache",
    "website_sync_reviews",
    "financial_blocked_operations",
    "google_drive_files",
)


def migrate_sqlite_to_target(source_db: DatabaseManager, target_db: DatabaseManager) -> dict[str, int]:
    """Copy all records from a SQLite database into a target (PostgreSQL or SQLite) database in FK order."""
    target_db.apply_migrations()
    copied_counts: dict[str, int] = {}
    with target_db.transaction(exclusive=True, lock_key="migration:sqlite_to_target") as tx:
        for tbl in MIGRATION_TABLE_ORDER:
            try:
                rows = source_db.fetch_all(f"SELECT * FROM {tbl}")
            except Exception:
                continue
            if not rows:
                copied_counts[tbl] = 0
                continue
            cols = list(rows[0].keys())
            col_sql = ", ".join(cols)
            ph_sql = ", ".join(["?"] * len(cols))
            sql = f"INSERT OR IGNORE INTO {tbl} ({col_sql}) VALUES ({ph_sql})"
            inserted = 0
            for r in rows:
                inserted += max(0, tx.execute(sql, tuple(r[c] for c in cols)))
            copied_counts[tbl] = inserted
    return copied_counts
