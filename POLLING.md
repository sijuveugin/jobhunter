# Polling Service Setup Guide

The "Poll boards now" button has been removed from the UI. Polling now runs as an **automatic background service** to reduce API costs and improve reliability.

## How It Works

The polling service runs on a **scheduled interval** (default: **30 minutes**) and automatically:
1. Checks all active companies in your watchlist
2. Fetches new jobs from their ATS endpoints
3. Matches jobs against your resume and preferences
4. Creates applications with the correct status for approval/auto-apply

## Running Polling Locally

You need **two terminal windows**:

### Terminal 1: Web UI & API
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8080
```

### Terminal 2: Background Polling Service
```bash
cd backend
source .venv/bin/activate  # Use same venv as Terminal 1
python service/poller.py
```

The poller will start and:
```
[poller] running every 30 min
[poller] Spotify: 0 new jobs, 0 applications
[poller] NVIDIA: 15 new jobs, 3 applications
[poller] Recharge: 2 new jobs, 0 applications
...
```

**On startup**, it immediately runs `poll_once()`, then schedules repeats every 30 minutes.

## Configuration

Edit `env.yaml` to change polling interval:
```yaml
POLL_INTERVAL_MINUTES: "30"  # Change to your desired interval (5, 15, 60, etc.)
```

## Database Requirements

The poller needs access to your database:
- **Local dev**: Cloud SQL Auth Proxy must be running
  ```bash
  # Terminal 3: Keep this running
  cloud-sql-proxy neon-glyph-444412-d5:us-central1:agentme-sql --port 5432
  ```

- **Production**: Cloud Run auto-detects Unix socket

## What Gets Polled

Only **active** companies are polled:
- Go to **Companies** tab
- Click **Verify** to check if a company's ATS config is still valid
- Only companies with status "active" are included in polls

## Error Handling

The polling service is **resilient**:
- ✅ Continues even if one company's API times out
- ✅ Returns partial results (jobs fetched before timeout)
- ✅ Logs errors for debugging but doesn't crash the service
- ✅ Automatically retries on next cycle (30 min default)

Errors appear in the terminal:
```
[poller] timeout fetching Spotify (lever): Poll timed out
[poller] error fetching NVIDIA: 404 Not Found
```

## Monitoring Polls

### Via Logs
Watch the terminal where poller is running to see each poll cycle complete.

### Via UI
- Go to **Pipeline** tab
- New jobs appear automatically after each poll
- Check timestamps to see when jobs were added

### Checking Database
```bash
# List all jobs
sqlite3 backend/data/jobs.json ".mode json" "SELECT COUNT(*) FROM jobs;"

# See recent applications
sqlite3 backend/data/applications.json "SELECT * ORDER BY created_at DESC LIMIT 5;"
```

## Advanced: Custom Polling Interval

Edit `env.yaml`:
```yaml
POLL_INTERVAL_MINUTES: "5"   # Poll every 5 minutes (aggressive)
POLL_INTERVAL_MINUTES: "60"  # Poll every hour (conservative)
POLL_INTERVAL_MINUTES: "0"   # Disable scheduled polling, run once on startup
```

## API Endpoint (For Testing)

The `/api/jobs/poll-now` endpoint **still exists** but is no longer called from the UI.

You can trigger manual polls via curl (useful for testing):
```bash
curl -X POST http://localhost:8080/api/jobs/poll-now \
  -H "Content-Type: application/json" \
  -d '{}' 2>/dev/null | python -m json.tool
```

Returns:
```json
{
  "polled_at": "2026-06-14T12:34:56.789Z",
  "results": [
    {"employer": "Spotify", "new_jobs": 5, "applications": 2},
    {"employer": "NVIDIA", "error": "API timeout"},
    ...
  ]
}
```

## Production Deployment

The poller runs as a **separate Cloud Run service**:

1. **Web service**: `backend/app/main.py`
2. **Poller service**: `backend/service/poller.py`

See `deploy/Dockerfile.poller` for container configuration.

Both services share the same database; they coordinate via timestamps:
- Web API serves data and approvals
- Poller service runs on a schedule and creates applications
- No conflicts because polling only writes new jobs/applications

## Troubleshooting

### "Poll is stuck / not running"
Check the poller terminal for errors. If frozen on a company, it's likely a network timeout.
Solution: Press Ctrl+C and restart the poller.

### "No new jobs appearing"
1. Check that companies are marked **active** (Companies tab → Verify)
2. Check logs in poller terminal
3. Verify database is connected: `python -c "import sys; sys.path.insert(0, '.'); from app import db; print(len(db.watchlist.all()))" | grep -v "^0$"`

### "Wrong match scores"
Match scoring depends on your resume. Update resume in **Profile** tab if needed.

## Cost Savings

By removing the UI button:
- ✅ No expensive API calls triggered from the browser
- ✅ Polling happens server-side on a scheduled interval
- ✅ Predictable bandwidth usage
- ✅ Works even if browser is closed
- ✅ Better user experience (jobs appear without manual action)
