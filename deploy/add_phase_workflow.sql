-- ---------------------------------------------------------------------------
-- Migration: Add new application statuses and improve schema for 3-phase workflow
-- Run once to update existing database:
--   psql "host=127.0.0.1 port=5432 dbname=jobhunterdb user=postgres" -f deploy/add_phase_workflow.sql
-- Or via gcloud:
--   gcloud sql connect agentme-sql --user=postgres --database=jobhunterdb < deploy/add_phase_workflow.sql
-- ---------------------------------------------------------------------------

-- Drop and recreate the constraint with new simplified status values
ALTER TABLE applications DROP CONSTRAINT IF EXISTS applications_status_check;

ALTER TABLE applications 
ADD CONSTRAINT applications_status_check CHECK (status IN (
    'MATCHED', 'WAITING_RESUME_APPROVAL', 'WAITING_APPLY_APPROVAL', 'APPLIED', 'REJECTED', 'NOT_APPLYING'
));

-- Add column to track custom resume uploads (if not exists)
ALTER TABLE applications ADD COLUMN IF NOT EXISTS custom_resume_path TEXT DEFAULT '';

-- Verify changes
SELECT column_name, data_type, column_default
FROM information_schema.columns
WHERE table_name = 'applications'
ORDER BY ordinal_position;
