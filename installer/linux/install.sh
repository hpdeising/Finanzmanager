#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Installation unter Linux (Fachkonzept Kap. 11.2, README „Installieren unter Linux“).
#
# Prüft Docker Engine und Compose, installiert sie aber nicht: Fehlt etwas, nennt das Skript die
# offizielle Anleitung und hört auf (Entscheidung vom 09.12.2026). Danach erzeugt es die
# Geheimnisse, legt Ziel und Uhrzeit der Sicherung fest, startet die Container und prüft die
# Systemverschlüsselung (Kap. 11.1). Liegt eine bilder.env bei (Archiv einer veröffentlichten
# Fassung, .github/workflows/veroeffentlichen.yml), lädt Compose die Images von ghcr.io über
# ihren Digest; sonst baut es sie aus dem Quellcode. Den ersten Benutzer und den Wiederherstellungsschlüssel
# legt die Oberfläche an. Wiederholbar: Eine vorhandene .env bleibt, nur Ziel und Uhrzeit
# ändern sich, wenn sie neu gewählt werden.
set -eu

ANLEITUNG_ENGINE="https://docs.docker.com/engine/install/"
ANLEITUNG_COMPOSE="https://docs.docker.com/compose/install/linux/"
ANLEITUNG_OHNE_ROOT="https://docs.docker.com/engine/install/linux-postinstall/"

fehler() {
    printf '%s\n' "$@" >&2
    exit 1
}

hilfe() {
    cat <<'EOF'
Aufruf: installer/linux/install.sh [--ziel ORDNER] [--uhrzeit HH:MM] [--ohne-rueckfragen]
                                   [--aus-quellcode]

  --ziel ORDNER       Ordner für die Sicherungen, etwa auf einer externen Platte oder einem NAS.
                      Vorgabe: der bisherige Ordner, beim ersten Mal ./sicherungen.
  --uhrzeit HH:MM     Uhrzeit der täglichen Sicherung. Vorgabe: die bisherige, sonst 03:30.
  --ohne-rueckfragen  Nicht fragen, sondern die Angaben und Vorgaben übernehmen.
  --aus-quellcode     Die Images aus dem Quellcode bauen, auch wenn eine bilder.env beiliegt.
EOF
}

ziel=""
uhrzeit=""
rueckfragen=ja
quellcode=nein
while [ $# -gt 0 ]; do
    case "$1" in
        --ziel)
            [ $# -ge 2 ] || fehler "--ziel braucht einen Ordner."
            ziel="$2"
            [ -n "$ziel" ] || fehler "--ziel braucht einen Ordner."
            shift 2
            ;;
        --ziel=*)
            ziel="${1#--ziel=}"
            [ -n "$ziel" ] || fehler "--ziel braucht einen Ordner."
            shift
            ;;
        --uhrzeit)
            [ $# -ge 2 ] || fehler "--uhrzeit braucht eine Uhrzeit im Format HH:MM."
            uhrzeit="$2"
            [ -n "$uhrzeit" ] || fehler "--uhrzeit braucht eine Uhrzeit im Format HH:MM."
            shift 2
            ;;
        --uhrzeit=*)
            uhrzeit="${1#--uhrzeit=}"
            [ -n "$uhrzeit" ] || fehler "--uhrzeit braucht eine Uhrzeit im Format HH:MM."
            shift
            ;;
        --ohne-rueckfragen)
            rueckfragen=nein
            shift
            ;;
        --aus-quellcode)
            quellcode=ja
            shift
            ;;
        -h | --help)
            hilfe
            exit 0
            ;;
        *)
            fehler "Unbekannte Angabe: $1" "Hilfe: installer/linux/install.sh --help"
            ;;
    esac
done

cd "$(dirname "$0")/../.."
[ -f docker-compose.yml ] || fehler "docker-compose.yml fehlt. install.sh gehört in den Ordner installer/linux des Finanzmanagers."

