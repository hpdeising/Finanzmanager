# SPDX-License-Identifier: AGPL-3.0-or-later
# Testbetrieb unter Windows: Datenbank und Dokumente in eine verschluesselte Datei unter
# .\sicherungen sichern (Fachkonzept 11.1, E-44). Danach greift die Aufbewahrung: 7 taegliche,
# 4 woechentliche. Aufruf: powershell -ExecutionPolicy Bypass -File .\sichern.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

New-Item -ItemType Directory -Force -Path sicherungen | Out-Null
docker compose run --rm -T werkzeug python -m app.kern.sicherung sichern
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Die Sicherung oeffnet nur das jetzige Passwort oder der jetzige Wiederherstellungsschluessel."
Write-Host "Bitte die Datei zusaetzlich ausserhalb dieses Rechners aufbewahren (externe Platte, NAS)."
