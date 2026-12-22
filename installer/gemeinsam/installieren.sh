# SPDX-License-Identifier: AGPL-3.0-or-later
# Gemeinsamer Teil der Installation unter Linux und macOS (Fachkonzept Kap. 11.2). Wird von
# installer/linux/install.sh und installer/macos/install.sh eingebunden, nicht selbst gestartet.
#
# Das einbindende Skript setzt vorher:
#   PLATTFORM_SKRIPT            sein Pfad im Installationsordner, für Meldungen
#   EMPFEHLUNG                  Satz zur empfohlenen Systemverschlüsselung
#   voraussetzungen_pruefen     prüft System und Docker; setzt docker_daten (Ordner der Docker-Daten)
#   DOCKER_AKTUALISIEREN        Satz, wie Docker auf eine neuere Fassung kommt
#   verschluesselt PFAD         0: verschlüsselt, 1: nicht, 2: nicht feststellbar
#   schlusshinweise             Hinweise nach dem Start, etwa zum Autostart von Docker
#
# Ablauf: Voraussetzungen prüfen, Geheimnisse erzeugen, Ziel und Uhrzeit der Sicherung
# festlegen, Erreichbarkeit festlegen (nur dieser Rechner oder Heimnetz über HTTPS, E-49),
# Container starten, Systemverschlüsselung prüfen (Kap. 11.1), Wiederherstellungsprobe mit dem
# Wiederherstellungsschlüssel über die erste Sicherung (Kap. 11.1). Liegt eine bilder.env bei
# (Archiv einer veröffentlichten Fassung, .github/workflows/veroeffentlichen.yml), lädt Compose
# die Images von ghcr.io über ihren Digest; sonst baut es sie aus dem Quellcode. Den ersten
# Benutzer und den Wiederherstellungsschlüssel legt die Oberfläche an, mit dem Einmalcode, den
# das Skript in die .env schreibt und nur im Terminal anzeigt (Kap. 11.2). Wiederholbar: Eine
# vorhandene .env bleibt, nur Ziel, Uhrzeit und Erreichbarkeit ändern sich, wenn sie neu gewählt
# werden; ein Wechsel der Erreichbarkeit fasst Datenbank, Dokumente und Sicherungen nicht an.
#
# Heimnetz über HTTPS (Fachkonzept 11.1, E-49): In der .env stehen dann COMPOSE_PROFILES=heimnetz
# (startet den Dienst „https“), FINANZMANAGER_COOKIE_SECURE=1, Rechnername, auf Wunsch die
# IP-Adresse, Port und Art des Zertifikats. Mit der eigenen Zertifizierungsstelle legt das Skript
# deren Stammzertifikat, nur den öffentlichen Teil, als finanzmanager-stammzertifikat.crt in den
# Installationsordner. Eigene Zertifikatsdateien prüft es vor dem Start.

fehler() {
    printf '%s\n' "$@" >&2
    exit 1
}

# Mindestfassungen für start_interval in den Gesundheitsprüfungen (docker-compose.yml). Ältere
# Fassungen von Docker Compose weisen den Schlüssel ab oder übergehen ihn, dann dauert jeder Start
# eine Minute länger; neuere brechen mit einer Docker Engine vor 25 ab.
MINDEST_ENGINE=25.0
MINDEST_COMPOSE=2.24

# Hauptnummer und Nebennummer einer Fassung wie „v2.24.6“ oder „27.3.1+dfsg1“: „2.24“; leer,
# wenn keine Fassung zu erkennen ist.
fassung_kurz() {
    printf '%s\n' "$1" | sed -n 's/^[^0-9]*\([0-9][0-9]*\)\.\([0-9][0-9]*\).*/\1.\2/p' | head -n 1
}

# 0, wenn die Fassung $1 mindestens $2 ist (beide als „Haupt.Neben“).
mindestens() {
    awk -v a="$1" -v b="$2" 'BEGIN {
        split(a, x, "."); split(b, y, ".")
        exit !(x[1] + 0 > y[1] + 0 || (x[1] + 0 == y[1] + 0 && x[2] + 0 >= y[2] + 0))
    }'
}

docker_fassungen_pruefen() {
    engine="$(docker version --format '{{.Server.Version}}' 2> /dev/null || true)"
    compose="$(docker compose version --short 2> /dev/null || true)"
    engine_kurz="$(fassung_kurz "$engine")"
    compose_kurz="$(fassung_kurz "$compose")"
    noetig="Nötig sind Docker Engine ${MINDEST_ENGINE%.0} und Docker Compose $MINDEST_COMPOSE oder neuer."
    if [ -z "$engine_kurz" ] || [ -z "$compose_kurz" ]; then
        echo "   HINWEIS: Die Fassung von Docker ließ sich nicht feststellen. $noetig"
        return 0
    fi
    if ! mindestens "$engine_kurz" "$MINDEST_ENGINE" || ! mindestens "$compose_kurz" "$MINDEST_COMPOSE"; then
        fehler "Docker ist zu alt: Docker Engine $engine, Docker Compose $compose. $noetig" \
            "$DOCKER_AKTUALISIEREN" \
            "Danach $PLATTFORM_SKRIPT erneut starten."
    fi
}

