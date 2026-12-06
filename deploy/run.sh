#!/bin/sh
# Startet bindu-mc erst, wenn die Shared Instance da ist. Sonst wuerde MeshChat
# sie selbst oeffnen und rnsd bekaeme sie nicht mehr.
set -eu
HOMEDIR=${HOMEDIR:-/var/lib/bindu-mc}
PORT=${PORT:-8010}
NAME=$(cat "$HOMEDIR/instance_name" 2>/dev/null || echo default)
MODE=$(cat "$HOMEDIR/mode" 2>/dev/null || echo client)

if [ "$MODE" = client ]; then
  ready=0
  for i in $(seq 1 120); do
    if grep -q " @rns/$NAME\$" /proc/net/unix; then ready=1; break; fi
    sleep 1
  done
  [ "$ready" = 1 ] || { echo "Keine Shared Instance @rns/$NAME - laeuft rnsd?"; exit 1; }
fi

HOST=${BIND_HOST:-$(tailscale ip -4 | head -n1)}
[ -n "$HOST" ] || { echo "Keine Tailscale-Adresse; BIND_HOST setzen."; exit 1; }
echo "bindu-mc: http://$HOST:$PORT/"

cd "$(dirname "$0")/.."
exec venv/bin/python meshchat.py --headless --host "$HOST" --port "$PORT" \
  --reticulum-config-dir "$HOMEDIR/reticulum" --storage-dir "$HOMEDIR/storage"
