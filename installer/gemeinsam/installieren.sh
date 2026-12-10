# SPDX-License-Identifier: AGPL-3.0-or-later
# Gemeinsamer Teil der Installation unter Linux und macOS (Fachkonzept Kap. 11.2). Wird von
# installer/linux/install.sh und installer/macos/install.sh eingebunden, nicht selbst gestartet.
#
# Das einbindende Skript setzt vorher:
#   PLATTFORM_SKRIPT            sein Pfad im Installationsordner, für Meldungen
#   EMPFEHLUNG                  Satz zur empfohlenen Systemverschlüsselung
#   voraussetzungen_pruefen     prüft System und Docker; setzt docker_daten (Ordner der Docker-Daten)
#   ziel_eingehaengt ZIEL       bricht ab, wenn ZIEL auf einem nicht eingehängten Laufwerk läge
#   verschluesselt PFAD         0: verschlüsselt, 1: nicht, 2: nicht feststellbar
#   schlusshinweise             Hinweise nach dem Start, etwa zum Autostart von Docker
#
# Ablauf: Voraussetzungen prüfen, Geheimnisse erzeugen, Ziel und Uhrzeit der Sicherung
# festlegen, Container starten, Systemverschlüsselung prüfen (Kap. 11.1), Wiederherstellungsprobe
# mit dem Wiederherstellungsschlüssel über die erste Sicherung (Kap. 11.1). Liegt eine bilder.env
# bei (Archiv einer veröffentlichten Fassung, .github/workflows/veroeffentlichen.yml), lädt
# Compose die Images von ghcr.io über ihren Digest; sonst baut es sie aus dem Quellcode. Den
# ersten Benutzer und den Wiederherstellungsschlüssel legt die Oberfläche an. Wiederholbar: Eine
# vorhandene .env bleibt, nur Ziel und Uhrzeit ändern sich, wenn sie neu gewählt werden.

fehler() {
    printf '%s\n' "$@" >&2
    exit 1
}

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

hilfe() {
    cat <<EOF
Aufruf: $PLATTFORM_SKRIPT [--ziel ORDNER] [--uhrzeit HH:MM] [--ohne-rueckfragen]
                                   [--aus-quellcode]

  --ziel ORDNER       Ordner für die Sicherungen, etwa auf einer externen Platte oder einem NAS.
                      Vorgabe: der bisherige Ordner, beim ersten Mal ./sicherungen.
  --uhrzeit HH:MM     Uhrzeit der täglichen Sicherung. Vorgabe: die bisherige, sonst 03:30.
  --ohne-rueckfragen  Nicht fragen, sondern die Angaben und Vorgaben übernehmen.
  --aus-quellcode     Die Images aus dem Quellcode bauen, auch wenn eine bilder.env beiliegt.
EOF
}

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

installieren() {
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
                fehler "Unbekannte Angabe: $1" "Hilfe: $PLATTFORM_SKRIPT --help"
                ;;
        esac
    done

    [ -f docker-compose.yml ] || fehler "docker-compose.yml fehlt. Das Skript gehört in den Ordner installer des Finanzmanagers."

    echo "1. Voraussetzungen prüfen"
    docker_daten=""
    voraussetzungen_pruefen

    # Images einer veröffentlichten Fassung: nur die vier bekannten Zeilen, Images nur von
    # ghcr.io mit Digest. Alles andere bricht ab, bevor etwas geändert ist.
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
                echo "# Erzeugt von $PLATTFORM_SKRIPT. Nicht weitergeben."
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

    # Compose liest den Ordner aus der .env und hängt ihn als „ORDNER:/sicherungen“ ein.
    # Zeichen, die das eine oder das andere zerlegen würden, lehnt das Skript ab.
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

    # Ein NAS oder eine externe Platte, die gerade nicht eingehängt ist: Dann läge der Ordner auf
    # der Systemplatte, und die Sicherungen landeten unbemerkt dort.
    ziel_eingehaengt "$ziel"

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
    markiere_ziel "$ziel"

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
        echo "   Dokumente und die Sicherungen selbst (Fachkonzept Kap. 11.1)."
        echo "   $EMPFEHLUNG"
    fi
    if [ -n "$unklar" ]; then
        echo "   HINWEIS: Ob diese Ordner verschlüsselt liegen, ließ sich nicht feststellen:$unklar"
        echo "   Bitte selbst prüfen. $EMPFEHLUNG"
    fi
    if [ -z "$ungeschuetzt" ] && [ -z "$unklar" ]; then
        echo "   Datenbank und .env liegen auf verschlüsselten Laufwerken."
    fi

    port="$(aus_env FINANZMANAGER_PORT)"
    adresse="http://127.0.0.1:${port:-8080}"
    echo
    echo "Der Finanzmanager läuft: $adresse"
    echo "Dort legst du den Haushalt und deinen Zugang an. Den Wiederherstellungsschlüssel zeigt"
    echo "die Oberfläche einmal; schreib ihn auf und bewahre ihn getrennt vom Rechner auf."
    schlusshinweise
    echo
    wiederherstellungsprobe
}

