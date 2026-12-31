#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Update vom jüngsten Release auf den aktuellen Stand (CI, Job „Update vom letzten Release“;
# Fachkonzept 11.2, „Ablauf eines Updates“). Jeder Schritt ist ein Aufruf mit eigenem Namen:
#
#   release      Jüngstes veröffentlichtes Release laden, Archiv gegen die Prüfsumme prüfen,
#                auspacken und mit install.sh einrichten wie ein Nutzer (Images aus ghcr.io).
#   daten        Haushalt mit Einmalcode, Akte mit Buchungen, Dokument, Konto mit Umsatz, eine
#                Sicherung.
#   testfassung  Images des aktuellen Stands bauen und als veröffentlichte Fassung verpacken.
#   rueckweg     Absichtlich scheiterndes Update: zurück zu alten Images und Sicherung.
#   update       Update mit update.sh auf den aktuellen Stand und Prüfungen danach.
#   zweite-person  Nach dem Update eine zweite Person einladen (M9a, E-56): Die Betriebsart ist
#                bis dahin „einzel“, ihre Sicherung trägt die Umschläge beider, und ihr Passwort
#                öffnet sie, die Sicherung von vor dem Update aber nicht.
#   windows-rueckweg  Wie „rueckweg“, mit installer/windows/update.ps1 unter pwsh.
#   windows-update    Update mit update.ps1 auf denselben Stand (die Testfassung) und Prüfungen.
#   alle-module  Der Haushalt aus dem Release nutzt die neuen Module: .github/skripte/
#                alle_module.py legt Konten, Forderung, Depot und Liquidität an, neben der Akte.
#
# Für die beiden Windows-Schritte ersetzt die Attrappe der Plattformschicht
# (backend/tests/installer/windows/plattform-attrappe.ps1) die Datei plattform.ps1 in der
# Installation und in umgepackten Archiven; Docker Desktop, BitLocker und Zugriffsrechte prüft
# der Job „Installer (Windows)“. Alles andere läuft, wie es ausgeliefert wird.
#
# Ist das Release nicht erreichbar, scheitert „release“; übersprungen wird nichts.
#
# Testweg für die Images des aktuellen Stands (nur hier, nie beim Nutzer): install.sh nimmt in
# bilder.env nur Images unter ghcr.io mit festem Digest an, und diese Prüfung bleibt, wie sie
# ist. Die Images eines Pull Requests gehören aber nicht ins öffentliche ghcr.io. „testfassung“
# startet deshalb auf diesem Runner eine eigene Registry unter dem Namen ghcr.io: an 127.0.0.1,
# mit einem Zertifikat, dem nur der Docker-Daemon dieses Runners vertraut
# (/etc/docker/certs.d/ghcr.io), und einem Eintrag in /etc/hosts. Das geschieht erst, nachdem
# „release“ die Images des Releases aus dem echten ghcr.io geladen hat. Die Testimages liegen
# unter ghcr.io/ci-pruefung/…, einem Namen, den es im echten ghcr.io für dieses Projekt nicht
# gibt. update.sh, install.sh und bilder.env laufen unverändert wie beim Nutzer.
set -euo pipefail

QUELLE="$(cd "$(dirname "$0")/../.." && pwd)"
REPO="${GITHUB_REPOSITORY:-hpdeising/Finanzmanager}"
ARBEIT="${RUNNER_TEMP:?RUNNER_TEMP fehlt}/update"
ADRESSE="http://127.0.0.1:8080"
PASSWORT="Update-Passwort-1"
# Die zweite, erfundene Person für den Weg auf M9a.
ZWEITE="jonas"
ZWEITES_PASSWORT="Update-Passwort-2"
STICHTAG="2026-12-01"
REGISTRY_BILD="registry:3.0.0@sha256:6c5666b861f3505b116bb9aa9b25175e71210414bd010d92035ff64018f9457e"
TESTBILDER="ghcr.io/ci-pruefung"

fehler() {
    printf 'FEHLER: %s\n' "$@" >&2
    exit 1
}

# Höchste Revision der Migrationen in einem Quellbaum (Dateinamen beginnen mit der Nummer).
kopf_revision() {
    local datei
    datei="$(find "$1/backend/migrations/versions" -name '[0-9]*.py' | sort | tail -n 1)"
    sed -n 's/^revision[^=]*= *"\(.*\)"$/\1/p' "$datei"
}

installation() {
    cat "$ARBEIT/installation"
}

# Stand der Datenbank, wie Alembic ihn vermerkt.
alembic_stand() {
    docker compose exec -T db psql -U postgres -d finanzmanager -tAc \
        'SELECT version_num FROM alembic_version'
}

# Image, mit dem ein Dienst gerade läuft.
laufendes_bild() {
    docker inspect --format '{{.Config.Image}}' "$(docker compose ps --quiet "$1")"
}

anmelden() {
    curl --fail --silent --show-error --cookie-jar "$ARBEIT/sitzung" -X POST \
        -H 'content-type: application/json' \
        -d "$(jq -n --arg p "$PASSWORT" '{anmeldename: "update", passwort: $p}')" \
        --output "$ARBEIT/anmeldung.json" "$ADRESSE/api/anmeldung"
}

lies() {
    curl --fail --silent --show-error --cookie "$ARBEIT/sitzung" "$ADRESSE$1"
}

# Wartet, bis der Sicherungsdienst einen Auftrag erledigt hat, und gibt den Pfad der Sicherung
# im Ziel aus. $1: Auftrag, $2: Datei mit dem Sitzungscookie.
warte_auf_sicherung() {
    local status datei
    for _ in $(seq 1 90); do
        curl --fail --silent --show-error --cookie "$2" \
            --output "$ARBEIT/auftrag.json" "$ADRESSE/api/sicherungsauftraege/$1"
        status="$(jq -r .status "$ARBEIT/auftrag.json")"
        case "$status" in
            fertig)
                datei="$(jq -r .datei "$ARBEIT/auftrag.json")"
                printf 'sicherungen/%s\n' "$(basename "$datei")"
                return 0
                ;;
            fehlgeschlagen) fehler "Der Sicherungsdienst ist gescheitert." ;;
        esac
        sleep 1
    done
    fehler "Der Sicherungsdienst hat den Auftrag $1 nicht erledigt."
}

