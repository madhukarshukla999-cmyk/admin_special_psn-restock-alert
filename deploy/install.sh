#!/usr/bin/env bash
# One-time setup on a Debian/Ubuntu VM (Google Cloud Compute Engine, Oracle Cloud Always Free, ...).
# Run from inside the project folder:  sudo bash deploy/install.sh
set -euo pipefail

APP_DIR=/opt/psn-stock-bot
SRC_DIR="$(cd "$(dirname "$0")/.." && pwd)"

if [[ $EUID -ne 0 ]]; then echo "Run with sudo"; exit 1; fi

apt-get update -y
apt-get install -y python3 python3-venv rsync

id psnbot &>/dev/null || useradd --system --home "$APP_DIR" --shell /usr/sbin/nologin psnbot

mkdir -p "$APP_DIR/data"
rsync -a --delete --exclude .venv --exclude data --exclude .env --exclude .playwright "$SRC_DIR/" "$APP_DIR/"
[[ -f "$SRC_DIR/.env" ]] && cp "$SRC_DIR/.env" "$APP_DIR/.env"
if [[ ! -f "$APP_DIR/.env" ]]; then
  cp "$APP_DIR/.env.example" "$APP_DIR/.env"
  echo ">> Edit $APP_DIR/.env with your Telegram token and chat id, then run:"
  echo "   sudo systemctl restart psn-bot"
fi

python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install -q --upgrade pip
"$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"

# Optional: screenshots of GTSbuy orders with a headless Chromium (GTS_SCREENSHOT=1 in .env).
# Needs ~150-300 MB RAM while a screenshot is taken; on a 1 GB VM add swap first (see README).
if grep -qiE '^\s*GTS_SCREENSHOT\s*=\s*(1|true|yes|on)\s*$' "$APP_DIR/.env"; then
  echo ">> GTS_SCREENSHOT=1: installing Playwright + Chromium (first time takes a few minutes)"
  apt-get install -y libatomic1          # Playwright's bundled Node needs it; minimal images lack it
  "$APP_DIR/.venv/bin/pip" install -q "playwright>=1.49,<2"
  PLAYWRIGHT_BROWSERS_PATH="$APP_DIR/.playwright" "$APP_DIR/.venv/bin/python" -m playwright install --with-deps --only-shell chromium
fi

chown -R psnbot:psnbot "$APP_DIR"
# /update and auto-update run `git pull` in $APP_DIR as the psnbot user
if [[ -d "$APP_DIR/.git" ]]; then
  sudo -u psnbot git -C "$APP_DIR" rev-parse --abbrev-ref '@{u}' &>/dev/null \
    && echo ">> Auto-update on: the bot pulls $(sudo -u psnbot git -C "$APP_DIR" remote get-url origin | sed 's#//[^@]*@#//#') itself" \
    || echo ">> Warning: $APP_DIR has no upstream branch, so /update can't pull. Clone with git clone, not as a ZIP."
else
  echo ">> Note: not a git clone, so /update and auto-update are off. Clone the repo with git to get them."
fi
chmod 600 "$APP_DIR/.env"

cp "$APP_DIR/deploy/psn-bot.service" /etc/systemd/system/psn-bot.service
systemctl daemon-reload
systemctl enable psn-bot
systemctl restart psn-bot

echo ">> Installed. Check logs with:  sudo journalctl -u psn-bot -f"
