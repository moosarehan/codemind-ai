#!/usr/bin/env bash
# CodeMind AI - one-shot setup for a fresh Ubuntu 24.04 server (Oracle Cloud Always Free Ampere A1, or any x86_64/arm64 VM).
#
#   git clone https://github.com/moosarehan/codemind-ai.git && cd codemind-ai
#   bash deploy/linux/setup.sh <your-domain>          # e.g. 129-146-10-20.sslip.io  (your public IP with dashes)
#
# What it does (safe to run again; existing .env and data/ are kept):
#   1. installs system packages, Caddy (HTTPS), Node.js (checksum-verified) and the Qdrant binary
#   2. creates the Python environment (CPU-only PyTorch) and installs the backend
#   3. creates .env with a random APP_SECRET_KEY and a random registration invite code (NVIDIA_API_KEY left for you)
#   4. builds the frontend, runs database migrations
#   5. installs systemd services (qdrant, api, worker, frontend) and the Caddy HTTPS reverse proxy
#   6. opens ports 80/443 in the server's own firewall (Oracle images block them by default)
#
# Only Caddy listens publicly (80/443). Qdrant, the API and Next.js listen on 127.0.0.1 only.
set -euo pipefail

DOMAIN="${1:-}"
if [[ -z "$DOMAIN" ]]; then
  echo "usage: bash deploy/linux/setup.sh <domain>   (for example 129-146-10-20.sslip.io)" >&2
  exit 1
fi
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
RUN_USER="$(id -un)"
NODE_VERSION="v24.16.0"
QDRANT_VERSION="v1.20.3"
case "$(uname -m)" in
  x86_64)  NODE_ARCH="x64";   QDRANT_ASSET="qdrant-x86_64-unknown-linux-gnu.tar.gz" ;;
  aarch64) NODE_ARCH="arm64"; QDRANT_ASSET="qdrant-aarch64-unknown-linux-musl.tar.gz" ;;
  *) echo "Unsupported CPU architecture: $(uname -m)" >&2; exit 1 ;;
esac
SUDO=""; [[ "$(id -u)" -ne 0 ]] && SUDO="sudo"
# tree-sitter-language-pack 2.2 ships manylinux_2_38 wheels only: glibc 2.38+ is required (Ubuntu 24.04 has 2.39).
glibc="$(ldd --version | head -1 | grep -oE '[0-9]+\.[0-9]+$')"
if [[ "$(printf '%s\n2.38\n' "$glibc" | sort -V | head -1)" != "2.38" ]]; then
  echo "glibc $glibc is too old (2.38+ needed). Use Ubuntu 24.04 or newer." >&2
  exit 1
fi
step() { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }

step "System packages"
export DEBIAN_FRONTEND=noninteractive
$SUDO apt-get update -y
$SUDO apt-get install -y python3.12 python3.12-venv python3.12-dev build-essential git curl ca-certificates \
  xz-utils gnupg debian-keyring debian-archive-keyring apt-transport-https openssl libgl1 libglib2.0-0
if ! command -v caddy >/dev/null; then
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key | $SUDO gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt | $SUDO tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  $SUDO apt-get update -y && $SUDO apt-get install -y caddy
fi

step "Node.js $NODE_VERSION (official build, SHA-256 verified)"
if [[ "$(node -v 2>/dev/null || true)" != "$NODE_VERSION" ]]; then
  tmp="$(mktemp -d)"; tarball="node-$NODE_VERSION-linux-$NODE_ARCH.tar.xz"
  curl -fsSL "https://nodejs.org/dist/$NODE_VERSION/$tarball" -o "$tmp/$tarball"
  curl -fsSL "https://nodejs.org/dist/$NODE_VERSION/SHASUMS256.txt" -o "$tmp/SHASUMS256.txt"
  (cd "$tmp" && grep " $tarball\$" SHASUMS256.txt | sha256sum -c -)
  $SUDO rm -rf /opt/node && $SUDO mkdir -p /opt/node && $SUDO tar -xJf "$tmp/$tarball" -C /opt/node --strip-components=1
  for b in node npm npx; do $SUDO ln -sf "/opt/node/bin/$b" "/usr/local/bin/$b"; done
  rm -rf "$tmp"
fi
node -v