# Markierung des Ziels und Prüfung auf ein nicht eingehängtes Laufwerk, gemeinsam mit
# ausprobieren.sh.
. installer/gemeinsam/sicherungsziel.sh
# Einmalcode für die Einrichtung des Haushalts (Fachkonzept 11.2), gemeinsam mit ausprobieren.sh.
. installer/gemeinsam/einmalcode.sh

hilfe() {
    cat <<EOF
Aufruf: $PLATTFORM_SKRIPT [--ziel ORDNER] [--uhrzeit HH:MM] [--ohne-rueckfragen]
                                   [--aus-quellcode] [--netz lokal|heimnetz]
                                   [--rechnername NAME] [--ip ADRESSE|keine]
                                   [--https-port PORT] [--zertifikat eigene-ca|ORDNER]

  --ziel ORDNER       Ordner für die Sicherungen, etwa auf einer externen Platte oder einem NAS.
                      Vorgabe: der bisherige Ordner, beim ersten Mal ./sicherungen.
  --uhrzeit HH:MM     Uhrzeit der täglichen Sicherung. Vorgabe: die bisherige, sonst 03:30.
  --ohne-rueckfragen  Nicht fragen, sondern die Angaben und Vorgaben übernehmen.
  --aus-quellcode     Die Images aus dem Quellcode bauen, auch wenn eine bilder.env beiliegt.
  --netz lokal        Erreichbar nur auf diesem Rechner, unter http://127.0.0.1. Vorgabe: die
                      bisherige Wahl, beim ersten Mal lokal.
  --netz heimnetz     Erreichbar im Heimnetz, nur über HTTPS (README, „Betrieb im Heimnetz“).
                      Dazu gehören die folgenden Angaben:
  --rechnername NAME  Name des Rechners im Heimnetz, etwa finanzen.fritz.box. Pflicht beim
                      ersten Mal.
  --ip ADRESSE        Seine feste IPv4-Adresse, zusätzlich im Zertifikat; „keine“ entfernt sie.
  --https-port PORT   Port für HTTPS. Vorgabe: der bisherige, sonst 443.
  --zertifikat eigene-ca
                      Zertifikat von einer eigenen Zertifizierungsstelle, die der Finanzmanager
                      anlegt. Vorgabe beim ersten Mal.
  --zertifikat ORDNER Eigene Zertifikatsdateien zertifikat.pem und schluessel.pem aus ORDNER.
EOF
}

