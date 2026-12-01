#!/bin/bash
# ==============================================================
# healthcheck.sh — Verify the container is serving traffic
# Called by: deploy.sh (and rollback.sh)
#
# Auto-rollback: if health fails after MAX_RETRIES, rollback.sh
# is triggered automatically.
# ==============================================================
set -euo pipefail

APP_PORT="8040"
HEALTH_URL="http://localhost:${APP_PORT}/health"
MAX_RETRIES=12
SLEEP_SECONDS=5
APP_DIR="/opt/noos-bv-backend"

echo "► Health check → ${HEALTH_URL}"
echo "  (up to $((MAX_RETRIES * SLEEP_SECONDS))s)"

for i in $(seq 1 "${MAX_RETRIES}"); do
  HTTP_STATUS=$(curl -s -o /dev/null -w "%{http_code}" \
    --max-time 5 \
    "${HEALTH_URL}" 2>/dev/null || echo "000")

  if [ "${HTTP_STATUS}" = "200" ]; then
    echo "  ✓ Health check PASSED on attempt ${i}/${MAX_RETRIES} (HTTP ${HTTP_STATUS})"
    exit 0
  fi

  echo "  ✗ Attempt ${i}/${MAX_RETRIES}: HTTP ${HTTP_STATUS} — retrying in ${SLEEP_SECONDS}s..."
  sleep "${SLEEP_SECONDS}"
done

# ── Health check failed ────────────────────────────────────────
echo ""
echo "ERROR: Health check failed after $((MAX_RETRIES * SLEEP_SECONDS))s."
echo "       Initiating automatic rollback..."
echo ""

# Print last 50 container log lines for diagnostics
docker logs --tail 50 noos-bv-backend 2>/dev/null || true

# Trigger rollback
"${APP_DIR}/scripts/rollback.sh" "auto"

exit 1
