#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Ende-zu-Ende-Ablauf mit zwei Personen im Testbetrieb (CI, Job „Ende zu Ende (zwei
# Personen)“; Fachkonzept Kap. 11 und 12, M9a). Alles läuft über die Schnittstelle an
# 127.0.0.1 und die Skripte im Hauptordner, so wie ein Nutzer sie aufruft. Jeder Schritt ist
# ein Aufruf mit eigenem Namen und baut auf dem vorigen auf:
#
#   start            Testbetrieb mit ausprobieren.sh starten, Ziel der Sicherungen ./sicherungen.
#   einrichten       Erste Person richtet den Haushalt mit dem Einmalcode ein, bestätigt ihren
#                    Wiederherstellungsschlüssel und legt eine Akte mit Dokument an.
#   einladen         Sie lädt die zweite Person ein (haushalt_getrennt); ein falscher Code und
#                    ein vergebener Anmeldename scheitern, ohne die Einladung zu verbrauchen.
#                    Danach trägt die Sicherung die Umschläge beider (E-51, E-53, E-56).
#   freigeben        Fremde Akten sind unsichtbar; Freigabe zum Lesen, zum Bearbeiten,
#                    Entziehen; die zweite Person legt eine eigene Akte an (E-54).
#   sichern          sichern.sh; die Sicherung öffnet auch das Passwort der zweiten Person.
#   entfernen        Die erste Person entfernt die zweite: Schlüsselwechsel bis zum Ende, alle
#                    Dokumente neu verschlüsselt, Sitzung und Anmeldung der Entfernten enden,
#                    ihre Akten gehen ausdrücklich an die Verwalterin; die neue Sicherung öffnet
#                    ihr Passwort nicht mehr (E-52, E-54).
#   wiederherstellen Die Sicherung von vor dem Entfernen zurückspielen: Die Probe nennt nur die
#                    Zahl der Zurückkehrenden, „nein“ ändert nichts, „ja“ bringt die zweite
#                    Person zurück; die Oberfläche meldet es der Verwalterin, die sie erneut
#                    entfernt (E-56).
#   behalten         Dieselbe Sicherung bringt sie noch einmal zurück; diesmal behält die
#                    Verwalterin sie bewusst (nur sie darf es, nur einmal), das Audit-Log hält
#                    es ohne Werte fest. Eine Sicherung danach, erneutes Entfernen und deren
#                    Wiederherstellung bringen den Hinweis wieder; zum Schluss ist die Person
#                    wieder entfernt (E-56, Entscheidung vom 15.12.2026).
#   protokolle       Kein Protokoll eines Dienstes und kein Eintrag im Audit-Log enthält
#                    Anmeldenamen, Passwörter, Codes, Schlüssel, Gläubiger, Aktenzeichen, IBAN
#                    oder Dateinamen aus diesem Ablauf (CLAUDE.md, Fachkonzept 11.1).
#
# Alle Daten sind erfunden (CLAUDE.md). Gerechnet wird hier nichts; die Rechenlogik prüfen die
# Tests im Backend.
set -euo pipefail

QUELLE="$(cd "$(dirname "$0")/../.." && pwd)"
ARBEIT="${RUNNER_TEMP:?RUNNER_TEMP fehlt}/zwei-personen"
ADRESSE="http://127.0.0.1:8080"
ZIEL="$QUELLE/sicherungen"
ABLAGE="/var/lib/finanzmanager/dokumente"

ERSTE="erika"
ERSTES_PASSWORT="Zwei-Personen-Passwort-1"
ZWEITE="jonas"
ZWEITES_PASSWORT="Zwei-Personen-Passwort-2"
GLAEUBIGER_1="Nordlicht Inkasso GmbH"
AKTENZEICHEN_1="NL-31337"
DATEI_1="Vertrag_Nordlicht_NL-31337.pdf"
DATEI_NACHTRAG="Nachtrag_Nordlicht_Ratenplan.pdf"
GLAEUBIGER_2="Suedwind Kredit AG"
AKTENZEICHEN_2="SW-80808"
IBAN_2="DE51123456780000471100"
DATEI_2="Mahnung_Suedwind_SW-80808.pdf"
V="/api/verbindlichkeiten"

fehler() {
    printf 'FEHLER: %s\n' "$@" >&2
    exit 1
}

# Datei im Arbeitsordner.
a() {
    printf '%s/%s' "$ARBEIT" "$1"
}

# HTTP-Anfrage; gibt den Status aus, die Antwort steht in $(a antwort.json).
# $1: Sitzung (Cookie-Datei oder „-“), $2: Methode, $3: Pfad, weitere: Argumente für curl.
anfrage() {
    local sitzung="$1" methode="$2" pfad="$3"
    shift 3
    local cookie=()
    if [ "$sitzung" != "-" ]; then
        cookie=(--cookie "$(a "sitzung-$sitzung")")
        if [ "$methode" != GET ]; then
            cookie+=(-H "X-CSRF-Token: $(jq -r .csrf_token "$(a "anmeldung-$sitzung.json")")")
        fi
    fi
    curl --silent --show-error "${cookie[@]}" -X "$methode" \
        --output "$(a antwort.json)" --write-out '%{http_code}' "$@" "$ADRESSE$pfad"
}