# Fragt mit Vorgabe; ohne Eingabe, am Ende der Eingabe oder mit --ohne-rueckfragen gilt die
# Vorgabe.
frage() {
    if [ "$rueckfragen" = nein ]; then
        printf '%s\n' "$2"
        return
    fi
    printf '%s [%s]: ' "$1" "$2" >&2
    antwort=""
    read -r antwort || true
    printf '%s\n' "${antwort:-$2}"
}

# Wert aus der .env; die letzte Zeile gilt wie bei Compose.
aus_env() {
    sed -n "s/^$1=//p" .env | tail -n 1
}

# Setzt NAME=WERT in der .env: ersetzt die erste Zeile mit dem Namen, streicht weitere und
# hängt die Zeile an, wenn es keine gibt. Die Datei bleibt nur für diesen Benutzer lesbar.
setze_env() {
    (
        umask 077
        awk -v name="$1" -v wert="$2" '
            index($0, name "=") == 1 { if (!gesetzt) print name "=" wert; gesetzt = 1; next }
            { print }
            END { if (!gesetzt) print name "=" wert }
        ' .env > .env.neu
        mv .env.neu .env
    )
}

echo "1. Voraussetzungen prüfen"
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

# Images einer veröffentlichten Fassung: nur die vier bekannten Zeilen, Images nur von ghcr.io
# mit Digest. Alles andere bricht ab, bevor etwas geändert ist.
bilder=nein
if [ "$quellcode" = nein ] && [ -f bilder.env ]; then
    fassung=""
    backend_bild=""
    frontend_bild=""
    quellcode_url=""
    ist_bild() {
        printf '%s\n' "$1" | grep -Eqx 'ghcr\.io/[a-z0-9._/-]+@sha256:[0-9a-f]{64}'
    }
    while IFS= read -r zeile || [ -n "$zeile" ]; do
        wert="${zeile#*=}"
        case "$zeile" in
            "" | "#"*) ;;
            FINANZMANAGER_VERSION=*)
                printf '%s\n' "$wert" | grep -Eqx 'v[0-9]+\.[0-9]+\.[0-9]+((a|b|rc)[0-9]+)?' \
                    || fehler "bilder.env: ungültige Fassung: $wert"
                fassung="$wert"
                ;;
            FINANZMANAGER_BACKEND_BILD=*)
                ist_bild "$wert" || fehler "bilder.env: ungültiges Image: $wert"
                backend_bild="$wert"
                ;;
            FINANZMANAGER_FRONTEND_BILD=*)
                ist_bild "$wert" || fehler "bilder.env: ungültiges Image: $wert"
                frontend_bild="$wert"
                ;;
            FINANZMANAGER_QUELLCODE_URL=*)
                printf '%s\n' "$wert" | grep -Eqx 'https://[A-Za-z0-9./_+-]+' \
                    || fehler "bilder.env: ungültiger Link auf den Quellcode: $wert"
                quellcode_url="$wert"
                ;;
            *) fehler "bilder.env: unbekannte Zeile: $zeile" ;;
        esac
    done < bilder.env
    if [ -z "$fassung" ] || [ -z "$backend_bild" ] || [ -z "$frontend_bild" ] || [ -z "$quellcode_url" ]; then
        fehler "bilder.env ist unvollständig. Bitte das Archiv der Fassung neu laden oder mit --aus-quellcode bauen."
    fi
    bilder=ja
    echo "   Fassung $fassung mit Images von ghcr.io."
fi

echo "2. Geheimnisse erzeugen"
if [ -f .env ]; then
    echo "   Die vorhandene .env bleibt; ihre Passwörter passen zur Datenbank."
else
    zufall() { od -An -N24 -tx1 /dev/urandom | tr -d ' \n'; }
    (
        umask 077
        {
            echo "# Erzeugt von installer/linux/install.sh. Nicht weitergeben."
            echo "POSTGRES_PASSWORT=$(zufall)"
            echo "FINANZMANAGER_OWNER_PASSWORT=$(zufall)"
            echo "FINANZMANAGER_APP_PASSWORT=$(zufall)"
            echo "# Ordner für die Sicherungen (ohne Anführungszeichen) und Uhrzeit der täglichen"
            echo "# Sicherung (README, „Sichern“). Ändern: install.sh erneut starten."
            echo "FINANZMANAGER_SICHERUNGSZIEL=./sicherungen"
            echo "FINANZMANAGER_SICHERUNG_UHRZEIT=03:30"
        } > .env
    )
    echo "   Neue .env mit zufälligen Passwörtern angelegt."
