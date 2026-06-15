"""Seed demo data so the UI is explorable before any live polling.
Run: python backend/scripts_seed_demo.py you@example.com [--with-nvidia]"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from app import db
from app.models import WatchlistEntry, UserCompanyLink, Application, ResumeSuggestion, UserProfile

email = sys.argv[1] if len(sys.argv) > 1 else "demo@example.com"
u = db.users.get(email) or UserProfile(email=email, name="Demo User").model_dump()
u.setdefault("generic_resume_text", "Senior Data Engineer. Python, SQL, GCP, Airflow, Spark.")
u["job_titles"] = u.get("job_titles") or ["Data Engineer"]
u["core_skills"] = u.get("core_skills") or ["python", "sql", "gcp"]
db.users.put(email, u)

w = WatchlistEntry(employer="DemoCorp", ats="greenhouse", config={"slug": "democorp"},
                   status="active", last_verified="seeded")
db.watchlist.put(w.id, w.model_dump())

# Subscribe user to the company
link = UserCompanyLink(user_email=email, employer="DemoCorp")
db.user_company.put(link.id, link.model_dump())

demo_job = {"id": "DJ-1001", "employer": "DemoCorp", "title": "Senior Data Engineer",
            "location": "Plano, TX (Hybrid)", "url": "https://boards.greenhouse.io/democorp/jobs/1001",
            "posted_at": "2026-06-10", "description":
            "We need Python, SQL, dbt, Kafka, Terraform and GCP experience.", "raw": {}}
db.jobs.put("democorp::dj-1001", demo_job)

a = Application(user_email=email, employer="DemoCorp", job_id="DJ-1001",
                job_title=demo_job["title"], job_url=demo_job["url"], match_score=72,
                missing_skills=["dbt", "kafka", "terraform"],
                suggestions=[ResumeSuggestion(item="Surface your Kafka streaming project in the summary",
                                              rationale="JD lists Kafka; it's buried in your project section"),
                             ResumeSuggestion(item="Mention Terraform IaC used in the GCP migration",
                                              rationale="JD requires Terraform")])
a.transition("WAITING_RESUME_APPROVAL", "demo seed")
db.applications.put(a.id, a.model_dump())

# Optional: seed NVIDIA with Workday config (use --with-nvidia flag)
if "--with-nvidia" in sys.argv:
    nvidia_w = WatchlistEntry(
        employer="NVIDIA",
        ats="workday",
        config={"tenant": "nvidia", "shard": 5, "site": "NVIDIAExternalCareerSite"},
        status="inactive",  # Not verified yet; user must verify
        careers_url="https://nvidia.wd5.myworkdayjobs.com/NVIDIAExternalCareerSite",
        last_verified=""
    )
    db.watchlist.put(nvidia_w.id, nvidia_w.model_dump())
    print(f"Added NVIDIA (Workday, unverified) to watchlist")

print(f"Seeded demo data for {email}. Sign in with that address and open Pipeline.")
