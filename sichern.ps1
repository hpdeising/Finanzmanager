# SPDX-License-Identifier: AGPL-3.0-or-later
# Testbetrieb unter Windows: Datenbank und Dokumente jetzt in eine verschluesselte Datei im Ziel
# der Sicherungen sichern (Fachkonzept 11.1, E-44), zusaetzlich zur taeglichen Sicherung des
# Dienstes sicherung. Danach greift die Aufbewahrung: 7 taegliche, 4 woechentliche.
# Aufruf: powershell -ExecutionPolicy Bypass -File .\sichern.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

# Ziel der Sicherungen wie in docker-compose.yml: aus der Umgebung, sonst aus .env, sonst
# .\sicherungen.
$ziel = $env:FINANZMANAGER_SICHERUNGSZIEL
if (-not $ziel -and (Test-Path .env)) {
    $treffer = Select-String -Path .env -Pattern '^FINANZMANAGER_SICHERUNGSZIEL=(.+)$' | Select-Object -Last 1
    if ($treffer) { $ziel = $treffer.Matches.Groups[1].Value }
}
if (-not $ziel) { $ziel = "./sicherungen" }
# Fehlt das Ziel, anlegen, damit Docker es nicht anlegt.
New-Item -ItemType Directory -Force -Path $ziel | Out-Null
docker compose run --rm -T werkzeug python -m app.kern.sicherung sichern
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Die Sicherung oeffnet nur das jetzige Passwort oder der jetzige Wiederherstellungsschluessel."
Write-Host "Bitte die Datei zusaetzlich ausserhalb dieses Rechners aufbewahren (externe Platte, NAS)."
