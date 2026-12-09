#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Testbetrieb: eine Sicherung aus dem Ziel der Sicherungen wiederherstellen (Fachkonzept 11.1,
# E-44). Ziel wie in docker-compose.yml, Vorgabe ./sicherungen:
#
#   ./wiederherstellen.sh sicherungen/finanzmanager-20261208T183000Z.sicherung
#   ./wiederherstellen.sh --nur-pruefen sicherungen/finanzmanager-20261208T183000Z.sicherung
#
# Fragt nach dem Passwort oder Wiederherstellungsschlüssel aus der Zeit der Sicherung. Hält
# Backend, Oberfläche und Sicherungsdienst an, spielt die Sicherung in eine Prüfdatenbank ein und schaltet erst
# um, wenn der Prüflauf nichts findet. Danach startet alles wieder; alle sind abgemeldet.
#
# Mit --nur-pruefen nur die Probe: einspielen und prüfen wie oben, aber nichts anhalten und
# nichts ersetzen. Der Finanzmanager läuft weiter, niemand wird abgemeldet.
set -eu
cd "$(dirname "$0")"

# Ziel der Sicherungen wie in docker-compose.yml: aus der Umgebung, sonst aus .env, sonst
# ./sicherungen.
ziel="${FINANZMANAGER_SICHERUNGSZIEL:-$(sed -n 's/^FINANZMANAGER_SICHERUNGSZIEL=//p' .env 2>/dev/null | tail -n 1)}"
ziel="${ziel:-./sicherungen}"

nur_pruefen=""
if [ "${1:-}" = "--nur-pruefen" ]; then
    nur_pruefen="--nur-pruefen"
    shift
fi
if [ "$#" -ne 1 ]; then
    echo "Aufruf: ./wiederherstellen.sh [--nur-pruefen] $ziel/finanzmanager-….sicherung" >&2
    exit 2
fi
name="$(basename "$1")"
if [ ! -f "$ziel/$name" ]; then
    echo "Die Sicherung muss im Ziel der Sicherungen liegen ($ziel): $name" >&2
    exit 2
fi

# Ohne Terminal (etwa in der CI) kommt das Geheimnis über die Standardeingabe.
if [ -t 0 ]; then terminal=""; else terminal="-T"; fi

if [ -n "$nur_pruefen" ]; then
    exec docker compose run --rm $terminal werkzeug \
        python -m app.kern.sicherung wiederherstellen --nur-pruefen "/sicherungen/$name"
fi

docker compose stop frontend backend sicherung
status=0
docker compose run --rm $terminal werkzeug \
    python -m app.kern.sicherung wiederherstellen "/sicherungen/$name" || status=$?
docker compose up --detach --wait
exit "$status"
