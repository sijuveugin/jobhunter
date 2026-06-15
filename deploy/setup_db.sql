-- ---------------------------------------------------------------------------
-- JobHunter — Cloud SQL PostgreSQL setup (RELATIONAL SCHEMA)
-- Instance : neon-glyph-444412-d5:us-central1:agentme-sql
-- Database : jobhunterdb
-- User     : postgres
--
-- Run once to initialise the schema:
--   psql "host=127.0.0.1 port=5432 dbname=jobhunterdb user=postgres" -f deploy/setup_db.sql
-- Or via gcloud:
--   gcloud sql connect agentme-sql --user=postgres --database=jobhunterdb < deploy/setup_db.sql
-- ---------------------------------------------------------------------------

-- Enable pgcrypto and uuid-ossp extensions
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ---------------------------------------------------------------------------
-- users
--   Stores user profiles with authentication credentials
--   email is the primary key (used as username for login)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    email TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    picture TEXT DEFAULT '',
    password_hash TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    -- Profile fields derived from resume
    job_titles TEXT[] DEFAULT ARRAY[]::TEXT[],
    core_skills TEXT[] DEFAULT ARRAY[]::TEXT[],
    resume_location TEXT DEFAULT '',
    -- Work preferences
    work_types TEXT[] DEFAULT ARRAY['onsite', 'hybrid', 'remote'],
    locations JSONB DEFAULT '{"onsite":[],"hybrid":[],"remote":["Anywhere"]}'::jsonb,
    eeo JSONB DEFAULT '{"gender":"Decline to self-identify","race_ethnicity":"Decline to self-identify","veteran_status":"I am not a protected veteran","disability_status":"I do not want to answer","sexual_orientation":"Decline to self-identify","needs_sponsorship":"No","authorized_to_work":"Yes","willing_to_relocate":"No"}'::jsonb,
    -- Application behavior
    min_match_pct INT DEFAULT 80,
    bypass_resume_approval BOOLEAN DEFAULT FALSE,
    auto_apply BOOLEAN DEFAULT FALSE,
    -- Resume storage
    generic_resume_path TEXT DEFAULT '',
    generic_resume_text TEXT DEFAULT ''
);

-- ---------------------------------------------------------------------------
-- watchlist
--   Application-level employers + ATS URLs (shared across all subscribers)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS watchlist (
    id TEXT PRIMARY KEY,
    employer TEXT NOT NULL,
    ats TEXT DEFAULT '',
    api_base_url TEXT DEFAULT '',
    careers_url TEXT DEFAULT '',
    config JSONB DEFAULT '{}'::jsonb,
    status VARCHAR(20) DEFAULT 'active' CHECK (status IN ('active', 'stale', 'paused', 'unresolved')),
    added_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_verified TIMESTAMP,
    last_polled TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_watchlist_employer ON watchlist (employer);
CREATE INDEX IF NOT EXISTS idx_watchlist_status ON watchlist (status);

-- ---------------------------------------------------------------------------
-- user_company
--   Per-user, per-employer state: portal credentials ref + tailored resume
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS user_company (
    id TEXT PRIMARY KEY,
    user_email TEXT NOT NULL REFERENCES users(email) ON DELETE CASCADE,
    employer TEXT NOT NULL,
    credentials_ref TEXT DEFAULT '',
    auth_verified BOOLEAN DEFAULT FALSE,
    employer_resume_path TEXT DEFAULT '',
    resume_version INT DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_user_company_user_email ON user_company (user_email);
CREATE INDEX IF NOT EXISTS idx_user_company_employer ON user_company (employer);
CREATE INDEX IF NOT EXISTS idx_user_company_user_employer ON user_company (user_email, employer);

-- ---------------------------------------------------------------------------
-- jobs
--   Pulled job postings cache from ATS integrations
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    employer TEXT NOT NULL,
    title TEXT NOT NULL,
    location TEXT DEFAULT '',
    url TEXT DEFAULT '',
    posted_at TIMESTAMP,
    description TEXT DEFAULT '',
    raw JSONB DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_jobs_employer ON jobs (employer);
CREATE INDEX IF NOT EXISTS idx_jobs_posted_at ON jobs (posted_at);

-- ---------------------------------------------------------------------------
-- applications
--   Application tracking with history and suggestions
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS applications (
    id TEXT PRIMARY KEY,
    user_email TEXT NOT NULL REFERENCES users(email) ON DELETE CASCADE,
    employer TEXT NOT NULL,
    job_id TEXT NOT NULL,
    job_title TEXT NOT NULL,
    job_url TEXT NOT NULL,
    match_score INT DEFAULT 0,
    missing_skills TEXT[] DEFAULT ARRAY[]::TEXT[],
    suggestions JSONB DEFAULT '[]'::jsonb,
    user_notes TEXT DEFAULT '',
    resume_used_path TEXT DEFAULT '',
    status VARCHAR(50) DEFAULT 'MATCHED' CHECK (status IN (
        'MATCHED', 'WAITING_RESUME_APPROVAL', 'WAITING_APPLY_APPROVAL',
        'APPLIED', 'REJECTED', 'NOT_APPLYING'
    )),
    parked_context JSONB DEFAULT '{}'::jsonb,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    history JSONB DEFAULT '[]'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_applications_user_email ON applications (user_email);
CREATE INDEX IF NOT EXISTS idx_applications_status ON applications (status);
CREATE INDEX IF NOT EXISTS idx_applications_employer ON applications (employer);
CREATE INDEX IF NOT EXISTS idx_applications_created_at ON applications (created_at);
CREATE INDEX IF NOT EXISTS idx_applications_user_employer_job ON applications (user_email, employer, job_id);

-- ---------------------------------------------------------------------------
-- Verify
-- ---------------------------------------------------------------------------
SELECT table_name, pg_size_pretty(pg_total_relation_size(quote_ident(table_name)))
FROM information_schema.tables
WHERE table_schema = 'public'
  AND table_name IN ('users','watchlist','user_company','jobs','applications')
ORDER BY table_name;
