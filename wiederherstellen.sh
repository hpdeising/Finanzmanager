#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Testbetrieb: eine Sicherung aus dem Ziel der Sicherungen wiederherstellen (Fachkonzept 11.1,
# E-44). Ziel wie in docker-compose.yml, Vorgabe ./sicherungen:
#
#   ./wiederherstellen.sh sicherungen/finanzmanager-20261208T183000Z.sicherung
#   ./wiederherstellen.sh --nur-pruefen sicherungen/finanzmanager-20261208T183000Z.sicherung
#   ./wiederherstellen.sh --nur-pruefen
#
# Fragt nach dem Passwort oder Wiederherstellungsschlüssel aus der Zeit der Sicherung. Hält
# Backend, Oberfläche und Sicherungsdienst an, spielt die Sicherung in eine Prüfdatenbank ein und schaltet erst
# um, wenn der Prüflauf nichts findet. Danach startet alles wieder; alle sind abgemeldet.
# Brächte die Sicherung Personen zurück, die inzwischen entfernt sind, nennt das Skript ihre
# Anmeldenamen und schaltet nur nach „ja“ um (Fachkonzept 11.1, E-56); ohne Terminal kommt die
# Antwort als zweite Zeile der Standardeingabe. Danach erinnert die Oberfläche den Verwalter,
# sie erneut zu entfernen.
#
# Mit --nur-pruefen nur die Probe: einspielen und prüfen wie oben, aber nichts anhalten und
# nichts ersetzen. Der Finanzmanager läuft weiter, niemand wird abgemeldet. Ohne Datei prüft
# die Probe die jüngste Sicherung im Ziel. Mit --nur-schluessel öffnet nur der
# Wiederherstellungsschlüssel die Sicherung, nicht das Passwort; so beweist die Probe, dass der
# aufgeschriebene Schlüssel taugt (Installer, Fachkonzept 11.1).
#
# Exit-Code 3: Passwort oder Schlüssel öffnet die Sicherung nicht. 2: falscher Aufruf oder keine
# Sicherung im Ziel. Jeder andere Fehlschlag liegt nicht am Geheimnis (Prüflauf, Docker).
set -eu
cd "$(dirname "$0")"

# Ziel der Sicherungen wie in docker-compose.yml: aus der Umgebung, sonst aus .env, sonst
# ./sicherungen.
ziel="${FINANZMANAGER_SICHERUNGSZIEL:-$(sed -n 's/^FINANZMANAGER_SICHERUNGSZIEL=//p' .env 2>/dev/null | tail -n 1)}"
ziel="${ziel:-./sicherungen}"

nur_pruefen=""
nur_schluessel=""
while [ $# -gt 0 ]; do
    case "$1" in
        --nur-pruefen) nur_pruefen="--nur-pruefen" ;;
        --nur-schluessel) nur_schluessel="--nur-schluessel" ;;
        *) break ;;
    esac
    shift
done
if [ "$#" -eq 0 ] && [ -n "$nur_pruefen" ]; then
    # Die jüngste Sicherung; der Zeitstempel im Namen sortiert wie die Zeit.
    name=""
    for datei in "$ziel"/finanzmanager-*.sicherung; do
        [ -f "$datei" ] && name="$(basename "$datei")"
    done
    if [ -z "$name" ]; then
        echo "Im Ziel der Sicherungen ($ziel) liegt noch keine Sicherung." >&2
        exit 2
    fi
    echo "Jüngste Sicherung: $name"
elif [ "$#" -ne 1 ]; then
    echo "Aufruf: ./wiederherstellen.sh [--nur-pruefen] [--nur-schluessel] $ziel/finanzmanager-….sicherung" >&2
    echo "        ./wiederherstellen.sh --nur-pruefen [--nur-schluessel]   (jüngste Sicherung)" >&2
    exit 2
else
    name="$(basename "$1")"
fi
if [ ! -f "$ziel/$name" ]; then
    echo "Die Sicherung muss im Ziel der Sicherungen liegen ($ziel): $name" >&2
    exit 2
fi

# Ohne Terminal (etwa in der CI) kommt das Geheimnis über die Standardeingabe.
if [ -t 0 ]; then terminal=""; else terminal="-T"; fi

if [ -n "$nur_pruefen" ]; then
    exec docker compose run --rm $terminal werkzeug \
        python -m app.kern.sicherung wiederherstellen --nur-pruefen $nur_schluessel "/sicherungen/$name"
fi

docker compose stop frontend backend sicherung
status=0
docker compose run --rm $terminal werkzeug \
    python -m app.kern.sicherung wiederherstellen $nur_schluessel "/sicherungen/$name" || status=$?
docker compose up --detach --wait
exit "$status"
