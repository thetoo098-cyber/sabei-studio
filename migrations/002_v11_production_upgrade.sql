-- SABEI STUDIO v1.1 — Production Architecture, Approval State Machine,
-- Legal Evidence, Password Resets, Cloud Storage, Video Jobs & AI Concurrency Quotas

-- Content approval state machine, optimistic concurrency & legal evidence columns
ALTER TABLE content_drafts ADD COLUMN version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE content_drafts ADD COLUMN assigned_to TEXT REFERENCES users(id);
ALTER TABLE content_drafts ADD COLUMN approved_revision_id TEXT;
ALTER TABLE content_drafts ADD COLUMN legal_verified_revision_id TEXT;
ALTER TABLE content_drafts ADD COLUMN legal_verification_notes TEXT DEFAULT '';
ALTER TABLE content_drafts ADD COLUMN legal_source_date TEXT DEFAULT '';
ALTER TABLE content_drafts ADD COLUMN legal_confirmed INTEGER NOT NULL DEFAULT 0;
ALTER TABLE content_drafts ADD COLUMN approval_invalidated_reason TEXT DEFAULT '';
ALTER TABLE content_drafts ADD COLUMN approval_invalidated_at TEXT;
ALTER TABLE content_drafts ADD COLUMN approval_invalidated_by TEXT REFERENCES users(id);

-- Permanent media storage abstraction columns
ALTER TABLE media_assets ADD COLUMN storage_backend TEXT NOT NULL DEFAULT 'local';
ALTER TABLE media_assets ADD COLUMN storage_key TEXT DEFAULT '';
ALTER TABLE media_assets ADD COLUMN processed_storage_key TEXT DEFAULT '';
ALTER TABLE media_assets ADD COLUMN thumbnail_storage_key TEXT DEFAULT '';
ALTER TABLE media_assets ADD COLUMN retention_days INTEGER DEFAULT 365;

-- Safe single-use password reset tokens (Section 7)
CREATE TABLE IF NOT EXISTS password_reset_tokens (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);

-- Bounded asynchronous FFmpeg video branding jobs (Section 16)
CREATE TABLE IF NOT EXISTS video_jobs (
    id TEXT PRIMARY KEY,
    media_asset_id TEXT NOT NULL REFERENCES media_assets(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'queued',
    progress_pct INTEGER NOT NULL DEFAULT 0,
    parameters_json TEXT NOT NULL DEFAULT '{}',
    output_path TEXT DEFAULT '',
    output_storage_key TEXT DEFAULT '',
    error_message TEXT DEFAULT '',
    created_by TEXT REFERENCES users(id),
    started_at TEXT,
    finished_at TEXT,
    created_at TEXT NOT NULL
);

-- Atomic concurrent AI quota counters & short-TTL response deduplication cache (Section 11)
CREATE TABLE IF NOT EXISTS ai_quota_counters (
    period_key TEXT NOT NULL,
    scope_key TEXT NOT NULL,
    request_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (period_key, scope_key)
);

CREATE TABLE IF NOT EXISTS ai_response_cache (
    cache_key TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    response_json TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
