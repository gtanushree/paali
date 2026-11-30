#!/usr/bin/env bash
# Ship the code to the server and restart Paali. Run from the repository root:
#   deploy/deploy.sh <server-ip>
set -euo pipefail
IP="$1"
KEY="${PAALI_SSH_KEY:-$HOME/.ssh/paali-deploy.pem}"
SSH="ssh -i $KEY -o StrictHostKeyChecking=accept-new ubuntu@$IP"
rsync -az --delete -e "ssh -i $KEY" \
  --exclude .venv --exclude data --exclude .env --exclude '.env.*' --exclude __pycache__ \
  --exclude .pytest_cache --exclude .ruff_cache --exclude .vercel --exclude .git \
  --exclude docs --exclude video \
  ./ "ubuntu@$IP:/tmp/paali-src/"
$SSH 'sudo rsync -a --delete --exclude .venv /tmp/paali-src/ /opt/paali/ && sudo chown -R paali:paali /opt/paali \
  && cd /opt/paali && sudo -u paali env UV_CACHE_DIR=/home/paali/.cache/uv /usr/local/bin/uv sync --frozen --no-dev -q \
  && sudo -u paali /opt/paali/.venv/bin/paali-agent download-files >/dev/null \
  && sudo install -m 644 deploy/paali-api.service deploy/paali-agent.service /etc/systemd/system/ \
  && sudo install -m 644 deploy/Caddyfile /etc/caddy/Caddyfile \
  && sudo systemctl daemon-reload && sudo systemctl enable --now paali-api paali-agent caddy \
  && sudo systemctl restart paali-api paali-agent && sudo systemctl reload caddy && sleep 3 && systemctl is-active paali-api paali-agent caddy'