# Bestätigt einen Wiederherstellungsschlüssel und gibt den Pfad der Sicherung aus, die die
# Bestätigung auslöst (E-44). $1: Sitzungscookie, $2: Antwort mit dem CSRF-Token, $3: Schlüssel.
bestaetige() {
    curl --fail --silent --show-error --cookie "$1" -X POST \
        -H 'content-type: application/json' \
        -H "X-CSRF-Token: $(jq -r .csrf_token "$2")" \
        -d "$(jq -n --rawfile s "$3" '{wiederherstellungsschluessel: $s}')" \
        --output "$ARBEIT/bestaetigung.json" \
        "$ADRESSE/api/zugang/wiederherstellungsschluessel/bestaetigung"
    warte_auf_sicherung "$(jq -r .sicherungsauftrag "$ARBEIT/bestaetigung.json")" "$1"
}

# Der Haushalt ist eingerichtet: Das Update zeigt weder den Einmalcode noch den Hinweis zur
# Einrichtung. $1: Ausgabe des Updates. Auszuführen im Installationsordner.
ohne_einmalcode() {
    local code
    code="$(sed -n 's/^FINANZMANAGER_EINMALCODE=//p' .env | tail -n 1)"
    [ -n "$code" ] || fehler "Kein Einmalcode in der .env."
    if grep -qF -e "$code" -e Einmalcode -e "Dort legst du den Haushalt" "$1"; then
        fehler "Das Update zeigt den Einmalcode, obwohl der Haushalt eingerichtet ist."
    fi
}

# Kopf einer Sicherung. Die Datei gehört dem Container (Rechte 600); lesen nur mit sudo.
kopf() {
    sudo tar -xOf "$1" kopf.json
}

# Etwas über die Schnittstelle anlegen: Pfad, Körper als JSON; Ausgabe ist die ID.
lege_an() {
    curl --fail --silent --show-error --cookie "$ARBEIT/sitzung" -X POST \
        -H 'content-type: application/json' \
        -H "X-CSRF-Token: $(jq -r .csrf_token "$ARBEIT/anmeldung.json")" \
        -d "$2" "$ADRESSE$1" | jq -r .id
}

# Etwas über die Schnittstelle ersetzen: Pfad, Körper als JSON.
setze() {
    curl --fail --silent --show-error --cookie "$ARBEIT/sitzung" -X PUT \
        -H 'content-type: application/json' \
        -H "X-CSRF-Token: $(jq -r .csrf_token "$ARBEIT/anmeldung.json")" \
        -d "$2" "$ADRESSE$1"
}

# Konto $1 mit dem Stand $2 und je weiterem Argument einem Topf, in dem so viel liegt. Ausgabe sind
# die Kennungen, zuerst die des Kontos.
konto_mit_toepfen() {
    local name="$1" konto topf betrag
    konto="$(lege_an /api/konten/bankkonten "{\"art\": \"sparen\", \"name\": \"$name\",
        \"bekannter_stand\": \"$2\", \"bekannt_am\": \"2026-02-28\"}")"
    printf '%s\n' "$konto"
    shift 2
    for betrag in "$@"; do
        topf="$(lege_an /api/konten/bankkonten "{\"art\": \"sparen\", \"name\": \"$name $betrag\",
            \"hauptkonto_id\": \"$konto\", \"topf\": true}")"
        lege_an "/api/konten/bankkonten/$topf/umsaetze" \
            "{\"buchungstag\": \"2026-02-03\", \"betrag\": \"$betrag\"}" > /dev/null
        printf '%s\n' "$topf"
    done
}

# Was ein Update nicht ändern darf: Akte (Ereignisse und Berechnung zu festem Stichtag),
# Buchungen mit ihren Postings (aus der Datenbank, nur feste Spalten), Dokument samt Inhalt,
# Kontostände, Startbestand der Liquidität.
schnappschuss() {
    local ziel="$ARBEIT/$1" akte dokument
    mkdir -p "$ziel"
    akte="$(cat "$ARBEIT/akte")"
    dokument="$(cat "$ARBEIT/dokument")"
    lies /api/verbindlichkeiten/akten \
        | jq -S '[.[] | {id, aktenzeichen_glaeubiger, glaeubiger_name}]' > "$ziel/akten.json"
    # Das Aktenzeichen des Gläubigers steht ab Migration 0027 in der Liste „aktenzeichen“ (E-59);
    # gelesen wird es aus beiden Fassungen, damit der Vergleich den Übertrag prüft.
    lies "/api/verbindlichkeiten/akten/$akte?stichtag=$STICHTAG" | jq -S '{
        id, glaeubiger_name,
        aktenzeichen_glaeubiger: (.aktenzeichen_glaeubiger
            // ([.aktenzeichen[]? | select(.stelle == "glaeubiger") | .aktenzeichen] | first)),
        ereignisse: [.ereignisse[] | {id, typ, datum, betrag, storniert}],
        berechnung: (.berechnung | {hauptforderung, zinsen, kosten, restschuld, ueberzahlung})
    }' > "$ziel/akte.json"
    lies "/api/verbindlichkeiten/akten/$akte/dokumente" \
        | jq -S '[.[] | {id, art, dateiname, groesse, angelegt_am}]' > "$ziel/dokumente.json"
    lies "/api/verbindlichkeiten/akten/$akte/dokumente/$dokument/inhalt" > "$ziel/dokument.pdf"
    lies /api/konten/bankkonten | jq -S '[.[] | {id, art, name, stand}]' > "$ziel/konten.json"
    lies /api/liquiditaet/vorschau | jq -S '{startbestand, fehlende_bestaende}' \
        > "$ziel/startbestand.json"
    docker compose exec -T db psql -U postgres -d finanzmanager -tA -c "
        SELECT b.id, b.art, b.wertstellung, b.buchungsdatum, b.erfasst_am, b.storno_von,
               p.id, p.konto_id, p.betrag
        FROM buchung b JOIN posting p ON p.buchung_id = b.id
        ORDER BY b.id, p.id" > "$ziel/buchungen.txt"
}

