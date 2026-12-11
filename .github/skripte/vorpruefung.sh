#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Vorprüfung des Workflows „Veröffentlichen“ (.github/workflows/veroeffentlichen.yml). Legt
# fest, ob der Lauf etwas ablegt, und welcher Tag dazugehört. Bricht ab, bevor gebaut wird.
#
# Drei Wege:
#   - Probelauf (workflow_dispatch, veroeffentlichen=false): baut und prüft, legt nichts ab.
#   - Veröffentlichen per Knopf (workflow_dispatch, veroeffentlichen=true): nur auf main; der
#     Tag ist v<Fassung aus backend/pyproject.toml>, darf noch nicht existieren und wird erst
#     nach der Prüfung der Images gesetzt (Entscheidung vom 11.12.2026).
#   - Tag von Hand (push eines Tags v*): wie bisher.
# Wer ablegt, braucht einen Stand von main und auf genau diesem Commit einen vollständig
# grünen Lauf der CI.
#
# Eingaben aus der Umgebung: GITHUB_EVENT_NAME, GITHUB_REF, GITHUB_REF_NAME, GITHUB_SHA,
# GITHUB_REPOSITORY, GITHUB_REPOSITORY_OWNER, GITHUB_OUTPUT, EINGABE_VEROEFFENTLICHEN (true
# oder false) und GH_TOKEN für gh (Rechte: contents read, actions read).
# Ausgaben (GITHUB_OUTPUT): tag, ablegen (ja/nein), tag_setzen (ja/nein), backend, frontend.
set -eu

abbruch() {
    printf '%s\n' "$@" >&2
    exit 1
}

paket="$(sed -n 's/^version = "\(.*\)"$/\1/p' backend/pyproject.toml)"
[ -n "$paket" ] || abbruch "backend/pyproject.toml nennt keine Fassung."

case "$GITHUB_EVENT_NAME" in
    push)
        tag="$GITHUB_REF_NAME"
        ablegen=ja
        tag_setzen=nein
        ;;
    workflow_dispatch)
        tag="v$paket"
        case "${EINGABE_VEROEFFENTLICHEN:-false}" in
            true)
                [ "$GITHUB_REF" = refs/heads/main ] ||
                    abbruch "Veröffentlicht wird nur von main, nicht von $GITHUB_REF."
                ablegen=ja
                tag_setzen=ja
                ;;
            false)
                ablegen=nein
                tag_setzen=nein
                ;;
            *) abbruch "Eingabe veroeffentlichen: true oder false, nicht ${EINGABE_VEROEFFENTLICHEN}." ;;
        esac
        ;;
    *) abbruch "Unerwarteter Auslöser: $GITHUB_EVENT_NAME." ;;
esac

if ! printf '%s\n' "$tag" | grep -Eqx 'v[0-9]+\.[0-9]+\.[0-9]+((a|b|rc)[0-9]+)?'; then
    abbruch "Tag $tag ist keine Fassung vX.Y.Z (oder vX.Y.ZrcN, aN, bN)."
fi
[ "v$paket" = "$tag" ] || abbruch "backend/pyproject.toml nennt $paket, der Tag $tag."

# Abgelegt wird nur ein Stand von main. Ein Probelauf prüft auch einen Themenzweig.
if [ "$ablegen" = ja ]; then
    git fetch --quiet --no-tags origin main
    git merge-base --is-ancestor "$GITHUB_SHA" origin/main ||
        abbruch "$GITHUB_SHA ist kein Stand von main."
fi

# Ein Tag wird nie versetzt: Gibt es ihn schon, ist die Fassung veröffentlicht oder belegt.
if [ "$tag_setzen" = ja ]; then
    if antwort="$(gh api "repos/$GITHUB_REPOSITORY/git/ref/tags/$tag" 2>&1)"; then
        abbruch "Den Tag $tag gibt es schon. Für eine neue Fassung zuerst backend/pyproject.toml erhöhen."
    fi
    case "$antwort" in
        *"HTTP 404"*) ;;
        *) abbruch "Ob es den Tag $tag gibt, ließ sich nicht prüfen:" "$antwort" ;;
    esac
fi

# Abgelegt wird nur ein Commit, auf dem die CI (ci.yml) vollständig gelaufen und grün ist. Der
# jüngste Lauf zählt, auch ein wiederholter.
if [ "$ablegen" = ja ]; then
    stand="$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/ci.yml/runs?head_sha=$GITHUB_SHA&branch=main&event=push&per_page=1" \
        --jq '.workflow_runs[0] | "\(.status) \(.conclusion)"')"
    case "$stand" in
        "completed success") ;;
        "null null" | "") abbruch "Auf $GITHUB_SHA ist die CI nicht gelaufen." ;;
        *) abbruch "Die CI auf $GITHUB_SHA ist nicht grün ($stand). Erst wenn sie grün ist, erneut starten." ;;
    esac
fi

besitzer="$(printf '%s' "$GITHUB_REPOSITORY_OWNER" | tr '[:upper:]' '[:lower:]')"
{
    echo "tag=$tag"
    echo "ablegen=$ablegen"
    echo "tag_setzen=$tag_setzen"
    echo "backend=ghcr.io/$besitzer/finanzmanager-backend"
    echo "frontend=ghcr.io/$besitzer/finanzmanager-frontend"
} >> "$GITHUB_OUTPUT"
echo "Fassung $tag; ablegen: $ablegen; Tag setzen: $tag_setzen."
