#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Testbetrieb starten (README, „Ausprobieren“): legt beim ersten Mal eine .env mit zufälligen
# Passwörtern und dem Einmalcode für die Einrichtung an, baut die Images aus dem Quellcode und
# startet alles im Hintergrund.
set -eu
cd "$(dirname "$0")"
# Markierung des Sicherungsziels und Prüfung auf ein nicht eingehängtes Laufwerk, gemeinsam mit
# dem Installer.
. installer/gemeinsam/sicherungsziel.sh
# Einmalcode für die Einrichtung des Haushalts (Fachkonzept 11.2), gemeinsam mit dem Installer.
. installer/gemeinsam/einmalcode.sh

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

# Ziel der Sicherungen wie in docker-compose.yml: aus der Umgebung, sonst aus .env, sonst
# ./sicherungen. Ohne Markierung (Fachkonzept 11.1) prüft das Skript, bevor es etwas ändert:
# Ein Ziel auf einem nicht eingehängten Laufwerk lehnt es ab, wie install.sh. Fehlt das Ziel,
# legt es nur die Vorgabe ./sicherungen an; ein selbst gewähltes Ziel, das fehlt, deutet auf eine
# Platte oder ein NAS, die gerade nicht eingehängt sind.
ziel="${FINANZMANAGER_SICHERUNGSZIEL:-$(sed -n 's/^FINANZMANAGER_SICHERUNGSZIEL=//p' .env 2>/dev/null | tail -n 1)}"
ziel="${ziel:-./sicherungen}"
case "$ziel" in
    ./sicherungen | ./sicherungen/ | sicherungen | sicherungen/) vorgabe=ja ;;
    *) vorgabe=nein ;;
esac
if [ ! -f "$ziel/$MARKIERUNG" ]; then
    if ! ziel_eingehaengt "$ziel"; then
        echo "Unter $laufwerk ist kein Laufwerk eingehängt; die Sicherungen landeten auf der Systemplatte." >&2
        echo "$einhaengen und starte ausprobieren.sh erneut." >&2
        exit 1
    fi
    if [ ! -d "$ziel" ] && [ "$vorgabe" = nein ]; then
        echo "Ziel fehlt: Ist die Platte oder das NAS eingehängt?" >&2
        echo "  FINANZMANAGER_SICHERUNGSZIEL=$ziel" >&2
        echo "Ein neues Ziel bitte selbst anlegen; ausprobieren.sh legt nur ./sicherungen an." >&2
        exit 1
    fi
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
# Auch eine .env aus der Zeit vor dem Einmalcode bekommt ihn; ein vorhandener bleibt.
einmalcode="$(einmalcode_der_installation)"
if [ -z "$einmalcode" ]; then
    if ! einmalcode="$(neuer_einmalcode)"; then
        echo "Der Einmalcode für die Einrichtung ließ sich nicht erzeugen." >&2
        exit 1
    fi
    {
        echo "# Einmalcode für die Einrichtung des Haushalts; gilt, bis er eingerichtet ist."
        echo "FINANZMANAGER_EINMALCODE=$einmalcode"
    } >> .env
fi

# Fehlt die Vorgabe ./sicherungen, anlegen, damit sie diesem Benutzer gehört und nicht Docker.
if [ ! -d "$ziel" ]; then
    mkdir -p "$ziel"
    chmod 700 "$ziel"
fi
markiere_ziel "$ziel"
docker compose up --build --detach --wait
# Port wie in docker-compose.yml: aus der Umgebung, sonst aus .env, sonst 8080.
port="${FINANZMANAGER_PORT:-$(sed -n 's/^FINANZMANAGER_PORT=//p' .env | tail -n 1)}"
echo
echo "Der Finanzmanager läuft: http://127.0.0.1:${port:-8080}"
zeige_einmalcode "$einmalcode"
echo "Sicherungen: täglich und nach jeder Änderung an Passwort oder Wiederherstellungsschlüssel nach $ziel"
echo "Beispielakte GK-0001 (nach Wahl des Bundeslands): docker compose exec backend python -m app.module.verbindlichkeiten.beispiel"
echo "Stoppen: docker compose down   Daten löschen: docker compose down --volumes"
