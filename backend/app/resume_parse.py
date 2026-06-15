"""Extract text + light structure from an uploaded resume (PDF/txt/md).
LLM refines title/skills/location suggestions via Vertex AI when GENAI_USE_VERTEXAI=TRUE."""
from __future__ import annotations
import io, json, re
from .config import settings

def extract_text(filename: str, content: bytes) -> str:
    if filename.lower().endswith(".pdf"):
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(content))
        return "\n".join((p.extract_text() or "") for p in reader.pages)
    return content.decode("utf-8", errors="replace")

FALLBACK_SKILLS = ["python","java","javascript","typescript","react","node","go",
    "sql","nosql","aws","gcp","azure","kubernetes","docker","terraform","spark",
    "kafka","airflow","ml","machine learning","data engineering","etl","api",
    "microservices","ci/cd","linux","git","agile","spring","django","fastapi"]

def naive_profile(text: str) -> dict:
    low = text.lower()
    skills = sorted({s for s in FALLBACK_SKILLS if s in low})
    title = ""
    m = re.search(r"(?im)^(.*(engineer|developer|architect|analyst|scientist|manager).*)$", text)
    if m:
        title = m.group(1).strip()[:60]
    loc = ""
    m = re.search(r"(?i)\b([A-Z][a-z]+(?: [A-Z][a-z]+)?,\s?(?:TX|CA|NY|WA|FL|IL|GA|NC|VA|[A-Z]{2}|Texas|California|India))\b", text)
    if m:
        loc = m.group(1)
    return {"job_titles": [title] if title else [], "core_skills": skills,
            "resume_location": loc}

PROMPT = """From this resume text, respond ONLY with JSON (no fences):
{"job_titles": [<up to 3 job titles to search for>],
 "core_skills": [<up to 12 core searchable skills>],
 "resume_location": "<city, state/country from the resume or empty>"}"""

def profile_from_resume(text: str) -> dict:
    if settings.GENAI_USE_VERTEXAI:
        try:
            from google import genai
            client = genai.Client()
            response = client.models.generate_content(
                model=settings.GEMINI_MODEL,
                contents=PROMPT + "\n\n" + text[:12000])
            out = response.text
            return json.loads(re.sub(r"```(json)?", "", out).strip())
        except Exception as e:
            print(f"[resume_parse] LLM unavailable: {e}")
    return naive_profile(text)
