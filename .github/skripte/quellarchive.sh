#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Lädt und prüft die Quellarchive für das Release (Fachkonzept 11.3, Entscheidung vom 22.12.2026).
# Aufruf im Workflow „Veröffentlichen“, im Probelauf und beim Veröffentlichen vor dem Tag:
#   .github/skripte/quellarchive.sh <Backend-Image:Tag> <Zielordner>
#
# Welche Archive das sind, steht mit Fassung und Prüfsumme in quellarchive.toml. Passt eine Fassung
# nicht zu der im Image, fehlt eine Bibliothek unter LGPL oder GPL in der Liste oder stimmt eine
# Prüfsumme nicht, endet das Skript mit Code 1, und es entsteht weder Tag noch Release.
set -eu

image="$1"
ziel="$2"
hier="$(cd "$(dirname "$0")" && pwd)"
arbeit="$(mktemp -d)"
trap 'rm -rf "$arbeit"' EXIT

docker run --rm --interactive --network none --entrypoint python "$image" - \
    < "$hier/stueckliste_nativ.py" > "$arbeit/nativ.json"
docker run --rm --network none --entrypoint python "$image" -c '
import json
from app.kern.web.lizenzen import lizenzhinweise
print(json.dumps([[h.name, h.version, h.lizenz] for h in lizenzhinweise()]))
' > "$arbeit/pakete.json"

python3 "$hier/quellarchive.py" --nativ "$arbeit/nativ.json" --pakete "$arbeit/pakete.json" \
    --ziel "$ziel"