# Wie anfrage, verlangt aber den Status $1 und gibt die Antwort aus.
erwarte() {
    local soll="$1" ist
    shift
    ist="$(anfrage "$@")"
    if [ "$ist" != "$soll" ]; then
        cat "$(a antwort.json)" >&2 || true
        fehler "$2 $3: Status $ist statt $soll."
    fi
    cat "$(a antwort.json)"
}

# Anmelden; die Sitzung heißt wie die Person. $1: Person, $2: Passwort.
anmelden() {
    curl --fail --silent --show-error --cookie-jar "$(a "sitzung-$1")" -X POST \
        -H 'content-type: application/json' \
        -d "$(jq -n --arg n "$1" --arg p "$2" '{anmeldename: $n, passwort: $p}')" \
        --output "$(a "anmeldung-$1.json")" "$ADRESSE/api/anmeldung"
}

# Status einer Anmeldung, die scheitern soll; die Antwort steht in $(a antwort.json).
anmeldung_status() {
    curl --silent --show-error -X POST -H 'content-type: application/json' \
        -d "$(jq -n --arg n "$1" --arg p "$2" '{anmeldename: $n, passwort: $p}')" \
        --output "$(a antwort.json)" --write-out '%{http_code}' "$ADRESSE/api/anmeldung"
}

# Eine entfernte Person meldet sich an: Es scheitert genau wie mit einem unbekannten Namen,
# damit die Antwort nicht verrät, dass es sie gab (Fachkonzept 11.1, Anmeldung).
anmeldung_scheitert() {
    local status
    status="$(anmeldung_status "$1" "$2")"
    cp "$(a antwort.json)" "$(a gescheitert.json)"
    test "$(anmeldung_status niemand Kein-Passwort-0)" = "$status"
    cmp "$(a antwort.json)" "$(a gescheitert.json)"
    test "$status" = 401
}

# Wartet, bis der Sicherungsdienst einen Auftrag erledigt hat, und gibt den Pfad der Sicherung
# aus. $1: Auftrag, $2: Sitzung.
warte_auf_sicherung() {
    local status
    [ -n "$1" ] && [ "$1" != null ] || fehler "Kein Sicherungsauftrag."
    for _ in $(seq 1 90); do
        erwarte 200 "$2" GET "/api/sicherungsauftraege/$1" > "$(a auftrag.json)"
        status="$(jq -r .status "$(a auftrag.json)")"
        case "$status" in
            fertig)
                printf '%s/%s\n' "$ZIEL" "$(basename "$(jq -r .datei "$(a auftrag.json)")")"
                return 0
                ;;
            fehlgeschlagen) fehler "Der Sicherungsdienst ist gescheitert." ;;
        esac
        sleep 1
    done
    fehler "Der Sicherungsdienst hat den Auftrag $1 nicht erledigt."
}

# Bestätigt den Wiederherstellungsschlüssel einer Person und gibt die Sicherung aus, die die
# Bestätigung auslöst (E-44). $1: Person.
bestaetige() {
    erwarte 200 "$1" POST /api/zugang/wiederherstellungsschluessel/bestaetigung \
        -H 'content-type: application/json' \
        -d "$(jq -n --rawfile s "$(a "schluessel-$1")" '{wiederherstellungsschluessel: $s}')" \
        > "$(a "bestaetigung-$1.json")"
    warte_auf_sicherung "$(jq -r .sicherungsauftrag "$(a "bestaetigung-$1.json")")" "$1"
}

# Kopf einer Sicherung: die Benutzer, deren Umschläge sie trägt.
benutzer_im_kopf() {
    tar -xOf "$1" kopf.json | jq -r '[.dek_umschlaege[].benutzer_id] | unique | length'
}

# Probe einer Sicherung mit einem Geheimnis; gibt den Exit-Code aus, die Ausgabe steht in
# $(a probe.txt). $1: Sicherung, $2: Geheimnis.
probe() {
    local status=0
    printf '%s\n' "$2" | ./wiederherstellen.sh --nur-pruefen "$1" > "$(a probe.txt)" 2>&1 \
        || status=$?
    printf '%s\n' "$status"
}

# ID eines Benutzers aus der Sicht von $1. $2: Anmeldename.
benutzer_id() {
    erwarte 200 "$1" GET /api/benutzer | jq -r --arg n "$2" '.[] | select(.anmeldename == $n) | .id'
}

