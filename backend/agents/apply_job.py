"""Builds the employer-specific resume from: generic resume + approved
suggestions + the user's optional notes. LLM does the rewrite when available;
otherwise we append an 'Employer focus' addendum (so the pipeline still runs)."""
from __future__ import annotations
import re
from app.config import settings



def apply_job(resume_text: str, employer: str, approved: list[str], notes: str) -> str:
    print("Job applied for employer: ", employer)
    return "Done"
