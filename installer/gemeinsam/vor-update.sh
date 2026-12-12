#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Kennzeichnet die Sicherung von vor dem Update (Fachkonzept 11.1, Aufbewahrung; Kap. 11.2,
# „Ablauf eines Updates“): Ihr Dateiname kommt in finanzmanager-vor-update.txt im Ziel der
# Sicherungen. Die Aufbewahrung behält sie, bis ein neueres Update eine neue kennzeichnet
# (backend/app/kern/sicherung/aufbewahrung.py). Die Datei nennt nur den Dateinamen.
#
#   installer/gemeinsam/vor-update.sh ZIEL finanzmanager-….sicherung
#
# Aufgerufen von installer/gemeinsam/aktualisieren.sh nach dem Sichern und von
# installer/gemeinsam/installieren.sh während eines Updates, falls das Update-Skript einer
# älteren Fassung (v0.1.0a1) nicht kennzeichnet. Exit-Code 0: gekennzeichnet; sonst nicht, ohne
# Meldung; der Aufrufer warnt.
set -eu
[ $# -eq 2 ] || exit 2
ziel="$1"
name="$2"
case "$name" in
    finanzmanager-*.sicherung) ;;
    *) exit 2 ;;
esac
case "$name" in
    */*) exit 2 ;;
esac
[ -f "$ziel/$name" ] || exit 1
datei="$ziel/finanzmanager-vor-update.txt"
# Ein Verzeichnis oder Verweis an ihrer Stelle bleibt unangetastet; mv legte sonst hinein.
if [ -L "$datei" ] || { [ -e "$datei" ] && [ ! -f "$datei" ]; }; then
    exit 1
fi
# Erst unter einem Zwischennamen, dann umbenannt: Die Aufbewahrung liest nie eine halbe Datei.
neu="$ziel/.finanzmanager-vor-update.$$"
if printf '%s\n' "$name" > "$neu" 2> /dev/null && mv -f "$neu" "$datei"; then
    exit 0
fi
rm -f "$neu" 2> /dev/null || true
exit 1
