# JobHunter — agentic job-application pipeline (ADK-ready)

One codebase, three deployables:

| Deployable | Entry point | Purpose |
|---|---|---|
| **Web** (UI + API) | `backend/app/main.py` (serves `frontend/`) | signup, profile, onboarding, approvals, pipeline |
| **Poller service** | `backend/service/poller.py` | polls every onboarded company's ATS, matches subscribers, routes applications |
| **MCP server** (optional) | `backend/mcp_server/server.py` | same ATS tools exposed to Claude/any MCP client |

## Quick start (zero setup — dev mode)

**Terminal 1 — Web UI + API:**
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8080
# optional demo data:  python scripts_seed_demo.py you@example.com
```

**Terminal 2 — Background polling service:**
```bash
cd backend
source .venv/bin/activate
python service/poller.py
# Polls every 30 minutes (set POLL_INTERVAL_MINUTES in env.yaml)
```

Open http://localhost:8080 → dev sign-in → upload resume → onboard companies → **automatic polling every 30 min**.

Dev mode uses local JSON (backend/data/) and local resume files; no GCP needed.

Or: `cp .env.example .env && docker compose up --build` (web + scheduled poller in separate container).

## How it maps to the requirements

* **Gmail signup** — Google OAuth (`app/auth.py`); set GOOGLE_CLIENT_ID/SECRET. Dev login otherwise.
* **Resume upload → suggested titles/skills/location** — `app/resume_parse.py` (pypdf + Gemini, naive fallback); all editable on Profile.
* **Work type (all selected by default) + per-type locations** — Profile §2.
* **Generic questions w/ editable defaults** — Profile §3. Demographic answers default to *decline to answer* and are **never inferred**; sponsorship/authorization must be user-verified (see Safety).
* **Onboard target companies (app-level, reused)** — Companies page → `ats/resolver.py` ladder (tier-1 slug probes → Workday root-redirect scan → careers-page sniff → optional LLM fallback) → every hypothesis verified by a live adapter call before caching in the watchlist. One-time per employer.
* **Portal sign-in at onboarding** — credentials stored as a Secret Manager *reference* (`/companies/{id}/link`); real secret write + auth-check is a marked integration point.
* **Agentic service polls ATS public APIs** — `service/poller.py`; adapters for Greenhouse, Lever, Ashby, SmartRecruiters, Workday (422→self-healing re-resolve), Eightfold. New jobs matched against every subscriber's titles/skills.
* **JD↔resume match + low-hanging suggestions + approval portal** — `agents/matching.py` (deterministic baseline + Gemini), suggestions reviewed in the job pane; per-user **bypass** flag honored.
* **≥ match threshold (default 80) / employer resume reuse** — `poller._route_new_application`: existing tailored resume short-circuits straight to ready.
* **Resume tracking in GCS** — `app/storage.py`: `resumes/{user}/{employer}/v{n}.md` + exact per-job copy `job_{id}.md`; local files in dev.
* **Wait-for-approval vs apply-directly checkbox** — Profile §4 → WAITING_APPLY_APPROVAL vs QUEUED.
* **Applications list w/ filters (date, status) + JD link + resume used** — Pipeline page; statuses: MATCHED, WAITING_RESUME_APPROVAL, RESUME_READY, WAITING_APPLY_APPROVAL, QUEUED, PARKED, APPLIED, FAILED, EXPIRED.
* **Link opens a pane with “open in external browser”** — job slide-over pane.
* **One attempt → PARKED → user resolves → requeued once** — `service/apply_worker.py` state machine (Blocked → parked_context with reason/needed/url).

## What is intentionally stubbed (the honest 20%)

1. **Browser form-fill / portal account creation** (`apply_worker.attempt_apply`) — wire Playwright per-ATS adapters here. Ship Workday + Greenhouse first; keep one-attempt-then-park; **never auto-submit** without `auto_apply`, and pause on CAPTCHA/OTP rather than defeating them.
2. **Secret Manager write + portal auth verification** (`routers/companies.link_credentials`).
3. **LLM search fallback for resolution** (`agents/resolver_agent.py`) — wire Google CSE/SerpAPI.
4. **ADK runtime** — `agents/adk_app.py` defines the LlmAgent w/ FunctionTools over the same resolver/matcher/tailor; `pip install google-adk && adk web backend/agents` for the interactive ops console.

## Production deployment (GCP)

Web → Cloud Run (Dockerfile.web). Poller → Cloud Run job + Cloud Scheduler, or the always-on Dockerfile.poller service. Firestore (`USE_FIRESTORE=1` + project), GCS bucket for resumes, Secret Manager for portal credentials, `GOOGLE_API_KEY` for Gemini. The MCP server can ride along on the web service or run separately.

## Safety & compliance notes (read before going live)

* Only public, employer-owned ATS endpoints are polled — no LinkedIn scraping.
* Tier-2 endpoints (Workday/Eightfold) are undocumented: adapters fail loud and self-heal via re-resolution; respect robots/ToS of each employer site.
* EEO/demographic answers are user-set, never inferred. Work authorization & sponsorship answers carry legal weight — the UI warns and you must verify.
* The tailor agent is instructed to **never fabricate experience**; suggestions are reframings only.
* Mass low-quality auto-applications hurt candidates. The default flow keeps a human on resume changes and final apply.
