# SPDX-License-Identifier: AGPL-3.0-or-later
# Unter Windows (Testbetrieb und Installation): Datenbank und Dokumente jetzt in eine verschluesselte Datei im Ziel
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
# Gesichert wird nur in ein Ziel mit Markierung (Fachkonzept 11.1); sie legen ausprobieren.ps1
# und installer\windows\install.ps1 an, nie dieses Skript. Fehlt sie, ist die Platte oder das NAS nicht eingehaengt oder das Ziel
# falsch gewaehlt. Ohne Ziel legte Docker es sonst an.
if (-not (Test-Path -PathType Leaf (Join-Path $ziel "finanzmanager-sicherungsziel.txt"))) {
    Write-Error ("Ziel nicht eingehaengt oder falsch gewaehlt: In $ziel fehlt die Markierung " +
        "finanzmanager-sicherungsziel.txt; es wurde nichts gesichert. Ist die Platte oder das NAS " +
        "verbunden? Sonst installer\windows\install.ps1 oder ausprobieren.ps1 erneut starten.")
}
docker compose run --rm -T werkzeug python -m app.kern.sicherung sichern
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Die Sicherung oeffnet nur das jetzige Passwort oder der jetzige Wiederherstellungsschluessel."
Write-Host "Bitte die Datei zusaetzlich ausserhalb dieses Rechners aufbewahren (externe Platte, NAS)."
