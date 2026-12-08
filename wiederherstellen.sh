#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Testbetrieb: eine Sicherung aus ./sicherungen wiederherstellen (Fachkonzept 11.1, E-44).
#
#   ./wiederherstellen.sh sicherungen/finanzmanager-20261208T183000Z.sicherung
#
# Fragt nach dem Passwort oder Wiederherstellungsschlüssel aus der Zeit der Sicherung. Hält
# Backend, Oberfläche und Sicherungsdienst an, spielt die Sicherung in eine Prüfdatenbank ein und schaltet erst
# um, wenn der Prüflauf nichts findet. Danach startet alles wieder; alle sind abgemeldet.
set -eu
cd "$(dirname "$0")"

if [ "$#" -ne 1 ]; then
    echo "Aufruf: ./wiederherstellen.sh sicherungen/finanzmanager-….sicherung" >&2
    exit 2
fi
name="$(basename "$1")"
if [ ! -f "sicherungen/$name" ]; then
    echo "Die Sicherung muss in ./sicherungen liegen: $name" >&2
    exit 2
fi

# Ohne Terminal (etwa in der CI) kommt das Geheimnis über die Standardeingabe.
if [ -t 0 ]; then terminal=""; else terminal="-T"; fi

docker compose stop frontend backend sicherung
status=0
docker compose run --rm $terminal werkzeug \
    python -m app.kern.sicherung wiederherstellen "/sicherungen/$name" || status=$?
docker compose up --detach --wait
exit "$status"
