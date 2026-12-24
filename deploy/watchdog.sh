#!/usr/bin/env bash
# Penjaga: kalau bot tidak memberi kabar lebih dari 5 menit, hidupkan ulang dan kirim pesan Telegram.
# Jalan sebagai root, jadi yang dipakai adalah salinan milik root:
#   sudo install -m 755 deploy/watchdog.sh /usr/local/sbin/sal-watchdog
set -euo pipefail
repo="${1:?pakai: sal-watchdog FOLDER_REPO PROFIL}"
profile="${2:?pakai: sal-watchdog FOLDER_REPO PROFIL}"
cd "$repo"
beat="runtime/$profile/heartbeat.json"
[ -f "$beat" ] || exit 0
age=$(($(date +%s) - $(stat -c %Y "$beat")))
[ "$age" -gt 300 ] || exit 0
# Bot yang sengaja dimatikan (systemctl disable) tidak dihidupkan lagi.
systemctl is-enabled --quiet "sal-trading@$profile" || exit 0
systemctl restart "sal-trading@$profile"

value() { { grep -hE "^$1=" ".env.$profile" .env 2>/dev/null || true; } | head -n 1 | cut -d= -f2- | tr -d '\r"'"'"; }
token="$(value TELEGRAM_TOKEN)"
chat="$(value TELEGRAM_CHAT_ID)"
[ -n "$token" ] && [ -n "$chat" ] || exit 0
# Token lewat stdin, supaya tidak terlihat di daftar proses.
curl --silent --show-error --max-time 20 --output /dev/null --config - <<EOF
url = "https://api.telegram.org/bot$token/sendMessage"
data-urlencode = "chat_id=$chat"
data-urlencode = "text=🩺 Bot $profile tidak memberi kabar $((age / 60)) menit, jadi dihidupkan ulang."
EOF
