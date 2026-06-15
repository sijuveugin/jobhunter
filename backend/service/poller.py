"""The agentic background service.
Every cycle: poll each app-level watchlist company via its cached ATS endpoint
-> detect new postings -> for every subscriber whose titles/skills match,
run the resume match -> create Application records routed by the user's
approval preferences. Self-heals stale Workday paths via the resolver."""
from __future__ import annotations
import sys, pathlib, traceback
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app import db
from app.models import Application, ResumeSuggestion, now
from app.config import settings
from ats.registry import adapter_for
from ats.base import StalePathError
from ats.resolver import resolve
from agents.matching import match
from datetime import datetime, timezone

def _normalize_posted_at(posted_at: str | None) -> str | None:
    """Normalize posted_at to ISO format or use current time as fallback.
    
    Handles:
    - Unix timestamps (milliseconds): "1778529611285" → "2026-06-14T12:00:11"
    - Human readable: "Posted Today" → Use current time
    - Empty strings: "" → Use current time
    - Valid ISO datetime: "2026-06-14T12:00:11Z" → kept as is
    """
    if not posted_at or not str(posted_at).strip():
        return now()  # Use current time as fallback
    
    posted_at = str(posted_at).strip()
    
    # Check if it's a Unix timestamp (milliseconds: 13 digits, or seconds: 10 digits)
    if posted_at.isdigit():
        try:
            ts = int(posted_at)
            # If > 10 billion, likely milliseconds; otherwise seconds
            if ts > 10_000_000_000:
                ts = ts / 1000  # Convert milliseconds to seconds
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            return dt.isoformat()
        except (ValueError, OSError):
            return now()  # Use current time as fallback
    
    # If it's a human-readable string like "Posted Today", use current time
    if any(word in posted_at.lower() for word in ["today", "yesterday", "ago", "posted", "just now"]):
        return now()
    
    # If it looks like an ISO datetime, keep it
    if "T" in posted_at or "-" in posted_at:
        return posted_at
    
    return now()  # Use current time as fallback for unknown formats

def _job_key(employer: str, job_id: str) -> str:
    return f"{employer}::{job_id}".lower().replace(" ", "-")

def match_user_to_company(user_email: str, employer: str) -> dict:
    """Match a user to all existing jobs from a company they just subscribed to.
    
    This function handles the gap: if user subscribes to a company AFTER jobs
    have already been polled, this ensures they get matched against historical jobs.
    
    Returns: {"matched": count, "skipped": count, "errors": count}
    """
    user = next((u for u in db.users.all() if u["email"] == user_email), None)
    if not user or not user.get("generic_resume_text"):
        return {"matched": 0, "skipped": 0, "errors": 0, "reason": "user not found or no resume"}
    
    # Find all jobs from this employer already in database
    all_jobs = db.jobs.all()
    company_jobs = [j for j in all_jobs if j.get("employer", "").lower() == employer.lower()]
    
    print(f"[poller] Matching {user_email} to {len(company_jobs)} existing jobs from {employer}")
    
    interested_jobs = [j for j in company_jobs if _title_matches(user, j.get("title", ""))]
    print(f"[poller] Found {len(interested_jobs)} matching jobs by title/skills")
    
    matched = skipped = errors = 0
    for job in interested_jobs:
        try:
            # Get full job description if needed
            if not job.get("description"):
                company = next((c for c in db.watchlist.all() 
                              if c.get("employer", "").lower() == employer.lower()),
                             None)
                if company:
                    adapter = adapter_for(company.get("ats"))
                    try:
                        job = adapter.get_job(company, job)
                        job["posted_at"] = _normalize_posted_at(job.get("posted_at"))
                    except:
                        pass  # Use job without full description
            
            # Run matching algorithm
            m = match(user.get("generic_resume_text", ""), 
                     job.get("description") or job.get("title", ""),
                     user.get("core_skills", []))
            
            # Create application
            try:
                _route_new_application(user, job, m)
                matched += 1
                print(f"[poller] ✓ Created application for {job.get('title')[:50]}")
            except Exception as e:
                if "unique constraint" in str(e).lower() or "duplicate" in str(e).lower():
                    skipped += 1
                    print(f"[poller] ℹ️  Application already exists for {job.get('title')[:50]}")
                else:
                    errors += 1
                    print(f"[poller] ⚠️  Error creating application: {e}")
        except Exception as e:
            errors += 1
            print(f"[poller] ⚠️  Error matching job: {e}")
    
    result = {"matched": matched, "skipped": skipped, "errors": errors}
    print(f"[poller] Match summary for {user_email}: {result}")
    return result

