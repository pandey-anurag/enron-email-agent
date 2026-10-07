#!/usr/bin/env bash
# Send a Telegram message. Reads TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID from lab/.env.
set -euo pipefail
source "$(dirname "$0")/../.env"
curl -sf -X POST "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
  --data-urlencode "chat_id=${TELEGRAM_CHAT_ID}" \
  --data-urlencode "text=$1" >/dev/null
