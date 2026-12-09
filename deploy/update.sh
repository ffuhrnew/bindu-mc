#!/bin/sh
# Installiert oder aktualisiert bindu-mc auf einem Node aus diesem Repo.
# Läuft im Ordner des Repos als normaler Benutzer (sudo wird nur für den Dienst gebraucht):
#
#   sh deploy/update.sh                 # aktuellen Branch holen, bauen, Pakete aktualisieren, Dienst neu starten
#   BRANCH=nodes-tab sh deploy/update.sh
#   sh scripts/build-plugins.sh [name]  # nur Plugin-Oberflaechen neu bauen (Kern bleibt unberuehrt)
#   SKIP_BUILD=1 sh deploy/update.sh    # Frontend nicht neu bauen (z. B. nur Python geändert)
#   SKIP_SERVICE=1 sh deploy/update.sh  # Dienst nicht anfassen
#   MODE=standalone sh deploy/update.sh # Geraet ohne rnsd (einmalig angeben, der Modus bleibt danach)
set -eu
cd "$(dirname "$0")/.."

BRANCH=${BRANCH:-$(git rev-parse --abbrev-ref HEAD)}
git fetch -q origin
git checkout -q "$BRANCH"
git pull -q --ff-only
echo "Stand: $(git rev-parse --short HEAD) auf $BRANCH"

if [ "${SKIP_BUILD:-0}" != 1 ]; then
  command -v npm >/dev/null 2>&1 || { echo "npm fehlt: sudo apt install -y nodejs npm"; exit 1; }
  npm ci --ignore-scripts
  npx vite build
  sh scripts/build-plugins.sh
fi
[ -f public/index.html ] || { echo "public/index.html fehlt, Frontend wurde nicht gebaut"; exit 1; }

[ -x venv/bin/python ] || python3 -m venv venv
venv/bin/pip install -q --upgrade -r requirements-node.txt
venv/bin/pip list 2>/dev/null | grep -iE "^(rns|lxmf) " | sed 's/^/  /'

if [ "${SKIP_SERVICE:-0}" != 1 ]; then
  case "${MODE:-}" in
    standalone) sudo sh deploy/install-service.sh --standalone ;;
    client) sudo sh deploy/install-service.sh --client ;;
    *) sudo sh deploy/install-service.sh ;;
  esac
fi
