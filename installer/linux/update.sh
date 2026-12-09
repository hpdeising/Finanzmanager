#!/bin/sh
# SPDX-License-Identifier: AGPL-3.0-or-later
# Update unter Linux (Fachkonzept Kap. 11.2, „Ablauf eines Updates“; README „Aktualisieren“):
#
#   installer/linux/update.sh ~/Downloads/finanzmanager-v0.2.0.tar.gz
#
# Neben dem Archiv muss die Prüfsumme aus demselben Release liegen (….tar.gz.sha256). Den
# Ablauf beschreibt installer/gemeinsam/aktualisieren.sh.
#
# Das Update ersetzt auch dieses Skript. Damit die Shell dabei nicht in der neuen Datei
# weiterliest, endet die letzte Zeile mit exit.
set -eu

ORDNER="$(cd "$(dirname "$0")/../.." && pwd)"
PLATTFORM_SKRIPT="installer/linux/update.sh"
INSTALL_SKRIPT="installer/linux/install.sh"
. "$ORDNER/installer/gemeinsam/aktualisieren.sh"
aktualisieren "$@"; exit