# Gläubiger, Akte und Dokument anlegen; gibt die ID der Akte aus und legt die ID des Dokuments
# in $(a dokument-<Person>) ab. $1: Person, $2: Gläubiger, $3: Aktenzeichen, $4: Dateiname,
# $5: IBAN (leer: keine).
lege_akte_an() {
    local glaeubiger akte
    glaeubiger="$(erwarte 201 "$1" POST "$V/glaeubiger" -H 'content-type: application/json' \
        -d "$(jq -n --arg n "$2" --arg i "$5" '{name: $n, iban: (if $i == "" then null else $i end)}')" \
        | jq -r .id)"
    akte="$(erwarte 201 "$1" POST "$V/akten" -H 'content-type: application/json' \
        -d "$(jq -n --arg g "$glaeubiger" --arg z "$3" '{glaeubiger_id: $g, aktenzeichen_glaeubiger: $z}')" \
        | jq -r .id)"
    printf '%%PDF-1.4\nBeleg %s\n%%%%EOF\n' "$3" > "$(a "beleg-$1.pdf")"
    # Der Dateiname nennt Gläubiger und Aktenzeichen; er steht im Header, nie in der URL.
    erwarte 201 "$1" POST "$V/akten/$akte/dokumente" \
        -H 'content-type: application/octet-stream' -H "X-Dateiname: UTF-8''$4" \
        --data-binary @"$(a "beleg-$1.pdf")" | jq -r .id > "$(a "dokument-$1")"
    printf '%s\n' "$akte"
}

# Inhalt eines Dokuments gegen das Original. $1: Sitzung, $2: Akte, $3: Dokument, $4: Original.
dokument_gleich() {
    curl --fail --silent --show-error --cookie "$(a "sitzung-$1")" \
        --output "$(a zurueck.pdf)" "$ADRESSE$V/akten/$2/dokumente/$3/inhalt"
    cmp "$4" "$(a zurueck.pdf)"
}

# Prüfsummen der Dateien in der Ablage, je Zeile „Summe Name“.
ablage() {
    docker compose exec -T backend sh -c "cd $ABLAGE && sha256sum -- *" | sort -k 2
}

# Schlüsselwechsel als Verwalterin bis zum Ende antreiben, wie die Oberfläche es tut, und die
# Sicherung danach abwarten (E-52). $1: Antwort des Entfernens.
wechsel_zu_ende() {
    local antwort="$1"
    for _ in $(seq 1 100); do
        if [ "$(jq -r .laeuft <<< "$antwort")" = false ]; then
            warte_auf_sicherung "$(jq -r .sicherungsauftrag <<< "$antwort")" "$ERSTE"
            return 0
        fi
        antwort="$(erwarte 200 "$ERSTE" POST /api/schluesselwechsel/abschnitt)"
    done
    fehler "Der Schlüsselwechsel endet nicht."
}

# --- Schritte ------------------------------------------------------------------------------------

schritt_start() {
    rm -rf "$ARBEIT"
    mkdir -p "$ARBEIT"
    cd "$QUELLE"
    [ ! -e .env ] || fehler "Es gibt schon eine .env; der Ablauf beginnt mit einem neuen Testbetrieb."
    ./ausprobieren.sh > "$(a ausprobieren.txt)"
    sed -n 's/^FINANZMANAGER_EINMALCODE=//p' .env | tail -n 1 > "$(a einmalcode)"
    [ -s "$(a einmalcode)" ] || fehler "Kein Einmalcode in der .env."
    test -f "$ZIEL/finanzmanager-sicherungsziel.txt"
}

schritt_einrichten() {
    cd "$QUELLE"
    curl --fail --silent --show-error --cookie-jar "$(a "sitzung-$ERSTE")" -X POST \
        -H 'content-type: application/json' \
        -d "$(jq -n --rawfile c "$(a einmalcode)" --arg n "$ERSTE" --arg p "$ERSTES_PASSWORT" \
            '{bundesland: "SH", anmeldename: $n, passwort: $p, einmalcode: ($c | rtrimstr("\n"))}')" \
        --output "$(a "anmeldung-$ERSTE.json")" "$ADRESSE/api/haushalt"
    jq -r .wiederherstellungsschluessel "$(a "anmeldung-$ERSTE.json")" > "$(a "schluessel-$ERSTE")"
    grep -Eq '^[A-Z2-7]{4}(-[A-Z2-7]{4}){7}$' "$(a "schluessel-$ERSTE")"
    local sicherung
    sicherung="$(bestaetige "$ERSTE")"
    test "$(benutzer_im_kopf "$sicherung")" = 1
    erwarte 200 "$ERSTE" GET /api/haushalt | jq -e '.betriebsart == "einzel"' > /dev/null
    lege_akte_an "$ERSTE" "$GLAEUBIGER_1" "$AKTENZEICHEN_1" "$DATEI_1" "" > "$(a "akte-$ERSTE")"
    erwarte 200 "$ERSTE" GET /api/benutzer \
        | jq -e --arg n "$ERSTE" '[.[] | {anmeldename, verwalter, ich, zurueckgekehrt}]
            == [{anmeldename: $n, verwalter: true, ich: true, zurueckgekehrt: false}]' > /dev/null
}

