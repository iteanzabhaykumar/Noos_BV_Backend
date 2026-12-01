#!/bin/bash
# ==============================================================
# backup.sh — Snapshot running deployment state before an update
# Called by: GitHub Actions CI/CD pipeline (pre-deploy step)
#
# What is backed up:
#   1. Docker image reference of the running container
#   2. .env file (encrypted at rest in S3 via SSE-S3)
#   3. Manifest JSON with metadata
#
# Storage:
#   Local  : /opt/noos-bv-backend/backups/  (last 10 kept)
#   Remote : s3://<S3_BACKUP_BUCKET>/noos-bv-backend/backups/
#
# Environment variables expected:
#   AWS_REGION, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY
#   S3_BACKUP_BUCKET
# ==============================================================
set -euo pipefail

APP_DIR="/opt/noos-bv-backend"
BACKUP_DIR="${APP_DIR}/backups"
CONTAINER_NAME="noos-bv-backend"
ENV_FILE="${APP_DIR}/app/.env"
S3_BUCKET="${S3_BACKUP_BUCKET:-}"
S3_PREFIX="noos-bv-backend/backups"
TIMESTAMP=$(date -u +%Y%m%d_%H%M%SZ)
BACKUP_SLUG="backup_${TIMESTAMP}"

mkdir -p "${BACKUP_DIR}"

# ── Capture current image reference ───────────────────────────
CURRENT_IMAGE=""
if docker ps -q --filter "name=^/${CONTAINER_NAME}$" | grep -q .; then
  CURRENT_IMAGE=$(docker inspect --format='{{.Config.Image}}' "${CONTAINER_NAME}" 2>/dev/null || echo "")
fi

if [ -z "${CURRENT_IMAGE}" ]; then
  echo "► No running container found — skipping image backup (first deploy?)."
  CURRENT_IMAGE="none"
fi

# ── Write image reference file ────────────────────────────────
IMAGE_FILE="${BACKUP_DIR}/${BACKUP_SLUG}_image.txt"
echo "${CURRENT_IMAGE}" > "${IMAGE_FILE}"
echo "► Backed up image reference: ${CURRENT_IMAGE}"

# ── Write .env backup (if it exists) ─────────────────────────
ENV_BACKUP=""
if [ -f "${ENV_FILE}" ]; then
  ENV_BACKUP="${BACKUP_DIR}/${BACKUP_SLUG}_env.bak"
  cp "${ENV_FILE}" "${ENV_BACKUP}"
  echo "► Backed up .env file"
fi

# ── Write manifest JSON ───────────────────────────────────────
MANIFEST_FILE="${BACKUP_DIR}/${BACKUP_SLUG}_manifest.json"
cat > "${MANIFEST_FILE}" <<EOF
{
  "backup_id":   "${BACKUP_SLUG}",
  "timestamp":   "${TIMESTAMP}",
  "image":       "${CURRENT_IMAGE}",
  "hostname":    "$(hostname -s)",
  "app_dir":     "${APP_DIR}",
  "has_env":     $([ -n "${ENV_BACKUP}" ] && echo "true" || echo "false")
}
EOF

# ── Upload to S3 ──────────────────────────────────────────────
if [ -n "${S3_BUCKET}" ]; then
  echo "► Uploading backup to s3://${S3_BUCKET}/${S3_PREFIX}/${BACKUP_SLUG}/"

  aws s3 cp "${IMAGE_FILE}" \
    "s3://${S3_BUCKET}/${S3_PREFIX}/${BACKUP_SLUG}/image.txt" \
    --sse AES256 --quiet

  aws s3 cp "${MANIFEST_FILE}" \
    "s3://${S3_BUCKET}/${S3_PREFIX}/${BACKUP_SLUG}/manifest.json" \
    --sse AES256 --quiet

  if [ -n "${ENV_BACKUP}" ]; then
    aws s3 cp "${ENV_BACKUP}" \
      "s3://${S3_BUCKET}/${S3_PREFIX}/${BACKUP_SLUG}/env.bak" \
      --sse AES256 --quiet
  fi

  echo "► S3 upload complete."
else
  echo "► S3_BACKUP_BUCKET not set — skipping S3 upload."
fi

# ── Record latest backup pointer ─────────────────────────────
echo "${BACKUP_SLUG}" > "${BACKUP_DIR}/LATEST_BACKUP"

# ── Rotate local backups (keep newest 10) ─────────────────────
echo "► Rotating old local backups (keeping last 10)..."
ls -t "${BACKUP_DIR}"/*_image.txt 2>/dev/null \
  | tail -n +11 \
  | while read -r old_image; do
      base=$(basename "${old_image}" _image.txt)
      rm -f "${BACKUP_DIR}/${base}"_* 2>/dev/null || true
      echo "  Removed: ${base}"
    done

echo ""
echo "╔══════════════════════════════════════════════════╗"
echo "║  BACKUP COMPLETE: ${BACKUP_SLUG}"
echo "╚══════════════════════════════════════════════════╝"