def _title_matches(user: dict, title: str) -> bool:
    title_l = title.lower()
    for t in user.get("job_titles", []):
        toks = [w for w in t.lower().split() if len(w) > 2]
        if toks and sum(w in title_l for w in toks) >= max(1, len(toks) - 1):
            return True
    return any(s.lower() in title_l for s in user.get("core_skills", []))

def _route_new_application(user: dict, job: dict, m: dict):
    app = Application(
        user_email=user["email"], employer=job["employer"], job_id=job["id"],
        job_title=job["title"], job_url=job["url"], match_score=m["score"],
        missing_skills=m["missing_skills"],
        suggestions=[ResumeSuggestion(**s) for s in m.get("suggestions", [])],
    )
    threshold = int(user.get("min_match_pct") or settings.DEFAULT_MIN_MATCH)
    links = db.user_company.query(user_email=user["email"], employer=job["employer"])
    has_employer_resume = bool(links and links[0].get("employer_resume_path"))

    if m["score"] < threshold and not has_employer_resume:
        app.transition("WAITING_RESUME_APPROVAL",
                       f"score {m['score']} < threshold {threshold}")
    elif user.get("bypass_resume_approval") or has_employer_resume:
        if has_employer_resume:
            app.resume_used_path = links[0]["employer_resume_path"]
            app.transition("WAITING_APPLY_APPROVAL", "reusing employer-specific resume")
        else:
            app.transition("WAITING_APPLY_APPROVAL", "resume approval bypassed by profile setting")
        if user.get("auto_apply"):
            app.transition("APPLIED", "auto-apply enabled")
    else:
        app.transition("WAITING_RESUME_APPROVAL", "suggestions ready for review")
    db.applications.put(app.id, app.model_dump())

