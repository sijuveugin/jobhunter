from fastapi import APIRouter, Request, UploadFile, File
from ..auth import current_user
from ..models import UserProfile
from .. import db, storage
from ..resume_parse import extract_text, profile_from_resume

router = APIRouter(prefix="/api/profile", tags=["profile"])

@router.get("")
def get_profile(request: Request):
    return current_user(request)

@router.put("")
async def update_profile(request: Request):
    from datetime import datetime
    user = current_user(request)
    patch = await request.json()
    allowed = {"name","job_titles","core_skills","work_types","locations","eeo",
               "min_match_pct","bypass_resume_approval","auto_apply","resume_location"}
    user.update({k: v for k, v in patch.items() if k in allowed})
    # Ensure created_at is a string (database may return datetime objects)
    if "created_at" in user and isinstance(user["created_at"], datetime):
        user["created_at"] = user["created_at"].isoformat()
    profile = UserProfile(**user)            # validate
    db.users.put(profile.email, profile.model_dump())
    return profile

@router.post("/resume")
async def upload_resume(request: Request, file: UploadFile = File(...)):
    user = current_user(request)
    content = await file.read()
    ext = (file.filename or "resume.txt").rsplit(".", 1)[-1].lower()
    path = storage.save(storage.generic_resume_path(user["email"], ext), content)
    text = extract_text(file.filename or "", content)
    derived = profile_from_resume(text)
    user.update({"generic_resume_path": path, "generic_resume_text": text})
    # only suggest — the user confirms on the profile page
    for k in ("job_titles", "core_skills", "resume_location"):
        if derived.get(k) and not user.get(k):
            user[k] = derived[k]
    if derived.get("resume_location"):
        locs = user.setdefault("locations", {"onsite": [], "hybrid": [], "remote": ["Anywhere"]})
        for wt in ("onsite", "hybrid"):
            if not locs.get(wt):
                locs[wt] = [derived["resume_location"]]
    db.users.put(user["email"], user)
    return {"stored": path, "suggested": derived, "profile": user}
