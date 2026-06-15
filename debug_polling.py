#!/usr/bin/env python3
"""Debug polling issues."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "backend"))

from app import db
from service.poller import poll_once

print("\n📊 POLLING DEBUG INFO\n")

# Check watchlist
print("1️⃣ WATCHLIST")
watchlist = db.watchlist.all()
print(f"   Total entries: {len(watchlist)}")
for entry in watchlist:
    print(f"   - {entry.get('employer')}: status={entry.get('status')}, ats={entry.get('ats')}")

if not watchlist:
    print("   ⚠️  NO WATCHLIST ENTRIES!")

# Check users
print("\n2️⃣ USERS")
users = db.users.all()
print(f"   Total users: {len(users)}")
for u in users:
    has_resume = bool(u.get("generic_resume_text"))
    print(f"   - {u.get('email')}: has_resume={has_resume}")

if not users:
    print("   ⚠️  NO USERS!")

# Check user_company links
print("\n3️⃣ USER-COMPANY LINKS")
links = db.user_company.all()
print(f"   Total links: {len(links)}")
for link in links[:5]:  # Show first 5
    print(f"   - {link.get('user_email')} → {link.get('employer')}")

if not links:
    print("   ⚠️  NO USER-COMPANY LINKS!")

# Check existing jobs
print("\n4️⃣ EXISTING JOBS")
jobs = db.jobs.all()
print(f"   Total jobs: {len(jobs)}")
if jobs:
    print(f"   Sample:")
    for job in jobs[:3]:
        print(f"     - {job.get('employer')}: {job.get('title')}")

# Check existing applications
print("\n5️⃣ EXISTING APPLICATIONS")
apps = db.applications.all()
print(f"   Total applications: {len(apps)}")
if apps:
    print(f"   Sample:")
    for app in apps[:3]:
        print(f"     - {app.get('user_email')} → {app.get('employer')}: {app.get('job_title')}")

# Try polling
print("\n6️⃣ ATTEMPTING POLL_ONCE()\n")
try:
    result = poll_once()
    print(f"✅ poll_once() succeeded!")
    print(f"   Result: {result}")
except Exception as e:
    print(f"❌ poll_once() failed!")
    print(f"   Error: {e}")
    import traceback
    traceback.print_exc()

print("\n")
