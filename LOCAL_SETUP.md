# Local Setup — Job Hunter

Run the full app on your machine: the **Web** service (FastAPI + frontend) and the
**Poller** service (ATS polling + matching). Data lives in **Cloud SQL** (PostgreSQL),
reached locally through the **Cloud SQL Auth Proxy**.

---

## 1. Prerequisites

| Tool | Why | Install |
|---|---|---|
| Python 3.12+ | Backend runtime | `brew install python@3.12` |
| `gcloud` CLI | Auth + Cloud SQL proxy | https://cloud.google.com/sdk/docs/install |
| `cloud-sql-proxy` | Local TCP tunnel to Cloud SQL | https://cloud.google.com/sql/docs/postgres/sql-proxy |
| Docker (optional) | Run via `docker compose` | https://www.docker.com/ |

Authenticate once (needed for Cloud SQL + Vertex AI):

```bash
gcloud auth login
gcloud auth application-default login
gcloud config set project neon-glyph-444412-d5
```

---

## 2. Configuration

Defaults live in [env.yaml](env.yaml) (committed, **no secrets**). Put your secrets and
local overrides in a **`.env`** file (gitignored). `.env` overrides `env.yaml`; real
environment variables override both.

Create `.env` in the repo root:

```bash
# .env  — local secrets / overrides (never commit)
DEV_MODE=0
DB_PASSWORD=your-cloud-sql-postgres-password
SECRET_KEY=any-long-random-string
```

> Keep `DEV_MODE=0` to use Cloud SQL + GCS exactly like production.
> Set `DEV_MODE=1` only if you want the local JSON store under `backend/data/` instead.

Key values already set in [env.yaml](env.yaml):

- `DB_INSTANCE_CONNECTION_NAME: neon-glyph-444412-d5:us-central1:agentme-sql`
- `DB_HOST: 127.0.0.1` / `DB_PORT: 5432` (the proxy listens here)
- `DB_NAME: jobhunterdb`, `DB_USER: postgres`
- `GCS_BUCKET: jobhunter`, `GENAI_USE_VERTEXAI: TRUE`
- `POLL_INTERVAL_MINUTES: 30`

---

## 3. Start the Cloud SQL Auth Proxy

In its own terminal (leave it running):

```bash
cloud-sql-proxy neon-glyph-444412-d5:us-central1:agentme-sql --port 5432
```

This forwards `127.0.0.1:5432` → Cloud SQL. The app auto-detects it is **not** on Cloud
Run (no `K_SERVICE`) and connects via TCP.

### First time only — create the schema

```bash
# connect through the proxy and apply schema + migrations
psql "host=127.0.0.1 port=5432 dbname=jobhunterdb user=postgres" -f deploy/setup_db.sql
psql "host=127.0.0.1 port=5432 dbname=jobhunterdb user=postgres" -f deploy/add_unique_constraints.sql
psql "host=127.0.0.1 port=5432 dbname=jobhunterdb user=postgres" -f deploy/add_phase_workflow.sql
```

---

## 4. Install dependencies

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

---

## 5. Run the services

**Terminal A — Web UI + API:**

```bash
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload --port 8080
```

Open http://localhost:8080 → sign in → upload resume → onboard companies.

**Terminal B — Poller (loops every 30 min):**

```bash
cd backend
source .venv/bin/activate
python service/poller.py
```

The poller runs one cycle immediately, then repeats on `POLL_INTERVAL_MINUTES`.

To run a **single** cycle and exit (handy for testing):

```bash
RUN_MODE=once python service/poller.py
```

Optional demo data:

```bash
python scripts_seed_demo.py you@example.com
```

---

## 6. Run with Docker Compose (alternative)

Builds the same two images locally. Still needs the Cloud SQL proxy running on the host,
and a `.env` file present.

```bash
docker compose up --build
# web  → http://localhost:8080
# poller → background container
```

> On macOS, the containers reach the host proxy via `host.docker.internal`. If you use
> compose, set `DB_HOST=host.docker.internal` in `.env`.

---

## 7. Health check & troubleshooting

```bash
curl http://localhost:8080/api/health
# {"ok": true, "dev_mode": false, "gcs": true, "llm": true}
```

| Symptom | Fix |
|---|---|
| `connection refused :5432` | Cloud SQL proxy not running — start it (step 3) |
| `password authentication failed` | `DB_PASSWORD` in `.env` is wrong |
| `permission denied` on Vertex AI | Run `gcloud auth application-default login` |
| Poller runs once, never repeats | Ensure you did **not** set `RUN_MODE=once` |
| GCS upload errors | ADC missing the bucket role, or `GCS_BUCKET` wrong |

---

## 8. Useful commands

```bash
# verify Python syntax
python3 -m py_compile backend/service/poller.py backend/app/main.py

# verify frontend JS syntax
node -c frontend/app.js

# inspect a stored resume in GCS
gsutil cat gs://jobhunter/<user-slug>/<employer-slug>/v1.md
```
