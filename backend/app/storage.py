"""Resume storage. GCS when configured; local ./data/resumes otherwise.
Layout:  resumes/{user}/generic.{ext}
         resumes/{user}/{employer_slug}/v{n}.md     (tailored)
         resumes/{user}/{employer_slug}/job_{job_id}.md  (exact copy used per job)"""
import os, re
from pathlib import Path
from .config import settings

LOCAL_ROOT = Path(os.getenv("DATA_DIR", Path(__file__).resolve().parents[1] / "data")) / "resumes"

def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")

def save(path: str, content: bytes) -> str:
    """Returns the canonical storage path (gs:// or local)."""
    if settings.GCS_BUCKET:
        from google.cloud import storage as gcs
        bucket = gcs.Client(project=settings.GCP_PROJECT or None).bucket(settings.GCS_BUCKET)
        bucket.blob(path).upload_from_string(content)
        return f"gs://{settings.GCS_BUCKET}/{path}"
    p = LOCAL_ROOT / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(content)
    return str(p)

def load(path: str) -> bytes:
    if path.startswith("gs://"):
        from google.cloud import storage as gcs
        _, _, bucket_name, *rest = path.split("/", 3)
        blob_path = rest[0] if rest else ""
        bucket = gcs.Client(project=settings.GCP_PROJECT or None).bucket(bucket_name)
        return bucket.blob(blob_path).download_as_bytes()
    return Path(path).read_bytes()

def generic_resume_path(user_email: str, ext: str) -> str:
    return f"{_slug(user_email)}/generic.{ext}"

def employer_resume_path(user_email: str, employer: str, version: int) -> str:
    return f"{_slug(user_email)}/{_slug(employer)}/v{version}.md"

def job_resume_path(user_email: str, employer: str, job_id: str) -> str:
    return f"{_slug(user_email)}/{_slug(employer)}/job_{_slug(job_id)}.md"

def custom_resume_path(user_email: str, employer: str, job_id: str) -> str:
    """Path for user-uploaded custom resume for a specific job application."""
    return f"{_slug(user_email)}/{_slug(employer)}/custom_job_{_slug(job_id)}.pdf"
