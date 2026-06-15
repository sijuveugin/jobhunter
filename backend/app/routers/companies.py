from fastapi import APIRouter, Request, HTTPException
from starlette.concurrency import run_in_threadpool
from ..auth import current_user
from ..models import WatchlistEntry, UserCompanyLink, now
from .. import db
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from ats.resolver import resolve
from ats.registry import adapter_for
from service.poller import match_user_to_company
import re

def company_name_to_slug(name: str) -> str:
    """Convert company name to slug for ATS URL probing: 'Acme Corp' → 'acmecorp'"""
    return re.sub(r'[^a-z0-9]', '', name.lower()).strip()

router = APIRouter(prefix="/api/companies", tags=["companies"])

SUGGESTED = [  # seed suggestions shown at onboarding; resolver verifies live
    {"employer": "Stripe"}, {"employer": "Spotify"}, {"employer": "Notion"},
    {"employer": "NVIDIA"}, {"employer": "Capital One"}, {"employer": "Netflix"},
]

@router.get("/suggested")
def suggested(request: Request):
    user = current_user(request)
    user_companies = {c["employer"].lower() for c in db.user_company.query(user_email=user["email"])}
    return [s for s in SUGGESTED if s["employer"].lower() not in user_companies]

@router.get("")
def list_companies(request: Request):
    user = current_user(request)
    # Get all companies the user has added
    user_links = db.user_company.query(user_email=user["email"])
    out = []
    for link in user_links:
        # Find the watchlist entry for this employer
        watchlist_entries = [w for w in db.watchlist.all() if w["employer"].lower() == link["employer"].lower()]
        if watchlist_entries:
            company = dict(watchlist_entries[0])
            company["link"] = link
            out.append(company)
    return out

@router.post("")
async def onboard(request: Request):
    """User subscribes to a company: check watchlist, resolve if needed, create user_company link.
    
    Request body:
    - employer: company name (required)
    - domain: company domain (optional, for resolution hints)
    - careers_url: careers page URL (optional, helps with Workday)
    - ats_type: manual ATS override (e.g., 'workday')
    - ats_config: manual ATS config (e.g., {"tenant": "nvidia", "shard": 5, "site": "nvidia-careers"})
    """
    user = current_user(request)
    body = await request.json()
    name = (body.get("employer") or "").strip()
    if not name:
        raise HTTPException(400, "employer required")
    
    # Check if user already added this company
    existing_links = db.user_company.query(user_email=user["email"], employer=name)
    if existing_links:
        # Return the existing watchlist entry for this company
        watchlist_entries = [w for w in db.watchlist.all() if w["employer"].lower() == name.lower()]
        if watchlist_entries:
            return watchlist_entries[0]
    
    # Check if company exists in watchlist (check by exact match and case-insensitive)
    watchlist_entries = [w for w in db.watchlist.all() if w["employer"].lower() == name.lower()]
    if watchlist_entries:
        company = watchlist_entries[0]
    else:
        # Check for manual ATS configuration
        found = None
        if body.get("ats_type") and body.get("ats_config"):
            found = {
                "employer": name,
                "ats": body["ats_type"],
                "config": body["ats_config"],
                "careers_url": body.get("careers_url", ""),
                "api_base_url": "",  # Will be computed if needed
            }
        else:
            # Try to resolve the ATS. resolve() does blocking network I/O, so run it
            # in a worker thread to avoid freezing the async event loop (which would
            # stall every other request on this instance).
            found = await run_in_threadpool(
                resolve, name, body.get("domain", ""), body.get("careers_url", "")
            )
        
        if not found:
            raise HTTPException(422, f"Sorry, we're unable to find the Applicant Tracking System (ATS) "
                                     f"for '{name}'. Please provide the careers page URL or try again later.")
        
        # Verify the resolved ATS actually works before adding to watchlist (blocking I/O).
        verified = await run_in_threadpool(adapter_for(found["ats"]).verify, found)
        if not verified:
            raise HTTPException(422, f"The identified ATS '{found['ats']}' could not be verified for '{name}'. "
                                     f"Please provide the correct ATS configuration and try again.")
        
        company = WatchlistEntry(employer=name, ats=found["ats"], config=found["config"],
                                careers_url=found.get("careers_url", ""),
                                api_base_url=found.get("api_base_url", ""), last_verified=now()).model_dump()
        db.watchlist.put(company["id"], company)
    
    # Create user_company link (subscription)
    link = UserCompanyLink(user_email=user["email"], employer=name)
    db.user_company.put(link.id, link.model_dump())
    
    # Match user to existing jobs from this company (handles late-subscription gap).
    # This does blocking ATS + Gemini calls, so run it off the event loop.
    try:
        match_result = await run_in_threadpool(match_user_to_company, user["email"], name)
        if match_result.get("matched", 0) > 0:
            print(f"[companies] Matched {match_result['matched']} existing jobs for {user['email']} to {name}")
    except Exception as e:
        print(f"[companies] ⚠️  Error matching existing jobs: {e}")
        # Don't fail the subscription if matching fails
    
    return company

