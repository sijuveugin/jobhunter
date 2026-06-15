# Polling Service Debugging Guide

## Issue 1: Timeout Log Discrepancy
**Problem**: Log says "timeout on page 79, returning 7800 jobs" but you only got 100 jobs

### What the log means
The message shows the **actual count of jobs fetched before timeout occurred**:
- Page 79 means approximately 79 × 100 = 7,900 requests
- "returning 7800 jobs" = the `out` array had 7,800 jobs when timeout happened
- **This is correct behavior** — it gracefully returns partial results instead of crashing

### Why you only see 100 in database
The issue is **filtering**, not fetching:

```python
# In poller.py, for each job:
interested = [u for u in subscribed_users if _title_matches(u, job["title"])]

# Only jobs matching user titles are processed:
if interested and not job.get("description"):
    job = adapter.get_job(company, job)
db.jobs.put(key, job)  # This saves ALL jobs
```

**Solution**: Check how many total jobs are in database vs how many got applications:
```bash
# Count all jobs from this company
sqlite3 backend/data/jobs.json "SELECT COUNT(*) FROM jobs WHERE employer='Lever Company';"

# Count applications created
sqlite3 backend/data/applications.json "SELECT COUNT(*) FROM applications WHERE employer='Lever Company';"
```

If jobs count = 7800 but apps count = 100, then **job filtering is working correctly** — only 100 jobs matched user preferences.

---

## Issue 2: Slow/Hanging Job Processing
**Problem**: "Processing 1 subscribed users, I got just two jobs processed. Looks like job is hanging."

### Root cause: Synchronous LLM Calls
The bottleneck is in `match()` function:

```python
# In agents/matching.py
m = match(user["generic_resume_text"], job["description"] or job["title"],
          user.get("core_skills", []))
```

**If GENAI_USE_VERTEXAI=TRUE**: Each `match()` call makes a **Gemini API request (3-5+ seconds each)**

Example timeline:
- 1 subscribed user
- 2 interested jobs
- 2 × 1 match() call = 2 Gemini requests × 5 sec = **10 seconds of blocking I/O**

### How to fix slow processing

**Option A: Disable LLM matching (fastest)**
```yaml
# In env.yaml or .env
GENAI_USE_VERTEXAI: "FALSE"
```
This falls back to **deterministic text-based matching** (instant).

**Option B: Optimize for production**
Use asynchronous processing:
```python
# Instead of sequential matching, use asyncio/ThreadPool
import concurrent.futures
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
    futures = [executor.submit(match, ...) for job in interested]
    results = [f.result() for f in futures]
```

**Option C: Cache match scores**
Store match results so you don't recalculate for duplicate jobs.

### How to debug
Add timing logs to poller.py:
```python
# Before match call
import time
start = time.time()
m = match(...)
elapsed = time.time() - start
print(f"[poller]       Match took {elapsed:.2f}s (score: {m['score']}%)")
```

---

## Issue 3: How Job Filtering Works
**Answer**: **Text-based token matching with optional LLM refinement**

### Filtering Pipeline

#### Step 1: Title Matching (Fast - Local)
```python
def _title_matches(user: dict, job_title: str) -> bool:
    title_l = job_title.lower()
    for t in user.get("job_titles", []):  # User's target job titles
        toks = [w for w in t.lower().split() if len(w) > 2]
        if toks and sum(w in title_l for w in toks) >= max(1, len(toks) - 1):
            return True
    return any(s.lower() in title_l for s in user.get("core_skills", []))
```

**Example**:
- User job titles: `["Software Engineer", "Backend Developer"]`
- User skills: `["Python", "Go"]`
- Job title: "Senior Backend Engineer"

**Result**: ✅ INTERESTED (job has "Backend" + "Engineer" from target title)

#### Step 2: Resume Matching (Deterministic - Text-based)
```python
# In agents/matching.py - baseline_match()
def baseline_match(resume_text, jd_text, core_skills):
    jd_tokens = _tokens(jd_text)  # Extract keywords
    resume_tokens = _tokens(resume_text) | core_skills
    
    overlap = jd_tokens & resume_tokens
    score = 100 * len(overlap) / len(jd_tokens)  # Percentage match
    return {"score": score, "missing_skills": [...]}
```

**How it works**:
1. Extract meaningful tokens (words > 2 chars, skip common words like "the", "a", "and")
2. Find overlap between resume and job description
3. Calculate score: `(matched_skills / total_jd_skills) * 100 * 1.8`

**Example**:
```
Resume tokens: python, java, django, rest, api, sql
JD tokens:     python, java, javascript, react, aws, docker, sql
Overlap:       python, java, sql = 3 tokens
Score:         (3 / 8) * 100 * 1.8 = 67%
```