def poll_company(company: dict) -> dict:
    employer = company["employer"]
    ats_type = company.get("ats", "unknown").upper()
    api_base = company.get("api_base_url", "N/A")
    config = company.get("config", {})
    
    print(f"[poller]     ATS: {ats_type} | API: {api_base}")
    
    adapter = adapter_for(company["ats"])
    try:
        print(f"[poller]     Fetching job listings...")
        postings = adapter.list_jobs(company)
        print(f"[poller]     ✓ Received {len(postings)} total job postings")
    except StalePathError:
        print(f"[poller]     ⚠️  Stale API path detected, re-resolving...")
        fresh = resolve(employer, careers_url=company.get("careers_url", ""))
        if not fresh:
            company["status"] = "stale"; db.watchlist.put(company["id"], company)
            print(f"[poller]     ✗ Re-resolution failed, marking as stale")
            return {"employer": employer, "error": "stale, re-resolve failed"}
        company.update({"ats": fresh["ats"], "config": fresh["config"], "last_verified": now()})
        db.watchlist.put(company["id"], company)
        print(f"[poller]     ✓ Re-resolved to {fresh['ats'].upper()} | Retrying fetch...")
        postings = adapter_for(company["ats"]).list_jobs(company)
        print(f"[poller]     ✓ Received {len(postings)} total job postings")
    except Exception as api_err:
        # Catch network timeouts and other API errors
        error_msg = str(api_err)
        error_type = type(api_err).__name__
        
        if "timeout" in error_msg.lower() or "readtimeout" in error_msg.lower():
            print(f"[poller]     ✗ API TIMEOUT ({error_type})")
            print(f"[poller]       Details: {error_msg}")
            return {"employer": employer, "error": f"API timeout ({error_type}): {error_msg}"}
        else:
            print(f"[poller]     ✗ API ERROR ({error_type})")
            print(f"[poller]       Details: {error_msg}")
            return {"employer": employer, "error": f"{error_type}: {error_msg}"}

    # Find all users subscribed to this company
    user_subs = db.user_company.query(employer=employer)
    user_emails = {s["user_email"] for s in user_subs}
    subscribed_users = [u for u in db.users.all() if u["email"] in user_emails and u.get("generic_resume_text")]
    
    print(f"[poller]     Processing {len(subscribed_users)} subscribed users")
    
    new_count = matched = skipped_dupe_jobs = skipped_dupe_apps = 0
    for job in postings:
        key = _job_key(job["employer"], job["id"])
        
        # Normalize posted_at to valid ISO datetime or None
        job["posted_at"] = _normalize_posted_at(job.get("posted_at"))
        
        interested = [u for u in subscribed_users if _title_matches(u, job["title"])]
        if interested and not job.get("description"):
            job = adapter.get_job(company, job)        # lazy full-JD fetch
            # Re-normalize after full fetch in case it changed
            job["posted_at"] = _normalize_posted_at(job.get("posted_at"))
        
        # Store job (upsert via ON CONFLICT, db-enforced uniqueness)
        try:
            db.jobs.put(key, job)
            new_count += 1
        except Exception as e:
            if "unique constraint" in str(e).lower() or "duplicate" in str(e).lower():
                skipped_dupe_jobs += 1
                print(f"[poller]       ℹ️  Job already exists (duplicate), skipping: {job['title'][:50]}")
            else:
                print(f"[poller]       ⚠️  Error storing job: {e}")
        
        # Create applications for interested users
        for user in interested:
            try:
                m = match(user["generic_resume_text"], job["description"] or job["title"],
                          user.get("core_skills", []))
                print(f"[poller]         Match score: {m['score']}% | Suggestions: {len(m.get('suggestions', []))} | Missing skills: {len(m.get('missing_skills', []))}")
                _route_new_application(user, job, m)
                matched += 1
            except Exception as e:
                if "unique constraint" in str(e).lower() or "duplicate" in str(e).lower():
                    skipped_dupe_apps += 1
                    print(f"[poller]         ℹ️  Application already exists (duplicate), skipping")
                else:
                    print(f"[poller]         ⚠️  Error creating application: {e}")
    
    company["last_polled"] = now()
    db.watchlist.put(company["id"], company)
    result_msg = f"{new_count} new jobs, {matched} applications created"
    if skipped_dupe_jobs or skipped_dupe_apps:
        result_msg += f" (skipped {skipped_dupe_jobs} dupe jobs, {skipped_dupe_apps} dupe apps)"
    print(f"[poller]     📊 Results: {result_msg}")
    return {"employer": employer, "new_jobs": new_count, "applications": matched, 
            "duplicate_jobs": skipped_dupe_jobs, "duplicate_apps": skipped_dupe_apps}

