#!/usr/bin/env bash
# ============================================================================
# setup-github-deploy.sh - one-time setup so GitHub can deploy after a merge
#
# Run once on the VPS as root:   sudo bash setup-github-deploy.sh
#
# What it does:
#   1. Creates a "deploy" user that can only do what a deploy needs:
#      run git and pip as the ddoc user, and restart the ddoc service.
#   2. Makes a new SSH key pair just for GitHub and lets it log in as "deploy"
#      (no port forwarding, no terminal).
#   3. Prints the private key and the server's host key ONCE, for you to paste
#      into GitHub > Settings > Secrets and variables > Actions.
#      The private key is then deleted from the server.
#
# Never paste the private key into a chat, an email or a message.
# Full guide: deploy/GITHUB_DEPLOY.md
# ============================================================================
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/ddoc}"
DEPLOY_USER="${DEPLOY_USER:-deploy}"

if [ "$(id -u)" -ne 0 ]; then
  echo "Please run with sudo:  sudo bash $0" >&2
  exit 1
fi
if [ ! -x "$APP_DIR/.venv/bin/pip" ]; then
  echo "Can't find $APP_DIR/.venv/bin/pip. Set APP_DIR if the app is somewhere else." >&2
  exit 1
fi

GIT_BIN="$(command -v git)"
SYSTEMCTL_BIN="$(command -v systemctl)"

# 1) deploy user
if ! id "$DEPLOY_USER" >/dev/null 2>&1; then
  useradd --create-home --shell /bin/bash "$DEPLOY_USER"
  echo "Created user $DEPLOY_USER"
fi
DEPLOY_HOME="$(getent passwd "$DEPLOY_USER" | cut -d: -f6)"

# Only these commands, nothing else, without a password.
SUDOERS_FILE="/etc/sudoers.d/ddoc-github-deploy"
TMP_SUDOERS="$(mktemp)"
cat > "$TMP_SUDOERS" <<SUDO
# GitHub Actions deploy for D-Doc (created by setup-github-deploy.sh)
$DEPLOY_USER ALL=(ddoc) NOPASSWD: $GIT_BIN, $APP_DIR/.venv/bin/pip
$DEPLOY_USER ALL=(root) NOPASSWD: $SYSTEMCTL_BIN restart ddoc
SUDO
visudo -cf "$TMP_SUDOERS" >/dev/null
install -m 440 -o root -g root "$TMP_SUDOERS" "$SUDOERS_FILE"
rm -f "$TMP_SUDOERS"
echo "Allowed $DEPLOY_USER to pull, install packages and restart ddoc"

# 2) key pair for GitHub
KEY_DIR="$(mktemp -d)"
trap 'rm -rf "$KEY_DIR"' EXIT
ssh-keygen -q -t ed25519 -N "" -C "github-actions-deploy@d-doc" -f "$KEY_DIR/key"

install -d -m 700 -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$DEPLOY_HOME/.ssh"
AUTH="$DEPLOY_HOME/.ssh/authorized_keys"
touch "$AUTH"
# Replace an older GitHub deploy key if this script ran before.
sed -i '/github-actions-deploy@d-doc/d' "$AUTH"
echo "no-port-forwarding,no-agent-forwarding,no-X11-forwarding,no-pty $(cat "$KEY_DIR/key.pub")" >> "$AUTH"
chown "$DEPLOY_USER:$DEPLOY_USER" "$AUTH"
chmod 600 "$AUTH"

HOST_KEY="$(cut -d' ' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)"

cat <<OUT

========================================================================
Done. Add these as repository secrets on GitHub:
  github.com/siratheetee-coder/D-Doc > Settings > Secrets and variables
  > Actions > New repository secret
Never send any of them in a chat or email.
========================================================================

VPS_USER      ->  $DEPLOY_USER
VPS_HOST      ->  your server's IP address or domain
VPS_PORT      ->  only if SSH is not on port 22
VPS_HOST_KEY  ->  this one line:

$HOST_KEY

VPS_SSH_KEY   ->  everything between the two lines below, including the
                  BEGIN and END lines:
------------------------------------------------------------------------
$(cat "$KEY_DIR/key")
------------------------------------------------------------------------

The private key above is now deleted from this server. If you lose it,
just run this script again to make a new one.
OUT
