#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# Pflegt das eine Issue der wöchentlichen Prüfung (.github/workflows/schwachstellen.yml):
#   mit Funden      das offene Issue aktualisieren oder, wenn es keines gibt, eines anlegen
#   ohne Funde      das offene Issue mit einem Satz schließen
# „Funde“ sind solche, die ein Release verhindern würden (schwachstellen.py).
# Umgebung: FUNDE (ja oder nein), TEXT (Inhalt des Issues), GITHUB_REPOSITORY und GH_TOKEN für gh
# (Rechte: issues write).
#
# Als „das Issue“ gilt nur eines, das der Workflow selbst angelegt hat. Sonst könnte jeder mit einem
# Issue desselben Titels bestimmen, wohin die Prüfung schreibt.
set -eu

TITEL="Sicherheit: bekannte Schwachstellen"
PFAD="repos/$GITHUB_REPOSITORY/issues"

case "$FUNDE" in
    ja)
        if [ -z "$TEXT" ]; then
            echo "Es gibt Funde, aber keinen Text für das Issue." >&2
            exit 1
        fi
        ;;
    nein) ;;
    *)
        echo "FUNDE: ja oder nein, nicht „$FUNDE“." >&2
        exit 1
        ;;
esac

# Aufsteigend nach Alter: Gäbe es doch mehrere, wird das älteste gepflegt. Die Liste statt der Suche,
# weil der Suchindex nachhinkt.
offen="$(gh api --method GET "$PFAD" -f state=open -f "creator=github-actions[bot]" \
    -f sort=created -f direction=asc -F per_page=100 \
    --jq ".[] | select(.title == \"$TITEL\" and .pull_request == null) | .number")"
nummer="$(printf '%s\n' "$offen" | head -n 1)"

if [ "$FUNDE" = ja ]; then
    if [ -n "$nummer" ]; then
        gh api --method PATCH "$PFAD/$nummer" -f body="$TEXT" --silent
        echo "Issue $nummer aktualisiert."
    else
        gh api --method POST "$PFAD" -f title="$TITEL" -f body="$TEXT" --silent
        echo "Issue angelegt."
    fi
elif [ -n "$nummer" ]; then
    gh api --method POST "$PFAD/$nummer/comments" --silent \
        -f body="Die wöchentliche Prüfung findet keine bekannte Schwachstelle mehr, die ein Release verhindert."
    gh api --method PATCH "$PFAD/$nummer" -f state=closed -f state_reason=completed --silent
    echo "Issue $nummer geschlossen."
else
    echo "Keine Funde und kein offenes Issue."
fi