schritt_einladen() {
    cd "$QUELLE"
    local einladung code sicherung status
    anmelden "$ERSTE" "$ERSTES_PASSWORT"
    einladung="$(erwarte 201 "$ERSTE" POST /api/einladungen -H 'content-type: application/json' \
        -d '{"betriebsart":"haushalt_getrennt"}')"
    code="$(jq -r .einladungscode <<< "$einladung")"
    printf '%s\n' "$code" > "$(a einladungscode-1)"
    # Den Code zeigt nur die Antwort, die ihn erzeugt hat.
    if erwarte 200 "$ERSTE" GET /api/einladungen | grep -qF "$code"; then
        fehler "Die Liste der Einladungen nennt den Code."
    fi
    # Ein falscher Code scheitert und verbraucht die Einladung nicht.
    status="$(anfrage - POST /api/einladung/annahme -H 'content-type: application/json' \
        -d "$(jq -n --arg n "$ZWEITE" --arg p "$ZWEITES_PASSWORT" \
            '{einladungscode: "AAAA-BBBB-CCCC", anmeldename: $n, passwort: $p}')")"
    case "$status" in 2*) fehler "Ein falscher Einladungscode wurde angenommen." ;; esac
    test "$(erwarte 200 "$ERSTE" GET /api/einladungen | jq length)" = 1
    # Annahme mit dem richtigen Code; danach gilt die gewählte Betriebsart.
    curl --fail --silent --show-error --cookie-jar "$(a "sitzung-$ZWEITE")" -X POST \
        -H 'content-type: application/json' \
        -d "$(jq -n --arg c "$code" --arg n "$ZWEITE" --arg p "$ZWEITES_PASSWORT" \
            '{einladungscode: $c, anmeldename: $n, passwort: $p}')" \
        --output "$(a "anmeldung-$ZWEITE.json")" "$ADRESSE/api/einladung/annahme"
    if grep -qF "$code" "$(a "anmeldung-$ZWEITE.json")"; then
        fehler "Die Antwort der Annahme nennt den Code."
    fi
    jq -r .wiederherstellungsschluessel "$(a "anmeldung-$ZWEITE.json")" > "$(a "schluessel-$ZWEITE")"
    erwarte 200 "$ZWEITE" GET /api/haushalt | jq -e '.betriebsart == "haushalt_getrennt"' > /dev/null
    sicherung="$(bestaetige "$ZWEITE")"
    test "$(benutzer_im_kopf "$sicherung")" = 2
    test "$(erwarte 200 "$ERSTE" GET /api/einladungen | jq length)" = 0
    # Ein vergebener Anmeldename scheitert und verbraucht die Einladung nicht; die Verwalterin
    # zieht sie danach zurück.
    einladung="$(erwarte 201 "$ERSTE" POST /api/einladungen -H 'content-type: application/json' \
        -d '{}')"
    jq -r .einladungscode <<< "$einladung" > "$(a einladungscode-2)"
    status="$(anfrage - POST /api/einladung/annahme -H 'content-type: application/json' \
        -d "$(jq -n --rawfile c "$(a einladungscode-2)" --arg n "$ERSTE" \
            '{einladungscode: ($c | rtrimstr("\n")), anmeldename: $n, passwort: "Noch-ein-Passwort-3"}')")"
    case "$status" in 2*) fehler "Ein vergebener Anmeldename wurde angenommen." ;; esac
    test "$(erwarte 200 "$ERSTE" GET /api/einladungen | jq length)" = 1
    erwarte 204 "$ERSTE" DELETE "/api/einladungen/$(jq -r .id <<< "$einladung")" > /dev/null
    test "$(erwarte 200 "$ERSTE" GET /api/einladungen | jq length)" = 0
    # Beide sehen beide, nur die erste ist Verwalterin.
    erwarte 200 "$ZWEITE" GET /api/benutzer \
        | jq -e --arg e "$ERSTE" --arg z "$ZWEITE" '[.[] | {anmeldename, verwalter, ich}] | sort_by(.anmeldename)
            == ([{anmeldename: $e, verwalter: true, ich: false},
                 {anmeldename: $z, verwalter: false, ich: true}] | sort_by(.anmeldename))' > /dev/null
}