vergleiche() {
    local datei
    for datei in akten.json akte.json dokumente.json dokument.pdf konten.json startbestand.json \
        buchungen.txt; do
        cmp "$ARBEIT/vorher/$datei" "$ARBEIT/$1/$datei" \
            || { diff "$ARBEIT/vorher/$datei" "$ARBEIT/$1/$datei" || true; fehler "$datei hat sich geändert."; }
    done
    echo "Akte, Buchungen, Dokument, Kontostände und Startbestand unverändert."
}

schritt_release() {
    rm -rf "$ARBEIT"
    mkdir -p "$ARBEIT/release"
    # Jüngstes veröffentlichtes Release, auch eine Vorabfassung; Entwürfe zählen nicht.
    local tag archiv id name
    tag="$(gh api "repos/$REPO/releases?per_page=100" \
        --jq '[.[] | select(.draft | not)] | sort_by(.published_at) | last | .tag_name // empty')"
    [ -n "$tag" ] || fehler "Kein veröffentlichtes Release in $REPO."
    echo "Jüngstes Release: $tag"
    archiv="finanzmanager-$tag.tar.gz"
    for name in "$archiv" "$archiv.sha256"; do
        id="$(gh api "repos/$REPO/releases/tags/$tag" \
            --jq ".assets[] | select(.name == \"$name\") | .id")"
        [ -n "$id" ] || fehler "Im Release $tag fehlt $name."
        gh api -H 'Accept: application/octet-stream' "repos/$REPO/releases/assets/$id" \
            > "$ARBEIT/release/$name"
    done
    # Wie im README („Installieren unter Linux“).
    (cd "$ARBEIT/release" && sha256sum -c "$archiv.sha256")
    tar -xzf "$ARBEIT/release/$archiv" -C "$ARBEIT"
    local ordner="$ARBEIT/finanzmanager-$tag"
    [ -f "$ordner/bilder.env" ] || fehler "Das Archiv enthält keine bilder.env."
    printf '%s\n' "$ordner" > "$ARBEIT/installation"
    printf '%s\n' "$tag" > "$ARBEIT/alt-fassung"
    cd "$ordner"
    installer/linux/install.sh --ohne-rueckfragen < /dev/null | tee "$ARBEIT/install.log"
    grep -F "Der Finanzmanager läuft: $ADRESSE" "$ARBEIT/install.log"
    local backend
    backend="$(sed -n 's/^FINANZMANAGER_BACKEND_BILD=//p' bilder.env)"
    printf '%s\n' "$backend" > "$ARBEIT/alt-backend"
    test "$(laufendes_bild backend)" = "$backend"
    test "$(alembic_stand)" = "$(kopf_revision "$ordner")"
    curl --fail --silent --show-error "$ADRESSE/api/info" \
        | jq -e --arg f "${tag#v}" '.version == $f'
}

