#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Update unter Linux (Fachkonzept Kap. 11.2, „Ablauf eines Updates“; README „Aktualisieren“):
#
#   installer/linux/update.sh ~/Downloads/finanzmanager-v0.2.0.tar.gz
#
# Neben dem Archiv muss die Prüfsumme aus demselben Release liegen (….tar.gz.sha256).
#   1. Archiv prüfen und auspacken; ohne gültige Prüfsumme und bilder.env ändert sich nichts.
#   2. Backend, Oberfläche und Sicherungsdienst anhalten und sichern (sichern.sh).
#   3. Die bisherigen Dateien zur Seite legen, die neuen einspielen.
#   4. Neue Images über ihren Digest laden und starten; der Dienst „einrichtung“ migriert
#      dabei (das neue installer/linux/install.sh).
#   5. Funktionsprüfung: Fassung aus /api/info, Oberfläche erreichbar.
# Scheitert 3 bis 5, kehrt das Skript zur Vorversion zurück: alte Dateien, alte Images und,
# wenn der Dienst „einrichtung“ schon mit dem neuen Image lief, die Sicherung aus Schritt 2.
# Migrationen laufen nur vorwärts (Entscheidung vom 09.12.2026); das Zurückspielen fragt nach
# dem jetzigen Passwort oder Wiederherstellungsschlüssel.
#
# Das Skript ersetzt sich in Schritt 3 selbst. Damit die Shell dabei nicht die neue Datei
# weiterliest, steht alles in einer Funktion, die vollständig gelesen ist, bevor sie läuft;
# die letzte Zeile ruft sie auf und beendet die Shell in derselben Zeile.
set -eu

fehler() {
    printf '%s\n' "$@" >&2
    exit 1
}