schritt_freigeben() {
    cd "$QUELLE"
    local akte dokument zweite_id nachtrag eigene
    akte="$(cat "$(a "akte-$ERSTE")")"
    dokument="$(cat "$(a "dokument-$ERSTE")")"
    zweite_id="$(benutzer_id "$ERSTE" "$ZWEITE")"
    # Ohne Freigabe ist die fremde Akte wie nicht vorhanden.
    test "$(erwarte 200 "$ZWEITE" GET "$V/akten" | jq length)" = 0
    test "$(anfrage "$ZWEITE" GET "$V/akten/$akte")" = 404
    test "$(anfrage "$ZWEITE" GET "$V/akten/$akte/dokumente/$dokument/inhalt")" = 404
    # Zum Lesen: ansehen und herunterladen, nicht ändern.
    erwarte 204 "$ERSTE" PUT "$V/akten/$akte/freigaben/$zweite_id" \
        -H 'content-type: application/json' -d '{"stufe":"lesen"}' > /dev/null
    erwarte 200 "$ZWEITE" GET "$V/akten" \
        | jq -e --arg a "$akte" '[.[] | {id, stufe}] == [{id: $a, stufe: "lesen"}]' > /dev/null
    dokument_gleich "$ZWEITE" "$akte" "$dokument" "$(a "beleg-$ERSTE.pdf")"
    test "$(anfrage "$ZWEITE" POST "$V/akten/$akte/dokumente" \
        -H 'content-type: application/octet-stream' -H "X-Dateiname: UTF-8''$DATEI_NACHTRAG" \
        --data-binary @"$(a "beleg-$ERSTE.pdf")")" = 403
    # Zum Bearbeiten: ein Dokument dazulegen.
    erwarte 204 "$ERSTE" PUT "$V/akten/$akte/freigaben/$zweite_id" \
        -H 'content-type: application/json' -d '{"stufe":"bearbeiten"}' > /dev/null
    nachtrag="$(erwarte 201 "$ZWEITE" POST "$V/akten/$akte/dokumente" \
        -H 'content-type: application/octet-stream' -H "X-Dateiname: UTF-8''$DATEI_NACHTRAG" \
        --data-binary @"$(a "beleg-$ERSTE.pdf")" | jq -r .id)"
    test "$(erwarte 200 "$ERSTE" GET "$V/akten/$akte/dokumente" | jq length)" = 2
    test "$(anfrage "$ZWEITE" DELETE "$V/akten/$akte")" = 403
    # Entziehen: wieder wie nicht vorhanden.
    erwarte 204 "$ERSTE" DELETE "$V/akten/$akte/freigaben/$zweite_id" > /dev/null
    test "$(anfrage "$ZWEITE" GET "$V/akten/$akte")" = 404
    test "$(anfrage "$ZWEITE" GET "$V/akten/$akte/dokumente/$nachtrag/inhalt")" = 404
    # Eine eigene Akte der zweiten Person; die erste sieht sie nicht.
    eigene="$(lege_akte_an "$ZWEITE" "$GLAEUBIGER_2" "$AKTENZEICHEN_2" "$DATEI_2" "$IBAN_2")"
    printf '%s\n' "$eigene" > "$(a "akte-$ZWEITE")"
    test "$(anfrage "$ERSTE" GET "$V/akten/$eigene")" = 404
    test "$(erwarte 200 "$ERSTE" GET "$V/akten" | jq length)" = 1
    test "$(erwarte 200 "$ZWEITE" GET "$V/akten" | jq length)" = 1
}

schritt_sichern() {
    cd "$QUELLE"
    ./sichern.sh < /dev/null
    local datei
    datei="$(find "$ZIEL" -name 'finanzmanager-*.sicherung' | sort | tail -n 1)"
    [ -n "$datei" ] || fehler "sichern.sh hat keine Sicherung angelegt."
    test "$(benutzer_im_kopf "$datei")" = 2
    if grep -a -q -F -e "$ERSTE" -e "$ZWEITE" -e "$AKTENZEICHEN_1" -e "$AKTENZEICHEN_2" \
        -e "$GLAEUBIGER_1" -e "$GLAEUBIGER_2" -e "$IBAN_2" -e Beleg "$datei"; then
        fehler "Die Sicherung enthält Klartext."
    fi
    # Jede Person öffnet mit ihrem Passwort die ganze Sicherung (P-25).
    test "$(probe "$datei" "$ZWEITES_PASSWORT")" = 0
    grep -q "Probe bestanden" "$(a probe.txt)"
    # Spätere Sicherungen desselben Tags lassen nach der Aufbewahrung nur die jüngste stehen;
    # diese hier kommt deshalb beiseite und zum Wiederherstellen zurück ins Ziel.
    cp -p "$datei" "$(a vor-entfernen.sicherung)"
    basename "$datei" > "$(a vor-entfernen)"
    # Stand zum Vergleich nach dem Wiederherstellen.
    anmelden "$ERSTE" "$ERSTES_PASSWORT"
    anmelden "$ZWEITE" "$ZWEITES_PASSWORT"
    erwarte 200 "$ERSTE" GET "$V/akten" | jq -S . > "$(a akten-vorher-$ERSTE.json)"
    erwarte 200 "$ZWEITE" GET "$V/akten" | jq -S . > "$(a akten-vorher-$ZWEITE.json)"
    ablage > "$(a ablage-vorher.txt)"
    test "$(wc -l < "$(a ablage-vorher.txt)")" = 3
}

