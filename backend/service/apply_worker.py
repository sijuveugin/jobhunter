"""Apply worker: consumes QUEUED applications.
The browser-automation portal adapters (Workday/Greenhouse account creation,
form fill) are the project's hardest mile and are STUBBED here with the full
state machine in place: one attempt -> PARKED with rich context on any blocker
(login, CAPTCHA, OTP, unknown form) -> user resolves -> requeued exactly once.
Wire Playwright per-ATS adapters into `attempt_apply` to go live.
SAFETY: never auto-submit unless user.auto_apply is true; never answer
work-authorization/demographic questions beyond the user's saved EEO answers."""
from __future__ import annotations
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from app import db
from app.models import now

class Blocked(Exception):
    def __init__(self, reason: str, needed: str, url: str = ""):
        self.context = {"reason": reason, "needed": needed, "url": url, "at": now()}

def attempt_apply(application: dict, user: dict, link: dict | None) -> None:
    """Replace this stub with Playwright per-ATS adapters.
    Raise Blocked(...) on any blocker; return normally on success."""
    if not link or not link.get("credentials_ref") or not link.get("auth_verified"):
        raise Blocked("LOGIN_REQUIRED",
                      "Add portal credentials for this employer on the Companies page",
                      application["job_url"])
    raise Blocked("AUTOMATION_NOT_IMPLEMENTED",
                  "Portal form-fill adapter not yet wired (see README roadmap). "
                  "Open the job link and apply with the attached tailored resume.",
                  application["job_url"])

def process_queue() -> dict:
    processed = []
    for a in db.applications.all():
        if a["status"] != "QUEUED":
            continue
        user = db.users.get(a["user_email"]) or {}
        links = db.user_company.query(user_email=a["user_email"], employer=a["employer"])
        try:
            attempt_apply(a, user, links[0] if links else None)
            a["status"] = "APPLIED"
        except Blocked as b:
            a["status"] = "PARKED"
            a["parked_context"] = b.context
        except Exception as e:
            a["status"] = "FAILED"
            a["parked_context"] = {"reason": "ERROR", "needed": str(e)}
        a["updated_at"] = now()
        a.setdefault("history", []).append({"at": now(), "to": a["status"], "note": "apply worker"})
        db.applications.put(a["id"], a)
        processed.append({"id": a["id"], "status": a["status"]})
    return {"processed": processed}

if __name__ == "__main__":
    print(process_queue())