hauptteil() {
    case "${1:-}" in
        -h | --help)
            echo "Aufruf: installer/linux/update.sh finanzmanager-<Fassung>.tar.gz"
            echo "Daneben muss finanzmanager-<Fassung>.tar.gz.sha256 aus demselben Release liegen."
            return 0
            ;;
    esac
    [ $# -eq 1 ] || fehler "Aufruf: installer/linux/update.sh finanzmanager-<Fassung>.tar.gz"
    archiv="$1"
    case "$archiv" in
        /*) ;;
        *) archiv="$(pwd)/$archiv" ;;
    esac
    [ -f "$archiv" ] || fehler "Das Archiv fehlt: $1"
    [ -f "$archiv.sha256" ] || fehler "Die Prüfsumme fehlt: $1.sha256" \
        "Sie liegt im Release neben dem Archiv."

    cd "$(dirname "$0")/../.."
    if [ ! -f docker-compose.yml ] || [ ! -f .env ]; then
        fehler "In $(pwd) ist kein Finanzmanager installiert (docker-compose.yml oder .env fehlt)." \
            "Zuerst installer/linux/install.sh."
    fi
    arbeit=".aktualisierung"
    if [ -e "$arbeit" ]; then
        fehler "Ein früheres Update ist nicht abgeschlossen: $(pwd)/$arbeit" \
            "Dort liegen unter vorher/ die Dateien der Vorversion. Bitte erst klären, dann löschen."
    fi

    echo "1. Archiv prüfen"
    erwartet="$(awk 'NR == 1 { print $1 }' "$archiv.sha256")"
    ist="$(sha256sum "$archiv" | awk '{ print $1 }')"
    if [ -z "$erwartet" ] || [ "$erwartet" != "$ist" ]; then
        fehler "Die Prüfsumme stimmt nicht. Bitte Archiv und Prüfsumme neu laden."
    fi
    (umask 077 && mkdir "$arbeit")
    mkdir "$arbeit/neu" "$arbeit/vorher"
    if ! tar -xzf "$archiv" -C "$arbeit/neu" 2> /dev/null; then
        rm -rf "$arbeit"
        fehler "Das Archiv lässt sich nicht auspacken."
    fi
    set -- "$arbeit"/neu/finanzmanager-v*
    if [ $# -ne 1 ] || [ ! -f "$1/bilder.env" ] || [ ! -f "$1/installer/linux/install.sh" ]; then
        rm -rf "$arbeit"
        fehler "Das Archiv ist keine veröffentlichte Fassung (bilder.env oder install.sh fehlt)."
    fi
    neu="$1"
    neu_fassung="$(sed -n 's/^FINANZMANAGER_VERSION=//p' "$neu/bilder.env" | tail -n 1)"
    neu_backend="$(sed -n 's/^FINANZMANAGER_BACKEND_BILD=//p' "$neu/bilder.env" | tail -n 1)"
    if [ -z "$neu_fassung" ] || [ -z "$neu_backend" ]; then
        rm -rf "$arbeit"
        fehler "bilder.env im Archiv ist unvollständig."
    fi
    alt_fassung="$(sed -n 's/^FINANZMANAGER_VERSION=//p' .env | tail -n 1)"
    echo "   ${alt_fassung:-aus dem Quellcode gebaut} → $neu_fassung"

    echo "2. Sichern"
    # Ziel wie in docker-compose.yml: aus der Umgebung, sonst aus der .env, sonst ./sicherungen.
    ziel="${FINANZMANAGER_SICHERUNGSZIEL:-$(sed -n 's/^FINANZMANAGER_SICHERUNGSZIEL=//p' .env | tail -n 1)}"
    ziel="${ziel:-./sicherungen}"
    juengste() {
        for datei in "$ziel"/finanzmanager-*.sicherung; do
            [ -f "$datei" ] && basename "$datei"
        done | sort | tail -n 1
    }
    bisher="$(juengste)"
    # Nach der Sicherung soll niemand mehr etwas ändern, was das Zurückspielen verlöre.
    docker compose stop frontend backend sicherung || true
    if ! ./sichern.sh; then
        docker compose up --detach --wait || true
        rm -rf "$arbeit"
        fehler "Die Sicherung ist gescheitert; nichts wurde geändert, der Finanzmanager läuft weiter."
    fi
    sicherung="$(juengste)"
    if [ -z "$sicherung" ] || [ "$sicherung" = "$bisher" ]; then
        docker compose up --detach --wait || true
        rm -rf "$arbeit"
        fehler "In $ziel liegt keine neue Sicherung; nichts wurde geändert."
    fi
    echo "   $ziel/$sicherung"

    echo "3. Neue Fassung einspielen"
    # Alles außer dem Arbeitsordner und einem Ziel der Sicherungen im Installationsordner.
    case "$ziel" in
        /*) ohne_ziel="" ;;
        *) ohne_ziel="./${ziel#./}" ;;
    esac
    # Ein Ordner mit Leerzeichen bleibt ein Wort; deshalb zwei Aufrufe statt ${…:+…}.
    zur_seite() {
        if [ -n "$ohne_ziel" ]; then
            tar -cf - --exclude="./$arbeit" --exclude="$ohne_ziel" .
        else
            tar -cf - --exclude="./$arbeit" .
        fi
    }
    if ! zur_seite | tar -xf - -C "$arbeit/vorher"; then
        docker compose up --detach --wait || true
        rm -rf "$arbeit"
        fehler "Die bisherigen Dateien ließen sich nicht zur Seite legen; nichts wurde geändert."
    fi

    grund=""
    cp -a "$neu"/. . || grund="Die neuen Dateien ließen sich nicht einspielen"

    if [ -z "$grund" ]; then
        echo "4. Images laden und starten"
        installer/linux/install.sh --ohne-rueckfragen || grund="Laden oder Start der neuen Fassung ist gescheitert"
    fi

    if [ -z "$grund" ]; then
        echo "5. Funktionsprüfung"
        laufend="$(docker compose exec -T backend python -c 'import json, urllib.request; print(json.load(urllib.request.urlopen("http://127.0.0.1:8000/api/info", timeout=10))["version"])' 2> /dev/null || true)"
        if [ "v$laufend" != "$neu_fassung" ]; then
            grund="Das Backend meldet die Fassung „${laufend:-keine}“ statt ${neu_fassung#v}"
        elif ! docker compose exec -T frontend wget -q -O /dev/null http://127.0.0.1/ > /dev/null 2>&1; then
            grund="Die Oberfläche antwortet nicht"
        fi
    fi

    if [ -z "$grund" ]; then
        rm -rf "$arbeit"
        echo
        echo "Aktualisiert auf $neu_fassung. Die Sicherung von vorher: $ziel/$sicherung"
        return 0
    fi

    echo
    echo "$grund. Zurück zur Vorversion." >&2
    # Lief der Dienst „einrichtung“ mit dem neuen Image, kann er migriert haben. Lässt sich das
    # nicht feststellen, gilt es als migriert.
    migriert=ja
    einrichtung="$(docker compose ps --all --quiet einrichtung 2> /dev/null || true)"
    if [ -n "$einrichtung" ]; then
        bild="$(docker inspect --format '{{.Config.Image}}' "$einrichtung" 2> /dev/null || true)"
        if [ -n "$bild" ] && [ "$bild" != "$neu_backend" ]; then
            migriert=nein
        fi
    fi
    docker compose down || true
    # Dateien, die erst die neue Fassung mitbrachte (etwa bilder.env), gehören nicht zur
    # Vorversion; Docker Compose läse sonst zum Beispiel eine neue Override-Datei mit.
    (cd "$neu" && find . ! -type d) | while IFS= read -r datei; do
        [ -e "$arbeit/vorher/$datei" ] || [ -L "$arbeit/vorher/$datei" ] || rm -f "$datei"
    done
    cp -a "$arbeit/vorher"/. .
    if [ "$migriert" = ja ]; then
        echo "Die neue Fassung lief schon an der Datenbank; die Sicherung von vorher wird zurückgespielt." >&2
        if ! ./wiederherstellen.sh "$ziel/$sicherung"; then
            fehler "Das Zurückspielen ist gescheitert. Die Dateien der Vorversion sind zurück." \
                "Bitte erneut: ./wiederherstellen.sh $ziel/$sicherung" \
                "Die alten Dateien liegen zusätzlich unter $(pwd)/$arbeit/vorher."
        fi
    elif ! docker compose up --detach --wait; then
        fehler "Die Vorversion startet nicht. Protokolle: docker compose logs" \
            "Die alten Dateien liegen zusätzlich unter $(pwd)/$arbeit/vorher."
    fi
    rm -rf "$arbeit"
    fehler "Das Update ist gescheitert; die Vorversion ${alt_fassung:+$alt_fassung }läuft wieder."
}

hauptteil "$@"; exit
