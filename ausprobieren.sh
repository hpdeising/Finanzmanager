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
    } > .env
    echo "Neue .env mit zufälligen Passwörtern angelegt."
fi

# Ziel der Sicherungen (Dienst „sicherung“); vorher anlegen, damit es diesem Benutzer gehört
# und nicht Docker.
mkdir -p sicherungen
chmod 700 sicherungen
docker compose up --build --detach --wait
port="$(sed -n 's/^FINANZMANAGER_PORT=//p' .env)"
echo
echo "Der Finanzmanager läuft: http://127.0.0.1:${port:-8080}"
echo "Beispielakte GK-0001 (nach Wahl des Bundeslands): docker compose exec backend python -m app.module.verbindlichkeiten.beispiel"
echo "Stoppen: docker compose down   Daten löschen: docker compose down --volumes"
