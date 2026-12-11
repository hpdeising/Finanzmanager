# SPDX-License-Identifier: AGPL-3.0-or-later
# Ziel der Sicherungen (Fachkonzept 11.1): Markierung und Prüfung auf ein nicht eingehängtes
# Laufwerk. Eingebunden von installer/gemeinsam/installieren.sh und ausprobieren.sh, nicht selbst
# gestartet. Windows prüft ausprobieren.ps1 selbst.
#
#   markiere_ziel ZIEL      legt in ZIEL die Markierung an; eine vorhandene bleibt
#   ziel_eingehaengt ZIEL   Rückgabe 1, wenn ZIEL auf einem NAS oder einer externen Platte läge,
#                           die gerade nicht eingehängt ist: unter Linux unter /mnt, /media und
#                           /run/media, unter macOS unter /Volumes. Dann landeten die Sicherungen
#                           unbemerkt auf der Systemplatte. Setzt dafür laufwerk (der Ort für die
#                           Meldung) und einhaengen (der Ausweg, ohne Punkt). Sonst Rückgabe 0,
#                           auch wenn sich nichts feststellen lässt.

# Gesichert wird nur in ein Ziel, in dem die Markierung liegt. So landet keine Sicherung
# unbemerkt in einem leeren Ordner auf der Systemplatte, wenn Platte oder NAS nicht eingehängt
# sind. Ohne personenbezogene Daten.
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

ziel_eingehaengt() {
    case "$(uname -s)" in
        Linux) _ziel_eingehaengt_linux "$1" ;;
        Darwin) _ziel_eingehaengt_macos "$1" ;;
        *) return 0 ;;
    esac
}

# Linux: Der Einhängepunkt des Ziels muss unterhalb von /mnt, /media oder /run/media/BENUTZER
# liegen. Liegt er darüber (etwa /), ist dort nichts eingehängt.
_ziel_eingehaengt_linux() {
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
        $basis?*) return 0 ;;
    esac
    laufwerk="$1"
    einhaengen="Häng das NAS oder die Platte ein"
    return 1
}

# macOS: Das Laufwerk /Volumes/NAME muss in der Liste von mount stehen.
_ziel_eingehaengt_macos() {
    case "$1" in
        /Volumes/?*) ;;
        *) return 0 ;;
    esac
    rest="${1#/Volumes/}"
    laufwerk="/Volumes/${rest%%/*}"
    # „/Volumes/Macintosh HD“ ist ein Verweis auf die Systemplatte, kein eigenes Laufwerk.
    [ ! -L "$laufwerk" ] || return 0
    mount | grep -Fq " on $laufwerk (" && return 0
    einhaengen="Schließ die Platte an oder verbinde das NAS im Finder"
    return 1
}