fi

echo "3. Sicherung festlegen"
# Vorgaben wie in docker-compose.yml: aus der Umgebung, sonst aus der .env, sonst Vorgabe.
bisher_ziel="${FINANZMANAGER_SICHERUNGSZIEL:-$(aus_env FINANZMANAGER_SICHERUNGSZIEL)}"
bisher_uhrzeit="${FINANZMANAGER_SICHERUNG_UHRZEIT:-$(aus_env FINANZMANAGER_SICHERUNG_UHRZEIT)}"
[ -n "$ziel" ] || ziel="$(frage "   Ordner für die Sicherungen" "${bisher_ziel:-./sicherungen}")"
[ -n "$uhrzeit" ] || uhrzeit="$(frage "   Uhrzeit der täglichen Sicherung" "${bisher_uhrzeit:-03:30}")"

case "$uhrzeit" in
    [01][0-9]:[0-5][0-9] | 2[0-3]:[0-5][0-9]) ;;
    *) fehler "Uhrzeit im Format HH:MM erwartet, etwa 03:30: $uhrzeit" ;;
esac

# Compose liest den Ordner aus der .env und hängt ihn als „ORDNER:/sicherungen“ ein. Zeichen,
# die das eine oder das andere zerlegen würden, lehnt das Skript ab.
case "$ziel" in
    *[\"\'\$\#\\:]* | " "* | *" ")
        fehler "Der Ordner für die Sicherungen darf keine Anführungszeichen, kein \$, #, \\ oder :" \
            "und keine Leerzeichen am Anfang oder Ende enthalten: $ziel"
        ;;
esac
case "$ziel" in
    *"
"*) fehler "Der Ordner für die Sicherungen darf keinen Zeilenumbruch enthalten." ;;
esac
# Ohne / oder . am Anfang hielte Compose den Ordner für ein Docker-Volume.
case "$ziel" in
    "~") ziel="$HOME" ;;
    "~/"*) ziel="$HOME/${ziel#"~/"}" ;;
    /* | ./* | ../* | . | ..) ;;
    *) ziel="./$ziel" ;;
esac

# Ein NAS oder eine externe Platte unter /mnt oder /media, die gerade nicht eingehängt ist:
# Dann läge der Ordner auf der Systemplatte, und die Sicherungen landeten unbemerkt dort.
case "$ziel" in
    /mnt/*) basis="/mnt/" ;;
    /media/*) basis="/media/" ;;
    /run/media/*) basis="/run/media/*/" ;;
    *) basis="" ;;
esac
if [ -n "$basis" ] && command -v findmnt > /dev/null 2>&1; then
    vorhanden="$ziel"
    while [ ! -e "$vorhanden" ]; do
        vorhanden="$(dirname "$vorhanden")"
    done
    einhaengepunkt="$(findmnt -n -o TARGET -T "$vorhanden" 2> /dev/null || true)"
    # $basis ist ungequotet ein Muster (/run/media/BENUTZER/).
    case "$einhaengepunkt" in
        $basis?*) ;;
        *)
            fehler "Unter $ziel ist kein Laufwerk eingehängt; die Sicherungen landeten auf der Systemplatte." \
                "Häng das NAS oder die Platte ein und starte install.sh erneut."
            ;;
    esac
fi

# Fehlt das Ziel, anlegen, damit es diesem Benutzer gehört und nicht Docker.
if [ ! -d "$ziel" ]; then
    mkdir -p "$ziel" 2> /dev/null || fehler "Der Ordner $ziel lässt sich nicht anlegen."
    chmod 700 "$ziel"
fi
probe="$ziel/.finanzmanager-schreibprobe.$$"
if ! (: > "$probe") 2> /dev/null; then
    fehler "In $ziel darf dein Benutzer nicht schreiben."
