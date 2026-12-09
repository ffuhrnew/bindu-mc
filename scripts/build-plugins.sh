#!/bin/sh
# Baut die Oberflaeche aller (oder der genannten) Plugins: sh scripts/build-plugins.sh [name ...]
set -eu
cd "$(dirname "$0")/.."
names="$*"
[ -n "$names" ] || names=$(for d in plugins/*/frontend/index.js; do basename "$(dirname "$(dirname "$d")")"; done)
for n in $names; do
  echo "Plugin $n bauen"
  PLUGIN=$n npx vite build -c vite.plugin.config.js --logLevel warn
done
