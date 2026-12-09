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
# Fehlt das Ziel, anlegen, damit es diesem Benutzer gehört und nicht Docker.
if [ ! -d "$ziel" ]; then
    mkdir -p "$ziel"
    chmod 700 "$ziel"
fi
docker compose run --rm -T werkzeug python -m app.kern.sicherung sichern
echo "Die Sicherung öffnet nur das jetzige Passwort oder der jetzige Wiederherstellungsschlüssel."
echo "Bitte die Datei zusätzlich außerhalb dieses Rechners aufbewahren (externe Platte, NAS)."
