# SPDX-License-Identifier: AGPL-3.0-or-later
# Testbetrieb unter Windows: eine Sicherung aus dem Ziel der Sicherungen wiederherstellen
# (Fachkonzept 11.1, E-44; Ziel wie in docker-compose.yml, Vorgabe .\sicherungen). Fragt nach
# dem Passwort oder Wiederherstellungsschluessel aus der Zeit der Sicherung, haelt Backend,
# Oberflaeche und Sicherungsdienst an und schaltet erst nach dem Prueflauf um.
# Aufruf: powershell -ExecutionPolicy Bypass -File .\wiederherstellen.ps1 sicherungen\finanzmanager-....sicherung
param([Parameter(Mandatory = $true)][string]$Datei)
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

$name = Split-Path -Leaf $Datei
if (-not (Test-Path -PathType Leaf (Join-Path $ziel $name))) {
    Write-Error "Die Sicherung muss im Ziel der Sicherungen liegen ($ziel): $name"
}

docker compose stop frontend backend sicherung
docker compose run --rm werkzeug python -m app.kern.sicherung wiederherstellen "/sicherungen/$name"
$status = $LASTEXITCODE
docker compose up --detach --wait
exit $status
