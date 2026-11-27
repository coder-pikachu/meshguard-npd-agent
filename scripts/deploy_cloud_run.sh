#!/usr/bin/env bash
# ==============================================================================
# MeshGuard NPD — Google Cloud Run Build & IAM-Authenticated Deployment Script
# Builds the hardened multi-stage container (with all 9 pre-fetched STL assets)
# via Cloud Build, pushes to Artifact Registry, and deploys to Cloud Run Gen2
# with strict IAM authentication (`--no-allow-unauthenticated`).
# ==============================================================================
set -euo pipefail

# Non-Interactive Automation Mode
export CLOUDSDK_CORE_DISABLE_PROMPTS=1

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

if ! command -v gcloud >/dev/null 2>&1; then
  for sdk_bin in "${HOME}/Developer/downloads/google-cloud-sdk/bin" "${HOME}/google-cloud-sdk/bin" "/opt/homebrew/share/google-cloud-sdk/bin"; do
    if [[ -x "${sdk_bin}/gcloud" ]]; then
      export PATH="${sdk_bin}:${PATH}"
      break
    fi
  done
fi

PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-$(gcloud config get-value project 2>/dev/null || true)}"
if [[ -z "${PROJECT_ID}" || "${PROJECT_ID}" == "(unset)" ]]; then
  echo "[ERROR] No Google Cloud project ID configured. Set GOOGLE_CLOUD_PROJECT or run 'gcloud config set project <PROJECT_ID>'." >&2
  exit 1
fi
REGION="${CLOUD_RUN_REGION:-us-central1}"
VERTEX_LOCATION="${GOOGLE_CLOUD_LOCATION:-global}"
SERVICE_NAME="${CLOUD_RUN_SERVICE:-meshguard-npd-studio}"
AR_REPO="${AR_REPO:-meshguard-repo}"
IMAGE_TAG="${IMAGE_TAG:-$(git -C "${REPO_ROOT}" rev-parse --short HEAD 2>/dev/null || echo dev)-$(date +%Y%m%d-%H%M%S)}"
IMAGE_URI="${REGION}-docker.pkg.dev/${PROJECT_ID}/${AR_REPO}/${SERVICE_NAME}:${IMAGE_TAG}"

echo "=============================================================================="
echo " MeshGuard NPD — Cloud Run Deployment"
echo "------------------------------------------------------------------------------"
echo " Project ID       : ${PROJECT_ID}"
echo " Cloud Run Region : ${REGION}"
echo " Vertex Location  : ${VERTEX_LOCATION}"
echo " Service Name     : ${SERVICE_NAME}"
echo " Image URI        : ${IMAGE_URI}"
echo "=============================================================================="

ACTIVE_ACCOUNT="$(gcloud auth list --filter=status:ACTIVE --format="value(account)" | head -n 1 || true)"
if [[ -z "${ACTIVE_ACCOUNT}" ]]; then
  echo "[ERROR] No active gcloud account detected. Run 'gcloud auth login' first." >&2
  exit 1
fi
echo "[1/5] Authenticated as: ${ACTIVE_ACCOUNT}"

STL_COUNT="$(find "${REPO_ROOT}/assets" -maxdepth 1 -name '*.stl' 2>/dev/null | wc -l | tr -d ' ')"
echo "[INFO] Detected ${STL_COUNT} STL asset(s) in ${REPO_ROOT}/assets to bake into container image."

echo "[2/5] Ensuring required Google Cloud APIs are enabled..."
gcloud services enable \
  run.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  aiplatform.googleapis.com \
  cloudtrace.googleapis.com \
  dlp.googleapis.com \
  monitoring.googleapis.com \
  --project="${PROJECT_ID}"

echo "[3/5] Ensuring Artifact Registry Docker repository '${AR_REPO}' & least-privilege IAM exist..."
if ! gcloud artifacts repositories describe "${AR_REPO}" \
  --project="${PROJECT_ID}" \
  --location="${REGION}" >/dev/null 2>&1; then
  gcloud artifacts repositories create "${AR_REPO}" \
    --project="${PROJECT_ID}" \
    --location="${REGION}" \
    --repository-format=docker \
    --description="MeshGuard NPD 3D Generative Studio & Google ADK container images"
else
  echo "      Artifact Registry repository '${AR_REPO}' already exists."
fi

PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format="value(projectNumber)")"
CB_DEFAULT_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"
RUNTIME_SA_NAME="${RUNTIME_SA_NAME:-meshguard-studio-sa}"
RUNTIME_SA_EMAIL="${RUNTIME_SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"

if ! gcloud iam service-accounts describe "${RUNTIME_SA_EMAIL}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${RUNTIME_SA_NAME}" \
    --project="${PROJECT_ID}" \
    --display-name="MeshGuard NPD Studio Cloud Run Runtime SA"
fi

# Grant least-privilege runtime roles to dedicated Cloud Run service account
for role in \
  roles/aiplatform.user \
  roles/cloudtrace.agent \
  roles/logging.logWriter \
  roles/dlp.user \
  roles/monitoring.metricWriter; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
    --role="${role}" \
    --condition=None \
    --quiet >/dev/null
done

# Ensure Cloud Build default builder account can read staged source tarballs and push to AR
for cb_role in roles/cloudbuild.builds.builder roles/storage.objectViewer roles/logging.logWriter roles/artifactregistry.writer; do
  gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
    --member="serviceAccount:${CB_DEFAULT_SA}" \
    --role="${cb_role}" \
    --condition=None \
    --quiet >/dev/null
done

