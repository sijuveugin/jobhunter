# Cloud Setup — Job Hunter on GCP

Deploy two runtimes to **Cloud Run**:

| Deployable | Runtime | How it runs |
|---|---|---|
| **Web** (FastAPI + frontend) | Cloud Run **service** | Always-on HTTP, `:8080` |
| **Poller** (ATS polling + matching) | Cloud Run **job** | One-shot cycle, triggered by **Cloud Scheduler** every 30 min |

Why a Job (not a service) for the poller: it does periodic work and exits — no need to
pay for an always-on container, and Cloud Scheduler gives reliable cron triggering.

```
Cloud Scheduler ──(every 30m, POST :run)──▶ Cloud Run Job: jobhunter-poller ──▶ Cloud SQL + GCS
Users ──▶ Cloud Run Service: jobhunter-web ──▶ Cloud SQL + GCS + Vertex AI
```

---

## 0. Project facts (defaults baked into the configs)

| Setting | Value |
|---|---|
| Project | `neon-glyph-444412-d5` |
| Region | `us-central1` |
| Artifact Registry repo | `jobhunter` |
| Cloud SQL instance | `neon-glyph-444412-d5:us-central1:agentme-sql` |
| GCS bucket | `jobhunter` |
| Runtime service account | `jobhunter-run@neon-glyph-444412-d5.iam.gserviceaccount.com` |
| Web service | `jobhunter-web` |
| Poller job | `jobhunter-poller` |

Override any of these via `--substitutions` (Cloud Build) or env vars (setup script).

---

## 1. One-time infrastructure setup

This provisions APIs, Artifact Registry, the runtime service account + IAM, secrets, and
Cloud Build permissions. It is **idempotent** — safe to re-run.

```bash
bash deploy/setup_gcp.sh
```

You will be prompted to enter two secret values (stored in Secret Manager):

- `jobhunter-db-password` — the Cloud SQL `postgres` password
- `jobhunter-secret-key` — a long random string for app session signing

### Apply the database schema (first time)

```bash
# via Cloud SQL Auth Proxy on your machine
cloud-sql-proxy neon-glyph-444412-d5:us-central1:agentme-sql --port 5432 &

psql "host=127.0.0.1 port=5432 dbname=jobhunterdb user=postgres" -f deploy/setup_db.sql
psql "host=127.0.0.1 port=5432 dbname=jobhunterdb user=postgres" -f deploy/add_unique_constraints.sql
psql "host=127.0.0.1 port=5432 dbname=jobhunterdb user=postgres" -f deploy/add_phase_workflow.sql
```

---

## 2. Deploy via Cloud Build (recommended)

[cloudbuild.yaml](cloudbuild.yaml) builds both images, pushes them to Artifact Registry,
deploys the **web service**, and creates/updates the **poller job** — in one command:

```bash
gcloud builds submit --config cloudbuild.yaml \
  --substitutions=_REGION=us-central1
```

What it does, step by step:

1. `build-web` / `build-poller` — build both Docker images
2. `push-web` / `push-poller` — push to `us-central1-docker.pkg.dev/.../jobhunter/*`
3. `deploy-web` — `gcloud run deploy jobhunter-web` (Cloud SQL attached, secrets wired)
4. `deploy-poller` — create or update `jobhunter-poller` Cloud Run Job with `RUN_MODE=once`

Re-deploy after code changes: just run the same command again.

### Wire the scheduler (first time only, after the first build)

The job exists after the first build; now trigger it every 30 minutes:

```bash
gcloud run jobs add-iam-policy-binding jobhunter-poller \
  --region=us-central1 \
  --member="serviceAccount:jobhunter-run@neon-glyph-444412-d5.iam.gserviceaccount.com" \
  --role="roles/run.invoker"

gcloud scheduler jobs create http jobhunter-poller-trigger \
  --location=us-central1 \
  --schedule="*/30 * * * *" \
  --uri="https://us-central1-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/neon-glyph-444412-d5/jobs/jobhunter-poller:run" \
  --http-method=POST \
  --oauth-service-account-email="jobhunter-run@neon-glyph-444412-d5.iam.gserviceaccount.com"
```

---

## 3. Deploy via raw `gcloud` (manual, no Cloud Build)

Useful for understanding each piece or deploying without Cloud Build.

### 3a. Build & push images

> **Apple Silicon / ARM Macs:** Cloud Run runs on **amd64**. A plain `docker build`
> on an M-series Mac produces an **arm64** image that fails at startup with
> `exec format error`. Always build with `--platform linux/amd64` (use `buildx`),
> or just use the Cloud Build path in section 2 (its workers are amd64).

```bash
PROJECT_ID=neon-glyph-444412-d5
REGION=us-central1
AR=us-central1-docker.pkg.dev/$PROJECT_ID/jobhunter

# authenticate Docker to Artifact Registry
gcloud auth configure-docker $REGION-docker.pkg.dev

# web (amd64)
docker buildx build --platform linux/amd64 -f deploy/Dockerfile.web   -t $AR/web:latest --push .

# poller (amd64)
docker buildx build --platform linux/amd64 -f deploy/Dockerfile.poller -t $AR/poller:latest --push .
```

> Or let Google build them (amd64, no local Docker): `gcloud builds submit --tag $AR/web:latest .`

### 3b. Deploy the web service

