#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Bestand aus einem anderen Programm übernehmen (Fachkonzept Kap. 8, 11.2): ein Übernahmepaket
# (ZIP-Archiv mit paket.json und dokumente/) prüfen und übernehmen.
#
#   ./uebernehmen.sh uebernahme.zip           Probelauf: alles prüfen, nichts schreiben
#   ./uebernehmen.sh --echt uebernahme.zip    wirklich übernehmen
#
# Fragt nach Anmeldename und Passwort; ohne Terminal kommen sie als erste und zweite Zeile der
# Standardeingabe. Wer sich anmeldet, wird Eigentümer des Übernommenen. Was schon übernommen
# ist, überspringt ein zweiter Lauf. Der Bericht nennt Akten nur mit ihrem Schlüssel aus dem
# Paket und Stellen im Paket als Pfad, keine Namen und keine Beträge.
#
# Exit-Code 0: nichts gescheitert. 1: Paket abgelehnt oder etwas gescheitert. 2: falscher
# Aufruf. 3: Anmeldung fehlgeschlagen.
set -eu

aufruf() {
    echo "Aufruf: ./uebernehmen.sh [--echt] uebernahme.zip" >&2
    exit 2
}
echt=""
paket=""
for argument in "$@"; do
    case "$argument" in
        --echt) [ -z "$echt" ] || aufruf; echt="--echt" ;;
        -*) aufruf ;;
        *) [ -z "$paket" ] || aufruf; paket="$argument" ;;
    esac
done
[ -n "$paket" ] || aufruf
if [ ! -f "$paket" ]; then
    echo "Das Übernahmepaket $paket gibt es nicht." >&2
    exit 2
fi
# Pfad zum Paket vor dem Wechsel in den Ordner der Installation auflösen.
verzeichnis="$(cd "$(dirname "$paket")" && pwd -P)"
name="$(basename "$paket")"
cd "$(dirname "$0")"

# Am Terminal fragt der Dienst ohne Echo nach dem Passwort; sonst liest er die Standardeingabe.
terminal="-T"
if [ -t 0 ]; then
    terminal=""
fi
status=0
# shellcheck disable=SC2086 # $terminal und $echt sind leer oder genau ein Wort
docker compose run --rm $terminal -v "$verzeichnis:/uebernahme:ro" werkzeug \
    python -m app.kern.uebernahme $echt "/uebernahme/$name" || status=$?
exit "$status"
