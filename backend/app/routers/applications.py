from fastapi import APIRouter, Request, HTTPException
from ..auth import current_user
from ..models import now
from .. import db, storage
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
from agents.resume_tailor import tailor

router = APIRouter(prefix="/api/applications", tags=["applications"])

@router.get("")
def list_apps(request: Request, status: str = "", since: str = "", until: str = ""):
    user = current_user(request)
    apps = db.applications.query(user_email=user["email"])
    if status:
        apps = [a for a in apps if a["status"] == status]
    if since:
        apps = [a for a in apps if a["created_at"] >= since]
    if until:
        apps = [a for a in apps if a["created_at"] <= until + "T23:59:59"]
    # Sort by created_at, handling None values (put them last)
    return sorted(apps, key=lambda a: (a.get("created_at") is None, a.get("created_at") or ""), reverse=True)

@router.get("/{app_id}")
def get_app(app_id: str, request: Request):
    user = current_user(request)
    a = db.applications.get(app_id)
    if not a or a["user_email"] != user["email"]:
        raise HTTPException(404)
    return a

def _transition(a: dict, to: str, note: str = ""):
    a.setdefault("history", []).append({"at": now(), "from": a["status"], "to": to, "note": note})
    a["status"] = to
    a["updated_at"] = now()

@router.post("/{app_id}/resume-decision")
async def resume_decision(app_id: str, request: Request):
    """Approve/reject the suggested changes (+ optional user notes), then build
    the employer-specific resume and store it (GCS in prod)."""
    user = current_user(request)
    a = db.applications.get(app_id)
    if not a or a["user_email"] != user["email"]:
        raise HTTPException(404)
    body = await request.json()
    approved_idx = set(body.get("approved", []))
    notes = body.get("notes", "")
    for i, s in enumerate(a.get("suggestions", [])):
        s["approved"] = i in approved_idx
    approved_items = [s["item"] for s in a["suggestions"] if s.get("approved")]
    tailored = tailor(user.get("generic_resume_text", ""), a["employer"], approved_items, notes)
    links = db.user_company.query(user_email=user["email"], employer=a["employer"])
    version = (links[0]["resume_version"] + 1) if links else 1
    emp_path = storage.save(storage.employer_resume_path(user["email"], a["employer"], version),
                            tailored.encode())
    job_path = storage.save(storage.job_resume_path(user["email"], a["employer"], a["job_id"]),
                            tailored.encode())
    if links:
        l = links[0]; l["employer_resume_path"] = emp_path; l["resume_version"] = version
        db.user_company.put(l["id"], l)
    else:
        from ..models import UserCompanyLink
        l = UserCompanyLink(user_email=user["email"], employer=a["employer"],
                            employer_resume_path=emp_path, resume_version=version)
        db.user_company.put(l.id, l.model_dump())
    a["user_notes"] = notes
    a["resume_used_path"] = job_path
    _transition(a, "RESUME_READY", f"v{version} tailored resume stored")
    _transition(a, "QUEUED" if user.get("auto_apply") else "WAITING_APPLY_APPROVAL")
    db.applications.put(app_id, a)
    return a

@router.post("/{app_id}/approve-apply")
def approve_apply(app_id: str, request: Request):
    user = current_user(request)
    a = db.applications.get(app_id)
    if not a or a["user_email"] != user["email"]:
        raise HTTPException(404)
    if a["status"] != "WAITING_APPLY_APPROVAL":
        raise HTTPException(409, f"Cannot approve from status {a['status']}")
    _transition(a, "QUEUED", "user approved application")
    db.applications.put(app_id, a)
    return a

@router.post("/{app_id}/resume-park")
async def resume_parked(app_id: str, request: Request):
    """User supplied what the parked apply attempt needed -> requeue once."""
    user = current_user(request)
    a = db.applications.get(app_id)
    if not a or a["user_email"] != user["email"]:
        raise HTTPException(404)
    if a["status"] != "PARKED":
        raise HTTPException(409, "Application is not parked")
    _transition(a, "QUEUED", "user resolved parked blocker")
    db.applications.put(app_id, a)
    return a

@router.get("/{app_id}/resume-file")
def resume_file(app_id: str, request: Request):
    user = current_user(request)
    a = db.applications.get(app_id)
    if not a or a["user_email"] != user["email"]:
        raise HTTPException(404)
    if not a.get("resume_used_path"):
        raise HTTPException(404, "No resume attached yet")
    return {"path": a["resume_used_path"],
            "content": storage.load(a["resume_used_path"]).decode("utf-8", "replace")}

@router.post("/{app_id}/update-notes")
async def update_notes(app_id: str, request: Request):
    """Update optional user notes for an application."""
    user = current_user(request)
    a = db.applications.get(app_id)
    if not a or a["user_email"] != user["email"]:
        raise HTTPException(404)
    body = await request.json()
    notes = body.get("notes", "").strip()
    a["user_notes"] = notes
    a["updated_at"] = now()
    db.applications.put(app_id, a)
    return a

@router.post("/{app_id}/update-status")
async def update_status(app_id: str, request: Request):
    """Update application status directly. User can select any status at any time."""
    user = current_user(request)
    a = db.applications.get(app_id)
    if not a or a["user_email"] != user["email"]:
        raise HTTPException(404)
    body = await request.json()
    new_status = body.get("status", "").strip()
    note = body.get("note", "user changed status").strip()
    
    # Validate status
    valid_statuses = [
        "MATCHED", "WAITING_RESUME_APPROVAL", "WAITING_APPLY_APPROVAL",
        "APPLIED", "REJECTED", "NOT_APPLYING"
    ]
    if new_status not in valid_statuses:
        raise HTTPException(400, f"Invalid status: {new_status}")
    
    _transition(a, new_status, note)
    db.applications.put(app_id, a)
    return a

@router.post("/{app_id}/upload-resume")
async def upload_resume(app_id: str, request: Request):
    """Upload or replace resume for this specific application."""
    user = current_user(request)
    a = db.applications.get(app_id)
    if not a or a["user_email"] != user["email"]:
        raise HTTPException(404)
    
    form = await request.form()
    file = form.get("file")
    if not file:
        raise HTTPException(400, "No file provided")
    
    content = await file.read()
    if not content:
        raise HTTPException(400, "File is empty")
    
    # Store with custom resume path
    custom_path = storage.custom_resume_path(user["email"], a["employer"], a["job_id"])
    storage.save(custom_path, content)
    
    a["custom_resume_path"] = custom_path
    a["updated_at"] = now()
    db.applications.put(app_id, a)
    return a

@router.get("/{app_id}/resume-download")
def resume_download(app_id: str, request: Request, format: str = "text"):
    """Download resume in specified format (text, pdf, or raw)."""
    user = current_user(request)
    a = db.applications.get(app_id)
    if not a or a["user_email"] != user["email"]:
        raise HTTPException(404)
    
    # Get the effective resume path (custom if provided, otherwise tailored)
    resume_path = a.get("custom_resume_path") or a.get("resume_used_path")
    if not resume_path:
        raise HTTPException(404, "No resume attached yet")
    
    try:
        content = storage.load(resume_path)
    except Exception as e:
        raise HTTPException(404, f"Resume file not found: {e}")
    
    # Return resume information for download
    filename = f"{a['employer']}_{a['job_id']}_resume"
    return {
        "path": resume_path,
        "filename": filename,
        "content": content.decode("utf-8", "replace") if isinstance(content, bytes) else content,
        "is_custom": bool(a.get("custom_resume_path") and a.get("custom_resume_path") != a.get("resume_used_path"))
    }