schritt_daten() {
    cd "$(installation)"
    local code auftrag
    code="$(sed -n 's/^FINANZMANAGER_EINMALCODE=//p' .env | tail -n 1)"
    [ -n "$code" ] || fehler "Kein Einmalcode in der .env."
    curl --fail --silent --show-error --cookie-jar "$ARBEIT/sitzung" -X POST \
        -H 'content-type: application/json' \
        -d "$(jq -n --arg c "$code" --arg p "$PASSWORT" \
            '{bundesland: "SH", anmeldename: "update", passwort: $p, einmalcode: $c}')" \
        --output "$ARBEIT/einrichtung.json" "$ADRESSE/api/haushalt"
    jq -r .wiederherstellungsschluessel "$ARBEIT/einrichtung.json" > "$ARBEIT/schluessel"
    printf '%s\n' "$PASSWORT" > "$ARBEIT/passwort"
    curl --fail --silent --show-error --cookie "$ARBEIT/sitzung" -X POST \
        -H 'content-type: application/json' \
        -H "X-CSRF-Token: $(jq -r .csrf_token "$ARBEIT/einrichtung.json")" \
        -d "$(jq -n --rawfile s "$ARBEIT/schluessel" '{wiederherstellungsschluessel: $s}')" \
        --output "$ARBEIT/bestaetigung.json" \
        "$ADRESSE/api/zugang/wiederherstellungsschluessel/bestaetigung"
    # Die Bestätigung beauftragt den Sicherungsdienst; erst danach weiter.
    auftrag="$(jq -r .sicherungsauftrag "$ARBEIT/bestaetigung.json")"
    for _ in $(seq 1 90); do
        case "$(lies "/api/sicherungsauftraege/$auftrag" | jq -r .status)" in
            fertig) break ;;
            fehlgeschlagen) fehler "Der Sicherungsdienst ist gescheitert." ;;
        esac
        sleep 1
    done
    # Akte mit Buchungen: die Beispielakte (GK-0001, erfundene Daten) mit ihren Zahlungen.
    docker compose exec -T backend python -m app.module.verbindlichkeiten.beispiel | grep -q angelegt
    test "$(docker compose exec -T db psql -U postgres -d finanzmanager -tAc \
        'SELECT count(*) FROM buchung')" -gt 0
    anmelden
    local akte
    akte="$(lies /api/verbindlichkeiten/akten | jq -r '.[0].id')"
    printf '%s\n' "$akte" > "$ARBEIT/akte"
    printf '%%PDF-1.4\nUpdate Beleg\n%%%%EOF\n' > "$ARBEIT/beleg.pdf"
    # Bis v0.1.0a1 kam der Dateiname in der Query, seitdem im Header X-Dateiname. Die Anfrage
    # nennt ihn an beiden Stellen, damit sie für jede veröffentlichte Fassung passt; der Name
    # ist erfunden, und dieser Job prüft keine Protokolle. Die Query entfällt, sobald das
    # jüngste Release den Header kennt.
    curl --fail --silent --show-error --cookie "$ARBEIT/sitzung" -X POST \
        -H "X-CSRF-Token: $(jq -r .csrf_token "$ARBEIT/anmeldung.json")" \
        -H 'content-type: application/octet-stream' --data-binary @"$ARBEIT/beleg.pdf" \
        -H "X-Dateiname: UTF-8''beleg.pdf" --output "$ARBEIT/dokument.json" \
        "$ADRESSE/api/verbindlichkeiten/akten/$akte/dokumente?dateiname=beleg.pdf"
    jq -r .id "$ARBEIT/dokument.json" > "$ARBEIT/dokument"
    # Konto mit Umsatz (E-68, E-76). Vor Migration 0055 gibt die Person den Anfangsbestand an,
    # seitdem den bekannten Stand am Ende des Vortags. Der erste Zweig entfällt, sobald das
    # jüngste Release den bekannten Stand kennt.
    local bestand='"bekannter_stand": "500.00", "bekannt_am": "2026-01-31"' konto umsatz
    if [[ "$(alembic_stand)" < "0055" ]]; then
        bestand='"anfangsbestand": "500.00", "anfang_am": "2026-02-01"'
    fi
    konto="$(lege_an /api/konten/bankkonten "{\"art\": \"giro\", \"name\": \"Altes Konto\", $bestand}")"
    umsatz='{"buchungstag": "2026-02-03", "betrag": "-79.50", "gegenueber": "Stadtwerke Muster"}'
    lege_an "/api/konten/bankkonten/$konto/umsaetze" "$umsatz" > /dev/null
    lies /api/konten/bankkonten | jq -e '.[0].stand == "420.50"' > /dev/null \
        || fehler "Das Konto im Release hat einen anderen Stand als 420.50."
    # Drei Konten mit Töpfen für den Startbestand der Liquidität (E-78): vom ersten sind das Konto
    # und alle Töpfe gewählt, vom zweiten das Konto und einer von zwei Töpfen, vom dritten nur der
    # Topf. Migration 0064 stellt die Auswahl um, der Startbestand bleibt gleich: 100 + (900 - 200)
    # + 50. Seitdem zählt ein gewähltes Konto ganz, also 100 + 900 + 50. Der erste Betrag entfällt,
    # sobald das jüngste Release 0064 kennt.
    local alles teils nur startbestand=850.00
    if [[ ! "$(alembic_stand)" < "0064" ]]; then
        startbestand=1050.00
    fi
    mapfile -t alles < <(konto_mit_toepfen "Alles" 100.00 300.00)
    mapfile -t teils < <(konto_mit_toepfen "Teils" 900.00 300.00 200.00)
    mapfile -t nur < <(konto_mit_toepfen "Nur Topf" 80.00 50.00)
    setze /api/liquiditaet/einstellung "$(jq -n '{puffer: "0",
        geldbestaende: ($ARGS.positional | map("konten.konto:" + .))}' \
        --args "${alles[@]}" "${teils[@]:0:2}" "${nur[1]}")"
    lies /api/liquiditaet/vorschau | jq -e --arg s "$startbestand" '.startbestand == $s' > /dev/null \
        || fehler "Der Startbestand im Release ist nicht $startbestand."
    # Eine Sicherung mit der alten Fassung. Die Aufbewahrung behält je Tag nur die jüngste;
    # update.sh legt am selben Tag seine eigene von vor dem Update an, und über die läuft die
    # Probe nach dem Update.
    ./sichern.sh < /dev/null
    find sicherungen -name 'finanzmanager-*.sicherung' | sort | tail -n 1 > "$ARBEIT/sicherung"
    [ -s "$ARBEIT/sicherung" ] || fehler "sichern.sh hat keine Sicherung angelegt."
    schnappschuss vorher
    cmp "$ARBEIT/beleg.pdf" "$ARBEIT/vorher/dokument.pdf"
    test "$(jq '.ereignisse | length' "$ARBEIT/vorher/akte.json")" -gt 0
    test -s "$ARBEIT/vorher/buchungen.txt"
}

# Archiv einer veröffentlichten Fassung wie in .github/workflows/veroeffentlichen.yml, nur mit
# den Testimages; die Fassung in bilder.env ist frei wählbar.
verpacke() {
    local fassung="$1" ordner="$2"
    mkdir -p "$ordner/bilder"
    {
        echo "# Testfassung der CI ($fassung); nur auf diesem Runner gültig."
        echo "FINANZMANAGER_VERSION=$fassung"
        echo "FINANZMANAGER_BACKEND_BILD=$(cat "$ARBEIT/neu-backend")"
        echo "FINANZMANAGER_FRONTEND_BILD=$(cat "$ARBEIT/neu-frontend")"
        echo "FINANZMANAGER_QUELLCODE_URL=${GITHUB_SERVER_URL:-https://github.com}/$REPO/tree/${GITHUB_SHA:-main}"
    } > "$ordner/bilder/bilder.env"
    git -C "$QUELLE" archive --format=tar.gz --prefix="finanzmanager-$fassung/" \
        --add-file="$ordner/bilder/bilder.env" --output="$ordner/finanzmanager-$fassung.tar.gz" HEAD
    (cd "$ordner" && sha256sum "finanzmanager-$fassung.tar.gz" > "finanzmanager-$fassung.tar.gz.sha256")
}

