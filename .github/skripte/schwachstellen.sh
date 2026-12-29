#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Gleicht das, was wir ausliefern, mit einer Schwachstellen-Datenbank ab. Zwei Aufrufe:
#   .github/skripte/schwachstellen.sh vor-release <Backend:Tag> <Oberfläche:Tag>
#       Im Workflow „Veröffentlichen“, im Probelauf und vor „Tag setzen“: die eben gebauten Images,
#       die npm-Pakete der Oberfläche und die fremden Images aus docker-compose.yml. Verhindert
#       ein Fund das Release, endet das Skript mit Code 1.
#   .github/skripte/schwachstellen.sh woechentlich <Ordner>
#       Im Workflow „Schwachstellen“: dasselbe für das veröffentlichte Release, das
#       schwachstellen-release.sh in den Ordner gelegt hat, dazu backend/uv.lock,
#       frontend/package-lock.json und die fremden Images des ausgecheckten Stands. Funde beenden
#       das Skript nicht mit Fehler; sie gehen als Ausgaben „funde“ und „text“ an den Job, der das
#       Issue pflegt.
#
# Das Release verhindern Funde der Stufe „hoch“ oder „kritisch“ mit korrigierter Fassung, in fremden
# Images aber nur, wenn die Registry für denselben Tag inzwischen einen anderen Digest nennt als den
# festgeschriebenen: Erst dann gibt es einen neuen Bau, den wir übernehmen können.
#
# Die Tabelle aller Funde steht in der Zusammenfassung des Laufs. Regeln, Ausnahmen und Texte:
# schwachstellen.py und schwachstellen-ausnahmen.toml. Lässt sich etwas nicht prüfen (Datenbank
# nicht erreichbar oder älter als fünf Tage, Image nicht ladbar, Digest eines Tags nicht abfragbar,
# keine Pakete erkannt), bricht das Skript ab, statt „keine Funde“ zu melden.
#
# Die npm-Pakete kommen aus package-lock.json, weil das Bundle im Image sie nur noch als
# zusammengefassten Code enthält; ohne Entwicklungspakete, wie im Bundle. Geprüft werden die Images
# für linux/amd64. Bibliotheken, die in Wheels eingebaut sind, prüft Grype nur über Meldungen zum
# Python-Paket.
#
# Grype bekommt weder den Zugang zu Docker noch die Umgebung des Laufs mit seinen Token; die Images
# mit Digest lädt es ohne Anmeldung aus der Registry.
set -eu

# Grype (Apache-2.0), nur Werkzeug der Workflows. Neue Fassung: Prüfsumme aus
# grype_<Fassung>_checksums.txt des Releases übernehmen.
GRYPE_FASSUNG=0.124.0
GRYPE_SHA256=eac3d7bfde660dcf286c32da3e470e1dd957fe5fe31bf4b32967587b35fb28fe

aufruf() {
    echo "Aufruf: schwachstellen.sh vor-release <Backend:Tag> <Oberfläche:Tag> | woechentlich <Ordner>" >&2
    exit 2
}

modus="${1:-}"
case "$modus" in
    vor-release) [ "$#" -eq 3 ] || aufruf ;;
    woechentlich) [ "$#" -eq 2 ] || aufruf ;;
    *) aufruf ;;
esac

hier="$(cd "$(dirname "$0")" && pwd)"
wurzel="$(cd "$hier/../.." && pwd)"
arbeit="$(mktemp -d)"
trap 'rm -rf "$arbeit"' EXIT
mkdir "$arbeit/tmp" "$arbeit/berichte"
trenner="$(printf '\t')"

archiv="$arbeit/grype.tar.gz"
curl --fail --silent --show-error --location --retry 4 --output "$archiv" \
    "https://github.com/anchore/grype/releases/download/v$GRYPE_FASSUNG/grype_${GRYPE_FASSUNG}_linux_amd64.tar.gz"
