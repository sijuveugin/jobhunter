from fastapi import APIRouter, Request
from ..auth import current_user
from .. import db

router = APIRouter(prefix="/api/jobs", tags=["jobs"])

@router.get("")
def recent_jobs(request: Request, employer: str = ""):
    current_user(request)
    jobs = db.jobs.all()
    if employer:
        jobs = [j for j in jobs if j["employer"] == employer]
    # Sort by posted_at, handling None values (put them last)
    return sorted(jobs, key=lambda j: (j.get("posted_at") is None, j.get("posted_at") or ""), reverse=True)[:200]

@router.post("/poll-now")
def poll_now(request: Request):
    """Manual trigger of one polling cycle (the service also runs on a schedule)."""
    current_user(request)
    import sys, pathlib
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
    from service.poller import poll_once
    return poll_once()