schritt_testfassung() {
    cd "$QUELLE"
    local fassung
    fassung="v$(sed -n 's/^version = "\(.*\)"$/\1/p' backend/pyproject.toml)"
    printf '%s\n' "$fassung" > "$ARBEIT/neu-fassung"
    # Registry unter dem Namen ghcr.io, nur für diesen Runner (Kopf dieser Datei). Der Eintrag in
    # /etc/hosts kommt vor den Builds: dockerd (Go) liest die Datei höchstens alle 5 Sekunden
    # neu, und ein Push kurz nach dem Eintrag ging noch an das echte ghcr.io.
    echo "127.0.0.1 ghcr.io" | sudo tee -a /etc/hosts > /dev/null
    docker build --file backend/Dockerfile --tag "$TESTBILDER/finanzmanager-backend:$fassung" .
    docker build --file frontend/Dockerfile --tag "$TESTBILDER/finanzmanager-frontend:$fassung" .

    mkdir -p "$ARBEIT/registry"
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 1 \
        -subj /CN=ghcr.io -addext subjectAltName=DNS:ghcr.io \
        -keyout "$ARBEIT/registry/ghcr.key" -out "$ARBEIT/registry/ghcr.crt" 2> /dev/null
    chmod 644 "$ARBEIT/registry/ghcr.key"
    sudo mkdir -p /etc/docker/certs.d/ghcr.io
    sudo cp "$ARBEIT/registry/ghcr.crt" /etc/docker/certs.d/ghcr.io/ca.crt
    docker run --detach --name ghcr-attrappe --publish 127.0.0.1:443:443 \
        --volume "$ARBEIT/registry:/certs:ro" \
        --env REGISTRY_HTTP_ADDR=0.0.0.0:443 \
        --env REGISTRY_HTTP_TLS_CERTIFICATE=/certs/ghcr.crt \
        --env REGISTRY_HTTP_TLS_KEY=/certs/ghcr.key \
        "$REGISTRY_BILD" > /dev/null
    for _ in $(seq 1 30); do
        curl --fail --silent --cacert "$ARBEIT/registry/ghcr.crt" https://ghcr.io/v2/ > /dev/null && break
        sleep 1
    done
    curl --fail --silent --show-error --cacert "$ARBEIT/registry/ghcr.crt" https://ghcr.io/v2/ > /dev/null

    local teil bild digest
    for teil in backend frontend; do
        bild="$TESTBILDER/finanzmanager-$teil"
        docker push --quiet "$bild:$fassung" > /dev/null
        # Angekommen ist es in der Attrappe, nicht anderswo.
        curl --fail --silent --show-error --cacert "$ARBEIT/registry/ghcr.crt" \
            "https://ghcr.io/v2/${bild#ghcr.io/}/tags/list" | jq -e --arg f "$fassung" '.tags | index($f)'
        digest="$(docker inspect --format '{{range .RepoDigests}}{{println .}}{{end}}' "$bild:$fassung" \
            | grep -x "$bild@sha256:[0-9a-f]\{64\}")"
        printf '%s\n' "$digest" > "$ARBEIT/neu-$teil"
        # update.sh soll die Images aus der Registry laden, nicht aus dem lokalen Bestand.
        docker image rm --force "$(docker image inspect --format '{{.Id}}' "$bild:$fassung")" > /dev/null
    done
    if [ "$(cat "$ARBEIT/neu-backend")" = "$(cat "$ARBEIT/alt-backend")" ]; then
        fehler "Das Testimage gleicht dem des Releases; das Update prüfte nichts."
    fi
    verpacke "$fassung" "$ARBEIT/testfassung"
    # Eine Fassung, die nicht zu ihren Images passt: Die Funktionsprüfung von update.sh scheitert
    # erst, nachdem der Dienst „einrichtung“ mit dem neuen Image gelaufen ist.
    verpacke v99.0.0 "$ARBEIT/kaputt"
}

schritt_rueckweg() {
    cd "$(installation)"
    local alt neu status=0
    alt="$(cat "$ARBEIT/alt-fassung")"
    neu="$(cat "$ARBEIT/neu-fassung")"
    cp .env "$ARBEIT/env-vorher"
    cp bilder.env "$ARBEIT/bilder-vorher"
    # Das Zurückspielen fragt nach dem Passwort; am Terminal wie beim Nutzer.
    python3 "$QUELLE/.github/skripte/terminal.py" \
        --antwort "aus der Zeit der Sicherung: " "$ARBEIT/passwort" \
        -- installer/linux/update.sh "$ARBEIT/kaputt/finanzmanager-v99.0.0.tar.gz" \
        > "$ARBEIT/rueckweg.log" 2>&1 || status=$?
    cat "$ARBEIT/rueckweg.log"
    test "$status" = 1 || fehler "update.sh endete mit $status statt 1."
    grep -F "Das Backend meldet die Fassung „${neu#v}“ statt 99.0.0" "$ARBEIT/rueckweg.log"
    grep -F "Die neue Fassung lief schon an der Datenbank" "$ARBEIT/rueckweg.log"
    grep -F "Das Update ist gescheitert; die Vorversion $alt läuft wieder." "$ARBEIT/rueckweg.log"
    test ! -e .aktualisierung
    cmp .env "$ARBEIT/env-vorher"
    cmp bilder.env "$ARBEIT/bilder-vorher"
    test "$(laufendes_bild backend)" = "$(cat "$ARBEIT/alt-backend")"
    test "$(alembic_stand)" = "$(kopf_revision "$(installation)")"
    curl --fail --silent --show-error "$ADRESSE/api/info" | jq -e --arg f "${alt#v}" '.version == $f'
    anmelden
    schnappschuss rueckweg
    vergleiche rueckweg
}

