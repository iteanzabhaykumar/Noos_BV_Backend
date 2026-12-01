#!/bin/bash
# ==============================================================
# deploy.sh — Pull image from ECR and restart the container
# Called by: GitHub Actions CI/CD pipeline via SSH
#
# Usage: deploy.sh <image_uri> <app_version> <commit_sha>
#
# Environment variables expected (injected by CI/CD):
#   AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_REGION
# ==============================================================
set -euo pipefail

# ── Arguments ─────────────────────────────────────────────────
IMAGE_URI="${1:?ERROR: IMAGE_URI is required}"
APP_VERSION="${2:?ERROR: APP_VERSION is required}"
COMMIT_SHA="${3:?ERROR: COMMIT_SHA is required}"

# ── Config ────────────────────────────────────────────────────
CONTAINER_NAME="noos-bv-backend"
APP_PORT="8040"
APP_DIR="/opt/noos-bv-backend"
ENV_FILE="${APP_DIR}/app/.env"
LOG_DIR="${APP_DIR}/logs"
SCRIPT_DIR="${APP_DIR}/scripts"

# ECR registry = everything before the first '/'
ECR_REGISTRY=$(echo "$IMAGE_URI" | cut -d'/' -f1)

# ── Step 1: Login to ECR ──────────────────────────────────────
echo "► Authenticating with ECR: ${ECR_REGISTRY}"
aws ecr get-login-password --region "${AWS_REGION}" \
  | docker login --username AWS --password-stdin "${ECR_REGISTRY}"

# ── Step 2: Pull the new image ────────────────────────────────
echo "► Pulling image: ${IMAGE_URI}"
docker pull "${IMAGE_URI}"

# ── Step 3: Gracefully stop existing container ────────────────
echo "► Stopping container: ${CONTAINER_NAME}"
if docker ps -q --filter "name=^/${CONTAINER_NAME}$" | grep -q .; then
  docker stop "${CONTAINER_NAME}" || true
fi
docker rm -f "${CONTAINER_NAME}" 2>/dev/null || true

# ── Step 4: Ensure log directory exists ───────────────────────
mkdir -p "${LOG_DIR}"

# ── Step 5: Start new container ───────────────────────────────
echo "► Starting container v${APP_VERSION} (${COMMIT_SHA})"
docker run -d \
  --name "${CONTAINER_NAME}" \
  --restart unless-stopped \
  -p "${APP_PORT}:${APP_PORT}" \
  --env-file "${ENV_FILE}" \
  -e APP_VERSION="${APP_VERSION}" \
  -e COMMIT_SHA="${COMMIT_SHA}" \
  -v "${LOG_DIR}:/app/logs" \
  "${IMAGE_URI}"

echo "► Container started. Waiting for readiness..."
sleep 5

# ── Step 6: Health check (auto-rollback on failure) ───────────
"${SCRIPT_DIR}/healthcheck.sh"

# ── Step 7: Prune old images (keep storage clean) ─────────────
echo "► Pruning dangling Docker images"
docker image prune -f || true

echo ""
echo "╔══════════════════════════════════════════════════╗"
echo "║  DEPLOYMENT COMPLETE                             ║"
echo "║  Version : ${APP_VERSION}"
echo "║  Commit  : ${COMMIT_SHA}"
echo "║  Image   : ${IMAGE_URI}"
echo "╚══════════════════════════════════════════════════╝"
