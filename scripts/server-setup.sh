#!/bin/bash
# ==============================================================
# server-setup.sh — One-time AWS Linux server provisioning
#
# Run this ONCE on a fresh EC2 instance (Amazon Linux 2 / Ubuntu)
# before the first CI/CD deployment.
#
# What this does:
#   1. Installs Docker, AWS CLI v2, git
#   2. Creates the app directory structure
#   3. Clones the repo (for scripts)
#   4. Creates the .env placeholder
#   5. Sets up ECR login cron job (tokens expire every 12 hours)
#   6. Creates systemd service for Docker auto-restart
#
# Usage:
#   chmod +x server-setup.sh
#   sudo bash server-setup.sh <github_repo_clone_url> <aws_region> <ecr_registry>
#
# Example:
#   sudo bash server-setup.sh \
#     https://github.example.com/titan/noos-bv-backend.git \
#     ap-south-1 \
#     123456789012.dkr.ecr.ap-south-1.amazonaws.com
# ==============================================================
set -euo pipefail

REPO_URL="${1:?Usage: server-setup.sh <repo_url> <aws_region> <ecr_registry>}"
AWS_REGION="${2:?Usage: server-setup.sh <repo_url> <aws_region> <ecr_registry>}"
ECR_REGISTRY="${3:?Usage: server-setup.sh <repo_url> <aws_region> <ecr_registry>}"

APP_DIR="/opt/noos-bv-backend"
APP_USER="${SUDO_USER:-$(whoami)}"

echo "══════════════════════════════════════════════════"
echo "  Noos & BV Backend — Server Setup"
echo "══════════════════════════════════════════════════"

# ── Detect OS ─────────────────────────────────────────────────
if [ -f /etc/os-release ]; then
  . /etc/os-release
  OS="${ID}"
else
  OS="unknown"
fi

echo "► Detected OS: ${OS}"

# ── Install Docker ────────────────────────────────────────────
echo "► Installing Docker..."
if ! command -v docker &>/dev/null; then
  if [ "${OS}" = "amzn" ]; then
    yum update -y
    yum install -y docker
    systemctl enable docker
    systemctl start docker
  elif [ "${OS}" = "ubuntu" ] || [ "${OS}" = "debian" ]; then
    apt-get update -qq
    apt-get install -y ca-certificates curl gnupg lsb-release
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
      | gpg --dearmor -o /usr/share/keyrings/docker-archive-keyring.gpg
    echo "deb [arch=$(dpkg --print-architecture) \
      signed-by=/usr/share/keyrings/docker-archive-keyring.gpg] \
      https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" \
      > /etc/apt/sources.list.d/docker.list
    apt-get update -qq
    apt-get install -y docker-ce docker-ce-cli containerd.io
    systemctl enable docker
    systemctl start docker
  else
    echo "WARNING: Unknown OS. Install Docker manually."
  fi
  echo "  Docker installed."
else
  echo "  Docker already installed: $(docker --version)"
fi

# Add app user to docker group
usermod -aG docker "${APP_USER}" 2>/dev/null || true

# ── Install AWS CLI v2 ────────────────────────────────────────
echo "► Installing AWS CLI v2..."
if ! command -v aws &>/dev/null; then
  TMP_DIR=$(mktemp -d)
  curl -fsSL "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" \
    -o "${TMP_DIR}/awscliv2.zip"
  (cd "${TMP_DIR}" && unzip -q awscliv2.zip && ./aws/install)
  rm -rf "${TMP_DIR}"
  echo "  AWS CLI installed."
else
  echo "  AWS CLI already installed: $(aws --version)"
fi

# ── Install git ───────────────────────────────────────────────
echo "► Installing git..."
if ! command -v git &>/dev/null; then
  if [ "${OS}" = "amzn" ]; then
    yum install -y git
  else
    apt-get install -y git
  fi
fi

# ── Create directory structure ────────────────────────────────
echo "► Creating app directory: ${APP_DIR}"
mkdir -p "${APP_DIR}"/{app,logs,backups,scripts}
chown -R "${APP_USER}:${APP_USER}" "${APP_DIR}"

# ── Clone repo (for scripts) ──────────────────────────────────
echo "► Cloning repository to ${APP_DIR}..."
if [ -d "${APP_DIR}/.git" ]; then
  echo "  Repo already cloned. Pulling latest..."
  sudo -u "${APP_USER}" git -C "${APP_DIR}" pull
else
  sudo -u "${APP_USER}" git clone "${REPO_URL}" "${APP_DIR}"
fi

# Make all scripts executable
chmod +x "${APP_DIR}/scripts/"*.sh 2>/dev/null || true

# ── Create .env placeholder ───────────────────────────────────
ENV_FILE="${APP_DIR}/app/.env"
if [ ! -f "${ENV_FILE}" ]; then
  echo "► Creating .env placeholder at ${ENV_FILE}"
  cat > "${ENV_FILE}" <<'EOF'
# ── Noos & BV Backend — Environment Variables ──
# Fill in actual values before first deployment.
# This file is never committed to git.

# Database
DB_HOST=
DB_PORT=5432
DB_NAME=
DB_USER=
DB_PASSWORD=

# App settings
APP_ENV=production
LOG_LEVEL=INFO
EOF
  chown "${APP_USER}:${APP_USER}" "${ENV_FILE}"
  chmod 600 "${ENV_FILE}"
  echo "  .env placeholder created. EDIT IT before deploying."
else
  echo "  .env already exists — skipping."
fi

# ── ECR login cron job (tokens expire every 12 hours) ─────────
echo "► Setting up ECR refresh cron job (every 6 hours)..."
ECR_CRON_SCRIPT="/usr/local/bin/ecr-login-refresh.sh"
cat > "${ECR_CRON_SCRIPT}" <<EOF
#!/bin/bash
aws ecr get-login-password --region ${AWS_REGION} \\
  | docker login --username AWS --password-stdin ${ECR_REGISTRY}
EOF
chmod +x "${ECR_CRON_SCRIPT}"

CRON_LINE="0 */6 * * * ${ECR_CRON_SCRIPT} >> /var/log/ecr-refresh.log 2>&1"
(crontab -u root -l 2>/dev/null; echo "${CRON_LINE}") \
  | sort -u | crontab -u root -

echo "  Cron job added."

# ── Initial ECR login ─────────────────────────────────────────
echo "► Running initial ECR login..."
"${ECR_CRON_SCRIPT}" || echo "WARNING: ECR login failed — check IAM role/credentials."

echo ""
echo "╔══════════════════════════════════════════════════════════╗"
echo "║  SERVER SETUP COMPLETE                                   ║"
echo "║                                                          ║"
echo "║  NEXT STEPS:                                             ║"
echo "║  1. Edit ${ENV_FILE}"
echo "║     (fill in DB_HOST, DB_PASSWORD, etc.)                 ║"
echo "║  2. Add GitHub Secrets in your repo:                     ║"
echo "║     PROD_HOST, PROD_USER, SSH_PRIVATE_KEY,               ║"
echo "║     AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY,            ║"
echo "║     AWS_REGION, AWS_ACCOUNT_ID, ECR_REPOSITORY,          ║"
echo "║     S3_BACKUP_BUCKET, SLACK_WEBHOOK_URL                  ║"
echo "║  3. Push to main branch to trigger first deployment.     ║"
echo "╚══════════════════════════════════════════════════════════╝"
