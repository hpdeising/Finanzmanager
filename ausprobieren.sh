#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Testbetrieb starten (README, „Ausprobieren“): legt beim ersten Mal eine .env mit zufälligen
# Passwörtern an, baut die Images aus dem Quellcode und startet alles im Hintergrund.
set -eu
cd "$(dirname "$0")"

if ! command -v docker >/dev/null 2>&1; then
    echo "Docker fehlt. Bitte Docker installieren (README, Abschnitt „Ausprobieren“)." >&2
    exit 1
fi

if [ ! -f .env ]; then
    zufall() { od -An -N24 -tx1 /dev/urandom | tr -d ' \n'; }
    umask 077
    {
        echo "# Erzeugt von ausprobieren.sh; nur für den Testbetrieb auf diesem Rechner."
        echo "POSTGRES_PASSWORT=$(zufall)"
        echo "FINANZMANAGER_OWNER_PASSWORT=$(zufall)"
        echo "FINANZMANAGER_APP_PASSWORT=$(zufall)"
        echo "# Ordner für die Sicherungen, etwa auf einer externen Platte oder einem NAS (ohne"
        echo "# Anführungszeichen), und Uhrzeit der täglichen Sicherung (README, „Sichern“)."
        echo "FINANZMANAGER_SICHERUNGSZIEL=./sicherungen"
        echo "FINANZMANAGER_SICHERUNG_UHRZEIT=03:30"
    } > .env
    echo "Neue .env mit zufälligen Passwörtern angelegt."
fi

# Ziel der Sicherungen wie in docker-compose.yml: aus der Umgebung, sonst aus .env, sonst
# ./sicherungen.
ziel="${FINANZMANAGER_SICHERUNGSZIEL:-$(sed -n 's/^FINANZMANAGER_SICHERUNGSZIEL=//p' .env 2>/dev/null | tail -n 1)}"
ziel="${ziel:-./sicherungen}"
# Fehlt das Ziel, anlegen, damit es diesem Benutzer gehört und nicht Docker.
if [ ! -d "$ziel" ]; then
    mkdir -p "$ziel"
    chmod 700 "$ziel"
fi
docker compose up --build --detach --wait
port="$(sed -n 's/^FINANZMANAGER_PORT=//p' .env)"
echo
echo "Der Finanzmanager läuft: http://127.0.0.1:${port:-8080}"
echo "Sicherungen: täglich und nach jeder Änderung an Passwort oder Wiederherstellungsschlüssel nach $ziel"
echo "Beispielakte GK-0001 (nach Wahl des Bundeslands): docker compose exec backend python -m app.module.verbindlichkeiten.beispiel"
echo "Stoppen: docker compose down   Daten löschen: docker compose down --volumes"
