# SPDX-License-Identifier: AGPL-3.0-or-later
# Unter Windows (Testbetrieb und Installation): eine Sicherung aus dem Ziel der Sicherungen wiederherstellen
# (Fachkonzept 11.1, E-44; Ziel wie in docker-compose.yml, Vorgabe .\sicherungen). Fragt nach
# dem Passwort oder Wiederherstellungsschluessel aus der Zeit der Sicherung, haelt Backend,
# Oberflaeche und Sicherungsdienst an und schaltet erst nach dem Prueflauf um. Braechte die
# Sicherung Personen zurueck, die inzwischen entfernt sind, nennt es ihre Anmeldenamen und
# schaltet nur nach "ja" um (Fachkonzept 11.1, E-56).
# Aufruf: powershell -ExecutionPolicy Bypass -File .\wiederherstellen.ps1 sicherungen\finanzmanager-....sicherung
# Mit -NurPruefen nur die Probe: einspielen und pruefen, aber nichts anhalten und nichts
# ersetzen; der Finanzmanager laeuft weiter, niemand wird abgemeldet. Ohne Datei prueft die
# Probe die juengste Sicherung im Ziel. Mit -NurSchluessel oeffnet nur der
# Wiederherstellungsschluessel die Sicherung, nicht das Passwort.
# Exit-Code 3: Passwort oder Schluessel oeffnet die Sicherung nicht. Jeder andere Fehlschlag
# liegt nicht am Geheimnis (Aufruf, Prueflauf, Docker).
param(
    [Parameter(Position = 0)][string]$Datei,
    [switch]$NurPruefen,
    [switch]$NurSchluessel
)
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

if (-not $Datei) {
    if (-not $NurPruefen) {
        Write-Error "Aufruf: .\wiederherstellen.ps1 [-NurPruefen] [-NurSchluessel] $ziel\finanzmanager-....sicherung (ohne Datei nur mit -NurPruefen: juengste Sicherung)"
    }
    # Die juengste Sicherung; der Zeitstempel im Namen sortiert wie die Zeit.
    $juengste = Get-ChildItem -Path $ziel -Filter 'finanzmanager-*.sicherung' -File -ErrorAction SilentlyContinue |
        Sort-Object Name | Select-Object -Last 1
    if (-not $juengste) {
        Write-Error "Im Ziel der Sicherungen ($ziel) liegt noch keine Sicherung."
    }
    $Datei = $juengste.Name
    Write-Output "Juengste Sicherung: $Datei"
}
$zusatz = @()
if ($NurSchluessel) { $zusatz += "--nur-schluessel" }

$name = Split-Path -Leaf $Datei
if (-not (Test-Path -PathType Leaf (Join-Path $ziel $name))) {
    Write-Error "Die Sicherung muss im Ziel der Sicherungen liegen ($ziel): $name"
}

if ($NurPruefen) {
    docker compose run --rm werkzeug python -m app.kern.sicherung wiederherstellen --nur-pruefen @zusatz "/sicherungen/$name"
    exit $LASTEXITCODE
}

docker compose stop frontend backend sicherung
docker compose run --rm werkzeug python -m app.kern.sicherung wiederherstellen @zusatz "/sicherungen/$name"
$status = $LASTEXITCODE
docker compose up --detach --wait
exit $status