echo "[4/5] Building & pushing container image via Cloud Build (--ignore-file=.dockerignore)..."
gcloud builds submit \
  --project="${PROJECT_ID}" \
  --ignore-file="${REPO_ROOT}/.dockerignore" \
  --tag="${IMAGE_URI}" \
  "${REPO_ROOT}"

STORE_BUCKET="${STORE_BUCKET:-${PROJECT_ID}-meshguard-store}"
if ! gcloud storage buckets describe "gs://${STORE_BUCKET}" --project="${PROJECT_ID}" >/dev/null 2>&1; then
  gcloud storage buckets create "gs://${STORE_BUCKET}" \
    --project="${PROJECT_ID}" \
    --location="${REGION}" \
    --uniform-bucket-level-access
fi
gcloud storage buckets add-iam-policy-binding "gs://${STORE_BUCKET}" \
  --member="serviceAccount:${RUNTIME_SA_EMAIL}" \
  --role="roles/storage.objectUser" \
  --quiet >/dev/null

# Active SQLite WAL files stay on local tmpfs (`/tmp/meshguard_outputs`) rather than the
# GCS FUSE mount to avoid distributed POSIX file-locking quirks. Keep `--max-instances=1
# --session-affinity --no-cpu-throttling` for SQLite to prevent split-brain and keep async
# memory consolidation alive after SSE closes. For multi-instance horizontal scaling, set
# `MESHGUARD_SESSION_DB_URL` to a Cloud SQL PostgreSQL `postgresql+asyncpg://...` URI.
SESSION_DB_URL="${MESHGUARD_SESSION_DB_URL:-sqlite+aiosqlite:////tmp/meshguard_outputs/meshguard_sessions.db}"
if [[ "${SESSION_DB_URL}" == sqlite* ]]; then
  MAX_INSTANCES="1"
else
  MAX_INSTANCES="${CLOUD_RUN_MAX_INSTANCES:-5}"
fi

echo "[5/5] Deploying '${SERVICE_NAME}' to Cloud Run (--no-allow-unauthenticated + persistent GCS STL store)..."
ENV_VARS="GOOGLE_GENAI_USE_VERTEXAI=TRUE"
ENV_VARS+=",GOOGLE_CLOUD_PROJECT=${PROJECT_ID}"
ENV_VARS+=",GOOGLE_CLOUD_LOCATION=${VERTEX_LOCATION}"
ENV_VARS+=",MESHGUARD_MEMORY_BANK_LOCATION=${REGION}"
ENV_VARS+=",MESHGUARD_MODEL_FAST=gemini-4-hydrogen"
ENV_VARS+=",MESHGUARD_THINKING_LEVEL_FAST=MEDIUM"
ENV_VARS+=",MESHGUARD_MODEL_VISION=gemini-4-hydrogen"
ENV_VARS+=",MESHGUARD_THINKING_LEVEL_VISION=LOW"
ENV_VARS+=",MESHGUARD_MODEL_REASONING=gemini-4-neon"
ENV_VARS+=",MESHGUARD_THINKING_LEVEL_REASONING=MEDIUM"
ENV_VARS+=",MESHGUARD_OTEL_EXPORT_CLOUD_TRACE=true"
ENV_VARS+=",MESHGUARD_ENABLE_CLOUD_DLP=true"
ENV_VARS+=",MESHGUARD_ARTIFACTS_BUCKET=${STORE_BUCKET}"
ENV_VARS+=",MESHGUARD_REPO_ROOT=/app"
ENV_VARS+=",MESHGUARD_ASSETS_DIR=/app/assets"
ENV_VARS+=",MESHGUARD_UPLOADS_DIR=/mnt/meshguard_store/uploads"
ENV_VARS+=",MESHGUARD_OUTPUTS_DIR=/tmp/meshguard_outputs"
ENV_VARS+=",MESHGUARD_KNOWLEDGE_DB_PATH=/tmp/meshguard_outputs/meshguard_knowledge_fabric.db"
ENV_VARS+=",MESHGUARD_SESSION_DB_URL=${SESSION_DB_URL}"

gcloud run deploy "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --platform=managed \
  --execution-environment=gen2 \
  --service-account="${RUNTIME_SA_EMAIL}" \
  --image="${IMAGE_URI}" \
  --no-allow-unauthenticated \
  --no-cpu-throttling \
  --session-affinity \
  --add-volume="name=meshguard-store,type=cloud-storage,bucket=${STORE_BUCKET}" \
  --add-volume-mount="volume=meshguard-store,mount-path=/mnt/meshguard_store" \
  --memory=2Gi \
  --cpu=2 \
  --timeout=300 \
  --concurrency=20 \
  --min-instances=0 \
  --max-instances="${MAX_INSTANCES}" \
  --set-env-vars="${ENV_VARS}"

SERVICE_URL="$(gcloud run services describe "${SERVICE_NAME}" \
  --project="${PROJECT_ID}" \
  --region="${REGION}" \
  --format="value(status.url)")"

echo ""
echo "=============================================================================="
echo " MeshGuard NPD Cloud Run Deployment Complete!"
echo "------------------------------------------------------------------------------"
echo " Live Cloud Run URL (IAM Protected) : ${SERVICE_URL}"
echo " Authenticated Health Check         :"
echo "   curl -fsSL -H \"Authorization: Bearer \$(gcloud auth print-identity-token)\" \"${SERVICE_URL}/list-apps\""
echo ""
echo " Open Locally via Authenticated Cloud Run Proxy (One Command):"
echo "   bash scripts/start_cloud_run_proxy.sh"
echo "=============================================================================="
