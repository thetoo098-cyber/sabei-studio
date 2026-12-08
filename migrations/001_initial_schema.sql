-- SABEI STUDIO v1.0 (THET SUITE · PRODUCT 002)
-- Normalized Relational Schema (SQLite & PostgreSQL compatible core DDL)

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS roles (
    role_key TEXT PRIMARY KEY,
    name_my TEXT NOT NULL,
    name_en TEXT NOT NULL,
    description_my TEXT NOT NULL,
    description_en TEXT NOT NULL,
    permissions_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name TEXT NOT NULL,
    preferred_address TEXT NOT NULL DEFAULT 'မေမေ',
    role_key TEXT NOT NULL REFERENCES roles(role_key),
    staff_permissions_json TEXT DEFAULT '{}',
    language TEXT NOT NULL DEFAULT 'my',
    theme TEXT NOT NULL DEFAULT 'light',
    numeral_style TEXT NOT NULL DEFAULT 'arabic',
    notification_prefs_json TEXT NOT NULL DEFAULT '{}',
    is_active INTEGER NOT NULL DEFAULT 1,
    last_login_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invitations (
    id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    invitee_name TEXT NOT NULL,
    preferred_address TEXT NOT NULL DEFAULT 'မေမေ',
    invitee_email TEXT,
    role_key TEXT NOT NULL REFERENCES roles(role_key),
    staff_permissions_json TEXT DEFAULT '{}',
    created_by TEXT REFERENCES users(id),
    expires_at TEXT NOT NULL,
    redeemed_at TEXT,
    redeemed_by TEXT REFERENCES users(id),
    revoked_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    user_agent TEXT,
    ip_address TEXT,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS business_profiles (
    id TEXT PRIMARY KEY,
    company_name_my TEXT NOT NULL,
    company_name_en TEXT NOT NULL,
    tagline_my TEXT NOT NULL DEFAULT '',
    tagline_en TEXT NOT NULL DEFAULT '',
    history_my TEXT NOT NULL DEFAULT '',
    history_en TEXT NOT NULL DEFAULT '',
    mission_my TEXT NOT NULL DEFAULT '',
    mission_en TEXT NOT NULL DEFAULT '',
    services_json TEXT NOT NULL DEFAULT '[]',
    core_values_json TEXT NOT NULL DEFAULT '[]',
    contact_json TEXT NOT NULL DEFAULT '{}',
    office_address_my TEXT NOT NULL DEFAULT '',
    office_address_en TEXT NOT NULL DEFAULT '',
    facebook_url TEXT NOT NULL DEFAULT '',
    tiktok_url TEXT NOT NULL DEFAULT '',
    website_url TEXT NOT NULL DEFAULT '',
    historical_follower_note TEXT NOT NULL DEFAULT '',
    strategy_priorities_json TEXT NOT NULL DEFAULT '[]',
    allow_property_listings INTEGER NOT NULL DEFAULT 0,
    weekly_post_target INTEGER NOT NULL DEFAULT 4,
    timezone TEXT NOT NULL DEFAULT 'Asia/Yangon',
    source_url TEXT DEFAULT '',
    last_verified_at TEXT,
    updated_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS brand_assets (
    id TEXT PRIMARY KEY,
    asset_type TEXT NOT NULL,
    name_my TEXT NOT NULL,
    name_en TEXT NOT NULL,
    file_path TEXT,
    mime_type TEXT,
    width INTEGER,
    height INTEGER,
    sha256 TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    version INTEGER NOT NULL DEFAULT 1,
    is_official_default INTEGER NOT NULL DEFAULT 0,
    is_archived INTEGER NOT NULL DEFAULT 0,
    source_url TEXT DEFAULT '',
    provenance_note TEXT DEFAULT '',
    uploaded_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS social_accounts (
    id TEXT PRIMARY KEY,
    platform TEXT NOT NULL,
    account_name TEXT NOT NULL,
    handle TEXT NOT NULL,
    profile_url TEXT NOT NULL,
    external_account_id TEXT,
    connection_status TEXT NOT NULL DEFAULT 'not_configured',
    granted_scopes_json TEXT NOT NULL DEFAULT '[]',
    token_expires_at TEXT,
    last_synced_at TEXT,
    last_error_message TEXT DEFAULT '',
    follower_count INTEGER,
    follower_count_source TEXT DEFAULT 'unverified_historical',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS content_campaigns (
    id TEXT PRIMARY KEY,
    title_my TEXT NOT NULL,
    title_en TEXT DEFAULT '',
    goal_my TEXT DEFAULT '',
    start_date TEXT,
    end_date TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    created_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS media_assets (
    id TEXT PRIMARY KEY,
    media_type TEXT NOT NULL,
    original_filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    thumbnail_path TEXT,
    processed_path TEXT,
    mime_type TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    width INTEGER,
    height INTEGER,
    duration_seconds REAL,
    sha256 TEXT NOT NULL,
    perceptual_hash TEXT,
    has_official_logo INTEGER NOT NULL DEFAULT 0,
    logo_override_reason TEXT DEFAULT '',
    is_property_photo INTEGER NOT NULL DEFAULT 0,
    integrity_verified INTEGER NOT NULL DEFAULT 1,
    alt_text_my TEXT DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    is_archived INTEGER NOT NULL DEFAULT 0,
    uploaded_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS media_revisions (
    id TEXT PRIMARY KEY,
    media_asset_id TEXT NOT NULL REFERENCES media_assets(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    operation_type TEXT NOT NULL,
    parameters_json TEXT NOT NULL DEFAULT '{}',
    output_path TEXT NOT NULL,
    integrity_note TEXT DEFAULT '',
    created_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS published_posts (
    id TEXT PRIMARY KEY,
    social_account_id TEXT REFERENCES social_accounts(id),
    platform TEXT NOT NULL,
    external_post_id TEXT,
    title TEXT DEFAULT '',
    caption TEXT NOT NULL DEFAULT '',
    normalized_caption TEXT NOT NULL DEFAULT '',
    caption_hash TEXT NOT NULL DEFAULT '',
    published_at TEXT NOT NULL,
    permalink TEXT DEFAULT '',
    content_format TEXT DEFAULT 'post',
    topic TEXT DEFAULT '',
    category TEXT DEFAULT 'general_education',
    hashtags_json TEXT NOT NULL DEFAULT '[]',
    media_metadata_json TEXT NOT NULL DEFAULT '{}',
    thumbnail_url TEXT DEFAULT '',
    video_duration_seconds REAL,
    transcript_text TEXT DEFAULT '',
    ocr_text TEXT DEFAULT '',
    is_promoted INTEGER,
    data_provenance TEXT NOT NULL DEFAULT 'manual_entry',
    collected_at TEXT NOT NULL,
    raw_payload_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_published_posts_platform_ext
    ON published_posts(platform, external_post_id)
    WHERE external_post_id IS NOT NULL AND external_post_id != '';
CREATE INDEX IF NOT EXISTS idx_published_posts_published_at ON published_posts(published_at);
CREATE INDEX IF NOT EXISTS idx_published_posts_caption_hash ON published_posts(caption_hash);

CREATE TABLE IF NOT EXISTS performance_observations (
    id TEXT PRIMARY KEY,
    published_post_id TEXT NOT NULL REFERENCES published_posts(id) ON DELETE CASCADE,
    observation_window TEXT NOT NULL DEFAULT 'lifetime',
    observed_at TEXT NOT NULL,
    views INTEGER,
    reach INTEGER,
    reactions_likes INTEGER,
    comments INTEGER,
    shares INTEGER,
    saves INTEGER,
    profile_visits INTEGER,
    avg_watch_time_seconds REAL,
    retention_pct REAL,
    production_minutes INTEGER,
    production_cost_mmk REAL,
    promo_spend_mmk REAL,
    metric_definitions_json TEXT NOT NULL DEFAULT '{}',
    data_provenance TEXT NOT NULL DEFAULT 'manual_entry',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_perf_obs_post ON performance_observations(published_post_id);

CREATE TABLE IF NOT EXISTS analytics_snapshots (
    id TEXT PRIMARY KEY,
    social_account_id TEXT REFERENCES social_accounts(id),
    platform TEXT NOT NULL,
    snapshot_date TEXT NOT NULL,
    followers INTEGER,
    page_views INTEGER,
    profile_visits INTEGER,
    data_provenance TEXT NOT NULL DEFAULT 'manual_entry',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS content_drafts (
    id TEXT PRIMARY KEY,
    campaign_id TEXT REFERENCES content_campaigns(id),
    title TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT 'facebook',
    content_format TEXT NOT NULL DEFAULT 'educational_article',
    category TEXT NOT NULL DEFAULT 'real_estate_legal_education',
    caption_my TEXT NOT NULL DEFAULT '',
    alt_platform_caption_my TEXT DEFAULT '',
    video_script_my TEXT DEFAULT '',
    hashtags_json TEXT NOT NULL DEFAULT '[]',
    cta_my TEXT DEFAULT '',
    tone TEXT NOT NULL DEFAULT 'educational',
    media_ids_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'draft',
    planned_date TEXT,
    planned_time TEXT DEFAULT '19:00',
    timezone TEXT NOT NULL DEFAULT 'Asia/Yangon',
    estimated_effort_minutes INTEGER DEFAULT 35,
    ai_original_output TEXT DEFAULT '',
    ai_provider_used TEXT DEFAULT 'local_functional',
    requires_legal_review INTEGER NOT NULL DEFAULT 0,
    legal_flags_json TEXT NOT NULL DEFAULT '[]',
    legal_sources_json TEXT NOT NULL DEFAULT '[]',
    legal_verified_by TEXT REFERENCES users(id),
    legal_verified_at TEXT,
    approved_by TEXT REFERENCES users(id),
    approved_at TEXT,
    rejected_reason TEXT DEFAULT '',
    published_post_id TEXT REFERENCES published_posts(id),
    manual_published_url TEXT DEFAULT '',
    manual_published_at TEXT,
    recommendation_id TEXT,
    created_by TEXT REFERENCES users(id),
    updated_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_content_drafts_status ON content_drafts(status);
CREATE INDEX IF NOT EXISTS idx_content_drafts_planned_date ON content_drafts(planned_date);

CREATE TABLE IF NOT EXISTS content_revisions (
    id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL REFERENCES content_drafts(id) ON DELETE CASCADE,
    revision_number INTEGER NOT NULL,
    title TEXT NOT NULL,
    caption_my TEXT NOT NULL,
    hashtags_json TEXT NOT NULL DEFAULT '[]',
    cta_my TEXT DEFAULT '',
    change_source TEXT NOT NULL DEFAULT 'user_edit',
    created_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_content_revisions_draft ON content_revisions(draft_id);

CREATE TABLE IF NOT EXISTS calendar_entries (
    id TEXT PRIMARY KEY,
    draft_id TEXT REFERENCES content_drafts(id) ON DELETE CASCADE,
    campaign_id TEXT REFERENCES content_campaigns(id),
    entry_date TEXT NOT NULL,
    entry_time TEXT NOT NULL DEFAULT '19:00',
    timezone TEXT NOT NULL DEFAULT 'Asia/Yangon',
    platform TEXT NOT NULL DEFAULT 'facebook',
    status TEXT NOT NULL DEFAULT 'draft',
    notes_my TEXT DEFAULT '',
    is_rest_day INTEGER NOT NULL DEFAULT 0,
    created_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_calendar_entries_date ON calendar_entries(entry_date);

CREATE TABLE IF NOT EXISTS recommendations (
    id TEXT PRIMARY KEY,
    target_date TEXT NOT NULL,
    rank_position INTEGER NOT NULL DEFAULT 1,
    is_primary INTEGER NOT NULL DEFAULT 0,
    title_my TEXT NOT NULL,
    platform TEXT NOT NULL DEFAULT 'facebook',
    content_format TEXT NOT NULL DEFAULT 'educational_article',
    category TEXT NOT NULL,
    suggested_time_window TEXT NOT NULL DEFAULT '18:00 - 20:00 (MMT)',
    reason_my TEXT NOT NULL,
    production_requirements_my TEXT NOT NULL DEFAULT '',
    confidence_level TEXT NOT NULL DEFAULT 'moderate',
    requires_legal_review INTEGER NOT NULL DEFAULT 0,
    mcda_score REAL,
    topsis_score REAL,
    is_pareto_optimal INTEGER NOT NULL DEFAULT 0,
    criteria_breakdown_json TEXT NOT NULL DEFAULT '{}',
    evidence_coverage_pct REAL DEFAULT 0.0,
    source_refs_json TEXT NOT NULL DEFAULT '[]',
    related_post_ids_json TEXT NOT NULL DEFAULT '[]',
    draft_id TEXT REFERENCES content_drafts(id),
    status TEXT NOT NULL DEFAULT 'proposed',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_recommendations_date ON recommendations(target_date);

CREATE TABLE IF NOT EXISTS recommendation_feedback (
    id TEXT PRIMARY KEY,
    recommendation_id TEXT REFERENCES recommendations(id) ON DELETE SET NULL,
    suggestion_key TEXT DEFAULT '',
    category TEXT DEFAULT '',
    action TEXT NOT NULL,
    reason_my TEXT DEFAULT '',
    user_id TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS similarity_matches (
    id TEXT PRIMARY KEY,
    draft_id TEXT REFERENCES content_drafts(id) ON DELETE CASCADE,
    published_post_id TEXT NOT NULL REFERENCES published_posts(id) ON DELETE CASCADE,
    overall_score REAL NOT NULL,
    exact_match INTEGER NOT NULL DEFAULT 0,
    ngram_cosine REAL NOT NULL DEFAULT 0.0,
    fuzzy_ratio REAL NOT NULL DEFAULT 0.0,
    image_similarity REAL,
    time_decay_factor REAL NOT NULL DEFAULT 1.0,
    matched_phrases_json TEXT NOT NULL DEFAULT '[]',
    explanation_my TEXT NOT NULL DEFAULT '',
    differences_my TEXT NOT NULL DEFAULT '',
    user_decision TEXT DEFAULT '',
    computed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_entries (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    title_my TEXT NOT NULL,
    title_en TEXT DEFAULT '',
    content_my TEXT NOT NULL,
    content_en TEXT DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    source_name TEXT DEFAULT '',
    source_url TEXT DEFAULT '',
    verification_status TEXT NOT NULL DEFAULT 'verified',
    verified_at TEXT,
    is_confidential INTEGER NOT NULL DEFAULT 0,
    allow_external_ai INTEGER NOT NULL DEFAULT 0,
    version INTEGER NOT NULL DEFAULT 1,
    updated_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_revisions (
    id TEXT PRIMARY KEY,
    knowledge_entry_id TEXT NOT NULL REFERENCES knowledge_entries(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    title_my TEXT NOT NULL,
    content_my TEXT NOT NULL,
    updated_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS research_sources (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    publisher TEXT NOT NULL,
    base_url TEXT NOT NULL,
    source_type TEXT NOT NULL DEFAULT 'reputable_news',
    jurisdiction TEXT NOT NULL DEFAULT 'Myanmar',
    is_enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS research_articles (
    id TEXT PRIMARY KEY,
    source_id TEXT REFERENCES research_sources(id),
    source_title TEXT NOT NULL,
    publisher TEXT NOT NULL,
    source_url TEXT NOT NULL,
    publication_date TEXT,
    retrieved_at TEXT NOT NULL,
    jurisdiction TEXT NOT NULL DEFAULT 'Yangon Region',
    classification TEXT NOT NULL DEFAULT 'reported_information',
    verification_status TEXT NOT NULL DEFAULT 'unverified',
    summary_my TEXT NOT NULL,
    applicability_notes_my TEXT DEFAULT '',
    related_topics_json TEXT NOT NULL DEFAULT '[]',
    reviewed_by TEXT REFERENCES users(id),
    reviewed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tutorials (
    id TEXT PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,
    tool_name TEXT NOT NULL,
    title_my TEXT NOT NULL,
    intro_my TEXT NOT NULL,
    use_cases_my TEXT NOT NULL,
    limitations_my TEXT DEFAULT '',
    common_errors_my TEXT DEFAULT '',
    troubleshooting_my TEXT DEFAULT '',
    expected_result_my TEXT DEFAULT '',
    copyable_prompts_json TEXT NOT NULL DEFAULT '[]',
    official_url TEXT NOT NULL,
    last_verified_date TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_published INTEGER NOT NULL DEFAULT 1,
    updated_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tutorial_steps (
    id TEXT PRIMARY KEY,
    tutorial_id TEXT NOT NULL REFERENCES tutorials(id) ON DELETE CASCADE,
    step_number INTEGER NOT NULL,
    title_my TEXT NOT NULL,
    instruction_my TEXT NOT NULL,
    example_my TEXT DEFAULT '',
    illustration_note_my TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS experiments (
    id TEXT PRIMARY KEY,
    title_my TEXT NOT NULL,
    research_question_my TEXT NOT NULL,
    experiment_type TEXT NOT NULL DEFAULT 'observational',
    comparison_dimension TEXT NOT NULL,
    variant_a_label TEXT NOT NULL,
    variant_b_label TEXT NOT NULL,
    target_metric TEXT NOT NULL DEFAULT 'engagement_by_views',
    observation_window TEXT NOT NULL DEFAULT 'first_7d',
    planned_sample_size INTEGER NOT NULL DEFAULT 10,
    confounding_factors_my TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS experiment_observations (
    id TEXT PRIMARY KEY,
    experiment_id TEXT NOT NULL REFERENCES experiments(id) ON DELETE CASCADE,
    published_post_id TEXT REFERENCES published_posts(id),
    variant TEXT NOT NULL,
    metric_value REAL NOT NULL,
    notes_my TEXT DEFAULT '',
    observed_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_inquiry_summaries (
    id TEXT PRIMARY KEY,
    inquiry_date TEXT NOT NULL,
    inquiry_type TEXT NOT NULL,
    source_platform TEXT NOT NULL,
    related_post_id TEXT REFERENCES published_posts(id),
    related_draft_id TEXT REFERENCES content_drafts(id),
    attribution_method TEXT NOT NULL DEFAULT 'manual_customer_stated',
    inquiry_count INTEGER NOT NULL DEFAULT 1,
    notes_my TEXT DEFAULT '',
    recorded_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS consultation_outcomes (
    id TEXT PRIMARY KEY,
    outcome_date TEXT NOT NULL,
    consultation_type TEXT NOT NULL,
    source_platform TEXT NOT NULL,
    related_post_id TEXT REFERENCES published_posts(id),
    appointments_booked INTEGER NOT NULL DEFAULT 0,
    consultations_completed INTEGER NOT NULL DEFAULT 0,
    recorded_revenue_mmk REAL,
    production_cost_mmk REAL,
    notes_my TEXT DEFAULT '',
    recorded_by TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notifications (
    id TEXT PRIMARY KEY,
    user_id TEXT REFERENCES users(id),
    audience_role TEXT NOT NULL DEFAULT 'all',
    category TEXT NOT NULL,
    severity TEXT NOT NULL DEFAULT 'info',
    title_my TEXT NOT NULL,
    message_my TEXT NOT NULL,
    action_route TEXT DEFAULT '',
    dedupe_key TEXT DEFAULT '',
    is_read INTEGER NOT NULL DEFAULT 0,
    is_dismissed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS integration_configurations (
    provider_key TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'not_configured',
    config_json TEXT NOT NULL DEFAULT '{}',
    permissions_json TEXT NOT NULL DEFAULT '[]',
    last_checked_at TEXT,
    last_error TEXT DEFAULT '',
    updated_by TEXT REFERENCES users(id),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS synchronization_runs (
    id TEXT PRIMARY KEY,
    provider_key TEXT NOT NULL,
    run_type TEXT NOT NULL DEFAULT 'incremental',
    status TEXT NOT NULL,
    records_fetched INTEGER NOT NULL DEFAULT 0,
    records_inserted INTEGER NOT NULL DEFAULT 0,
    records_updated INTEGER NOT NULL DEFAULT 0,
    records_skipped INTEGER NOT NULL DEFAULT 0,
    error_message TEXT DEFAULT '',
    started_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY,
    user_id TEXT REFERENCES users(id),
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}',
    ip_address TEXT DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_events_created ON audit_events(created_at);

CREATE TABLE IF NOT EXISTS application_settings (
    setting_key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_by TEXT REFERENCES users(id),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS ai_usage_logs (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    model_name TEXT DEFAULT '',
    operation TEXT NOT NULL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    estimated_cost_usd REAL NOT NULL DEFAULT 0.0,
    is_verified_charge INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ok',
    user_id TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS website_sync_reviews (
    id TEXT PRIMARY KEY,
    source_url TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    diff_summary_json TEXT NOT NULL DEFAULT '{}',
    proposed_payload_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending_review',
    reviewed_by TEXT REFERENCES users(id),
    reviewed_at TEXT
);
