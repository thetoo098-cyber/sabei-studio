-- SABEI STUDIO v1.1 — Permanent Zero-Spending Policy, Blocked Financial Operations Log,
-- Ephemeral Media TTL Metadata, Google OAuth Binding & Optional Google Drive Archive Index

-- Financial protection audit log of every blocked operation (Section 4 & 23)
CREATE TABLE IF NOT EXISTS financial_blocked_operations (
    id TEXT PRIMARY KEY,
    provider_key TEXT NOT NULL,
    operation TEXT NOT NULL,
    reason_code TEXT NOT NULL,
    reason_my TEXT NOT NULL,
    reason_en TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    user_id TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_fin_blocked_created ON financial_blocked_operations(created_at DESC);

-- Optional Google Drive permanent archive registry (disabled by default; Section 13 & 14)
CREATE TABLE IF NOT EXISTS google_drive_files (
    id TEXT PRIMARY KEY,
    media_asset_id TEXT REFERENCES media_assets(id) ON DELETE SET NULL,
    category_folder TEXT NOT NULL,
    drive_file_id TEXT NOT NULL UNIQUE,
    drive_folder_id TEXT NOT NULL,
    file_name TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL DEFAULT 0,
    sha256 TEXT NOT NULL,
    archived_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_gdrive_sha256 ON google_drive_files(sha256);

-- Ephemeral media lifecycle tracking columns (Section 12)
ALTER TABLE media_assets ADD COLUMN is_ephemeral INTEGER NOT NULL DEFAULT 1;
ALTER TABLE media_assets ADD COLUMN expires_at TEXT;
ALTER TABLE media_assets ADD COLUMN file_cleaned_at TEXT;
ALTER TABLE media_assets ADD COLUMN google_drive_file_id TEXT DEFAULT '';

-- Optional Google OAuth subject binding (Section 8)
ALTER TABLE users ADD COLUMN google_sub TEXT;
