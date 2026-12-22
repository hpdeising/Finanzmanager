#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Erzeugt und prüft die Stücklisten (SBOM, CycloneDX) beider Images (Fachkonzept 11.3, E-16).
# Aufruf im Workflow „Veröffentlichen“, im Probelauf und beim Veröffentlichen:
#   .github/skripte/stuecklisten.sh <Tag> <Backend ohne Tag> <Oberfläche ohne Tag> <Zielordner>
# Nach dem Hochladen stehen in BACKEND_DIGEST und FRONTEND_DIGEST die Digests (sha256:…); die
# Stückliste nennt dann den Digest ihres Images. Im Probelauf fehlen sie.
#
# Syft liest das Image aus einer Datei und bekommt weder den Zugang zu Docker noch die Umgebung
# des Laufs mit seinen Token. Was es nicht finden kann, ergänzt stueckliste.py; jede Lücke gegen
# THIRD-PARTY-LICENSES bricht ab, und der Workflow legt kein Release an.
set -eu

# Syft (Apache-2.0), nur Werkzeug des Workflows. Neue Fassung: Prüfsumme aus
# syft_<Fassung>_checksums.txt des Releases übernehmen.
SYFT_FASSUNG=1.58.0
SYFT_SHA256=8bf6b1b9f1cd0b9eaca595f8f4b45f5d2815850a5b0f78d31fac0023772d24e8

tag="$1"
backend="$2"
frontend="$3"
ziel="$4"
hier="$(cd "$(dirname "$0")" && pwd)"
arbeit="$(mktemp -d)"
trap 'rm -rf "$arbeit"' EXIT
mkdir -p "$ziel"

archiv="$arbeit/syft.tar.gz"
curl --fail --silent --show-error --location --retry 4 --output "$archiv" \
    "https://github.com/anchore/syft/releases/download/v$SYFT_FASSUNG/syft_${SYFT_FASSUNG}_linux_amd64.tar.gz"
echo "$SYFT_SHA256  $archiv" | sha256sum --check --quiet
tar -xzf "$archiv" -C "$arbeit" syft

# Pakete des Images, ohne einzelne Dateien.
scanne() {
    docker save --output "$arbeit/image.tar" "$1"
    env -i HOME="$arbeit" PATH=/usr/bin:/bin SYFT_CHECK_FOR_APP_UPDATE=false \
        SYFT_FILE_METADATA_SELECTION=none "$arbeit/syft" scan "docker-archive:$arbeit/image.tar" \
        --quiet --output "cyclonedx-json@1.6=$2"
    rm "$arbeit/image.tar"
}

scanne "$backend:$tag" "$arbeit/backend.json"
docker run --rm --network none --entrypoint cat "$backend:$tag" \
    /app/THIRD-PARTY-LICENSES > "$arbeit/backend.lizenzen"
docker run --rm --interactive --network none --entrypoint python "$backend:$tag" - \
    < "$hier/stueckliste_nativ.py" > "$arbeit/nativ.json"
python3 "$hier/stueckliste.py" backend --syft "$arbeit/backend.json" \
    --lizenzen "$arbeit/backend.lizenzen" --nativ "$arbeit/nativ.json" \
    --name "$backend" --fassung "$tag" --digest "${BACKEND_DIGEST:-}" \
    --ziel "$ziel/finanzmanager-backend-$tag.cdx.json"

scanne "$frontend:$tag" "$arbeit/frontend.json"
docker run --rm --network none --entrypoint cat "$frontend:$tag" \
    /usr/share/nginx/html/THIRD-PARTY-LICENSES > "$arbeit/frontend.lizenzen"
python3 "$hier/stueckliste.py" frontend --syft "$arbeit/frontend.json" \
    --lizenzen "$arbeit/frontend.lizenzen" --lock "$hier/../../frontend/package-lock.json" \
    --name "$frontend" --fassung "$tag" --digest "${FRONTEND_DIGEST:-}" \
    --ziel "$ziel/finanzmanager-frontend-$tag.cdx.json"