schritt_entfernen() {
    cd "$QUELLE"
    local zweite_id antwort sicherung eigene
    zweite_id="$(benutzer_id "$ERSTE" "$ZWEITE")"
    printf '%s\n' "$zweite_id" > "$(a "id-$ZWEITE")"
    # Nur eine Verwalterin darf entfernen.
    test "$(anfrage "$ZWEITE" POST "/api/benutzer/$(benutzer_id "$ERSTE" "$ERSTE")/entfernung")" = 403
    antwort="$(erwarte 200 "$ERSTE" POST "/api/benutzer/$zweite_id/entfernung")"
    jq -e '.laeuft == true and .offene_dokumente == 3' <<< "$antwort" > /dev/null
    # Die Sitzung der Entfernten endet sofort, ihre Anmeldung scheitert wie mit falschem Namen.
    test "$(anfrage "$ZWEITE" GET "$V/akten")" = 401
    anmeldung_scheitert "$ZWEITE" "$ZWEITES_PASSWORT"
    sicherung="$(wechsel_zu_ende "$antwort")"
    erwarte 200 "$ERSTE" GET /api/schluesselwechsel \
        | jq -e '.laeuft == false and .offene_dokumente == 0' > /dev/null
    # Jedes Dokument liegt neu verschlüsselt in der Ablage.
    ablage > "$(a ablage-nachher.txt)"
    test "$(wc -l < "$(a ablage-nachher.txt)")" = 3
    test "$(cut -d ' ' -f 3- "$(a ablage-vorher.txt)")" = "$(cut -d ' ' -f 3- "$(a ablage-nachher.txt)")"
    if [ -n "$(comm -12 <(cut -d ' ' -f 1 "$(a ablage-vorher.txt)" | sort) \
        <(cut -d ' ' -f 1 "$(a ablage-nachher.txt)" | sort))" ]; then
        fehler "Ein Dokument liegt nach dem Schlüsselwechsel unverändert in der Ablage."
    fi
    erwarte 200 "$ERSTE" GET /api/benutzer \
        | jq -e --arg n "$ERSTE" '[.[].anmeldename] == [$n]' > /dev/null
    # Die neue Sicherung trägt nur noch die Verwalterin; das Passwort der Entfernten öffnet sie
    # nicht (Exit-Code 3), das der Verwalterin schon.
    test "$(benutzer_im_kopf "$sicherung")" = 1
    test "$(probe "$sicherung" "$ZWEITES_PASSWORT")" = 3
    test "$(probe "$sicherung" "$ERSTES_PASSWORT")" = 0
    # Die Akten der Entfernten gehen nur ausdrücklich an jemanden (E-54, P-23).
    eigene="$(cat "$(a "akte-$ZWEITE")")"
    test "$(anfrage "$ERSTE" GET "$V/akten/$eigene")" = 404
    erwarte 200 "$ERSTE" GET "$V/entfernte-akten" \
        | jq -e --arg i "$zweite_id" '[.[] | {benutzer_id, anzahl}] == [{benutzer_id: $i, anzahl: 1}]' \
        > /dev/null
    erwarte 200 "$ERSTE" POST "$V/entfernte-akten/$zweite_id/uebertragung" \
        -H 'content-type: application/json' \
        -d "$(jq -n --arg i "$(benutzer_id "$ERSTE" "$ERSTE")" '{an: $i}')" \
        | jq -e '.anzahl == 1' > /dev/null
    test "$(erwarte 200 "$ERSTE" GET "$V/akten" | jq length)" = 2
    dokument_gleich "$ERSTE" "$eigene" "$(cat "$(a "dokument-$ZWEITE")")" "$(a "beleg-$ZWEITE.pdf")"
    dokument_gleich "$ERSTE" "$(cat "$(a "akte-$ERSTE")")" "$(cat "$(a "dokument-$ERSTE")")" \
        "$(a "beleg-$ERSTE.pdf")"
}