fi
rm -f "$probe"

setze_env FINANZMANAGER_SICHERUNGSZIEL "$ziel"
setze_env FINANZMANAGER_SICHERUNG_UHRZEIT "$uhrzeit"
# Für Compose in diesem Aufruf: Eine abweichende Angabe aus der Umgebung gilt nicht mehr.
export FINANZMANAGER_SICHERUNGSZIEL="$ziel"
export FINANZMANAGER_SICHERUNG_UHRZEIT="$uhrzeit"
echo "   Sicherungen täglich um $uhrzeit Uhr nach $ziel"

echo "4. Container starten"
if [ "$bilder" = ja ]; then
    setze_env FINANZMANAGER_VERSION "$fassung"
    setze_env FINANZMANAGER_BACKEND_BILD "$backend_bild"
    setze_env FINANZMANAGER_FRONTEND_BILD "$frontend_bild"
    setze_env FINANZMANAGER_QUELLCODE_URL "$quellcode_url"
    export FINANZMANAGER_BACKEND_BILD="$backend_bild"
    export FINANZMANAGER_FRONTEND_BILD="$frontend_bild"
    export FINANZMANAGER_QUELLCODE_URL="$quellcode_url"
    if ! docker compose pull --quiet; then
        fehler "Die Images ließen sich nicht laden. Ist der Rechner online? Sonst: --aus-quellcode"
    fi
    start="--no-build"
else
    # Images einer früheren Fassung in der .env gelten nicht mehr; Compose baut lokal.
    for name in FINANZMANAGER_VERSION FINANZMANAGER_BACKEND_BILD FINANZMANAGER_FRONTEND_BILD; do
        [ -z "$(aus_env "$name")" ] || setze_env "$name" ""
    done
    export FINANZMANAGER_BACKEND_BILD=""
    export FINANZMANAGER_FRONTEND_BILD=""
    start="--build"
fi
if ! docker compose up "$start" --detach --wait; then
    fehler "Der Start ist gescheitert. Protokolle: docker compose logs"
fi

echo "5. Systemverschlüsselung prüfen"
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
ungeschuetzt=""
unklar=""
for pfad in "$docker_daten" "$(pwd)"; do
    status=0
    verschluesselt "$pfad" || status=$?
    case "$status" in
        0) ;;
        1) ungeschuetzt="$ungeschuetzt $pfad" ;;
        *) unklar="$unklar $pfad" ;;
    esac
done
if [ -n "$ungeschuetzt" ]; then
    echo "   WARNUNG: Nicht verschlüsselt:$ungeschuetzt"
    echo "   Die Datenbank liegt dort im Klartext; der Finanzmanager verschlüsselt nur die"
    echo "   Dokumente und die Sicherungen selbst (Fachkonzept Kap. 11.1). Empfohlen ist eine"
    echo "   Festplattenverschlüsselung mit LUKS, die deine Distribution bei der Installation anbietet."
fi
if [ -n "$unklar" ]; then
    echo "   HINWEIS: Ob diese Ordner verschlüsselt liegen, ließ sich nicht feststellen:$unklar"
    echo "   Bitte selbst prüfen; empfohlen ist eine Festplattenverschlüsselung mit LUKS."
fi
if [ -z "$ungeschuetzt" ] && [ -z "$unklar" ]; then
    echo "   Datenbank und .env liegen auf verschlüsselten Laufwerken."
fi

port="$(aus_env FINANZMANAGER_PORT)"
echo
echo "Der Finanzmanager läuft: http://127.0.0.1:${port:-8080}"
echo "Dort legst du den Haushalt und deinen Zugang an. Den Wiederherstellungsschlüssel zeigt"
echo "die Oberfläche einmal; schreib ihn auf und bewahre ihn getrennt vom Rechner auf."
if command -v systemctl > /dev/null 2>&1 && [ "$(systemctl is-enabled docker 2> /dev/null || true)" = disabled ]; then
    echo "Docker startet nicht mit dem Rechner, dann fällt auch die tägliche Sicherung aus."
    echo "Einschalten: sudo systemctl enable docker"
fi
