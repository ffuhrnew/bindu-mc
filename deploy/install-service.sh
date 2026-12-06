#!/bin/sh
# Richtet bindu-mc als eigenen systemd-Dienst mit eigenem Benutzer ein.
#
# Der Benutzer bindu-mc bekommt KEINEN Zugriff auf /etc/reticulum. Er erhaelt eine
# eigene kleine Reticulum-Config, die sich an die laufende Shared Instance (rnsd)
# anhaengt. Dafuer braucht er nur deren RPC-Schluessel; das Skript leitet ihn so ab,
# wie Reticulum es selbst tut (Hash ueber die Transport-Identity), und traegt nur
# diesen Wert ein. Die vorhandene Config wird nur gelesen.
#
#   sudo sh deploy/install-service.sh               # Modus bleibt, wie er war (neu: client)
#   sudo sh deploy/install-service.sh --client      # an vorhandene rnsd-Instanz anhaengen
#   sudo sh deploy/install-service.sh --standalone  # Geraet OHNE rnsd: bindu-mc oeffnet seine eigenen
#                                                   # Interfaces (RNode, TCP, ...); einrichten in der Oberflaeche
set -eu

SRC=$(cd "$(dirname "$0")/.." && pwd)
RNSCFG=${RNSCFG:-/etc/reticulum}
SVCUSER=bindu-mc
HOMEDIR=/var/lib/bindu-mc
MODE=
for arg in "$@"; do
  case "$arg" in
    --client) MODE=client ;;
    --standalone) MODE=standalone ;;
    *) echo "Unbekannte Option: $arg"; exit 1 ;;
  esac
done
[ -n "$MODE" ] || MODE=$(cat "$HOMEDIR/mode" 2>/dev/null || echo client)

[ "$(id -u)" = 0 ] || { echo "Bitte mit sudo starten."; exit 1; }
[ -f "$SRC/public/index.html" ] || { echo "Frontend fehlt: erst 'npx vite build' in $SRC"; exit 1; }
[ -x "$SRC/venv/bin/python" ] || { echo "venv fehlt: $SRC/venv"; exit 1; }
if [ "$MODE" = client ]; then
  [ -f "$RNSCFG/config" ] || { echo "Keine Reticulum-Config in $RNSCFG (Geraet ohne rnsd? dann: --standalone)"; exit 1; }
fi

id "$SVCUSER" >/dev/null 2>&1 || useradd --system --user-group --home-dir "$HOMEDIR" --shell /usr/sbin/nologin "$SVCUSER"
install -d -o "$SVCUSER" -g "$SVCUSER" -m 700 "$HOMEDIR" "$HOMEDIR/reticulum" "$HOMEDIR/storage"

echo "$MODE" > "$HOMEDIR/mode"
if [ "$MODE" = standalone ]; then
  # Eigene Instanz mit eigenem Namen: sie haengt sich nie versehentlich an eine fremde Instanz.
  # Interfaces (RNode, TCP, ...) fuegst du in der Oberflaeche unter "Interfaces" hinzu.
  if [ ! -f "$HOMEDIR/reticulum/config" ]; then
    cat > "$HOMEDIR/reticulum/config" <<'CFG'
[reticulum]
  enable_transport = No
  share_instance = Yes
  instance_name = bindu-mc

[interfaces]
  [[Default Interface]]
    type = AutoInterface
    enabled = yes
CFG
  fi
  echo bindu-mc > "$HOMEDIR/instance_name"
  chown "$SVCUSER:$SVCUSER" "$HOMEDIR/reticulum/config" "$HOMEDIR/instance_name"
  chmod 600 "$HOMEDIR/reticulum/config"
  # Serielle RNodes (USB) und Bluetooth brauchen diese Gruppen, soweit vorhanden
  for g in dialout plugdev bluetooth; do getent group "$g" >/dev/null 2>&1 && usermod -aG "$g" "$SVCUSER"; done
else
"$SRC/venv/bin/python" -B - "$RNSCFG" "$HOMEDIR" <<'PY'
import os, sys
import RNS
from RNS.vendor.configobj import ConfigObj
src, home = sys.argv[1], sys.argv[2]
r = ConfigObj(os.path.join(src, "config")).get("reticulum", {})
key = r.get("rpc_key")
if not key:
    ident = os.path.join(src, "storage", "transport_identity")
    if not os.path.isfile(ident):
        sys.exit("Keine Transport-Identity unter " + ident + " (laeuft rnsd mit dieser Config?)")
    key = RNS.Identity.full_hash(RNS.Identity.from_file(ident).get_private_key()).hex()
lines = ["# von deploy/install-service.sh erzeugt: nur Anschluss an die Shared Instance",
         "[reticulum]", "  enable_transport = No", "  share_instance = Yes", "  rpc_key = " + key]
for name in ("instance_name", "shared_instance_type", "shared_instance_port", "instance_control_port"):
    if name in r:
        lines.append("  %s = %s" % (name, r[name]))
lines += ["", "[interfaces]", ""]
path = os.path.join(home, "reticulum", "config")
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.write(fd, "\n".join(lines).encode())
os.close(fd)
with open(os.path.join(home, "instance_name"), "w") as f:
    f.write(r.get("instance_name", "default"))
PY
chown "$SVCUSER:$SVCUSER" "$HOMEDIR/reticulum/config" "$HOMEDIR/instance_name"
fi
rmdir "$SRC/storage" 2>/dev/null || true   # leerer Rest einer frueheren Anleitung
chmod -R a+rX "$SRC"

cat > /etc/systemd/system/bindu-mc.service <<UNIT
[Unit]
Description=bindu-mc (MeshChat)
After=network-online.target rnsd.service tailscaled.service
Wants=network-online.target

[Service]
User=$SVCUSER
WorkingDirectory=$SRC
Environment=HOME=$HOMEDIR PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ExecStart=/bin/sh $SRC/deploy/run.sh
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
ProtectSystem=full
ProtectHome=yes
PrivateTmp=yes

[Install]
WantedBy=multi-user.target
UNIT

if [ "${SKIP_SYSTEMD:-0}" = 1 ]; then echo "Eingerichtet (ohne systemd-Start)."; exit 0; fi
systemctl daemon-reload
systemctl enable bindu-mc >/dev/null 2>&1
systemctl restart bindu-mc
sleep 15
systemctl --no-pager --lines=15 status bindu-mc || true