```bash
SQL=neon-glyph-444412-d5:us-central1:agentme-sql
SA=jobhunter-run@neon-glyph-444412-d5.iam.gserviceaccount.com

gcloud run deploy jobhunter-web \
  --image=$AR/web:latest \
  --region=$REGION --platform=managed \
  --service-account=$SA \
  --add-cloudsql-instances=$SQL \
  --allow-unauthenticated \
  --port=8080 --cpu=1 --memory=512Mi \
  --min-instances=0 --max-instances=4 \
  --set-env-vars=DEV_MODE=0,DB_INSTANCE_CONNECTION_NAME=$SQL,DB_NAME=jobhunterdb,DB_USER=postgres,GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=$REGION,GCS_BUCKET=jobhunter,GENAI_USE_VERTEXAI=TRUE,GEMINI_MODEL=gemini-2.5-flash \
  --set-secrets=DB_PASSWORD=jobhunter-db-password:latest,SECRET_KEY=jobhunter-secret-key:latest
```

Grab the URL:

```bash
gcloud run services describe jobhunter-web --region=$REGION --format='value(status.url)'
```

### 3c. Create the poller job

> If the job already exists (e.g. from a prior attempt or a Cloud Build run),
> swap `jobs create` for `jobs update` — the flags are identical.

```bash
gcloud run jobs create jobhunter-poller \
  --image=$AR/poller:latest \
  --region=$REGION \
  --service-account=$SA \
  --set-cloudsql-instances=$SQL \
  --cpu=1 --memory=1Gi --task-timeout=3600s --max-retries=1 \
  --set-env-vars=RUN_MODE=once,DEV_MODE=0,DB_INSTANCE_CONNECTION_NAME=$SQL,DB_NAME=jobhunterdb,DB_USER=postgres,GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=$REGION,GCS_BUCKET=jobhunter,GENAI_USE_VERTEXAI=TRUE,GEMINI_MODEL=gemini-2.5-flash \
  --set-secrets=DB_PASSWORD=jobhunter-db-password:latest,SECRET_KEY=jobhunter-secret-key:latest
```

Run it once on demand to verify:

```bash
gcloud run jobs execute jobhunter-poller --region=$REGION --wait
```

Then attach the scheduler (see step 2 "Wire the scheduler").

---

## 4. Verify the deployment

```bash
# web health
curl "$(gcloud run services describe jobhunter-web --region=us-central1 --format='value(status.url)')/api/health"
# {"ok": true, "dev_mode": false, "gcs": true, "llm": true}

# poller logs (last execution)
gcloud run jobs executions list --job=jobhunter-poller --region=us-central1
gcloud logging read 'resource.type=cloud_run_job AND resource.labels.job_name=jobhunter-poller' --limit=50

# scheduler status
gcloud scheduler jobs describe jobhunter-poller-trigger --location=us-central1
```

---

## 5. Updating / day-2 operations

| Task | Command |
|---|---|
| Redeploy everything | `gcloud builds submit --config cloudbuild.yaml` |
| Run poller now | `gcloud run jobs execute jobhunter-poller --region=us-central1` |
| Change poll frequency | `gcloud scheduler jobs update http jobhunter-poller-trigger --location=us-central1 --schedule="*/15 * * * *"` |
| Pause polling | `gcloud scheduler jobs pause jobhunter-poller-trigger --location=us-central1` |
| Rotate a secret | `printf 'NEW' \| gcloud secrets versions add jobhunter-db-password --data-file=-` then redeploy |
| Roll back web | `gcloud run services update-traffic jobhunter-web --region=us-central1 --to-revisions=REVISION=100` |

---

## 6. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `exec format error` / container won't start | Built an **arm64** image on Apple Silicon — rebuild with `docker buildx build --platform linux/amd64 ... --push`, or use Cloud Build (section 2) |
| `Job [...] already exists` | Use `gcloud run jobs update` instead of `create` (same flags) |
| `Out-of-memory event detected` | Poller needs more RAM — `gcloud run jobs update jobhunter-poller --region=us-central1 --memory=1Gi` (or 2Gi) |
| Build fails on push | Cloud Build SA missing `artifactregistry.writer` — re-run `deploy/setup_gcp.sh` |
| Deploy fails "iam.serviceAccountUser" | Cloud Build SA must have `act-as` on the runtime SA — re-run setup script |
| Web 500, DB connection | Confirm `--add-cloudsql-instances` matches `DB_INSTANCE_CONNECTION_NAME` |
| `could not access secret` | Runtime SA needs `roles/secretmanager.secretAccessor` (setup script grants it) |
| Vertex AI 403 | Runtime SA needs `roles/aiplatform.user`; ensure `GENAI_USE_VERTEXAI=TRUE` |
| Scheduler 403 invoking job | Add `roles/run.invoker` to the runtime SA on the job (step 2) |
| GCS write denied | Runtime SA needs `roles/storage.objectAdmin` on `gs://jobhunter` |

---

## 7. Security notes

- **No secrets in images or env.yaml.** `DB_PASSWORD` and `SECRET_KEY` come from Secret
  Manager and are injected at runtime via `--set-secrets`.
- Cloud SQL is reached over the built-in Cloud Run socket (`--add-cloudsql-instances`),
  not a public IP.
- The runtime service account follows least privilege: Cloud SQL client, GCS object
  admin (resumes bucket), Vertex AI user, Secret accessor — nothing more.
- `.dockerignore` keeps `.env`, `secret/`, local `backend/data/`, and credentials out of
  the build context.