schritt_wiederherstellen() {
    cd "$QUELLE"
    local datei status antwort
    datei="$ZIEL/$(cat "$(a vor-entfernen)")"
    [ -f "$datei" ] || cp -p "$(a vor-entfernen.sicherung)" "$datei"
    # Die Probe nennt nur die Zahl der Zurückkehrenden, nie ihre Namen.
    test "$(probe "$datei" "$ERSTES_PASSWORT")" = 0
    grep -q "Probe bestanden" "$(a probe.txt)"
    grep -q "kämen 1 Person zurück" "$(a probe.txt)"
    if grep -qF "$ZWEITE" "$(a probe.txt)"; then
        fehler "Die Probe nennt den Namen der zurückkehrenden Person."
    fi
    # „nein“: nichts ersetzt; die Rückfrage im Terminal nennt den Namen (Fachkonzept 11.1).
    status=0
    printf '%s\nnein\n' "$ERSTES_PASSWORT" | ./wiederherstellen.sh "$datei" \
        > "$(a nein.txt)" 2>&1 || status=$?
    cat "$(a nein.txt)"
    case "$status" in 0 | 3) fehler "Nach der Antwort nein endet wiederherstellen.sh mit $status." ;; esac
    grep -qF "inzwischen entfernt ist: $ZWEITE." "$(a nein.txt)"
    anmeldung_scheitert "$ZWEITE" "$ZWEITES_PASSWORT"
    anmelden "$ERSTE" "$ERSTES_PASSWORT"
    test "$(erwarte 200 "$ERSTE" GET "$V/akten" | jq length)" = 2
    # „ja“: der Stand von vor dem Entfernen, alle sind abgemeldet.
    printf '%s\nja\n' "$ERSTES_PASSWORT" | ./wiederherstellen.sh "$datei" | tee "$(a ja.txt)"
    grep -q "erneut entfernen" "$(a ja.txt)"
    test "$(anfrage "$ERSTE" GET "$V/akten")" = 401
    anmelden "$ERSTE" "$ERSTES_PASSWORT"
    anmelden "$ZWEITE" "$ZWEITES_PASSWORT"
    erwarte 200 "$ERSTE" GET "$V/akten" | jq -S . | diff "$(a akten-vorher-$ERSTE.json)" -
    erwarte 200 "$ZWEITE" GET "$V/akten" | jq -S . | diff "$(a akten-vorher-$ZWEITE.json)" -
    ablage | diff "$(a ablage-vorher.txt)" -
    dokument_gleich "$ZWEITE" "$(cat "$(a "akte-$ZWEITE")")" "$(cat "$(a "dokument-$ZWEITE")")" \
        "$(a "beleg-$ZWEITE.pdf")"
    # Die Verwalterin sieht die Rückkehr, die zurückgekehrte Person nicht (E-56).
    erwarte 200 "$ERSTE" GET /api/benutzer \
        | jq -e --arg z "$ZWEITE" '[.[] | select(.zurueckgekehrt) | .anmeldename] == [$z]' > /dev/null
    erwarte 200 "$ZWEITE" GET /api/benutzer \
        | jq -e '[.[] | select(.zurueckgekehrt)] == []' > /dev/null
    # Erneut entfernen: wieder mit Schlüsselwechsel, danach ist der Hinweis weg.
    antwort="$(erwarte 200 "$ERSTE" POST "/api/benutzer/$(benutzer_id "$ERSTE" "$ZWEITE")/entfernung")"
    wechsel_zu_ende "$antwort" > /dev/null
    erwarte 200 "$ERSTE" GET /api/benutzer \
        | jq -e --arg n "$ERSTE" '[.[] | {anmeldename, zurueckgekehrt}]
            == [{anmeldename: $n, zurueckgekehrt: false}]' > /dev/null
    anmeldung_scheitert "$ZWEITE" "$ZWEITES_PASSWORT"
}

# Die Sicherung $1 mit „ja“ wiederherstellen; danach sind alle abgemeldet und melden sich neu an.
zurueckspielen() {
    printf '%s\nja\n' "$ERSTES_PASSWORT" | ./wiederherstellen.sh "$1" | tee "$(a ja.txt)"
    grep -q "erneut entfernen" "$(a ja.txt)"
    anmelden "$ERSTE" "$ERSTES_PASSWORT"
    anmelden "$ZWEITE" "$ZWEITES_PASSWORT"
}

# Wen die Verwalterin als zurückgekehrt sieht, als JSON-Liste der Anmeldenamen.
zurueckgekehrt() {
    erwarte 200 "$ERSTE" GET /api/benutzer | jq -c '[.[] | select(.zurueckgekehrt) | .anmeldename]'
}

