#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Testbetrieb: Datenbank und Dokumente jetzt in eine verschlüsselte Datei im Ziel der
# Sicherungen sichern (Fachkonzept 11.1, E-44), zusätzlich zur täglichen Sicherung des Dienstes
# „sicherung“. Danach greift die Aufbewahrung: 7 tägliche, 4 wöchentliche.
set -eu
cd "$(dirname "$0")"

# Ziel der Sicherungen wie in docker-compose.yml: aus der Umgebung, sonst aus .env, sonst
# ./sicherungen.
ziel="${FINANZMANAGER_SICHERUNGSZIEL:-$(sed -n 's/^FINANZMANAGER_SICHERUNGSZIEL=//p' .env 2>/dev/null | tail -n 1)}"
ziel="${ziel:-./sicherungen}"
# Gesichert wird nur in ein Ziel mit Markierung (Fachkonzept 11.1); sie legen install.sh und
# ausprobieren.sh an, nie dieses Skript. Fehlt sie, ist die Platte oder das NAS nicht eingehängt
# oder das Ziel falsch gewählt. Ohne Ziel legte Docker es sonst als root an.
if [ ! -f "$ziel/finanzmanager-sicherungsziel.txt" ]; then
    echo "Ziel nicht eingehängt oder falsch gewählt: In $ziel fehlt die Markierung" >&2
    echo "finanzmanager-sicherungsziel.txt; es wurde nichts gesichert. Ist die Platte oder das NAS" >&2
    echo "verbunden? Sonst das Ziel mit install.sh neu festlegen (Testbetrieb: ausprobieren.sh)." >&2
    exit 1
fi
docker compose run --rm -T werkzeug python -m app.kern.sicherung sichern
echo "Die Sicherung öffnet nur das jetzige Passwort oder der jetzige Wiederherstellungsschlüssel."
echo "Bitte die Datei zusätzlich außerhalb dieses Rechners aufbewahren (externe Platte, NAS)."
