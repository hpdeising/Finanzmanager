#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Lädt geprüfte Images in die Registry hoch und wiederholt jeden gescheiterten Versuch. Aufruf im
# Workflow „Veröffentlichen“ (.github/workflows/veroeffentlichen.yml), nach docker login:
#   .github/skripte/images-hochladen.sh <Image:Tag> ...
#
# Je Image höchstens fünf Versuche, mit 15, 30, 60 und 120 Sekunden Pause dazwischen. Jeder
# Versuch lädt dasselbe lokale Image hoch; gebaut wird hier nichts. Was die Registry schon hat,
# überspringt docker push. Scheitert der letzte Versuch, endet das Skript mit Code 1, und der
# Workflow bricht ab, bevor ein Release entsteht. Jeder Fehlversuch steht mit Nummer im Log.
#
# Anlass: ghcr.io brach am 22.12.2026 dreimal mit „unknown blob“ ab.
set -eu

PAUSEN="15 30 60 120"
VERSUCHE=5

lade_hoch() {
    image="$1"
    versuch=1
    # Nach dem letzten Versuch gibt es keine Pause; „ende“ steht für ihn.
    for pause in $PAUSEN ende; do
        code=0
        docker push "$image" || code=$?
        [ "$code" -ne 0 ] || return 0
        echo "Versuch $versuch von $VERSUCHE gescheitert (Code $code): $image" >&2
        [ "$pause" != ende ] || break
        echo "Nächster Versuch in $pause Sekunden." >&2
        sleep "$pause"
        versuch=$((versuch + 1))
    done
    echo "Nach $VERSUCHE Versuchen nicht hochgeladen: $image" >&2
    return 1
}

[ -n "${1:-}" ] || {
    echo "Kein Image angegeben." >&2
    exit 1
}
for ziel in "$@"; do
    lade_hoch "$ziel"
done
