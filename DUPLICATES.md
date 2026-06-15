# Duplicate Handling Guide

## Overview

The jobs and applications tables now have **database-level unique constraints** to prevent duplicates and ensure data integrity. The application layer also gracefully handles and logs duplicate attempts.

## What's Protected

### Jobs Table
**Unique Constraint:** `UNIQUE (employer, url)`

Prevents duplicate job records when:
- The same job is fetched across multiple poll cycles
- The ATS returns the same job with slight variations
- A job posting remains active across multiple days

### Applications Table  
**Unique Constraint:** `UNIQUE (user_email, employer, job_id)`

Prevents duplicate application records when:
- A user profile matches the same job multiple times
- Multiple polls match the same job to the same user
- A job is repolled while the user-job pair still exists

## Database Setup

### Step 1: Add Unique Constraints

Run the migration script to add database-level constraints:

```bash
# Local dev (via Cloud SQL Auth Proxy on TCP)
psql "host=127.0.0.1 port=5432 dbname=jobhunterdb user=postgres" -f deploy/add_unique_constraints.sql

# Cloud SQL via gcloud
gcloud sql connect agentme-sql --user=postgres --database=jobhunterdb < deploy/add_unique_constraints.sql
```

### Step 2: Verify Constraints

```sql
-- Check that constraints exist
SELECT constraint_name, table_name
FROM information_schema.table_constraints
WHERE table_name IN ('jobs', 'applications')
  AND constraint_type = 'UNIQUE'
ORDER BY table_name, constraint_name;
```

Expected output:
```
      constraint_name       |   table_name
---------------------------+-----------------
 unique_applications_user_job | applications
 unique_jobs_employer_url     | jobs
(2 rows)
```

## How Duplicates Are Handled

### Poller Behavior

When `python3 service/poller.py` runs:

1. **Fetches jobs** from each ATS endpoint
2. **For each job:**
   - Attempts to store it via `db.jobs.put()`
   - If `UNIQUE (employer, url)` constraint is violated:
     - Database raises a `UniqueViolation` exception
     - Poller catches it and logs: `ℹ️  Job already exists (duplicate), skipping`
     - Counter `skipped_dupe_jobs` increments
     - Process continues with next job

3. **For matching users:**
   - Attempts to create application via `_route_new_application()`
   - If `UNIQUE (user_email, employer, job_id)` constraint is violated:
     - Database raises a `UniqueViolation` exception
     - Poller catches it and logs: `ℹ️  Application already exists (duplicate), skipping`
     - Counter `skipped_dupe_apps` increments
     - Process continues with next user

4. **Summary includes:** `Results: N new jobs, M applications created (skipped X dupe jobs, Y dupe apps)`

### Example Output

```
[poller]     Fetching job listings...
[poller]     ✓ Received 150 total job postings
[poller]     Processing 2 subscribed users
[poller]       ℹ️  Job already exists (duplicate), skipping: Senior Software Engineer at...
[poller]       ℹ️  Job already exists (duplicate), skipping: Principal Architect at...
[poller]         Match score: 87% | Suggestions: 2 | Missing skills: 1
[poller]         ℹ️  Application already exists (duplicate), skipping
[poller]     📊 Results: 23 new jobs, 5 applications created (skipped 127 dupe jobs, 2 dupe apps)
```

## Code Changes

### backend/service/poller.py
- Added try/except around `db.jobs.put()` to catch duplicate errors
- Added try/except around `_route_new_application()` to catch application duplicates
- Removed pre-check queries (`db.jobs.get()`, `db.applications.query()`) — now handled by database constraints
- Added counters: `skipped_dupe_jobs`, `skipped_dupe_apps`
- Enhanced result summary to show duplicate counts

### backend/app/db.py
- Modified `GenericCollection.put()` to:
  - Explicitly catch and re-raise exceptions (instead of swallowing them)
  - Rollback transaction on error
  - Added docstring explaining unique constraint behavior
  - Ensures connection is returned to pool in all cases (try/finally)

### deploy/add_unique_constraints.sql
- New migration file with SQL to create unique constraints

## Performance Benefits

1. **Faster duplicate detection:** Database constraint is faster than application-level checks
2. **Race condition prevention:** Two simultaneous poll processes can't create duplicate records
3. **Cleaner code:** No need to check-then-insert; just insert and handle the exception
4. **Automatic recovery:** Subsequent polls will gracefully skip duplicates instead of crashing

## Migration Path

### For Existing Databases

If your database already has duplicate jobs/applications:

```sql
-- See duplicates on jobs
SELECT employer, url, COUNT(*) 
FROM jobs 
WHERE url != '' 
GROUP BY employer, url 
HAVING COUNT(*) > 1;

-- Keep only the newest job per (employer, url)
WITH ranked AS (
  SELECT id, ROW_NUMBER() OVER (PARTITION BY employer, url ORDER BY posted_at DESC) as rn
  FROM jobs
)
DELETE FROM jobs 
WHERE id IN (SELECT id FROM ranked WHERE rn > 1);

-- Then apply the constraint
ALTER TABLE jobs ADD CONSTRAINT unique_jobs_employer_url UNIQUE (employer, url);
```

Similarly for applications:

```sql
-- See duplicates on applications
SELECT user_email, employer, job_id, COUNT(*) 
FROM applications 
GROUP BY user_email, employer, job_id 
HAVING COUNT(*) > 1;

-- Keep only the newest application per (user_email, employer, job_id)
WITH ranked AS (
  SELECT id, ROW_NUMBER() OVER (PARTITION BY user_email, employer, job_id ORDER BY created_at DESC) as rn
  FROM applications
)
DELETE FROM applications 
WHERE id IN (SELECT id FROM ranked WHERE rn > 1);

-- Then apply the constraint
ALTER TABLE applications ADD CONSTRAINT unique_applications_user_job UNIQUE (user_email, employer, job_id);
```

## Troubleshooting

### Error: "duplicate key value violates unique constraint"

**Cause:** Duplicate data exists before adding constraint

**Solution:** Run migration script above to remove duplicates first

### Poller shows "Unique constraint violation"

**This is normal!** It means:
- Previous poll created this job/application
- Current poll attempted to recreate it
- Database prevented the duplicate
- Process continued normally

No action needed.

### Want to see which records are duplicates?

```sql
-- Jobs that might be duplicates (same URL, different IDs)
SELECT DISTINCT employer, url, COUNT(*) as count
FROM jobs
WHERE url != ''
GROUP BY employer, url
HAVING COUNT(*) > 1
ORDER BY count DESC;

-- Applications that are near-duplicates
SELECT user_email, employer, job_id, COUNT(*) as count
FROM applications
GROUP BY user_email, employer, job_id
HAVING COUNT(*) > 1
ORDER BY count DESC;
```

## References

- **Migration File:** [deploy/add_unique_constraints.sql](deploy/add_unique_constraints.sql)
- **Poller Service:** [backend/service/poller.py](backend/service/poller.py)
- **Database Layer:** [backend/app/db.py](backend/app/db.py)