schritt_update() {
    cd "$(installation)"
    local neu alt_kopf neu_kopf sicherung
    neu="$(cat "$ARBEIT/neu-fassung")"
    alt_kopf="$(alembic_stand)"
    grep PASSWORT= .env > "$ARBEIT/passwoerter"
    installer/linux/update.sh "$ARBEIT/testfassung/finanzmanager-$neu.tar.gz" < /dev/null \
        | tee "$ARBEIT/update.log"
    grep -F "Aktualisiert auf $neu." "$ARBEIT/update.log"
    ohne_einmalcode "$ARBEIT/update.log"
    test ! -e .aktualisierung
    grep PASSWORT= .env | cmp - "$ARBEIT/passwoerter"
    # Die neuen Images laufen, und die Migrationen des aktuellen Stands sind angewandt.
    grep -Fx "FINANZMANAGER_BACKEND_BILD=$(cat "$ARBEIT/neu-backend")" .env
    grep -Fx "FINANZMANAGER_FRONTEND_BILD=$(cat "$ARBEIT/neu-frontend")" .env
    test "$(laufendes_bild backend)" = "$(cat "$ARBEIT/neu-backend")"
    test "$(laufendes_bild frontend)" = "$(cat "$ARBEIT/neu-frontend")"
    neu_kopf="$(kopf_revision "$QUELLE")"
    test "$(alembic_stand)" = "$neu_kopf"
    echo "Migrationen: $alt_kopf → $neu_kopf"
    # Anmeldung mit dem alten Passwort; Akte, Buchungen und Dokument wie vorher.
    anmelden
    # Die erste Anmeldung nach dem Update auf M9a (Migration 0020) legt das Schlüsselpaar an
    # und gibt einen neuen Wiederherstellungsschlüssel aus; der alte öffnet danach nur noch
    # ältere Sicherungen (Fachkonzept E-56). Spätere Fassungen geben bei der Anmeldung keinen aus.
    jq -r '.wiederherstellungsschluessel // empty' "$ARBEIT/anmeldung.json" \
        > "$ARBEIT/schluessel-neu"
    if [[ "$alt_kopf" < "0020" ]] && [ ! -s "$ARBEIT/schluessel-neu" ]; then
        fehler "Die erste Anmeldung nach dem Update gab keinen neuen Schlüssel aus."
    fi
    if [ -s "$ARBEIT/schluessel-neu" ]; then
        # Die Antwort nennt die Umstellung, und der neue Schlüssel ist noch nicht bestätigt; bis
        # dahin zeigt die Oberfläche nichts anderes. Die Bestätigung löst sofort eine Sicherung im
        # neuen Format aus: Version 2, Umschläge des privaten Schlüssels und des DEK (E-56).
        jq -e '.schluessel_umgestellt == true and .wiederherstellung_bestaetigt == false' \
            "$ARBEIT/anmeldung.json" > /dev/null \
            || fehler "Die erste Anmeldung nach dem Update nennt die Umstellung nicht."
        sicherung="$(bestaetige "$ARBEIT/sitzung" "$ARBEIT/anmeldung.json" "$ARBEIT/schluessel-neu")"
        kopf "$sicherung" | jq -e '.version == 2 and (.dek_umschlaege | length) >= 1
            and ([.umschlaege[].inhalt] | unique) == ["privat"]
            and ([.umschlaege[].art] | sort) == ["passwort", "wiederherstellung"]' > /dev/null \
            || fehler "Die Sicherung nach der Bestätigung hat nicht das neue Format."
        echo "Neuer Schlüssel bestätigt; Sicherung im neuen Format: ${sicherung##*/}"
    fi
    schnappschuss nachher
    vergleiche nachher
    # Probe mit dem Wiederherstellungsschlüssel über die Sicherung von vor dem Update: die, die
    # update.sh mit der alten Fassung angelegt hat. Ihr Kopf nennt den alten Stand der
    # Migrationen.
    sicherung="$(sed -n 's/^.*Die Sicherung von vorher: //p' "$ARBEIT/update.log" | tail -n 1)"
    [ -n "$sicherung" ] && [ -f "$sicherung" ] \
        || fehler "update.sh nennt keine Sicherung von vor dem Update."
    test "$(kopf "$sicherung" | jq -r .revision)" = "$alt_kopf"
    ./wiederherstellen.sh --nur-pruefen --nur-schluessel "$sicherung" < "$ARBEIT/schluessel" \
        | tee "$ARBEIT/probe.log"
    grep -F "Probe bestanden" "$ARBEIT/probe.log"
    # Die Sicherung von vor dem Update ist gekennzeichnet (vom install.sh der neuen Fassung, weil
    # das update.sh des Releases es noch nicht kann) und übersteht eine weitere Sicherung am
    # selben Tag, die sonst nur die jüngste des Tages behielte (Fachkonzept 11.1, Aufbewahrung).
    test "$(cat sicherungen/finanzmanager-vor-update.txt)" = "${sicherung##*/}"
    ./sichern.sh < /dev/null | tee "$ARBEIT/danach.log"
    neueste="$(find sicherungen -name 'finanzmanager-*.sicherung' | sort | tail -n 1)"
    [ "$neueste" != "${sicherung#./}" ] || fehler "sichern.sh hat keine neue Sicherung angelegt."
    test "$(tag_der_sicherung "$neueste")" = "$(tag_der_sicherung "$sicherung")" \
        || fehler "Die weitere Sicherung liegt nicht am selben Tag; der Beleg gilt nicht."
    [ -f "$sicherung" ] || fehler "Die Aufbewahrung hat die Sicherung von vor dem Update gelöscht."
    echo "Sicherung von vor dem Update nach einer weiteren am selben Tag noch da: ${sicherung##*/}"
    if [ -s "$ARBEIT/schluessel-neu" ]; then
        # Die neue Sicherung öffnet nur der neue Wiederherstellungsschlüssel (E-56).
        ./wiederherstellen.sh --nur-pruefen --nur-schluessel "$neueste" \
            < "$ARBEIT/schluessel-neu" | tee "$ARBEIT/probe-neu.log"
        grep -F "Probe bestanden" "$ARBEIT/probe-neu.log"
        # Exit-Code 3: Der Schlüssel öffnet die Sicherung nicht (app.kern.sicherung).
        local status=0
        ./wiederherstellen.sh --nur-pruefen --nur-schluessel "$neueste" \
            < "$ARBEIT/schluessel" > "$ARBEIT/probe-alt.log" 2>&1 || status=$?
        test "$status" = 3 || fehler "Alter Schlüssel, neue Sicherung: Exit-Code $status statt 3."
        # Ab hier gilt der neue Schlüssel, auch für die Probe unter Windows.
        cp "$ARBEIT/schluessel-neu" "$ARBEIT/schluessel"
    fi
}

