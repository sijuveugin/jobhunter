"""Domain models. These shapes are shared by the API, the poller service,
the agents, and the frontend (as JSON)."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Literal, Optional
from pydantic import BaseModel, Field
from .config import settings
import uuid

def now() -> str:
    return datetime.now(timezone.utc).isoformat()

def new_id() -> str:
    return uuid.uuid4().hex[:12]

WorkType = Literal["onsite", "hybrid", "remote"]

ApplicationStatus = Literal[
    # Phase 1: Matched — Job matched user profile
    "MATCHED",
    # Phase 2: Resume selection — Waiting for resume approval
    "WAITING_RESUME_APPROVAL",
    # Phase 3: Ready to apply — Waiting for user to apply
    "WAITING_APPLY_APPROVAL",
    # Final states
    "APPLIED",
    "REJECTED",
    "NOT_APPLYING",
]

class EEOAnswers(BaseModel):
    """Generic application questions, pre-filled with safe defaults the user
    can edit. NEVER auto-derived from protected attributes; defaults are
    'decline to answer' wherever the question is demographic."""
    gender: str = "Decline to self-identify"
    race_ethnicity: str = "Decline to self-identify"
    veteran_status: str = "I am not a protected veteran"
    disability_status: str = "I do not want to answer"
    sexual_orientation: str = "Decline to self-identify"
    needs_sponsorship: str = "No"          # user MUST verify; auto-fill from resume is unsafe
    authorized_to_work: str = "Yes"        # user MUST verify
    willing_to_relocate: str = "No"

class LocationPrefs(BaseModel):
    onsite: list[str] = Field(default_factory=list)
    hybrid: list[str] = Field(default_factory=list)
    remote: list[str] = Field(default_factory=lambda: ["Anywhere"])

class UserProfile(BaseModel):
    email: str                             # used as primary key / username
    name: str = ""
    picture: str = ""
    password_hash: str = ""               # bcrypt hash; never returned to frontend
    created_at: str = Field(default_factory=now)
    # derived from resume, editable
    job_titles: list[str] = Field(default_factory=list)
    core_skills: list[str] = Field(default_factory=list)
    resume_location: str = ""
    work_types: list[WorkType] = Field(default_factory=lambda: ["onsite", "hybrid", "remote"])
    locations: LocationPrefs = Field(default_factory=LocationPrefs)
    eeo: EEOAnswers = Field(default_factory=EEOAnswers)
    # behaviour knobs
    min_match_pct: int = Field(default_factory=lambda: settings.DEFAULT_MIN_MATCH)
    bypass_resume_approval: bool = False
    auto_apply: bool = False               # checkbox: apply directly vs wait for approval
    generic_resume_path: str = ""          # storage path of uploaded resume
    generic_resume_text: str = ""          # extracted text (used by matcher)

class WatchlistEntry(BaseModel):
    """Application-level (shared across all subscribers). One row per employer."""
    id: str = Field(default_factory=new_id)
    employer: str
    ats: str = ""                          # greenhouse | lever | ashby | smartrecruiters | workday | eightfold
    api_base_url: str = ""                 # verified at onboarding, reused forever
    careers_url: str = ""
    config: dict = Field(default_factory=dict)   # ats-specific bits (tenant/shard/site...)
    status: Literal["active", "stale", "paused", "unresolved"] = "active"
    added_at: str = Field(default_factory=now)
    last_verified: str = ""
    last_polled: str = ""

class UserCompanyLink(BaseModel):
    """Per-user, per-employer state: tracks user subscriptions to companies + tailored resumes."""
    id: str = Field(default_factory=new_id)
    user_email: str
    employer: str
    employer_resume_path: str = ""         # storage path of tailored resume
    resume_version: int = 0

class JobPosting(BaseModel):
    id: str
    employer: str
    title: str
    location: str = ""
    url: str = ""                          # canonical ATS job page (frontend links here)
    posted_at: str = ""
    description: str = ""
    raw: dict = Field(default_factory=dict)

class ResumeSuggestion(BaseModel):
    item: str
    rationale: str = ""
    approved: Optional[bool] = None        # None=pending  True/False after review

class Application(BaseModel):
    id: str = Field(default_factory=new_id)
    user_email: str
    employer: str
    job_id: str
    job_title: str
    job_url: str
    match_score: int = 0
    missing_skills: list[str] = Field(default_factory=list)
    suggestions: list[ResumeSuggestion] = Field(default_factory=list)
    user_notes: str = ""                   # optional user suggestions for the tailor agent / general notes
    resume_used_path: str = ""             # tailored resume submitted for THIS job
    custom_resume_path: str = ""           # user-uploaded resume replacement (if provided)
    status: ApplicationStatus = "MATCHED"
    parked_context: dict = Field(default_factory=dict)  # reason,url,needed,fields_filled
    created_at: str = Field(default_factory=now)
    updated_at: str = Field(default_factory=now)
    history: list[dict] = Field(default_factory=list)

    def transition(self, status: ApplicationStatus, note: str = ""):
        self.history.append({"at": now(), "from": self.status, "to": status, "note": note})
        self.status = status
        self.updated_at = now()
    
    @property
    def phase(self) -> str:
        """Get the workflow phase for this application."""
        if self.status == "MATCHED":
            return "1_matched"
        elif self.status == "WAITING_RESUME_APPROVAL":
            return "2_resume"
        else:  # Phase 3: Ready to apply (WAITING_APPLY_APPROVAL, APPLIED, REJECTED, NOT_APPLYING)
            return "3_apply"
    
    def get_effective_resume_path(self) -> str:
        """Get the resume path to use, preferring custom if provided."""
        return self.custom_resume_path or self.resume_used_path
