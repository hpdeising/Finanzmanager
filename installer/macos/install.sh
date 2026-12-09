#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Installation unter macOS (Fachkonzept Kap. 11.2, README „Installieren unter macOS“).
#
# Prüft Docker Desktop oder OrbStack und Docker Compose. Fehlt Docker, bietet das Skript die
# Downloadseite an und hört auf; installiert wird nichts. Den Rest erledigt der gemeinsame Teil
# in installer/gemeinsam/installieren.sh; hier steht, was nur macOS betrifft: wo die
# Docker-Befehle liegen, Laufwerke unter /Volumes, FileVault.
set -eu

DOWNLOAD_DOCKER_DESKTOP="https://docs.docker.com/desktop/setup/install/mac-install/"
DOWNLOAD_ORBSTACK="https://orbstack.dev/download"

PLATTFORM_SKRIPT="installer/macos/install.sh"
EMPFEHLUNG="Empfohlen ist FileVault: Systemeinstellungen › Datenschutz & Sicherheit › FileVault."

voraussetzungen_pruefen() {
    [ "$(uname -s)" = Darwin ] || fehler "Dieses install.sh ist für macOS. Für Linux und Windows: README."
    # Docker Desktop und OrbStack legen den Befehl docker je nach Einstellung an Orte, die nicht
    # im PATH stehen; /usr/local/bin und /opt/homebrew/bin stehen dort ohnehin.
    if ! command -v docker > /dev/null 2>&1; then
        for ort in "$HOME/.docker/bin" "$HOME/.orbstack/bin" \
            /Applications/Docker.app/Contents/Resources/bin; do
            if [ -x "$ort/docker" ]; then
                PATH="$PATH:$ort"
                export PATH
                break
            fi
        done
    fi
    if ! command -v docker > /dev/null 2>&1; then
        printf '%s\n' "Docker fehlt. Der Finanzmanager läuft in Docker Desktop oder OrbStack:" \
            "  1  Docker Desktop: $DOWNLOAD_DOCKER_DESKTOP" \
            "  2  OrbStack:       $DOWNLOAD_ORBSTACK" >&2
        if [ "$rueckfragen" = ja ] && command -v open > /dev/null 2>&1; then
            printf '%s' "Downloadseite öffnen? 1, 2 oder Eingabetaste für keine: " >&2
            wahl=""
            read -r wahl || true
            case "$wahl" in
                1) open "$DOWNLOAD_DOCKER_DESKTOP" || true ;;
                2) open "$DOWNLOAD_ORBSTACK" || true ;;
            esac
        fi
        fehler "Nach der Installation Docker Desktop oder OrbStack einmal starten, dann install.sh erneut aufrufen."
    fi
    if ! docker compose version > /dev/null 2>&1; then
        fehler "Docker Compose fehlt. Docker Desktop und OrbStack bringen es mit; bitte auf die aktuelle Fassung aktualisieren." \
            "Danach install.sh erneut starten."
    fi
    if ! system="$(docker info --format '{{.OperatingSystem}}' 2> /dev/null)"; then
        fehler "Docker antwortet nicht. Bitte Docker Desktop oder OrbStack starten und warten, bis es bereit ist." \
            "Danach install.sh erneut starten."
    fi
    # Beide halten Images, Container und Datenbank in einer virtuellen Platte in der Library.
    docker_daten="$HOME/Library"
    echo "   Docker (${system:-unbekannt}) und Compose sind da."
}

# Eine externe Platte oder ein NAS unter /Volumes, das gerade nicht eingehängt ist.
ziel_eingehaengt() {
    case "$1" in
        /Volumes/?*) ;;
        *) return 0 ;;
    esac
    rest="${1#/Volumes/}"
    laufwerk="/Volumes/${rest%%/*}"
    # „/Volumes/Macintosh HD“ ist ein Verweis auf die Systemplatte, kein eigenes Laufwerk.
    [ ! -L "$laufwerk" ] || return 0
    if ! mount | grep -Fq " on $laufwerk ("; then
        fehler "Unter $laufwerk ist kein Laufwerk eingehängt; die Sicherungen landeten auf der Systemplatte." \
            "Schließ die Platte an oder verbinde das NAS im Finder und starte install.sh erneut."
    fi
}

# 0: auf einem Laufwerk mit FileVault oder anderer Verschlüsselung, 1: nicht, 2: nicht
# feststellbar (etwa auf einem NAS).
verschluesselt() {
    command -v diskutil > /dev/null 2>&1 || return 2
    # df -P: Einhängepunkt ist alles nach der Spalte mit dem Füllstand („45%“).
    einhaengepunkt="$(df -P "$1" 2> /dev/null | awk 'NR == 2 { sub(/^.*%[ ]+/, ""); print }')"
    [ -n "$einhaengepunkt" ] || return 2
    info="$(diskutil info "$einhaengepunkt" 2> /dev/null)" || return 2
    antwort="$(printf '%s\n' "$info" | awk -F: '
        /^[ \t]*FileVault:/ { filevault = $2 }
        /^[ \t]*Encrypted:/ { verschluesselt = $2 }
        END { w = (filevault != "" ? filevault : verschluesselt); gsub(/[ \t]/, "", w); print w }
    ')"
    case "$antwort" in
        Yes) return 0 ;;
        No) return 1 ;;
        *) return 2 ;;
    esac
}

schlusshinweise() {
    echo "Die tägliche Sicherung läuft nur, solange Docker Desktop oder OrbStack läuft; eine"
    echo "verpasste Sicherung holt der Finanzmanager nach, sobald Docker wieder läuft. Damit Docker"
    echo "mit der Anmeldung startet, dort „Beim Anmelden starten“ einschalten."
}

cd "$(dirname "$0")/../.."
[ -f installer/gemeinsam/installieren.sh ] || {
    echo "installer/gemeinsam/installieren.sh fehlt. install.sh gehört in den Ordner installer/macos des Finanzmanagers." >&2
    exit 1
}
. installer/gemeinsam/installieren.sh
installieren "$@"
