-- ---------------------------------------------------------------------------
-- Migration: Add duplicate handling via UNIQUE constraints
-- Run once to add unique constraints to prevent duplicate jobs and applications:
--   psql "host=127.0.0.1 port=5432 dbname=jobhunterdb user=postgres" -f deploy/add_unique_constraints.sql
-- Or via gcloud:
--   gcloud sql connect agentme-sql --user=postgres --database=jobhunterdb < deploy/add_unique_constraints.sql
-- ---------------------------------------------------------------------------

-- For jobs: unique on (employer, url) since URL is canonical
-- This prevents duplicate job records when the same job is fetched across multiple polls
ALTER TABLE jobs ADD CONSTRAINT unique_jobs_employer_url UNIQUE (employer, url);

-- For applications: unique on (user_email, employer, job_id)
-- This prevents duplicate application records for the same user-job-employer combo
ALTER TABLE applications ADD CONSTRAINT unique_applications_user_job UNIQUE (user_email, employer, job_id);

-- Verify constraints were added
SELECT constraint_name, table_name
FROM information_schema.table_constraints
WHERE table_name IN ('jobs', 'applications')
  AND constraint_type = 'UNIQUE'
ORDER BY table_name, constraint_name;