def poll_once() -> dict:
    results = []
    print(f"[poller] ⏱️  Poll cycle started at {now()}")
    active_companies = [e for e in db.watchlist.all() if e.get("status") == "active" and e.get("ats")]
    print(f"[poller] Found {len(active_companies)} active companies to poll")
    
    for i, entry in enumerate(active_companies, 1):
        employer = entry.get("employer", "Unknown")
        print(f"[poller] [{i}/{len(active_companies)}] Polling {employer}...")
        try:
            result = poll_company(entry)
            if "error" in result:
                print(f"[poller]   ❌ {employer}: {result['error']}")
            else:
                print(f"[poller]   ✅ {employer}: {result.get('new_jobs', 0)} jobs, {result.get('applications', 0)} apps")
            results.append(result)
        except Exception as e:
            traceback.print_exc()
            error_msg = str(e)
            print(f"[poller]   ❌ {employer}: {error_msg}")
            results.append({"employer": employer, "error": error_msg})
    
    # Summary
    total_jobs = sum(r.get("new_jobs", 0) for r in results if "new_jobs" in r)
    total_apps = sum(r.get("applications", 0) for r in results if "applications" in r)
    errors = [r for r in results if "error" in r]
    print(f"[poller] ✅ Poll cycle complete: {total_jobs} jobs, {total_apps} apps, {len(errors)} errors")
    print()
    
    return {"polled_at": now(), "results": results}

def main():
    """Standalone service entrypoint (second deployable).

    Two run modes:
    - RUN_MODE=once  → run a single poll cycle and exit (Cloud Run Job + Cloud Scheduler).
    - RUN_MODE=loop  → run the in-process BlockingScheduler (local dev / VM). Default.
    """
    import os, sys

    # One-shot mode: ideal for Cloud Run Jobs triggered by Cloud Scheduler.
    if os.getenv("RUN_MODE", "loop").lower() == "once":
        print(f"[poller] RUN_MODE=once — running a single poll cycle then exiting")
        try:
            poll_once()
            print(f"[poller] ✅ Single poll cycle finished, exiting cleanly")
            sys.exit(0)
        except Exception as e:
            print(f"[poller] ⛔ POLL ERROR: {e}")
            traceback.print_exc()
            sys.exit(1)

    from apscheduler.schedulers.blocking import BlockingScheduler

    print(f"")
    print(f"╔═══════════════════════════════════════════════════════════════╗")
    print(f"║       JobHunter Polling Service Started                        ║")
    print(f"║  Interval: {settings.POLL_INTERVAL_MINUTES} minutes                                        ║")
    print(f"║  Mode: DEV" if settings.DEV_MODE else "║  Mode: PRODUCTION", end="")
    print(f" " * (57 - len(f"  Mode: {'DEV' if settings.DEV_MODE else 'PRODUCTION'}")), end="")
    print(f"║")
    print(f"║  Database: {settings.DB_NAME}@{settings.DB_HOST}:{settings.DB_PORT}", end="")
    print(f" " * (57 - len(f"  Database: {settings.DB_NAME}@{settings.DB_HOST}:{settings.DB_PORT}")), end="")
    print(f"║")
    print(f"╚═══════════════════════════════════════════════════════════════╝")
    print()
    
    sched = BlockingScheduler()
    
    # Define job wrapper with error handling
    def poll_with_error_handling():
        try:
            poll_once()
        except Exception as e:
            print(f"[poller] ⚠️  POLL ERROR: {e}")
            traceback.print_exc()
    
    # Schedule repeating polls every N minutes (first run is manual below)
    sched.add_job(poll_with_error_handling, "interval", minutes=settings.POLL_INTERVAL_MINUTES)
    
    # Run first poll immediately, then scheduler will repeat on interval
    print(f"[poller] Starting initial poll...")
    try:
        poll_once()
    except Exception as e:
        print(f"[poller] ⚠️  INITIAL POLL ERROR: {e}")
        traceback.print_exc()
    
    print(f"[poller] ⏰  Scheduling polls every {settings.POLL_INTERVAL_MINUTES} minutes")
    print(f"[poller] Press Ctrl+C to stop the service")
    print()
    
    try:
        sched.start()
    except KeyboardInterrupt:
        print(f"\n[poller] ⛔ Service stopped by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n[poller] ⛔ SCHEDULER ERROR: {e}")
        traceback.print_exc()
        sys.exit(1)
        sys.exit(0)

if __name__ == "__main__":
    main()