schritt_behalten() {
    cd "$QUELLE"
    local datei zweite_id antwort spaeter
    datei="$ZIEL/$(cat "$(a vor-entfernen)")"
    [ -f "$datei" ] || cp -p "$(a vor-entfernen.sicherung)" "$datei"
    zurueckspielen "$datei"
    test "$(zurueckgekehrt)" = "[\"$ZWEITE\"]"
    zweite_id="$(benutzer_id "$ERSTE" "$ZWEITE")"
    # Nur die Verwalterin behält, und nur, wen eine Wiederherstellung zurückgebracht hat.
    test "$(anfrage "$ZWEITE" POST "/api/benutzer/$zweite_id/behalten")" = 403
    test "$(anfrage "$ERSTE" POST "/api/benutzer/$(benutzer_id "$ERSTE" "$ERSTE")/behalten")" = 409
    test "$(zurueckgekehrt)" = "[\"$ZWEITE\"]"
    test "$(anfrage "$ERSTE" POST "/api/benutzer/$zweite_id/behalten")" = 204
    test "$(zurueckgekehrt)" = "[]"
    test "$(anfrage "$ERSTE" POST "/api/benutzer/$zweite_id/behalten")" = 409
    # Die Person bleibt, mit ihrem Passwort aus der Zeit der Sicherung und ihren Akten.
    anmelden "$ZWEITE" "$ZWEITES_PASSWORT"
    erwarte 200 "$ZWEITE" GET "$V/akten" | jq -S . | diff "$(a akten-vorher-$ZWEITE.json)" -
    # Das Audit-Log hält das Behalten fest: wer, welche Person, welches Feld, ohne Wert (E-55).
    docker compose exec -T db psql -U postgres -d finanzmanager -tAc \
        "SELECT benutzer_id, felder FROM audit_log
         WHERE entitaet_typ = 'benutzer' AND entitaet_id = '$zweite_id' AND aktion = 'aendern'
           AND 'behalten_am' = ANY (felder)" > "$(a audit-behalten.txt)"
    test "$(cat "$(a audit-behalten.txt)")" = "$(benutzer_id "$ERSTE" "$ERSTE")|{behalten_am}"
    # Eine spätere Sicherung trägt die Entscheidung. Wird die Person danach entfernt und bringt
    # diese Sicherung sie zurück, erscheint der Hinweis wieder.
    ./sichern.sh < /dev/null
    spaeter="$(find "$ZIEL" -name 'finanzmanager-*.sicherung' | sort | tail -n 1)"
    test "$(benutzer_im_kopf "$spaeter")" = 2
    cp -p "$spaeter" "$(a nach-behalten.sicherung)"
    antwort="$(erwarte 200 "$ERSTE" POST "/api/benutzer/$zweite_id/entfernung")"
    wechsel_zu_ende "$antwort" > /dev/null
    test "$(zurueckgekehrt)" = "[]"
    anmeldung_scheitert "$ZWEITE" "$ZWEITES_PASSWORT"
    [ -f "$spaeter" ] || cp -p "$(a nach-behalten.sicherung)" "$spaeter"
    test "$(probe "$spaeter" "$ERSTES_PASSWORT")" = 0
    grep -q "kämen 1 Person zurück" "$(a probe.txt)"
    zurueckspielen "$spaeter"
    test "$(zurueckgekehrt)" = "[\"$ZWEITE\"]"
    # Zum Schluss wieder entfernt, wie nach dem Schritt davor.
    antwort="$(erwarte 200 "$ERSTE" POST "/api/benutzer/$zweite_id/entfernung")"
    wechsel_zu_ende "$antwort" > /dev/null
    erwarte 200 "$ERSTE" GET /api/benutzer \
        | jq -e --arg n "$ERSTE" '[.[] | {anmeldename, zurueckgekehrt}]
            == [{anmeldename: $n, zurueckgekehrt: false}]' > /dev/null
    anmeldung_scheitert "$ZWEITE" "$ZWEITES_PASSWORT"
}

schritt_protokolle() {
    cd "$QUELLE"
    local geheimnisse=(
        "$ERSTE" "$ZWEITE" "$ERSTES_PASSWORT" "$ZWEITES_PASSWORT" Noch-ein-Passwort-3
        "$(cat "$(a einmalcode)")" "$(cat "$(a einladungscode-1)")" "$(cat "$(a einladungscode-2)")"
        "$(cat "$(a "schluessel-$ERSTE")")" "$(cat "$(a "schluessel-$ZWEITE")")"
        "$GLAEUBIGER_1" "$GLAEUBIGER_2" Nordlicht Suedwind "$AKTENZEICHEN_1" "$AKTENZEICHEN_2"
        "$IBAN_2" "$DATEI_1" "$DATEI_2" "$DATEI_NACHTRAG" Vertrag_ Mahnung_ Nachtrag_
    )
    local wert
    for wert in "${geheimnisse[@]}"; do
        [ -n "$wert" ] || fehler "Ein Prüfwert ist leer."
    done
    # Protokolle aller Dienste, auch der Datenbank, über den ganzen Ablauf.
    docker compose logs --no-color > "$(a protokolle.txt)"
    test -s "$(a protokolle.txt)"
    # Audit-Log: wer, wann, was, mit Feldnamen, ohne Werte (E-55).
    docker compose exec -T db psql -U postgres -d finanzmanager -tAc \
        'COPY (SELECT * FROM audit_log) TO STDOUT' > "$(a audit.txt)"
    test -s "$(a audit.txt)"
    local funde=0 datei
    for datei in protokolle.txt audit.txt; do
        for wert in "${geheimnisse[@]}"; do
            if grep -qiF -- "$wert" "$(a "$datei")"; then
                printf 'FEHLER: %s enthält „%s“.\n' "$datei" "$wert" >&2
                funde=$((funde + 1))
            fi
        done
    done
    [ "$funde" = 0 ] || fehler "$funde Personendaten in Protokollen oder im Audit-Log."
    echo "Protokolle und Audit-Log ohne Personendaten ($(wc -l < "$(a protokolle.txt)") Zeilen, $(wc -l < "$(a audit.txt)") Einträge)."
}

case "${1:-}" in
    start) schritt_start ;;
    einrichten) schritt_einrichten ;;
    einladen) schritt_einladen ;;
    freigeben) schritt_freigeben ;;
    sichern) schritt_sichern ;;
    entfernen) schritt_entfernen ;;
    wiederherstellen) schritt_wiederherstellen ;;
    behalten) schritt_behalten ;;
    protokolle) schritt_protokolle ;;
    *)
        echo "Aufruf: $0 start|einrichten|einladen|freigeben|sichern|entfernen|wiederherstellen|behalten|protokolle" >&2
        exit 2
        ;;
esac
