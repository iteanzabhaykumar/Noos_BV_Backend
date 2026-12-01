#!/bin/bash
# ==============================================================
# rollback.sh — Restore the previous stable Docker image
# Called by: healthcheck.sh (auto) OR manual GitHub Actions
#            rollback workflow
#
# Usage:
#   rollback.sh           — interactive / manual
#   rollback.sh auto      — called by healthcheck on failure
#
# Environment variables expected when pulling from ECR:
#   AWS_REGION, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY
# ==============================================================
set -euo pipefail

MODE="${1:-manual}"
APP_DIR="/opt/noos-bv-backend"
BACKUP_DIR="${APP_DIR}/backups"
CONTAINER_NAME="noos-bv-backend"
APP_PORT="8040"
ENV_FILE="${APP_DIR}/app/.env"
LOG_DIR="${APP_DIR}/logs"

echo ""
echo "╔══════════════════════════════════════════════════╗"
echo "║  ROLLBACK INITIATED  (mode: ${MODE})             ║"
echo "╚══════════════════════════════════════════════════╝"

# ── Find latest backup ────────────────────────────────────────
if [ ! -f "${BACKUP_DIR}/LATEST_BACKUP" ]; then
  echo "ERROR: ${BACKUP_DIR}/LATEST_BACKUP not found."
  echo "       Cannot rollback — no backup record exists."
  exit 1
fi

LATEST_BACKUP=$(cat "${BACKUP_DIR}/LATEST_BACKUP")
IMAGE_FILE="${BACKUP_DIR}/${LATEST_BACKUP}_image.txt"

if [ ! -f "${IMAGE_FILE}" ]; then
  echo "ERROR: Backup image file not found: ${IMAGE_FILE}"
  exit 1
fi

ROLLBACK_IMAGE=$(cat "${IMAGE_FILE}" | tr -d '[:space:]')

if [ "${ROLLBACK_IMAGE}" = "none" ] || [ -z "${ROLLBACK_IMAGE}" ]; then
  echo "ERROR: Backup contains 'none' — no previous image to rollback to."
  echo "       This was likely the first deployment."
  exit 1
fi

echo "► Rolling back to image: ${ROLLBACK_IMAGE}"

# ── Authenticate with ECR ─────────────────────────────────────
ECR_REGISTRY=$(echo "${ROLLBACK_IMAGE}" | cut -d'/' -f1)
echo "► Authenticating with ECR: ${ECR_REGISTRY}"
aws ecr get-login-password --region "${AWS_REGION}" \
  | docker login --username AWS --password-stdin "${ECR_REGISTRY}"

# ── Pull rollback image ───────────────────────────────────────
echo "► Pulling rollback image..."
docker pull "${ROLLBACK_IMAGE}"

# ── Stop current (failed) container ──────────────────────────
echo "► Stopping current container..."
docker stop "${CONTAINER_NAME}" 2>/dev/null || true
docker rm -f "${CONTAINER_NAME}" 2>/dev/null || true

# ── Restore .env from backup (if available) ───────────────────
ENV_BACKUP="${BACKUP_DIR}/${LATEST_BACKUP}_env.bak"
if [ -f "${ENV_BACKUP}" ] && [ "${MODE}" = "auto" ]; then
  echo "► Restoring .env from backup..."
  cp "${ENV_BACKUP}" "${ENV_FILE}"
fi

# ── Start rollback container ──────────────────────────────────
mkdir -p "${LOG_DIR}"
echo "► Starting rollback container..."
docker run -d \
  --name "${CONTAINER_NAME}" \
  --restart unless-stopped \
  -p "${APP_PORT}:${APP_PORT}" \
  --env-file "${ENV_FILE}" \
  -e ROLLBACK="true" \
  -e ROLLBACK_MODE="${MODE}" \
  -v "${LOG_DIR}:/app/logs" \
  "${ROLLBACK_IMAGE}"

echo "► Container started. Verifying health..."
sleep 8

# ── Verify rollback health ────────────────────────────────────
HEALTH_URL="http://localhost:${APP_PORT}/health"
HTTP_STATUS=$(curl -s -o /dev/null -w "%{http_code}" --max-time 10 "${HEALTH_URL}" 2>/dev/null || echo "000")

if [ "${HTTP_STATUS}" = "200" ]; then
  echo ""
  echo "╔══════════════════════════════════════════════════╗"
  echo "║  ROLLBACK SUCCESSFUL                             ║"
  echo "║  Running: ${ROLLBACK_IMAGE}"
  echo "╚══════════════════════════════════════════════════╝"
else
  echo ""
  echo "CRITICAL: Rollback container health check also failed (HTTP ${HTTP_STATUS})."
  echo "          Manual intervention required."
  docker logs --tail 80 "${CONTAINER_NAME}" 2>/dev/null || true
  exit 1
fi
