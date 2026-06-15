#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# setup_gcp.sh — One-time GCP infrastructure setup for Job Hunter.
#
# Provisions everything cloudbuild.yaml expects:
#   - Required APIs
#   - Artifact Registry repo
#   - Runtime service account + IAM (Cloud SQL, GCS, Vertex AI, Secret Manager)
#   - Secrets (DB password, app secret key)
#   - Cloud Build service account permissions (deploy to Cloud Run, act-as runtime SA)
#   - Cloud Scheduler job that triggers the poller Cloud Run Job every 30 min
#
# Run once:  bash deploy/setup_gcp.sh
# Idempotent: safe to re-run; existing resources are skipped.
# ---------------------------------------------------------------------------
set -euo pipefail

# ── Config (edit if your project differs) ──────────────────────────────────
PROJECT_ID="${PROJECT_ID:-neon-glyph-444412-d5}"
REGION="${REGION:-us-central1}"
REPO="${REPO:-jobhunter}"
SQL_INSTANCE="${SQL_INSTANCE:-neon-glyph-444412-d5:us-central1:agentme-sql}"
GCS_BUCKET="${GCS_BUCKET:-jobhunter}"
RUNTIME_SA_NAME="jobhunter-run"
RUNTIME_SA="${RUNTIME_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
POLLER_JOB="jobhunter-poller"
SCHED_JOB="jobhunter-poller-trigger"
SCHED_CRON="${SCHED_CRON:-*/30 * * * *}"   # every 30 minutes

echo "==> Project: ${PROJECT_ID} | Region: ${REGION}"
gcloud config set project "${PROJECT_ID}" >/dev/null

PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')"
CLOUDBUILD_SA="${PROJECT_NUMBER}@cloudbuild.gserviceaccount.com"

# ── 1. Enable APIs ─────────────────────────────────────────────────────────
echo "==> Enabling required APIs"
gcloud services enable \
  cloudbuild.googleapis.com \
  run.googleapis.com \
  artifactregistry.googleapis.com \
  sqladmin.googleapis.com \
  secretmanager.googleapis.com \
  cloudscheduler.googleapis.com \
  aiplatform.googleapis.com \
  storage.googleapis.com

# ── 2. Artifact Registry repo ──────────────────────────────────────────────
echo "==> Artifact Registry repo: ${REPO}"
if ! gcloud artifacts repositories describe "${REPO}" --location="${REGION}" >/dev/null 2>&1; then
  gcloud artifacts repositories create "${REPO}" \
    --repository-format=docker \
    --location="${REGION}" \
    --description="Job Hunter container images"
else
  echo "    already exists, skipping"
fi

# ── 3. Runtime service account ─────────────────────────────────────────────
echo "==> Runtime service account: ${RUNTIME_SA}"
if ! gcloud iam service-accounts describe "${RUNTIME_SA}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${RUNTIME_SA_NAME}" \
    --display-name="Job Hunter Cloud Run runtime"
else
  echo "    already exists, skipping"
fi

echo "==> Granting runtime SA roles (Cloud SQL, GCS, Vertex AI, Secret Manager)"
for ROLE in \
  roles/cloudsql.client \
  roles/aiplatform.user \
  roles/secretmanager.secretAccessor \
  roles/storage.objectAdmin; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${RUNTIME_SA}" \
    --role="${ROLE}" \
    --condition=None >/dev/null
done

# Scope GCS access to the resumes bucket (objectAdmin already granted project-wide above;
# this is harmless and explicit if you prefer bucket-scoped instead).
gsutil iam ch "serviceAccount:${RUNTIME_SA}:roles/storage.objectAdmin" "gs://${GCS_BUCKET}" || true

# ── 4. Secrets ─────────────────────────────────────────────────────────────
echo "==> Secrets in Secret Manager"
create_secret() {
  local NAME="$1" PROMPT="$2"
  if gcloud secrets describe "${NAME}" >/dev/null 2>&1; then
    echo "    secret ${NAME} already exists, skipping"
  else
    echo "    creating secret ${NAME}"
    read -rs -p "      ${PROMPT}: " VALUE; echo
    printf '%s' "${VALUE}" | gcloud secrets create "${NAME}" --data-file=- --replication-policy=automatic
  fi
}
create_secret "jobhunter-db-password" "Enter Cloud SQL postgres password"
create_secret "jobhunter-secret-key"  "Enter app SECRET_KEY (random string)"

# ── 5. Cloud Build SA permissions (deploy + impersonate runtime SA) ────────
echo "==> Cloud Build SA permissions: ${CLOUDBUILD_SA}"
for ROLE in \
  roles/run.admin \
  roles/artifactregistry.writer \
  roles/iam.serviceAccountUser; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${CLOUDBUILD_SA}" \
    --role="${ROLE}" \
    --condition=None >/dev/null
done

echo
echo "==> Base infra ready. Now run the first build to create images + services:"
echo "    gcloud builds submit --config cloudbuild.yaml --substitutions=_REGION=${REGION}"
echo
echo "==> After the first successful build, create the Cloud Scheduler trigger:"
cat <<EOF

  gcloud scheduler jobs create http ${SCHED_JOB} \\
    --location=${REGION} \\
    --schedule="${SCHED_CRON}" \\
    --uri="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT_ID}/jobs/${POLLER_JOB}:run" \\
    --http-method=POST \\
    --oauth-service-account-email="${RUNTIME_SA}"

  # Allow the runtime SA to invoke the Cloud Run Job:
  gcloud run jobs add-iam-policy-binding ${POLLER_JOB} \\
    --region=${REGION} \\
    --member="serviceAccount:${RUNTIME_SA}" \\
    --role="roles/run.invoker"

EOF
echo "==> Done."