# Nach dem Update auf M9a: eine zweite Person (E-51, E-53, E-56). Weder Installer noch Update
# wählen eine Betriebsart; die wählt der Verwalter beim Einladen der zweiten Person.
schritt_zweite_person() {
    cd "$(installation)"
    local code sicherung vor status=0
    anmelden
    test "$(lies /api/haushalt | jq -r .betriebsart)" = einzel \
        || fehler "Nach dem Update ist die Betriebsart nicht einzel."
    code="$(curl --fail --silent --show-error --cookie "$ARBEIT/sitzung" -X POST \
        -H 'content-type: application/json' \
        -H "X-CSRF-Token: $(jq -r .csrf_token "$ARBEIT/anmeldung.json")" \
        -d '{"betriebsart": "haushalt_gemeinsam"}' \
        "$ADRESSE/api/einladungen" | jq -r .einladungscode)"
    curl --fail --silent --show-error --cookie-jar "$ARBEIT/sitzung-2" -X POST \
        -H 'content-type: application/json' \
        -d "$(jq -n --arg c "$code" --arg n "$ZWEITE" --arg p "$ZWEITES_PASSWORT" \
            '{einladungscode: $c, anmeldename: $n, passwort: $p}')" \
        --output "$ARBEIT/annahme.json" "$ADRESSE/api/einladung/annahme"
    jq -r .wiederherstellungsschluessel "$ARBEIT/annahme.json" > "$ARBEIT/schluessel-2"
    test "$(lies /api/haushalt | jq -r .betriebsart)" = haushalt_gemeinsam
    # Die Bestätigung ihres Schlüssels löst eine Sicherung aus; ihr Kopf trägt die Umschläge
    # beider Personen.
    sicherung="$(bestaetige "$ARBEIT/sitzung-2" "$ARBEIT/annahme.json" "$ARBEIT/schluessel-2")"
    test "$(kopf "$sicherung" | jq '[.umschlaege[].benutzer_id] | unique | length')" = 2 \
        || fehler "Die Sicherung trägt nicht die Umschläge beider Personen."
    # Das Passwort der zweiten Person öffnet die ganze Sicherung (P-25).
    printf '%s\n' "$ZWEITES_PASSWORT" | ./wiederherstellen.sh --nur-pruefen "$sicherung" \
        | tee "$ARBEIT/probe-zweite.log"
    grep -F "Probe bestanden" "$ARBEIT/probe-zweite.log"
    # Die Sicherung von vor dem Update kennt sie nicht; Exit-Code 3 (app.kern.sicherung).
    vor="sicherungen/$(cat sicherungen/finanzmanager-vor-update.txt)"
    printf '%s\n' "$ZWEITES_PASSWORT" | ./wiederherstellen.sh --nur-pruefen "$vor" \
        > "$ARBEIT/probe-zweite-vor.log" 2>&1 || status=$?
    test "$status" = 3 || fehler "Zweite Person, Sicherung von vor dem Update: Exit-Code $status statt 3."
    if grep -qF "$ZWEITES_PASSWORT" "$ARBEIT/probe-zweite.log" "$ARBEIT/probe-zweite-vor.log"; then
        fehler "Das Passwort stand in der Ausgabe."
    fi
}

# Archiv einer Fassung mit der Attrappe der Windows-Plattformschicht, neu verpackt und mit neuer
# Prüfsumme (Kopf dieser Datei).
windows_archiv() {
    local quelle="$1" ziel="$2" name zwischen ordner
    name="$(basename "$quelle")"
    zwischen="$ARBEIT/umpacken"
    rm -rf "$zwischen"
    mkdir -p "$zwischen" "$ziel"
    tar -xzf "$quelle" -C "$zwischen"
    ordner="$(basename "$zwischen"/finanzmanager-v*)"
    cp "$QUELLE/backend/tests/installer/windows/plattform-attrappe.ps1" \
        "$zwischen/$ordner/installer/windows/plattform.ps1"
    tar -czf "$ziel/$name" -C "$zwischen" "$ordner"
    (cd "$ziel" && sha256sum "$name" > "$name.sha256")
    rm -rf "$zwischen"
}