@router.post("/{entry_id}/verify")
def verify(entry_id: str, request: Request):
    user = current_user(request)
    w = db.watchlist.get(entry_id)
    if not w:
        raise HTTPException(404)
    
    # Check if user is subscribed to this company
    user_links = db.user_company.query(user_email=user["email"], employer=w["employer"])
    if not user_links:
        raise HTTPException(403, "Not subscribed to this company")
    
    ok = adapter_for(w["ats"]).verify(w) if w.get("ats") else False
    w["status"] = "active" if ok else "stale"
    if ok:
        w["last_verified"] = now()
    db.watchlist.put(entry_id, w)
    return {"ok": ok, "entry": w}

@router.get("/{entry_id}")
def get_company(entry_id: str, request: Request):
    """Get company details including watchlist and user's subscription info."""
    user = current_user(request)
    w = db.watchlist.get(entry_id)
    if not w:
        raise HTTPException(404, "Company not found")
    
    # Check if user is subscribed to this company
    user_links = db.user_company.query(user_email=user["email"], employer=w["employer"])
    if not user_links:
        raise HTTPException(403, "Not subscribed to this company")
    
    company = dict(w)
    company["link"] = user_links[0]
    return company

@router.put("/{entry_id}")
async def update_company(entry_id: str, request: Request):
    """Update company ATS configuration. Auto-detects ATS type and config from careers_url or api_base_url."""
    user = current_user(request)
    body = await request.json()
    
    w = db.watchlist.get(entry_id)
    if not w:
        raise HTTPException(404, "Company not found")
    
    user_links = db.user_company.query(user_email=user["email"], employer=w["employer"])
    if not user_links:
        raise HTTPException(403, "Not subscribed to this company")
    
    # If user provides a careers_url, sniff it to auto-detect ATS and config
    if "careers_url" in body and body["careers_url"].strip():
        from ats.resolver import sniff_careers_page
        detected = sniff_careers_page(w["employer"], body["careers_url"])
        if detected:
            # Update with detected values
            w["ats"] = detected["ats"]
            w["config"] = detected["config"]
            w["api_base_url"] = detected.get("api_base_url", "")
            w["careers_url"] = body["careers_url"]
            w["status"] = "active"  # Mark as active after successful sniff
        else:
            raise HTTPException(422, f"Could not detect ATS from careers URL: {body['careers_url']}")
    # If user provides just api_base_url, update it directly
    elif "api_base_url" in body and body["api_base_url"].strip():
        w["api_base_url"] = body["api_base_url"]
    # If user provides config, update it
    if "config" in body:
        w["config"] = body["config"]
    
    # Verify the updated ATS works before persisting
    if w.get("ats"):
        if not adapter_for(w["ats"]).verify(w):
            raise HTTPException(422, f"ATS verification failed for '{w['employer']}'. Please check the configuration.")
        w["last_verified"] = now()
        w["status"] = "active"
    
    db.watchlist.put(entry_id, w)
    
    company = dict(w)
    company["link"] = user_links[0]
    return company

@router.delete("/{entry_id}")
def delete_company(entry_id: str, request: Request):
    """Remove company from user's subscriptions."""
    user = current_user(request)
    w = db.watchlist.get(entry_id)
    if not w:
        raise HTTPException(404, "Company not found")
    
    user_links = db.user_company.query(user_email=user["email"], employer=w["employer"])
    if not user_links:
        raise HTTPException(403, "Not subscribed to this company")
    
    # Delete the user's subscription
    link = user_links[0]
    db.user_company.delete(link["id"])
    
    # Also delete any applications for this company
    apps = db.applications.query(user_email=user["email"], employer=w["employer"])
    for app in apps:
        db.applications.delete(app["id"])
    
    return {"deleted": True, "employer": w["employer"]}