# Fragt mit Vorgabe; ohne Eingabe, am Ende der Eingabe oder mit --ohne-rueckfragen gilt die
# Vorgabe. Ohne Vorgabe fragt es ohne Klammern.
frage() {
    if [ "$rueckfragen" = nein ]; then
        printf '%s\n' "$2"
        return
    fi
    if [ -n "$2" ]; then
        printf '%s [%s]: ' "$1" "$2" >&2
    else
        printf '%s: ' "$1" >&2
    fi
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

# Compose liest einen Ordner aus der .env und hängt ihn als „ORDNER:/pfad“ ein. Zeichen, die das
# eine oder das andere zerlegen würden, lehnt das Skript ab; ohne / oder . am Anfang hielte
# Compose den Ordner für ein Docker-Volume. Setzt $ordner auf die Angabe für Compose.
ordner_fuer_compose() {
    ordner="$2"
    case "$ordner" in
        *[\"\'\$\#\\:]* | " "* | *" ")
            fehler "$1 darf keine Anführungszeichen, kein \$, #, \\ oder :" \
                "und keine Leerzeichen am Anfang oder Ende enthalten: $ordner"
            ;;
    esac
    einzeilig "$ordner" || fehler "$1 darf keinen Zeilenumbruch enthalten."
    case "$ordner" in
        "~") ordner="$HOME" ;;
        "~/"*) ordner="$HOME/${ordner#"~/"}" ;;
        /* | ./* | ../* | . | ..) ;;
        *) ordner="./$ordner" ;;
    esac
}

# Ob eine Angabe genau eine Zeile ist; grep -x prüft sonst nur einzelne Zeilen.
einzeilig() {
    case "$1" in
        *"
"*) return 1 ;;
    esac
}

angabe() {
    case "$1" in
        --netz) netz="$2" ;;
        --rechnername) rechnername="$2" ;;
        --ip) ip="$2" ;;
        --https-port) https_port="$2" ;;
        --zertifikat) zertifikat="$2" ;;
    esac
}

STAMMZERTIFIKAT="finanzmanager-stammzertifikat.crt"
# Stammzertifikat der eigenen Zertifizierungsstelle im Volume „zertifizierungsstelle“
# (Datenverzeichnis von Caddy, Unterordner pki/authorities/local). Daneben liegt sein privater
# Schlüssel root.key; der bleibt im Volume.
CA_STAMM="/data/caddy/pki/authorities/local/root.crt"

# Rechnername für Zertifikat und Adresse: Buchstaben, Ziffern und Bindestriche je Stufe, Stufen
# durch Punkte getrennt, höchstens 253 Zeichen; keine IP-Adresse (dafür --ip) und kein localhost.
pruefe_rechnername() {
    stufe='[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?'
    if ! einzeilig "$1" || [ ${#1} -gt 253 ] || ! printf '%s\n' "$1" | grep -Eqx "$stufe(\.$stufe)*"; then
        fehler "Ungültiger Rechnername: $1" \
            "Erlaubt sind Buchstaben, Ziffern und Bindestriche, Stufen durch Punkte getrennt, etwa finanzen.fritz.box."
    fi
    if printf '%s\n' "$1" | grep -Eqx '[0-9.]+'; then
        fehler "Als Rechnername bitte den Namen angeben, etwa finanzen.fritz.box; die IP-Adresse gehört zu --ip."
    fi
    case "$1" in
        localhost | *.localhost)
            fehler "localhost ist kein Name im Heimnetz. Für nur diesen Rechner: --netz lokal"
            ;;
    esac
}

ist_ipv4() {
    oktett='(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])'
    einzeilig "$1" && printf '%s\n' "$1" | grep -Eqx "$oktett\.$oktett\.$oktett\.$oktett"
}

# Ob die alternativen Namen eines Zertifikats (Ausgabe von openssl x509 -text, etwa
# „DNS:finanzen.fritz.box, IP Address:192.168.178.20“) den Namen (Art name) oder die IP-Adresse
# (Art ip) enthalten. Ein Platzhalter wie *.fritz.box gilt wie im Browser für genau eine Stufe.
nennt() {
    printf '%s\n' "$3" | awk -v art="$1" -v gesucht="$2" '
        BEGIN { RS = ","; gefunden = 0 }
        {
            gsub(/^[ \t\n]+|[ \t\n]+$/, "")
            if (art == "ip") {
                if ($0 == "IP Address:" gesucht) gefunden = 1
                next
            }
            if (substr($0, 1, 4) != "DNS:") next
            muster = tolower(substr($0, 5))
            punkt = index(gesucht, ".")
            if (muster == gesucht) gefunden = 1
            else if (substr(muster, 1, 2) == "*." && punkt > 0 && substr(gesucht, punkt + 1) == substr(muster, 3)) gefunden = 1
        }
        END { exit gefunden ? 0 : 1 }
    '
}

# Eigene Zertifikatsdateien vor dem Start prüfen (E-49): vorhanden, Schlüssel nur für den
# Benutzer zugänglich und ohne Passwort, Zertifikat und Schlüssel gehören zusammen, das
# Zertifikat ist nicht abgelaufen und nennt den Rechnernamen, auf Wunsch auch die IP-Adresse.
# Sonst hört das Skript auf, bevor es etwas ändert.
pruefe_zertifikatsdateien() {
    zert="$1/zertifikat.pem"
    schluessel="$1/schluessel.pem"
    [ -d "$1" ] || fehler "Den Ordner mit den Zertifikatsdateien gibt es nicht: $1"
    [ -f "$zert" ] || fehler "In $1 fehlt zertifikat.pem: das Zertifikat im PEM-Format, auf Wunsch mit Zwischenzertifikaten."
    [ -f "$schluessel" ] || fehler "In $1 fehlt schluessel.pem: der private Schlüssel im PEM-Format, ohne Passwort."
    # Zeichen 5 bis 10 der Rechte: Gruppe und andere. -L: die Datei, nicht ein Verweis darauf.
    rechte="$(ls -lnL "$schluessel" | cut -c5-10)"
    if [ "$rechte" != "------" ]; then
        fehler "schluessel.pem ist auch für andere Benutzer zugänglich. Bitte nur für dich freigeben:" \
            "  chmod 600 $schluessel" "Danach $PLATTFORM_SKRIPT erneut starten."
    fi
    [ -r "$schluessel" ] || fehler "schluessel.pem ist für deinen Benutzer nicht lesbar: $schluessel"
    command -v openssl > /dev/null 2>&1 \
        || fehler "Für die Prüfung der Zertifikatsdateien fehlt openssl. Unter Debian und Ubuntu: sudo apt install openssl"
    openssl x509 -in "$zert" -noout > /dev/null 2>&1 \
        || fehler "zertifikat.pem ist kein Zertifikat im PEM-Format: $zert"
    # -passin pass: verhindert eine Rückfrage. Ein Schlüssel mit Passwort scheitert hier, weil der
    # HTTPS-Dienst kein Passwort eingeben kann.
    if ! schluessel_oeffentlich="$(openssl pkey -in "$schluessel" -pubout -passin pass: 2> /dev/null)"; then
        fehler "schluessel.pem ist kein privater Schlüssel im PEM-Format ohne Passwort: $schluessel"
    fi
    zert_oeffentlich="$(openssl x509 -in "$zert" -noout -pubkey 2> /dev/null || true)"
    if [ -z "$zert_oeffentlich" ] || [ "$zert_oeffentlich" != "$schluessel_oeffentlich" ]; then
        fehler "zertifikat.pem und schluessel.pem gehören nicht zusammen."
    fi
    if ! openssl x509 -in "$zert" -noout -checkend 0 > /dev/null 2>&1; then
        fehler "zertifikat.pem ist abgelaufen ($(openssl x509 -in "$zert" -noout -enddate 2> /dev/null | sed 's/^notAfter=//'))." \
            "Bitte ein neues Zertifikat in $1 ablegen und $PLATTFORM_SKRIPT erneut starten."
    fi
    namen="$(openssl x509 -in "$zert" -noout -text 2> /dev/null \
        | awk '/X509v3 Subject Alternative Name/ { getline; sub(/^[ \t]+/, ""); print; exit }')"
    if ! nennt name "$rechnername" "$namen"; then
        fehler "zertifikat.pem gilt nicht für $rechnername. Es nennt: ${namen:-keinen Namen}" \
            "Browser prüfen nur die alternativen Namen (Subject Alternative Name), nicht den Common Name."
    fi
    if [ -n "$ip" ] && ! nennt ip "$ip" "$namen"; then
        fehler "zertifikat.pem gilt nicht für die IP-Adresse $ip. Es nennt: $namen" \
            "Entweder ein Zertifikat mit der Adresse ablegen oder ohne IP-Adresse installieren (--ip keine)."
    fi
    if ! openssl x509 -in "$zert" -noout -checkend 2592000 > /dev/null 2>&1; then
        echo "   HINWEIS: zertifikat.pem läuft in weniger als 30 Tagen ab. Dann ein neues ablegen und"
        echo "   $PLATTFORM_SKRIPT erneut starten."
    fi
}

# Stammzertifikat der eigenen Zertifizierungsstelle aus dem Dienst „https“ in den
# Installationsordner, nur den öffentlichen Teil, dazu sein SHA-256-Fingerabdruck zum Vergleich
# auf den Geräten. Caddy legt die Zertifizierungsstelle beim ersten Start an.
hole_stammzertifikat() {
    neu="$STAMMZERTIFIKAT.neu"
    versuch=1
    until docker compose exec -T https cat "$CA_STAMM" > "$neu" 2> /dev/null \
        && grep -q -e "-----BEGIN CERTIFICATE-----" "$neu"; do
        if [ "$versuch" -ge 30 ]; then
            rm -f "$neu"
            fehler "Das Stammzertifikat der eigenen Zertifizierungsstelle ließ sich nicht holen." \
                "Protokolle: docker compose logs https"
        fi
        versuch=$((versuch + 1))
        sleep 2 || true
    done
    if grep -q "PRIVATE KEY" "$neu"; then
        rm -f "$neu"
        fehler "Statt des Stammzertifikats kam ein privater Schlüssel; nichts wurde abgelegt."
    fi
    stamm_neu=nein
    if [ -f "$STAMMZERTIFIKAT" ] && [ "$(cat "$STAMMZERTIFIKAT")" != "$(cat "$neu")" ]; then
        stamm_neu=ja
    fi
    chmod 644 "$neu"
    mv "$neu" "$STAMMZERTIFIKAT"
    fingerabdruck="$(docker compose exec -T https sh -c "sed '/-----/d' $CA_STAMM | base64 -d | sha256sum" \
        | awk '{ print toupper($1) }' | sed 's/../&:/g; s/:$//')"
}

# Konnte der Dienst „https“ seinen Port nicht öffnen, nennt das Skript Port und Ausweg statt nur
# „Der Start ist gescheitert“. Den Grund hält Docker am angelegten, nicht gestarteten Container
# fest (State.Error): belegt (Linux: „address already in use“, ein anderer Container: „port is
# already allocated“) oder nicht erlaubt (Docker ohne Root: „cannot expose privileged port“,
# sonst „bind: permission denied“). Die .env nennt dann schon den Heimnetz-Betrieb; ein erneuter
# Aufruf mit anderem Port oder mit --netz lokal geht ohne Handarbeit. Andere Gründe: zurück, und
# es bleibt bei der allgemeinen Meldung.
https_startfehler() {
    container="$(docker compose ps --all --quiet https 2> /dev/null || true)"
    [ -n "$container" ] || return 0
    startfehler="$(docker inspect --format '{{.State.Error}}' "$container" 2> /dev/null || true)"
    case "$startfehler" in
        *"address already in use"* | *"port is already allocated"*)
            meldung="Port $https_port für HTTPS ist auf diesem Rechner schon belegt, etwa von einem anderen Webserver."
            ;;
        *"privileged port"* | *"bind: permission denied"*)
            meldung="Port $https_port für HTTPS darf Docker hier nicht öffnen: Ports unter 1024 brauchen Rechte, die etwa Docker ohne Root nicht hat."
            ;;
        *) return 0 ;;
    esac
    fehler "Der Start ist gescheitert. $meldung" \
        "Ausweg: ein freier Port ab 1024, etwa" \
        "  $PLATTFORM_SKRIPT --https-port 8443" \
        "Die Adresse lautet dann https://$rechnername:8443. Oder zurück auf nur diesen Rechner:" \
        "  $PLATTFORM_SKRIPT --netz lokal"
}

# Pfad für die Konfiguration einer MCP-App (M9c, Fachkonzept 11.1, E-64): der Ordner dieser
# Installation. Der Zugang selbst bleibt aus, bis die Person ihn auf der Seite „Zugang“
# freischaltet. Wortlaut: Vorschlag (M9c PR 8).
sprachmodell_hinweis() {
    echo "Sprachmodelle (optional, bis zum Freischalten aus): Den Eintrag für die MCP-App zeigt"
    echo "die Seite „Zugang“ nach dem Freischalten. <Installationsverzeichnis> ist dieser Ordner:"
    echo "  $(pwd)"
    echo "Von einem anderen Rechner über SSH: README, Abschnitt „Sprachmodelle anbinden (MCP)“."
}

# Adresse, Stammzertifikat und Abschnitt der README für die Geräte (E-49).
heimnetz_hinweise() {
    echo "Im Heimnetz erreichbar, nur über HTTPS: $adresse"
    [ -z "$ip" ] || echo "  oder über die IP-Adresse: $adresse_ip"
    echo "Der Browser darf auf einem anderen Gerät im Heimnetz laufen, etwa Laptop oder Telefon."
    if [ "$zertifikatsart" = eigene-ca ]; then
        echo "Stammzertifikat der eigenen Zertifizierungsstelle: $(pwd)/$STAMMZERTIFIKAT"
        [ -z "$fingerabdruck" ] || echo "  SHA-256: $fingerabdruck"
        echo "Auf jedem Gerät, das den Finanzmanager öffnet, einmal einrichten: README, Abschnitt"
        echo "„Betrieb im Heimnetz“. Ohne das Stammzertifikat warnt der Browser."
    else
        echo "Zertifikat: deine Dateien aus $zert_ordner (README, Abschnitt „Betrieb im Heimnetz“)."
    fi
    echo "Auf diesem Rechner zusätzlich: http://127.0.0.1:$frontend_port"
}

installieren() {
    ziel=""
    uhrzeit=""
    rueckfragen=ja
    quellcode=nein
    netz=""
    rechnername=""
    ip=""
    https_port=""
    zertifikat=""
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
            --netz | --rechnername | --ip | --https-port | --zertifikat)
                if [ $# -lt 2 ] || [ -z "$2" ]; then
                    fehler "$1 braucht einen Wert." "Hilfe: $PLATTFORM_SKRIPT --help"
                fi
                angabe "$1" "$2"
                shift 2
                ;;
            --netz=* | --rechnername=* | --ip=* | --https-port=* | --zertifikat=*)
                [ -n "${1#*=}" ] || fehler "${1%%=*} braucht einen Wert." "Hilfe: $PLATTFORM_SKRIPT --help"
                angabe "${1%%=*}" "${1#*=}"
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

    heimnetz_angaben="$rechnername$ip$https_port$zertifikat"

    [ -f docker-compose.yml ] || fehler "docker-compose.yml fehlt. Das Skript gehört in den Ordner installer des Finanzmanagers."

    echo "1. Voraussetzungen prüfen"
    docker_daten=""
    voraussetzungen_pruefen
    docker_fassungen_pruefen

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
    # Einmalcode wie Ziel und Uhrzeit: aus der Umgebung in die .env; ein vorhandener bleibt.
    einmalcode="$(einmalcode_der_installation)"
    if [ -z "$einmalcode" ]; then
        einmalcode="$(neuer_einmalcode)" || fehler "Der Einmalcode für die Einrichtung ließ sich nicht erzeugen."
    fi
    if [ -f .env ]; then
        echo "   Die vorhandene .env bleibt; ihre Passwörter passen zur Datenbank."
        # Auch eine .env aus der Zeit vor dem Einmalcode bekommt ihn.
        [ "$(aus_env FINANZMANAGER_EINMALCODE)" = "$einmalcode" ] \
            || setze_env FINANZMANAGER_EINMALCODE "$einmalcode"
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
                echo "# Einmalcode für die Einrichtung des Haushalts; gilt, bis er eingerichtet ist."
                echo "FINANZMANAGER_EINMALCODE=$einmalcode"
            } > .env
        )
        echo "   Neue .env mit zufälligen Passwörtern und dem Einmalcode angelegt."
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

    # Compose hängt den Ordner als „ORDNER:/sicherungen“ ein.
    ordner_fuer_compose "Der Ordner für die Sicherungen" "$ziel"
    ziel="$ordner"

    # Ein NAS oder eine externe Platte, die gerade nicht eingehängt ist: Dann läge der Ordner auf
    # der Systemplatte, und die Sicherungen landeten unbemerkt dort.
    if ! ziel_eingehaengt "$ziel"; then
        fehler "Unter $laufwerk ist kein Laufwerk eingehängt; die Sicherungen landeten auf der Systemplatte." \
            "$einhaengen und starte $PLATTFORM_SKRIPT erneut."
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
    markiere_ziel "$ziel"
    # Während eines Updates (Arbeitsordner .aktualisierung des Update-Skripts) ist die jüngste
    # Sicherung die von vor dem Umschalten; der Sicherungsdienst steht seit dem Sichern. Hier
    # gekennzeichnet, damit die Aufbewahrung sie auch behält, wenn das Update-Skript einer älteren
    # Fassung (v0.1.0a1) es nicht tut (Fachkonzept 11.1).
    if [ -d .aktualisierung ]; then
        vorher_sicherung="$(juengste_sicherung)"
        if [ -n "$vorher_sicherung" ] \
            && ! installer/gemeinsam/vor-update.sh "$ziel" "$vorher_sicherung"; then
            echo "   WARNUNG: Die Sicherung von vor dem Update ist nicht gekennzeichnet; die" >&2
            echo "   Aufbewahrung kann sie mit der nächsten Sicherung desselben Tages löschen." >&2
        fi
    fi

    setze_env FINANZMANAGER_SICHERUNGSZIEL "$ziel"
    setze_env FINANZMANAGER_SICHERUNG_UHRZEIT "$uhrzeit"
    # Für Compose in diesem Aufruf: Eine abweichende Angabe aus der Umgebung gilt nicht mehr.
    export FINANZMANAGER_SICHERUNGSZIEL="$ziel"
    export FINANZMANAGER_SICHERUNG_UHRZEIT="$uhrzeit"
    echo "   Sicherungen täglich um $uhrzeit Uhr nach $ziel"

    echo "4. Erreichbarkeit festlegen"
    # Vorgaben wie in docker-compose.yml: aus der Umgebung, sonst aus der .env.
    bisher_profile="${COMPOSE_PROFILES:-$(aus_env COMPOSE_PROFILES)}"
    case ",$bisher_profile," in
        *,heimnetz,*) vorgabe=2 ;;
        *) vorgabe=1 ;;
    esac
    [ -n "$netz" ] || netz="$(frage "   Erreichbar 1 = nur auf diesem Rechner, 2 = im Heimnetz über HTTPS" "$vorgabe")"
    case "$netz" in
        1 | lokal) netz=lokal ;;
        2 | heimnetz) netz=heimnetz ;;
        *) fehler "Erreichbarkeit: lokal (1) oder heimnetz (2) erwartet: $netz" ;;
    esac
    if [ "$netz" = lokal ] && [ -n "$heimnetz_angaben" ]; then
        fehler "--rechnername, --ip, --https-port und --zertifikat gelten nur im Heimnetz (--netz heimnetz)."
    fi
    frontend_port="${FINANZMANAGER_PORT:-$(aus_env FINANZMANAGER_PORT)}"
    frontend_port="${frontend_port:-8080}"
    zertifikatsart=""
    zert_ordner=""
    fingerabdruck=""
    if [ "$netz" = heimnetz ]; then
        bisher_name="${FINANZMANAGER_RECHNERNAME:-$(aus_env FINANZMANAGER_RECHNERNAME)}"
        bisher_ip="${FINANZMANAGER_RECHNER_IP:-$(aus_env FINANZMANAGER_RECHNER_IP)}"
        bisher_port="${FINANZMANAGER_HTTPS_PORT:-$(aus_env FINANZMANAGER_HTTPS_PORT)}"
        bisher_zertifikat=eigene-ca
        if [ "${FINANZMANAGER_ZERTIFIKAT:-$(aus_env FINANZMANAGER_ZERTIFIKAT)}" = dateien ]; then
            bisher_zertifikat="${FINANZMANAGER_ZERTIFIKATSORDNER:-$(aus_env FINANZMANAGER_ZERTIFIKATSORDNER)}"
            bisher_zertifikat="${bisher_zertifikat:-eigene-ca}"
        fi
        [ -n "$rechnername" ] || rechnername="$(frage "   Name des Rechners im Heimnetz, etwa finanzen.fritz.box" "$bisher_name")"
        [ -n "$ip" ] || ip="$(frage "   Seine feste IPv4-Adresse, zusätzlich im Zertifikat (keine: „keine“)" "${bisher_ip:-keine}")"
        [ -n "$https_port" ] || https_port="$(frage "   Port für HTTPS" "${bisher_port:-443}")"
        [ -n "$zertifikat" ] || zertifikat="$(frage "   Zertifikat: eigene-ca oder Ordner mit zertifikat.pem und schluessel.pem" "$bisher_zertifikat")"

        [ -n "$rechnername" ] || fehler "Für das Heimnetz braucht der Finanzmanager den Namen des Rechners, etwa" \
            "  $PLATTFORM_SKRIPT --netz heimnetz --rechnername finanzen.fritz.box"
        rechnername="$(printf '%s' "$rechnername" | tr 'A-Z' 'a-z')"
        pruefe_rechnername "$rechnername"
        case "$ip" in
            keine) ip="" ;;
            *) ist_ipv4 "$ip" || fehler "IPv4-Adresse erwartet, etwa 192.168.178.20, oder „keine“: $ip" ;;
        esac
        if ! einzeilig "$https_port" || ! printf '%s\n' "$https_port" | grep -Eqx '[1-9][0-9]{0,4}' \
            || [ "$https_port" -gt 65535 ]; then
            fehler "Port zwischen 1 und 65535 erwartet: $https_port"
        fi
        if [ "$https_port" = "$frontend_port" ]; then
            fehler "Port $https_port belegt schon die Oberfläche an 127.0.0.1 (FINANZMANAGER_PORT); bitte einen anderen wählen."
        fi
        case "$zertifikat" in
            eigene-ca) zertifikatsart=eigene-ca ;;
            *)
                zertifikatsart=dateien
                ordner_fuer_compose "Der Ordner mit den Zertifikatsdateien" "$zertifikat"
                zert_ordner="$ordner"
                pruefe_zertifikatsdateien "$zert_ordner"
                ;;
        esac

        adresse="https://$rechnername"
        adresse_ip="https://$ip"
        if [ "$https_port" != 443 ]; then
            adresse="$adresse:$https_port"
            adresse_ip="$adresse_ip:$https_port"
        fi
        setze_env COMPOSE_PROFILES heimnetz
        setze_env FINANZMANAGER_COOKIE_SECURE 1
        setze_env FINANZMANAGER_RECHNERNAME "$rechnername"
        setze_env FINANZMANAGER_RECHNER_IP "$ip"
        setze_env FINANZMANAGER_HTTPS_PORT "$https_port"
        setze_env FINANZMANAGER_ZERTIFIKAT "$zertifikatsart"
        setze_env FINANZMANAGER_ZERTIFIKATSORDNER "$zert_ordner"
        # Für Compose in diesem Aufruf: Abweichende Angaben aus der Umgebung gelten nicht mehr.
        export COMPOSE_PROFILES=heimnetz
        export FINANZMANAGER_COOKIE_SECURE=1
        export FINANZMANAGER_RECHNERNAME="$rechnername"
        export FINANZMANAGER_RECHNER_IP="$ip"
        export FINANZMANAGER_HTTPS_PORT="$https_port"
        export FINANZMANAGER_ZERTIFIKAT="$zertifikatsart"
        export FINANZMANAGER_ZERTIFIKATSORDNER="$zert_ordner"
        echo "   Im Heimnetz über HTTPS: $adresse"
    else
        # Eine ältere .env ohne diese Zeilen bleibt, wie sie ist. Die Angaben zum Heimnetz bleiben
        # als Vorgabe für einen späteren Wechsel stehen; ohne das Profil wirken sie nicht.
        for name in COMPOSE_PROFILES FINANZMANAGER_COOKIE_SECURE; do
            [ -z "$(aus_env "$name")" ] || setze_env "$name" ""
        done
        export COMPOSE_PROFILES=""
        export FINANZMANAGER_COOKIE_SECURE=""
        adresse="http://127.0.0.1:$frontend_port"
        echo "   Nur auf diesem Rechner: $adresse"
    fi

    echo "5. Container starten"
    # Zurück zu „nur dieser Rechner“: Ohne das Profil hielte Compose den Dienst „https“ nicht an,
    # und er nähme weiter Verbindungen aus dem Heimnetz an. Volume und Zertifizierungsstelle
    # bleiben für einen späteren Wechsel.
    if [ "$netz" = lokal ] && [ -n "$(docker compose ps --all --quiet https 2> /dev/null || true)" ]; then
        docker compose rm --stop --force https > /dev/null 2>&1 \
            || fehler "Der HTTPS-Dienst ließ sich nicht anhalten. Bitte: docker compose rm --stop --force https"
        echo "   Der HTTPS-Dienst für das Heimnetz ist angehalten und entfernt."
    fi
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
        [ "$netz" = lokal ] || https_startfehler
        fehler "Der Start ist gescheitert. Protokolle: docker compose logs"
    fi
    if [ "$netz" = heimnetz ]; then
        # Eigene Dateien liest Caddy nur beim Start; so gelten auch ausgetauschte.
        if [ "$zertifikatsart" = dateien ] && ! docker compose restart https > /dev/null; then
            fehler "Der HTTPS-Dienst startet nicht. Protokolle: docker compose logs https"
        fi
        if [ "$zertifikatsart" = eigene-ca ]; then
            hole_stammzertifikat
            if [ "$stamm_neu" = ja ]; then
                echo "   ACHTUNG: Das Stammzertifikat ist neu, etwa weil das Volume der Zertifizierungsstelle"
                echo "   verloren ging. Jedes Gerät braucht das neue (README, „Betrieb im Heimnetz“)."
            fi
        fi
        installer/gemeinsam/https-pruefen.sh \
            || fehler "Die Oberfläche antwortet nicht über HTTPS. Protokolle: docker compose logs https"
        echo "   Die Oberfläche antwortet über HTTPS."
    fi

    echo "6. Systemverschlüsselung prüfen"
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

    echo
    echo "Der Finanzmanager läuft: $adresse"
    # Einmalcode und Hinweis zur Einrichtung nur, solange es noch etwas einzurichten gibt, auch
    # im Update, das dieses Skript aufruft. Wortlaut der Zusätze: Vorschlag.
    eingerichtet="$(haushalt_eingerichtet)"
    if [ "$eingerichtet" != ja ]; then
        zeige_einmalcode "$einmalcode"
        echo "Dort legst du den Haushalt und deinen Zugang an. Den Wiederherstellungsschlüssel zeigt"
        echo "die Oberfläche einmal; schreib ihn auf und bewahre ihn getrennt vom Rechner auf."
    fi
    if [ "$eingerichtet" = unbekannt ]; then
        echo "Ob der Haushalt schon eingerichtet ist, ließ sich nicht feststellen. Der Einmalcode gilt"
        echo "nur für die Ersteinrichtung; danach brauchst du ihn nicht mehr."
    fi
    [ "$netz" = lokal ] || heimnetz_hinweise
    schlusshinweise
    sprachmodell_hinweis
    echo
    wiederherstellungsprobe
    if [ "$netz" = heimnetz ]; then
        echo
        heimnetz_hinweise
    fi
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
    echo "7. Wiederherstellungsprobe"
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
        if [ "$eingerichtet" = ja ]; then
            echo "   Der Haushalt ist eingerichtet, aber in $ziel liegt noch keine Sicherung;"
            echo "   darauf wartet das Skript. Ist dein Wiederherstellungsschlüssel noch nicht bestätigt,"
            echo "   hol das im Browser ($adresse) nach; danach sichert der Finanzmanager von selbst."
            echo "   Sonst sicherst du sofort in einem zweiten Terminal in diesem Ordner: ./sichern.sh"
        else
            echo "   Leg jetzt im Browser ($adresse) den Haushalt und deinen Zugang an, mit dem"
            echo "   Einmalcode $einmalcode, und bestätige den Wiederherstellungsschlüssel. Danach"
            echo "   sichert der Finanzmanager zum ersten Mal nach $ziel; darauf wartet das Skript."
            [ "$eingerichtet" = nein ] \
                || echo "   Der Einmalcode gilt nur für die Ersteinrichtung."
        fi
        if [ "$netz" = heimnetz ]; then
            echo "   Der Browser darf auf einem anderen Gerät im Heimnetz laufen; das Skript wartet hier"
            echo "   trotzdem auf die Sicherung."
        fi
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
