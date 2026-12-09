#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Installation unter Linux (Fachkonzept Kap. 11.2, README „Installieren unter Linux“).
#
# Prüft Docker Engine und Compose, installiert sie aber nicht: Fehlt etwas, nennt das Skript die
# offizielle Anleitung und hört auf (Entscheidung vom 09.12.2026). Den Rest erledigt der
# gemeinsame Teil in installer/gemeinsam/installieren.sh; hier steht, was nur Linux betrifft:
# Docker-Dienst, Einhängepunkte unter /mnt und /media, LUKS.
set -eu

ANLEITUNG_ENGINE="https://docs.docker.com/engine/install/"
ANLEITUNG_COMPOSE="https://docs.docker.com/compose/install/linux/"
ANLEITUNG_OHNE_ROOT="https://docs.docker.com/engine/install/linux-postinstall/"

PLATTFORM_SKRIPT="installer/linux/install.sh"
EMPFEHLUNG="Empfohlen ist eine Festplattenverschlüsselung mit LUKS, die deine Distribution bei der Installation anbietet."

voraussetzungen_pruefen() {
    [ "$(uname -s)" = Linux ] || fehler "install.sh ist für Linux. Für macOS und Windows: README."
    if ! command -v docker > /dev/null 2>&1; then
        fehler "Docker Engine fehlt. Bitte nach der offiziellen Anleitung für deine Distribution installieren:" \
            "  $ANLEITUNG_ENGINE" \
            "Danach install.sh erneut starten."
    fi
    if ! docker compose version > /dev/null 2>&1; then
        fehler "Docker Compose fehlt. Bitte nach der offiziellen Anleitung installieren:" \
            "  $ANLEITUNG_COMPOSE" \
            "Danach install.sh erneut starten."
    fi
    if ! docker_daten="$(docker info --format '{{.DockerRootDir}}' 2> /dev/null)"; then
        antwort="$(docker info 2>&1 || true)"
        case "$antwort" in
            *"permission denied"* | *"Permission denied"*)
                fehler "Docker läuft, aber dein Benutzer darf es nicht verwenden. Anleitung:" \
                    "  $ANLEITUNG_OHNE_ROOT" \
                    "Danach install.sh erneut starten."
                ;;
            *)
                fehler "Docker antwortet nicht. Läuft der Dienst? Etwa: sudo systemctl start docker" \
                    "Danach install.sh erneut starten."
                ;;
        esac
    fi
    echo "   Docker Engine und Compose sind da."
}

# Ein NAS oder eine externe Platte unter /mnt oder /media, die gerade nicht eingehängt ist.
ziel_eingehaengt() {
    case "$1" in
        /mnt/*) basis="/mnt/" ;;
        /media/*) basis="/media/" ;;
        /run/media/*) basis="/run/media/*/" ;;
        *) return 0 ;;
    esac
    command -v findmnt > /dev/null 2>&1 || return 0
    vorhanden="$1"
    while [ ! -e "$vorhanden" ]; do
        vorhanden="$(dirname "$vorhanden")"
    done
    einhaengepunkt="$(findmnt -n -o TARGET -T "$vorhanden" 2> /dev/null || true)"
    # $basis ist ungequotet ein Muster (/run/media/BENUTZER/).
    case "$einhaengepunkt" in
        $basis?*) ;;
        *)
            fehler "Unter $1 ist kein Laufwerk eingehängt; die Sicherungen landeten auf der Systemplatte." \
                "Häng das NAS oder die Platte ein und starte install.sh erneut."
            ;;
    esac
}

# 0: auf einem mit dm-crypt (LUKS) verschlüsselten Laufwerk, 1: nicht, 2: nicht feststellbar.
verschluesselt() {
    command -v findmnt > /dev/null 2>&1 && command -v lsblk > /dev/null 2>&1 || return 2
    quelle="$(findmnt -n -o SOURCE -T "$1" 2> /dev/null)" || return 2
    # Btrfs nennt das Subvolume dahinter: /dev/mapper/system[/@home]
    quelle="${quelle%%\[*}"
    case "$quelle" in
        /dev/*) ;;
        *) return 2 ;;
    esac
    typen="$(lsblk -n -s -o TYPE "$quelle" 2> /dev/null)" || return 2
    case "$typen" in
        *crypt*) return 0 ;;
        *) return 1 ;;
    esac
}

schlusshinweise() {
    if command -v systemctl > /dev/null 2>&1 && [ "$(systemctl is-enabled docker 2> /dev/null || true)" = disabled ]; then
        echo "Docker startet nicht mit dem Rechner, dann fällt auch die tägliche Sicherung aus."
        echo "Einschalten: sudo systemctl enable docker"
    fi
}

cd "$(dirname "$0")/../.."
[ -f installer/gemeinsam/installieren.sh ] || {
    echo "installer/gemeinsam/installieren.sh fehlt. install.sh gehört in den Ordner installer/linux des Finanzmanagers." >&2
    exit 1
}
. installer/gemeinsam/installieren.sh
installieren "$@"
