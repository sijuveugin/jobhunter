"""Builds the employer-specific resume from: generic resume + approved
suggestions + the user's optional notes. LLM does the rewrite when available;
otherwise we append an 'Employer focus' addendum (so the pipeline still runs)."""
from __future__ import annotations
import re
from app.config import settings

PROMPT = """Rewrite the resume below tailored for the employer {employer},
applying ONLY the approved changes and user notes. Rules: never fabricate
experience, keep one page of markdown, keep contact details unchanged.
APPROVED CHANGES:\n{changes}\nUSER NOTES:\n{notes}\n\nRESUME:\n{resume}
Respond with the full tailored resume in markdown only."""

def tailor(resume_text: str, employer: str, approved: list[str], notes: str) -> str:
    if settings.GENAI_USE_VERTEXAI:
        try:
            from google import genai
            client = genai.Client()
            prompt = PROMPT.format(
                employer=employer,
                changes="\n".join(f"- {c}" for c in approved) or "-",
                notes=notes or "-",
                resume=resume_text[:15000])
            response = client.models.generate_content(
                model=settings.GEMINI_MODEL, contents=prompt)
            text = response.text
            return re.sub(r"^```(markdown)?|```$", "", text.strip(), flags=re.M).strip()
        except Exception as e:
            print(f"[tailor] LLM unavailable, using addendum mode: {e}")
    addendum = ["", "---", f"## Focus areas for {employer}", ""]
    addendum += [f"- {c}" for c in approved]
    if notes:
        addendum += ["", f"_Candidate notes: {notes}_"]
    return resume_text + "\n".join(addendum)