schritt_windows_rueckweg() {
    cd "$(installation)"
    local neu status=0
    neu="$(cat "$ARBEIT/neu-fassung")"
    windows_archiv "$ARBEIT/testfassung/finanzmanager-$neu.tar.gz" "$ARBEIT/windows"
    windows_archiv "$ARBEIT/kaputt/finanzmanager-v99.0.0.tar.gz" "$ARBEIT/windows"
    cp "$QUELLE/backend/tests/installer/windows/plattform-attrappe.ps1" installer/windows/plattform.ps1
    cp .env "$ARBEIT/env-vorher"
    cp bilder.env "$ARBEIT/bilder-vorher"
    anmelden
    schnappschuss windows-vorher
    python3 "$QUELLE/.github/skripte/terminal.py" \
        --antwort "aus der Zeit der Sicherung: " "$ARBEIT/passwort" \
        -- pwsh -NoProfile -File installer/windows/update.ps1 \
        "$ARBEIT/windows/finanzmanager-v99.0.0.tar.gz" > "$ARBEIT/windows-rueckweg.log" 2>&1 \
        || status=$?
    cat "$ARBEIT/windows-rueckweg.log"
    test "$status" = 1 || fehler "update.ps1 endete mit $status statt 1."
    grep -F "Das Backend meldet die Fassung '${neu#v}' statt 99.0.0" "$ARBEIT/windows-rueckweg.log"
    grep -F "Die neue Fassung lief schon an der Datenbank" "$ARBEIT/windows-rueckweg.log"
    grep -F "Das Update ist gescheitert; die Vorversion $neu laeuft wieder." "$ARBEIT/windows-rueckweg.log"
    test ! -e .aktualisierung
    cmp .env "$ARBEIT/env-vorher"
    cmp bilder.env "$ARBEIT/bilder-vorher"
    test "$(laufendes_bild backend)" = "$(cat "$ARBEIT/neu-backend")"
    curl --fail --silent --show-error "$ADRESSE/api/info" | jq -e --arg f "${neu#v}" '.version == $f'
    anmelden
    schnappschuss windows-rueckweg
    for datei in akten.json akte.json dokumente.json dokument.pdf konten.json startbestand.json \
        buchungen.txt; do
        cmp "$ARBEIT/windows-vorher/$datei" "$ARBEIT/windows-rueckweg/$datei" \
            || fehler "$datei hat sich beim Rückweg unter Windows geändert."
    done
}

schritt_windows_update() {
    cd "$(installation)"
    local neu sicherung
    neu="$(cat "$ARBEIT/neu-fassung")"
    grep PASSWORT= .env > "$ARBEIT/passwoerter"
    pwsh -NoProfile -File installer/windows/update.ps1 "$ARBEIT/windows/finanzmanager-$neu.tar.gz" \
        < /dev/null | tee "$ARBEIT/windows-update.log"
    grep -F "Aktualisiert auf $neu." "$ARBEIT/windows-update.log"
    ohne_einmalcode "$ARBEIT/windows-update.log"
    test ! -e .aktualisierung
    grep PASSWORT= .env | cmp - "$ARBEIT/passwoerter"
    grep -Fx "FINANZMANAGER_BACKEND_BILD=$(cat "$ARBEIT/neu-backend")" .env
    test "$(laufendes_bild backend)" = "$(cat "$ARBEIT/neu-backend")"
    test "$(alembic_stand)" = "$(kopf_revision "$QUELLE")"
    anmelden
    schnappschuss windows-nachher
    vergleiche windows-nachher
    # Die Sicherung von vor diesem Update ist gekennzeichnet, und die Probe mit dem
    # Wiederherstellungsschlüssel über wiederherstellen.ps1 besteht, am Terminal wie beim Nutzer.
    sicherung="$(sed -n 's/^.*Die Sicherung von vorher: //p' "$ARBEIT/windows-update.log" | tail -n 1)"
    [ -n "$sicherung" ] && [ -f "$sicherung" ] \
        || fehler "update.ps1 nennt keine Sicherung von vor dem Update."
    test "$(cat sicherungen/finanzmanager-vor-update.txt)" = "${sicherung##*/}"
    python3 "$QUELLE/.github/skripte/terminal.py" \
        --antwort "Wiederherstellungsschlüssel: " "$ARBEIT/schluessel" \
        -- pwsh -NoProfile -File wiederherstellen.ps1 "${sicherung##*/}" -NurPruefen -NurSchluessel \
        > "$ARBEIT/windows-probe.log" 2>&1 || { cat "$ARBEIT/windows-probe.log"; fehler "Probe gescheitert."; }
    grep -F "Probe bestanden" "$ARBEIT/windows-probe.log"
    if grep -qF "$(cat "$ARBEIT/schluessel")" "$ARBEIT/windows-probe.log"; then
        fehler "Der Schlüssel stand im Terminal."
    fi
}

# Tag einer Sicherung in der Zeitzone der Installation (Europe/Berlin, Fachkonzept 11.1) aus dem
# Zeitstempel im Namen, etwa finanzmanager-20261212T061243Z.sicherung.
tag_der_sicherung() {
    local stempel
    stempel="$(basename "$1" .sicherung)"
    stempel="${stempel#finanzmanager-}"
    TZ=Europe/Berlin date -d "${stempel:0:4}-${stempel:4:2}-${stempel:6:2}T${stempel:9:2}:${stempel:11:2}:${stempel:13:2}Z" +%F
}

schritt_alle_module() {
    FM_ADRESSE="$ADRESSE" FM_ANMELDENAME=update FM_PASSWORT="$PASSWORT" \
        FM_ARBEIT="$ARBEIT/alle-module" FM_ORDNER="$(installation)" python3 "$QUELLE/.github/skripte/alle_module.py" haushalt
}

case "${1:-}" in
    release) schritt_release ;;
    daten) schritt_daten ;;
    testfassung) schritt_testfassung ;;
    rueckweg) schritt_rueckweg ;;
    update) schritt_update ;;
    zweite-person) schritt_zweite_person ;;
    windows-rueckweg) schritt_windows_rueckweg ;;
    windows-update) schritt_windows_update ;;
    alle-module) schritt_alle_module ;;
    *) fehler "Aufruf: $0 release|daten|testfassung|rueckweg|update|zweite-person|windows-rueckweg|windows-update|alle-module" ;;
esac
