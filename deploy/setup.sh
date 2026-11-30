#!/usr/bin/env bash
# One-time server setup (Ubuntu 24.04): Caddy, uv, a service user, data directories.
set -euo pipefail
HOST="$1"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -yq debian-keyring debian-archive-keyring apt-transport-https curl rsync
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' > /etc/apt/sources.list.d/caddy-stable.list
apt-get update -q && apt-get install -yq caddy
id paali >/dev/null 2>&1 || useradd --system --create-home --shell /usr/sbin/nologin paali
install -d -o paali -g paali -m 750 /opt/paali /var/lib/paali /var/lib/paali/audio /home/paali/.cache
install -d -m 750 -o root -g paali /etc/paali
if [ ! -x /usr/local/bin/uv ]; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
fi
echo "PAALI_HOST=$HOST" > /etc/default/caddy
mkdir -p /etc/systemd/system/caddy.service.d
printf '[Service]\nEnvironmentFile=/etc/default/caddy\n' > /etc/systemd/system/caddy.service.d/env.conf
systemctl daemon-reload
