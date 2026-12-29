#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Lädt vom jüngsten veröffentlichten Release, was die wöchentliche Prüfung auf Schwachstellen
# braucht (.github/workflows/schwachstellen.yml):
#   .github/skripte/schwachstellen-release.sh <Zielordner>
# Danach liegen dort docker-compose.yml, bilder.env und frontend/package-lock.json aus dem Archiv
# des Releases, also genau das, was eine Installation bekommt.
#
# „Jüngstes“ heißt: zuletzt veröffentlicht, Vorabversionen eingeschlossen. Die Schnittstelle
# releases/latest kennt keine Vorabversionen und taugt deshalb nicht.
# Umgebung: GITHUB_REPOSITORY, GITHUB_SERVER_URL und GH_TOKEN für gh (Recht: contents read).
set -eu

ziel="$1"
tag="$(gh api "repos/$GITHUB_REPOSITORY/releases?per_page=100" \
    --jq '[.[] | select(.draft | not)] | sort_by(.published_at) | last | .tag_name // empty')"
if [ -z "$tag" ]; then
    echo "Es gibt kein veröffentlichtes Release." >&2
    exit 1
fi
if ! printf '%s\n' "$tag" | grep -Eqx 'v[0-9]+\.[0-9]+\.[0-9]+((a|b|rc)[0-9]+)?'; then
    echo "Das jüngste Release trägt keine Fassung vX.Y.Z: $tag" >&2
    exit 1
fi

arbeit="$(mktemp -d)"
trap 'rm -rf "$arbeit"' EXIT
name="finanzmanager-$tag"
for datei in "$name.tar.gz" "$name.tar.gz.sha256"; do
    curl --fail --silent --show-error --location --retry 4 --output "$arbeit/$datei" \
        "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY/releases/download/$tag/$datei"
done
(cd "$arbeit" && sha256sum --check --quiet "$name.tar.gz.sha256")
mkdir -p "$ziel"
tar -xzf "$arbeit/$name.tar.gz" -C "$ziel" --strip-components=1 \
    "$name/docker-compose.yml" "$name/bilder.env" "$name/frontend/package-lock.json"
echo "Release $tag nach $ziel geladen."