step "Qdrant $QDRANT_VERSION"
mkdir -p "$APP_DIR/tools/qdrant" "$APP_DIR/data/qdrant/storage" "$APP_DIR/data/qdrant/snapshots"
if [[ ! -x "$APP_DIR/tools/qdrant/qdrant" ]]; then
  curl -fsSL "https://github.com/qdrant/qdrant/releases/download/$QDRANT_VERSION/$QDRANT_ASSET" | tar -xz -C "$APP_DIR/tools/qdrant"
fi
"$APP_DIR/tools/qdrant/qdrant" --version

step "Backend Python environment"
cd "$APP_DIR/backend"
[[ -x .venv/bin/python ]] || python3.12 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
# CPU-only PyTorch (the default Linux wheels pull in several GB of CUDA libraries a CPU server never uses).
torch_pins="$(grep -E '^(torch|torchvision)==' requirements.lock.txt)"
# shellcheck disable=SC2086
.venv/bin/python -m pip install $torch_pins --index-url https://download.pytorch.org/whl/cpu
# The lockfile was produced on Windows: drop the Windows-only packages.
grep -vE '^(pywin32|win32_setctime)==' requirements.lock.txt > /tmp/codemind-requirements.linux.txt
.venv/bin/python -m pip install -r /tmp/codemind-requirements.linux.txt
rm -f /tmp/codemind-requirements.linux.txt

step "Configuration (.env)"
cd "$APP_DIR"
set_env() {  # set_env KEY VALUE  - replace the line if present, append otherwise
  if grep -qE "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else printf '%s=%s\n' "$1" "$2" >> .env; fi
}
if [[ ! -f .env ]]; then
  cp .env.example .env
  set_env APP_SECRET_KEY "$(openssl rand -base64 48 | tr '+/' '-_' | tr -d '=\n')"
  set_env REGISTRATION_INVITE_CODE "$(openssl rand -hex 6)"
  NEW_ENV=1
fi
set_env FRONTEND_URL "https://$DOMAIN"
set_env CORS_ORIGINS "https://$DOMAIN"
set_env QDRANT_URL "http://127.0.0.1:6333"
chmod 600 .env

step "Frontend build"
cd "$APP_DIR/frontend"
npm ci --no-audit --no-fund
CODEMIND_SECURE_COOKIES=true npm run build

step "Database migrations"
cd "$APP_DIR/backend"
.venv/bin/python -c "from app.database.migrate import upgrade_to_head; upgrade_to_head()"

step "systemd services"
for unit in "$APP_DIR"/deploy/linux/systemd/*.service; do
  sed -e "s|__APP_DIR__|$APP_DIR|g" -e "s|__USER__|$RUN_USER|g" "$unit" | $SUDO tee "/etc/systemd/system/$(basename "$unit")" >/dev/null
done
$SUDO systemctl daemon-reload
$SUDO systemctl enable codemind-qdrant codemind-api codemind-worker codemind-frontend >/dev/null
$SUDO systemctl restart codemind-qdrant codemind-api codemind-worker codemind-frontend

step "HTTPS reverse proxy (Caddy) for $DOMAIN"
sed -e "s|__DOMAIN__|$DOMAIN|g" "$APP_DIR/deploy/linux/Caddyfile" | $SUDO tee /etc/caddy/Caddyfile >/dev/null
$SUDO systemctl enable caddy >/dev/null
$SUDO systemctl restart caddy

step "Firewall: allow HTTP and HTTPS"
for port in 80 443; do
  $SUDO iptables -C INPUT -p tcp --dport "$port" -m conntrack --ctstate NEW -j ACCEPT 2>/dev/null \
    || $SUDO iptables -I INPUT -p tcp --dport "$port" -m conntrack --ctstate NEW -j ACCEPT
done
if command -v netfilter-persistent >/dev/null; then $SUDO netfilter-persistent save >/dev/null; fi

step "Done"
echo "CodeMind will be served at:  https://$DOMAIN"
if [[ -n "${NEW_ENV:-}" ]]; then
  echo
  echo "Next: put your NVIDIA key into $APP_DIR/.env  (NVIDIA_API_KEY=...), then run:"
  echo "      sudo systemctl restart codemind-api codemind-worker"
fi
echo
echo "Registration invite code (share it only with people who should get an account):"
grep -E '^REGISTRATION_INVITE_CODE=' "$APP_DIR/.env" | cut -d= -f2-
echo
echo "Check status:  bash deploy/linux/status.sh"
