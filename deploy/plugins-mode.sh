#!/bin/sh
# Schaltet die mitgelieferten Plugins fuer den Dienst bindu-mc im Ganzen um (danach Dienst neu starten):
#
#   sudo sh deploy/plugins-mode.sh none   # nackter Kern: kein Plugin wird geladen
#   sudo sh deploy/plugins-mode.sh all    # alles laden (Standard, plugins.json wird entfernt)
#
# Einzelne Plugins lassen sich danach in der Oberflaeche unter "Plugins" ein- und ausschalten.
set -eu
CFG=/var/lib/bindu-mc/storage/plugins
[ "$(id -u)" = 0 ] || { echo "Bitte mit sudo starten."; exit 1; }
case "${1:-}" in
  none)
    install -d -o bindu-mc -g bindu-mc -m 700 "$CFG"
    printf '{"enabled": []}\n' > "$CFG/plugins.json"
    chown bindu-mc:bindu-mc "$CFG/plugins.json"
    echo "Nackter Kern eingestellt." ;;
  all)
    rm -f "$CFG/plugins.json"
    echo "Alle Plugins werden geladen." ;;
  *) echo "Aufruf: sudo sh deploy/plugins-mode.sh none|all"; exit 1 ;;
esac
systemctl restart bindu-mc && echo "Dienst neu gestartet."
