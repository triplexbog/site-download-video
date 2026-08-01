#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/opt/keo-bot-download"
BOT_API_SRC="/opt/telegram-bot-api-src"
BOT_API_INSTALL="/opt/telegram-bot-api"
BOT_API_DATA="/var/lib/telegram-bot-api"
BOT_API_LOG_DIR="/var/log/telegram-bot-api"
APP_LOG_DIR="/var/log/keo-bot-download"
LOCAL_BOT_API_URL="http://127.0.0.1:8081"
EXTRA_SWAP_FILE="/swapfile-keo-build"
EXTRA_SWAP_SIZE_MB="${EXTRA_SWAP_SIZE_MB:-1024}"
BUILD_JOBS="${BOT_API_BUILD_JOBS:-1}"

export DEBIAN_FRONTEND=noninteractive

ensure_extra_swap() {
  local current_swap_bytes
  local available_kb

  current_swap_bytes="$(swapon --noheadings --bytes --show=SIZE 2>/dev/null | awk '{sum += $1} END {print sum + 0}')"
  if [ "${current_swap_bytes}" -ge 1073741824 ]; then
    return
  fi

  if [ -f "$EXTRA_SWAP_FILE" ]; then
    swapon "$EXTRA_SWAP_FILE" 2>/dev/null || true
    return
  fi

  available_kb="$(df --output=avail / | tail -n 1 | tr -d ' ')"
  if [ "${available_kb}" -lt 1400000 ]; then
    return
  fi

  apt-get clean
  fallocate -l "${EXTRA_SWAP_SIZE_MB}M" "$EXTRA_SWAP_FILE" || dd if=/dev/zero of="$EXTRA_SWAP_FILE" bs=1M count="$EXTRA_SWAP_SIZE_MB" status=none
  chmod 600 "$EXTRA_SWAP_FILE"
  mkswap "$EXTRA_SWAP_FILE"
  swapon "$EXTRA_SWAP_FILE"
}

apt-get update
apt-get install -y \
  ca-certificates \
  curl \
  ffmpeg \
  git \
  g++ \
  cmake \
  make \
  gperf \
  libssl-dev \
  ninja-build \
  python3 \
  python3-pip \
  python3-venv \
  zlib1g-dev

ensure_extra_swap

mkdir -p "$APP_DIR"
mkdir -p "$BOT_API_DATA/temp" "$BOT_API_LOG_DIR" "$APP_LOG_DIR"
mkdir -p "$APP_DIR/downloads"

python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install --upgrade pip
"$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt"

if [ ! -d "$BOT_API_SRC/.git" ]; then
  rm -rf "$BOT_API_SRC"
  git clone --recursive --depth 1 --shallow-submodules https://github.com/tdlib/telegram-bot-api.git "$BOT_API_SRC"
else
  git -C "$BOT_API_SRC" fetch --depth 1 origin master
  git -C "$BOT_API_SRC" reset --hard origin/master
fi

git -C "$BOT_API_SRC" submodule sync --recursive
git -C "$BOT_API_SRC" submodule update --init --recursive --depth 1

cmake -S "$BOT_API_SRC" -B "$BOT_API_SRC/build" -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$BOT_API_INSTALL"
cmake --build "$BOT_API_SRC/build" --target install -j"$BUILD_JOBS"

chmod 700 "$APP_DIR"
chmod 600 "$APP_DIR/.env"

install -m 644 "$APP_DIR/deploy/ubuntu/keo-local-bot-api.service" /etc/systemd/system/keo-local-bot-api.service
install -m 644 "$APP_DIR/deploy/ubuntu/keo-bot-download.service" /etc/systemd/system/keo-bot-download.service
systemctl daemon-reload

BOT_TOKEN="$(grep '^BOT_TOKEN=' "$APP_DIR/.env" | head -n 1 | cut -d= -f2-)"
if [ -n "$BOT_TOKEN" ]; then
  curl -sS -X POST "https://api.telegram.org/bot${BOT_TOKEN}/logOut" || true
fi

systemctl enable --now keo-local-bot-api.service

for _ in $(seq 1 30); do
  if curl -fsS "${LOCAL_BOT_API_URL}/bot${BOT_TOKEN}/getMe" >/dev/null 2>&1; then
    break
  fi
  sleep 2
done

systemctl enable --now keo-bot-download.service

systemctl --no-pager --full status keo-local-bot-api.service
echo
systemctl --no-pager --full status keo-bot-download.service
echo
journalctl -u keo-bot-download.service -n 30 --no-pager