# Jüngste Sicherung im Ziel, nur der Name; leer, wenn es keine gibt. Der Zeitstempel im Namen
# sortiert wie die Zeit; eine Sicherung im Entstehen heißt .finanzmanager-….neu und zählt nicht.
juengste_sicherung() {
    for datei in "$ziel"/finanzmanager-*.sicherung; do
        [ -f "$datei" ] && printf '%s\n' "${datei##*/}"
    done | tail -n 1
}

# Beweis, dass der aufgeschriebene Wiederherstellungsschlüssel die Sicherung öffnet (Kap. 11.1):
# Probe über die jüngste Sicherung, die nur den Schlüssel annimmt, nicht das Passwort. Der
# Schlüssel geht über die Tastatur ohne Echo an den Dienst werkzeug (wiederherstellen.sh), nie
# als Argument und nie in eine Datei. Ohne Rückfragen oder ohne Terminal entfällt die Probe.
wiederherstellungsprobe() {
    probe="./wiederherstellen.sh --nur-pruefen --nur-schluessel"
    echo "6. Wiederherstellungsprobe"
    if [ "$rueckfragen" = nein ] || [ ! -t 0 ]; then
        echo "   Entfällt hier. Sobald die erste Sicherung im Ziel liegt, prüft dieser Befehl, ob"
        echo "   dein aufgeschriebener Wiederherstellungsschlüssel sie öffnet:"
        echo "     $probe"
        return 0
    fi
    trap 'printf "\n%s\n%s\n" "Probe abgebrochen. Später, im Ordner $(pwd):" "  $probe" >&2; exit 130' INT
    name="$(juengste_sicherung)"
    if [ -n "$name" ]; then
        antwort="$(frage "   Probe mit deinem Wiederherstellungsschlüssel über die jüngste Sicherung? (j/n)" j)"
        case "$antwort" in
            [jJ]*) ;;
            *)
                trap - INT
                echo "   Später mit: $probe"
                return 0
                ;;
        esac
    else
        echo "   Leg jetzt im Browser ($adresse) den Haushalt und deinen Zugang an und bestätige"
        echo "   den Wiederherstellungsschlüssel. Danach sichert der Finanzmanager zum ersten Mal"
        echo "   nach $ziel; darauf wartet das Skript."
        echo "   Abbrechen mit Strg+C; die Probe dann später mit: $probe"
        while [ -z "$name" ]; do
            sleep 5
            name="$(juengste_sicherung)"
        done
        echo "   Erste Sicherung: $name"
    fi
    echo "   Gib deinen aufgeschriebenen Wiederherstellungsschlüssel ein; er erscheint nicht am Bildschirm."
    # Exit-Code 3: Der Schlüssel öffnet die Sicherung nicht (python -m app.kern.sicherung). Jeder
    # andere Fehlschlag (Befunde des Prüflaufs, ungültige Sicherung, Docker) liegt nicht am
    # Schlüssel; dann kein Rat zu einem neuen.
    status=0
    ./wiederherstellen.sh --nur-pruefen --nur-schluessel "$ziel/$name" || status=$?
    trap - INT
    if [ "$status" -eq 3 ]; then
        fehler "Die Probe ist gescheitert: Der eingegebene Wiederherstellungsschlüssel öffnet die Sicherung nicht." \
            "Bitte den aufgeschriebenen Schlüssel prüfen und die Probe wiederholen:" \
            "  $probe" \
            "Stimmt er nicht, im Browser unter „Zugang“ einen neuen Wiederherstellungsschlüssel anlegen."
    elif [ "$status" -ne 0 ]; then
        fehler "Die Probe ist gescheitert, siehe Meldung oben. Das liegt nicht an deinem Wiederherstellungsschlüssel." \
            "Wiederholen mit:" "  $probe"
    fi
    echo "   Probe bestanden: Dein Wiederherstellungsschlüssel öffnet die Sicherung."
}