echo "$GRYPE_SHA256  $archiv" | sha256sum --check --quiet
tar -xzf "$archiv" -C "$arbeit" grype

# Im Arbeitsordner, damit keine Konfiguration aus dem Repository gilt; Ausnahmen stehen nur in
# schwachstellen-ausnahmen.toml.
grype() {
    (cd "$arbeit" && env -i HOME="$arbeit" TMPDIR="$arbeit/tmp" PATH=/usr/bin:/bin \
        GRYPE_CHECK_FOR_APP_UPDATE=false GRYPE_DB_AUTO_UPDATE=false \
        "$arbeit/grype" "$@" < /dev/null)
}

# scanne <release|main|release+main> <Bezeichnung> <Quelle für Grype> [<fester Digest> <Digest des
# Tags>]. Die Digests gibt es nur bei fremden Images. Die zweite Ausgabe von Grype nennt alle
# erkannten Pakete; daran erkennt schwachstellen.py eine Prüfung, die nichts gelesen hat.
nummer=0
scanne() {
    nummer=$((nummer + 1))
    bereich="$1"
    ort="$2"
    quelle="$3"
    digests=""
    [ "$#" -eq 3 ] || digests="$trenner$4$trenner$5"
    # Nur in der Registry gibt es mehrere Plattformen; bei Dateien lehnt Grype die Angabe ab.
    case "$quelle" in
        registry:*) set -- --platform linux/amd64 ;;
        *) set -- ;;
    esac
    echo "Prüfe $ort …"
    grype "$quelle" "$@" --output "json=$arbeit/berichte/$nummer.json" \
        --output "cyclonedx-json=$arbeit/berichte/$nummer.pakete.json"
    printf '%s\t%s\t%s%s\n' "$bereich" "$ort" "$nummer" "$digests" >> "$arbeit/berichte/liste.tsv"
}

scanne_lokal() {
    docker save --output "$arbeit/image.tar" "$2"
    scanne release "$1" "docker-archive:$arbeit/image.tar"
    rm "$arbeit/image.tar"
}

# Digest, den die Registry jetzt für ein Image wie postgres:18.7 nennt.
digest_des_tags() {
    docker buildx imagetools inspect "$1" --format '{{.Manifest.Digest}}' < /dev/null || {
        echo "Der Digest von $1 ließ sich nicht abfragen; die Prüfung ist unvollständig." >&2
        return 2
    }
}

# Images mit Digest: die fremden aus docker-compose.yml, mit bilder.env auch die eigenen.
scanne_mit_digest() {
    python3 "$hier/schwachstellen.py" bilder "$@" > "$arbeit/bilder.tsv"
    while IFS="$trenner" read -r art zu name bild; do
        if [ "$art" = fremd ]; then
            aktuell="$(digest_des_tags "${bild%@*}")"
            scanne "$zu" "$name" "registry:$bild" "${bild#*@}" "$aktuell"
        else
            scanne "$zu" "$name" "registry:$bild"
        fi
    done < "$arbeit/bilder.tsv"
}

grype db update

if [ "$modus" = vor-release ]; then
    scanne_lokal Backend "$2"
    scanne_lokal Oberfläche "$3"
    scanne release "Oberfläche (npm)" "file:$wurzel/frontend/package-lock.json"
    scanne_mit_digest --compose "$wurzel/docker-compose.yml"
else
    release="$(cd "$2" && pwd)"
    scanne_mit_digest --compose "$release/docker-compose.yml" --env "$release/bilder.env" \
        --main "$wurzel/docker-compose.yml"
    scanne release "Oberfläche (npm)" "file:$release/frontend/package-lock.json"
    scanne main backend/uv.lock "file:$wurzel/backend/uv.lock"
    scanne main frontend/package-lock.json "file:$wurzel/frontend/package-lock.json"
fi

python3 "$hier/schwachstellen.py" "$modus" --berichte "$arbeit/berichte" \
    --ausnahmen "$hier/schwachstellen-ausnahmen.toml"
