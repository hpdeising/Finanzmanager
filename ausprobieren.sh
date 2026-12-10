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

# Der Testbetrieb baut aus dem Quellcode. Stehen Images einer veröffentlichten Fassung in der
# Umgebung oder der .env, ist das eine Installation; sie startet und aktualisiert install.sh.
for name in FINANZMANAGER_BACKEND_BILD FINANZMANAGER_FRONTEND_BILD; do
    eval "wert=\${$name-}"
    [ -n "$wert" ] || wert="$(sed -n "s/^$name=//p" .env 2>/dev/null | tail -n 1)"
    if [ -n "$wert" ]; then
        echo "$name ist gesetzt: Das ist eine Installation mit Images einer veröffentlichten" >&2
        echo "Fassung, kein Testbetrieb. ausprobieren.sh baut aus dem Quellcode und hört deshalb auf." >&2
        echo "Starten: installer/linux/install.sh (macOS: installer/macos/install.sh)" >&2
        exit 1
    fi
done

# Der Testbetrieb läuft nur an 127.0.0.1. Den Heimnetz-Betrieb über HTTPS (E-49) richtet
# install.sh ein und startet ihn auch; ausprobieren.sh ließe sonst den Dienst „https“ mitlaufen.
profile="${COMPOSE_PROFILES-}"
[ -n "$profile" ] || profile="$(sed -n 's/^COMPOSE_PROFILES=//p' .env 2>/dev/null | tail -n 1)"
case ",$profile," in
    *,heimnetz,*)
        echo "Diese Installation läuft im Heimnetz über HTTPS (COMPOSE_PROFILES=heimnetz). Der" >&2
        echo "Testbetrieb mit ausprobieren.sh läuft nur an 127.0.0.1 und hört deshalb auf." >&2
        echo "Starten: installer/linux/install.sh (macOS: installer/macos/install.sh)" >&2
        exit 1
        ;;
esac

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
# Markierung des Sicherungsziels (Fachkonzept 11.1): Gesichert wird nur in ein Ziel, in dem sie
# liegt. So landet keine Sicherung unbemerkt in einem leeren Ordner auf der Systemplatte, wenn
# Platte oder NAS nicht eingehängt sind. Ohne personenbezogene Daten; eine vorhandene bleibt.
MARKIERUNG="finanzmanager-sicherungsziel.txt"
markiere_ziel() {
    [ -f "$1/$MARKIERUNG" ] && return 0
    {
        echo "Ziel der Sicherungen des Finanzmanagers (README, „Sichern“)."
        echo "Der Finanzmanager sichert nur in einen Ordner, in dem diese Datei liegt. Fehlt sie,"
        echo "gilt das Ziel als nicht eingehängt oder falsch gewählt, und es wird nicht gesichert."
        echo "Bitte nicht löschen."
    } > "$1/$MARKIERUNG"
}
markiere_ziel "$ziel"
docker compose up --build --detach --wait
port="$(sed -n 's/^FINANZMANAGER_PORT=//p' .env)"
echo
echo "Der Finanzmanager läuft: http://127.0.0.1:${port:-8080}"
echo "Sicherungen: täglich und nach jeder Änderung an Passwort oder Wiederherstellungsschlüssel nach $ziel"
echo "Beispielakte GK-0001 (nach Wahl des Bundeslands): docker compose exec backend python -m app.module.verbindlichkeiten.beispiel"
echo "Stoppen: docker compose down   Daten löschen: docker compose down --volumes"
