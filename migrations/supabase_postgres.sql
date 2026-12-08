-- SABEI STUDIO v1.0 — Supabase / PostgreSQL Hosted Deployment Schema
-- Run in Supabase SQL Editor when pairing Render Free Web Service with Supabase Free Tier PostgreSQL.
-- Note: Replace INTEGER boolean flags with BOOLEAN if desired, or keep 0/1 INTEGER for 100% parity with SQLite queries.

-- Core tables mirror migrations/001_initial_schema.sql.
-- Apply migrations/001_initial_schema.sql first, then enable Row Level Security (RLS) on private tables:

-- Example Supabase RLS policy hardening (for PostgREST / anon key defense-in-depth):
-- Since Sabei Studio's FastAPI backend connects via the server-side DATABASE_URL (service role / postgres role),
-- enabling RLS with NO public anon policies ensures zero unauthorized public API exposure via Supabase's auto-REST layer.

DO $$
DECLARE
    tbl TEXT;
BEGIN
    FOREACH tbl IN ARRAY ARRAY[
        'users', 'roles', 'invitations', 'user_sessions', 'password_reset_tokens',
        'business_profiles', 'brand_assets', 'social_accounts', 'content_campaigns',
        'media_assets', 'media_revisions', 'video_jobs', 'published_posts',
        'performance_observations', 'analytics_snapshots', 'content_drafts',
        'content_revisions', 'calendar_entries', 'recommendations',
        'recommendation_feedback', 'similarity_matches', 'knowledge_entries',
        'knowledge_revisions', 'research_sources', 'research_articles', 'tutorials',
        'tutorial_steps', 'experiments', 'experiment_observations',
        'customer_inquiry_summaries', 'consultation_outcomes', 'notifications',
        'integration_configurations', 'synchronization_runs', 'audit_events',
        'application_settings', 'ai_usage_logs', 'ai_quota_counters',
        'ai_response_cache', 'website_sync_reviews',
        'financial_blocked_operations', 'google_drive_files'
    ]
    LOOP
        IF EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public' AND table_name = tbl) THEN
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY;', tbl);
        END IF;
    END LOOP;
END $$;
