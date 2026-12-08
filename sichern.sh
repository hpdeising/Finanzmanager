#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Testbetrieb: Datenbank und Dokumente in eine verschlüsselte Datei unter ./sicherungen sichern
# (Fachkonzept 11.1, E-44). Danach greift die Aufbewahrung: 7 tägliche, 4 wöchentliche.
# Die tägliche Sicherung und die Wahl des Ziels folgen mit M9.
set -eu
cd "$(dirname "$0")"

mkdir -p sicherungen
chmod 700 sicherungen
docker compose run --rm -T werkzeug python -m app.kern.sicherung sichern
echo "Die Sicherung öffnet nur das jetzige Passwort oder der jetzige Wiederherstellungsschlüssel."
echo "Bitte die Datei zusätzlich außerhalb dieses Rechners aufbewahren (externe Platte, NAS)."