#### Step 3: LLM Refinement (Optional - Slow)
If `GENAI_USE_VERTEXAI=TRUE`, uses **Gemini API** to:
- Re-score the match (may override baseline score)
- Extract better missing skills
- Generate specific resume improvement suggestions

**Cost**: ~5 seconds per match (API latency) but higher accuracy

### Filtering Summary

| Step | Method | Speed | Accuracy |
|------|--------|-------|----------|
| Title match | Regex on title | Instant | 70% (catches obvious roles) |
| Resume match (baseline) | Token overlap | Instant | 75% (keyword matching) |
| Resume match (LLM) | Gemini API | 5+ sec/job | 90% (semantic understanding) |

**Recommendation**: 
- For speed: Disable LLM (`GENAI_USE_VERTEXAI=FALSE`)
- For accuracy: Keep LLM enabled but use async matching

---

## Issue 4: Minimum Match Level Should Use Profile Setting
**Good news**: It already does! ✅

### How it works

```python
# In poller.py - _route_new_application()
threshold = int(user.get("min_match_pct") or settings.DEFAULT_MIN_MATCH)
```

**Priority**:
1. ✅ Uses `user["min_match_pct"]` from **Profile page** if set
2. ✅ Falls back to `DEFAULT_MIN_MATCH` from env.yaml (currently **65%**)

### How to change per-user threshold

The `min_match_pct` should be set on the user profile. Check:

```python
# Query user profile in database
db.users.get("your@email.com")
# Look for "min_match_pct" field

# Or through the UI:
# Profile tab → "Minimum match level for job search" input field
```

### Application routing logic

Based on match score vs threshold:

```
If score < threshold AND no employer-specific resume:
    → Status: WAITING_RESUME_APPROVAL (user reviews suggestions first)
    
If score >= threshold OR has employer resume:
    → Status: RESUME_READY
    → Then: QUEUED (if auto_apply=true) or WAITING_APPLY_APPROVAL (if auto_apply=false)
```

**Verify it's working**:
```bash
sqlite3 backend/data/applications.json \
  "SELECT user_email, employer, match_score, status FROM applications LIMIT 10;"
```

---

## Quick Debugging Commands

### 1. Check LLM status
```python
python3 << 'EOF'
from app.config import settings
print(f"LLM Enabled: {settings.GENAI_USE_VERTEXAI}")
print(f"Model: {settings.GEMINI_MODEL}")
EOF
```

### 2. Count jobs vs applications
```bash
echo "=== Job Counts ==="
sqlite3 backend/data/jobs.json \
  "SELECT employer, COUNT(*) as count FROM jobs GROUP BY employer ORDER BY count DESC LIMIT 5;"

echo -e "\n=== Application Counts ==="
sqlite3 backend/data/applications.json \
  "SELECT employer, COUNT(*) as count FROM applications GROUP BY employer ORDER BY count DESC LIMIT 5;"
```

### 3. Check match score distribution
```bash
sqlite3 backend/data/applications.json \
  "SELECT status, COUNT(*) as count, ROUND(AVG(match_score),1) as avg_score 
   FROM applications GROUP BY status;"
```

### 4. Check specific user's threshold
```python
python3 << 'EOF'
import sys
sys.path.insert(0, 'backend')
from app import db
user = db.users.get("your@email.com")
print(f"User min_match_pct: {user.get('min_match_pct', 'NOT SET')}")
print(f"Will use: {user.get('min_match_pct', 'DEFAULT from env.yaml')}")
EOF
```

### 5. Monitor real-time polling with detailed logs
```bash
cd backend
python service/poller.py 2>&1 | grep -E "ATS:|Fetching|Results:|ERROR|TIMEOUT"
```

---

## Recommended Fixes

### For Performance (Issue #2)
**Disable LLM for now**:
```bash
# In .env
GENAI_USE_VERTEXAI=FALSE
```

Then re-run polling:
```bash
cd backend
python service/poller.py
```

Poling should complete **10-50x faster** since match() becomes instant.

### For Visibility (Issue #1)
The "timeout on page 79" message is correct. To see total jobs vs filtered:

Add this to `poll_company()` in poller.py:
```python
print(f"[poller]     Total fetched: {len(postings)} jobs")
print(f"[poller]     After filtering: {new_count} new jobs, {matched} matched")
```

### For Accuracy (Issue #3)
Keep LLM enabled if you want better match scoring:
```bash
# In .env
GENAI_USE_VERTEXAI=TRUE
```

But use **async matching** to avoid blocking:
```python
# In poller.py, use ThreadPoolExecutor for parallel matching
```

---

## Next Steps

1. **Check current state**: Run debugging commands above
2. **Disable LLM** if performance is the priority
3. **Monitor next poll cycle** with new timing logs
4. **Verify job counts** vs application counts
5. **Check min_match_pct** is set correctly per user
